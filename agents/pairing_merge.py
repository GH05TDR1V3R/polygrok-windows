"""
Async Pairing & Auto-MERGE Engine — Polymarket CTF Arbitrage
============================================================
Inspirado en la estrategia de alta frecuencia de 'flippingsharks' (+129K$):
1. Detecta posiciones abiertas en mercados binarios (ej: BTC/ETH Up/Down, 15m, UMA).
2. Monitoriza el precio de la contraparte en el libro de órdenes (CLOB).
3. Si Precio_held + Precio_comp <= 0.97 (garantiza >= 3% ROI libre de riesgo):
   - Compra la contraparte a precio de ganga.
   - Ejecuta mergePositions() en el contrato CTF de Polymarket (Gasless via Relayer).
   - Polymarket quema ambos tokens y devuelve 1.00 USDC íntegro por par.
   - Libera el capital instantáneamente y deja el residual sobrante corriendo gratis.
"""

import os, sys, time, json, asyncio, requests, sqlite3
from dotenv import load_dotenv

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

load_dotenv("config/.env", override=True)
_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(_BASE, "data", "scalper.db")

GAMMA_API = "https://gamma-api.polymarket.com"
CLOB_API  = "https://clob.polymarket.com"

# Caché de metadatos de mercados (slug -> {conditionId, tokens, outcomes})
_market_meta_cache = {}

# Parámetros del Asynchronous Pairing
MAX_COMBINED_COST = float(os.getenv("MAX_COMBINED_PAIR_COST", "0.965")) # Máx 0.965$ (>= 3.5% ROI garantizado)
MIN_PAIR_SHARES   = 5.0                                                # Mínimo de shares de Polymarket


def get_market_metadata(slug: str) -> dict:
    """Obtiene conditionId y tokens de ambos outcomes desde Gamma API"""
    if not slug:
        return {}
    if slug in _market_meta_cache:
        return _market_meta_cache[slug]
    try:
        r = requests.get(f"{GAMMA_API}/markets?slug={slug}", timeout=8)
        if r.ok:
            data = r.json()
            if data and isinstance(data, list):
                m = data[0]
                clob_token_ids = m.get("clobTokenIds", [])
                outcomes = m.get("outcomes", ["Yes", "No"])
                if isinstance(clob_token_ids, str):
                    try: clob_token_ids = json.loads(clob_token_ids)
                    except: pass
                if isinstance(outcomes, str):
                    try: outcomes = json.loads(outcomes)
                    except: pass
                
                meta = {
                    "condition_id": m.get("conditionId", ""),
                    "question": m.get("question", ""),
                    "tokens": {
                        outcomes[0].lower(): clob_token_ids[0] if len(clob_token_ids) > 0 else "",
                        outcomes[1].lower(): clob_token_ids[1] if len(clob_token_ids) > 1 else ""
                    } if len(clob_token_ids) >= 2 and len(outcomes) >= 2 else {},
                    "outcomes": outcomes
                }
                _market_meta_cache[slug] = meta
                return meta
    except Exception as e:
        print(f"  [Pairing] Error obteniendo metadatos para {slug}: {e}")
    return {}


def fetch_clob_best_ask(token_id: str) -> float:
    """Consulta el mejor precio de compra (ask) en el CLOB"""
    if not token_id:
        return 1.0
    try:
        # FIX 2026-11-05: side=SELL devuelve el MEJOR ASK (lo que pagas al comprar). side=buy era el bid -> arbitrajes falsos
        r = requests.get(f"{CLOB_API}/price?token_id={token_id}&side=sell", timeout=3)
        if r.ok:
            return float(r.json().get("price", 1.0))
    except Exception:
        pass
    return 1.0


def fetch_ask_depth(token_id: str, max_price: float) -> float:
    """Shares disponibles en asks a precio <= max_price (libro real)."""
    try:
        r = requests.get(f"{CLOB_API}/book?token_id={token_id}", timeout=4)
        if not r.ok:
            return 0.0
        return sum(float(a.get("size", 0) or 0) for a in r.json().get("asks", [])
                   if 0 < float(a.get("price", 0) or 0) <= max_price)
    except Exception:
        return 0.0


