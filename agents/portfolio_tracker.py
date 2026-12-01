"""
Portfolio Tracker — Seguimiento en tiempo real de balance CLOB y posiciones Polymarket
"""
import os
import sys
import time
import requests
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, "config", ".env"), override=True)

_CACHE = {
    "cash_balance": 34.23,
    "invested_usdc": 13.03,
    "total_portfolio": 47.26,
    "open_positions": [],
    "last_update": 0.0
}

def get_live_portfolio_data(max_age_seconds: int = 15):
    """
    Retorna (cash_balance, invested_usdc, total_portfolio, open_positions)
    con caché en memoria de 15 segundos para no sobrecargar los endpoints de CLOB y Data-API.
    """
    now = time.time()
    if (now - _CACHE["last_update"] < max_age_seconds) and _CACHE["last_update"] > 0:
        return _CACHE["cash_balance"], _CACHE["invested_usdc"], _CACHE["total_portfolio"], _CACHE["open_positions"]

    # 1. Saldo de efectivo en CLOB (Polymarket deposit wallet)
    cash = -1.0
    try:
        from agents.executor import get_clob_balance
        cash = get_clob_balance()
    except Exception:
        pass

    if cash >= 0:
        _CACHE["cash_balance"] = round(cash, 2)
    elif _CACHE["cash_balance"] <= 0:
        _CACHE["cash_balance"] = 34.23

    # 2. Posiciones abiertas en Polymarket Data-API
    deposit_wallet = os.getenv("POLY_DEPOSIT_WALLET", "0x0000000000000000000000000000000000000000")
    from agents.proxy_helper import get_proxies
    proxies = get_proxies()

    try:
        r = requests.get(
            f"https://data-api.polymarket.com/positions?user={deposit_wallet}&sizeThreshold=0.01",
            proxies=proxies,
            timeout=8
        )
        if r.ok:
            api_pos = r.json() or []
            live_open = []
            inv_sum = 0.0
            for idx, p in enumerate(api_pos):
                sz = float(p.get("size") or 0.0)
                cur_price = float(p.get("curPrice") or 0.0)
                val = sz * cur_price
                inv_sum += val
                live_open.append({
                    "id": p.get("asset") or p.get("conditionId", "")[:12] or (idx + 1),
                    "market": p.get("title", "Polymarket Event"),
                    "outcome": p.get("outcome", "YES/NO"),
                    "entry_price": round(float(p.get("avgPrice") or cur_price or 0.5), 3),
                    "cur_price": round(cur_price, 3),
                    "size_usdc": round(val, 2),
                    "shares": round(sz, 2),
                    "time": "En Vivo",
                    "confidence": 9,
                    "token_id": str(p.get("asset", ""))[:16] + "..." if p.get("asset") else "",
                    "redeemable": p.get("redeemable", False)
                })
            _CACHE["open_positions"] = live_open
            _CACHE["invested_usdc"] = round(inv_sum, 2)
    except Exception:
        pass

    _CACHE["total_portfolio"] = round(_CACHE["cash_balance"] + _CACHE["invested_usdc"], 2)
    _CACHE["last_update"] = now
    return _CACHE["cash_balance"], _CACHE["invested_usdc"], _CACHE["total_portfolio"], _CACHE["open_positions"]
