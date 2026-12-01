"""Resolution Sniper — Late Resolution Arbitrage & UMA Dispute Convergence

Estrategia cuantitativa de alta probabilidad para Polymarket:
1. Escanea mercados finalizados recientemente o que vencen en <48 horas.
2. Identifica tokens que cotizan con descuento (0.85$ a 0.97$) previo a la resolución a 1.00$.
3. Verifica la confirmación del hecho real con IA Bayesiana (DeepSeek / Grok / Claude).
4. Aplica filtro estricto de Valor Esperado (+EV) y control de spread del libro de órdenes (<4.0%).
"""

import os, sys, time, json, datetime, requests
from dotenv import load_dotenv

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

load_dotenv("config/.env", override=True)

GAMMA_API = "https://gamma-api.polymarket.com"
CLOB_API  = "https://clob.polymarket.com"

DEEPSEEK_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat").strip()

# Parámetros de Seguridad y Filtros Cuantitativos
MIN_VOLUME_USDC     = 2500.0   # Volumen mínimo acumulado
MIN_PRICE_DISCOUNT  = 0.82     # Precio mínimo de compra (18% descuento)
MAX_PRICE_DISCOUNT  = 0.965    # Precio máximo de compra (3.5% descuento mínimo previo a resolución 1.00$)
MAX_SPREAD_ALLOWED  = 0.035    # 3.5% spread máximo bid-ask
MIN_AI_PROBABILITY  = 0.93     # 93% probabilidad estimada mínima por la IA
MIN_EV_THRESHOLD    = 0.030    # +3.0% EV mínimo neto tras spread

EXCLUDED_KEYWORDS = [
    "temperature in", "chongqing", "taipei", "challenger", "itf ", "sub-20"
]

def _is_market_eligible(question: str, slug: str) -> bool:
    combined = f"{question} {slug}".lower()
    for kw in EXCLUDED_KEYWORDS:
        if kw in combined:
            return False
    return True


def fetch_clob_spread(token_id: str) -> tuple[float, float, float]:
    """Obtiene mejor bid, mejor ask y spread actual del CLOB de Polymarket."""
    if not token_id:
        return 0.0, 0.0, 1.0
    try:
        r_sell = requests.get(f"{CLOB_API}/price?token_id={token_id}&side=sell", timeout=3)
        r_buy  = requests.get(f"{CLOB_API}/price?token_id={token_id}&side=buy", timeout=3)

        # FIX 2026-11-05: side=buy -> mejor BID, side=sell -> mejor ASK (doc oficial CLOB)
        bid = float(r_buy.json().get("price", 0)) if r_buy.ok else 0.0
        ask = float(r_sell.json().get("price", 0)) if r_sell.ok else 0.0
        spread = round(ask - bid, 4) if (ask > 0 and bid > 0) else 0.015
        return bid, ask, spread
    except Exception:
        return 0.0, 0.0, 0.03


