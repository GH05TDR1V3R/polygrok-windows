"""AI Trader — Estrategia QUANT: mispricing + repetición masiva"""
import os, json, time, requests
from datetime import datetime
from dotenv import load_dotenv

# Quant Engine — Markov + Monte Carlo + Self-Learning
try:
    from agents.quant_scalper import analyze_opportunity, format_quant_log
    _QUANT_OK = True
except Exception:
    _QUANT_OK = False

# Grok Oracle — xAI Real-Time Validation
try:
    from agents import grok_agent
    _GROK_OK = True
except Exception:
    _GROK_OK = False

load_dotenv("config/.env", override=True)

ANTHROPIC_KEY = os.getenv("ANTHROPIC_API_KEY", "")
HAIKU_MODEL = "claude-haiku-4-5"
GAMMA_API = "https://gamma-api.polymarket.com"
MIN_VOLUME = float(os.getenv("MIN_VOLUME_USDC", "5000"))

# MODO EDGE (2026-10-01): la señal crypto5m es una apuesta 50/50 (moneda al
# aire). Su esperanza matematica es CERO y el bot solo añade el coste del
# spread en cada rotacion -> sangrado garantizado a largo plazo. Desactivada
# por defecto; pon ENABLE_CRYPTO5M=true en config/.env para reactivarla.
ENABLE_CRYPTO5M = os.getenv("ENABLE_CRYPTO5M", "false").lower() == "true"

# ── Cache de mercados ya analizados para detectar cambios de precio ──
_price_cache = {}

def get_trending_markets(limit=500) -> list:
    """Obtiene mercados activos paginando — Gamma API devuelve max 100 por request

    OJO: el parametro `order=volume&ascending=false` esta ROTO en Gamma (devuelve
    los mercados de MENOR volumen primero, ~10 USDC). Sin `order`, la API ordena
    por volumen DESC por defecto, que es lo que queremos.
    """
    all_markets = []
    offset = 0
    page_size = 100
    while len(all_markets) < limit:
        try:
            r = requests.get(
                f"{GAMMA_API}/markets?limit={page_size}&offset={offset}&active=true&closed=false",
                timeout=20)
            if not r.ok:
                break
            page = r.json()
            if not page:
                break
            for m in page:
                try:
                    m["outcomePrices"] = json.loads(m["outcomePrices"]) if isinstance(m["outcomePrices"], str) else m["outcomePrices"]
                except: pass
                try:
                    m["outcomes"] = json.loads(m["outcomes"]) if isinstance(m["outcomes"], str) else m["outcomes"]
                except: pass
            all_markets.extend(page)
            if len(page) < page_size:
                break  # ultima pagina
            offset += page_size
        except:
            break
    return all_markets[:limit]


