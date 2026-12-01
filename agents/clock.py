"""
Reloj sincronizado con Polymarket (2026-11-05)
==============================================
Si el reloj del PC está desfasado, el bot calcula mal qué mercado 5m/15m está abierto
y mira mercados FUTUROS. now() = hora del servidor CLOB (/time), re-sincronizada cada 10 min.
"""
import time, threading
_offset = 0.0          # segundos a RESTAR a time.time()
_last_sync = 0.0
_lock = threading.Lock()


def _sync():
    global _offset, _last_sync
    import requests
    try:
        from agents.proxy_helper import get_proxies
        prox = get_proxies()
    except Exception:
        prox = None
    for px in ([None, prox] if prox else [None]):
        try:
            t0 = time.time()
            r = requests.get("https://clob.polymarket.com/time", timeout=4, proxies=px)
            t1 = time.time()
            if r.ok:
                srv = float(r.text.strip())
                off = (t0 + t1) / 2 - srv
                with _lock:
                    _offset, _last_sync = off, t1
                if abs(off) > 5:
                    print(f"  [Clock] ⚠️ Reloj del PC desfasado {off:+.0f}s respecto a Polymarket — corrigiendo automáticamente")
                return
        except Exception:
            continue
    _last_sync = time.time()   # no reintentar en cada llamada si falla


def now() -> float:
    if time.time() - _last_sync > 600:
        _sync()
    return time.time() - _offset


def offset() -> float:
    return _offset
