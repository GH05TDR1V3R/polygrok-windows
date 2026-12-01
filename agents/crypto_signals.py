"""Crypto Signals — Algoritmo Quant EMA Direction + Aceleración RSI (ΔRSI)

Estrategia cuantitativa de alta frecuencia inspirada en sistemas institucionales de Polymarket:
1. EMA(20) establece el sesgo direccional estricto (Trend Anchor):
   - Precio > EMA(20) -> Solo compras UP (prohibido cortos).
   - Precio < EMA(20) -> Solo compras DOWN (prohibido largos).
2. RSI(14) mide la fuerza y aceleración detrás de la dirección:
   - UP: RSI > 50 AND ΔRSI > 0 (impulso acelerando al alza).
   - DOWN: RSI < 50 AND ΔRSI < 0 (impulso debilitando a la baja).
3. Confluencia multi-EMA: EMA(9) vs EMA(20) confirma el impulso.
4. Filtro de Divergencia y Rango: Si precio y RSI discrepan o están en rango, descarta la operación.
"""

import requests, time, sys

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

BINANCE = "https://api.binance.com/api/v3"

ASSETS = {
    "btc":  "BTCUSDT",
    "eth":  "ETHUSDT",
    "sol":  "SOLUSDT",
    "xrp":  "XRPUSDT",
    "bnb":  "BNBUSDT",
    "ada":  "ADAUSDT",
    "doge": "DOGEUSDT",
}

_price_cache = {}
_cache_ts    = 0
CACHE_SEC    = 10  # Refrescar cada 10 segundos


def _fetch_klines(symbol: str, interval: str = "5m", limit: int = 60) -> list:
    try:
        r = requests.get(f"{BINANCE}/klines",
            params={"symbol": symbol, "interval": interval, "limit": limit},
            timeout=8)
        return r.json() if r.ok else []
    except Exception:
        return []


def _calc_rsi_series(closes: list, period: int = 14) -> list:
    """Calcula la serie histórica de RSI para medir aceleración (pendiente / delta)."""
    if len(closes) < period + 1:
        return [50.0] * len(closes)

    rsi_vals = [50.0] * period
    gains = [max(closes[i] - closes[i-1], 0) for i in range(1, len(closes))]
    losses = [max(closes[i-1] - closes[i], 0) for i in range(1, len(closes))]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(closes)):
        diff = closes[i] - closes[i-1]
        gain = max(diff, 0)
        loss = max(-diff, 0)

        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period

        if avg_loss == 0:
            rsi = 100.0
        else:
            rs = avg_gain / avg_loss
            rsi = round(100 - (100 / (1 + rs)), 2)
        rsi_vals.append(rsi)

    return rsi_vals


def _ema(closes: list, period: int) -> float:
    k = 2 / (period + 1)
    res = closes[0]
    for val in closes[1:]:
        res = val * k + res * (1 - k)
    return res


def _ema_series(values: list, period: int) -> list:
    k = 2 / (period + 1)
    res = [values[0]]
    for v in values[1:]:
        res.append(v * k + res[-1] * (1 - k))
    return res


def _calc_macd_series(closes: list):
    """Calcula MACD (12, 26, 9) y Signal Line según especificación Quant institucional."""
    if len(closes) < 26:
        zeros = [0.0] * len(closes)
        return zeros, zeros, zeros
    ema12 = _ema_series(closes, 12)
    ema26 = _ema_series(closes, 26)
    macd = [e12 - e26 for e12, e26 in zip(ema12, ema26)]
    signal = _ema_series(macd, 9)
    hist = [m - s for m, s in zip(macd, signal)]
    return macd, signal, hist


