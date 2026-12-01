"""
Lead-Lag Latency Arbitrage Engine — CEX (Binance) vs Prediction Market (Polymarket)
==================================================================================
Inspirado en el sistema de alta frecuencia del trader japonés de 19 años:
1. Conexión WebSocket directa a Binance (@aggTrade) a ~120ms de latencia.
2. Detección instantánea de micro-shocks direccionales en BTC, ETH, SOL, XRP, BNB (ΔP >= 0.12% en <= 3s).
3. Monitoreo del retraso de los Market Makers en el CLOB de Polymarket 5M/15M.
4. Si Binance se dispara al alza pero Polymarket 'UP' sigue cotizando a precio rezagado (<= 0.54$):
   -> Dispara compra instantánea antes de que el libro reajuste la cotización.
"""

import os
import sys
import time
import json
import asyncio
import threading
from collections import deque
import requests

try:
    import websockets
    _WS_AVAILABLE = True
except ImportError:
    _WS_AVAILABLE = False

GAMMA = "https://gamma-api.polymarket.com"
CLOB_API = "https://clob.polymarket.com"

ASSETS = {
    "btc": "BTCUSDT",
    "eth": "ETHUSDT",
    "sol": "SOLUSDT",
    "xrp": "XRPUSDT",
    "bnb": "BNBUSDT"
}

# Historial rodante de precios: deque de (timestamp_ms, price)
_PRICE_BUFFERS = {asset: deque(maxlen=200) for asset in ASSETS}
_LATEST_PRICES = {asset: 0.0 for asset in ASSETS}
_LATEST_TIMESTAMPS = {asset: 0 for asset in ASSETS}
_WS_THREAD = None
_RUNNING = False
_COOLDOWNS = {}  # market_slug -> last_trade_ts
_SPIKE_THRESHOLD_PCT = 0.12  # Movimiento mínimo de 0.12% en 3s para considerar shock direccional