def scan_pairing_opportunities(open_positions: list, usdc_balance: float) -> list:
    """
    Escanea las posiciones abiertas para encontrar contrapartes infravaloradas
    que permitan un ASYNCHRONOUS PAIRING + MERGE con beneficio garantizado.
    """
    opps = []
    if usdc_balance < 2.0:
        return opps

    for pos in open_positions:
        market_str = pos.get("market", "")
        slug = pos.get("slug", "")
        outcome = str(pos.get("outcome", "")).strip()
        held_entry = float(pos.get("entry_price", 0.5))
        held_shares = float(pos.get("size_shares", 0))

        # Inferir slug si no viene en el dict
        if not slug and "[" in market_str:
            slug = market_str.split("]")[-1].strip().lower().replace(" ", "-")

        # Determinar outcome opuesto
        outcome_lower = outcome.lower()
        if outcome_lower in ("yes", "up", "over"):
            comp_name = "Down" if "up" in outcome_lower else ("Under" if "over" in outcome_lower else "No")
        elif outcome_lower in ("no", "down", "under"):
            comp_name = "Up" if "down" in outcome_lower else ("Over" if "under" in outcome_lower else "Yes")
        else:
            continue

        meta = get_market_metadata(slug)
        if not meta or not meta.get("condition_id"):
            continue

        tokens_map = meta.get("tokens", {})
        comp_token_id = tokens_map.get(comp_name.lower())
        if not comp_token_id:
            continue

        # Consultar precio actual en CLOB para comprar la contraparte
        comp_ask = fetch_clob_best_ask(comp_token_id)
        if comp_ask <= 0 or comp_ask >= 0.95:
            continue

        # INTEGRACIÓN 2026-11-05: incluir comisión taker de la pata nueva y exigir profundidad real
        from agents.late_entry_model import taker_fee_rate
        comp_fee = taker_fee_rate(comp_ask, comp_token_id) * comp_ask
        combined_cost = round(held_entry + comp_ask + comp_fee, 4)
        if combined_cost <= MAX_COMBINED_COST:
            locked_roi = round((1.0 - combined_cost) * 100, 2)
            shares_to_match = min(held_shares, round(usdc_balance / max(comp_ask, 0.01), 2))
            depth = fetch_ask_depth(comp_token_id, comp_ask * 1.005)
            if depth < shares_to_match:
                print(f"  [Pairing] ⛔ profundidad {depth:.1f} < {shares_to_match:.1f} shs @ {comp_ask:.3f} — skip")
                continue
            
            if shares_to_match >= MIN_PAIR_SHARES:
                opps.append({
                    "base_trade_id": pos["id"],
                    "market": pos["market"],
                    "slug": slug,
                    "condition_id": meta["condition_id"],
                    "held_outcome": outcome,
                    "held_entry_price": held_entry,
                    "held_shares": held_shares,
                    "comp_outcome": comp_name,
                    "comp_token_id": comp_token_id,
                    "comp_price": comp_ask,
                    "combined_cost": combined_cost,
                    "locked_roi_pct": locked_roi,
                    "match_shares": shares_to_match,
                    "required_usdc": round(shares_to_match * comp_ask, 2)
                })

    return opps


async def _execute_merge_contract_async(condition_id: str) -> dict:
    """Llama a merge_positions() en el SDK de Polymarket de forma Gasless"""
    from agents.executor import get_client, _make_secure
    cfg = get_client()
    if not cfg:
        return {"ok": False, "error": "Sin credenciales CLOB/Builder"}
    try:
        secure = await asyncio.wait_for(
            _make_secure(cfg["pk"], cfg["builder_key"], cfg["builder_secret"], cfg["builder_pass"]),
            timeout=20
        )
        print(f"  [Auto-Merge] ⚡ Ejecutando mergePositions() gasless para condición {condition_id[:16]}...")
        tx_handle = await asyncio.wait_for(
            secure.merge_positions(condition_id=condition_id, amount="max"),
            timeout=25
        )
        if hasattr(tx_handle, "wait"):
            await asyncio.wait_for(tx_handle.wait(), timeout=30)
        await secure.close()
        return {"ok": True, "condition_id": condition_id}
    except Exception as e:
        return {"ok": False, "error": str(e), "condition_id": condition_id}


