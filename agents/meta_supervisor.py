"""
Meta Supervisor Agent — Agente Autónomo Supervisor de Estrategias y Riesgo para Polymarket Scalper
Ejecuta en Orange Pi 5 de forma 100% gratuita (sin coste de API).
Monitorea continuamente el desempeño real (PnL), el régimen del mercado y adapta las estrategias activas.
"""

import os
import sys
import time
import json
import sqlite3
import requests
from datetime import datetime

# Cargar paths base
_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BASE_DIR not in sys.path:
    sys.path.insert(0, _BASE_DIR)

from dotenv import load_dotenv
load_dotenv(os.path.join(_BASE_DIR, "config", ".env"), override=True)

DB_PATH = os.path.join(_BASE_DIR, "data", "scalper.db")
CONFIG_PATH = os.path.join(_BASE_DIR, "data", "agent_strategy_config.json")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# Default configuration template
DEFAULT_CONFIG = {
    "regime": "SAFE_DEFENSIVE",
    "updated_at": "",
    "active_strategies": {
        "ENABLE_RESOLUTION_SNIPER": True,   # Preferido ILONMOK
        "ENABLE_CRYPTO5M": False,           # Blindado: nunca auto-ON
        "ENABLE_WHALE_COPY": False,
        "ENABLE_NEWS_EDGE": True,           # Fundamental / noticias
        "ENABLE_WEATHER_SNIPER": False,     # No forzar ON
        "ENABLE_MICRO_ARB": False,
        "ENABLE_LP_HOUSE": False,
        "ENABLE_SMART_SPY": False,          # No forzar ON
        "ENABLE_MEGABRAIN": False,          # No forzar ON
        "ENABLE_KRONOS_AI": False,
        "ENABLE_LEAD_LAG_ARB": True         # Preferido ILONMOK
    },
    "risk_multipliers": {
        "max_trade_usdc": 2.50,
        "max_daily_loss_usdc": 5.00,        # Stop diario seguro ($5.00)
        "stop_loss_pct": 0.15,
        "take_profit_pct": 0.08
    },
    "reasons": []
}

def send_telegram_alert(message: str) -> bool:
    """Envía notificación formateada a Telegram si está configurado."""
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return False
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        payload = {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": message,
            "parse_mode": "HTML"
        }
        r = requests.post(url, json=payload, timeout=8, proxies={"http": None, "https": None})
        return r.ok
    except Exception as e:
        print(f"  [Supervisor] Error enviando Telegram: {e}")
        return False

def load_strategy_config() -> dict:
    """Carga la configuración dinámica de estrategias o crea la inicial."""
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return dict(DEFAULT_CONFIG)

def save_strategy_config(cfg: dict):
    """Guarda la configuración dinámica de forma atómica."""
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    tmp_path = CONFIG_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, CONFIG_PATH)

