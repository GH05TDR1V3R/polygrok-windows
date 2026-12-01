"""
Smart Wallet Spy — "The Spy" (Seguimiento de las Super-Wallets de Polymarket)
================================================================================
Rastreo institucional de entradas de capital inteligente y ballenas verificadas.
"""

import os
import sys
import json
import time
import requests

DATA_API = "https://data-api.polymarket.com"
from agents.proxy_helper import get_proxies
PROXIES = get_proxies()

# Top Wallets Institucionales
TRACKED_WALLETS = {
    "0x0000000000000000000000000000000000000000": {"name": "WeatherWhale", "style": "Weather Arbitrage", "weight": 1.2},
    "0x0000000000000000000000000000000000000000": {"name": "0x2a2C_Rebalancer", "style": "Systematic Rebalancer", "weight": 1.0},
    "0x0000000000000000000000000000000000000000": {"name": "Swisstony_Oracle", "style": "Oracle Latency", "weight": 1.1},
    "0x0000000000000000000000000000000000000000": {"name": "kch123_HFT", "style": "Arbitrage HFT", "weight": 1.3},
    "0x0000000000000000000000000000000000000000": {"name": "RN1_Quant", "style": "Market Making", "weight": 1.1},
    "0x0000000000000000000000000000000000000000": {"name": "GamblingAllYouNeed", "style": "News Prob AI", "weight": 1.2},
    "0x0000000000000000000000000000000000000000": {"name": "DrPufferfish", "style": "Combinatorial Arb", "weight": 1.1},
}

_seen_tx_hashes = set()


def scan_top_wallet_activity() -> list:
    """Escanea la actividad on-chain reciente de las super-wallets y trades institucionales."""
    signals = []
    now = time.time()

    # 1. Escaneo por carteras vigiladas
    for wallet_addr, meta in TRACKED_WALLETS.items():
        try:
            url = f"{DATA_API}/activity?user={wallet_addr}&limit=4"
            r = requests.get(url, proxies=PROXIES, timeout=4)
            if not r.ok:
                continue

            activities = r.json() or []
            for act in activities:
                tx_hash = act.get("transactionHash") or act.get("id") or ""
                if not tx_hash or tx_hash in _seen_tx_hashes:
                    continue

                ts = float(act.get("timestamp", 0))
                # Filtro estricto contra la trampa de latencia (menos de 240s de antigüedad)
                if (now - ts) > 240:
                    continue

                _seen_tx_hashes.add(tx_hash)
                side = act.get("type", "").upper()
                if "BUY" not in side:
                    continue

                market_title = act.get("title", "") or act.get("question", "")
                price = float(act.get("price", 0) or 0)
                usdc_size = float(act.get("usdcSize", 0) or act.get("size", 0) or 0)
                outcome = act.get("outcome", "Yes")
                token_id = act.get("asset", "")

                if not token_id or price <= 0.05 or price >= 0.85:
                    continue

                print(f"  [SmartWalletSpy] 🐋 MOVIMIENTO DETECTADO de {meta['name']} ({meta['style']}):")
                print(f"    Compró {outcome} en '{market_title[:50]}' @ {price:.3f}$ x${usdc_size:.2f}")

                signals.append({
                    "type": "whale_copy_signal",
                    "whale_name": meta["name"],
                    "whale_style": meta["style"],
                    "market": market_title,
                    "token_id": token_id,
                    "outcome": outcome,
                    "price": price,
                    "size_usdc": 3.0,  # Tamaño plano seguro: $3.00
                    "confidence": 8,
                    "reason": f"SPY: Copiando a {meta['name']} entrada reciente ({int(now-ts)}s)"
                })
        except Exception:
            pass

    # 2. Escaneo de compras institucionales en vivo (Big Orders en mercados macro/no-5m)
    try:
        url_trades = f"{DATA_API}/trades?limit=25"
        r_t = requests.get(url_trades, proxies=PROXIES, timeout=4)
        if r_t.ok:
            for t in (r_t.json() or []):
                t_id = t.get("id") or t.get("transactionHash") or ""
                if not t_id or t_id in _seen_tx_hashes:
                    continue
                _seen_tx_hashes.add(t_id)

                if t.get("side", "").upper() != "BUY":
                    continue

                price = float(t.get("price", 0) or 0)
                sz = float(t.get("size", 0) or 0)
                usd_val = round(price * sz, 2)
                title = t.get("title", "")

                # Detectar orden ballena (>= $500 en un solo trade) con precio razonable
                if usd_val >= 500 and 0.20 <= price <= 0.75:
                    outcome = t.get("outcome", "Yes")
                    asset_id = t.get("asset", "")
                    if asset_id:
                        print(f"  [SmartWalletSpy] 🌊 FLUJO INSTITUCIONAL DETECTADO (${usd_val:.0f} USDC):")
                        print(f"    {outcome} @ {price:.3f}$ | {title[:50]}")
                        signals.append({
                            "type": "whale_copy_signal",
                            "whale_name": "InstitutionalFlow",
                            "whale_style": "High-Volume Whale",
                            "market": title,
                            "token_id": asset_id,
                            "outcome": outcome,
                            "price": price,
                            "size_usdc": 3.0,
                            "confidence": 8,
                            "reason": f"SPY: Entrada institucional masiva (${usd_val:.0f}) en {outcome} @ {price:.3f}$"
                        })
                        break
    except Exception:
        pass

    return signals


def run(usdc_balance: float) -> list:
    """
    Ejecuta el ciclo de espionaje de smart wallets.
    """
    print("\n  ═══ PATH SPY: THE SPY (Top 15 Super-Wallets Tracking) ═══")
    signals = scan_top_wallet_activity()
    print(f"  [SmartWalletSpy] {len(signals)} señal(es) de ballena fresca(s)")
    return signals