def get_signals() -> dict:
    """
    Devuelve señales con el sistema Quant EMA + Aceleración RSI (ΔRSI) + MACD Momentum & Volumen.
    Inspirado en el algoritmo Quant Grok Desk ($1,891/día Polymarket):
    - MACD = EMA(12) - EMA(26) detecta inflexión de impulso anticipado a los ticks
    - Signal Line = EMA(9) del MACD confirma si el impulso es estadísticamente relevante
    - Volumen valida que la ruptura tenga liquidez institucional
    """
    global _price_cache, _cache_ts
    now = time.time()
    if now - _cache_ts < CACHE_SEC and _price_cache:
        return _price_cache

    signals = {}
    for asset, symbol in ASSETS.items():
        try:
            k5 = _fetch_klines(symbol, "5m", 60)
            if not k5:
                continue

            closes_5m = [float(k[4]) for k in k5]
            vols_5m   = [float(k[5]) for k in k5]
            price     = closes_5m[-1]
            open_5m   = float(k5[-1][1])
            candle_bull = price > open_5m

            # Contexto 1H
            k1h = _fetch_klines(symbol, "1h", 20)
            closes_1h = [float(k[4]) for k in k1h] if k1h else closes_5m
            rsi_1h_series = _calc_rsi_series(closes_1h, 14)
            rsi_1h = rsi_1h_series[-1] if rsi_1h_series else 50.0

            # 1. Medias Exponenciales (Dirección a corto plazo)
            ema9  = _ema(closes_5m, 9)
            ema20 = _ema(closes_5m, 20)

            # 2. RSI Dinámico y Aceleración (ΔRSI)
            rsi_series  = _calc_rsi_series(closes_5m, 14)
            rsi_current = rsi_series[-1]
            rsi_prev    = rsi_series[-2]
            delta_rsi   = round(rsi_current - rsi_prev, 2)

            # 3. MACD Momentum Engine (12, 26, 9)
            macd_s, signal_s, hist_s = _calc_macd_series(closes_5m)
            macd_curr   = macd_s[-1]
            signal_curr = signal_s[-1]
            hist_curr   = hist_s[-1]
            macd_prev   = macd_s[-2]
            signal_prev = signal_s[-2]
            macd_gap    = abs(macd_curr - signal_curr)

            bullish_cross = macd_prev <= signal_prev and macd_curr > signal_curr
            bearish_cross = macd_prev >= signal_prev and macd_curr < signal_curr

            # 4. Filtro de Volumen Institucional
            vol_avg20 = sum(vols_5m[-20:]) / 20 if len(vols_5m) >= 20 else sum(vols_5m) / len(vols_5m)
            vol_ratio = round(vols_5m[-1] / max(vol_avg20, 0.0001), 2)
            vol_surge = vol_ratio >= 1.20

            price_above_ema20 = price > ema20
            price_below_ema20 = price < ema20

            pct_3 = (closes_5m[-1] - closes_5m[-4]) / closes_5m[-4] * 100 if len(closes_5m) >= 4 else 0

            score = 0
            reasons = []

            # ── CONFIGURACIÓN ALCISTA (UP) ──
            if price_above_ema20 and rsi_current > 50 and delta_rsi > 0.3:
                score += 3
                reasons.append(f"PRECIO>EMA20 (${price:.2f}>${ema20:.2f})")
                reasons.append(f"RSI_BULL({rsi_current:.1f}>50)")
                reasons.append(f"ΔRSI(+{delta_rsi})")

                if delta_rsi >= 2.0:
                    score += 1
                    reasons.append("FUERTE_IMPULSO")
                if ema9 > ema20:
                    score += 1
                    reasons.append("EMA9>EMA20")

                # Confluencia MACD Quant
                if bullish_cross:
                    score += 3
                    reasons.append("MACD_CROSSOVER_BULL(12,26,9)")
                elif macd_curr > signal_curr:
                    score += 2
                    reasons.append(f"MACD>SIGNAL(gap={macd_gap:.2f})")

                # Confluencia Volumen
                if vol_surge:
                    score += 2
                    reasons.append(f"VOL_SURGE({vol_ratio}x)")

                if rsi_1h > 50:
                    score += 1
                    reasons.append("1H_BULL_ALIGN")

            # ── CONFIGURACIÓN BAJISTA (DOWN) ──
            elif price_below_ema20 and rsi_current < 50 and delta_rsi < -0.3:
                score -= 3
                reasons.append(f"PRECIO<EMA20 (${price:.2f}<${ema20:.2f})")
                reasons.append(f"RSI_BEAR({rsi_current:.1f}<50)")
                reasons.append(f"ΔRSI({delta_rsi})")

                if delta_rsi <= -2.0:
                    score -= 1
                    reasons.append("FUERTE_CAIDA")
                if ema9 < ema20:
                    score -= 1
                    reasons.append("EMA9<EMA20")

                # Confluencia MACD Quant
                if bearish_cross:
                    score -= 3
                    reasons.append("MACD_CROSSOVER_BEAR(12,26,9)")
                elif macd_curr < signal_curr:
                    score -= 2
                    reasons.append(f"MACD<SIGNAL(gap={macd_gap:.2f})")

                # Confluencia Volumen
                if vol_surge:
                    score -= 2
                    reasons.append(f"VOL_SURGE({vol_ratio}x)")

                if rsi_1h < 50:
                    score -= 1
                    reasons.append("1H_BEAR_ALIGN")

            else:
                # Detección de divergencias o mercado plano (Chop)
                if price_above_ema20 and delta_rsi < 0:
                    reasons.append(f"Divergencia_Agotada (Precio>EMA pero ΔRSI={delta_rsi})")
                elif price_below_ema20 and delta_rsi > 0:
                    reasons.append(f"Rebote_Contra_Tendencia (Precio<EMA pero ΔRSI=+{delta_rsi})")
                else:
                    reasons.append(f"Rango_Lateral/Chop (RSI={rsi_current:.1f})")

            abs_score = abs(score)

            # Mapeo a Confianza Estricta (Filtra ruido < 6)
            if abs_score >= 8:
                confidence = 9
            elif abs_score >= 6:
                confidence = 8
            elif abs_score >= 4:
                confidence = 7
            elif abs_score >= 3:
                confidence = 6
            else:
                confidence = 4  # Descartado por MIN_CONFIDENCE=6

            direction = "Up" if score > 0 else "Down"
            reason_str = " | ".join(reasons) if reasons else "Neutral/Chop"
            strike_diff_pct = round(((price - open_5m) / open_5m) * 100, 3) if open_5m > 0 else 0.0

            signals[asset] = {
                "symbol":          symbol,
                "price":           price,
                "open_5m":         open_5m,
                "strike_diff_pct": strike_diff_pct,
                "rsi_5m":          rsi_current,
                "delta_rsi":       delta_rsi,
                "rsi_1h":       rsi_1h,
                "ema9":         round(ema9, 2),
                "ema20":        round(ema20, 2),
                "macd":         round(macd_curr, 3),
                "macd_signal":  round(signal_curr, 3),
                "macd_hist":    round(hist_curr, 3),
                "vol_ratio":    vol_ratio,
                "candle_bull":  candle_bull,
                "pct_3":        round(pct_3, 3),
                "direction":    direction,
                "confidence":   confidence,
                "score":        score,
                "reason":       reason_str,
            }
        except Exception:
            pass

    _price_cache = signals
    _cache_ts    = now
    return signals


def kelly_size(win_prob: float, balance: float,
               min_bet: float = 2.0, max_bet: float = 8.0) -> float:
    """
    Kelly criterion para mercados binarios (odds 1:1).
    Usamos half-Kelly para proteger el drawdown.
    """
    kelly_pct = max(0, (2 * win_prob - 1) * 0.5)  # Half-Kelly
    size = balance * kelly_pct
    return round(max(min_bet, min(size, max_bet)), 2)


def get_win_prob(confidence: int) -> float:
    """Convierte confianza cuantitativa 6-10 en probabilidad estimada 55-72%"""
    if confidence < 6:
        return 0.50
    return round(0.55 + (confidence - 6) * 0.04, 3)