def merge_positions_gasless(condition_id: str) -> dict:
    """Ejecuta mergePositions() en el contrato CTF de Polymarket de forma Gasless."""
    if not condition_id:
        return {"ok": False, "error": "condition_id vacío"}
    try:
        return asyncio.run(_execute_merge_contract_async(condition_id))
    except Exception as e:
        print(f"  [Auto-Merge] Error ejecutando merge_positions_gasless: {e}")
        return {"ok": False, "error": str(e)}


def execute_pairing_and_merge(opp: dict, usdc_balance: float, dry_run: bool = False) -> bool:
    """
    Ejecuta el ciclo completo de Flippingsharks:
    1. Compra la contraparte al precio ask favorable
    2. Ejecuta mergePositions() para reclamar el 1.00$ USDC por par
    3. Registra el beneficio cerrado y libera el residual
    """
    cond_id = opp["condition_id"]
    comp_token = opp["comp_token_id"]
    comp_price = opp["comp_price"]
    shares = opp["match_shares"]
    cost_usdc = opp["required_usdc"]

    print(f"\n  ══════════════════════════════════════════════════════════════")
    print(f"  ⚡ ASYNC PAIRING & MERGE DETECTADO: {opp['market']}")
    print(f"  Held: {opp['held_outcome']} @ ${opp['held_entry_price']:.3f} | Comp: {opp['comp_outcome']} @ ${comp_price:.3f}")
    print(f"  Coste Par: ${opp['combined_cost']:.3f} -> ROI GARANTIZADO: +{opp['locked_roi_pct']}% (+${(1.0 - opp['combined_cost'])*shares:.2f} USDC)")
    print(f"  ══════════════════════════════════════════════════════════════")

    if dry_run:
        net_profit = round((1.0 - opp["combined_cost"]) * shares, 3)
        print(f"  [Auto-Merge][DRY] ✅ Fusión simulada con éxito: +${net_profit} USDC ganancia neta libre de riesgo.")
        _record_merge_in_db(opp["base_trade_id"], shares, net_profit)
        return True

    # Ejecución Real: 1. Comprar contraparte
    from agents.executor import place_buy_order
    res = place_buy_order(comp_token, comp_price, cost_usdc)
    if not (res.get("ok") and res.get("filled")):
        print(f"  [Auto-Merge] ⛔ No se pudo llenar orden de contraparte: {res.get('error', '')}")
        return False

    filled_shares = float(res.get("filled_shares", shares))
    matched_amount = min(opp["held_shares"], filled_shares)

    # 2. Ejecutar Merge on-chain gasless
    merge_res = asyncio.run(_execute_merge_contract_async(cond_id))
    if merge_res.get("ok"):
        net_profit = round((1.0 - opp["combined_cost"]) * matched_amount, 2)
        print(f"  [Auto-Merge] 🎉 MERGE COMPLETADO: {matched_amount} pares quemados -> +${net_profit} USDC ganancia instantánea!")
        _record_merge_in_db(opp["base_trade_id"], matched_amount, net_profit)
        
        # Alerta en Telegram
        try:
            from agents.telegram_agent import send_message
            send_message(
                f"⚡ <b>ASYNC PAIRING & MERGE COMPLETADO</b>\n"
                f"Mercado: {opp['market'][:45]}\n"
                f"Pares fusionados: {matched_amount:.1f}\n"
                f"Coste combinado: ${opp['combined_cost']:.3f} / par\n"
                f"<b>Beneficio Asegurado: +${net_profit:.2f} USDC (+{opp['locked_roi_pct']}%)</b>\n"
                f"Capital liberado y devuelto al balance inmediatamente."
            )
        except Exception:
            pass
        return True
    else:
        print(f"  [Auto-Merge] ⚠️ Error en mergePositions: {merge_res.get('error')}")
        return False


def _record_merge_in_db(trade_id: int, merged_shares: float, profit_usdc: float):
    """Actualiza en scalper.db el trade fusionado"""
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.execute("""
            UPDATE trades 
            SET status='closed', 
                exit_price=1.0, 
                pnl_usdc=?, 
                close_time=?, 
                close_reason='Async Pairing & MERGE (+EV Arbitrage)'
            WHERE id=?
        """, (profit_usdc, int(time.time()), trade_id))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"  [Pairing] Error actualizando DB: {e}")