def analyze_strategy_performance(hours: int = 48) -> dict:
    """
    Analiza el rendimiento en la base de datos dividiendo por tipo de estrategia.
    Retorna métricas cuantitativas clave (Win Rate, PnL total, racha reciente).
    """
    if not os.path.exists(DB_PATH):
        return {}

    cutoff = int(time.time()) - (hours * 3600)
    perf = {}

    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()

        # Categorizar por prefijo en 'market' o 'close_reason'
        query = """
            SELECT 
                CASE 
                    WHEN market LIKE '[SNIPE]%' OR close_reason LIKE '%Snipe%' OR close_reason LIKE '%Vela%' OR close_reason LIKE '%Binance%' THEN 'CRYPTO_SNIPER'
                    WHEN market LIKE '[SPY]%' THEN 'SMART_SPY'
                    WHEN market LIKE '[NEWS]%' THEN 'NEWS_EDGE'
                    WHEN market LIKE '[WEATHER]%' THEN 'WEATHER'
                    ELSE 'MEGABRAIN'
                END as strategy_category,
                COUNT(*) as total_trades,
                SUM(CASE WHEN pnl_usdc > 0 THEN 1 ELSE 0 END) as wins,
                SUM(CASE WHEN pnl_usdc < 0 THEN 1 ELSE 0 END) as losses,
                ROUND(SUM(pnl_usdc), 4) as net_pnl,
                MAX(close_time) as last_trade_time
            FROM trades
            WHERE status='closed' AND close_time >= ?
            GROUP BY strategy_category
        """
        rows = c.execute(query, (cutoff,)).fetchall()
        for r in rows:
            cat, total, wins, losses, pnl, last_t = r
            wr = round((wins / total * 100), 1) if total > 0 else 0.0
            perf[cat] = {
                "total": total,
                "wins": wins,
                "losses": losses,
                "win_rate": wr,
                "net_pnl": pnl or 0.0,
                "last_trade_time": last_t
            }

        # Analizar racha de las últimas 5 operaciones globales
        recent_trades = c.execute("""
            SELECT pnl_usdc, close_reason, market
            FROM trades
            WHERE status='closed'
            ORDER BY close_time DESC LIMIT 5
        """).fetchall()

        consecutive_losses = 0
        for t in recent_trades:
            if t[0] < 0:
                consecutive_losses += 1
            else:
                break

        conn.close()
        return {
            "by_strategy": perf,
            "consecutive_losses": consecutive_losses,
            "recent_trades": recent_trades
        }
    except Exception as e:
        print(f"  [Supervisor] Error analizando base de datos: {e}")
        return {"by_strategy": {}, "consecutive_losses": 0}

def get_crypto_market_regime() -> dict:
    """
    Consulta la API pública y gratuita de Binance para determinar el régimen de mercado (Volatilidad y Tendencia de BTC).
    Zero tokens, 100% gratuito y en tiempo real.
    """
    regime = {
        "status": "NORMAL",
        "btc_1h_change_pct": 0.0,
        "btc_24h_change_pct": 0.0,
        "high_volatility": False
    }
    try:
        sess = requests.Session()
        sess.trust_env = False  # Evitar socks proxy local en comprobaciones a Binance

        # 1. Ticker 24h
        r_24 = sess.get("https://api.binance.com/api/v3/ticker/24hr?symbol=BTCUSDT", timeout=3.5)
        if r_24.ok:
            data = r_24.json()
            regime["btc_24h_change_pct"] = float(data.get("priceChangePercent", 0.0))

        # 2. Últimas velas de 1h para medir volatilidad inmediata
        r_k = sess.get("https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=1h&limit=3", timeout=3.5)
        if r_k.ok:
            klines = r_k.json()
            if len(klines) >= 2:
                cur_k = klines[-1]
                open_p = float(cur_k[1])
                high_p = float(cur_k[2])
                low_p = float(cur_k[3])
                close_p = float(cur_k[4])

                h_l_range = (high_p - low_p) / open_p * 100
                change_1h = (close_p - open_p) / open_p * 100
                regime["btc_1h_change_pct"] = round(change_1h, 2)

                # Si el rango de 1h supera 1.8%, el mercado está demasiado agitado para 5M snipes
                if h_l_range > 1.8 or abs(change_1h) > 1.5:
                    regime["high_volatility"] = True
                    regime["status"] = "HIGH_VOLATILITY_CHOP"
                elif abs(change_1h) > 0.8:
                    regime["status"] = "TRENDING"
                else:
                    regime["status"] = "CALM_RANGE"
    except Exception as e:
        print(f"  [Supervisor] Advertencia consultando Binance: {e}")
        regime["status"] = "OFFLINE_ASSUME_CONSERVATIVE"

    return regime

