"""
Kronos Predictor Agent — AI Foundation Model para Microestructura de Velas (12B Candles)
Inspirado en la investigación de Tsinghua University y adaptado para Polymarket 5M/15M.
"""

import os
import sys
import time
import requests
import numpy as np
import pandas as pd
import datetime

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BASE_DIR not in sys.path:
    sys.path.insert(0, _BASE_DIR)

try:
    import torch
    # Optimizar para los 8 núcleos de la Orange Pi 5 (RK3588)
    torch.set_num_threads(min(8, os.cpu_count() or 4))
    _TORCH_AVAILABLE = True
except ImportError:
    _TORCH_AVAILABLE = False

try:
    from agents.kronos_model.kronos import Kronos, KronosTokenizer, KronosPredictor
    _KRONOS_AVAILABLE = True
except Exception:
    _KRONOS_AVAILABLE = False

BINANCE = "https://api.binance.com/api/v3"

ASSET_SYMBOLS = {
    "btc": "BTCUSDT",
    "eth": "ETHUSDT",
    "sol": "SOLUSDT",
    "xrp": "XRPUSDT",
    "bnb": "BNBUSDT",
    "doge": "DOGEUSDT"
}

_KRONOS_PREDICTOR = None
_PREDICTION_CACHE = {}
_CACHE_TTL = 35  # Válido por 35 segundos (se refresca con cada vela o ciclo)


def get_kronos_predictor(device="cpu", max_context=512):
    """Inicializa y cachea el modelo Kronos-small (~24.7M params)."""
    global _KRONOS_PREDICTOR
    if _KRONOS_PREDICTOR is not None:
        return _KRONOS_PREDICTOR

    if not _TORCH_AVAILABLE or not _KRONOS_AVAILABLE:
        return None

    try:
        t0 = time.time()
        tokenizer = KronosTokenizer.from_pretrained("NeoQuasar/Kronos-Tokenizer-base")
        model = Kronos.from_pretrained("NeoQuasar/Kronos-small")
        _KRONOS_PREDICTOR = KronosPredictor(model, tokenizer, device=device, max_context=max_context)
        print(f"  [KronosAgent] ✅ Modelo Kronos-small inicializado en {time.time()-t0:.2f}s (device={device})")
        return _KRONOS_PREDICTOR
    except Exception as e:
        print(f"  [KronosAgent] ⚠️ Error inicializando Kronos: {e}")
        return None


def fetch_binance_kline_df(symbol: str, interval: str = "5m", limit: int = 512) -> pd.DataFrame:
    """Descarga las últimas 'limit' velas de Binance y las formatea para Kronos."""
    try:
        url = f"{BINANCE}/klines"
        res = requests.get(url, params={"symbol": symbol, "interval": interval, "limit": limit}, timeout=6)
        if not res.ok:
            return pd.DataFrame()
        raw = res.json()
        if not raw or not isinstance(raw, list):
            return pd.DataFrame()

        rows = []
        for k in raw:
            rows.append({
                "timestamps": pd.to_datetime(k[0], unit="ms"),
                "open": float(k[1]),
                "high": float(k[2]),
                "low": float(k[3]),
                "close": float(k[4]),
                "volume": float(k[5]),
                "amount": float(k[7])
            })
        df = pd.DataFrame(rows)
        return df
    except Exception as e:
        print(f"  [KronosAgent] Error descargando klines para {symbol}: {e}")
        return pd.DataFrame()