def verify_with_deepseek(market_q: str, outcome: str, price: float, end_date: str) -> dict:
    """Evalúa con DeepSeek si el hecho ya ocurrió o está prácticamente decidido (>92% prob)."""
    # INTEGRACIÓN 2026-11-05: Claude (con búsqueda web) + Grok en consenso, antes que DeepSeek
    if os.getenv("LLM_VERIFIER", "consensus").lower() in ("consensus", "claude", "grok"):
        try:
            from agents.llm_consensus import verify_resolution
            res = verify_resolution(market_q, outcome, price, end_date)
            print(f"  [LLM-Consensus] {'✅' if res['approved'] else '⛔'} {res['summary'][:140]}")
            return res
        except Exception as _llm_e:
            print(f"  [LLM-Consensus] error: {_llm_e} — paso a DeepSeek")
    if not DEEPSEEK_KEY:
        # FIX 2026-11-05: antes aprobaba TODO con prob=0.96 inventada. Ahora rechaza salvo override explícito.
        if os.getenv("SNIPER_ALLOW_NO_LLM", "false").lower() in ("true", "1", "yes"):
            return {"approved": True, "prob": 0.96, "ev_pct": round((1.0 - price)*100, 1), "confidence": 8, "summary": "Aprobado sin LLM (override)"}
        return {"approved": False, "prob": 0.0, "ev_pct": 0.0, "confidence": 0, "summary": "Rechazado: sin DEEPSEEK_API_KEY"}

    headers = {
        "Authorization": f"Bearer {DEEPSEEK_KEY}",
        "Content-Type": "application/json"
    }

    system_prompt = (
        "Eres un árbitro cuantitativo de mercados de predicción en Polymarket. "
        "Tu misión es evaluar si un resultado ('outcome') es un hecho ya consumado en la realidad "
        "o con una certeza estadística abrumadora (>92%) en base a la fecha de finalización y el mercado. "
        "Responde EXCLUSIVAMENTE un objeto JSON sin bloques markdown."
    )

    user_prompt = f"""MERCADO: "{market_q}"
FECHA FIN DEL EVENTO: {end_date}
OUTCOME PROPUESTO: Comprar "{outcome}" a ${price:.3f} (payout al resolver = $1.00)

Responde EXACTAMENTE este JSON:
{{
  "is_concluded_or_certain": true,
  "real_probability": 0.98,
  "recommendation": "SNIPE",
  "confidence": 9,
  "summary": "Breve justificacion de 1 frase"
}}
"""

    payload = {
        "model": DEEPSEEK_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        "temperature": 0.1,
        "max_tokens": 120
    }

    try:
        r = requests.post("https://api.deepseek.com/chat/completions", headers=headers, json=payload, timeout=7)
        if r.ok:
            content = r.json()["choices"][0]["message"]["content"].strip()
            if "{" in content and "}" in content:
                json_str = content[content.find("{"):content.rfind("}")+1]
                data = json.loads(json_str)
                prob = float(data.get("real_probability", 0.5))
                is_certain = bool(data.get("is_concluded_or_certain", False))
                rec = str(data.get("recommendation", "")).upper()
                conf = int(data.get("confidence", 5))

                ev = (prob * (1.00 - price)) - ((1.00 - prob) * price)
                ev_pct = round(ev * 100, 2)

                approved = (rec == "SNIPE") and is_certain and (prob >= MIN_AI_PROBABILITY) and (ev >= MIN_EV_THRESHOLD)

                return {
                    "approved": approved,
                    "prob": prob,
                    "ev": ev,
                    "ev_pct": ev_pct,
                    "confidence": conf,
                    "summary": data.get("summary", ""),
                }
    except Exception as e:
        return {"approved": False, "reason": f"Error DeepSeek: {e}"}

    return {"approved": False, "reason": "No concluyente"}


_TERMINAL_SLUG_CACHE = {}