def run_supervisor_evaluation(current_balance: float = 35.73, notify: bool = True) -> dict:
    """
    Ejecuta el ciclo de supervisión:
    1. Evalúa el rendimiento de cada estrategia en las últimas 48h.
    2. Evalúa el régimen de volatilidad de Bitcoin.
    3. Toma decisiones autónomas sobre qué motores prender/apagar para maximizar profit y proteger capital.
    4. Guarda la configuración en 'data/agent_strategy_config.json'.
    5. Envía reporte a Telegram si hubo cambios relevantes.
    """
    current_config = load_strategy_config()
    active_strats = dict(current_config.get("active_strategies", DEFAULT_CONFIG["active_strategies"]))
    risk_multipliers = dict(current_config.get("risk_multipliers", DEFAULT_CONFIG["risk_multipliers"]))

    perf_data = analyze_strategy_performance(hours=48)
    strats_perf = perf_data.get("by_strategy", {})
    consec_losses = perf_data.get("consecutive_losses", 0)

    market_regime = get_crypto_market_regime()
    changes = []
    reasons = []

    # ── REGLA 1: BLINDAR CRYPTO5M (ILONMOK A) ──
    # - NUNCA reactivar ENABLE_CRYPTO5M en CALM_RANGE / SAFE_DEFENSIVE / NORMAL.
    # - NUNCA apagar Resolution Sniper junto a 5M (son motores independientes).
    # - Preferidos: Lead-Lag + Resolution Sniper ON.
    crypto_perf = strats_perf.get("CRYPTO_SNIPER", {})
    crypto_total = crypto_perf.get("total", 0)
    crypto_pnl = crypto_perf.get("net_pnl", 0.0)
    crypto_wr = crypto_perf.get("win_rate", 100.0)

    user_strats = dict(current_config.get("active_strategies", {}))
    regime_status = str(market_regime.get("status", "NEUTRAL"))

    if active_strats.get("ENABLE_CRYPTO5M", False):
        reason_msg = ""
        if market_regime.get("high_volatility", False):
            reason_msg = f"Crypto 5M pausado por alta volatilidad: {regime_status}"
        elif crypto_total >= 3 and (crypto_pnl < -2.5 or crypto_wr < 60.0):
            reason_msg = f"Crypto 5M pausado por bajo rendimiento 48h: PnL={crypto_pnl:+.2f}$, WR={crypto_wr}%, Trades={crypto_total}"
        elif regime_status in ("CALM_RANGE", "SAFE_DEFENSIVE", "NORMAL", "OFFLINE_ASSUME_CONSERVATIVE", "NEUTRAL"):
            reason_msg = f"Crypto 5M blindado OFF en régimen {regime_status} (ILONMOK A)"
        else:
            reason_msg = "Crypto 5M forzado OFF por política ILONMOK A (no auto-reactivar)"
        active_strats["ENABLE_CRYPTO5M"] = False
        changes.append(f"🔴 <b>Crypto 5M: DESACTIVADO</b>\n   Motivo: {reason_msg}")
        reasons.append(reason_msg)
    else:
        # Garantizar que al escribir el JSON quede false aunque el régimen esté calmado
        active_strats["ENABLE_CRYPTO5M"] = False

    # Preferidos: Resolution Sniper + Lead-Lag (no acoplados a CRYPTO5M)
    if not active_strats.get("ENABLE_RESOLUTION_SNIPER", False):
        active_strats["ENABLE_RESOLUTION_SNIPER"] = True
        changes.append("🟢 <b>Resolution Sniper: ACTIVADO</b> (preferido ILONMOK; independiente de 5M)")
        reasons.append("Resolution Sniper preferido ON")
    if not active_strats.get("ENABLE_LEAD_LAG_ARB", False):
        active_strats["ENABLE_LEAD_LAG_ARB"] = True
        changes.append("🟢 <b>Lead-Lag Arb: ACTIVADO</b> (preferido ILONMOK)")
        reasons.append("Lead-Lag preferido ON")

    # ── REGLA 2: NO forzar Weather / SmartSpy / Megabrain ON ──
    # whale/weather/spy/mega/kronos/micro_arb/lp OFF salvo valor explícito ya presente en el JSON del usuario.
    _OFF_UNLESS_USER = (
        "ENABLE_WHALE_COPY", "ENABLE_WEATHER_SNIPER", "ENABLE_SMART_SPY",
        "ENABLE_MEGABRAIN", "ENABLE_KRONOS_AI", "ENABLE_MICRO_ARB", "ENABLE_LP_HOUSE",
    )
    for _k in _OFF_UNLESS_USER:
        if _k in user_strats:
            active_strats[_k] = bool(user_strats[_k])
        else:
            active_strats[_k] = False

    # News Edge: respetar valor ya presente; default True solo si ausente
    if "ENABLE_NEWS_EDGE" in user_strats:
        active_strats["ENABLE_NEWS_EDGE"] = bool(user_strats["ENABLE_NEWS_EDGE"])
    else:
        active_strats.setdefault("ENABLE_NEWS_EDGE", True)

    # Cierre duro: CRYPTO5M siempre false al persistir
    active_strats["ENABLE_CRYPTO5M"] = False

    # ── REGLA 3: PRESERVAR risk_multipliers del JSON (ILONMOK B los aplica de verdad) ──
    # Solo rellenar huecos; no pisar techos ya fijados por el operador (p.ej. max_trade 2.5).
    _rm_defaults = dict(DEFAULT_CONFIG["risk_multipliers"])
    _rm_user = dict(current_config.get("risk_multipliers") or {})
    risk_multipliers = dict(_rm_defaults)
    risk_multipliers.update({k: v for k, v in _rm_user.items() if v is not None})
    if not _rm_user:
        safe_trade_size = max(1.0, min(round(current_balance * 0.035, 2), 2.50))
        safe_daily_loss = max(2.50, round(current_balance * 0.10, 2))
        risk_multipliers["max_trade_usdc"] = safe_trade_size
        risk_multipliers["max_daily_loss_usdc"] = safe_daily_loss
        changes.append(f"⚖️ <b>Ajuste de Sizing (defaults):</b> Max trade = ${safe_trade_size:.2f} | Stop Diario = -${safe_daily_loss:.2f}")

    # ── REGLA 4: CIRCUIT BREAKER POR RACHA NEGATIVA ──
    if consec_losses >= 3:
        reasons.append(f"Alerta: {consec_losses} pérdidas consecutivas registradas.")
        changes.append(f"⚠️ <b>Alerta de Racha:</b> {consec_losses} pérdidas consecutivas detectadas.")

    # Guardar nueva configuración
    new_config = {
        "regime": market_regime["status"],
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "btc_1h_change": market_regime["btc_1h_change_pct"],
        "active_strategies": active_strats,
        "risk_multipliers": risk_multipliers,
        "reasons": reasons
    }
    save_strategy_config(new_config)

    # Notificar por Telegram si hubo cambios o si se fuerza reporte
    if changes and notify:
        msg = (
            f"🤖 <b>SUPERVISOR OPI5 — AJUSTE DE ESTRATEGIAS</b>\n\n"
            f"💰 <b>Balance Actual:</b> ${current_balance:.2f} USDC\n"
            f"📊 <b>Régimen BTC:</b> {market_regime['status']} (1h: {market_regime['btc_1h_change_pct']:+0.2f}%)\n\n"
            f"<b>Acciones Tomadas:</b>\n" + "\n".join(changes) + "\n\n"
            f"🎯 <b>Estrategias Prioritarias:</b> Lead-Lag Arb + Resolution Sniper (CRYPTO5M OFF; ILONMOK A)."
        )
        send_telegram_alert(msg)

    return new_config

if __name__ == "__main__":
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Ejecutando evaluación del Supervisor...")
    res = run_supervisor_evaluation(current_balance=35.73, notify=True)
    print(json.dumps(res, indent=2))