def evaluate_kronos_forecast(asset: str = "btc", timeframe: str = "5m", sample_count: int = 25) -> dict:
    """
    Ejecuta el pronóstico predictivo probabilístico de Kronos sobre la siguiente vela.
    
    Retorna un diccionario estructurado con:
    - p_up: Probabilidad estimada de subida (0.0 a 1.0)
    - p_down: Probabilidad estimada de bajada
    - dispersion_pct: Desviación típica del abanico de futuros proyectados (%)
    - regime: 'TRENDING_UP', 'TRENDING_DOWN', 'CHOPPY_HIGH_VARIANCE'
    - confidence: Nivel de confianza cuantitativa (1 a 10)
    - decision: 'BUY_UP', 'BUY_DOWN' o 'PASS'
    - edge_pct: Valor Esperado (EV) estimado si el precio en Polymarket cotiza ~0.50$
    """
    global _PREDICTION_CACHE
    asset_lower = asset.lower()
    symbol = ASSET_SYMBOLS.get(asset_lower, f"{asset.upper()}USDT")
    cache_key = f"{symbol}_{timeframe}"
    now_ts = time.time()

    # Verificar caché para no saturar CPU innecesariamente
    if cache_key in _PREDICTION_CACHE:
        cached_entry, cached_ts = _PREDICTION_CACHE[cache_key]
        if now_ts - cached_ts < _CACHE_TTL:
            return cached_entry

    predictor = get_kronos_predictor(device="cpu", max_context=512)
    if predictor is None:
        return {
            "ok": False,
            "error": "Kronos predictor no disponible o PyTorch no cargado",
            "p_up": 0.50,
            "p_down": 0.50,
            "confidence": 5,
            "regime": "UNKNOWN",
            "decision": "PASS"
        }

    df = fetch_binance_kline_df(symbol, interval=timeframe, limit=512)
    if df.empty or len(df) < 60:
        return {
            "ok": False,
            "error": "Datos insuficientes de Binance",
            "p_up": 0.50,
            "p_down": 0.50,
            "confidence": 5,
            "regime": "UNKNOWN",
            "decision": "PASS"
        }

    try:
        t0 = time.time()
        last_close = float(df["close"].iloc[-1])
        last_time = df["timestamps"].iloc[-1]
        freq_minutes = 5 if timeframe == "5m" else (15 if timeframe == "15m" else 5)
        y_timestamp = pd.date_range(last_time + pd.Timedelta(minutes=freq_minutes), periods=1, freq=f"{freq_minutes}min")

        x_df = df[["open", "high", "low", "close", "volume", "amount"]]
        x_timestamp = df["timestamps"]

        # Generar distribución muestreada de caminos futuros
        samples = predictor.predict_distribution(
            df=x_df,
            x_timestamp=x_timestamp,
            y_timestamp=y_timestamp,
            pred_len=1,
            sample_count=sample_count,
            verbose=False
        )

        # Analizar métricas estadísticas del abanico (Fan)
        # samples shape: (sample_count, pred_len=1, 6)
        pred_opens = samples[:, 0, 0]
        pred_closes = samples[:, 0, 3]

        up_votes = int(np.sum(pred_closes > pred_opens))
        p_up = round(up_votes / sample_count, 3)
        p_down = round(1.0 - p_up, 3)

        std_close = float(np.std(pred_closes))
        mean_close = float(np.mean(pred_closes))
        dispersion_pct = round((std_close / last_close) * 100, 3)
        expected_change_pct = round(((mean_close - last_close) / last_close) * 100, 3)
        latency = round(time.time() - t0, 3)

        # Clasificación de Régimen según la dispersión del abanico (Natalie Fort Idea)
        # - Dispersión muy alta (>0.25% en 5m) = Choppy / Ruido -> STAY OUT
        # - Dispersión baja (<0.20%) y caminos alineados = TRENDING -> ALTA CONVICCIÓN
        if dispersion_pct >= 0.28:
            regime = "CHOPPY_HIGH_VARIANCE"
            confidence = 4
            decision = "PASS"
            reason = f"Filtro Kronos: Abanico disperso ({dispersion_pct:.2f}% >= 0.28%) -> Mercado errático"
        elif p_up >= 0.68:
            regime = "TRENDING_BULL"
            confidence = min(10, int(7 + round((p_up - 0.68) * 12)))
            decision = "BUY_UP"
            reason = f"Kronos 12B AI: {p_up*100:.1f}% caminos alcistas (Disp: {dispersion_pct:.2f}%, {latency}s)"
        elif p_down >= 0.68:
            regime = "TRENDING_BEAR"
            confidence = min(10, int(7 + round((p_down - 0.68) * 12)))
            decision = "BUY_DOWN"
            reason = f"Kronos 12B AI: {p_down*100:.1f}% caminos bajistas (Disp: {dispersion_pct:.2f}%, {latency}s)"
        else:
            regime = "BALANCED_RANGE"
            confidence = 5
            decision = "PASS"
            reason = f"Kronos 12B AI: Sin edge claro ({p_up*100:.0f}% Up / {p_down*100:.0f}% Down)"

        # Valor Esperado si el precio de compra en Polymarket está a 0.50$
        best_p = max(p_up, p_down)
        ev_pct = round((best_p * (1.0 - 0.50) - (1.0 - best_p) * 0.50) / 0.50 * 100, 1)

        result = {
            "ok": True,
            "asset": asset.upper(),
            "symbol": symbol,
            "current_price": last_close,
            "predicted_close_mean": round(mean_close, 2),
            "expected_change_pct": expected_change_pct,
            "p_up": p_up,
            "p_down": p_down,
            "dispersion_pct": dispersion_pct,
            "sample_count": sample_count,
            "regime": regime,
            "confidence": confidence,
            "decision": decision,
            "edge_pct": ev_pct,
            "reason": reason,
            "latency_s": latency,
            "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        _PREDICTION_CACHE[cache_key] = (result, now_ts)
        return result
    except Exception as e:
        print(f"  [KronosAgent] Error durante inferencia: {e}")
        return {
            "ok": False,
            "error": str(e),
            "p_up": 0.50,
            "p_down": 0.50,
            "confidence": 5,
            "regime": "ERROR",
            "decision": "PASS"
        }


if __name__ == "__main__":
    print("=" * 60)
    print("TEST DE EVALUACIÓN KRONOS AI EN TIEMPO REAL (BINANCE 5M)")
    print("=" * 60)
    for a in ["btc", "eth", "sol"]:
        print(f"\nEvaluando {a.upper()}...")
        res = evaluate_kronos_forecast(a, timeframe="5m", sample_count=20)
        for k, v in res.items():
            print(f"  {k}: {v}")
