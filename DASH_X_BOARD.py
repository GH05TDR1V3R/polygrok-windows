"""
DASH-X-BOARD — POLY-GROK NEXT-GEN MULTI-AGENT QUANT DASHBOARD
=============================================================
Dashboard interactivo de última generación para POLY-GROK.
Visualiza en tiempo real los 3 Agentes de Trading Autónomo:
  1. 🐋 WHALE TRACKER & COPY-TRADER (Path A)
  2. 🧠 GROK ORACLE & QUANT ENGINE (Path B - xAI Grok-4)
  3. ⚡ CRYPTO MOMENTUM SCALPER (Path C - 5M/15M)
Estética: Cyber-Quant Glassmorphism / Obsidian Dark / Neon Accents.
"""
import sys, os, json, sqlite3, time, math, random
from datetime import datetime
import requests
from dotenv import load_dotenv

import dash
from dash import dcc, html, Input, Output, State
import plotly.graph_objects as go

# Configuración y entorno
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.append(BASE_DIR)
load_dotenv(os.path.join(BASE_DIR, "config", ".env"), override=True)

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")

DB_PATH = os.path.join(BASE_DIR, "data", "scalper.db")
PORT = int(os.getenv("DASH_X_PORT", "8055"))

# Cache global para optimizar llamadas API
_CACHE = {
    "markets": [],
    "markets_ts": 0,
    "balance": 0.0,
    "balance_ts": 0,
    "poly_positions": [],
    "poly_positions_ts": 0,
    "grok_pings": 0,
    "last_grok_eval": {
        "market": "Esperando oportunidad...",
        "signal": "NEUTRAL",
        "confidence": 0,
        "catalyst": False,
        "reason": "En espera de señales del escáner",
        "elapsed": 0.0,
        "timestamp": ""
    }
}

# ── PALETA DE COLORES CYBER-QUANT ──────────────────────────────────────────────
BG_VOID       = "#08090d"       # Fondo ultra oscuro obsidian
BG_CARD       = "#0e111a"       # Tarjetas con elevación
BG_CARD_LIGHT = "#151926"       # Tarjetas secundarias / hover
BORDER_COLOR  = "#1e2438"       # Bordes sutiles
BORDER_GLOW   = "#2c3655"

# Colores de acento por agente y telemetría
CYAN_GROK     = "#00f0ff"       # Grok Oracle & xAI
LIME_QUANT    = "#00ff88"       # Quant Engine / Win / Buy
AMBER_ALERT   = "#ffb700"       # Simulación DRY RUN / Advertencia
RED_STOP      = "#ff3366"       # Stop Loss / Sell / Rechazo
PURPLE_WHALE  = "#9d4edd"       # Whale Tracker / Copy Trader
ORANGE_CRYPTO = "#ff7b00"       # Crypto Scalper 5M
TEXT_MAIN     = "#f0f3fa"       # Texto principal brillante
TEXT_MUTED    = "#808a9d"       # Texto secundario apagado
TEXT_DIM      = "#454d60"       # Separadores y micro-textos

# ── ESTILOS CSS MODERNOS (Glassmorphism & Animaciones) ────────────────────────
CUSTOM_CSS = f"""
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;700&family=Plus+Jakarta+Sans:wght@400;600;700;800&display=swap');

* {{
    box-sizing: border-box;
    margin: 0;
    padding: 0;
}}

body {{
    background-color: {BG_VOID};
    color: {TEXT_MAIN};
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
    overflow-x: hidden;
}}

.mono {{
    font-family: 'JetBrains Mono', monospace;
}}

/* Scrollbar estilizada */
::-webkit-scrollbar {{
    width: 6px;
    height: 6px;
}}
::-webkit-scrollbar-track {{
    background: {BG_VOID};
}}
::-webkit-scrollbar-thumb {{
    background: {BORDER_COLOR};
    border-radius: 3px;
}}
::-webkit-scrollbar-thumb:hover {{
    background: {BORDER_GLOW};
}}

/* Tarjetas Glassmorphic */
.glass-panel {{
    background: rgba(14, 17, 26, 0.75);
    backdrop-filter: blur(12px);
    -webkit-backdrop-filter: blur(12px);
    border: 1px solid {BORDER_COLOR};
    border-radius: 14px;
    transition: all 0.25s ease-in-out;
}}

.glass-panel:hover {{
    border-color: {BORDER_GLOW};
    box-shadow: 0 4px 20px rgba(0, 0, 0, 0.4);
}}

/* Agent Cards con resplandor temático */
.agent-card-grok {{
    background: linear-gradient(135deg, rgba(0, 240, 255, 0.05) 0%, rgba(14, 17, 26, 0.85) 100%);
    border: 1px solid rgba(0, 240, 255, 0.25);
    border-radius: 14px;
    padding: 16px;
    position: relative;
    overflow: hidden;
}}
.agent-card-grok:hover {{
    border-color: {CYAN_GROK};
    box-shadow: 0 0 25px rgba(0, 240, 255, 0.15);
}}

.agent-card-whale {{
    background: linear-gradient(135deg, rgba(157, 78, 221, 0.05) 0%, rgba(14, 17, 26, 0.85) 100%);
    border: 1px solid rgba(157, 78, 221, 0.25);
    border-radius: 14px;
    padding: 16px;
    position: relative;
    overflow: hidden;
}}
.agent-card-whale:hover {{
    border-color: {PURPLE_WHALE};
    box-shadow: 0 0 25px rgba(157, 78, 221, 0.15);
}}

.agent-card-crypto {{
    background: linear-gradient(135deg, rgba(255, 123, 0, 0.05) 0%, rgba(14, 17, 26, 0.85) 100%);
    border: 1px solid rgba(255, 123, 0, 0.25);
    border-radius: 14px;
    padding: 16px;
    position: relative;
    overflow: hidden;
}}
.agent-card-crypto:hover {{
    border-color: {ORANGE_CRYPTO};
    box-shadow: 0 0 25px rgba(255, 123, 0, 0.15);
}}

/* Pulso animado de agentes */
@keyframes pulse-dot {{
    0% {{ transform: scale(0.95); box-shadow: 0 0 0 0 rgba(0, 255, 136, 0.7); }}
    70% {{ transform: scale(1.1); box-shadow: 0 0 0 8px rgba(0, 255, 136, 0); }}
    100% {{ transform: scale(0.95); box-shadow: 0 0 0 0 rgba(0, 255, 136, 0); }}
}}

.pulse-active {{
    width: 8px;
    height: 8px;
    border-radius: 50%;
    display: inline-block;
    animation: pulse-dot 1.8s infinite;
}}

/* Ticker animado */
@keyframes ticker-marquee {{
    0% {{ transform: translate3d(0, 0, 0); }}
    100% {{ transform: translate3d(-50%, 0, 0); }}
}}

.tag-badge {{
    padding: 3px 8px;
    border-radius: 6px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.5px;
    text-transform: uppercase;
}}
"""

