import sqlite3, datetime

conn = sqlite3.connect("data/scalper.db")

row = conn.execute("SELECT SUM(pnl_usdc), COUNT(*), SUM(CASE WHEN pnl_usdc>0 THEN 1 ELSE 0 END) FROM trades WHERE status='closed'").fetchone()
print(f"PnL TOTAL: {row[0]:.2f} USDC | Trades: {row[1]} | Wins: {row[2]}")
print()

print("=== PEORES TRADES ===")
rows = conn.execute("SELECT market, outcome, entry_price, exit_price, pnl_usdc, size_usdc, close_reason FROM trades WHERE status='closed' ORDER BY pnl_usdc ASC LIMIT 10").fetchall()
for r in rows:
    ex = r[3] if r[3] else 0
    print(f"  {r[4]:+.2f}$ | entry={r[2]:.3f} exit={ex:.3f} | size={r[5]:.1f}$ | {r[6]} | {str(r[0])[:50]}")

print()
print("=== PnL POR RAZON DE CIERRE ===")
rows = conn.execute("SELECT close_reason, COUNT(*), SUM(pnl_usdc), AVG(pnl_usdc) FROM trades WHERE status='closed' GROUP BY close_reason ORDER BY SUM(pnl_usdc)").fetchall()
for r in rows:
    print(f"  {str(r[0]):25} n={r[1]:3} total={r[2]:+.2f} avg={r[3]:+.3f}")

print()
print("=== ULTIMOS 15 TRADES ===")
rows = conn.execute("SELECT market, outcome, pnl_usdc, close_reason, close_time FROM trades WHERE status='closed' ORDER BY close_time DESC LIMIT 15").fetchall()
for r in rows:
    ts = datetime.datetime.fromtimestamp(r[4]).strftime("%d/%m %H:%M") if r[4] else "?"
    print(f"  {r[2]:+.2f}$ | {str(r[1]):4} | {str(r[3]):20} | {ts} | {str(r[0])[:45]}")

print()
print("=== POSICIONES ABIERTAS ===")
rows = conn.execute("SELECT market, outcome, entry_price, size_usdc, pnl_usdc, timestamp FROM trades WHERE status='open'").fetchall()
print(f"  Total abiertas: {len(rows)}")
for r in rows:
    ts = datetime.datetime.fromtimestamp(r[5]).strftime("%d/%m %H:%M") if r[5] else "?"
    print(f"  pnl={r[4]:+.2f}$ | {str(r[1]):4} @{r[2]:.3f} size={r[3]:.1f}$ | {ts} | {str(r[0])[:45]}")
