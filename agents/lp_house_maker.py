"""
LP House Maker — "The House" (Provisión de Liquidez & LP Rewards Farming)
==========================================================================
Inspirado en el Bot 2 de @0xboan ("The House") y el repo polymarket_lp_tool:
"En lugar de apostar en qué dirección va el mercado, el bot actúa como la casa:
coloca liquidez pasiva a ambos lados del spread y cobra el diferencial y recompensas."
1. Identifica mercados con spread amplio (> 3.5%) y baja volatilidad.
2. Coloca órdenes límite de compra en el BID y venta en el ASK alrededor del Midpoint.
3. Si ambas órdenes se ejecutan, captura el spread neto y acumula recompensas LP de Polymarket.
"""

import os
import sys
import json
import time
import requests

GAMMA = "https://gamma-api.polymarket.com"
CLOB_API = "https://clob.polymarket.com"

MIN_SPREAD_FARM = 0.035   # Spread mínimo para hacer market making (3.5%)
MAKER_ORDER_SIZE = 3.0    # $3 USD por lado


def get_spread_farming_candidates() -> list:
    """Busca mercados con spread amplio y suficiente volumen diario."""
    candidates = []
    try:
        r = requests.get(f"{GAMMA}/markets?active=true&closed=false&limit=60", timeout=6)
        if r.ok:
            for m in r.json():
                tokens = m.get("clobTokenIds", [])
                if isinstance(tokens, str):
                    tokens = json.loads(tokens)
                vol = float(m.get("volume24hr", 0) or 0)
                if len(tokens) >= 1 and vol > 1000:
                    candidates.append({
                        "question": m.get("question", "")[:60],
                        "token_id": tokens[0],
                        "volume24hr": vol
                    })
    except Exception as e:
        print(f"  [LPHouse] Error buscando candidatos: {e}")
    return candidates


def evaluate_market_making(token_id: str) -> dict:
    """Evalúa si un token tiene un spread rentable para colocar órdenes pasivas."""
    try:
        r = requests.get(f"{CLOB_API}/book?token_id={token_id}", timeout=3)
        if not r.ok:
            return {}
        book = r.json()
        bids = book.get("bids", [])
        asks = book.get("asks", [])
        if not bids or not asks:
            return {}

        best_bid = float(bids[0].get("price", 0))
        best_ask = float(asks[0].get("price", 1))
        spread = best_ask - best_bid

        if spread >= MIN_SPREAD_FARM and best_bid > 0.15 and best_ask < 0.85:
            my_bid = round(best_bid + 0.005, 3)
            my_ask = round(best_ask - 0.005, 3)
            net_spread = my_ask - my_bid
            if net_spread > 0.02:
                return {
                    "ok": True,
                    "best_bid": best_bid,
                    "best_ask": best_ask,
                    "my_bid": my_bid,
                    "my_ask": my_ask,
                    "spread_pct": spread,
                    "net_spread": net_spread
                }
    except Exception:
        pass
    return {}


def run(usdc_balance: float) -> list:
    """
    Ejecuta el ciclo de Market Making "The House".
    Retorna propuestas de órdenes pasivas.
    """
    print("\n  ═══ PATH H: THE HOUSE (Market Making & LP Rewards) ═══")
    if usdc_balance < (MAKER_ORDER_SIZE * 2):
        print(f"  [LPHouse] Saldo insuficiente para doble orden maker (${usdc_balance:.2f})")
        return []

    candidates = get_spread_farming_candidates()
    print(f"  [LPHouse] Analizando {len(candidates)} mercados de alto volumen...")

    proposals = []
    for c in candidates[:25]:
        res = evaluate_market_making(c["token_id"])
        if res.get("ok"):
            print(f"  [LPHouse] 🏦 OPORTUNIDAD MAKER: {c['question']}")
            print(f"    Spread CLOB: {res['spread_pct']*100:.1f}% | Colocando BID @ {res['my_bid']} / ASK @ {res['my_ask']} | Net Spread: +{res['net_spread']*100:.1f}%")

            proposals.append({
                "type": "lp_maker_quote",
                "market": c["question"],
                "token_id": c["token_id"],
                "bid_price": res["my_bid"],
                "ask_price": res["my_ask"],
                "size_usdc": MAKER_ORDER_SIZE,
                "confidence": 8,
                "reason": f"HOUSE MAKER: Captura de spread {res['net_spread']*100:.1f}% + Recompensas LP"
            })
            break

    print(f"  [LPHouse] {len(proposals)} propuesta(s) de Market Making generada(s)")
    return proposals