def get_crypto_markets() -> list:
    """Mercados crypto up/down de 5 y 15 min (BTC/ETH/SOL/XRP).

    Estos NO aparecen en el top-500 por volumen (son ventanas de minutos, su
    volumen acumulado es 0 al abrir), asi que se piden por slug construido con
    el bucket temporal actual:  <asset>-updown-<5m|15m>-<epoch del bucket>.
    """
    import time as _t
    ts = int(_t.time())
    out = []
    for asset in ("btc", "eth", "sol", "xrp", "doge"):
        for tf, sec in (("5m", 300), ("15m", 900)):
            bucket = (ts // sec) * sec
            slug = f"{asset}-updown-{tf}-{bucket}"
            try:
                r = requests.get(f"{GAMMA_API}/markets?slug={slug}", timeout=15)
                for m in (r.json() or []):
                    try:
                        m["outcomePrices"] = json.loads(m["outcomePrices"]) if isinstance(m["outcomePrices"], str) else m["outcomePrices"]
                    except Exception:
                        pass
                    try:
                        m["outcomes"] = json.loads(m["outcomes"]) if isinstance(m["outcomes"], str) else m["outcomes"]
                    except Exception:
                        pass
                    out.append(m)
            except Exception:
                continue
    return out

def get_asia_pacific_markets() -> list:
    """Obtiene mercados de la cuenca Asia-Pacífico (Japón, Australia, China, Asia).
    Incluye eventos geopolíticos, económicos y contratos activos de la sesión asiática (Tokio/Sídney/HK).
    """
    keywords = ["japan", "tokyo", "nikkei", "yen", "jpy", "australia", "rba", "asx", "aud", "china", "korea", "taiwan", "asia", "hong kong", "singapore"]
    out = []
    try:
        r = requests.get(f"{GAMMA_API}/events?active=true&closed=false&limit=250", timeout=12)
        if r.ok:
            for ev in (r.json() or []):
                title = (ev.get("title", "") + " " + ev.get("slug", "")).lower()
                if any(kw in title for kw in keywords):
                    for m in ev.get("markets", []):
                        try:
                            m["outcomePrices"] = json.loads(m["outcomePrices"]) if isinstance(m["outcomePrices"], str) else m["outcomePrices"]
                        except Exception: pass
                        try:
                            m["outcomes"] = json.loads(m["outcomes"]) if isinstance(m["outcomes"], str) else m["outcomes"]
                        except Exception: pass
                        out.append(m)
    except Exception as e:
        pass
    return out

def detect_scalp_opportunities(markets: list) -> list:
    """
    ESTRATEGIA WIN-RATE MAXIMA — basada en análisis de trades reales:

    Hallazgos del backtest:
      - Precio 0.35-0.50 = WR 13-20% (único rango rentable)
      - Precio <0.30 o >0.70 = WR 0% — evitar siempre
      - Conf 5 = WR 15% (mejor que conf 6-9 que dan 0-2%)
      - Solo 3 tipos de señal validos: repricing fuerte, momentum crypto, arbitraje matemático

    Reglas de oro:
      1. SOLO precio entre 0.35 y 0.55 (zona de mayor liquidez y movimiento)
      2. Volumen >= 5000 USDC (mercados con masa crítica de traders)
      3. Liquidez >= 500 USDC (para fills reales)
      4. Repricing >= 2% de movimiento (no ruido)
      5. Solo mercados crypto/sports/short-term (no política a largo plazo)
    """
    opportunities = []

    for m in markets:
        prices = m.get("outcomePrices", [])
        if not isinstance(prices, list) or len(prices) < 2:
            continue
        try:
            yes_p = float(prices[0])
            no_p  = float(prices[1])
        except:
            continue

        slug      = m.get("slug", "")
        volume    = float(m.get("volume", 0) or 0)
        liquidity = float(m.get("liquidity", 0) or 0)

        # Los mercados crypto up/down son ventanas de 5/15 min: su volumen
        # acumulado es 0 al abrir, asi que solo se les exige liquidez.
        is_crypto_updown = any(k in slug for k in (
            "btc-updown", "eth-updown", "sol-updown", "xrp-updown", "doge-updown",
            "btc-price", "eth-price")) or ("up or down" in m.get("question","").lower())

        # Si crypto5m está desactivado, IGNORAR completamente cualquier contrato up/down
        if not ENABLE_CRYPTO5M and is_crypto_updown:
            continue

        # FILTRO PRINCIPAL: volumen y liquidez minimos (bajados 2026-10-01)
        if is_crypto_updown:
            if liquidity < 300:
                continue
        elif volume < MIN_VOLUME or liquidity < 300:
            continue

        # FILTRO TEMPORAL: solo mercados que resuelven en < 48h o son crypto 5m
        # Evitar mercados a meses vista que nunca se mueven en minutos
        is_crypto_slug = any(k in slug for k in ("btc-", "eth-", "sol-", "btc_", "eth_"))
        if not is_crypto_slug:
            end_date = m.get("endDate") or m.get("end_date") or ""
            if end_date:
                try:
                    from datetime import timezone
                    # Parseo manual de ISO8601: "2026-06-18T00:00:00Z"
                    clean = end_date.replace("Z", "+00:00")
                    end_dt = datetime.fromisoformat(clean)
                    if end_dt.tzinfo is None:
                        end_dt = end_dt.replace(tzinfo=timezone.utc)
                    hours_left = (end_dt - datetime.now(timezone.utc)).total_seconds() / 3600
                    if hours_left > 48:
                        continue  # mercado a largo plazo — no escalpeamos
                except Exception:
                    pass  # si no parsea la fecha, continuar igual

        outcomes = m.get("outcomes", ["Yes", "No"])
        if isinstance(outcomes, str):
            import json as _json
            try: outcomes = _json.loads(outcomes)
            except: outcomes = ["Yes", "No"]
        out_yes = outcomes[0] if len(outcomes) > 0 else "Yes"
        out_no  = outcomes[1] if len(outcomes) > 1 else "No"

        # ── SEÑAL 1: REPRICING FUERTE >=2% (momentum real, no ruido) ──
        # En MODO EDGE se excluyen los up/down de 5-15 min: un movimiento del
        # 1.2% en una moneda al aire sigue siendo una moneda al aire.
        if slug in _price_cache and (ENABLE_CRYPTO5M or not is_crypto_updown):
            old_yes = _price_cache[slug]
            change  = yes_p - old_yes
            if abs(change) >= 0.012:  # 1.2% mínimo de movimiento (bajado 2026-10-01)
                going_up = change > 0
                entry_p  = yes_p if going_up else no_p
                # Solo entrar si el precio resultante esta en zona operable (0.15-0.85)
                if 0.15 <= entry_p <= 0.85:
                    conf = min(10, max(7, int(abs(change) * 150)))
                    opportunities.append({
                        "type": "repricing", "market": m, "signal": "BUY",
                        "outcome": out_yes if going_up else out_no,
                        "confidence": conf,
                        "reason": f"Repricing {abs(change)*100:.1f}% -> ${entry_p:.2f} vol=${volume:,.0f}",
                        "price": entry_p,
                    })

        _price_cache[slug] = yes_p

        # ── SEÑAL 2: MOMENTUM CRYPTO — DESACTIVADA en MODO EDGE (50/50 sin edge) ──
        is_crypto_5m = is_crypto_updown
        if ENABLE_CRYPTO5M and is_crypto_5m and liquidity >= 300:
            # Comprar el LADO MAS BARATO si esta en zona 0.15-0.70
            # (antes compraba siempre Yes/Up aunque fuese el lado caro)
            cheap_p = min(yes_p, no_p)
            if 0.15 <= cheap_p <= 0.70:
                opportunities.append({
                    "type": "crypto5m", "market": m, "signal": "BUY",
                    "outcome": out_yes if yes_p <= no_p else out_no,
                    "confidence": 6,   # 50/50 sin edge -> por debajo de arb/repricing
                    "reason": f"Crypto5M {(out_yes if yes_p <= no_p else out_no)}@{cheap_p:.2f} liq=${liquidity:,.0f}",
                    "price": cheap_p,
                })

        # ── SEÑAL 3: ARBITRAJE MATEMATICO — YES+NO != 1.00 con >3% gap ──
        total = yes_p + no_p
        arb = abs(total - 1.0)
        if arb > 0.03 and volume >= 2000:
            entry_p = min(yes_p, no_p)
            out_cheap = out_yes if yes_p < no_p else out_no
            if 0.15 <= entry_p <= 0.85:
                opportunities.append({
                    "type": "arb", "market": m, "signal": "BUY",
                    "outcome": out_cheap, "confidence": min(9, int(arb * 150)),
                    "reason": f"Arb matematico {arb*100:.1f}% gap vol=${volume:,.0f}",
                    "price": entry_p,
                })

        # ── SEÑAL 4: MERCADO LIQUIDO — masa critica en zona operable ──
        # Compra el lado mas barato (0.20-0.50 => recorrido hasta 1.00).
        # Añadida 2026-10-01: sin ella Path B se quedaba en 0 señales porque
        # los mercados liquidos de Gamma ya casi nunca se mueven 1.2% en 30s.
        if volume >= 20000 and liquidity >= 2000:
            cheap_p = min(yes_p, no_p)
            if 0.20 <= cheap_p <= 0.50:
                opportunities.append({
                    "type": "liquid", "market": m, "signal": "BUY",
                    "outcome": out_yes if yes_p <= no_p else out_no,
                    "confidence": 6,
                    "reason": f"Liquido {cheap_p:.2f} vol=${volume:,.0f} liq=${liquidity:,.0f}",
                    "price": cheap_p,
                })

    # Priorizar por EDGE real, no por frecuencia:
    #   arb      = arbitraje matemático (yes+no != 1) -> +EV por construcción
    #   repricing= sobre-reacción a un movimiento -> momentum con fundamento
    #   liquid   = masa crítica en zona con recorrido
    #   crypto5m = moneda al aire 50/50 -> NO tiene edge, solo relleno
    type_order = {"arb": 0, "repricing": 1, "liquid": 2, "crypto5m": 3}
    opportunities.sort(key=lambda x: (type_order.get(x["type"], 9), -x["confidence"]))
    return opportunities

def analyze_with_claude(market: dict, signal_type: str, reason: str) -> dict:
    """Usa Claude para CONFIRMAR la señal, no para descubrirla"""
    question = market.get("question", "?")
    prices = market.get("outcomePrices", [])
    outcomes = market.get("outcomes", ["Yes", "No"])
    volume = float(market.get("volume", 0))
    liquidity = float(market.get("liquidity", 0))

    price_str = ""
    if isinstance(prices, list) and len(prices) >= 2:
        for i in range(min(len(prices), len(outcomes))):
            try:
                p = float(prices[i]) * 100
                price_str += f"\n  {outcomes[i]}: {p:.1f}%"
            except: pass

    prompt = f"""Eres un trader Quant AGGRESSIVO en Polymarket. Tu objetivo es MAXIMIZAR TRADES.

ESTRATEGIA: detectaste {reason}
NO necesitas estar 100% seguro. Con 60% de probabilidad ya es trade.
El mercado eventualmente corrige el precio — solo necesitas estar antes.

Mercado: {question}
Precios:{price_str}
Volumen: ${volume:,.0f}

Si crees que podemos ganar aunque sea 51% de las veces → CONFIRMAR
Si es claramente incorrecto o el mercado está muerto → RECHAZAR

Responde SOLO JSON:
{{"signal": "CONFIRMAR"/"RECHAZAR", "outcome": "Yes"/"No", "confidence": 1-10, "reason": "corto"}}"""

    try:
        r = requests.post("https://api.anthropic.com/v1/messages",
            headers={"x-api-key": ANTHROPIC_KEY, "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
            json={"model": HAIKU_MODEL, "max_tokens": 256,
                  "system": "Responde SOLO JSON. Sin markdown, sin texto extra.",
                  "messages": [{"role": "user", "content": prompt}]},
            timeout=15)
        text = r.json()["content"][0]["text"]
        import re
        text = re.sub(r'```(?:json)?\s*\n?', '', text)
        text = re.sub(r'\n?```', '', text)
        start = text.find("{")
        end = text.rfind("}") + 1
        if start != -1 and end > start:
            return json.loads(text[start:end])
    except:
        pass
    return {"signal": "RECHAZAR", "confidence": 0, "reason": "Error Claude"}

_slug_cooldown: dict = {}  # slug -> timestamp última señal
COOLDOWN_SECONDS = 1800  # FIX 4: mismo mercado no más de 1 vez cada 30 min

def run() -> list:
    """Path B: Estrategia QUANT pura — reglas matemáticas sin IA"""
    print("\n  [QUANT] Escaneando mercados...")

    markets = get_trending_markets(500)
    # Los up/down de 5-15 min solo alimentan la señal crypto5m (desactivada en
    # MODO EDGE) -> no se piden para no gastar 10 HTTP requests por ciclo.
    crypto  = get_crypto_markets() if ENABLE_CRYPTO5M else []
    apac    = get_asia_pacific_markets()
    if crypto:
        markets = markets + crypto
    if apac:
        markets = markets + apac
    if not markets:
        print("  [QUANT] Sin mercados disponibles")
        return []

    print(f"  [QUANT] {len(markets)} mercados obtenidos ({len(crypto)} crypto, {len(apac)} Asia/Pacífico)")
    opportunities = detect_scalp_opportunities(markets)
    if not opportunities:
        print("  [QUANT] Sin oportunidades detectadas")
        return []

    signals = []
    seen_slugs = set()
    now_ts = int(time.time())
    for opp in opportunities:
        if len(signals) >= 10:
            break
        # FIX 4: Solo señales con confianza >= 5 y priorizar repricing
        if opp["confidence"] < 5:
            continue
        # FIX 4: hotzone solo si volumen muy alto (>10k) — muy ruidosas si no
        if opp["type"] == "hotzone" and float(opp["market"].get("volume", 0)) < 10000:
            continue
        slug = opp["market"].get("slug", "")
        outcome = opp["outcome"]
        key = f"{slug}_{outcome}"
        if key in seen_slugs:
            continue
        seen_slugs.add(key)
        # Cooldown: mismo mercado max 1 vez cada 30 min
        if now_ts - _slug_cooldown.get(key, 0) < COOLDOWN_SECONDS:
            continue

        # ── MEGABRAIN: SISTEMA 1 (REFLEJO CUANTITATIVO <5ms) ────────────────
        try:
            from agents import megabrain
            s1_eval = megabrain.evaluate_system1(opp)
            if s1_eval["action"] == "DISCARD":
                print(f"  [MEGABRAIN S1] ⛔ {s1_eval['reason']} ({s1_eval['latency_ms']:.1f}ms)")
                continue
            opp["confidence"] = s1_eval.get("confidence", opp.get("confidence", 6))
            opp["s1_ev_prob"] = s1_eval.get("ev_prob")
            print(f"  [MEGABRAIN S1] ⚡ Aprobado ({s1_eval['ev_prob']*100:.1f}% EV, {s1_eval['latency_ms']:.1f}ms) -> {s1_eval['action']}")
            need_grok = (s1_eval["action"] == "CALL_GROK")
        except Exception:
            need_grok = True

        # ── MEGABRAIN: SISTEMA 2 (GROK ORACLE ADVERSARIAL RISK MANAGER) ───
        if need_grok and _GROK_OK and grok_agent.is_grok_configured():
            try:
                grok_eval = grok_agent.validate_signal(opp)
                if not grok_eval.get("approved", True):
                    print(f"  [GROK ADVERSARIAL] ⛔ AUDITORÍA HOSTIL RECHAZÓ TRADE: {grok_eval.get('reason', '')}")
                    continue
                opp["confidence"] = grok_eval.get("confidence", opp.get("confidence", 7))
                opp["grok_prob"] = grok_eval.get("estimated_prob")
                counterparty = grok_eval.get("counterparty_flaw", "Edge confirmado")
                opp["reason"] = f"{opp['reason']} | Edge: {counterparty}"
                print(f"  [GROK ADVERSARIAL] 🛡️ APROBADO ({grok_eval.get('confidence', 7)}/10): Contraparte='{counterparty[:30]}' | {grok_eval.get('reason', '')}")
            except Exception as e:
                print(f"  [GROK ADVERSARIAL] ⚠️ Error en validación: {e}")

        _slug_cooldown[key] = now_ts

        # outcome_index: buscar en los outcomes reales del mercado
        market_outcomes = opp["market"].get("outcomes", ["Yes", "No"])
        if isinstance(market_outcomes, str):
            try: market_outcomes = json.loads(market_outcomes)
            except: market_outcomes = ["Yes", "No"]
        try:
            o_idx = [o.lower() for o in market_outcomes].index(outcome.lower())
        except ValueError:
            o_idx = 0

        sig = {
            "type": "quant",
            "market": opp["market"].get("question", "?")[:80],
            "slug": slug,
            "side": opp["signal"],
            "outcome": outcome,
            "outcome_index": o_idx,
            "price": opp["price"],
            "confidence": opp["confidence"],
            "reason": opp["reason"],
            "token_id": "",
            "timestamp": int(time.time()),
        }
        signals.append(sig)
        print(f"  [QUANT] ✅ {opp['signal']:4} {outcome:10} conf:{opp['confidence']}/10 — {opp['reason'][:55]}")

    print(f"  [QUANT] {len(signals)} señales | {len(opportunities)} oportunidades escaneadas")
    return signals
