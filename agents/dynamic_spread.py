"""
Dynamic Spreading & Market Making — Avellaneda-Stoikov Model para Polymarket
=============================================================================
Calcula el spread dinámico y los precios óptimos de cotización (bid / ask)
teniendo en cuenta:
1. Sesgo de inventario: Cuantas más acciones acumuladas, más baja el precio de reserva
   para incentivar la venta y desincentivar compras adicionales.
2. Incertidumbre en extremos: A medida que el precio se acerca a 0 o a 1 en mercados binarios,
   el spread se ensancha automáticamente para mitigar el riesgo de selección adversa.
3. Precisión de Polymarket: Ticks a 3 decimales (0.001) y límites seguros [0.005, 0.995].
"""

import math
import os
import requests


def calculate_dynamic_spread(mid_price: float, inventory: float, max_inventory: float,
                             base_spread: float = 0.02, gamma: float = 0.1,
                             decimals: int = 3) -> tuple[float, float]:
    """
    mid_price: Precio medio actual del mercado (ej. 0.50)
    inventory: Cantidad neta de contratos/posiciones acumuladas (+ long / - short)
    max_inventory: Capacidad máxima de contratos asignados a este mercado
    base_spread: Spread base mínimo deseado (ej. 0.02 = 2%)
    gamma: Factor de aversión al riesgo de inventario (0.05 a 0.20)
    decimals: Cantidad de decimales (3 por defecto para Polymarket CLOB)
    
    Retorna: (bid_price, ask_price)
    """
    if max_inventory <= 0:
        max_inventory = 1.0

    # 1. Ajuste de precio por sesgo de inventario (Avellaneda-Stoikov simplificado)
    inventory_ratio = max(-1.0, min(1.0, inventory / max_inventory))
    reservation_price = mid_price - (inventory_ratio * gamma)

    # 2. El spread se ensancha a medida que el precio se acerca a los extremos (0 o 1)
    uncertainty_multiplier = 1.0 + (4.0 * ((mid_price - 0.5) ** 2))
    adjusted_spread = base_spread * uncertainty_multiplier

    bid_price = round(reservation_price - (adjusted_spread / 2.0), decimals)
    ask_price = round(reservation_price + (adjusted_spread / 2.0), decimals)

    # 3. Límites seguros para Polymarket (0.005 a 0.995)
    bid_price = max(0.005, min(0.985, bid_price))
    ask_price = min(0.995, max(0.010, ask_price))

    # 4. Garantizar que bid < ask siempre con al menos un spread mínimo
    min_tick = 10 ** (-decimals)
    if ask_price <= bid_price:
        ask_price = min(0.995, round(bid_price + min_tick * 2, decimals))

    return bid_price, ask_price


def get_reservation_price(mid_price: float, inventory: float, max_inventory: float,
                          gamma: float = 0.1) -> float:
    """Calcula el precio de reserva subjetivo ajustado al inventario."""
    if max_inventory <= 0:
        max_inventory = 1.0
    inventory_ratio = max(-1.0, min(1.0, inventory / max_inventory))
    return round(mid_price - (inventory_ratio * gamma), 4)


def get_dynamic_quote(token_id: str, inventory: float = 0.0, max_inventory: float = 10.0,
                      base_spread: float = 0.02, gamma: float = 0.1) -> dict:
    """
    Consulta el orderbook de Polymarket para un token_id y calcula los precios óptimos
    de bid y ask aplicando el modelo dinámico Avellaneda-Stoikov.
    """
    try:
        url = f"https://clob.polymarket.com/book?token_id={token_id}"
        r = requests.get(url, timeout=5)
        if not r.ok:
            return {"ok": False, "error": f"HTTP {r.status_code}"}
        
        data = r.json()
        bids = [float(b.get("price", 0)) for b in data.get("bids", []) if float(b.get("price", 0) or 0) > 0]
        asks = [float(a.get("price", 0)) for a in data.get("asks", []) if float(a.get("price", 0) or 0) > 0]

        if not bids or not asks:
            return {"ok": False, "error": "Orderbook sin liquidez suficiente"}

        best_bid = max(bids)
        best_ask = min(asks)
        mid_price = (best_bid + best_ask) / 2.0

        bid_p, ask_p = calculate_dynamic_spread(
            mid_price=mid_price,
            inventory=inventory,
            max_inventory=max_inventory,
            base_spread=base_spread,
            gamma=gamma,
            decimals=3
        )

        res_p = get_reservation_price(mid_price, inventory, max_inventory, gamma)
        spread_book = (best_ask - best_bid) / mid_price if mid_price > 0 else 0

        return {
            "ok": True,
            "mid_price": round(mid_price, 4),
            "reservation_price": res_p,
            "optimal_bid": bid_p,
            "optimal_ask": ask_p,
            "best_bid": best_bid,
            "best_ask": best_ask,
            "book_spread_pct": round(spread_book, 4),
            "dynamic_spread": round(ask_p - bid_p, 4)
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


if __name__ == "__main__":
    print("=== TEST AVELLANEDA-STOIKOV DYNAMIC SPREAD ===")
    test_cases = [
        {"mid": 0.50, "inv": 0, "max_inv": 10, "gamma": 0.1, "desc": "Neutral a 0.50"},
        {"mid": 0.50, "inv": 10, "max_inv": 10, "gamma": 0.1, "desc": "Inventario Máximo Long (Debe abaratar para vender)"},
        {"mid": 0.50, "inv": -10, "max_inv": 10, "gamma": 0.1, "desc": "Inventario Máximo Short (Debe subir para comprar)"},
        {"mid": 0.90, "inv": 0, "max_inv": 10, "gamma": 0.1, "desc": "Extremo Alto (Spread se ensancha por incertidumbre)"},
        {"mid": 0.10, "inv": 0, "max_inv": 10, "gamma": 0.1, "desc": "Extremo Bajo (Spread se ensancha por incertidumbre)"},
    ]

    for tc in test_cases:
        b, a = calculate_dynamic_spread(tc["mid"], tc["inv"], tc["max_inv"], gamma=tc["gamma"])
        spread = round(a - b, 4)
        print(f"[{tc['desc']}]")
        print(f"  Mid={tc['mid']:.2f} | Inv={tc['inv']} -> Bid: {b:.3f} | Ask: {a:.3f} | Spread: {spread:.3f}")