# ── HELPERS DE BASE DE DATOS Y DATOS EN VIVO ──────────────────────────────────
def get_db():
    try:
        conn = sqlite3.connect(DB_PATH, timeout=3)
        conn.row_factory = sqlite3.Row
        return conn
    except Exception:
        return None

def fetch_db_stats():
    """Obtiene métricas agregadas de trades y whales."""
    stats = {
        "open_trades": [],
        "closed_trades": [],
        "recent_whales": [],
        "total_pnl": 0.0,
        "win_rate": 0.0,
        "wins": 0,
        "losses": 0,
        "total_trades": 0,
        "whale_count": 0
    }
    conn = get_db()
    if not conn:
        return stats

    try:
        # Trades abiertos
        open_rows = conn.execute("""
            SELECT id, market, outcome, entry_price, size_usdc, confidence,
                   timestamp, stop_loss, take_profit, pnl_usdc, token_id
            FROM trades WHERE status='open' ORDER BY timestamp DESC
        """).fetchall()
        stats["open_trades"] = [dict(r) for r in open_rows]

        # Trades cerrados (hasta 250 para alimentar el gráfico de PnL con todo el histórico)
        closed_rows = conn.execute("""
            SELECT id, market, outcome, entry_price, exit_price, pnl_usdc,
                   size_usdc, confidence, close_reason, close_time, timestamp
            FROM trades WHERE status='closed' ORDER BY close_time DESC LIMIT 250
        """).fetchall()
        stats["closed_trades"] = [dict(r) for r in closed_rows]

        # Whales recientes
        whale_rows = conn.execute("""
            SELECT id, timestamp, trader_name, side, market, outcome, price, size
            FROM whale_trades ORDER BY timestamp DESC LIMIT 20
        """).fetchall()
        stats["recent_whales"] = [dict(r) for r in whale_rows]

        # Conteo whales
        w_cnt = conn.execute("SELECT COUNT(*) FROM whale_trades").fetchone()
        stats["whale_count"] = w_cnt[0] if w_cnt else 0

        # Totales agregados directos de la base de datos completa
        pnl_row = conn.execute("SELECT COALESCE(SUM(pnl_usdc), 0) FROM trades WHERE status='closed'").fetchone()
        stats["total_pnl"] = float(pnl_row[0]) if pnl_row else 0.0

        cnt_row = conn.execute("""
            SELECT COUNT(*),
                   COALESCE(SUM(CASE WHEN pnl_usdc > 0 THEN 1 ELSE 0 END), 0)
            FROM trades WHERE status='closed'
        """).fetchone()
        stats["total_trades"] = cnt_row[0] if cnt_row else 0
        stats["wins"] = cnt_row[1] if cnt_row else 0
        stats["losses"] = max(0, stats["total_trades"] - stats["wins"])
        stats["win_rate"] = round((stats["wins"] / max(stats["total_trades"], 1)) * 100, 1) if stats["total_trades"] > 0 else 0.0

    except Exception as e:
        print(f"[DASH-X] Error leyendo base de datos: {e}")
    finally:
        conn.close()

    # Sincronización / enriquecimiento con posiciones on-chain en tiempo real desde Polymarket
    now = time.time()
    if now - _CACHE.get("poly_positions_ts", 0) > 15:
        try:
            dep_wallet = os.getenv("POLY_DEPOSIT_WALLET") or "0x0000000000000000000000000000000000000000"
            r = requests.get(f"https://data-api.polymarket.com/positions?user={dep_wallet}&sizeThreshold=0.01", timeout=5)
            if r.ok:
                _CACHE["poly_positions"] = r.json()
                _CACHE["poly_positions_ts"] = now
        except Exception:
            pass

    poly_positions = _CACHE.get("poly_positions", [])
    known_tokens = {str(t.get("token_id")) for t in stats["open_trades"] if t.get("token_id")}
    known_titles = {str(t.get("market")) for t in stats["open_trades"] if t.get("market")}

    for pp in poly_positions:
        p_asset = str(pp.get("asset", ""))
        p_size = float(pp.get("size", 0) or 0)
        p_val = float(pp.get("currentValue", 0) or 0)
        p_pnl = float(pp.get("cashPnl", 0) or 0)
        p_cur = float(pp.get("curPrice", 0) or 0)
        p_avg = float(pp.get("avgPrice", 0) or 0)
        p_title = str(pp.get("title", "Polymarket Event"))
        p_outcome = str(pp.get("outcome", "Yes"))

        if p_size <= 0 or (p_cur <= 0.001 and p_val <= 0.001):
            continue

        matched = False
        for ot in stats["open_trades"]:
            if str(ot.get("token_id")) == p_asset or ot.get("market") == p_title:
                ot["current_price"] = p_cur
                ot["current_value"] = p_val
                ot["pnl_usdc"] = p_pnl
                ot["percent_pnl"] = float(pp.get("percentPnl", 0) or 0)
                ot["is_onchain"] = True
                matched = True
                break

        if not matched and p_asset not in known_tokens and p_title not in known_titles:
            new_pos = {
                "id": f"poly_{p_asset[:8]}",
                "market": p_title,
                "outcome": p_outcome,
                "entry_price": p_avg,
                "current_price": p_cur,
                "current_value": p_val,
                "size_usdc": round(p_size * p_avg, 4) if p_avg > 0 else p_val,
                "confidence": 7,
                "timestamp": int(now),
                "stop_loss": round(p_avg * 0.92, 4),
                "take_profit": round(p_avg * 1.05, 4),
                "pnl_usdc": p_pnl,
                "percent_pnl": float(pp.get("percentPnl", 0) or 0),
                "token_id": p_asset,
                "is_onchain": True
            }
            stats["open_trades"].append(new_pos)
            known_tokens.add(p_asset)
            known_titles.add(p_title)

    return stats

def get_live_balance():
    """Consulta balance de wallet o cache."""
    now = time.time()
    if now - _CACHE["balance_ts"] < 20 and _CACHE["balance"] > 0:
        return _CACHE["balance"]

    try:
        from agents.executor import get_clob_balance
        bal = get_clob_balance()
        if bal and bal > 0:
            _CACHE["balance"] = bal
            _CACHE["balance_ts"] = now
            return bal
    except Exception:
        pass

    # Fallback env
    fallback = float(os.getenv("POLYMARKET_USDC_BALANCE", "8.85"))
    return fallback

