"""
WS Feeds — datos en tiempo real para POLY-GROK (2026-11-05)
==========================================================
1) Market channel CLOB  wss://ws-subscriptions-clob.polymarket.com/ws/market
   -> mejor BID/ASK por token al instante (sin pedir REST cada ciclo).
2) RTDS Chainlink       wss://ws-live-data.polymarket.com  topic crypto_prices_chainlink
   -> el MISMO precio con el que Polymarket resuelve los mercados Up/Down.

Arranque perezoso: el primer get_*() lanza el hilo. Si un WS no conecta, las funciones
devuelven None y el bot sigue con REST/Binance como antes (sin romper nada).
Conexión: primero directa; si falla y hay python-socks, por el proxy anti-DPI 127.0.0.1:1080.
"""
import os, json, time, asyncio, threading
from collections import deque

MARKET_WS = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
RTDS_WS   = "wss://ws-live-data.polymarket.com"
WS_ENABLED = os.getenv("WS_FEEDS_ENABLED", "true").lower() in ("true", "1", "yes")

_lock = threading.Lock()
_books = {}                        # token_id -> {"bid": f, "ask": f, "ts": epoch}
_wanted = set()                    # tokens que queremos seguir
_sent = set()                      # tokens ya suscritos en la conexión actual
_chain = {}                        # "btc/usd" -> deque[(ts_sec, value)] últimos ~25 min
_status = {"market": "off", "rtds": "off"}
_started = False


def _proxy_url():
    p = os.getenv("ALL_PROXY") or os.getenv("HTTPS_PROXY") or ""
    return p if p.startswith("socks") else None


async def _connect(url):
    import websockets
    try:
        return await websockets.connect(url, proxy=None, open_timeout=8, ping_interval=None, max_size=2**23)
    except Exception as direct_err:
        p = _proxy_url()
        if not p:
            raise direct_err
        try:
            import python_socks  # noqa: F401  (pip install "python-socks[asyncio]")
        except ImportError:
            raise direct_err
        return await websockets.connect(url, proxy=p.replace("socks5h", "socks5"), open_timeout=8,
                                        ping_interval=None, max_size=2**23)


def _set_top(asset, bid=None, ask=None):
    if not asset:
        return
    with _lock:
        b = _books.setdefault(asset, {"bid": None, "ask": None, "ts": 0})
        if bid not in (None, ""):
            b["bid"] = float(bid)
        if ask not in (None, ""):
            b["ask"] = float(ask)
        b["ts"] = time.time()


def _handle_market(msg):
    items = msg if isinstance(msg, list) else [msg]
    for m in items:
        if not isinstance(m, dict):
            continue
        et = m.get("event_type")
        if et == "book":
            bids = [float(x["price"]) for x in m.get("bids", []) if float(x.get("size", 0) or 0) > 0]
            asks = [float(x["price"]) for x in m.get("asks", []) if float(x.get("size", 0) or 0) > 0]
            _set_top(m.get("asset_id"), max(bids) if bids else None, min(asks) if asks else None)
        elif et == "price_change":
            for pc in m.get("price_changes", []):
                _set_top(pc.get("asset_id"), pc.get("best_bid"), pc.get("best_ask"))
        elif et == "best_bid_ask":
            _set_top(m.get("asset_id"), m.get("best_bid"), m.get("best_ask"))


async def _market_loop():
    while True:
        try:
            ws = await _connect(MARKET_WS)
            _status["market"] = "on"
            _sent.clear()
            last_ping = time.time()
            async with ws:
                while True:
                    with _lock:
                        new = list(_wanted - _sent)
                    if new:
                        payload = {"assets_ids": new, "custom_feature_enabled": True}
                        payload.update({"type": "market"} if not _sent else {"operation": "subscribe"})
                        await ws.send(json.dumps(payload))
                        _sent.update(new)
                    if time.time() - last_ping > 9:
                        await ws.send("PING"); last_ping = time.time()
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                    except asyncio.TimeoutError:
                        continue
                    if raw in ("PONG", b"PONG"):
                        continue
                    try:
                        _handle_market(json.loads(raw))
                    except Exception:
                        pass
        except Exception as e:
            _status["market"] = f"err: {str(e)[:60]}"
            await asyncio.sleep(5)


async def _rtds_loop():
    while True:
        try:
            ws = await _connect(RTDS_WS)
            async with ws:
                await ws.send(json.dumps({"action": "subscribe", "subscriptions": [
                    {"topic": "crypto_prices_chainlink", "type": "*", "filters": ""}]}))
                _status["rtds"] = "on"
                last_ping = time.time()
                while True:
                    if time.time() - last_ping > 5:
                        await ws.send("PING"); last_ping = time.time()
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                    except asyncio.TimeoutError:
                        continue
                    try:
                        m = json.loads(raw)
                    except Exception:
                        continue
                    if m.get("topic") != "crypto_prices_chainlink":
                        continue
                    p = m.get("payload") or {}
                    pts = p.get("data") if isinstance(p.get("data"), list) else [p]
                    for pt in pts:
                        sym = str(pt.get("symbol", p.get("symbol", ""))).lower()
                        val, ts = pt.get("value"), pt.get("timestamp")
                        if sym and val is not None and ts:
                            with _lock:
                                dq = _chain.setdefault(sym, deque(maxlen=4000))
                                dq.append((float(ts) / 1000.0, float(val)))
        except Exception as e:
            _status["rtds"] = f"err: {str(e)[:60]}"
            await asyncio.sleep(5)


def _runner():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(asyncio.gather(_market_loop(), _rtds_loop()))


def ensure_started():
    global _started
    if _started or not WS_ENABLED:
        return
    _started = True
    threading.Thread(target=_runner, name="ws_feeds", daemon=True).start()
    print("  [WS] Feeds en tiempo real arrancados (libro CLOB + Chainlink RTDS)")


def watch(token_ids):
    ensure_started()
    with _lock:
        _wanted.update(t for t in token_ids if t)


def get_top(token_id, max_age=3.0):
    """(bid, ask) en tiempo real si hay dato fresco; si no, None."""
    if not token_id:
        return None
    watch([token_id])
    with _lock:
        b = _books.get(token_id)
        if b and time.time() - b["ts"] <= max_age:
            return b["bid"], b["ask"]
    return None


def chainlink_price(symbol, max_age=5.0):
    """Último precio Chainlink ('btc/usd'...) si es fresco; si no, None."""
    ensure_started()
    with _lock:
        dq = _chain.get(symbol.lower())
        from agents.clock import now as _cn
        if dq and _cn() - dq[-1][0] <= max_age:
            return dq[-1][1]
    return None


def chainlink_open(symbol, start_ts):
    """Precio Chainlink en el arranque de la vela (primer tick >= start_ts, tolerancia 3s).
    Los timestamps de Chainlink son del servidor; las edades se miden con el reloj corregido."""
    ensure_started()
    with _lock:
        dq = _chain.get(symbol.lower())
        if not dq or dq[0][0] > start_ts:
            return None             # el bot no estaba escuchando cuando abrió la vela
        for ts, v in dq:
            if ts >= start_ts:
                return v if ts - start_ts <= 3 else None
    return None


def status():
    return dict(_status)
