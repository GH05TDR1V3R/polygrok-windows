"""
Micro-Arbitrage & Penny Clipper — Estrategia $Up + Down < 1.00$
================================================================
Inspirado en @codewithimanshu ($96,000 PnL con trades de $3) y @tec_marco10 (+$221,897):
1. Monitorea libros de órdenes CLOB en mercados binarios (Crypto 5m/15m, Spreads, Resoluciones).
2. Si Ask(YES) + Ask(NO) < 0.975 (descuento mínimo de 2.5% a 5% libre de riesgo):
   - Compra ambas ramas en paralelo con órdenes micro de $3 a $5.
   - Llama a `pairing_merge.merge_positions_gasless(condition_id)` para fusionar las posiciones a 1.00$ sin coste de gas.
3. Repite este micro-bucle cientos de veces al día sin asumir riesgo direccional.
"""

import os
import sys
import json
import time
import requests
from agents.pairing_merge import merge_positions_gasless

GAMMA = "https://gamma-api.polymarket.com"
CLOB_API = "https://clob.polymarket.com"

# Umbral de arbitraje estricto (coste total menor a 97.5¢)
MAX_COMBINED_COST = 0.975
MICRO_TRADE_SIZE = 3.0  # Tamaño base por rama ($3 USD)


def fetch_candidate_markets() -> list:
    """Obtiene mercados binarios activos con alta liquidez para buscar desajustes."""
    candidates = []
    try:
        r = requests.get(f"{GAMMA}/markets?active=true&closed=false&limit=100", timeout=7)
        if r.ok:
            for m in r.json():
                tokens = m.get("clobTokenIds", [])
                if isinstance(tokens, str):
                    tokens = json.loads(tokens)
                if len(tokens) == 2 and float(m.get("liquidity", 0) or 0) > 300:
                    candidates.append({
                        "condition_id": m.get("conditionId", ""),
                        "question": m.get("question", "")[:60],
                        "token_yes": tokens[0],
                        "token_no": tokens[1],
                        "liquidity": float(m.get("liquidity", 0))
                    })
    except Exception as e:
        print(f"  [MicroArb] Error obteniendo candidatos: {e}")
    return candidates


def check_clob_spread_cost(token_yes: str, token_no: str) -> tuple[float, float, float]:
    """Consulta el mejor ask disponible en el CLOB para ambas ramas."""
    try:
        r_yes = requests.get(f"{CLOB_API}/book?token_id={token_yes}", timeout=3)
        r_no  = requests.get(f"{CLOB_API}/book?token_id={token_no}", timeout=3)

        if not r_yes.ok or not r_no.ok:
            return (1.0, 1.0, 2.0)

        book_y = r_yes.json()
        book_n = r_no.json()

        asks_y = book_y.get("asks", [])
        asks_n = book_n.get("asks", [])

        if not asks_y or not asks_n:
            return (1.0, 1.0, 2.0)

        best_ask_y = float(asks_y[0].get("price", 1.0))
        best_ask_n = float(asks_n[0].get("price", 1.0))
        combined = best_ask_y + best_ask_n

        return (best_ask_y, best_ask_n, combined)
    except Exception:
        return (1.0, 1.0, 2.0)


def run(usdc_balance: float) -> list:
    """
    Escanea y ejecuta oportunidades de micro-arbitraje garantizado ($3-$5).
    Retorna pares listos para disparar órdenes paralelas.
    """
    print("\n  ═══ PATH M: MICRO-ARBITRAGE PENNY CLIPPER (Up+Down < 1.00) ═══")
    if usdc_balance < (MICRO_TRADE_SIZE * 2):
        print(f"  [MicroArb] Saldo insuficiente (${usdc_balance:.2f} < ${MICRO_TRADE_SIZE*2:.2f})")
        return []

    candidates = fetch_candidate_markets()
    print(f"  [MicroArb] Escaneando {len(candidates)} mercados binarios líquidos en el CLOB...")

    arb_signals = []
    for c in candidates[:40]:  # Revisar los 40 más líquidos
        cond_id = c["condition_id"]
        ask_y, ask_n, combined = check_clob_spread_cost(c["token_yes"], c["token_no"])

        if combined < MAX_COMBINED_COST:
            edge_pct = (1.0 - combined) * 100
            print(f"  [MicroArb] 💎 ARBITRAJE GARANTIZADO: {c['question']}")
            print(f"    YES @ {ask_y:.3f}$ + NO @ {ask_n:.3f}$ = {combined:.3f}$ | Edge: +{edge_pct:.2f}%")

            size = min(MICRO_TRADE_SIZE, usdc_balance / 2)
            arb_signals.append({
                "type": "micro_arb_pair",
                "condition_id": cond_id,
                "market": c["question"],
                "yes_token": c["token_yes"],
                "yes_price": ask_y,
                "no_token": c["token_no"],
                "no_price": ask_n,
                "size_per_leg": size,
                "combined_cost": combined,
                "edge_pct": edge_pct,
                "confidence": 10,
                "reason": f"PENNY CLIPPER: YES({ask_y:.3f}) + NO({ask_n:.3f}) = {combined:.3f} (<1.00)"
            })
            break  # Tomar 1 por ciclo para no agotar saldo

    print(f"  [MicroArb] {len(arb_signals)} micro-arbitraje(s) encontrados")
    return arb_signals
