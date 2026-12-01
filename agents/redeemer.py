"""Auto-Redeemer — Canje automático de posiciones resueltas en Polymarket"""
import os, sys, asyncio, requests
from dotenv import load_dotenv

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)

load_dotenv("config/.env", override=True)

DEPOSIT_WALLET = os.getenv("POLY_DEPOSIT_WALLET", "0x0000000000000000000000000000000000000000")

async def _redeem_single_async(condition_id: str, is_neg_risk: bool = False) -> dict:
    """Canjea una posición resuelta mediante el SDK de Polymarket (Gasless) con soporte directo para mercados archivados"""
    from agents.executor import get_client, _make_secure
    from polymarket import AsyncSecureClient
    import inspect
    cfg = get_client()
    if not cfg:
        return {"ok": False, "error": "No CLOB config"}
    try:
        secure = await asyncio.wait_for(
            _make_secure(cfg["pk"], cfg["builder_key"], cfg["builder_secret"], cfg["builder_pass"]),
            timeout=25
        )
        print(f"  [Redeemer] Canjeando condición {condition_id[:16]}... gasless...")
        try:
            tx_handle = await asyncio.wait_for(
                secure.redeem_positions(condition_id=condition_id),
                timeout=15
            )
        except Exception:
            # Fallback directo al adapter (bypasea el check de mercado archivado del SDK)
            env = secure._ctx.environment
            mod = inspect.getmodule(AsyncSecureClient)
            adapter = env.neg_risk_collateral_adapter if is_neg_risk else env.collateral_adapter
            call = mod.ctf_redeem_positions_call(
                ctf=adapter,
                collateral=env.collateral_token,
                condition_id=condition_id
            )
            tx_handle = await asyncio.wait_for(
                secure._dispatch_single_call(call, metadata=f"Redeem condition {condition_id}"),
                timeout=20
            )

        # Esperar confirmación
        if hasattr(tx_handle, "wait"):
            await asyncio.wait_for(tx_handle.wait(), timeout=30)
        await secure.close()
        return {"ok": True, "condition_id": condition_id}
    except Exception as e:
        return {"ok": False, "error": str(e), "condition_id": condition_id}


def fetch_redeemable_positions() -> list:
    """Consulta las posiciones de la wallet y filtra aquellas listas para canjear"""
    try:
        from agents.proxy_helper import get_proxies
        proxies = get_proxies()
        r = requests.get(
            f"https://data-api.polymarket.com/positions?user={DEPOSIT_WALLET}&sizeThreshold=0",
            proxies=proxies,
            timeout=10
        )
        if not r.ok:
            return []
        positions = r.json() or []
        redeemable = [
            p for p in positions 
            if p.get("redeemable") is True and p.get("conditionId")
        ]
        return redeemable
    except Exception as e:
        print(f"  [Redeemer] Error consultando posiciones: {e}")
        return []

def run_auto_redeem() -> int:
    """Escanea y canjea todas las posiciones pendientes de resolución"""
    redeemables = fetch_redeemable_positions()
    if not redeemables:
        return 0

    print(f"\n  ═══ AUTO-REDEEMER: {len(redeemables)} posición(es) lista(s) para canjear ═══")
    success_count = 0
    from agents.telegram_agent import send_message

    for pos in redeemables:
        cid = pos.get("conditionId")
        title = pos.get("title", "?")[:45]
        cur_price = float(pos.get("curPrice", 0) or 0)
        size = float(pos.get("size", 0) or 0)
        outcome = pos.get("outcome", "?")
        
        try:
            is_neg_risk = bool(pos.get("negativeRisk", False))
            res = asyncio.run(_redeem_single_async(cid, is_neg_risk=is_neg_risk))
            if res.get("ok"):
                success_count += 1
                payout = size * cur_price
                print(f"  [Redeemer] ✅ Canjeada con éxito: {title} | {outcome} ({payout:.2f}$)")
                if payout > 0.05:
                    send_message(
                        f"💰 <b>AUTO-REDEEM COMPLETADO</b>\n"
                        f"Mercado: {title}\n"
                        f"Resultado: {outcome}\n"
                        f"Payout: +${payout:.2f} USDC ingresados en cuenta"
                    )
            else:
                print(f"  [Redeemer] ⚠️ No se pudo canjear: {res.get('error', '')[:60]}")
        except Exception as ex:
            print(f"  [Redeemer] Error en loop: {ex}")

    return success_count

if __name__ == "__main__":
    print("Probando Auto-Redeemer...")
    count = run_auto_redeem()
    print(f"Finalizado: {count} posiciones procesadas.")