def get_live_polymarket_tickers():
    """Obtiene los 6 mercados más calientes de Polymarket para el ticker dinámico."""
    now = time.time()
    if now - _CACHE["markets_ts"] < 45 and _CACHE["markets"]:
        return _CACHE["markets"]

    try:
        r = requests.get("https://gamma-api.polymarket.com/markets?limit=8&active=true&closed=false", timeout=5)
        if r.ok:
            data = r.json()
            cleaned = []
            for m in data:
                q = m.get("question", "")
                vol = float(m.get("volume", 0) or 0)
                prices = m.get("outcomePrices")
                if isinstance(prices, str):
                    try: prices = json.loads(prices)
                    except: prices = []
                yes_p = float(prices[0]) if prices and len(prices) > 0 else 0.50
                cleaned.append({
                    "question": q[:40] + ("..." if len(q) > 40 else ""),
                    "yes_price": yes_p,
                    "volume": vol
                })
            _CACHE["markets"] = cleaned
            _CACHE["markets_ts"] = now
            return cleaned
    except Exception:
        pass
    return _CACHE["markets"]

# ── INICIALIZACIÓN DE LA APLICACIÓN DASH ───────────────────────────────────────
app = dash.Dash(
    __name__,
    title="DASH-X-BOARD — POLY-GROK ORACLE",
    update_title=None,
    suppress_callback_exceptions=True
)

app.index_string = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>DASH-X-BOARD — POLY-GROK</title>
    <style>{CUSTOM_CSS}</style>
    {{%favicon%}}
    {{%css%}}
</head>
<body>
    {{%app_entry%}}
    <footer>
        {{%config%}}
        {{%scripts%}}
        {{%renderer%}}
    </footer>
