"""
Comisiones reales de Polymarket (2026-11-05)
============================================
Cada mercado publica su feeSchedule en Gamma, p.ej. crypto 5m: {"rate":0.07,"exponent":1,"takerOnly":true}
    comisión_taker (USDC) = shares × rate × (p × (1 − p))^exponent        (maker = 0)
Se cachea por token 1 h. Sin dato: FEE_RATE_DEFAULT / FEE_EXPONENT_DEFAULT del .env.
"""
import os, time, requests

_CACHE = {}   # token_id -> (rate, exponent, ts)
GAMMA = "https://gamma-api.polymarket.com"


def get_fee_schedule(token_id=None):
    d_rate = float(os.getenv("FEE_RATE_DEFAULT", "0.07"))
    d_exp = float(os.getenv("FEE_EXPONENT_DEFAULT", "1"))
    if not token_id or str(token_id).startswith("sim_"):
        return d_rate, d_exp
    c = _CACHE.get(token_id)
    if c and time.time() - c[2] < 3600:
        return c[0], c[1]
    try:
        try:
            from agents.proxy_helper import get_proxies
            prox = get_proxies()
        except Exception:
            prox = None
        r = None
        for px in (None, prox) if prox else (None,):
            try:
                r = requests.get(f"{GAMMA}/markets", params={"clob_token_ids": token_id}, timeout=5, proxies=px)
                if r.ok:
                    break
            except Exception:
                r = None
        data = r.json() if (r is not None and r.ok) else []
        if data:
            m = data[0]
            fs = m.get("feeSchedule") or {}
            if m.get("feesEnabled") is False:
                rate, exp = 0.0, 1.0
            else:
                rate = float(fs.get("rate", d_rate))
                exp = float(fs.get("exponent", d_exp))
            _CACHE[token_id] = (rate, exp, time.time())
            return rate, exp
    except Exception:
        pass
    return d_rate, d_exp


def taker_fee_per_share(price, token_id=None):
    rate, exp = get_fee_schedule(token_id)
    p = min(max(float(price), 0.0), 1.0)
    return rate * (p * (1.0 - p)) ** exp


def taker_fee_usdc(price, shares, token_id=None):
    return max(float(shares), 0.0) * taker_fee_per_share(price, token_id)