def _ws_worker():
    """Worker de hilo secundario que ejecuta el bucle asyncio de websockets."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    streams = "/".join([f"{sym.lower()}@aggTrade" for sym in ASSETS.values()])
    url = f"wss://stream.binance.com:9443/stream?streams={streams}"

    async def connect_and_listen():
        global _RUNNING
        while _RUNNING:
            try:
                async with websockets.connect(url, ping_interval=20, ping_timeout=10) as ws:
                    print(f"  [LeadLagArb] ⚡ WebSocket conectado a Binance Multi-Stream ({len(ASSETS)} assets)")
                    while _RUNNING:
                        msg = await ws.recv()
                        data = json.loads(msg)
                        payload = data.get("data", {})
                        sym = payload.get("s", "").upper()
                        p = float(payload.get("p", 0.0))
                        t = int(payload.get("T", time.time() * 1000))

                        for asset_key, symbol_name in ASSETS.items():
                            if sym == symbol_name and p > 0:
                                _LATEST_PRICES[asset_key] = p
                                _LATEST_TIMESTAMPS[asset_key] = t
                                _PRICE_BUFFERS[asset_key].append((t, p))
                                break
            except Exception as e:
                if _RUNNING:
                    # Reconexión automática con pausa suave
                    await asyncio.sleep(2)

    loop.run_until_complete(connect_and_listen())


def _seed_initial_prices():
    """Siembra los precios iniciales via REST para no esperar al primer tick."""
    try:
        r = requests.get("https://api.binance.com/api/v3/ticker/price", timeout=3)
        if r.ok:
            now_ms = int(time.time() * 1000)
            target_symbols = set(ASSETS.values())
            for item in r.json():
                sym = item.get("symbol", "").upper()
                if sym in target_symbols:
                    p = float(item.get("price", 0.0))
                    for a_key, s_name in ASSETS.items():
                        if sym == s_name and p > 0:
                            if _LATEST_PRICES[a_key] == 0.0:
                                _LATEST_PRICES[a_key] = p
                                _LATEST_TIMESTAMPS[a_key] = now_ms
                                _PRICE_BUFFERS[a_key].append((now_ms, p))
    except Exception as e:
        pass


def start_lead_lag_engine():
    """Inicia el motor en segundo plano si no está activo."""
    global _WS_THREAD, _RUNNING
    if not _WS_AVAILABLE:
        print("  [LeadLagArb] ⚠️ 'websockets' no disponible, motor desactivado.")
        return False

    _seed_initial_prices()

    if _WS_THREAD is not None and _WS_THREAD.is_alive():
        return True

    _RUNNING = True
    _WS_THREAD = threading.Thread(target=_ws_worker, daemon=True, name="LeadLagWSThread")
    _WS_THREAD.start()
    return True


def stop_lead_lag_engine():
    global _RUNNING
    _RUNNING = False


def get_asset_momentum(asset: str) -> dict:
    """Calcula el cambio porcentual en los últimos 1s, 3s y 5s."""
    buf = _PRICE_BUFFERS.get(asset.lower(), deque())
    now_ms = time.time() * 1000
    current_p = _LATEST_PRICES.get(asset.lower(), 0.0)

    if not buf or current_p <= 0:
        return {"current": current_p, "pct_1s": 0.0, "pct_3s": 0.0, "pct_5s": 0.0, "spike": False, "dir": "None"}

    p_1s = current_p
    p_3s = current_p
    p_5s = current_p

    for ts, p in reversed(buf):
        age_s = (now_ms - ts) / 1000.0
        if age_s >= 1.0 and p_1s == current_p:
            p_1s = p
        if age_s >= 3.0 and p_3s == current_p:
            p_3s = p
        if age_s >= 5.0 and p_5s == current_p:
            p_5s = p
            break

    pct_1s = round(((current_p - p_1s) / p_1s) * 100, 3) if p_1s > 0 else 0.0
    pct_3s = round(((current_p - p_3s) / p_3s) * 100, 3) if p_3s > 0 else 0.0
    pct_5s = round(((current_p - p_5s) / p_5s) * 100, 3) if p_5s > 0 else 0.0

    is_spike = abs(pct_3s) >= _SPIKE_THRESHOLD_PCT
    direction = "Up" if pct_3s > 0 else "Down"

    return {
        "current": current_p,
        "pct_1s": pct_1s,
        "pct_3s": pct_3s,
        "pct_5s": pct_5s,
        "spike": is_spike,
        "dir": direction if is_spike else "Neutral"
    }


def get_active_markets_for_asset(asset: str) -> list:
    """Busca mercados 5M/15M activos en Polymarket para el asset dado."""
    active = []
    now = time.time()
    ts = int(now)

    for tf, sec in (("5m", 300), ("15m", 900)):
        bucket = (ts // sec) * sec
        buckets_to_try = [bucket]
        if (bucket + sec - ts) < 45:
            buckets_to_try.append(bucket + sec)

        for b in buckets_to_try:
            slug = f"{asset.lower()}-updown-{tf}-{b}"
            try:
                r = requests.get(f"{GAMMA}/markets?slug={slug}", timeout=3)
                if not r.ok:
                    continue
                markets = r.json() or []
                for m in markets:
                    if m.get("closed") or not m.get("active", True):
                        continue
                    tokens = m.get("clobTokenIds", [])
                    if isinstance(tokens, str):
                        tokens = json.loads(tokens)
                    prices = m.get("outcomePrices", "[]")
                    if isinstance(prices, str):
                        prices = json.loads(prices)
                    outcomes = m.get("outcomes", '["Up","Down"]')
                    if isinstance(outcomes, str):
                        outcomes = json.loads(outcomes)

                    if len(tokens) >= 2 and len(prices) >= 2:
                        active.append({
                            "slug": slug,
                            "question": m.get("question", ""),
                            "timeframe": tf,
                            "tokens": tokens,
                            "prices": [float(p) for p in prices],
                            "outcomes": outcomes,
                            "liquidity": float(m.get("liquidity", 0) or 0)
                        })
            except Exception:
                continue
    return active


def scan_lead_lag_opportunities(usdc_balance: float = 30.0) -> list:
    """
    Escanea en tiempo real los activos para detectar desincronizaciones de latencia.
    Retorna oportunidades de alta convicción listas para ejecutar.
    """
    opportunities = []
    now = time.time()

    for asset in ASSETS:
        mom = get_asset_momentum(asset)
        if not mom["spike"]:
            continue

        direction = mom["dir"]  # "Up" o "Down"
        pct_3s = mom["pct_3s"]

        # Buscar mercado en Polymarket
        markets = get_active_markets_for_asset(asset)
        for mkt in markets:
            slug = mkt["slug"]
            # Cooldown de 45 segundos por mercado para no sobre-operar el mismo spike
            if slug in _COOLDOWNS and (now - _COOLDOWNS[slug]) < 45:
                continue

            outcomes = mkt["outcomes"]
            prices = mkt["prices"]
            tokens = mkt["tokens"]

            try:
                idx = [o.lower() for o in outcomes].index(direction.lower())
            except ValueError:
                idx = 0

            if idx >= len(prices) or idx >= len(tokens):
                continue

            poly_price = prices[idx]
            token_id = str(tokens[idx])

            # Verificación del desfase (The Lag Window):
            # Si Binance saltó UP pero Polymarket todavía cotiza barato (entre 0.40$ y 0.55$),
            # el creador de mercado aún no ha reajustado el precio a 0.70$ -> ¡VENTANA DE ARBITRAJE!
            if 0.38 <= poly_price <= 0.55:
                trade_size = min(3.50, max(2.50, round(usdc_balance * 0.08, 2)))
                _COOLDOWNS[slug] = now

                opp = {
                    "type": "lead_lag_arb",
                    "asset": asset.upper(),
                    "side": "BUY",
                    "outcome": direction,
                    "outcome_index": idx,
                    "price": round(poly_price, 3),
                    "size": trade_size,
                    "confidence": 10,  # Máxima prioridad cuantitativa
                    "token_id": token_id,
                    "market": mkt["question"][:55],
                    "slug": slug,
                    "reason": f"Lead-Lag Desync: Binance {direction} {pct_3s:+.2f}%/3s, Poly rezagado @ {poly_price:.3f}$",
                    "spike_pct": pct_3s,
                    "binance_price": mom["current"],
                    "timestamp": now
                }
                print(f"  [LeadLagArb] 🎯 ¡VENTANA DE ARBITRAJE! {asset.upper()} {direction} | Binance {pct_3s:+.2f}%/3s | Poly {poly_price:.3f}$")
                opportunities.append(opp)
                break  # Solo 1 trade por activo en este ciclo

    return opportunities


def get_lead_lag_matrix() -> list:
    """Devuelve la matriz de estado en vivo para el Dashboard (Modo iPad / Segunda Pantalla)."""
    matrix = []
    for asset, sym in ASSETS.items():
        mom = get_asset_momentum(asset)
        p = mom["current"]
        pct = mom["pct_3s"]
        is_spike = mom["spike"]
        status = "SYNCED"

        if is_spike:
            status = f"SPIKE_{mom['dir'].upper()}"

        matrix.append({
            "asset": asset.upper(),
            "symbol": sym,
            "binance_price": p,
            "change_3s_pct": pct,
            "change_1s_pct": mom["pct_1s"],
            "change_5s_pct": mom["pct_5s"],
            "spike": is_spike,
            "direction": mom["dir"],
            "status": status,
            "latency_ms": 120  # WebSocket latency media observada
        })
    return matrix


if __name__ == "__main__":
    print("=== TEST LEAD-LAG ARBITRAGE ENGINE ===")
    start_lead_lag_engine()
    print("Escuchando ticks durante 6 segundos...")
    for i in range(6):
        time.sleep(1)
        matrix = get_lead_lag_matrix()
        for m in matrix:
            print(f"  {m['asset']}: ${m['binance_price']:.2f} (Δ3s: {m['change_3s_pct']:+.2f}%) [{m['status']}]")
    stop_lead_lag_engine()