def scan_terminal_crypto_snipes() -> list:
    """
    Escáner de Ultra-Alta Precisión y Cero Latencia para Mercados Terminales 5M/15M de Cripto (BTC, ETH, SOL):
    1. Calcula matemáticamente los slugs para los buckets actuales y próximos de 5m y 15m (0 llamadas API).
    2. Comprueba el tiempo restante directamente desde el timestamp del slug (20s a 180s).
    3. Si está en ventana, comprueba la kline spot en Binance contra el precio de apertura.
    4. Si el gap supera el umbral estadístico (>0.035% BTC, >0.045% ETH, >0.060% SOL),
       obtiene los tokens (cacheados) y consulta el CLOB.
    5. Si el Ask cotiza con descuento (0.45$ a 0.915$), genera señal inmediata de Terminal Snipe (+9% a +122% ROI).
    """
    global _TERMINAL_SLUG_CACHE
    from agents.clock import now as _clock_now   # 2026-11-05: hora del servidor, no la del PC
    now = _clock_now()
    now_int = int(now)
    candidates = []

    symbol_map = {"btc": "BTCUSDT", "eth": "ETHUSDT", "sol": "SOLUSDT"}
    threshold_map = {"btc": 0.075, "eth": 0.090, "sol": 0.120}
    BINANCE = "https://api.binance.com/api/v3"

    from agents.proxy_helper import get_proxies
    PROXIES = get_proxies()

    # Generar slugs deterministas para la vela ACTUAL en curso (cur_b = inicio de la vela)
    # y calcular la expiración exacta (expiry_ts = cur_b + sec)
    slugs = []
    for sec, tf in [(300, "5m"), (900, "15m")]:
        start_ts = (now_int // sec) * sec
        expiry_ts = start_ts + sec
        rem_sec = expiry_ts - now

        # FILTRO CERO LATENCIA: Solo evaluar si estamos en la recta final de la vela en curso
        # Para 5m: últimos 20s a 85s. Para 15m: últimos 30s a 150s.
        # FILTRO CERO LATENCIA OPTIMIZADO: Recta final segura (15s a 45s)
        min_win = 15 if sec == 300 else 25
        max_win = 45 if sec == 300 else 90
        if not (min_win <= rem_sec <= max_win):
            continue

        for asset in ["btc", "eth", "sol"]:
            slugs.append((f"{asset}-updown-{tf}-{start_ts}", asset, tf, start_ts, expiry_ts, rem_sec))

    for slug, asset, tf, start_ts, expiry_ts, rem_sec in slugs:
        symbol = symbol_map[asset]
        min_gap = threshold_map[asset] * (0.85 if rem_sec <= 45 else 1.15)

        try:
            # 1. Comprobación de Gap en Binance contra la apertura de esta vela exacta
            r_k = requests.get(f"{BINANCE}/klines", params={"symbol": symbol, "interval": tf, "limit": 2}, timeout=1.8)
            if not r_k.ok:
                continue
            klines = r_k.json()
            target_k = None
            for k in klines:
                if int(k[0]) // 1000 == start_ts:
                    target_k = k
                    break
            if not target_k and klines:
                target_k = klines[-1]

            open_p = float(target_k[1])
            cur_p = float(target_k[4])
            gap_pct = (cur_p - open_p) / open_p * 100

            if abs(gap_pct) < min_gap:
                continue

            # FILTRO ANTI-WHIPSAW: Si faltan >50s, exigir mayor gap (+35%) para evitar falsas mechas
            if rem_sec > 50 and abs(gap_pct) < (min_gap * 1.35):
                continue

            # FACTOR DE SIZING DINÁMICO:
            # Convicción máxima (gap >= 1.8x o recta final <= 35s) -> 1.0 (Full $12)
            # Convicción moderada -> 0.55 (~$6.60)
            size_factor = 1.0 if (abs(gap_pct) >= (min_gap * 1.8) or rem_sec <= 35) else 0.55

            winning_outcome = "Up" if cur_p >= open_p else "Down"

            # 2. Obtener tokens (desde cache local o 1 única petición a Gamma vía proxy)
            m_info = _TERMINAL_SLUG_CACHE.get(slug)
            if not m_info:
                try:
                    r_g = requests.get(f"{GAMMA_API}/events?slug={slug}", proxies=PROXIES, timeout=3.0)
                    if not r_g.ok or not r_g.json():
                        r_g = requests.get(f"{GAMMA_API}/markets?slug={slug}", proxies=PROXIES, timeout=3.0)
                    if r_g.ok and r_g.json():
                        ev_data = r_g.json()[0]
                        m_data = ev_data.get("markets", [{}])[0] if "markets" in ev_data else ev_data
                        tokens = m_data.get("clobTokenIds", [])
                        if isinstance(tokens, str):
                            tokens = json.loads(tokens)
                        if len(tokens) == 2:
                            m_info = {
                                "token_yes": tokens[0],
                                "token_no": tokens[1],
                                "question": m_data.get("question", slug),
                                "closed": m_data.get("closed", False),
                                "active": m_data.get("active", True),
                                "slug": slug,
                                "expiry_ts": expiry_ts
                            }
                            _TERMINAL_SLUG_CACHE[slug] = m_info
                except Exception:
                    pass

            if not m_info or m_info.get("closed") or not m_info.get("active", True):
                continue

            win_token = m_info["token_yes"] if winning_outcome == "Up" else m_info["token_no"]
            win_idx = 0 if winning_outcome == "Up" else 1

            # 3. Consultar Ask del token ganador en Polymarket CLOB
            # FIX 2026-11-05: side=SELL = mejor ASK real (antes leía el bid y subestimaba el coste de entrada)
            from agents import ws_feeds
            ws_feeds.watch([m_info["token_yes"], m_info["token_no"]])
            _top = ws_feeds.get_top(win_token, max_age=2.0)
            if _top and _top[1]:
                ask_price = float(_top[1])            # ask en tiempo real (WebSocket)
            else:
                r_c = requests.get(f"{CLOB_API}/price?token_id={win_token}&side=sell", timeout=1.8)
                if not r_c.ok:
                    continue
                ask_price = float(r_c.json().get("price", 1.0) or 1.0)

            # Rango rentable: desde 0.45$ (captura reversión con +100% ROI) hasta 0.915$
            # Rango rentable: desde 0.45$ (captura reversi?n con +100% ROI) hasta 0.94$ en recta final (ROI +6.4% con 96% EV)
            # TECHO ESTRICTO: Max 0.88$ para preservar un ratio Riesgo/Beneficio favorable
            # INTEGRACIÓN 2026-11-05: probabilidad CALCULADA (gap, tiempo, volatilidad 1s, comisión)
            # en lugar del 90% fijo. Ver agents/late_entry_model.py y claves LE_* en .env
            from agents.late_entry_model import evaluate_late_entry
            # INTEGRACIÓN: Chainlink RTDS = el precio con el que se RESUELVE el mercado
            m_open, m_cur, basis = open_p, cur_p, None
            _cl_sym = f"{asset}/usd"
            _cl_cur = ws_feeds.chainlink_price(_cl_sym)
            _cl_open = ws_feeds.chainlink_open(_cl_sym, start_ts)
            if _cl_cur and _cl_open:
                if (_cl_cur >= _cl_open) != (cur_p >= open_p):
                    print(f"  [LateEntry] ⛔ {slug}: Chainlink y Binance no coinciden en el lado — skip")
                    continue
                m_open, m_cur = _cl_open, _cl_cur
                basis = float(os.getenv("LE_BASIS_BPS_CHAINLINK", "0.3"))
            le = evaluate_late_entry(symbol, m_open, m_cur, rem_sec, ask_price, winning_outcome,
                                     token_id=win_token, basis_bps=basis)
            le["src"] = "chainlink" if basis is not None else "binance"
            if not le["ok"]:
                if le.get("log_skip", True):
                    print(f"  [LateEntry] skip {slug} {winning_outcome}: {le.get('why','')}")
            if le["ok"]:
                roi_pct = round((1.00 - ask_price) / ask_price * 100, 2)
                ev_pct = round(le["edge"] * 100, 2)
                size_factor = le["size_factor"]
                print(f"  [LateEntry] ✅ [{le['src']}] {le['why']} size_factor={size_factor}")

                print(f"\n  🎯⚡ [TERMINAL SNIPE DETECTADO]: {m_info.get('question', slug)}")
                print(f"    Ganador Binance: {symbol} {winning_outcome} (gap: {gap_pct:+.3f}%, {rem_sec:.0f}s restantes)")
                print(f"    Ask CLOB: ${ask_price:.3f} -> Retorno esperado: +{roi_pct}% (+{ev_pct}% EV)")

                candidates.append({
                    "type": "resolution_snipe",
                    "terminal_snipe": True,
                    "market": m_info.get("question", slug),
                    "slug": slug,
                    "token_id": win_token,
                    "outcome": winning_outcome,
                    "outcome_index": win_idx,
                    "price": ask_price,
                    "confidence": 10,
                    "ev_pct": ev_pct,
                    "roi_pct": roi_pct,
                    "seconds_left": round(rem_sec, 1),
                    "size_factor": size_factor,
                    "reason": f"TERMINAL SNIPE: {symbol} {winning_outcome} (gap {gap_pct:+.2f}%, {rem_sec:.0f}s left) @ ${ask_price:.3f} (+{roi_pct}% ROI)"
                })
        except Exception:
            pass

    return candidates


def scan_resolution_snipes(max_candidates: int = 15, verify_ai: bool = True) -> list:
    """Escanea Polymarket en busca de oportunidades de Resolution Sniping."""
    # Prioridad 1: Terminal Sniping Crypto 5M/15M (Tiempo Real con Binance)
    try:
        terminal_snipes = scan_terminal_crypto_snipes()
        if terminal_snipes:
            return terminal_snipes
    except Exception as _e_ts:
        print(f"  [ResolutionSniper] Error scan_terminal: {_e_ts}")

    # Si es ciclo rápido sin IA (invocado desde scalper), salir inmediatamente
    if not verify_ai:
        return []

    now = datetime.datetime.now(datetime.timezone.utc)
    min_date_str = (now - datetime.timedelta(days=2)).strftime("%Y-%m-%d")
    max_date_str = (now + datetime.timedelta(days=5)).strftime("%Y-%m-%d")

    url = (f"{GAMMA_API}/events?limit=150&active=true&closed=false"
           f"&end_date_min={min_date_str}&end_date_max={max_date_str}")

    candidates = []
    ai_eval_count = 0
    try:
        r = requests.get(url, timeout=12)
        if not r.ok:
            return []
        events = r.json() or []
    except Exception as e:
        print(f"[ResolutionSniper] Error conectando a Gamma API: {e}")
        return []

    for ev in events:
        ev_title = ev.get("title", "")
        ev_end = ev.get("endDate", "")
        ev_slug = ev.get("slug", "")
        ev_vol = float(ev.get("volume", 0) or 0)

        if not _is_market_eligible(ev_title, ev_slug):
            continue

        markets = ev.get("markets", [])
        for m in markets:
            q = m.get("question", "")
            vol = float(m.get("volumeNum") or m.get("volume") or ev_vol)
            if vol < MIN_VOLUME_USDC:
                continue

            m_end = str(m.get("endDate") or ev_end or "")
            if m_end:
                m_date = m_end.split("T")[0]
                if m_date > max_date_str:
                    continue  # descartar mercados que vencen más allá de 3 días

            outcomes = m.get("outcomes", [])
            if isinstance(outcomes, str):
                try: outcomes = json.loads(outcomes)
                except: outcomes = []

            prices = m.get("outcomePrices", [])
            if isinstance(prices, str):
                try: prices = json.loads(prices)
                except: prices = []

            clob_tokens = m.get("clobTokenIds", [])
            if isinstance(clob_tokens, str):
                try: clob_tokens = json.loads(clob_tokens)
                except: clob_tokens = []

            for i, p in enumerate(prices):
                try:
                    p_fl = float(p)
                except:
                    continue

                if MIN_PRICE_DISCOUNT <= p_fl <= MAX_PRICE_DISCOUNT:
                    outcome_name = outcomes[i] if i < len(outcomes) else "Yes"
                    token_id = str(clob_tokens[i]) if i < len(clob_tokens) else ""

                    bid, ask, spread = fetch_clob_spread(token_id)
                    if spread > MAX_SPREAD_ALLOWED and ask > 0 and bid > 0:
                        continue

                    effective_price = ask if (ask > 0 and ask <= MAX_PRICE_DISCOUNT) else p_fl

                    discount_pct = round((1.00 - effective_price) * 100, 1)
                    roi_pct = round(((1.00 - effective_price) / effective_price) * 100, 2)

                    candidate = {
                        "type": "resolution_snipe",
                        "event_title": ev_title,
                        "question": q,
                        "slug": m.get("slug") or ev_slug,
                        "end_date": ev_end,
                        "outcome": outcome_name,
                        "outcome_index": i,
                        "token_id": token_id,
                        "price": effective_price,
                        "bid": bid,
                        "ask": ask,
                        "spread": spread,
                        "discount_pct": discount_pct,
                        "potential_roi": roi_pct,
                        "volume": vol,
                    }

                    if verify_ai:
                        ai_eval_count += 1
                        ai_eval = verify_with_deepseek(q, outcome_name, effective_price, ev_end)
                        candidate["ai_eval"] = ai_eval
                        if ai_eval.get("approved"):
                            candidate["confidence"] = ai_eval.get("confidence", 8)
                            candidate["ev_pct"] = ai_eval.get("ev_pct", roi_pct)
                            candidate["reason"] = f"Snipe +{ai_eval.get('ev_pct')}% EV | {ai_eval.get('summary')}"
                            candidates.append(candidate)
                        if ai_eval_count >= 3:
                            return candidates
                    else:
                        candidates.append(candidate)

                    if len(candidates) >= max_candidates:
                        return candidates

    return candidates


def get_snipe_signals() -> list:
    """Función de entrada para el motor principal (compatible con el bot)."""
    return scan_resolution_snipes(max_candidates=5, verify_ai=True)


if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  POLY-GROK: ESCÁNER DE RESOLUTION SNIPING & ARBITRAJE DE CIERRE")
    print(f"  Fecha/Hora UTC: {datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 70)
    print("Buscando oportunidades activas con descuento y alta probabilidad...\n")

    results = scan_resolution_snipes(max_candidates=5, verify_ai=True)

    if not results:
        print("No se encontraron oportunidades que cumplan todos los filtros estrictos.")
    else:
        print(f"Se han validado {len(results)} oportunidades con valor esperado positivo (+EV):\n")
        for idx, r in enumerate(results, 1):
            print(f"[{idx}] {r['question']}")
            print(f"    Outcome: {r['outcome']} @ ${r['price']:.3f}  (Spread: {r['spread']*100:.1f}%)")
            print(f"    Descuento: {r['discount_pct']}%  |  Retorno al Resolver: +{r['potential_roi']}%")
            if "ai_eval" in r:
                ai = r["ai_eval"]
                print(f"    IA Prob: {ai.get('prob', 0)*100:.1f}%  |  EV Neto: +{ai.get('ev_pct')}%  |  Conf: {ai.get('confidence')}/10")
                print(f"    Dictamen: {ai.get('summary')}")
            print("-" * 70)
