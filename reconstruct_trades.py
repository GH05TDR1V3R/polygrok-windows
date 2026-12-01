import requests
import json
from datetime import datetime
from collections import defaultdict

w = "0x0000000000000000000000000000000000000000"

# Fetch up to 300 activities
all_acts = []
cursor = None
for page in range(5):
    url = f"https://data-api.polymarket.com/activity?user={w}&limit=100"
    if cursor:
        url += f"&cursor={cursor}"
    r = requests.get(url, timeout=10)
    if not r.ok:
        break
    data = r.json()
    if not data:
        break
    all_acts.extend(data)
    if len(data) < 100:
        break
    cursor = data[-1].get("timestamp")

print(f"Total actividades descargadas: {len(all_acts)}")

# Group activities by conditionId / asset to match BUY and SELL
assets = defaultdict(list)
for a in all_acts:
    asset = a.get("asset") or a.get("conditionId")
    assets[asset].append(a)

trades_summary = []
net_pnl = 0

for asset, acts in assets.items():
    acts_sorted = sorted(acts, key=lambda x: x.get("timestamp", 0))
    buys = [x for x in acts_sorted if x.get("side") == "BUY"]
    sells = [x for x in acts_sorted if x.get("side") == "SELL"]
    
    total_bought_usdc = sum(float(x.get("usdcSize", 0) or (float(x.get("size",0))*float(x.get("price",0)))) for x in buys)
    total_bought_shares = sum(float(x.get("size", 0)) for x in buys)
    
    total_sold_usdc = sum(float(x.get("usdcSize", 0) or (float(x.get("size",0))*float(x.get("price",0)))) for x in sells)
    total_sold_shares = sum(float(x.get("size", 0)) for x in sells)
    
    title = acts_sorted[0].get("title", "?")
    outcome = acts_sorted[0].get("outcome", "?")
    first_ts = acts_sorted[0].get("timestamp", 0)
    dt_str = datetime.fromtimestamp(first_ts).strftime("%d/%m %H:%M") if first_ts else "?"
    
    # Filter only recent (October 2026 onwards)
    if first_ts < 1790900000:  # Before Oct 2
        continue
        
    diff_usdc = total_sold_usdc - total_bought_usdc
    shares_left = total_bought_shares - total_sold_shares
    
    trades_summary.append({
        "time": dt_str,
        "title": title,
        "outcome": outcome,
        "buys": len(buys),
        "sells": len(sells),
        "bought_usdc": total_bought_usdc,
        "sold_usdc": total_sold_usdc,
        "bought_shares": total_bought_shares,
        "sold_shares": total_sold_shares,
        "diff_usdc": diff_usdc,
        "shares_left": shares_left,
        "first_price": buys[0].get("price") if buys else 0,
        "last_sell_price": sells[-1].get("price") if sells else 0
    })

print("\n" + "="*80)
print("TRADES REALIZADOS DESDE 03/10 (ULTIMAS 24-36 HORAS):")
print("="*80)

total_loss = 0
total_win = 0
total_fees_spread = 0

for t in sorted(trades_summary, key=lambda x: x["time"]):
    pnl = t["diff_usdc"]
    # If completely sold
    status = "CERRADO" if abs(t["shares_left"]) < 0.1 else f"QUEDAN {t['shares_left']:.1f} sh"
    
    # Analyze why
    comment = ""
    if t["buys"] > 0 and t["sells"] > 0 and abs(t["shares_left"]) < 0.5:
        p_buy = t["first_price"]
        p_sell = t["last_sell_price"]
        pct_chg = ((p_sell - p_buy) / max(p_buy, 0.01)) * 100
        comment = f"buy@{p_buy:.3f} -> sell@{p_sell:.3f} ({pct_chg:+.1f}%)"
    elif t["shares_left"] > 0.5:
        comment = f"Posicion abierta o expirada a 0 (coste ${t['bought_usdc']:.2f})"
        
    print(f"[{t['time']}] {pnl:+.3f}$ | {t['outcome']:4} | {status:14} | {comment:35} | {t['title'][:35]}")
    if pnl < 0:
        total_loss += pnl
    else:
        total_win += pnl

print("\n" + "="*80)
print(f"RESUMEN DESDE EL 03/10:")
print(f"Total Ganado en ventas: +${total_win:.2f}")
print(f"Total Perdido en ventas/churn: ${total_loss:.2f}")
print(f"Balance neto de ventas cerradas: ${total_win + total_loss:.2f}")
print("="*80)
