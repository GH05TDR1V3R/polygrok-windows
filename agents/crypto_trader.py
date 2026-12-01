"""Crypto Trader — Estrategia BTC/ETH/SOL 5M como el bot del video"""
import requests, json, time, os
from agents.crypto_signals import get_signals, kelly_size, get_win_prob

try:
    from agents.kronos_predictor import evaluate_kronos_forecast
    _KRONOS_AVAILABLE = True
except Exception:
    _KRONOS_AVAILABLE = False

GAMMA = "https://gamma-api.polymarket.com"

# Slugs de mercados 5M por asset — el timestamp cambia cada 5 min
ASSET_SLUGS = {
    "btc":  "btc-updown-5m",
    "eth":  "eth-updown-5m",
    "sol":  "sol-updown-5m",
    "xrp":  "xrp-updown-5m",
    "bnb":  "bnb-updown-5m",
}

_market_cache = {}
_market_ts    = 0
MARKET_CACHE  = 30  # refrescar mercados cada 30s
_TRADED_SLUGS = set()


def get_late_window_status() -> dict:
    """Devuelve el estado de la ventana actual de 5 minutos (RetroValix Timing Radar)."""
    now_ts = int(time.time())
    bucket_5m = (now_ts // 300) * 300
    elapsed = now_ts - bucket_5m
    remaining = 300 - elapsed

    if elapsed < 180:
        zone = "MONITORING"
        label = f"En espera ({180 - elapsed}s para Golden Window)"
        color = "#00f3ff"
    elif elapsed <= 270:
        zone = "GOLDEN_WINDOW"
        label = f"⚡ GOLDEN WINDOW ACTIVA ({270 - elapsed}s restantes)"
        color = "#ff007f"
    else:
        zone = "EXPIRY_FREEZE"
        label = f"🛑 EXPIRY FREEZE ({300 - elapsed}s para nuevo bucket)"
        color = "#ff3355"

    return {
        "bucket_ts": bucket_5m,
        "elapsed_s": elapsed,
        "remaining_s": remaining,
        "progress_pct": round((elapsed / 300.0) * 100, 1),
        "zone": zone,
        "label": label,
        "color": color,
        "golden_active": (180 <= elapsed <= 270)
    }


def get_active_5m_markets() -> dict:
    """Obtiene los mercados 5M/15M activos ahora mismo calculando el slug por bucket temporal."""
    global _market_cache, _market_ts
    now = time.time()
    if now - _market_ts < MARKET_CACHE and _market_cache:
        return _market_cache

    active = {}
    ts = int(now)
    for tf, sec in (("5m", 300), ("15m", 900)):
        bucket = (ts // sec) * sec
        buckets_to_try = [bucket]
        if (bucket + sec - ts) < 45:
            buckets_to_try.append(bucket + sec)

        for b in buckets_to_try:
            for asset, prefix in ASSET_SLUGS.items():
                if asset in active:
                    continue
                slug = f"{asset}-updown-{tf}-{b}"
                try:
                    r = requests.get(f"{GAMMA}/markets?slug={slug}", timeout=5)
                    if not r.ok:
                        continue
                    markets = r.json() or []
                    for m in markets:
                        if m.get("closed") or not m.get("active", True):
                            continue
                        prices = m.get("outcomePrices", "[]")
                        if isinstance(prices, str):
                            prices = json.loads(prices)
                        outcomes = m.get("outcomes", '["Up","Down"]')
                        if isinstance(outcomes, str):
                            outcomes = json.loads(outcomes)
                        liq = float(m.get("liquidity", 0) or 0)
                        if liq < 100:
                            continue
                        clob_tokens = m.get("clobTokenIds", [])
                        if isinstance(clob_tokens, str):
                            clob_tokens = json.loads(clob_tokens)

                        active[asset] = {
                            "slug":     slug,
                            "question": m.get("question", ""),
                            "outcomes": outcomes,
                            "prices":   [float(p) for p in prices],
                            "liquidity": liq,
                            "clobTokenIds": clob_tokens,
                            "bucket":   b,
                            "sec":      sec,
                            "tf":       tf,
                        }
                        break
                except Exception:
                    continue

    _market_cache = active
    _market_ts    = now
    return active


def run(usdc_balance: float) -> list:
    """
    Estrategia 5M: señales crypto → mercados Polymarket → órdenes.
    Retorna lista de señales lista para ejecutar.
    """
    print("\n  [CRYPTO5M] Escaneando mercados 5M...")

    signals  = get_signals()
    markets  = get_active_5m_markets()

    if not signals:
        print("  [CRYPTO5M] Sin datos de precio crypto")
        return []
    if not markets:
        print("  [CRYPTO5M] Sin mercados 5M activos")
        return []

    print(f"  [CRYPTO5M] {len(signals)} assets | {len(markets)} mercados activos")

    trades = []
    now_ts = int(time.time())

    for asset, sig in signals.items():
        if asset not in markets:
            continue

        market    = markets[asset]
        slug      = market["slug"]
        sec_total = market.get("sec", 300)
        bucket_ts = market.get("bucket", (now_ts // sec_total) * sec_total)
        elapsed_s = now_ts - bucket_ts
        rem_s     = sec_total - elapsed_s

        # ── 1. FILTRO RETROVALIX: LATE-WINDOW EXECUTION (180s - 270s en 5M) ──
        if sec_total == 300:
            if elapsed_s < 180:
                print(f"  [CRYPTO5M][LATE-WINDOW] ⏳ En espera {asset.upper()}: vela en {elapsed_s}s/300s (Golden Window activa en {180-elapsed_s}s)")
                continue
            elif elapsed_s > 270:
                print(f"  [CRYPTO5M][LATE-WINDOW] 🛑 Expiry Freeze {asset.upper()}: vela en {elapsed_s}s/300s (Restan {rem_s}s, riesgo de liquidacion)")
                continue
            else:
                print(f"  [CRYPTO5M][GOLDEN WINDOW] ⚡ VENTANA DORADA {asset.upper()}: vela en {elapsed_s}s/300s (Zona de alta probabilidad)")

        # ── 2. FILTRO RETROVALIX: ANTI-OVERTRADING (Max 1 trade por ventana) ──
        if slug in _TRADED_SLUGS:
            print(f"  [CRYPTO5M][ANTI-OVERTRADING] 🔒 {asset.upper()} ya operado en este bucket ({slug}). Skip.")
            continue

        # ── 3. FILTRO RETROVALIX: STRIKE PRICE DISPLACEMENT (Evitar velas planas) ──
        strike_diff = sig.get("strike_diff_pct", 0.0)
        if abs(strike_diff) < 0.08:
            print(f"  [CRYPTO5M][STRIKE GATE] ⚠️ Desplazamiento insuficiente en {asset.upper()} ({strike_diff:+.3f}% < ±0.08%). Vela plana sin inercia.")
            continue

        direction = sig["direction"]   # "Up" o "Down"
        conf     = sig["confidence"]
        rsi5     = sig["rsi_5m"]
        rsi1h    = sig["rsi_1h"]
        price_c  = sig["price"]
        score    = sig["score"]

        if conf < 6:
            continue

        # Buscar el outcome correcto
        outcomes   = market["outcomes"]
        prices     = market["prices"]
        token_ids  = market["clobTokenIds"]

        try:
            idx = [o.lower() for o in outcomes].index(direction.lower())
        except ValueError:
            idx = 0

        if idx >= len(prices) or idx >= len(token_ids):
            continue

        entry_price = prices[idx]
        token_id    = str(token_ids[idx])

        # Solo entrar si precio razonable (10%-90%)
        if not (0.10 <= entry_price <= 0.90):
            continue

        reason = sig.get("reason", f"Score={score:+d}") + f" [conf={conf}]"

        # ── KRONOS 12B FOUNDATION MODEL GATE & BOOST ──
        enable_kronos = os.getenv("ENABLE_KRONOS_AI", "true").lower() in ("true", "1", "yes")
        if _KRONOS_AVAILABLE and enable_kronos:
            try:
                k_res = evaluate_kronos_forecast(asset, timeframe="5m", sample_count=20)
                if k_res.get("ok"):
                    disp = k_res.get("dispersion_pct", 0.0)
                    p_up = k_res.get("p_up", 0.5)
                    p_down = k_res.get("p_down", 0.5)
                    regime = k_res.get("regime", "")
                    k_lat = k_res.get("latency_s", 0.0)

                    # 1. Filtro Natalie Fort: Veto por Dispersión de Abanico (Choppy Noise / Whipsaw)
                    if regime == "CHOPPY_HIGH_VARIANCE" or disp >= 0.28:
                        print(f"  [CRYPTO5M][KRONOS VETO] 🛑 Veto {asset.upper()}: Abanico disperso ({disp:.2f}% >= 0.28%) -> Mercado errático ({k_lat}s)")
                        continue

                    # 2. Veto por Contradicción Directa Fuerte
                    if direction.lower() == "up" and p_down >= 0.68:
                        print(f"  [CRYPTO5M][KRONOS VETO] ⚠️ Contradicción {asset.upper()}: Quant dice UP pero Kronos proyecta DOWN ({p_down*100:.0f}%, disp={disp:.2f}%)")
                        continue
                    elif direction.lower() == "down" and p_up >= 0.68:
                        print(f"  [CRYPTO5M][KRONOS VETO] ⚠️ Contradicción {asset.upper()}: Quant dice DOWN pero Kronos proyecta UP ({p_up*100:.0f}%, disp={disp:.2f}%)")
                        continue

                    # 3. Confluencia y Boost de Confianza
                    if direction.lower() == "up" and p_up >= 0.65:
                        conf = min(10, max(conf, 8) + (1 if p_up >= 0.75 else 0))
                        reason += f" | Kronos 12B Confluencia UP ({p_up*100:.0f}%, disp={disp:.2f}%, {k_lat}s)"
                        print(f"  [CRYPTO5M][KRONOS BOOST] 🚀 {asset.upper()} Confluencia Alcista: P(UP)={p_up*100:.0f}%, conf={conf}/10")
                    elif direction.lower() == "down" and p_down >= 0.65:
                        conf = min(10, max(conf, 8) + (1 if p_down >= 0.75 else 0))
                        reason += f" | Kronos 12B Confluencia DOWN ({p_down*100:.0f}%, disp={disp:.2f}%, {k_lat}s)"
                        print(f"  [CRYPTO5M][KRONOS BOOST] 🚀 {asset.upper()} Confluencia Bajista: P(DOWN)={p_down*100:.0f}%, conf={conf}/10")
                    else:
                        reason += f" | Kronos Neutral ({p_up*100:.0f}%U/{p_down*100:.0f}%D, disp={disp:.2f}%)"
            except Exception as _k_err:
                print(f"  [CRYPTO5M][KRONOS] ⚠️ Error en filtro Kronos {asset}: {_k_err}")

        win_prob = get_win_prob(conf)
        size     = kelly_size(win_prob, usdc_balance)

        trades.append({
            "type":     "crypto5m",
            "asset":    asset.upper(),
            "market":   market["question"][:60],
            "slug":     market["slug"],
            "side":     "BUY",
            "outcome":  direction,
            "outcome_index": idx,
            "price":    round(entry_price, 3),
            "size":     size,
            "confidence": conf,
            "token_id": token_id,
            "reason":   reason,
            "win_prob": round(win_prob, 3),
            "window_elapsed_s": elapsed_s,
            "strike_diff_pct": strike_diff
        })
        _TRADED_SLUGS.add(slug)
        if len(_TRADED_SLUGS) > 50:
            _TRADED_SLUGS.pop()

        print(f"  [CRYPTO5M] {asset.upper()} {direction:4} @ {entry_price:.3f} "
              f"conf={conf}/10 kelly=${size:.2f}  {reason}")

    print(f"  [CRYPTO5M] {len(trades)} señales generadas")
    return trades