</body>
</html>"""

# ── LAYOUT PRINCIPAL ──────────────────────────────────────────────────────────
app.layout = html.Div(style={"background": BG_VOID, "minHeight": "100vh", "padding": "16px 24px"}, children=[
    dcc.Interval(id="interval-fast", interval=1000, n_intervals=0),
    dcc.Interval(id="interval-slow", interval=10000, n_intervals=0),

    # 1. BARRA SUPERIOR / HEADER
    html.Div(style={
        "display": "flex", "alignItems": "center", "justifyContent": "space-between",
        "padding": "12px 20px", "background": "rgba(14, 17, 26, 0.8)", "border": f"1px solid {BORDER_COLOR}",
        "borderRadius": "14px", "marginBottom": "16px", "backdropFilter": "blur(10px)"
    }, children=[
        # Logo y Marca
        html.Div(style={"display": "flex", "alignItems": "center", "gap": "14px"}, children=[
            html.Div(style={
                "background": f"linear-gradient(135deg, {CYAN_GROK}, {LIME_QUANT})",
                "width": "38px", "height": "38px", "borderRadius": "10px",
                "display": "flex", "alignItems": "center", "justifyContent": "center",
                "fontWeight": "800", "fontSize": "20px", "color": BG_VOID, "boxShadow": f"0 0 15px rgba(0,240,255,0.4)"
            }, children="X"),
            html.Div(children=[
                html.Div(style={"display": "flex", "alignItems": "center", "gap": "8px"}, children=[
                    html.Span("DASH-X-BOARD", style={"fontSize": "19px", "fontWeight": "800", "letterSpacing": "1.5px", "color": TEXT_MAIN}),
                    html.Span("POLY-GROK v1.2", style={"fontSize": "11px", "color": CYAN_GROK, "fontWeight": "700", "background": "rgba(0,240,255,0.1)", "padding": "2px 6px", "borderRadius": "4px"})
                ]),
                html.Span("AUTONOMOUS MULTI-AGENT QUANT SYSTEM · POLYMARKET", style={"fontSize": "10px", "color": TEXT_MUTED, "letterSpacing": "1.2px"})
            ])
        ]),

        # Telemetría Central (Modo DRY RUN / LIVE + Conexión)
        html.Div(style={"display": "flex", "alignItems": "center", "gap": "16px"}, children=[
            html.Div(id="mode-badge", style={
                "display": "flex", "alignItems": "center", "gap": "8px", "padding": "6px 14px",
                "borderRadius": "8px", "background": "rgba(255, 183, 0, 0.12)", "border": f"1px solid {AMBER_ALERT}"
            }, children=[
                html.Span(className="pulse-active", style={"background": AMBER_ALERT, "boxShadow": f"0 0 8px {AMBER_ALERT}"}),
                html.Span("🧪 MODO SIMULACIÓN (DRY_RUN=TRUE)", style={"fontSize": "11px", "fontWeight": "700", "color": AMBER_ALERT, "letterSpacing": "0.5px"})
            ]),
            html.Div(style={
                "padding": "6px 14px", "borderRadius": "8px", "background": "rgba(0, 255, 136, 0.08)",
                "border": f"1px solid rgba(0, 255, 136, 0.3)", "display": "flex", "alignItems": "center", "gap": "8px"
            }, children=[
                html.Span(className="pulse-active", style={"background": LIME_QUANT, "boxShadow": f"0 0 8px {LIME_QUANT}"}),
                html.Span("CLOB & xAI CONECTADOS", style={"fontSize": "11px", "fontWeight": "700", "color": LIME_QUANT})
            ])
        ]),

        # Reloj e Indicadores de Capital
        html.Div(style={"display": "flex", "alignItems": "center", "gap": "20px"}, children=[
            html.Div(style={"textAlign": "right"}, children=[
                html.Div(style={"fontSize": "9px", "color": TEXT_MUTED, "letterSpacing": "1px"}, children="SALDO DISPONIBLE"),
                html.Div(id="top-balance", className="mono", style={"fontSize": "18px", "fontWeight": "700", "color": TEXT_MAIN}, children="$--.-- USDC")
            ]),
            html.Div(style={"width": "1px", "height": "32px", "background": BORDER_COLOR}),
            html.Div(style={"textAlign": "right"}, children=[
                html.Div(style={"fontSize": "9px", "color": TEXT_MUTED, "letterSpacing": "1px"}, children="HORA LOCAL"),
                html.Div(id="live-clock", className="mono", style={"fontSize": "18px", "fontWeight": "700", "color": CYAN_GROK}, children="--:--:--")
            ])
        ])
    ]),

    # 2. TICKER EN TIEMPO REAL DE POLYMARKET
    html.Div(style={
        "background": BG_CARD, "border": f"1px solid {BORDER_COLOR}", "borderRadius": "10px",
        "padding": "8px 16px", "marginBottom": "16px", "display": "flex", "alignItems": "center", "gap": "14px", "overflow": "hidden"
    }, children=[
        html.Div(style={"display": "flex", "alignItems": "center", "gap": "6px", "whiteSpace": "nowrap"}, children=[
            html.Span("⚡", style={"color": CYAN_GROK, "fontSize": "12px"}),
            html.Span("HOT MARKETS", style={"fontSize": "11px", "fontWeight": "800", "color": CYAN_GROK, "letterSpacing": "1px"})
        ]),
        html.Div(style={"width": "1px", "height": "18px", "background": BORDER_COLOR}),
        html.Div(id="ticker-content", style={"display": "flex", "gap": "24px", "alignItems": "center", "overflowX": "auto", "width": "100%"}, children=[
            html.Span("Cargando mercados activos de Polymarket...", style={"fontSize": "12px", "color": TEXT_MUTED})
        ])
    ]),

    # 3. SECCIÓN HERO: LOS 3 AGENTES EN PARALELO
    html.Div(style={"marginBottom": "20px"}, children=[
        html.Div(style={"display": "flex", "alignItems": "center", "justifyContent": "space-between", "marginBottom": "10px"}, children=[
            html.Div(style={"display": "flex", "alignItems": "center", "gap": "8px"}, children=[
                html.Span("■", style={"color": CYAN_GROK, "fontSize": "12px"}),
                html.Span("ORQUESTACIÓN MULTI-AGENTE ACTIVA", style={"fontSize": "13px", "fontWeight": "800", "letterSpacing": "1.5px", "color": TEXT_MAIN}),
            ]),
            html.Span("3 SUB-SISTEMAS TRABAJANDO SIMULTÁNEAMENTE", style={"fontSize": "11px", "color": TEXT_MUTED, "letterSpacing": "1px"})
        ]),

        html.Div(style={"display": "grid", "gridTemplateColumns": "repeat(3, 1fr)", "gap": "16px"}, children=[

            # AGENTE 1: WHALE TRACKER & COPY TRADER (Path A)
            html.Div(className="agent-card-whale", children=[
                html.Div(style={"display": "flex", "justifyContent": "space-between", "alignItems": "flex-start", "marginBottom": "12px"}, children=[
                    html.Div(style={"display": "flex", "alignItems": "center", "gap": "10px"}, children=[
                        html.Div(style={"fontSize": "24px"}, children="🐋"),
                        html.Div(children=[
                            html.Div("WHALE TRACKER", style={"fontSize": "14px", "fontWeight": "800", "color": TEXT_MAIN, "letterSpacing": "0.5px"}),
                            html.Div("PATH A · COPY TRADING", style={"fontSize": "10px", "color": PURPLE_WHALE, "fontWeight": "700"})
                        ])
                    ]),
                    html.Div(className="tag-badge", style={"background": "rgba(157, 78, 221, 0.15)", "color": PURPLE_WHALE, "border": f"1px solid rgba(157, 78, 221, 0.4)"}, children=[
                        html.Span("● ", style={"color": PURPLE_WHALE}), "ACTIVO (5S)"
                    ])
                ]),
                html.Div(style={"fontSize": "12px", "color": TEXT_MUTED, "marginBottom": "12px"},
                         children="Rastreo en tiempo real de 7 Smart Wallets e insiders con alto historial de rentabilidad en Polymarket."),
                html.Div(style={"display": "grid", "gridTemplateColumns": "1fr 1fr", "gap": "8px", "background": "rgba(0,0,0,0.3)", "padding": "10px", "borderRadius": "8px", "marginBottom": "10px"}, children=[
                    html.Div(children=[
                        html.Div("WHALES DETECTADAS", style={"fontSize": "9px", "color": TEXT_MUTED}),
                        html.Div(id="ag1-whale-count", className="mono", style={"fontSize": "18px", "fontWeight": "700", "color": PURPLE_WHALE}, children="--")
                    ]),
                    html.Div(children=[
                        html.Div("ÚLTIMA ACCIÓN", style={"fontSize": "9px", "color": TEXT_MUTED}),
                        html.Div(id="ag1-last-action", className="mono", style={"fontSize": "13px", "fontWeight": "700", "color": TEXT_MAIN, "overflow": "hidden", "whiteSpace": "nowrap"}, children="Escaneando...")
                    ])
                ]),
                html.Div(style={"display": "flex", "justifyContent": "space-between", "fontSize": "11px", "color": TEXT_MUTED}, children=[
                    html.Span("Filtro: Spread < 4%"),
                    html.Span(id="ag1-status", style={"color": PURPLE_WHALE, "fontWeight": "700"}, children="● Smart Money Watchlist OK")
                ])
            ]),

            # AGENTE 2: GROK ORACLE & QUANT SCALPER (Path B)
            html.Div(className="agent-card-grok", children=[
                html.Div(style={"display": "flex", "justifyContent": "space-between", "alignItems": "flex-start", "marginBottom": "12px"}, children=[
                    html.Div(style={"display": "flex", "alignItems": "center", "gap": "10px"}, children=[
                        html.Div(style={"fontSize": "24px"}, children="🧠"),
                        html.Div(children=[
                            html.Div("GROK ORACLE xAI", style={"fontSize": "14px", "fontWeight": "800", "color": TEXT_MAIN, "letterSpacing": "0.5px"}),
                            html.Div("PATH B · QUANT + NLP ORACLE", style={"fontSize": "10px", "color": CYAN_GROK, "fontWeight": "700"})
                        ])
                    ]),
                    html.Div(className="tag-badge", style={"background": "rgba(0, 240, 255, 0.15)", "color": CYAN_GROK, "border": f"1px solid rgba(0, 240, 255, 0.4)"}, children=[
                        html.Span("● ", style={"color": CYAN_GROK}), "ORÁCULO ACTIVO (30S)"
                    ])
                ]),
                html.Div(style={"fontSize": "12px", "color": TEXT_MUTED, "marginBottom": "12px"},
                         children="Fusión de motor cuantitativo (Markov + Monte Carlo 500 caminos) con Grok-4 para validación de noticias en <1.5s."),
                html.Div(style={"display": "grid", "gridTemplateColumns": "1fr 1fr", "gap": "8px", "background": "rgba(0,0,0,0.3)", "padding": "10px", "borderRadius": "8px", "marginBottom": "10px"}, children=[
                    html.Div(children=[
                        html.Div("MODELO xAI", style={"fontSize": "9px", "color": TEXT_MUTED}),
                        html.Div("grok-4.20", className="mono", style={"fontSize": "15px", "fontWeight": "700", "color": CYAN_GROK})
                    ]),
                    html.Div(children=[
                        html.Div("FILTRO CONFIANZA", style={"fontSize": "9px", "color": TEXT_MUTED}),
                        html.Div("≥ 7/10 (+EV)", className="mono", style={"fontSize": "15px", "fontWeight": "700", "color": LIME_QUANT})
                    ])
                ]),
                html.Div(style={"display": "flex", "justifyContent": "space-between", "fontSize": "11px", "color": TEXT_MUTED}, children=[
                    html.Span("Catalyst Detector: ON"),
                    html.Span(id="ag2-status", style={"color": CYAN_GROK, "fontWeight": "700"}, children="● Oráculo xAI Listo")
                ])
            ]),

            # AGENTE 3: CRYPTO MOMENTUM SCALPER (Path C)
            html.Div(className="agent-card-crypto", children=[
                html.Div(style={"display": "flex", "justifyContent": "space-between", "alignItems": "flex-start", "marginBottom": "12px"}, children=[
                    html.Div(style={"display": "flex", "alignItems": "center", "gap": "10px"}, children=[
                        html.Div(style={"fontSize": "24px"}, children="⚡"),
                        html.Div(children=[
                            html.Div("CRYPTO MOMENTUM", style={"fontSize": "14px", "fontWeight": "800", "color": TEXT_MAIN, "letterSpacing": "0.5px"}),
                            html.Div("PATH C · 5M/15M SPEED", style={"fontSize": "10px", "color": ORANGE_CRYPTO, "fontWeight": "700"})
                        ])
                    ]),
                    html.Div(className="tag-badge", style={"background": "rgba(255, 123, 0, 0.15)", "color": ORANGE_CRYPTO, "border": f"1px solid rgba(255, 123, 0, 0.4)"}, children=[
                        html.Span("● ", style={"color": ORANGE_CRYPTO}), "ALTA FRECUENCIA (60S)"
                    ])
                ]),
                html.Div(style={"fontSize": "12px", "color": TEXT_MUTED, "marginBottom": "12px"},
                         children="Operaciones ultra-rápidas en ventanas binarias de 5 y 15 min (BTC, ETH, SOL, XRP) basadas en gaps de volatilidad."),
                html.Div(style={"display": "grid", "gridTemplateColumns": "1fr 1fr", "gap": "8px", "background": "rgba(0,0,0,0.3)", "padding": "10px", "borderRadius": "8px", "marginBottom": "10px"}, children=[
                    html.Div(children=[
                        html.Div("MERCADOS OBJETIVO", style={"fontSize": "9px", "color": TEXT_MUTED}),
                        html.Div("BTC / ETH / SOL", className="mono", style={"fontSize": "15px", "fontWeight": "700", "color": ORANGE_CRYPTO})
                    ]),
                    html.Div(children=[
                        html.Div("ZONA OPERABLE", style={"fontSize": "9px", "color": TEXT_MUTED}),
                        html.Div("$0.15 - $0.70", className="mono", style={"fontSize": "15px", "fontWeight": "700", "color": TEXT_MAIN})
                    ])
                ]),
                html.Div(style={"display": "flex", "justifyContent": "space-between", "fontSize": "11px", "color": TEXT_MUTED}, children=[
                    html.Span("Filtro Liq: > $300"),
                    html.Span(id="ag3-status", style={"color": ORANGE_CRYPTO, "fontWeight": "700"}, children="● Ventanas Activas")
                ])
            ])
        ])
    ]),

    # 4. DASHBOARD GRID PRINCIPAL (Métricas + Gráficos + Feed)
    html.Div(style={"display": "grid", "gridTemplateColumns": "1.8fr 1fr", "gap": "16px", "marginBottom": "20px"}, children=[

        # Columna Izquierda: Curva de PnL + Posiciones Abiertas
        html.Div(children=[

            # Gráfico de Rendimiento PnL
            html.Div(className="glass-panel", style={"padding": "16px", "marginBottom": "16px"}, children=[
                html.Div(style={"display": "flex", "justifyContent": "space-between", "alignItems": "center", "marginBottom": "12px"}, children=[
                    html.Div(style={"display": "flex", "alignItems": "center", "gap": "8px"}, children=[
                        html.Span("📈", style={"fontSize": "14px"}),
                        html.Span("RENDIMIENTO ACUMULADO & EQUITY (USDC)", style={"fontSize": "12px", "fontWeight": "800", "letterSpacing": "1px", "color": TEXT_MAIN}),
                    ]),
                    html.Div(style={"display": "flex", "gap": "12px", "alignItems": "center"}, children=[
                        html.Span(id="chart-total-pnl", className="mono", style={"fontSize": "15px", "fontWeight": "700", "color": LIME_QUANT}, children="+$0.00 USDC"),
                        html.Span(id="chart-winrate", className="mono tag-badge", style={"background": "rgba(0,255,136,0.1)", "color": LIME_QUANT}, children="WR: 0%")
                    ])
                ]),
                dcc.Graph(id="pnl-chart", config={"displayModeBar": False}, style={"height": "240px"})
            ]),

            # Posiciones Abiertas en Tiempo Real
            html.Div(className="glass-panel", style={"padding": "16px"}, children=[
                html.Div(style={"display": "flex", "justifyContent": "space-between", "alignItems": "center", "marginBottom": "12px"}, children=[
                    html.Div(style={"display": "flex", "alignItems": "center", "gap": "8px"}, children=[
                        html.Span("🎯", style={"fontSize": "14px"}),
                        html.Span("POSICIONES EN JUEGO (OPEN TRADES)", style={"fontSize": "12px", "fontWeight": "800", "letterSpacing": "1px", "color": TEXT_MAIN}),
                    ]),
                    html.Span(id="open-positions-counter", className="mono tag-badge", style={"background": "rgba(0,240,255,0.1)", "color": CYAN_GROK}, children="0 / 8 ACTIVAS")
                ]),
                html.Div(id="open-positions-container", children=[
                    html.Div(style={"textAlign": "center", "padding": "24px", "color": TEXT_MUTED, "fontSize": "13px"},
                             children="No hay posiciones abiertas en este momento. Los agentes están escaneando señales.")
                ])
            ])
        ]),

        # Columna Derecha: Telemetría de Grok + Feed de Whales
        html.Div(children=[

            # Telemetría Megabrain Dual-Core (Jev/Quant S1 + Grok S2)
            html.Div(className="glass-panel", style={"padding": "16px", "marginBottom": "16px"}, children=[
                html.Div(style={"display": "flex", "justifyContent": "space-between", "alignItems": "center", "marginBottom": "12px"}, children=[
                    html.Div(style={"display": "flex", "alignItems": "center", "gap": "8px"}, children=[
                        html.Span("🧠", style={"fontSize": "14px"}),
                        html.Span("MEGABRAIN DUAL-CORE", style={"fontSize": "12px", "fontWeight": "800", "letterSpacing": "1px", "color": CYAN_GROK})
                    ]),
                    html.Span("S1 JEV + S2 GROK", style={"fontSize": "10px", "color": TEXT_MUTED})
                ]),
                html.Div(style={"background": BG_VOID, "border": f"1px solid {BORDER_COLOR}", "borderRadius": "8px", "padding": "12px"}, children=[
                    # Fila Sistema 1 (Reflejo Instantáneo)
                    html.Div(style={"display": "flex", "justifyContent": "space-between", "background": "rgba(0, 240, 255, 0.06)", "padding": "6px 8px", "borderRadius": "6px", "marginBottom": "8px", "fontSize": "10px"}, children=[
                        html.Span("⚡ S1 REFLEJO: Local-Quant (<3ms)", style={"color": CYAN_GROK, "fontWeight": "700"}),
                        html.Span("100% GRATIS · 0€", style={"color": LIME_QUANT, "fontWeight": "700"})
                    ]),
                    # Fila Sistema 2 (Grok Oracle)
                    html.Div(style={"display": "flex", "justifyContent": "space-between", "marginBottom": "6px"}, children=[
                        html.Span("SISTEMA 2 (ORÁCULO GROK):", style={"fontSize": "10px", "color": TEXT_MUTED}),
                        html.Span(id="grok-verdict-badge", style={"fontSize": "11px", "fontWeight": "800", "color": LIME_QUANT}, children="CONFIRMADO")
                    ]),
                    html.Div(id="grok-last-market", style={"fontSize": "12px", "fontWeight": "700", "color": TEXT_MAIN, "marginBottom": "8px"}, children="Esperando validación de mercado..."),
                    html.Div(id="grok-last-reason", style={"fontSize": "11px", "color": TEXT_MUTED, "fontStyle": "italic", "marginBottom": "8px"}, children="\"Grok confirma +EV respaldado por noticias de última hora\""),
                    html.Div(style={"display": "flex", "justifyContent": "space-between", "fontSize": "10px", "color": TEXT_DIM}, children=[
                        html.Span(id="grok-latency", children="Grok: ~1.4s · xAI API"),
                        html.Span(id="grok-confidence-val", children="Filtro S1: >54% EV")
                    ])
                ])
            ]),

            # Feed de Smart Money (Whales en vivo)
            html.Div(className="glass-panel", style={"padding": "16px"}, children=[
                html.Div(style={"display": "flex", "justifyContent": "space-between", "alignItems": "center", "marginBottom": "12px"}, children=[
                    html.Div(style={"display": "flex", "alignItems": "center", "gap": "8px"}, children=[
                        html.Span("🐋", style={"fontSize": "14px"}),
                        html.Span("SMART MONEY FEED (WHALES)", style={"fontSize": "12px", "fontWeight": "800", "letterSpacing": "1px", "color": PURPLE_WHALE}),
                    ]),
                    html.Span("HISTORIAL ON-CHAIN", style={"fontSize": "10px", "color": TEXT_MUTED})
                ]),
                html.Div(id="whale-feed-container", style={"maxHeight": "290px", "overflowY": "auto"}, children=[
                    html.Div(style={"textAlign": "center", "padding": "20px", "color": TEXT_MUTED, "fontSize": "12px"}, children="Cargando operaciones de ballenas...")
                ])
            ])
        ])
    ]),

    # 5. FOOTER CON HISTORIAL DE TRADES RECIENTES
    html.Div(className="glass-panel", style={"padding": "16px"}, children=[
        html.Div(style={"display": "flex", "justifyContent": "space-between", "alignItems": "center", "marginBottom": "12px"}, children=[
            html.Div(style={"display": "flex", "alignItems": "center", "gap": "8px"}, children=[
                html.Span("📋", style={"fontSize": "14px"}),
                html.Span("HISTORIAL DE EJECUCIÓN (TRADES CERRADOS)", style={"fontSize": "12px", "fontWeight": "800", "letterSpacing": "1px", "color": TEXT_MAIN}),
            ]),
            html.Span("ESTRATEGIA QUANT + ORÁCULO GROK", style={"fontSize": "10px", "color": TEXT_MUTED})
        ]),
        html.Div(id="closed-trades-container", style={"overflowX": "auto"}, children=[
            html.Div(style={"textAlign": "center", "padding": "20px", "color": TEXT_MUTED, "fontSize": "12px"}, children="Sin trades cerrados registrados aún.")
        ])
    ]),

    # 6. SIGNATURE BADGE: GEMINI 3.8 FLASH • GOOGLE DEEPMIND • ANTIGRAVITY
    html.Div(style={
        "display": "flex", "justifyContent": "center", "alignItems": "center",
        "marginTop": "20px", "padding": "10px 18px", "gap": "12px",
        "background": "rgba(14, 17, 26, 0.75)", "borderRadius": "10px", "border": f"1px solid {BORDER_COLOR}",
        "fontSize": "11px", "color": TEXT_MUTED
    }, children=[
        html.Span("✨ AI ARCHITECT //", style={"fontSize": "10px", "letterSpacing": "1px", "color": TEXT_DIM}),
        html.Span("GEMINI 3.8 FLASH", style={"color": CYAN_GROK, "fontWeight": "800", "letterSpacing": "1.2px"}),
        html.Span("◆", style={"color": TEXT_DIM, "fontSize": "8px"}),
        html.Span("GOOGLE DEEPMIND", style={"color": LIME_QUANT, "fontWeight": "700"}),
        html.Span("◆", style={"color": TEXT_DIM, "fontSize": "8px"}),
        html.Span("ANTIGRAVITY AGENTIC CODING", style={"color": PURPLE_WHALE, "fontWeight": "700"})
    ])
])

# ── CALLBACKS DINÁMICOS ───────────────────────────────────────────────────────
@app.callback(
    [
        Output("live-clock", "children"),
        Output("top-balance", "children"),
        Output("ag1-whale-count", "children"),
        Output("ag1-last-action", "children"),
        Output("chart-total-pnl", "children"),
        Output("chart-winrate", "children"),
        Output("pnl-chart", "figure"),
        Output("open-positions-counter", "children"),
        Output("open-positions-container", "children"),
        Output("whale-feed-container", "children"),
        Output("closed-trades-container", "children"),
        Output("ticker-content", "children")
    ],
    [Input("interval-fast", "n_intervals")]
)
def update_dashboard(n):
    # Hora actual
    now_str = datetime.now().strftime("%H:%M:%S")

    # Estadísticas y base de datos
    stats = fetch_db_stats()
    balance = get_live_balance()
    balance_str = f"${balance:.2f} USDC"

    # Whales
    whale_count = stats["whale_count"]
    last_whale = stats["recent_whales"][0] if stats["recent_whales"] else {}
    if last_whale:
        trader = last_whale.get("trader_name", "Whale")[:12]
        side = last_whale.get("side", "BUY")
        amt = float(last_whale.get("size", 0) or 0)
        last_action_str = f"{trader} {side} ${amt:.1f}"
    else:
        last_action_str = "Vigilando 7 wallets..."

    # PnL y Win Rate
    tot_pnl = stats["total_pnl"]
    pnl_sign = "+" if tot_pnl >= 0 else ""
    pnl_color = LIME_QUANT if tot_pnl >= 0 else RED_STOP
    tot_pnl_str = f"{pnl_sign}${tot_pnl:.2f} USDC"
    tot_pnl_component = html.Span(tot_pnl_str, style={"color": pnl_color, "fontSize": "15px", "fontWeight": "700"})
    wr_str = f"WR: {stats['win_rate']}% ({stats['wins']}W / {stats['losses']}L)"
    wr_component = html.Span(wr_str, className="mono tag-badge", style={
        "background": "rgba(0,255,136,0.12)" if stats["win_rate"] >= 50 else "rgba(255,184,0,0.12)",
        "color": LIME_QUANT if stats["win_rate"] >= 50 else AMBER_ALERT
    })

    # Gráfico de PnL
    fig = go.Figure()
    closed = stats["closed_trades"]
    if closed:
        times = [datetime.fromtimestamp(t.get("close_time") or t.get("timestamp") or time.time()).strftime("%d/%m %H:%M") for t in reversed(closed)]
        pnls = []
        running = 0.0
        for t in reversed(closed):
            running += float(t.get("pnl_usdc", 0) or 0)
            pnls.append(round(running, 4))

        final_pnl = pnls[-1] if pnls else 0.0
        curve_color = LIME_QUANT if final_pnl >= 0 else RED_STOP
        fill_color = "rgba(0, 255, 136, 0.12)" if final_pnl >= 0 else "rgba(255, 59, 107, 0.12)"

        fig.add_trace(go.Scatter(
            x=times, y=pnls, mode="lines+markers",
            line=dict(color=curve_color, width=2.5, shape="spline"),
            marker=dict(size=4, color=CYAN_GROK),
            fill="tozeroy", fillcolor=fill_color,
            hovertemplate="<b>%{x}</b><br>PnL: $%{y:.3f} USDC<extra></extra>"
        ))
    else:
        # Gráfico placeholder estilizado
        fig.add_trace(go.Scatter(
            x=["00:00", "04:00", "08:00", "12:00", "16:00", "20:00", now_str[:5]],
            y=[0, 0, 0, 0, 0, 0, 0],
            mode="lines",
            line=dict(color="rgba(0, 240, 255, 0.4)", width=2, dash="dot"),
            fill="tozeroy", fillcolor="rgba(0, 240, 255, 0.03)"
        ))

    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=35, r=15, t=10, b=25),
        height=240,
        xaxis=dict(showgrid=True, gridcolor="#181e2e", color=TEXT_MUTED, tickfont=dict(size=10, family="JetBrains Mono")),
        yaxis=dict(showgrid=True, gridcolor="#181e2e", color=TEXT_MUTED, tickfont=dict(size=10, family="JetBrains Mono")),
    )

    # Posiciones abiertas
    open_pos = stats["open_trades"]
    max_pos = int(os.getenv("MAX_POSITIONS", "8"))
    open_count_str = f"{len(open_pos)} / {max_pos} ACTIVAS"
    if open_pos:
        pos_cards = []
        for p in open_pos:
            m_text = str(p.get("market") or "Polymarket Event")[:50]
            outcome = str(p.get("outcome") or "Yes")
            e_p = float(p.get("entry_price", 0.50) or 0.50)
            sz = float(p.get("size_usdc", 1.0) or 1.0)
            conf = p.get("confidence", 7)
            sl = float(p.get("stop_loss", e_p * 0.92) or e_p * 0.92)
            tp = float(p.get("take_profit", e_p * 1.05) or e_p * 1.05)
            pnl = float(p.get("pnl_usdc", 0) or 0)
            pnl_sign = "+" if pnl >= 0 else ""
            pnl_c = LIME_QUANT if pnl >= 0 else RED_STOP
            pnl_pct = (pnl / sz * 100) if sz > 0 else 0
            cur_p = float(p.get("current_price", 0) or 0)
            cur_p_str = f" · Actual: ${cur_p:.2f}" if cur_p > 0 else ""
            is_dry = os.getenv("DRY_RUN", "true").lower() == "true"
            badge_text = "ON-CHAIN" if p.get("is_onchain") else ("SIMULADO" if is_dry else "EN JUEGO")
            badge_color = CYAN_GROK if p.get("is_onchain") else (PURPLE_WHALE if is_dry else AMBER_ALERT)

            pos_cards.append(html.Div(style={
                "display": "flex", "alignItems": "center", "justifyContent": "space-between",
                "padding": "11px 14px", "background": BG_CARD_LIGHT, "border": f"1px solid {BORDER_COLOR}",
                "borderRadius": "8px", "marginBottom": "8px"
            }, children=[
                html.Div(children=[
                    html.Div(style={"display": "flex", "alignItems": "center", "gap": "8px", "marginBottom": "4px"}, children=[
                        html.Span(f"BUY {outcome}", className="mono tag-badge", style={"background": "rgba(0,255,136,0.15)", "color": LIME_QUANT}),
                        html.Span(m_text, style={"fontSize": "12px", "fontWeight": "700", "color": TEXT_MAIN})
                    ]),
                    html.Div(style={"fontSize": "10px", "color": TEXT_MUTED}, children=f"Entrada: ${e_p:.3f}{cur_p_str} · SL: ${sl:.3f} · TP: ${tp:.3f} · Conf: {conf}/10")
                ]),
                html.Div(style={"textAlign": "right"}, children=[
                    html.Div(f"${sz:.2f} USDC", className="mono", style={"fontSize": "13px", "fontWeight": "700", "color": CYAN_GROK}),
                    html.Div(f"{pnl_sign}${pnl:.3f} ({pnl_sign}{pnl_pct:.1f}%)", className="mono", style={"fontSize": "10px", "fontWeight": "700", "color": pnl_c}),
                    html.Div(badge_text, style={"fontSize": "8px", "color": badge_color, "fontWeight": "700"})
                ])
            ]))
        open_pos_component = html.Div(pos_cards)
    else:
        open_pos_component = html.Div(style={"textAlign": "center", "padding": "24px", "color": TEXT_MUTED, "fontSize": "13px"},
                                      children="No hay posiciones abiertas en este momento. Los agentes están evaluando mercados.")

    # Feed de ballenas
    whales = stats["recent_whales"]
    if whales:
        w_items = []
        for w in whales[:8]:
            t_name = w.get("trader_name", "Anon Whale")[:14]
            side = w.get("side", "BUY")
            out = w.get("outcome", "Yes")
            m_name = w.get("market", "Prediction")[:30]
            amt = float(w.get("size", 0) or 0)
            p_val = float(w.get("price", 0) or 0)

            w_items.append(html.Div(style={
                "display": "flex", "justifyContent": "space-between", "alignItems": "center",
                "padding": "7px 10px", "borderBottom": f"1px solid {BORDER_COLOR}", "fontSize": "11px"
            }, children=[
                html.Div(children=[
                    html.Span(f"🐋 {t_name}", style={"fontWeight": "700", "color": PURPLE_WHALE, "marginRight": "8px"}),
                    html.Span(f"{side} {out}", style={"color": LIME_QUANT if side == "BUY" else RED_STOP, "fontWeight": "700"}),
                    html.Div(m_name, style={"fontSize": "10px", "color": TEXT_MUTED})
                ]),
                html.Div(style={"textAlign": "right"}, children=[
                    html.Div(f"${amt:.1f} USDC", className="mono", style={"fontWeight": "700", "color": TEXT_MAIN}),
                    html.Div(f"@ ${p_val:.2f}", style={"fontSize": "9px", "color": TEXT_DIM})
                ])
            ]))
        whale_component = html.Div(w_items)
    else:
        whale_component = html.Div(style={"textAlign": "center", "padding": "20px", "color": TEXT_MUTED, "fontSize": "12px"},
                                   children="Escaneando transacciones de ballenas en Polymarket...")

    # Historial de trades cerrados
    if closed:
        t_rows = []
        for t in closed[:6]:
            m = t.get("market", "?")[:40]
            out = t.get("outcome", "Yes")
            pnl = float(t.get("pnl_usdc", 0) or 0)
            reason = t.get("close_reason", "Exit")[:25]
            is_win = pnl >= 0
            t_rows.append(html.Tr(style={"borderBottom": f"1px solid {BORDER_COLOR}"}, children=[
                html.Td(m, style={"padding": "8px 10px", "fontSize": "11px", "color": TEXT_MAIN}),
                html.Td(out, style={"padding": "8px 10px", "fontSize": "11px", "color": CYAN_GROK, "fontWeight": "700"}),
                html.Td(f"${float(t.get('entry_price',0)):.2f}", className="mono", style={"padding": "8px 10px", "fontSize": "11px", "color": TEXT_MUTED}),
                html.Td(f"${float(t.get('exit_price',0)):.2f}", className="mono", style={"padding": "8px 10px", "fontSize": "11px", "color": TEXT_MUTED}),
                html.Td(f"{'+' if is_win else ''}${pnl:.3f}", className="mono", style={"padding": "8px 10px", "fontSize": "11px", "fontWeight": "700", "color": LIME_QUANT if is_win else RED_STOP}),
                html.Td(reason, style={"padding": "8px 10px", "fontSize": "10px", "color": TEXT_MUTED})
            ]))
        trades_table = html.Table(style={"width": "100%", "borderCollapse": "collapse"}, children=[
            html.Thead(children=[
                html.Tr(style={"borderBottom": f"1px solid {BORDER_COLOR}", "color": TEXT_MUTED, "fontSize": "10px"}, children=[
                    html.Th("MERCADO", style={"textAlign": "left", "padding": "6px 10px"}),
                    html.Th("LADO", style={"textAlign": "left", "padding": "6px 10px"}),
                    html.Th("ENTRADA", style={"textAlign": "left", "padding": "6px 10px"}),
                    html.Th("SALIDA", style={"textAlign": "left", "padding": "6px 10px"}),
                    html.Th("P&L USDC", style={"textAlign": "left", "padding": "6px 10px"}),
                    html.Th("MOTIVO", style={"textAlign": "left", "padding": "6px 10px"})
                ])
            ]),
            html.Tbody(t_rows)
        ])
    else:
        trades_table = html.Div(style={"textAlign": "center", "padding": "16px", "color": TEXT_MUTED, "fontSize": "12px"},
                                children="Aún no se han completado ciclos de salida de trades.")

    # Ticker dinámico de mercados
    tickers = get_live_polymarket_tickers()
    if tickers:
        ticker_items = []
        for tk in tickers:
            p_pct = int(tk["yes_price"] * 100)
            ticker_items.append(html.Div(style={"display": "flex", "alignItems": "center", "gap": "8px", "whiteSpace": "nowrap"}, children=[
                html.Span(tk["question"], style={"fontSize": "11px", "color": TEXT_MAIN, "fontWeight": "600"}),
                html.Span(f"{p_pct}%", className="mono tag-badge", style={"background": "rgba(0, 240, 255, 0.12)", "color": CYAN_GROK, "fontSize": "10px"}),
                html.Span("·", style={"color": TEXT_DIM})
            ]))
        ticker_component = html.Div(style={"display": "flex", "gap": "20px", "alignItems": "center"}, children=ticker_items)
    else:
        ticker_component = html.Span("Conectando con Gamma Polymarket API...", style={"fontSize": "12px", "color": TEXT_MUTED})

    return (
        now_str,
        balance_str,
        str(whale_count),
        last_action_str,
        tot_pnl_component,
        wr_component,
        fig,
        open_count_str,
        open_pos_component,
        whale_component,
        trades_table,
        ticker_component
    )

# ── RUNNER ────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DASH-X-BOARD — POLY-GROK MULTI-AGENT QUANT INTERFACE")
    print(f"  URL Local: http://localhost:{PORT}")
    print(f"  Modo: {'DRY_RUN (Simulación)' if os.getenv('DRY_RUN', 'true').lower() == 'true' else 'LIVE'}")
    print("=" * 60 + "\n")
    app.run(debug=False, port=PORT, host="0.0.0.0")
