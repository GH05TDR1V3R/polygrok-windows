import os
import requests
import json
from datetime import datetime
from dotenv import load_dotenv

load_dotenv("config/.env", override=True)

# (your Polygon wallet address) — filled from config/.env when present
w = os.getenv("WALLET_ADDRESS") or os.getenv("POLYGON_WALLET") or "0x0000000000000000000000000000000000000000"

print("="*60)
print(f"ANALISIS DE LA WALLET: {w}")
print("="*60)

# 1. USDC Balance
# Official Circle native USDC on Polygon PoS (public token contract, not a user wallet):
# https://developers.circle.com/stablecoins/usdc-contract-addresses
usdc_contract = "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359"
data = "0x70a08231000000000000000000000000" + w[2:].lower()
payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "eth_call",
    "params": [{"to": usdc_contract, "data": data}, "latest"],
    "id": 1
})
try:
    r = requests.post("https://polygon-bor-rpc.publicnode.com", data=payload,
                      headers={"Content-Type": "application/json"}, timeout=8)
    if r.ok:
        bal = int(r.json()["result"], 16) / 1e6
        print(f"Balance USDC en Polygon: ${bal:.2f}")
except Exception as e:
    print(f"Error RPC balance: {e}")

# 2. Open Positions
print("\n--- POSICIONES ACTUALES EN POLYMARKET ---")
try:
    r = requests.get(f"https://data-api.polymarket.com/positions?user={w}&sizeThreshold=0", timeout=10)
    if r.ok:
        pos_list = r.json()
        print(f"Total posiciones devueltas: {len(pos_list)}")
        tot_val = 0
        tot_initial = 0
        for p in pos_list:
            title = p.get("title", "?")
            outcome = p.get("outcome", "?")
            size = float(p.get("size", 0) or 0)
            avg_price = float(p.get("avgPrice", 0) or 0)
            cur_price = float(p.get("curPrice", 0) or 0)
            cur_val = float(p.get("currentValue", 0) or 0)
            cash_pnl = float(p.get("cashPnl", 0) or 0)
            percent_pnl = float(p.get("percentPnl", 0) or 0)
            tot_val += cur_val
            tot_initial += (size * avg_price)
            print(f"- {title[:40]} | {outcome} | Size: {size:.1f} | Buy: ${avg_price:.3f} | Cur: ${cur_price:.3f} | Val: ${cur_val:.2f} | PnL: ${cash_pnl:.2f} ({percent_pnl:.1f}%)")
        print(f"Valor total posiciones: ${tot_val:.2f} (Inversion original: ${tot_initial:.2f})")
except Exception as e:
    print(f"Error positions: {e}")

# 3. Closed Positions PnL
print("\n--- POSICIONES CERRADAS HISTORICAS ---")
try:
    r = requests.get(f"https://data-api.polymarket.com/closed-positions?user={w}&limit=100", timeout=10)
    if r.ok:
        closed = r.json()
        print(f"Total posiciones cerradas: {len(closed)}")
        pnl_sum = 0
        wins = 0
        losses = 0
        categories = {"crypto": {"pnl": 0, "count": 0, "wins": 0, "losses": 0}, "sports": {"pnl": 0, "count": 0, "wins": 0, "losses": 0}, "other": {"pnl": 0, "count": 0, "wins": 0, "losses": 0}}
        print(f"\nDETALLE DE POSICIONES CERRADAS:")
        for c in closed:
            pnl = float(c.get("realizedPnl", 0) or 0)
            pnl_sum += pnl
            if pnl > 0.005: wins += 1
            elif pnl < -0.005: losses += 1
            
            title = c.get("title", "")
            cat = "other"
            if any(k in title.lower() for k in ["bitcoin", "btc", "eth", "ethereum", "solana", "sol", "xrp", "bnb", "up or down", "5m"]):
                cat = "crypto"
            elif any(k in title.lower() for k in ["spread", "win", "fc", "vs", "cup", "league", "padres", "brewers", "state", "finland"]):
                cat = "sports"
            
            categories[cat]["pnl"] += pnl
            categories[cat]["count"] += 1
            if pnl > 0.005: categories[cat]["wins"] += 1
            elif pnl < -0.005: categories[cat]["losses"] += 1

            ts = c.get("timestamp", 0)
            dt_str = datetime.fromtimestamp(ts).strftime("%d/%m %H:%M") if ts else "?"
            print(f"  [{dt_str}] {pnl:+.3f}$ | avgBuy={c.get('avgPrice',0):.3f} cur={c.get('curPrice',0):.2f} | size={c.get('totalBought',0):.1f} | {c.get('outcome')} | {title[:40]}")
            
        print(f"\nPnL acumulado cerradas: ${pnl_sum:.2f}")
        print(f"Wins: {wins} | Losses: {losses} | Win Rate: {wins/max(wins+losses,1)*100:.1f}%")
        print(f"Desglose por categorias:")
        for cat, data in categories.items():
            tot = data['wins'] + data['losses']
            wr = (data['wins'] / max(tot, 1)) * 100
            print(f"  * {cat.upper()}: PnL ${data['pnl']:+.2f} ({data['count']} pos, WR: {wr:.1f}%)")
except Exception as e:
    print(f"Error closed: {e}")

# 4. Activity breakdown
print("\n--- ANALISIS DE TRADES RECIENTES (ULTIMOS 100) ---")
try:
    r = requests.get(f"https://data-api.polymarket.com/activity?user={w}&limit=100", timeout=10)
    if r.ok:
        acts = r.json()
        print(f"Total eventos actividad: {len(acts)}")
        trades_buy = [a for a in acts if a.get("side") == "BUY"]
        trades_sell = [a for a in acts if a.get("side") == "SELL"]
        print(f"Compras: {len(trades_buy)} | Ventas: {len(trades_sell)}")
except Exception as e:
    print(f"Error activity: {e}")
