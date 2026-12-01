"""Telegram Agent — Alertas de trades + estado del scalper"""
import os, json, time, sqlite3, requests
from datetime import datetime
from dotenv import load_dotenv

load_dotenv("config/.env", override=True)

TELEGRAM_TOKEN   = os.getenv("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
DB_PATH          = "data/scalper.db"

def is_configured() -> bool:
    return bool(TELEGRAM_TOKEN) and bool(TELEGRAM_CHAT_ID)

def send_message(text: str, parse_mode: str = "HTML") -> bool:
    """Envía mensaje a Telegram"""
    if not is_configured():
        print("[Telegram] No configurado — agrega TELEGRAM_TOKEN y TELEGRAM_CHAT_ID al .env")
        return False
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        r = requests.post(url, json={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text,
            "parse_mode": parse_mode,
        }, timeout=10, proxies={"http": None, "https": None})
        return r.json().get("ok", False)
    except Exception as e:
        print(f"[Telegram] Error: {e}")
        return False

def send_trade_alert(trade_type: str, side: str, outcome: str, price: float,
                     size_usdc: float, confidence: int, reason: str, pnl: float = None):
    """Alerta de trade abierto o cerrado"""
    if trade_type == "open":
        emoji = "🟢" if side == "BUY" else "🔴"
        usdc = get_wallet_balance()
        msg = (
            f"{emoji} <b>NUEVO TRADE</b>\n"
            f"Side: {side} {outcome}\n"
            f"Precio: ${price:.4f}\n"
            f"Tamaño: ${size_usdc:.2f} USDC\n"
            f"Confianza: {confidence}/10\n"
            f"Razon: {reason[:80]}\n"
            f"💰 Wallet: ${usdc:.2f} USDC"
        )
    elif trade_type == "close":
        emoji = "✅" if pnl and pnl >= 0 else "❌"
        sign = "+" if pnl and pnl >= 0 else ""
        usdc = get_wallet_balance()
        msg = (
            f"{emoji} <b>TRADE CERRADO</b>\n"
            f"{side} {outcome}\n"
            f"P&L: {sign}{pnl:.4f} USDC\n"
            f"Razon: {reason[:60]}\n"
            f"💰 Wallet: ${usdc:.2f} USDC"
        )
    elif trade_type == "sl":
        usdc = get_wallet_balance()
        msg = (
            f"🛑 <b>STOP LOSS</b>\n"
            f"{side} {outcome}\n"
            f"P&L: {pnl:.4f} USDC\n"
            f"Razon: {reason[:60]}\n"
            f"💰 Wallet: ${usdc:.2f} USDC"
        )
    else:
        return False
    return send_message(msg)

def get_wallet_balance() -> float:
    """Obtiene balance USDC real de Polymarket (CLOB deposit wallet con fallback RPC)"""
    try:
        from agents.portfolio_tracker import get_live_portfolio_data
        cash, _, _, _ = get_live_portfolio_data()
        return round(cash, 2)
    except Exception:
        pass
    try:
        from agents.executor import get_clob_balance
        clob_bal = get_clob_balance()
        if clob_bal >= 0:
            return round(clob_bal, 2)
    except Exception:
        pass
    try:
        import json, requests
        addr = os.getenv("POLYGON_WALLET", "")
        if not addr:
            return 0
        usdc_data = "0x70a08231000000000000000000000000" + addr[2:].lower()
        payload = json.dumps({"jsonrpc":"2.0","method":"eth_call",
            "params":[{"to":"0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359",  # Official Circle native USDC on Polygon PoS
                       "data":usdc_data},"latest"],"id":1}).encode()
        r = requests.post("https://polygon-bor-rpc.publicnode.com", data=payload,
            headers={"Content-Type":"application/json"}, timeout=8)
        return int(r.json()["result"], 16) / 1e6
    except:
        return 0

def send_status_report():
    """Informe de estado del scalper con balance real"""
    try:
        conn = sqlite3.connect(DB_PATH)
        n_total = conn.execute("SELECT COUNT(*) FROM trades").fetchone()[0] or 0
        n_open = conn.execute("SELECT COUNT(*) FROM trades WHERE status='open'").fetchone()[0] or 0
        n_closed = conn.execute("SELECT COUNT(*) FROM trades WHERE status='closed'").fetchone()[0] or 0
        wins = conn.execute("SELECT COUNT(*) FROM trades WHERE status='closed' AND pnl_usdc > 0").fetchone()[0] or 0
        pnl = conn.execute("SELECT SUM(pnl_usdc) FROM trades WHERE status='closed'").fetchone()[0] or 0
        whales = conn.execute("SELECT COUNT(*) FROM whale_trades").fetchone()[0] or 0
        conn.close()
    except:
        n_total = 0; n_open = 0; n_closed = 0; wins = 0; pnl = 0.0; whales = 0

    usdc = get_wallet_balance()
    wr = round(wins / n_closed * 100) if n_closed > 0 else 0
    sign = "+" if pnl >= 0 else ""

    msg = (
        f"📊 <b>QUANT BOT — REPORTE</b>\n"
        f"{datetime.now().strftime('%H:%M  %d/%m/%Y')}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"💰 Wallet: ${usdc:.2f} USDC\n"
        f"🏆 P&L Total: {sign}{pnl:.2f} USDC\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Predicciones: {n_total:,}\n"
        f"Abiertos: {n_open}  |  Cerrados: {n_closed}\n"
        f"Win rate: {wr}%\n"
        f"Whales detectadas: {whales}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Dashboard: http://localhost:8052"
    )
    return send_message(msg)

def send_critical_alert(error_type: str, detail: str):
    """Alerta crítica — bot caído, balance bajo, error grave"""
    icons = {
        "balance_low":    "🪫",
        "bot_error":      "💥",
        "sell_blocked":   "🔒",
        "daily_loss":     "📉",
        "no_funds":       "💸",
    }
    icon = icons.get(error_type, "⚠️")
    msg = (
        f"{icon} <b>ALERTA CRÍTICA — {error_type.upper()}</b>\n"
        f"{datetime.now().strftime('%H:%M  %d/%m/%Y')}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{detail[:200]}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Revisa el bot en: http://localhost:8052"
    )
    return send_message(msg)


def send_daily_report():
    """Reporte diario automático — P&L del día, win rate, balance"""
    from datetime import date
    today = date.today().strftime("%Y-%m-%d")
    try:
        conn = sqlite3.connect(DB_PATH)
        daily_pnl  = float(conn.execute(
            "SELECT COALESCE(SUM(pnl_usdc),0) FROM trades WHERE status='closed' AND date(close_time,'unixepoch')=?",
            (today,)).fetchone()[0])
        daily_trades = conn.execute(
            "SELECT COUNT(*) FROM trades WHERE date(timestamp,'unixepoch')=?",
            (today,)).fetchone()[0]
        daily_wins   = conn.execute(
            "SELECT COUNT(*) FROM trades WHERE status='closed' AND pnl_usdc>0 AND date(close_time,'unixepoch')=?",
            (today,)).fetchone()[0]
        total_pnl  = float(conn.execute(
            "SELECT COALESCE(SUM(pnl_usdc),0) FROM trades WHERE status='closed'").fetchone()[0])
        open_n     = conn.execute("SELECT COUNT(*) FROM trades WHERE status='open'").fetchone()[0]
        # Top 3 mercados ganadores del día
        top3 = conn.execute("""
            SELECT market, SUM(pnl_usdc) as total
            FROM trades WHERE status='closed' AND date(close_time,'unixepoch')=?
            GROUP BY market ORDER BY total DESC LIMIT 3
        """, (today,)).fetchall()
        conn.close()
    except:
        daily_pnl=daily_trades=daily_wins=0; total_pnl=0; open_n=0; top3=[]

    wr = round(daily_wins / daily_trades * 100) if daily_trades > 0 else 0
    usdc = get_wallet_balance()
    sign = "+" if daily_pnl >= 0 else ""
    emoji = "🟢" if daily_pnl >= 0 else "🔴"

    top3_txt = ""
    for m, p in top3:
        s = "+" if p >= 0 else ""
        top3_txt += f"  • {m[:35]}: {s}{p:.3f}\n"

    msg = (
        f"☀️ <b>REPORTE DIARIO — {today}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"💰 Balance: ${usdc:.2f} USDC\n"
        f"{emoji} P&L hoy: {sign}${daily_pnl:.3f} USDC\n"
        f"📊 P&L total: ${total_pnl:.3f} USDC\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Trades hoy:  {daily_trades}\n"
        f"Win rate:    {wr}%  ({daily_wins}W / {daily_trades-daily_wins}L)\n"
        f"Abiertas:    {open_n}\n"
    )
    if top3_txt:
        msg += f"━━━━━━━━━━━━━━━━━━\n🏆 Top mercados:\n{top3_txt}"
    msg += f"━━━━━━━━━━━━━━━━━━\nDashboard: http://localhost:8052"
    return send_message(msg)


def send_startup():
    """Mensaje de inicio con balance"""
    usdc = get_wallet_balance()
    msg = (
        f"🤖 <b>POLY-GROK iniciado</b>\n"
        f"{datetime.now().strftime('%H:%M  %d/%m/%Y')}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"💰 Wallet: ${usdc:.2f} USDC\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Path A: 🐋 Copy Whales\n"
        f"Path B: 🧠 AI Trader (xAI Grok Oracle)\n"
        f"Modo: {'🧪 DRY RUN' if os.getenv('DRY_RUN', 'true').lower() == 'true' else '🔴 LIVE'}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Dashboard: http://localhost:8052"
    )
    return send_message(msg)
