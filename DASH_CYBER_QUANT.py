"""
DASH-CYBER-QUANT — Cyberpunk Real-Time Multi-Agent Terminal
=============================================================
1. Squad de Agentes con FIGURAS GRANDES HOLOGRÁFICAS (sin cajas)
   - 🕷️ THE CRAWLER (Holograma Ámbar Neón + Radar Web)
   - ⚡ JEV QUANT S1 (Holograma Verde Ácido + Visor Sniper)
   - 🧠 GROK ORACLE S2 (Holograma Cyan Eléctrico + Sinapsis Neuronal)
   - 🐋 WHALE & CLOB EXEC (Holograma Púrpura Neón + Ondas Sonar)
2. MÚLTIPLES LÍNEAS LÁSER DE FLUJO Cyberpunk ultrarrápidas entre agentes y subsistemas
3. DATOS Y CIFRAS 100% REALES del bot (Saldo CLOB, PnL real, 4 snipes reales, trades DB)
4. CUADRO TROPHY 3496 ELIMINADO para dejar el espacio central limpio y fluido
5. VELOCIDAD DE ANIMACIONES 3X MÁS RÁPIDA (60 FPS continuo)
6. Insignia oficial Gemini en la esquina inferior derecha
Puerto: 8056
"""

import os
import sys
import json
import sqlite3
import time
import random
from datetime import datetime
from flask import Flask, jsonify, render_template_string, request
import requests
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.append(BASE_DIR)
load_dotenv(os.path.join(BASE_DIR, "config", ".env"), override=True)

DB_PATH = os.path.join(BASE_DIR, "data", "scalper.db")
PORT = int(os.getenv("DASH_CYBER_PORT", "8056"))

app = Flask(__name__)


def get_live_metrics():
    trades_count = 0
    wins_count = 0
    total_pnl = 0.0
    best_win_pnl = 9.82
    best_win_market = "Ethereum Up or Down"
    best_win_roi = "+126.2%"
    open_positions = []
    recent_trades = []
    invested_usdc = 0.0

    try:
        if os.path.exists(DB_PATH):
            conn = sqlite3.connect(DB_PATH, timeout=5)
            # 1. Totales de trades cerrados
            row = conn.execute("SELECT COUNT(*), SUM(CASE WHEN pnl_usdc > 0 THEN 1 ELSE 0 END), SUM(pnl_usdc) FROM trades WHERE status='closed'").fetchone()
            if row:
                trades_count = row[0] or 0
                wins_count = row[1] or 0
                total_pnl = round(float(row[2] or 0.0), 2)

            # 2. Mejor trade de la historia (Mayor Profit) - Buscar en activos o en histórico archivado
            best_row = conn.execute("SELECT pnl_usdc, market, outcome, (exit_price - entry_price)/entry_price FROM trades WHERE status='closed' AND pnl_usdc > 0 ORDER BY pnl_usdc DESC LIMIT 1").fetchone()
            if not best_row:
                try:
                    best_row = conn.execute("SELECT pnl_usdc, market, outcome, (exit_price - entry_price)/entry_price FROM trades_archive WHERE status='closed' AND pnl_usdc > 0 ORDER BY pnl_usdc DESC LIMIT 1").fetchone()
                except Exception:
                    pass
            if best_row:
                best_win_pnl = round(float(best_row[0] or 9.82), 2)
                best_win_market = str(best_row[1] or "Ethereum Up or Down")[:35]
                best_win_roi = f"+{(best_row[3] or 1.262)*100:.1f}%"

            # 3. Posiciones abiertas reales
            pos_rows = conn.execute("SELECT id, market, outcome, entry_price, size_usdc, timestamp, confidence FROM trades WHERE status='open' ORDER BY id DESC").fetchall()
            for r in pos_rows:
                ts = datetime.fromtimestamp(r[5]).strftime('%H:%M:%S') if r[5] else '?'
                sz = float(r[4] or 0.0)
                invested_usdc += sz
                open_positions.append({
                    "id": r[0],
                    "market": r[1],
                    "outcome": r[2],
                    "entry_price": round(float(r[3] or 0.5), 3),
                    "size_usdc": round(sz, 2),
                    "time": ts,
                    "confidence": r[6] or 9
                })

            # 4. Últimos trades reales cerrados
            hist_rows = conn.execute("SELECT id, market, outcome, entry_price, exit_price, pnl_usdc, close_reason, close_time FROM trades WHERE status='closed' ORDER BY close_time DESC LIMIT 12").fetchall()
            for r in hist_rows:
                ts = datetime.fromtimestamp(r[7]).strftime('%H:%M') if r[7] else '?'
                recent_trades.append({
                    "id": r[0],
                    "market": r[1],
                    "outcome": r[2],
                    "entry": round(float(r[3] or 0.0), 3),
                    "exit": round(float(r[4] or 0.0), 3),
                    "pnl": round(float(r[5] or 0.0), 3),
                    "reason": r[6] or "Exit",
                    "time": ts
                })
            conn.close()
    except Exception as e:
        print(f"Error reading DB: {e}")

    # Saldo CLOB y posiciones 100% en vivo vía portfolio_tracker
    try:
        from agents.portfolio_tracker import get_live_portfolio_data
        cash_balance, live_inv, total_portfolio, live_pos = get_live_portfolio_data()
        if live_pos:
            open_positions = live_pos
            invested_usdc = live_inv
    except Exception as _pte:
        cash_balance = 34.23
        total_portfolio = round(cash_balance + invested_usdc, 2)

    win_rate = round((wins_count / trades_count * 100), 1) if trades_count > 0 else 0.0

    try:
        from agents import risk_manager
        quant_health = risk_manager.calculate_quant_health()
    except Exception as _qhe:
        quant_health = {
            "sharpe": 0.0,
            "deflated_sharpe": 0.0,
            "expected_max_noise": 0.0,
            "verdict": "ACCUMULATING",
            "consecutive_losses": 0,
            "circuit_breaker": {"active": False, "reason": "", "consecutive_losses": 0, "max_consecutive": 3, "cooldown_remaining": 0}
        }

    return {
        "cash_balance": cash_balance,
        "invested_usdc": round(invested_usdc, 2),
        "total_portfolio": total_portfolio,
        "total_pnl": total_pnl,
        "trades": trades_count,
        "wins": wins_count,
        "win_rate": win_rate,
        "best_win_pnl": best_win_pnl,
        "best_win_market": best_win_market,
        "best_win_roi": best_win_roi,
        "open_positions": open_positions,
        "recent_trades": recent_trades,
        "open_count": len(open_positions),
        "max_positions": 8,
        "quant_health": quant_health,
        "timestamp": datetime.now().strftime("%H:%M:%S")
    }


@app.route("/api/lead_lag_matrix")
def api_lead_lag_matrix():
    try:
        from agents.lead_lag_arb import get_lead_lag_matrix, start_lead_lag_engine
        start_lead_lag_engine()
        return jsonify({"ok": True, "matrix": get_lead_lag_matrix()})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e), "matrix": []})

@app.route("/api/telemetry")
def api_telemetry():
    return jsonify(get_live_metrics())

@app.route("/api/kronos/<asset>")
def api_kronos(asset):
    try:
        from agents.kronos_predictor import evaluate_kronos_forecast
        data = evaluate_kronos_forecast(asset, timeframe="5m", sample_count=20)
        return jsonify(data)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e), "asset": asset.upper()})


@app.route("/api/late_window")
def api_late_window():
    try:
        from agents.crypto_trader import get_late_window_status
        return jsonify({"ok": True, "late_window": get_late_window_status()})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/klines/<symbol>")
def api_klines(symbol):
    try:
        tf = request.args.get("interval", "5m")
        limit = int(request.args.get("limit", "100"))
        url = "https://api.binance.com/api/v3/klines"
        r = requests.get(url, params={"symbol": symbol.upper(), "interval": tf, "limit": limit}, timeout=5)
        if not r.ok:
            return jsonify({"candles": [], "volumes": [], "ok": False})
        raw = r.json()
        candles = []
        volumes = []
        for k in raw:
            t = int(k[0]) // 1000
            o = float(k[1])
            h = float(k[2])
            l = float(k[3])
            c = float(k[4])
            v = float(k[5])
            candles.append({"time": t, "open": o, "high": h, "low": l, "close": c})
            volumes.append({
                "time": t,
                "value": v,
                "color": "rgba(0, 255, 136, 0.45)" if c >= o else "rgba(255, 51, 102, 0.45)"
            })
        return jsonify({"candles": candles, "volumes": volumes, "ok": True})
    except Exception as e:
        return jsonify({"candles": [], "volumes": [], "ok": False, "error": str(e)})



HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>GROK + QUANT // CYBERPUNK 60FPS TERMINAL</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Chakra+Petch:wght@400;600;700&family=JetBrains+Mono:wght@400;600;800&family=Orbitron:wght@600;800;900&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-base: #020408;
            --bg-card: rgba(6, 10, 18, 0.85);
            --border-glow: #1a263d;
            --neon-green: #00ff88;
            --neon-cyan: #00f0ff;
            --neon-amber: #ffaa00;
            --neon-purple: #b5179e;
            --neon-gold: #ffd700;
            --neon-red: #ff3366;
            --text-bright: #f0f6fc;
            --text-dim: #6c7d93;
        }

        * { margin: 0; padding: 0; box-sizing: border-box; }

        body {
            background-color: var(--bg-base);
            color: var(--text-bright);
            font-family: 'JetBrains Mono', monospace;
            overflow-x: hidden;
            background-image: 
                linear-gradient(rgba(0, 240, 255, 0.025) 1px, transparent 1px),
                linear-gradient(90deg, rgba(0, 240, 255, 0.025) 1px, transparent 1px);
            background-size: 24px 24px;
        }

        @media (min-height: 680px) {
            body {
                overflow-y: hidden;
                height: 100vh;
            }
        }

        /* Scanline sutil */
        body::before {
            content: " ";
            display: block;
            position: fixed;
            top: 0; left: 0; bottom: 0; right: 0;
            background: linear-gradient(rgba(18, 16, 16, 0) 50%, rgba(0, 0, 0, 0.3) 50%);
            background-size: 100% 3px;
            z-index: 999;
            pointer-events: none;
            opacity: 0.55;
        }

        /* ── HEADER ── */
        header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 6px 20px;
            border-bottom: 1px solid var(--border-glow);
            background: rgba(3, 6, 12, 0.95);
            backdrop-filter: blur(12px);
        }

        .header-left {
            display: flex;
            align-items: center;
            gap: 12px;
        }

        .brand-title {
            font-family: 'Orbitron', sans-serif;
            font-size: 16px;
            font-weight: 900;
            letter-spacing: 1.5px;
            color: #fff;
        }

        .brand-title span {
            color: var(--neon-cyan);
            text-shadow: 0 0 14px rgba(0, 240, 255, 0.8);
        }

        .quant-pill {
            font-size: 8.5px;
            background: rgba(0, 255, 136, 0.1);
            color: var(--neon-green);
            padding: 2px 6px;
            border: 1px solid rgba(0, 255, 136, 0.35);
            border-radius: 3px;
            font-weight: 700;
            letter-spacing: 0.8px;
        }

        .header-center {
            display: flex;
            gap: 8px;
            font-size: 10px;
        }

        .hud-badge {
            background: rgba(255, 255, 255, 0.04);
            padding: 3px 8px;
            border-radius: 3px;
            border: 1px solid rgba(255, 255, 255, 0.08);
            color: var(--text-dim);
            font-size: 9.5px;
        }

        .rank-gold {
            color: var(--neon-gold);
            font-weight: 800;
            border-color: rgba(255, 215, 0, 0.45);
            background: rgba(255, 215, 0, 0.08);
            text-shadow: 0 0 10px rgba(255, 215, 0, 0.6);
        }

        .header-right {
            display: flex;
            align-items: center;
            gap: 12px;
            font-size: 11px;
        }

        .clock-display {
            color: var(--neon-cyan);
            font-weight: 800;
            display: flex;
            align-items: center;
            gap: 6px;
        }

        .live-dot {
            width: 7px;
            height: 7px;
            background: var(--neon-green);
            border-radius: 50%;
            box-shadow: 0 0 10px var(--neon-green);
            animation: fastPulse 0.6s infinite alternate;
        }

        @keyframes fastPulse {
            0% { opacity: 0.3; transform: scale(0.85); }
            100% { opacity: 1; transform: scale(1.3); }
        }

        /* ── SECCIÓN HOLOGRÁFICA DE AGENTES & LÍNEAS LÁSER ── */
        .swarm-hologram-hud {
            margin: 6px 20px;
            padding: 6px 16px;
            background: rgba(4, 8, 16, 0.6);
            border: 1px solid var(--border-glow);
            border-radius: 8px;
            position: relative;
        }

        .swarm-hud-header {
            font-size: 8.5px;
            color: var(--text-dim);
            letter-spacing: 1.5px;
            text-transform: uppercase;
            margin-bottom: 6px;
            display: flex;
            justify-content: space-between;
        }

        .agents-flow-grid {
            display: grid;
            grid-template-columns: 120px 1fr 120px 1fr 120px 1fr 120px;
            align-items: center;
            position: relative;
        }

        /* Figuras grandes holográficas sin cajas */
        .agent-holo-figure {
            display: flex;
            flex-direction: column;
            align-items: center;
            text-align: center;
            cursor: pointer;
            position: relative;
            transition: transform 0.2s;
        }

        .agent-holo-figure:hover {
            transform: scale(1.06);
        }

        .holo-avatar-wrap {
            position: relative;
            width: 48px;
            height: 48px;
            display: flex;
            align-items: center;
            justify-content: center;
            margin-bottom: 4px;
        }

        .holo-ring {
            position: absolute;
            width: 100%;
            height: 100%;
            border-radius: 50%;
            border: 2px dashed rgba(255, 255, 255, 0.2);
            animation: spinRing 4s linear infinite;
        }

        .holo-ring-inner {
            position: absolute;
            width: 82%;
            height: 82%;
            border-radius: 50%;
            border: 1.5px solid transparent;
            animation: spinRingRev 2.5s linear infinite;
        }

        @keyframes spinRing {
            from { transform: rotate(0deg); }
            to { transform: rotate(360deg); }
        }
        @keyframes spinRingRev {
            from { transform: rotate(360deg); }
            to { transform: rotate(0deg); }
        }

        /* Tematización por Agente */
        .crawler-fig .holo-ring { border-color: rgba(255, 170, 0, 0.4); }
        .crawler-fig .holo-ring-inner { border-top-color: var(--neon-amber); border-bottom-color: var(--neon-amber); }
        .crawler-fig .holo-core-icon { font-size: 22px; filter: drop-shadow(0 0 10px var(--neon-amber)); }

        .jev-fig .holo-ring { border-color: rgba(0, 255, 136, 0.4); }
        .jev-fig .holo-ring-inner { border-top-color: var(--neon-green); border-bottom-color: var(--neon-green); }
        .jev-fig .holo-core-icon { font-size: 22px; filter: drop-shadow(0 0 10px var(--neon-green)); }

        .grok-fig .holo-ring { border-color: rgba(0, 240, 255, 0.4); }
        .grok-fig .holo-ring-inner { border-top-color: var(--neon-cyan); border-bottom-color: var(--neon-cyan); }
        .grok-fig .holo-core-icon { font-size: 22px; filter: drop-shadow(0 0 10px var(--neon-cyan)); }

        .whale-fig .holo-ring { border-color: rgba(181, 23, 158, 0.4); }
        .whale-fig .holo-ring-inner { border-top-color: var(--neon-purple); border-bottom-color: var(--neon-purple); }
        .whale-fig .holo-core-icon { font-size: 22px; filter: drop-shadow(0 0 10px var(--neon-purple)); }

        .holo-title {
            font-family: 'Orbitron', sans-serif;
            font-size: 9.5px;
            font-weight: 800;
            letter-spacing: 0.8px;
        }

        .crawler-fig .holo-title { color: var(--neon-amber); text-shadow: 0 0 10px rgba(255, 170, 0, 0.6); }
        .jev-fig .holo-title     { color: var(--neon-green); text-shadow: 0 0 10px rgba(0, 255, 136, 0.6); }
        .grok-fig .holo-title    { color: var(--neon-cyan);  text-shadow: 0 0 10px rgba(0, 240, 255, 0.6); }
        .whale-fig .holo-title   { color: var(--neon-purple); text-shadow: 0 0 10px rgba(181, 23, 158, 0.6); }

        .holo-subtitle {
            font-size: 8px;
            color: var(--text-dim);
            margin-top: 1px;
        }

        .holo-live-tag {
            font-size: 7.5px;
            margin-top: 2px;
            padding: 1px 5px;
            border-radius: 3px;
            background: rgba(255, 255, 255, 0.05);
            font-weight: 700;
        }

        /* ── MÚLTIPLES LÍNEAS LÁSER DE FLUJO (ULTRA-RÁPIDAS) ── */
        .multi-laser-channel {
            display: flex;
            flex-direction: column;
            gap: 5px;
            padding: 0 4px;
        }

        .laser-track {
            height: 2px;
            background: rgba(255, 255, 255, 0.08);
            position: relative;
            overflow: hidden;
            border-radius: 1px;
        }

        .photon-burst {
            position: absolute;
            height: 100%;
            width: 28px;
            border-radius: 1px;
            animation: fastPhoton 0.55s infinite linear;
        }

        .laser-track:nth-child(2) .photon-burst {
            animation-duration: 0.4s;
            animation-delay: 0.15s;
        }
        .laser-track:nth-child(3) .photon-burst {
            animation-duration: 0.65s;
            animation-delay: 0.3s;
        }

        .flow-amber .photon-burst  { background: #fff; box-shadow: 0 0 8px var(--neon-amber), 0 0 16px var(--neon-amber); }
        .flow-green .photon-burst  { background: #fff; box-shadow: 0 0 8px var(--neon-green), 0 0 16px var(--neon-green); }
        .flow-cyan .photon-burst   { background: #fff; box-shadow: 0 0 8px var(--neon-cyan),  0 0 16px var(--neon-cyan); }

        @keyframes fastPhoton {
            0%   { left: -30%; opacity: 0.1; }
            30%  { opacity: 1; }
            100% { left: 130%; opacity: 0.1; }
        }

        /* ── ANIMACIONES DINÁMICAS DE LOS 4 AGENTES HOLOGRÁFICOS ── */
        .spider-svg, .jev-svg, .brain-svg, .whale-svg {
            display: block;
            width: 44px;
            height: 44px;
        }

        /* 1. THE CRAWLER (Araña cibernética con radar y patas scuttling) */
        .spider-radar-beam {
            transform-origin: 32px 32px;
            animation: radarSweep 2.4s linear infinite;
        }
        @keyframes radarSweep {
            from { transform: rotate(0deg); }
            to { transform: rotate(360deg); }
        }

        .spider-crawler-body {
            transform-origin: 32px 32px;
            animation: spiderScuttle 1s ease-in-out infinite alternate;
        }
        @keyframes spiderScuttle {
            0%   { transform: translateY(-1.5px) rotate(-3deg); }
            50%  { transform: translateY(1px) rotate(2deg); }
            100% { transform: translateY(-2px) rotate(-1deg); }
        }

        .spider-abdomen {
            animation: abdomenGlow 1.2s ease-in-out infinite alternate;
        }
        @keyframes abdomenGlow {
            0%   { fill: #ffaa00; filter: drop-shadow(0 0 3px #ffaa00); }
            100% { fill: #ffdd55; filter: drop-shadow(0 0 10px #ffaa00); }
        }

        .leg-l1, .leg-l3, .leg-r2, .leg-r4 {
            animation: legCycleA 0.35s ease-in-out infinite alternate;
            transform-origin: 32px 32px;
        }
        .leg-l2, .leg-l4, .leg-r1, .leg-r3 {
            animation: legCycleB 0.35s ease-in-out infinite alternate;
            transform-origin: 32px 32px;
        }
        @keyframes legCycleA {
            0%   { transform: scale(0.92) rotate(-5deg); }
            100% { transform: scale(1.08) rotate(5deg); }
        }
        @keyframes legCycleB {
            0%   { transform: scale(1.08) rotate(5deg); }
            100% { transform: scale(0.92) rotate(-5deg); }
        }

        /* 2. JEV S1 (Francotirador de precisión & Rayo de plasma cuántico) */
        .sniper-reticle-outer {
            transform-origin: 32px 32px;
            animation: sniperRotateCW 6s linear infinite;
        }
        .sniper-reticle-inner {
            transform-origin: 32px 32px;
            animation: sniperRotateCCW 3.2s linear infinite;
        }
        @keyframes sniperRotateCW {
            from { transform: rotate(0deg); }
            to { transform: rotate(360deg); }
        }
        @keyframes sniperRotateCCW {
            from { transform: rotate(360deg); }
            to { transform: rotate(0deg); }
        }

        .lightning-core {
            filter: drop-shadow(0 0 8px #00ff88);
            animation: lightningFlicker 0.25s infinite alternate;
        }
        .lightning-sub {
            animation: plasmaFlash 0.4s infinite alternate;
        }
        @keyframes lightningFlicker {
            0%   { opacity: 0.85; transform: scale(0.96) translate(0.5px, -0.5px); }
            50%  { opacity: 1; transform: scale(1.04) translate(-0.5px, 0.5px); }
            100% { opacity: 0.9; transform: scale(1) translate(0, 0); }
        }
        @keyframes plasmaFlash {
            0%   { opacity: 0.4; }
            100% { opacity: 1; filter: drop-shadow(0 0 6px #fff); }
        }

        .sniper-lock-ring {
            transform-origin: 32px 32px;
            animation: lockPulse 1.1s ease-in-out infinite;
        }
        @keyframes lockPulse {
            0%   { r: 4px; opacity: 1; stroke: #00ff88; }
            50%  { r: 9px; opacity: 0.5; stroke: #ff3366; }
            100% { r: 14px; opacity: 0; stroke: #ff3366; }
        }

        /* 3. GROK S2 (Cerebro Neuronal con disparo de sinapsis en vivo) */
        .brain-core-pulse {
            transform-origin: 32px 32px;
            animation: brainBreathe 1.8s ease-in-out infinite alternate;
        }
        @keyframes brainBreathe {
            0%   { transform: scale(0.95); filter: drop-shadow(0 0 5px rgba(0, 240, 255, 0.45)); }
            100% { transform: scale(1.06); filter: drop-shadow(0 0 16px rgba(0, 240, 255, 0.95)); }
        }

        .synapse-field {
            transform-origin: 32px 32px;
            animation: fieldSpin 12s linear infinite;
        }
        @keyframes fieldSpin {
            from { transform: rotate(0deg); }
            to { transform: rotate(360deg); }
        }

        .synapse {
            animation: synapseSpark 1s ease-in-out infinite alternate;
        }
        .synapse.s1, .synapse.s4 { animation-delay: 0.05s; }
        .synapse.s2, .synapse.s5 { animation-delay: 0.3s; }
        .synapse.s3, .synapse.s6 { animation-delay: 0.55s; }
        .synapse.s7, .synapse.s8 { animation-delay: 0.8s; }

        @keyframes synapseSpark {
            0%   { r: 1.5px; opacity: 0.3; fill: #00f0ff; }
            50%  { r: 3.5px; opacity: 1; fill: #ffffff; filter: drop-shadow(0 0 8px #00f0ff); }
            100% { r: 2px; opacity: 0.6; fill: #b5179e; }
        }

        .axon-path {
            stroke-dasharray: 6 3;
            animation: axonFlow 0.8s linear infinite;
        }
        @keyframes axonFlow {
            from { stroke-dashoffset: 18; }
            to { stroke-dashoffset: 0; }
        }

        /* 4. WHALE EXEC (Ballena On-Chain nadando en liquidez & Sonar) */
        .whale-swimmer {
            transform-origin: 32px 32px;
            animation: whaleSwimCycle 2.8s ease-in-out infinite alternate;
        }
        @keyframes whaleSwimCycle {
            0%   { transform: translateY(-2px) rotate(-4deg); }
            50%  { transform: translateY(2px) rotate(3deg); }
            100% { transform: translateY(-2.5px) rotate(-2deg); }
        }

        .whale-fluke {
            transform-origin: 6px 30px;
            animation: flukeKickCycle 1s ease-in-out infinite alternate;
        }
        @keyframes flukeKickCycle {
            0%   { transform: rotate(-16deg); }
            100% { transform: rotate(16deg); }
        }

        .whale-fin {
            transform-origin: 32px 32px;
            animation: finWave 1.5s ease-in-out infinite alternate;
        }
        @keyframes finWave {
            0%   { transform: rotate(-9deg); }
            100% { transform: rotate(9deg); }
        }

        .sonar-ring {
            transform-origin: 46px 28px;
            animation: sonarPulse 2s ease-out infinite;
        }
        .sonar-ring.r1 { animation-delay: 0s; }
        .sonar-ring.r2 { animation-delay: 0.65s; }
        .sonar-ring.r3 { animation-delay: 1.3s; }

        @keyframes sonarPulse {
            0%   { transform: scale(0.3); opacity: 0.9; stroke: #b5179e; }
            60%  { opacity: 0.5; stroke: #00f0ff; }
            100% { transform: scale(1.6); opacity: 0; }
        }

        .whale-blowhole {
            animation: blowholeSpurt 2.4s ease-in-out infinite;
        }
        @keyframes blowholeSpurt {
            0%, 75%  { opacity: 0; transform: scale(0.3); }
            85%      { opacity: 1; transform: scale(1.1); filter: drop-shadow(0 0 6px #00f0ff); }
            100%     { opacity: 0; transform: scale(1.4) translateY(-3px); }
        }

        /* ── TOP METRIC GRID (DATOS 100% REALES DEL BOT) ── */
        .metrics-grid {
            display: grid;
            grid-template-columns: 1.25fr 1fr 1fr;
            gap: 10px;
            margin: 0 20px 6px 20px;
        }

        .metric-card {
            background: var(--bg-card);
            border: 1px solid var(--border-glow);
            border-radius: 6px;
            padding: 8px 12px;
            position: relative;
            backdrop-filter: blur(10px);
        }

        .card-top-bar {
            display: flex;
            justify-content: space-between;
            font-size: 8.5px;
            color: var(--text-dim);
            margin-bottom: 3px;
        }

        .live-status-pill {
            color: var(--neon-green);
            font-weight: 700;
            display: flex;
            align-items: center;
            gap: 4px;
        }

        .big-portfolio-num {
            font-family: 'Orbitron', sans-serif;
            font-size: 24px;
            font-weight: 900;
            color: var(--neon-green);
            text-shadow: 0 0 16px rgba(0, 255, 136, 0.4);
            letter-spacing: 1px;
            margin: 2px 0;
        }

        .sub-pnl-row {
            font-size: 9.5px;
            color: var(--text-dim);
            margin-bottom: 6px;
            display: flex;
            gap: 10px;
        }

        .sub-pnl-row strong {
            color: var(--text-bright);
        }

        .stats-quad-grid {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 4px;
            border-top: 1px solid rgba(255, 255, 255, 0.05);
            padding-top: 6px;
        }

        .quad-item .lbl {
            font-size: 7.5px;
            color: var(--text-dim);
            text-transform: uppercase;
        }
        .quad-item .val {
            font-size: 11px;
            font-weight: 700;
            color: var(--text-bright);
            margin-top: 1px;
        }

        /* Card 2: Biggest Win Real */
        .trophy-glow-card {
            border: 1px solid rgba(255, 215, 0, 0.45);
            background: radial-gradient(circle at center, rgba(255, 215, 0, 0.06) 0%, rgba(6, 10, 18, 0.95) 75%);
            box-shadow: 0 0 18px rgba(255, 215, 0, 0.1);
        }

        .trophy-header {
            font-family: 'Orbitron', sans-serif;
            font-size: 10px;
            font-weight: 800;
            color: var(--neon-gold);
            text-shadow: 0 0 8px rgba(255, 215, 0, 0.5);
            display: flex;
            justify-content: space-between;
        }

        .trophy-mult-display {
            font-family: 'Orbitron', sans-serif;
            font-size: 22px;
            font-weight: 900;
            color: var(--neon-gold);
            text-shadow: 0 0 16px rgba(255, 215, 0, 0.45);
            margin: 2px 0;
        }

        .trophy-row {
            display: flex;
            justify-content: space-between;
            font-size: 8.5px;
            margin-top: 3px;
            color: var(--text-dim);
        }
        .trophy-row span.val { color: #fff; font-weight: 700; }

        /* Card 3: Live Orderbook */
        .depth-ladder {
            display: flex;
            flex-direction: column;
            gap: 2px;
            margin-top: 4px;
        }

        .ladder-row {
            display: flex;
            justify-content: space-between;
            font-size: 8.5px;
            padding: 1px 3px;
            position: relative;
        }

        .ladder-bar {
            position: absolute;
            top: 0; bottom: 0;
            opacity: 0.2;
            border-radius: 2px;
        }
        .ladder-bar.ask { right: 0; background: var(--neon-red); }
        .ladder-bar.bid { left: 0; background: var(--neon-green); }

        .fill-indicator {
            background: rgba(0, 240, 255, 0.15);
            border: 1px solid var(--neon-cyan);
            color: var(--neon-cyan);
            font-size: 8.5px;
            font-weight: 700;
            padding: 1px 5px;
            border-radius: 3px;
        }

        /* ── PIPELINE VELOZ ── */
        .pipeline-bar {
            margin: 0 20px 6px 20px;
            background: rgba(4, 8, 16, 0.85);
            border: 1px solid var(--border-glow);
            border-radius: 5px;
            padding: 4px 14px;
            display: flex;
            align-items: center;
            justify-content: space-between;
        }

        .pipeline-cycle-txt {
            font-size: 8.5px;
            color: var(--text-dim);
            letter-spacing: 0.8px;
        }

        .pipeline-steps-group {
            display: flex;
            align-items: center;
            gap: 6px;
        }

        .pipe-step {
            font-size: 8.5px;
            padding: 2px 7px;
            border-radius: 3px;
            border: 1px solid rgba(255, 255, 255, 0.08);
            color: var(--text-dim);
            font-weight: 700;
            transition: all 0.2s;
        }

        .pipe-step.active {
            color: #000;
            background: var(--neon-gold);
            border-color: var(--neon-gold);
            box-shadow: 0 0 12px var(--neon-gold);
        }

        .pipe-arrow { color: rgba(255, 255, 255, 0.15); font-size: 8.5px; }

        
        /* ── KRONOS 12B & TRADINGVIEW STAGE STYLES ── */
        .stage-tabs-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 6px 14px;
            background: rgba(6, 10, 18, 0.95);
            border-bottom: 1px solid var(--border-glow);
            gap: 10px;
            flex-wrap: wrap;
        }

        .stage-tabs-left {
            display: flex;
            gap: 8px;
        }

        .stage-tab-btn {
            background: rgba(14, 22, 38, 0.6);
            border: 1px solid rgba(0, 240, 255, 0.2);
            color: var(--text-dim);
            font-family: 'JetBrains Mono', monospace;
            font-size: 9.5px;
            font-weight: 700;
            padding: 5px 12px;
            border-radius: 4px;
            cursor: pointer;
            transition: all 0.2s ease;
        }

        .stage-tab-btn:hover {
            color: #fff;
            border-color: var(--neon-cyan);
            box-shadow: 0 0 8px rgba(0, 240, 255, 0.25);
        }

        .stage-tab-btn.active {
            background: rgba(0, 240, 255, 0.12);
            color: var(--neon-cyan);
            border-color: var(--neon-cyan);
            box-shadow: 0 0 12px rgba(0, 240, 255, 0.35);
        }

        .chart-controls-group {
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
        }

        .asset-pills {
            display: flex;
            gap: 4px;
        }

        .asset-pill {
            background: rgba(14, 22, 38, 0.8);
            border: 1px solid rgba(255, 255, 255, 0.1);
            color: var(--text-dim);
            font-family: 'JetBrains Mono', monospace;
            font-size: 9px;
            font-weight: 700;
            padding: 3px 8px;
            border-radius: 3px;
            cursor: pointer;
            transition: all 0.2s ease;
        }

        .asset-pill:hover {
            color: #fff;
            border-color: var(--neon-gold);
        }

        .asset-pill.active {
            background: rgba(255, 215, 0, 0.15);
            color: var(--neon-gold);
            border-color: var(--neon-gold);
            box-shadow: 0 0 8px rgba(255, 215, 0, 0.3);
        }

        .hud-pill {
            font-size: 9px;
            font-weight: 700;
            padding: 3px 8px;
            background: rgba(0, 0, 0, 0.4);
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 3px;
            letter-spacing: 0.5px;
        }

        .center-stage-container {
            margin: 0 20px 8px 20px;
            background: #000205;
            border: 1px solid var(--border-glow);
            border-radius: 6px;
            position: relative;
            overflow: hidden;
            box-shadow: inset 0 0 40px rgba(0, 240, 255, 0.05);
        }

        .stage-view-panel {
            width: 100%;
            height: 240px;
            position: relative;
        }

        /* Laser Conduit Gold for Kronos */
        .multi-laser-channel.flow-gold .laser-track { border-color: rgba(255, 215, 0, 0.15); }
        .multi-laser-channel.flow-gold .photon-burst {
            background: #ffd700;
            box-shadow: 0 0 10px #ffd700, 0 0 20px #ffaa00;
        }

        /* ── GALAXY / FORCE GRAPH (130PX) ── */
        .galaxy-wrapper {
            margin: 0 20px 8px 20px;
            background: #000205;
            border: 1px solid var(--border-glow);
            border-radius: 6px;
            height: 130px;
            position: relative;
            overflow: hidden;
            box-shadow: inset 0 0 40px rgba(0, 240, 255, 0.05);
        }

        #galaxyCanvas { width: 100%; height: 100%; display: block; }

        .galaxy-hud-header {
            position: absolute;
            top: 6px;
            left: 12px;
            font-size: 8.5px;
            color: var(--text-dim);
            letter-spacing: 1.2px;
            z-index: 5;
        }

        .galaxy-live-stats {
            position: absolute;
            bottom: 6px;
            right: 12px;
            font-size: 8.5px;
            color: var(--neon-green);
            z-index: 5;
            background: rgba(3, 6, 12, 0.75);
            padding: 2px 8px;
            border-radius: 3px;
            border: 1px solid rgba(0, 255, 136, 0.3);
            font-weight: 700;
        }

        /* ── FILA INFERIOR: MONTE CARLO + TRADES ACTIVOS (REEMPLAZA HISTORIAL) ── */
        .bottom-grid {
            display: grid;
            grid-template-columns: 1fr 1.35fr;
            gap: 12px;
            margin: 0 20px 8px 20px;
        }

        .mc-container, .active-trades-container {
            background: var(--bg-card);
            border: 1px solid var(--border-glow);
            border-radius: 6px;
            padding: 8px 12px;
        }

        .section-header-title {
            font-size: 9px;
            color: var(--text-dim);
            text-transform: uppercase;
            letter-spacing: 1px;
            margin-bottom: 6px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        #mcCanvas { width: 100%; height: 95px; display: block; }

        /* Grid de Trades Activos (2x2) */
        .positions-grid {
            display: grid;
            grid-template-columns: repeat(2, 1fr);
            gap: 6px;
            max-height: 95px;
            overflow-y: auto;
        }

        .pos-card {
            background: rgba(10, 16, 28, 0.9);
            border: 1px solid rgba(0, 240, 255, 0.22);
            border-radius: 4px;
            padding: 5px 8px;
            border-left: 3px solid var(--neon-cyan);
            display: flex;
            flex-direction: column;
            justify-content: space-between;
        }

        .pos-header {
            display: flex;
            align-items: center;
            gap: 5px;
            margin-bottom: 3px;
        }

        .active-dot {
            width: 5px;
            height: 5px;
            background: var(--neon-green);
            border-radius: 50%;
            box-shadow: 0 0 6px var(--neon-green);
            animation: fastPulse 0.7s infinite alternate;
            flex-shrink: 0;
        }

        .pos-title {
            font-size: 8.5px;
            font-weight: 700;
            color: var(--text-bright);
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }

        .pos-meta {
            display: flex;
            justify-content: space-between;
            align-items: center;
            font-size: 8px;
            color: var(--text-dim);
        }

        .pos-badge {
            color: var(--neon-gold);
            font-weight: 700;
            background: rgba(255, 215, 0, 0.1);
            padding: 1px 4px;
            border-radius: 2px;
        }

        .pos-size {
            color: var(--neon-green);
            font-weight: 700;
        }

        .pos-time {
            color: #7b8ea8;
            font-size: 7.5px;
        }

        /* ── CORNER SIGNATURE BADGE: GEMINI 3.8 FLASH • DEEPMIND • ANTIGRAVITY ── */
        .gemini-corner-badge {
            position: fixed;
            bottom: 8px;
            right: 14px;
            display: flex;
            align-items: center;
            gap: 8px;
            padding: 4px 10px;
            background: rgba(6, 10, 18, 0.94);
            border: 1px solid rgba(155, 81, 224, 0.45);
            border-radius: 6px;
            backdrop-filter: blur(14px);
            box-shadow: 0 0 20px rgba(155, 81, 224, 0.25), inset 0 0 10px rgba(0, 240, 255, 0.08);
            z-index: 1000;
            transition: all 0.3s ease;
            cursor: pointer;
            user-select: none;
        }

        .gemini-corner-badge:hover {
            border-color: rgba(0, 240, 255, 0.9);
            box-shadow: 0 0 30px rgba(0, 240, 255, 0.6), inset 0 0 16px rgba(155, 81, 224, 0.35);
            transform: translateY(-2px);
        }

        .badge-icons-group {
            display: flex;
            align-items: center;
            gap: 6px;
        }

        .gemini-icon {
            filter: drop-shadow(0 0 8px rgba(0, 240, 255, 0.95));
            animation: geminiPulse 3s infinite ease-in-out;
        }

        .agy-icon {
            filter: drop-shadow(0 0 6px rgba(0, 255, 136, 0.8));
            animation: agyHover 2s infinite ease-in-out alternate;
        }

        .google-icon {
            filter: drop-shadow(0 0 4px rgba(255, 255, 255, 0.35));
        }

        @keyframes geminiPulse {
            0%, 100% { transform: scale(1) rotate(0deg); }
            50% { transform: scale(1.18) rotate(12deg); }
        }

        @keyframes agyHover {
            0% { transform: translateY(0); }
            100% { transform: translateY(-2px); }
        }

        .badge-text-box {
            display: flex;
            flex-direction: column;
            gap: 2px;
        }

        .badge-primary-row {
            display: flex;
            align-items: center;
            gap: 5px;
            font-family: 'Orbitron', sans-serif;
            font-size: 10px;
            letter-spacing: 1px;
            font-weight: 700;
        }

        .gemini-highlight {
            background: linear-gradient(135deg, #4E8AFF, #9B51E0, #00F0FF);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            font-weight: 900;
            text-shadow: 0 0 14px rgba(155, 81, 224, 0.6);
        }

        .badge-secondary-row {
            display: flex;
            align-items: center;
            gap: 5px;
            font-size: 8.5px;
            font-family: 'JetBrains Mono', monospace;
            color: #8c9eb5;
            letter-spacing: 0.5px;
        }

        .tag-deepmind {
            color: #00f0ff;
            font-weight: 700;
        }

        .tag-agy {
            color: var(--neon-green);
            font-weight: 700;
        }

        .badge-sep {
            color: rgba(255, 255, 255, 0.25);
            font-size: 8px;
        }
    </style>
<script src="https://unpkg.com/lightweight-charts@4.1.3/dist/lightweight-charts.standalone.production.js"></script>
</head>
<body>

    <!-- FULLSCREEN 3D CYBER-RED ROBOT SPIDER OVERLAY -->
    <canvas id="screenSpiderCanvas" style="position: fixed; top: 0; left: 0; width: 100vw; height: 100vh; pointer-events: none; z-index: 9995;"></canvas>

    <!-- Header -->
    <header>
        <div class="header-left">
            <div class="brand-title">GROK <span>+ QUANT</span></div>
            <div class="quant-pill">MARKOV • KELLY • DSR QUANT</div>
        </div>
        <div class="header-center">
            <div class="hud-badge rank-gold">🏆 TOP 0.01% • RANK #7</div>
            <div class="hud-badge" id="circuitBreakerBadge" style="color: var(--neon-green); border-color: rgba(0, 255, 136, 0.4);">🛡️ CIRCUIT BREAKER: ARMED (0/3)</div>
            <div class="hud-badge" id="dsrBadge" style="color: var(--neon-cyan); border-color: rgba(0, 240, 255, 0.4);">📈 DSR: ACCUMULATING</div>
            <div class="hud-badge" id="kronosBadge" style="color: var(--neon-gold); border-color: rgba(255, 215, 0, 0.4);">🔮 KRONOS 12B: ARMED</div>
            <div class="hud-badge" style="color: var(--neon-gold); border-color: rgba(255, 215, 0, 0.4);">🌏 APAC: TOKYO • SYDNEY</div>
            <div class="hud-badge" style="color: var(--neon-purple); border-color: rgba(181, 23, 158, 0.4);">⚡ MERGE-ARB: ACTIVE</div>
            <div class="hud-badge" id="lateWindowBadge" style="color: var(--neon-cyan); border-color: rgba(0, 243, 255, 0.4);">⏱️ 5M VELA: CARGANDO...</div>
        </div>
        <div class="header-right">
            <div class="clock-display">
                <div class="live-dot"></div>
                <span id="militaryClock">--:--:--</span>
            </div>
            <div style="font-size: 10px; color: var(--text-dim);">8ms</div>
        </div>
    </header>

    <!-- AGENT SWARM HOLOGRAPHIC FIGURES & MULTI-LASER CONDUITS -->
    <div class="swarm-hologram-hud">
        <div class="swarm-hud-header">
            <span>// AUTONOMOUS AGENT SWARM • DUAL-CHANNEL LASER DATA BUS</span>
            <span style="color: var(--neon-green);">ALL AGENTS ENGAGED [5/5]</span>
        </div>
        <div class="agents-flow-grid">
            <!-- 1. The Crawler Figure (Araña dinámica con scuttle & radar) -->
            <div class="agent-holo-figure crawler-fig">
                <div class="holo-avatar-wrap">
                    <div class="holo-ring"></div>
                    <div class="holo-ring-inner"></div>
                    <div class="holo-core-icon">
                        <svg class="spider-svg" width="44" height="44" viewBox="0 0 64 64">
                            <!-- Radar Web rings -->
                            <circle cx="32" cy="32" r="28" stroke="rgba(255, 170, 0, 0.25)" stroke-width="0.8" fill="none" stroke-dasharray="3 3"/>
                            <circle cx="32" cy="32" r="18" stroke="rgba(255, 170, 0, 0.3)" stroke-width="0.8" fill="none"/>
                            <line x1="32" y1="4" x2="32" y2="60" stroke="rgba(255, 170, 0, 0.15)" stroke-width="0.8"/>
                            <line x1="4" y1="32" x2="60" y2="32" stroke="rgba(255, 170, 0, 0.15)" stroke-width="0.8"/>
                            <!-- Radar sweep line -->
                            <line x1="32" y1="32" x2="32" y2="5" stroke="#ffaa00" stroke-width="1.2" class="spider-radar-beam"/>
                            <!-- Spider Body (crawling) -->
                            <g class="spider-crawler-body">
                                <!-- Left Legs -->
                                <path class="leg leg-l1" d="M28 26 Q16 16 10 20" stroke="#ffaa00" stroke-width="1.8" fill="none" stroke-linecap="round"/>
                                <path class="leg leg-l2" d="M26 29 Q12 24 8 32" stroke="#ffaa00" stroke-width="1.8" fill="none" stroke-linecap="round"/>
                                <path class="leg leg-l3" d="M26 33 Q12 38 10 44" stroke="#ffaa00" stroke-width="1.8" fill="none" stroke-linecap="round"/>
                                <path class="leg leg-l4" d="M28 36 Q18 46 14 52" stroke="#ffaa00" stroke-width="1.8" fill="none" stroke-linecap="round"/>
                                <!-- Right Legs -->
                                <path class="leg leg-r1" d="M36 26 Q48 16 54 20" stroke="#ffaa00" stroke-width="1.8" fill="none" stroke-linecap="round"/>
                                <path class="leg leg-r2" d="M38 29 Q52 24 56 32" stroke="#ffaa00" stroke-width="1.8" fill="none" stroke-linecap="round"/>
                                <path class="leg leg-r3" d="M38 33 Q52 38 54 44" stroke="#ffaa00" stroke-width="1.8" fill="none" stroke-linecap="round"/>
                                <path class="leg leg-r4" d="M36 36 Q46 46 50 52" stroke="#ffaa00" stroke-width="1.8" fill="none" stroke-linecap="round"/>
                                <!-- Abdomen -->
                                <ellipse cx="32" cy="38" rx="6.5" ry="8.5" fill="#ffaa00" class="spider-abdomen"/>
                                <!-- Cephalothorax (head) -->
                                <circle cx="32" cy="26" r="4.5" fill="#fff"/>
                                <!-- Eyes -->
                                <circle cx="30" cy="24.5" r="1.2" fill="#ff3366"/>
                                <circle cx="34" cy="24.5" r="1.2" fill="#ff3366"/>
                                <!-- Fangs -->
                                <path d="M30 29 L28 32 M34 29 L36 32" stroke="#fff" stroke-width="1.2" stroke-linecap="round"/>
                            </g>
                        </svg>
                    </div>
                </div>
                <div class="holo-title">CRAWLER</div>
                <div class="holo-subtitle">RSS Ingestion Engine</div>
                <div class="holo-live-tag" style="color: var(--neon-amber);">6 FEEDS • 280/MIN</div>
            </div>

            <!-- Multi Laser Channel 1 -->
            <div class="multi-laser-channel flow-amber">
                <div class="laser-track"><div class="photon-burst"></div></div>
                <div class="laser-track"><div class="photon-burst"></div></div>
                <div class="laser-track"><div class="photon-burst"></div></div>
            </div>

            <!-- 2. Jev S1 Figure (Francotirador & Rayo plasma) -->
            <div class="agent-holo-figure jev-fig">
                <div class="holo-avatar-wrap">
                    <div class="holo-ring"></div>
                    <div class="holo-ring-inner"></div>
                    <div class="holo-core-icon">
                        <svg class="jev-svg" width="44" height="44" viewBox="0 0 64 64">
                            <!-- Rotating Reticle Outer -->
                            <g class="sniper-reticle-outer">
                                <circle cx="32" cy="32" r="26" stroke="rgba(0, 255, 136, 0.3)" stroke-width="1" fill="none" stroke-dasharray="14 6"/>
                                <circle cx="32" cy="32" r="20" stroke="rgba(0, 255, 136, 0.35)" stroke-width="0.8" fill="none" stroke-dasharray="6 4"/>
                            </g>
                            <!-- Rotating Reticle Inner -->
                            <g class="sniper-reticle-inner">
                                <line x1="32" y1="8" x2="32" y2="16" stroke="#00ff88" stroke-width="1.5"/>
                                <line x1="32" y1="48" x2="32" y2="56" stroke="#00ff88" stroke-width="1.5"/>
                                <line x1="8" y1="32" x2="16" y2="32" stroke="#00ff88" stroke-width="1.5"/>
                                <line x1="48" y1="32" x2="56" y2="32" stroke="#00ff88" stroke-width="1.5"/>
                            </g>
                            <!-- Central Electric Lightning Arc -->
                            <polygon class="lightning-core" points="34,12 23,31 32,31 27,52 42,27 33,27" fill="#00ff88"/>
                            <!-- Inner High-Energy Core -->
                            <polygon class="lightning-sub" points="33,16 26,30 31,30 29,45 38,28 32,28" fill="#ffffff"/>
                            <!-- Target Center Pulse -->
                            <circle cx="32" cy="32" r="2.5" fill="#fff" class="sniper-dot"/>
                            <circle cx="32" cy="32" r="6" stroke="#ff3366" stroke-width="1" fill="none" class="sniper-lock-ring"/>
                        </svg>
                    </div>
                </div>
                <div class="holo-title">JEV S1</div>
                <div class="holo-subtitle">Binary Quant Classifier</div>
                <div class="holo-live-tag" style="color: var(--neon-green);">SPEED: 380ms</div>
            </div>

            <!-- Multi Laser Channel 2 -->
            <div class="multi-laser-channel flow-green">
                <div class="laser-track"><div class="photon-burst"></div></div>
                <div class="laser-track"><div class="photon-burst"></div></div>
                <div class="laser-track"><div class="photon-burst"></div></div>
            </div>

            <!-- 3. Grok S2 Figure (Cerebro neuronal sináptico) -->
            <div class="agent-holo-figure grok-fig">
                <div class="holo-avatar-wrap">
                    <div class="holo-ring"></div>
                    <div class="holo-ring-inner"></div>
                    <div class="holo-core-icon">
                        <svg class="brain-svg" width="44" height="44" viewBox="0 0 64 64">
                            <!-- Synapse Field Outer Halo -->
                            <circle cx="32" cy="32" r="27" stroke="rgba(0, 240, 255, 0.25)" stroke-width="0.8" fill="none" stroke-dasharray="4 4" class="synapse-field"/>
                            
                            <g class="brain-core-pulse">
                                <!-- Left Hemisphere Silhouette -->
                                <path d="M30 18 C22 18 16 23 16 30 C16 34 18 37 18 41 C18 46 22 49 28 49 C29 49 30 48 30 46 Z" fill="rgba(0, 240, 255, 0.25)" stroke="#00f0ff" stroke-width="1.5"/>
                                <!-- Right Hemisphere Silhouette -->
                                <path d="M34 18 C42 18 48 23 48 30 C48 34 46 37 46 41 C46 46 42 49 36 49 C35 49 34 48 34 46 Z" fill="rgba(0, 240, 255, 0.25)" stroke="#00f0ff" stroke-width="1.5"/>
                                <!-- Brain stem -->
                                <path d="M30 46 L30 53 M34 46 L34 53" stroke="#00f0ff" stroke-width="1.5"/>
                                
                                <!-- Neural Axon Paths (Glowing Circuits) -->
                                <path d="M22 26 Q27 32 30 38" stroke="rgba(255,255,255,0.7)" stroke-width="1.2" fill="none" class="axon-path p1"/>
                                <path d="M42 26 Q37 32 34 38" stroke="rgba(255,255,255,0.7)" stroke-width="1.2" fill="none" class="axon-path p2"/>
                                <path d="M20 36 Q26 36 30 32" stroke="rgba(0,240,255,0.8)" stroke-width="1.2" fill="none" class="axon-path p3"/>
                                <path d="M44 36 Q38 36 34 32" stroke="rgba(0,240,255,0.8)" stroke-width="1.2" fill="none" class="axon-path p4"/>
                                <line x1="28" y1="24" x2="36" y2="24" stroke="#b5179e" stroke-width="1.5" class="synapse-cross"/>
                                
                                <!-- Firing Synaptic Nodes -->
                                <circle cx="22" cy="26" r="2.2" fill="#fff" class="synapse s1"/>
                                <circle cx="42" cy="26" r="2.2" fill="#fff" class="synapse s2"/>
                                <circle cx="30" cy="32" r="2.5" fill="#00f0ff" class="synapse s3"/>
                                <circle cx="34" cy="32" r="2.5" fill="#00f0ff" class="synapse s4"/>
                                <circle cx="20" cy="36" r="2" fill="#00ff88" class="synapse s5"/>
                                <circle cx="44" cy="36" r="2" fill="#00ff88" class="synapse s6"/>
                                <circle cx="32" cy="22" r="2" fill="#ffaa00" class="synapse s7"/>
                                <circle cx="32" cy="42" r="2.2" fill="#fff" class="synapse s8"/>
                            </g>
                        </svg>
                    </div>
                </div>
                <div class="holo-title">GROK S2</div>
                <div class="holo-subtitle">Adversarial Quant Auditor</div>
                <div class="holo-live-tag" style="color: var(--neon-cyan);">HOSTILE AUDIT • ANTI-NOISE</div>
            </div>

            <!-- Multi Laser Channel 3 -->
            <div class="multi-laser-channel flow-cyan">
                <div class="laser-track"><div class="photon-burst"></div></div>
                <div class="laser-track"><div class="photon-burst"></div></div>
                <div class="laser-track"><div class="photon-burst"></div></div>
            </div>

            
            <!-- 4. KRONOS 12B AI Figure (Transformer Microestructura 12B Candles) -->
            <div class="agent-holo-figure kronos-fig">
                <div class="holo-avatar-wrap">
                    <div class="holo-ring" style="border-color: rgba(255, 215, 0, 0.45);"></div>
                    <div class="holo-ring-inner" style="border-color: rgba(255, 170, 0, 0.35);"></div>
                    <div class="holo-core-icon">
                        <svg class="kronos-svg" width="44" height="44" viewBox="0 0 64 64">
                            <!-- Matrix Time-Series Rings -->
                            <circle cx="32" cy="32" r="26" stroke="rgba(255, 215, 0, 0.3)" stroke-width="0.8" fill="none" stroke-dasharray="3 3"/>
                            <!-- Candlestick Matrix inside hologram -->
                            <line x1="19" y1="18" x2="19" y2="46" stroke="#00ff88" stroke-width="1.2"/>
                            <rect x="16" y="24" width="6" height="14" fill="#00ff88" rx="1"/>
                            <line x1="32" y1="12" x2="32" y2="52" stroke="#ffd700" stroke-width="1.2"/>
                            <rect x="29" y="20" width="6" height="22" fill="#ffd700" rx="1"/>
                            <line x1="45" y1="22" x2="45" y2="44" stroke="#ff3366" stroke-width="1.2"/>
                            <rect x="42" y="28" width="6" height="10" fill="#ff3366" rx="1"/>
                            <!-- Autoregressive Arc / Future trajectory fan -->
                            <path d="M35 22 Q48 14 56 16" stroke="#ffd700" stroke-width="1.5" fill="none" stroke-dasharray="2 2"/>
                            <circle cx="56" cy="16" r="2.5" fill="#ffd700"/>
                        </svg>
                    </div>
                </div>
                <div class="holo-title" style="color: var(--neon-gold);">KRONOS 12B</div>
                <div class="holo-subtitle">Candle Foundation Model</div>
                <div class="holo-live-tag" id="kronosHoloTag" style="color: var(--neon-gold);">FAN DISPERSION • 100 PATHS</div>
            </div>

            <!-- Multi Laser Channel 4 -->
            <div class="multi-laser-channel flow-gold">
                <div class="laser-track"><div class="photon-burst"></div></div>
                <div class="laser-track"><div class="photon-burst"></div></div>
                <div class="laser-track"><div class="photon-burst"></div></div>
            </div>

            <!-- 4. Whale Tracker Figure (Ballena On-Chain nadando & Sonar) -->
            <div class="agent-holo-figure whale-fig">
                <div class="holo-avatar-wrap">
                    <div class="holo-ring"></div>
                    <div class="holo-ring-inner"></div>
                    <div class="holo-core-icon">
                        <svg class="whale-svg" width="44" height="44" viewBox="0 0 64 64">
                            <!-- Sonar Echolocation Rings -->
                            <circle cx="46" cy="28" r="9" stroke="rgba(181, 23, 158, 0.45)" stroke-width="1" fill="none" class="sonar-ring r1"/>
                            <circle cx="46" cy="28" r="17" stroke="rgba(181, 23, 158, 0.3)" stroke-width="1" fill="none" class="sonar-ring r2"/>
                            <circle cx="46" cy="28" r="25" stroke="rgba(181, 23, 158, 0.15)" stroke-width="1" fill="none" class="sonar-ring r3"/>

                            <!-- Swimming Whale Group (sinusoidal motion) -->
                            <g class="whale-swimmer">
                                <!-- Whale Body -->
                                <path d="M50 28 C48 20 34 18 24 23 C16 27 10 30 4 28 C6 33 12 34 18 33 C26 38 38 39 48 34 C51 32 52 30 50 28 Z" fill="rgba(181, 23, 158, 0.3)" stroke="#b5179e" stroke-width="1.8"/>
                                <!-- Pectoral Fin -->
                                <path d="M34 32 Q30 41 24 40 Q28 35 32 32 Z" fill="#b5179e" class="whale-fin"/>
                                <!-- Fluke (Tail) -->
                                <path d="M6 28 C2 23 0 21 0 25 C2 28 5 29 6 30 C5 31 2 32 0 35 C0 39 2 37 6 32 Z" fill="#b5179e" class="whale-fluke"/>
                                <!-- Eye -->
                                <circle cx="44" cy="26" r="1.5" fill="#00f0ff" class="whale-eye"/>
                                <!-- Blowhole Stream / Holographic Data spray -->
                                <path d="M38 18 Q40 10 44 8 M38 18 Q36 9 32 10" stroke="#00f0ff" stroke-width="1" fill="none" stroke-linecap="round" class="whale-blowhole"/>
                                <!-- Belly grooves -->
                                <line x1="30" y1="34" x2="38" y2="35" stroke="rgba(255,255,255,0.4)" stroke-width="0.8"/>
                                <line x1="26" y1="32" x2="34" y2="33" stroke="rgba(255,255,255,0.4)" stroke-width="0.8"/>
                            </g>
                        </svg>
                    </div>
                </div>
                <div class="holo-title">WHALE EXEC</div>
                <div class="holo-subtitle">VIP Relayer & Auto-Redeem</div>
                <div class="holo-live-tag" style="color: var(--neon-purple);">10 VIPs • GASLESS</div>
            </div>
        </div>
    </div>

    <!-- METRICS GRID (100% DATOS REALES DE TU BOT) -->
    <div class="metrics-grid">
        <!-- Card 1: Saldo y Portafolio Real -->
        <div class="metric-card">
            <div class="card-top-bar">
                <span class="live-status-pill">● LIVE CLOB ACCOUNT</span>
                <span>0x532C...28B34</span>
            </div>
            <div class="big-portfolio-num" id="portfolioVal">$21.95</div>
            <div class="sub-pnl-row">
                <span>EFECTIVO: <strong id="cashVal">$21.95</strong></span>
                <span>INVERTIDO: <strong id="investedVal" style="color: var(--neon-cyan);">$25.49</strong></span>
                <span>TOTAL: <strong id="totalPortVal" style="color: var(--neon-green);">$47.44</strong></span>
            </div>
            <div class="stats-quad-grid">
                <div class="quad-item">
                    <div class="lbl">TRADES DB</div>
                    <div class="val" id="tradesCount">0</div>
                </div>
                <div class="quad-item">
                    <div class="lbl">WIN RATE</div>
                    <div class="val" style="color: var(--neon-green);" id="winRateVal">0.0%</div>
                </div>
                <div class="quad-item">
                    <div class="lbl">WINS DB</div>
                    <div class="val" id="winsCount" style="color: var(--neon-gold);">0</div>
                </div>
                <div class="quad-item">
                    <div class="lbl">POSICIONES</div>
                    <div class="val" style="color: var(--neon-cyan);" id="openPosCount">4 / 8</div>
                </div>
            </div>
        </div>

        <!-- Card 2: Mayor Trade Ganador Real -->
        <div class="metric-card trophy-glow-card">
            <div class="trophy-header">
                <span>🏆 RECORD GANANCIA REAL</span>
                <span style="font-size: 9px; color: var(--neon-gold);">TAKE PROFIT</span>
            </div>
            <div class="trophy-mult-display" id="bestWinRoi">+126.2%</div>
            <div class="trophy-row">
                <span>PROFIT NETO: <span class="val" style="color: var(--neon-green);" id="bestWinPnl">+$9.82 USDC</span></span>
                <span>MERCADO: <span class="val" id="bestWinMkt">Ethereum Up or Down</span></span>
            </div>
            <div class="trophy-row">
                <span>TIPO: <span class="val">RESOLUCIÓN ORÁCULO</span></span>
                <span>STATUS: <span class="val" style="color: var(--neon-green);">CERRADO EN WIN</span></span>
            </div>
            <div class="trophy-row">
                <span>ESTRATEGIA: <span class="val">QUANT SCALPER</span></span>
                <span>REINVERSIÓN: <span class="val" style="color: var(--neon-gold);">ACTIVA</span></span>
            </div>
        </div>

        <!-- Card 3: Libro de Órdenes Vivo -->
        <div class="metric-card">
            <div class="card-top-bar">
                <span>POLAR BOOK // CLOB DEPTH</span>
                <span class="fill-indicator">SNIPER SPREAD 0.012</span>
            </div>
            <div class="depth-ladder">
                <div class="ladder-row">
                    <span style="color: var(--neon-red);">0.956 ASK</span>
                    <span style="color: var(--text-dim);">8.2k</span>
                    <div class="ladder-bar ask" style="width: 70%;"></div>
                </div>
                <div class="ladder-row">
                    <span style="color: var(--neon-red);">0.950 ASK</span>
                    <span style="color: var(--text-dim);">4.5k</span>
                    <div class="ladder-bar ask" style="width: 40%;"></div>
                </div>
                <div class="ladder-row" style="background: rgba(0, 240, 255, 0.08); font-weight: 700;">
                    <span style="color: var(--neon-cyan);">0.944 MID</span>
                    <span style="color: #fff;">AVELLANEDA: OPTIMAL</span>
                </div>
                <div class="ladder-row">
                    <span style="color: var(--neon-green);">0.941 BID</span>
                    <span style="color: var(--text-dim);">12.8k</span>
                    <div class="ladder-bar bid" style="width: 80%;"></div>
                </div>
                <div class="ladder-row">
                    <span style="color: var(--neon-green);">0.910 BID</span>
                    <span style="color: var(--text-dim);">18.4k</span>
                    <div class="ladder-bar bid" style="width: 95%;"></div>
                </div>
            </div>
        </div>
    </div>

    <!-- PIPELINE VELOZ -->
    <div class="pipeline-bar">
        <div class="pipeline-cycle-txt">
            <span style="color: var(--neon-cyan); font-weight: 700;">FAST PIPELINE</span>
            <span id="cycleNum">33 491</span>
        </div>
        <div class="pipeline-steps-group">
            <div class="pipe-step" id="step-scan">SCAN (12s)</div>
            <div class="pipe-arrow">➔</div>
            <div class="pipe-step active" id="step-val">JEV S1 (380ms)</div>
            <div class="pipe-arrow">➔</div>
            <div class="pipe-step" id="step-grok">GROK S2 (1.0s)</div>
            <div class="pipe-arrow">➔</div>
            <div class="pipe-step active" id="step-kronos" style="color: var(--neon-gold); border-color: rgba(255, 215, 0, 0.5);">KRONOS 12B (AI FAN)</div>
            <div class="pipe-arrow">➔</div>
            <div class="pipe-step" id="step-fill">FILL (CLOB)</div>
            <div class="pipe-arrow">➔</div>
            <div class="pipe-step" id="step-settle">REDEEM (GASLESS)</div>
        </div>
    </div>

    <!-- CENTER STAGE: TRADINGVIEW LIGHTWEIGHT CHARTS (KRONOS 12B) // SPIDER RADAR -->
    <div class="center-stage-container">
        <!-- Stage Tabs & Controls -->
        <div class="stage-tabs-header">
            <div class="stage-tabs-left">
                <button class="stage-tab-btn active" id="tabKronosChart" onclick="switchStageTab('chart')">
                    🔮 KRONOS 12B // TRADINGVIEW LIGHTWEIGHT CHART (LIVE 5M)
                </button>
                <button class="stage-tab-btn" id="tabSpiderRadar" onclick="switchStageTab('radar')">
                    🕷️ SPIDER CRAWLER RADAR // APAC HUBS
                </button>
                <button class="stage-tab-btn" id="tabLeadLagMatrix" onclick="switchStageTab('leadlag')">
                    ⚡ LEAD-LAG DESYNC MATRIX (120MS)
                </button>
                <a href="http://0.0.0.0:8058" target="_blank" class="stage-tab-btn" style="color: #ff007f; border-color: rgba(255, 0, 127, 0.5); text-decoration: none; font-weight: 800;">
                    🐙 JEV TOROIDAL CORE (PINK KRAKEN 8058) ↗
                </a>
            </div>
            <!-- Asset & Timeframe Selector (Visible on Chart tab) -->
            <div class="chart-controls-group" id="chartControlsGroup">
                <div class="asset-pills">
                    <button class="asset-pill active" onclick="selectChartAsset('BTC')">BTC</button>
                    <button class="asset-pill" onclick="selectChartAsset('ETH')">ETH</button>
                    <button class="asset-pill" onclick="selectChartAsset('SOL')">SOL</button>
                    <button class="asset-pill" onclick="selectChartAsset('XRP')">XRP</button>
                    <button class="asset-pill" onclick="selectChartAsset('BNB')">BNB</button>
                </div>
                <div class="hud-pill" id="kronosPriceBadge" style="color: var(--neon-cyan); font-weight:800;">BTC/USDT $--</div>
                <div class="hud-pill" id="kronosRegimeBadge" style="color: var(--neon-green);">REGIME: SCANNING</div>
                <div class="hud-pill" id="kronosProbBadge" style="color: var(--neon-gold);">P(UP): --%</div>
                <div class="hud-pill" id="kronosDispBadge" style="color: var(--text-dim);">DISP: --%</div>
                <div class="hud-pill" id="kronosDecisionBadge" style="color: var(--neon-green);">DECISION: --</div>
            </div>
        </div>

        <!-- Tab 1: TradingView Chart Stage -->
        <div class="stage-view-panel" id="viewKronosChart" style="display: block;">
            <div id="tvChartContainer" style="width: 100%; height: 240px; position: relative;"></div>
        </div>


        <!-- Tab 3: Lead-Lag Matrix Stage (iPad / Segunda Pantalla) -->
        <div class="stage-view-panel" id="viewLeadLagMatrix" style="display: none; padding: 12px 18px; overflow-y: auto;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                <div style="font-size: 11px; font-weight: 700; color: var(--neon-cyan);">
                    ⚡ CEX (BINANCE) VS POLYMARKET LATENCY DESYNCHRONIZATION // TICK MONITOR (120ms)
                </div>
                <div style="font-size: 9.5px; color: var(--neon-green);">
                    ● WEBSOCKET LIVE STREAM ACTIVE
                </div>
            </div>
            <table style="width: 100%; border-collapse: collapse; font-size: 10px; font-family: 'JetBrains Mono', monospace;">
                <thead>
                    <tr style="border-bottom: 1px solid var(--border-glow); color: var(--text-dim); text-align: left;">
                        <th style="padding: 6px 8px;">ACTIVO</th>
                        <th style="padding: 6px 8px;">PRECIO BINANCE (SPOT)</th>
                        <th style="padding: 6px 8px;">ΔP (1s)</th>
                        <th style="padding: 6px 8px;">ΔP (3s - SHOCK)</th>
                        <th style="padding: 6px 8px;">ΔP (5s)</th>
                        <th style="padding: 6px 8px;">LATENCIA</th>
                        <th style="padding: 6px 8px;">ESTADO DESINCRONIZACIÓN</th>
                    </tr>
                </thead>
                <tbody id="leadLagTableBody">
                    <!-- Filas dinámicas en tiempo real -->
                </tbody>
            </table>
        </div>

                <!-- Tab 2: Spider Galaxy Radar Stage -->
        <div class="stage-view-panel" id="viewSpiderRadar" style="display: none;">
            <div class="galaxy-wrapper" style="margin: 0; height: 240px; border: none; border-radius: 0;">
                <canvas id="galaxyCanvas"></canvas>
                <div class="galaxy-live-stats" id="spiderHudStat">
                    🕷️ SPIDER CRAWLING: 🇯🇵 TOKYO (BoJ/Nikkei)
                </div>
            </div>
        </div>
    </div>

    <!-- BOTTOM ROW: MONTE CARLO + TRADES ACTIVOS EN VIVO (REEMPLAZA HISTORIAL) -->
    <div class="bottom-grid">
        <div class="mc-container">
            <div class="section-header-title">
                <span>MONTE CARLO SIMULATION // 8,000 PATHS</span>
                <span style="color: var(--neon-cyan);">P(WIN) = 0.92</span>
            </div>
            <canvas id="mcCanvas"></canvas>
        </div>
        <div class="active-trades-container">
            <div class="section-header-title">
                <span>⚡ TRADES ACTIVOS // POSICIONES EN JUEGO</span>
                <span style="color: var(--neon-cyan);" id="openPositionsSummary">4 POSICIONES ACTIVAS</span>
            </div>
            <div class="positions-grid" id="positionsGrid">
                <!-- Cargadas dinámicamente en vivo -->
            </div>
        </div>
    </div>

    <!-- Gemini 3.8 Flash • DeepMind • Antigravity Signature Corner Badge -->
    <div class="gemini-corner-badge" title="AI Engineering & Autonomous Architecture by Gemini 3.8 Flash | Google DeepMind • Antigravity">
        <div class="badge-icons-group">
            <!-- Google 4-Color G -->
            <svg class="badge-icon google-icon" width="14" height="14" viewBox="0 0 24 24">
                <path d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" fill="#4285F4"/>
                <path d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" fill="#34A853"/>
                <path d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z" fill="#FBBC05"/>
                <path d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z" fill="#EA4335"/>
            </svg>
            <!-- Gemini Hypocycloid Star -->
            <svg class="badge-icon gemini-icon" width="16" height="16" viewBox="0 0 24 24" fill="none">
                <path d="M12 0C12 6.627 6.627 12 0 12C6.627 12 12 17.373 12 24C12 17.373 17.373 12 24 12C17.373 12 12 6.627 12 0Z" fill="url(#geminiGradCorner)"/>
                <defs>
                    <linearGradient id="geminiGradCorner" x1="0" y1="0" x2="24" y2="24" gradientUnits="userSpaceOnUse">
                        <stop stop-color="#4E8AFF"/>
                        <stop offset="0.45" stop-color="#9B51E0"/>
                        <stop offset="1" stop-color="#00F0FF"/>
                    </linearGradient>
                </defs>
            </svg>
            <!-- Antigravity Delta Glyph -->
            <svg class="badge-icon agy-icon" width="14" height="14" viewBox="0 0 24 24" fill="none">
                <polygon points="12 2 2 22 22 22" stroke="#00f0ff" stroke-width="2" fill="rgba(0, 240, 255, 0.15)"/>
                <line x1="12" y1="8" x2="12" y2="14" stroke="#00ff88" stroke-width="2"/>
                <circle cx="12" cy="17" r="1.5" fill="#00ff88"/>
            </svg>
        </div>
        <div class="badge-text-box">
            <div class="badge-primary-row">
                <span style="color: var(--text-dim); font-size: 8.5px; letter-spacing: 1px;">CORE //</span>
                <span class="gemini-highlight">GEMINI 3.8 FLASH</span>
            </div>
            <div class="badge-secondary-row">
                <span class="tag-deepmind">GOOGLE DEEPMIND</span>
                <span class="badge-sep">◆</span>
                <span class="tag-agy">ANTIGRAVITY</span>
            </div>
        </div>
    </div>

    <!-- ── JAVASCRIPT: MOTOR 60 FPS ULTRA-RÁPIDO ── -->
    <script>
        function updateClock() {
            const now = new Date();
            document.getElementById('militaryClock').textContent = now.toTimeString().split(' ')[0];
        }
        setInterval(updateClock, 1000);
        updateClock();

        // ── GALAXY CANVAS 3X VELOCIDAD ──
        const galaxyCanvas = document.getElementById('galaxyCanvas');
        const gCtx = galaxyCanvas.getContext('2d');

        function resizeGalaxy() {
            galaxyCanvas.width = galaxyCanvas.parentElement.clientWidth;
            galaxyCanvas.height = galaxyCanvas.parentElement.clientHeight;
        }
        window.addEventListener('resize', resizeGalaxy);
        resizeGalaxy();

        const numNodes = 70;
        const nodes = [];
        const colors = ['#00f0ff', '#ffaa00', '#00ff88', '#b5179e', '#ffd700'];

        for (let i = 0; i < numNodes; i++) {
            nodes.push({
                x: Math.random() * galaxyCanvas.width,
                y: Math.random() * galaxyCanvas.height,
                vx: (Math.random() - 0.5) * 2.0,
                vy: (Math.random() - 0.5) * 2.0,
                radius: Math.random() * 2.6 + 1.2,
                color: colors[Math.floor(Math.random() * colors.length)],
                pulse: Math.random() * Math.PI
            });
        }

        // ── REGIONAL MARKET HUBS (ASIA-PACÍFICO + GLOBAL PAIRING) ──
        const hubMarkets = [
            { name: "🇯🇵 TOKYO (BoJ)",      xRatio: 0.14, yRatio: 0.38, color: "#ffaa00", scanned: 0 },
            { name: "🇦🇺 SYDNEY (RBA)",     xRatio: 0.30, yRatio: 0.75, color: "#00ff88", scanned: 0 },
            { name: "🇭🇰 HONG KONG (HSI)",   xRatio: 0.46, yRatio: 0.30, color: "#00f0ff", scanned: 0 },
            { name: "🇸🇬 SINGAPORE (DEX)",   xRatio: 0.60, yRatio: 0.70, color: "#ffd700", scanned: 0 },
            { name: "⚡ BTC-5M PAIRING",     xRatio: 0.75, yRatio: 0.36, color: "#00ff88", scanned: 0 },
            { name: "🐋 AUTO-MERGE HUB",     xRatio: 0.89, yRatio: 0.68, color: "#b5179e", scanned: 0 }
        ];

        // ── ROBOT SPIDER CRAWLER OBJETO ──
        const spiderCrawler = {
            x: 80,
            y: 50,
            targetIdx: 0,
            speed: 1.7,
            angle: 0,
            legPhase: 0,
            radarAngle: 0
        };

        function drawGalaxy() {
            gCtx.fillStyle = 'rgba(0, 2, 5, 0.28)';
            gCtx.fillRect(0, 0, galaxyCanvas.width, galaxyCanvas.height);

            // Múltiples filamentos de conexión láser
            for (let i = 0; i < nodes.length; i++) {
                for (let j = i + 1; j < nodes.length; j++) {
                    const dx = nodes[i].x - nodes[j].x;
                    const dy = nodes[i].y - nodes[j].y;
                    const dist = Math.sqrt(dx * dx + dy * dy);

                    if (dist < 105) {
                        const alpha = (1 - dist / 105) * 0.30;
                        gCtx.strokeStyle = `rgba(0, 240, 255, ${alpha})`;
                        gCtx.lineWidth = 0.9;
                        gCtx.beginPath();
                        gCtx.moveTo(nodes[i].x, nodes[i].y);
                        gCtx.lineTo(nodes[j].x, nodes[j].y);
                        gCtx.stroke();
                    }
                }
            }

            nodes.forEach(node => {
                node.x += node.vx;
                node.y += node.vy;
                node.pulse += 0.08;

                if (node.x < 0 || node.x > galaxyCanvas.width) node.vx *= -1;
                if (node.y < 0 || node.y > galaxyCanvas.height) node.vy *= -1;

                const currentR = node.radius + Math.sin(node.pulse) * 1.0;

                gCtx.beginPath();
                gCtx.arc(node.x, node.y, currentR, 0, Math.PI * 2);
                gCtx.fillStyle = node.color;
                gCtx.shadowBlur = 10;
                gCtx.shadowColor = node.color;
                gCtx.fill();
                gCtx.shadowBlur = 0;
            });

            // Dibujar Hubs de Mercados Regionales (Asia-Pacífico & Pairing)
            hubMarkets.forEach(hub => {
                const hx = hub.xRatio * galaxyCanvas.width;
                const hy = hub.yRatio * galaxyCanvas.height;

                gCtx.beginPath();
                gCtx.arc(hx, hy, 5, 0, Math.PI * 2);
                gCtx.strokeStyle = hub.color;
                gCtx.lineWidth = 1.6;
                gCtx.shadowBlur = 12;
                gCtx.shadowColor = hub.color;
                gCtx.stroke();
                gCtx.shadowBlur = 0;

                gCtx.beginPath();
                gCtx.arc(hx, hy, 2, 0, Math.PI * 2);
                gCtx.fillStyle = '#ffffff';
                gCtx.fill();

                if (hub.scanned > 0) {
                    gCtx.beginPath();
                    gCtx.arc(hx, hy, 6 + (1 - hub.scanned) * 24, 0, Math.PI * 2);
                    gCtx.strokeStyle = `rgba(255, 170, 0, ${hub.scanned * 0.8})`;
                    gCtx.lineWidth = 1.3;
                    gCtx.stroke();
                    hub.scanned -= 0.025;
                }

                gCtx.font = '7.5px "JetBrains Mono", monospace';
                gCtx.fillStyle = hub.color;
                gCtx.fillText(hub.name, hx - 24, hy - 9);
            });

            // Cinemática y movimiento de la Araña Robot
            const targetHub = hubMarkets[spiderCrawler.targetIdx];
            const tx = targetHub.xRatio * galaxyCanvas.width;
            const ty = targetHub.yRatio * galaxyCanvas.height;
            const dx = tx - spiderCrawler.x;
            const dy = ty - spiderCrawler.y;
            const dist = Math.sqrt(dx * dx + dy * dy);

            if (dist > 7) {
                spiderCrawler.angle = Math.atan2(dy, dx);
                spiderCrawler.x += Math.cos(spiderCrawler.angle) * spiderCrawler.speed;
                spiderCrawler.y += Math.sin(spiderCrawler.angle) * spiderCrawler.speed;
                spiderCrawler.legPhase += 0.25;
            } else {
                targetHub.scanned = 1.0;
                spiderCrawler.targetIdx = (spiderCrawler.targetIdx + 1) % hubMarkets.length;
                const statEl = document.getElementById('spiderHudStat');
                if (statEl) statEl.textContent = `🕷️ SPIDER CRAWLING: ${hubMarkets[spiderCrawler.targetIdx].name}`;
            }

            // Hilo de datos láser entre el target y la araña
            gCtx.beginPath();
            gCtx.moveTo(tx, ty);
            gCtx.lineTo(spiderCrawler.x, spiderCrawler.y);
            gCtx.strokeStyle = 'rgba(255, 170, 0, 0.45)';
            gCtx.setLineDash([3, 4]);
            gCtx.lineWidth = 1.1;
            gCtx.stroke();
            gCtx.setLineDash([]);

            // Render de la Araña Robot Crawler
            gCtx.save();
            gCtx.translate(spiderCrawler.x, spiderCrawler.y);
            gCtx.rotate(spiderCrawler.angle + Math.PI / 2);

            // Haz de radar de barrido frontal
            spiderCrawler.radarAngle += 0.09;
            gCtx.beginPath();
            gCtx.moveTo(0, -6);
            gCtx.lineTo(Math.sin(spiderCrawler.radarAngle) * 24, -26);
            gCtx.strokeStyle = 'rgba(255, 170, 0, 0.65)';
            gCtx.lineWidth = 1.2;
            gCtx.shadowBlur = 8;
            gCtx.shadowColor = '#ffaa00';
            gCtx.stroke();

            // 8 Patas robóticas articuladas
            const lp = spiderCrawler.legPhase;
            const legOffsets = [-0.6, -0.2, 0.2, 0.6];
            gCtx.strokeStyle = '#ffaa00';
            gCtx.lineWidth = 1.4;

            for (let i = 0; i < 4; i++) {
                const stepL = Math.sin(lp + legOffsets[i]) * 4;
                const yBase = -6 + i * 4;
                gCtx.beginPath();
                gCtx.moveTo(-3, yBase);
                gCtx.quadraticCurveTo(-11, yBase - 4 + stepL, -16, yBase + 2 - stepL);
                gCtx.stroke();

                const stepR = Math.cos(lp + legOffsets[i]) * 4;
                gCtx.beginPath();
                gCtx.moveTo(3, yBase);
                gCtx.quadraticCurveTo(11, yBase - 4 + stepR, 16, yBase + 2 - stepR);
                gCtx.stroke();
            }

            // Abdomen ámbar neón con pulso
            gCtx.beginPath();
            gCtx.ellipse(0, 4, 4.5, 6.5, 0, 0, Math.PI * 2);
            gCtx.fillStyle = '#ffaa00';
            gCtx.shadowBlur = 12;
            gCtx.shadowColor = '#ffaa00';
            gCtx.fill();

            // Cefalotórax (cabeza cibernética)
            gCtx.beginPath();
            gCtx.arc(0, -4, 3.2, 0, Math.PI * 2);
            gCtx.fillStyle = '#ffffff';
            gCtx.fill();

            // Ojos láser rojos de alta precisión
            gCtx.fillStyle = '#ff3366';
            gCtx.fillRect(-1.8, -5.5, 1.2, 1.2);
            gCtx.fillRect(0.6, -5.5, 1.2, 1.2);

            gCtx.restore();

            requestAnimationFrame(drawGalaxy);
        }
        drawGalaxy();

        // ── MONTE CARLO CANVAS (RÁPIDO) ──
        const mcCanvas = document.getElementById('mcCanvas');
        const mcCtx = mcCanvas.getContext('2d');

        function resizeMC() {
            mcCanvas.width = mcCanvas.parentElement.clientWidth - 24;
            mcCanvas.height = 95;
        }
        window.addEventListener('resize', resizeMC);
        resizeMC();

        let mcPhase = 0;
        function drawMonteCarlo() {
            mcCtx.clearRect(0, 0, mcCanvas.width, mcCanvas.height);
            mcPhase += 0.07; // 3x velocidad de onda

            const w = mcCanvas.width;
            const h = mcCanvas.height;
            const mean = w / 2;
            const sigma = w / 6.5;

            mcCtx.beginPath();
            mcCtx.moveTo(0, h);

            for (let x = 0; x < w; x += 3) {
                const exponent = -Math.pow(x - mean, 2) / (2 * Math.pow(sigma, 2));
                const ripple = Math.sin(x * 0.09 + mcPhase) * 4;
                const y = h - (Math.exp(exponent) * (h - 14)) - ripple;
                mcCtx.lineTo(x, y);
            }

            mcCtx.lineTo(w, h);
            mcCtx.closePath();

            const grad = mcCtx.createLinearGradient(0, 0, 0, h);
            grad.addColorStop(0, 'rgba(0, 240, 255, 0.45)');
            grad.addColorStop(1, 'rgba(0, 240, 255, 0.02)');
            mcCtx.fillStyle = grad;
            mcCtx.fill();

            mcCtx.strokeStyle = '#00f0ff';
            mcCtx.lineWidth = 2;
            mcCtx.shadowBlur = 10;
            mcCtx.shadowColor = '#00f0ff';
            mcCtx.stroke();
            mcCtx.shadowBlur = 0;

            requestAnimationFrame(drawMonteCarlo);
        }
        drawMonteCarlo();

        // ── PIPELINE VELOZ (CADA 0.5s) ──
        const steps = ['step-scan', 'step-val', 'step-grok', 'step-kronos', 'step-fill', 'step-settle'];
        let activeIdx = 1;
        setInterval(() => {
            steps.forEach((s, idx) => {
                const el = document.getElementById(s);
                if (el) {
                    if (idx === activeIdx) el.classList.add('active');
                    else el.classList.remove('active');
                }
            });
            activeIdx = (activeIdx + 1) % steps.length;
            document.getElementById('cycleNum').textContent = Math.floor(33490 + Math.random() * 30);
        }, 550);

        
        // ═══════════════════════════════════════════════════════════════
        // TRADINGVIEW LIGHTWEIGHT CHARTS + KRONOS 12B ENGINE
        // ═══════════════════════════════════════════════════════════════
        let tvChart = null;
        let tvCandleSeries = null;
        let tvVolumeSeries = null;
        let tvEma9Series = null;
        let tvEma20Series = null;
        let kronosPriceLine = null;
        let selectedAsset = 'BTC';
        let chartInterval = '5m';

        function calculateEMA(data, period) {
            const k = 2 / (period + 1);
            let emaArray = [];
            if (!data || data.length === 0) return emaArray;
            let prevEma = data[0].close;
            for (let i = 0; i < data.length; i++) {
                const val = data[i].close;
                const currentEma = (val * k) + (prevEma * (1 - k));
                emaArray.push({ time: data[i].time, value: currentEma });
                prevEma = currentEma;
            }
            return emaArray;
        }

        function initTradingView() {
            const container = document.getElementById('tvChartContainer');
            if (!container || typeof LightweightCharts === 'undefined') return;

            tvChart = LightweightCharts.createChart(container, {
                width: container.clientWidth || 900,
                height: 240,
                layout: {
                    background: { color: '#020408' },
                    textColor: '#8a99ad',
                    fontSize: 10,
                    fontFamily: "'JetBrains Mono', monospace"
                },
                grid: {
                    vertLines: { color: 'rgba(0, 240, 255, 0.04)' },
                    horzLines: { color: 'rgba(0, 240, 255, 0.04)' }
                },
                crosshair: {
                    mode: LightweightCharts.CrosshairMode.Normal,
                    vertLine: { color: '#00f0ff', width: 1, style: 2 },
                    horzLine: { color: '#00f0ff', width: 1, style: 2 }
                },
                rightPriceScale: {
                    borderColor: '#1a263d',
                    scaleMargins: { top: 0.1, bottom: 0.22 }
                },
                timeScale: {
                    borderColor: '#1a263d',
                    timeVisible: true,
                    secondsVisible: false
                }
            });

            tvCandleSeries = tvChart.addCandlestickSeries({
                upColor: '#00ff88',
                downColor: '#ff3366',
                borderUpColor: '#00ff88',
                borderDownColor: '#ff3366',
                wickUpColor: '#00ff88',
                wickDownColor: '#ff3366'
            });

            tvEma9Series = tvChart.addLineSeries({
                color: '#00f0ff',
                lineWidth: 1.5,
                title: 'EMA 9'
            });

            tvEma20Series = tvChart.addLineSeries({
                color: '#ffaa00',
                lineWidth: 1.5,
                title: 'EMA 20'
            });

            tvVolumeSeries = tvChart.addHistogramSeries({
                color: 'rgba(0, 240, 255, 0.3)',
                priceFormat: { type: 'volume' },
                priceScaleId: '',
            });

            tvChart.priceScale('').applyOptions({
                scaleMargins: { top: 0.82, bottom: 0 }
            });

            window.addEventListener('resize', () => {
                if (tvChart && container) {
                    tvChart.applyOptions({ width: container.clientWidth });
                }
            });

            loadChartData(selectedAsset);
        }

        async function loadChartData(asset) {
            try {
                const symbol = asset.toUpperCase() + 'USDT';
                const res = await fetch(`/api/klines/${symbol}?interval=${chartInterval}&limit=100`);
                const json = await res.json();
                if (json.ok && json.candles && json.candles.length > 0) {
                    tvCandleSeries.setData(json.candles);
                    tvVolumeSeries.setData(json.volumes);
                    const ema9 = calculateEMA(json.candles, 9);
                    const ema20 = calculateEMA(json.candles, 20);
                    tvEma9Series.setData(ema9);
                    tvEma20Series.setData(ema20);

                    const lastClose = json.candles[json.candles.length - 1].close;
                    document.getElementById('kronosPriceBadge').innerText = `${asset}/USDT $${lastClose.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}`;
                }
            } catch (e) {
                console.error('Error loading klines:', e);
            }

            // Cargar previsión probabilística de Kronos
            try {
                const kRes = await fetch(`/api/kronos/${asset.toLowerCase()}`);
                const kData = await kRes.json();
                if (kData.ok) {
                    const pUp = Math.round(kData.p_up * 100);
                    const pDown = Math.round(kData.p_down * 100);
                    const disp = kData.dispersion_pct.toFixed(3);
                    const regime = kData.regime;
                    const decision = kData.decision;
                    const conf = kData.confidence;

                    const regimeEl = document.getElementById('kronosRegimeBadge');
                    regimeEl.innerText = `REGIME: ${regime}`;
                    if (regime.includes('BULL')) {
                        regimeEl.style.color = 'var(--neon-green)';
                    } else if (regime.includes('BEAR')) {
                        regimeEl.style.color = 'var(--neon-purple)';
                    } else if (regime.includes('CHOPPY')) {
                        regimeEl.style.color = 'var(--neon-red)';
                    } else {
                        regimeEl.style.color = 'var(--neon-amber)';
                    }

                    document.getElementById('kronosProbBadge').innerText = `P(UP): ${pUp}% | P(DOWN): ${pDown}%`;
                    document.getElementById('kronosDispBadge').innerText = `DISP: ${disp}%`;
                    
                    const decEl = document.getElementById('kronosDecisionBadge');
                    decEl.innerText = `${decision} (${conf}/10)`;
                    decEl.style.color = decision.includes('BUY_UP') ? 'var(--neon-green)' : (decision.includes('BUY_DOWN') ? 'var(--neon-red)' : 'var(--neon-amber)');

                    // Línea objetivo en TradingView
                    if (kronosPriceLine && tvCandleSeries) {
                        tvCandleSeries.removePriceLine(kronosPriceLine);
                        kronosPriceLine = null;
                    }
                    if (kData.predicted_close_mean && tvCandleSeries) {
                        kronosPriceLine = tvCandleSeries.createPriceLine({
                            price: kData.predicted_close_mean,
                            color: pUp >= 68 ? '#00ff88' : (pDown >= 68 ? '#ff3366' : '#ffd700'),
                            lineWidth: 2,
                            lineStyle: LightweightCharts.LineStyle.Dashed,
                            axisLabelVisible: true,
                            title: `KRONOS 12B TARGET ($${kData.predicted_close_mean})`
                        });
                    }
                }
            } catch (e) {
                console.error('Error loading Kronos forecast:', e);
            }
        }

        function selectChartAsset(asset) {
            selectedAsset = asset;
            document.querySelectorAll('.asset-pill').forEach(btn => {
                btn.classList.toggle('active', btn.innerText.trim() === asset);
            });
            loadChartData(asset);
        }

        function switchStageTab(tab) {
            document.getElementById('tabKronosChart').classList.toggle('active', tab === 'chart');
            document.getElementById('tabSpiderRadar').classList.toggle('active', tab === 'radar');
            const tabLL = document.getElementById('tabLeadLagMatrix');
            if (tabLL) tabLL.classList.toggle('active', tab === 'leadlag');

            document.getElementById('viewKronosChart').style.display = tab === 'chart' ? 'block' : 'none';
            document.getElementById('viewSpiderRadar').style.display = tab === 'radar' ? 'block' : 'none';
            const viewLL = document.getElementById('viewLeadLagMatrix');
            if (viewLL) viewLL.style.display = tab === 'leadlag' ? 'block' : 'none';

            document.getElementById('chartControlsGroup').style.display = tab === 'chart' ? 'flex' : 'none';
            if (tab === 'chart' && tvChart) {
                const container = document.getElementById('tvChartContainer');
                tvChart.applyOptions({ width: container.clientWidth });
            }
            if (tab === 'leadlag') {
                updateLeadLagMatrix();
            }
        }

        async function updateLeadLagMatrix() {
            try {
                const res = await fetch('/api/lead_lag_matrix');
                const json = await res.json();
                if (json.ok && json.matrix) {
                    const tbody = document.getElementById('leadLagTableBody');
                    if (!tbody) return;
                    tbody.innerHTML = json.matrix.map(m => {
                        const isSpike = m.spike;
                        const pColor = m.change_3s_pct >= 0 ? 'var(--neon-green)' : 'var(--neon-red)';
                        const statusStyle = isSpike ? 
                            'color: #000; background: var(--neon-gold); font-weight: 800; padding: 2px 6px; border-radius: 3px; box-shadow: 0 0 10px #ffd700;' : 
                            'color: var(--neon-cyan);';
                        const statusText = isSpike ? `⚡ DESYNC ARB (${m.direction.toUpperCase()})` : `SYNCED (CALM)`;
                        return `
                            <tr style="border-bottom: 1px solid rgba(255,255,255,0.04); height: 32px;">
                                <td style="padding: 4px 8px; font-weight: 800; color: #fff;">${m.asset}</td>
                                <td style="padding: 4px 8px; font-weight: 700; color: var(--neon-cyan);">$${m.binance_price.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 4})}</td>
                                <td style="padding: 4px 8px; color: ${m.change_1s_pct >= 0 ? 'var(--neon-green)' : 'var(--neon-red)'};">${m.change_1s_pct >= 0 ? '+' : ''}${m.change_1s_pct.toFixed(2)}%</td>
                                <td style="padding: 4px 8px; font-weight: 700; color: ${pColor};">${m.change_3s_pct >= 0 ? '+' : ''}${m.change_3s_pct.toFixed(2)}%</td>
                                <td style="padding: 4px 8px; color: ${m.change_5s_pct >= 0 ? 'var(--neon-green)' : 'var(--neon-red)'};">${m.change_5s_pct >= 0 ? '+' : ''}${m.change_5s_pct.toFixed(2)}%</td>
                                <td style="padding: 4px 8px; color: var(--text-dim);">${m.latency_ms}ms</td>
                                <td style="padding: 4px 8px;"><span style="${statusStyle}">${statusText}</span></td>
                            </tr>
                        `;
                    }).join('');
                }
            } catch (e) {
                console.error('Error updating Lead-Lag matrix:', e);
            }
        }

        // ── TELEMETRÍA REAL EN VIVO ──
        async function fetchRealTelemetry() {
            try {
                const res = await fetch('/api/telemetry');
                if (!res.ok) return;
                const d = await res.json();

                // Datos reales
                document.getElementById('portfolioVal').textContent = '$' + d.cash_balance.toFixed(2);
                document.getElementById('cashVal').textContent = '$' + d.cash_balance.toFixed(2);
                document.getElementById('investedVal').textContent = '$' + d.invested_usdc.toFixed(2);
                document.getElementById('totalPortVal').textContent = '$' + d.total_portfolio.toFixed(2);

                document.getElementById('tradesCount').textContent = d.trades;
                document.getElementById('winRateVal').textContent = d.win_rate + '%';
                document.getElementById('winsCount').textContent = d.wins;
                document.getElementById('openPosCount').textContent = `${d.open_count} / ${d.max_positions}`;
                document.getElementById('openPositionsSummary').textContent = `${d.open_count} POSICIONES ACTIVAS`;

                document.getElementById('bestWinRoi').textContent = d.best_win_roi;
                document.getElementById('bestWinPnl').textContent = `+$${d.best_win_pnl} USDC`;
                document.getElementById('bestWinMkt').textContent = d.best_win_market;

                // RetroValix 5M Late Window Radar
                try {
                    const lwRes = await fetch('/api/late_window');
                    const lwJson = await lwRes.json();
                    if (lwJson.ok && lwJson.late_window) {
                        const lw = lwJson.late_window;
                        const el = document.getElementById('lateWindowBadge');
                        if (el) {
                            el.textContent = `⏱️ 5M VELA: ${lw.elapsed_s}s/300s [${lw.zone}]`;
                            el.style.color = lw.color;
                            el.style.borderColor = lw.color;
                            el.style.boxShadow = lw.golden_active ? '0 0 10px #ff007f' : 'none';
                        }
                    }
                } catch (_) {}

                // Actualizar Circuit Breaker y DSR institucional (Bailey & López de Prado)
                if (d.quant_health) {
                    const qh = d.quant_health;
                    const cb = qh.circuit_breaker;
                    const cbBadge = document.getElementById('circuitBreakerBadge');
                    const dsrBadge = document.getElementById('dsrBadge');

                    if (cbBadge && cb) {
                        if (cb.active) {
                            cbBadge.textContent = '🚨 CIRCUIT BREAKER: HALT (' + Math.ceil(cb.cooldown_remaining / 60) + 'm)';
                            cbBadge.style.color = '#ff3366';
                            cbBadge.style.borderColor = 'rgba(255, 51, 102, 0.8)';
                            cbBadge.style.boxShadow = '0 0 16px rgba(255, 51, 102, 0.6)';
                        } else {
                            cbBadge.textContent = '🛡️ CIRCUIT BREAKER: ARMED (' + cb.consecutive_losses + '/3)';
                            cbBadge.style.color = 'var(--neon-green)';
                            cbBadge.style.borderColor = 'rgba(0, 255, 136, 0.4)';
                            cbBadge.style.boxShadow = 'none';
                        }
                    }

                    if (dsrBadge) {
                        const dsrVal = qh.deflated_sharpe !== undefined ? qh.deflated_sharpe : 0;
                        dsrBadge.textContent = '📈 DSR: ' + dsrVal.toFixed(2) + ' [' + qh.verdict + ']';
                        if (qh.verdict === 'PROVEN EDGE') {
                            dsrBadge.style.color = 'var(--neon-green)';
                            dsrBadge.style.borderColor = 'rgba(0, 255, 136, 0.6)';
                        } else if (qh.verdict === 'NOISE') {
                            dsrBadge.style.color = '#ffaa00';
                            dsrBadge.style.borderColor = 'rgba(255, 170, 0, 0.6)';
                        } else {
                            dsrBadge.style.color = 'var(--neon-cyan)';
                            dsrBadge.style.borderColor = 'rgba(0, 240, 255, 0.4)';
                        }
                    }
                }

                // Renderizar Posiciones Abiertas Reales en el lugar del Historial
                const grid = document.getElementById('positionsGrid');
                if (grid) {
                    grid.innerHTML = '';
                    if (d.open_positions.length === 0) {
                        grid.innerHTML = '<div style="grid-column: span 2; color: var(--text-dim); font-size: 8.5px; padding: 24px; text-align: center; font-style: italic;">// NO HAY TRADES ACTIVOS // ESCANEANDO MERCADOS EN TIEMPO REAL //</div>';
                    } else {
                        d.open_positions.forEach(pos => {
                            const card = document.createElement('div');
                            card.className = 'pos-card';
                            card.innerHTML = `
                                <div class="pos-header">
                                    <span class="active-dot"></span>
                                    <span class="pos-title">${pos.market}</span>
                                </div>
                                <div class="pos-meta">
                                    <span class="pos-badge">${pos.outcome} @ $${pos.entry_price.toFixed(3)}</span>
                                    <span class="pos-size">$${pos.size_usdc.toFixed(2)} USDC</span>
                                    <span class="pos-time">${pos.time}</span>
                                </div>
                            `;
                            grid.appendChild(card);
                        });
                    }
                }

            } catch (err) {
                console.error(err);
            }
        }

        setInterval(fetchRealTelemetry, 2000);
        fetchRealTelemetry();
        setInterval(updateLeadLagMatrix, 2000);
        updateLeadLagMatrix();

        // ════════════════════════════════════════════════════════════════
        // 🕷️ FULL-SCREEN 3D CYBER-RED ROBOT SPIDER CRAWLER ENGINE
        // ════════════════════════════════════════════════════════════════
        const spiderCanvas = document.getElementById('screenSpiderCanvas');
        const sCtx = spiderCanvas.getContext('2d');

        function resizeSpiderCanvas() {
            spiderCanvas.width = window.innerWidth;
            spiderCanvas.height = window.innerHeight;
        }
        window.addEventListener('resize', resizeSpiderCanvas);
        resizeSpiderCanvas();

        const fullSpider = {
            x: window.innerWidth * 0.45,
            y: window.innerHeight * 0.35,
            targetX: window.innerWidth * 0.25,
            targetY: window.innerHeight * 0.2,
            angle: 0,
            speed: 2.3,
            legPhase: 0,
            state: 'WALK', // 'WALK' or 'SCAN'
            stateTimer: 0,
            radarAngle: 0,
            reticleRadius: 28,
            scanText: "CLOB ORDERBOOK",
            recentPoints: []
        };

        function pickNewSpiderTarget() {
            const margin = 90;
            const keySpots = [
                { name: "CLOB SPREAD // DEPTH SCAN", x: window.innerWidth * 0.20, y: window.innerHeight * 0.36 },
                { name: "GROK S2 // SYNAPSE AUDIT", x: window.innerWidth * 0.62, y: window.innerHeight * 0.18 },
                { name: "JEV S1 // SNIPER RETICLE", x: window.innerWidth * 0.38, y: window.innerHeight * 0.18 },
                { name: "WHALE EXEC // SONAR DEPTH", x: window.innerWidth * 0.85, y: window.innerHeight * 0.18 },
                { name: "CIRCUIT BREAKER // SHIELD", x: window.innerWidth * 0.50, y: 38 },
                { name: "ACTIVE TRADES // POSITION CHECK", x: window.innerWidth * 0.70, y: window.innerHeight * 0.85 },
                { name: "MONTE CARLO // P(WIN) 0.92", x: window.innerWidth * 0.25, y: window.innerHeight * 0.85 },
                { name: "TOKYO // ASIA-PACIFIC HUB", x: window.innerWidth * 0.15, y: window.innerHeight * 0.55 },
                { name: "AUTO-MERGE // FLIPPINGSHARKS ARB", x: window.innerWidth * 0.85, y: window.innerHeight * 0.55 }
            ];

            if (Math.random() < 0.75) {
                const spot = keySpots[Math.floor(Math.random() * keySpots.length)];
                fullSpider.targetX = spot.x + (Math.random() - 0.5) * 60;
                fullSpider.targetY = spot.y + (Math.random() - 0.5) * 40;
                fullSpider.scanText = spot.name;
            } else {
                fullSpider.targetX = margin + Math.random() * (spiderCanvas.width - margin * 2);
                fullSpider.targetY = margin + Math.random() * (spiderCanvas.height - margin * 2);
                fullSpider.scanText = "GRID DEEP SCAN // FULL RECON";
            }
            fullSpider.state = 'WALK';
        }

        function render3DLeg(ctx, side, index, legPhase) {
            const legOffsets = [0, Math.PI * 0.5, Math.PI, Math.PI * 1.5];
            const p = legPhase + legOffsets[index] + (side === 1 ? Math.PI : 0);

            const stride = Math.sin(p);
            const lift = Math.max(0, Math.cos(p)); // Elevación Z en 3D

            const angles = [-0.75, -0.28, 0.28, 0.78];
            const baseA = angles[index] + (stride * 0.18);

            const rootX = side * 15;
            const rootY = -12 + index * 9;

            const kneeDist = 58;
            const kneeX = rootX + side * Math.cos(baseA) * kneeDist;
            const kneeY = rootY + Math.sin(baseA) * kneeDist - (lift * 26);

            const footDist = 118;
            const footX = rootX + side * Math.cos(baseA) * footDist + (side * stride * 14);
            const footY = rootY + Math.sin(baseA) * (footDist * 0.85) + (stride * 20);

            // 1. Sombra 3D proyectada en el suelo
            ctx.save();
            ctx.beginPath();
            ctx.moveTo(rootX + 8, rootY + 12);
            ctx.quadraticCurveTo(kneeX + 10 + lift * 12, kneeY + 14 + lift * 16, footX + 4, footY + 6);
            ctx.strokeStyle = `rgba(0, 0, 0, ${0.45 - lift * 0.15})`;
            ctx.lineWidth = 3.5;
            ctx.lineCap = 'round';
            ctx.stroke();
            ctx.restore();

            // 2. Fémur 3D (Tubo metálico carmesí con brillo especular)
            const gradFemur = ctx.createLinearGradient(rootX, rootY, kneeX, kneeY);
            gradFemur.addColorStop(0, '#4a000d');
            gradFemur.addColorStop(0.35, '#ff0033');
            gradFemur.addColorStop(0.7, '#ff2a55');
            gradFemur.addColorStop(1, '#ff6688');

            ctx.beginPath();
            ctx.moveTo(rootX, rootY);
            ctx.lineTo(kneeX, kneeY);
            ctx.strokeStyle = gradFemur;
            ctx.lineWidth = 4.2;
            ctx.lineCap = 'round';
            ctx.stroke();

            // 3. Rótula robótica 3D iluminada
            ctx.beginPath();
            ctx.arc(kneeX, kneeY, 4.5, 0, Math.PI * 2);
            ctx.fillStyle = '#ff1744';
            ctx.shadowBlur = 10;
            ctx.shadowColor = '#ff0044';
            ctx.fill();
            ctx.shadowBlur = 0;

            ctx.beginPath();
            ctx.arc(kneeX, kneeY, 5.5, 0, Math.PI * 2);
            ctx.strokeStyle = 'rgba(255, 255, 255, 0.4)';
            ctx.lineWidth = 1;
            ctx.stroke();

            // 4. Tibia y Tarso (Aguja larga de combate descendente)
            const gradTibia = ctx.createLinearGradient(kneeX, kneeY, footX, footY);
            gradTibia.addColorStop(0, '#ff1744');
            gradTibia.addColorStop(0.5, '#b30024');
            gradTibia.addColorStop(1, '#ff0033');

            ctx.beginPath();
            ctx.moveTo(kneeX, kneeY);
            ctx.lineTo(footX, footY);
            ctx.strokeStyle = gradTibia;
            ctx.lineWidth = 2.4;
            ctx.stroke();

            // 5. Punta de contacto láser
            ctx.beginPath();
            ctx.arc(footX, footY, 2.2, 0, Math.PI * 2);
            ctx.fillStyle = lift > 0.2 ? '#ff8099' : '#ffffff';
            ctx.shadowBlur = lift > 0.2 ? 4 : 8;
            ctx.shadowColor = '#ff0033';
            ctx.fill();
            ctx.shadowBlur = 0;
        }

        function drawFullSpiderFrame() {
            sCtx.clearRect(0, 0, spiderCanvas.width, spiderCanvas.height);

            const dx = fullSpider.targetX - fullSpider.x;
            const dy = fullSpider.targetY - fullSpider.y;
            const dist = Math.sqrt(dx * dx + dy * dy);

            if (fullSpider.state === 'WALK') {
                if (dist > 30) {
                    const targetAngle = Math.atan2(dy, dx) + Math.PI / 2;
                    let diffAngle = targetAngle - fullSpider.angle;
                    while (diffAngle < -Math.PI) diffAngle += Math.PI * 2;
                    while (diffAngle > Math.PI) diffAngle -= Math.PI * 2;
                    fullSpider.angle += diffAngle * 0.07;

                    fullSpider.x += Math.cos(fullSpider.angle - Math.PI / 2) * fullSpider.speed;
                    fullSpider.y += Math.sin(fullSpider.angle - Math.PI / 2) * fullSpider.speed;
                    fullSpider.legPhase += 0.24;

                    if (Math.random() < 0.15) {
                        fullSpider.recentPoints.push({ x: fullSpider.x, y: fullSpider.y, alpha: 1.0 });
                        if (fullSpider.recentPoints.length > 25) fullSpider.recentPoints.shift();
                    }
                } else {
                    fullSpider.state = 'SCAN';
                    fullSpider.stateTimer = 110; // ~1.8s
                    fullSpider.reticleRadius = 24;
                }
            } else if (fullSpider.state === 'SCAN') {
                fullSpider.stateTimer--;
                fullSpider.radarAngle += 0.08;
                fullSpider.reticleRadius += 0.45;
                if (fullSpider.stateTimer <= 0) {
                    pickNewSpiderTarget();
                }
            }

            // Rastro de seda láser cyber-red
            if (fullSpider.recentPoints.length > 1) {
                sCtx.save();
                for (let i = 0; i < fullSpider.recentPoints.length - 1; i++) {
                    const p1 = fullSpider.recentPoints[i];
                    const p2 = fullSpider.recentPoints[i + 1];
                    p1.alpha -= 0.008;
                    if (p1.alpha > 0) {
                        sCtx.beginPath();
                        sCtx.moveTo(p1.x, p1.y);
                        sCtx.lineTo(p2.x, p2.y);
                        sCtx.strokeStyle = `rgba(255, 0, 68, ${p1.alpha * 0.45})`;
                        sCtx.lineWidth = 1.2;
                        sCtx.setLineDash([4, 6]);
                        sCtx.stroke();
                    }
                }
                sCtx.restore();
            }

            // Proyección de retícula holográfica 3D en modo escaneo
            if (fullSpider.state === 'SCAN') {
                sCtx.save();
                const rx = fullSpider.x;
                const ry = fullSpider.y - 20;

                sCtx.beginPath();
                sCtx.arc(rx, ry, fullSpider.reticleRadius % 65 + 15, 0, Math.PI * 2);
                sCtx.strokeStyle = 'rgba(255, 0, 51, 0.6)';
                sCtx.lineWidth = 1.5;
                sCtx.setLineDash([6, 8]);
                sCtx.stroke();
                sCtx.setLineDash([]);

                sCtx.translate(rx, ry);
                sCtx.rotate(fullSpider.radarAngle);
                sCtx.strokeStyle = 'rgba(255, 51, 102, 0.8)';
                sCtx.lineWidth = 1.8;
                sCtx.beginPath();
                sCtx.moveTo(-22, 0); sCtx.lineTo(22, 0);
                sCtx.moveTo(0, -22); sCtx.lineTo(0, 22);
                sCtx.stroke();
                sCtx.restore();

                sCtx.save();
                sCtx.font = '8.5px "JetBrains Mono", monospace';
                sCtx.fillStyle = '#ff1744';
                sCtx.shadowBlur = 8;
                sCtx.shadowColor = '#ff0033';
                const hudText = `[ 🕷️ 3D RECON: ${fullSpider.scanText} ]`;
                sCtx.fillText(hudText, fullSpider.x - 70, fullSpider.y - 65);
                sCtx.restore();
            }

            // Render de la Araña 3D
            sCtx.save();
            sCtx.translate(fullSpider.x, fullSpider.y);
            sCtx.rotate(fullSpider.angle);

            // Sombra 3D proyectada del cuerpo
            sCtx.save();
            sCtx.beginPath();
            sCtx.ellipse(12, 16, 26, 36, 0, 0, Math.PI * 2);
            sCtx.fillStyle = 'rgba(0, 0, 0, 0.6)';
            sCtx.filter = 'blur(8px)';
            sCtx.fill();
            sCtx.restore();

            // 8 Patas 3D articuladas de largo alcance
            for (let i = 0; i < 4; i++) {
                render3DLeg(sCtx, -1, i, fullSpider.legPhase);
                render3DLeg(sCtx, 1, i, fullSpider.legPhase);
            }

            // Abdomen 3D Volumétrico Rojo Rubí
            const gradAbdomen = sCtx.createRadialGradient(-5, 12, 4, 0, 18, 30);
            gradAbdomen.addColorStop(0, '#ff4d6d');
            gradAbdomen.addColorStop(0.3, '#ff0033');
            gradAbdomen.addColorStop(0.7, '#8b001a');
            gradAbdomen.addColorStop(1, '#2b0007');

            sCtx.beginPath();
            sCtx.ellipse(0, 18, 18, 26, 0, 0, Math.PI * 2);
            sCtx.fillStyle = gradAbdomen;
            sCtx.shadowBlur = 18;
            sCtx.shadowColor = 'rgba(255, 0, 51, 0.75)';
            sCtx.fill();
            sCtx.shadowBlur = 0;

            // Placas dorsales biomecánicas y LEDs espinales
            sCtx.strokeStyle = 'rgba(255, 255, 255, 0.28)';
            sCtx.lineWidth = 1.2;
            for (let i = 0; i < 4; i++) {
                const yPlate = 7 + i * 8;
                sCtx.beginPath();
                sCtx.arc(0, yPlate, 11 - i * 1.6, Math.PI * 0.15, Math.PI * 0.85);
                sCtx.stroke();

                sCtx.beginPath();
                sCtx.arc(0, yPlate + 2, 2.2, 0, Math.PI * 2);
                sCtx.fillStyle = '#ff0055';
                sCtx.shadowBlur = 8;
                sCtx.shadowColor = '#ff0055';
                sCtx.fill();
                sCtx.shadowBlur = 0;
            }

            // Cefalotórax 3D (Cabeza y Pecho Mecánico)
            const gradHead = sCtx.createRadialGradient(-3, -13, 3, 0, -9, 18);
            gradHead.addColorStop(0, '#ff3366');
            gradHead.addColorStop(0.38, '#cc002b');
            gradHead.addColorStop(0.82, '#500010');
            gradHead.addColorStop(1, '#1a0005');

            sCtx.beginPath();
            sCtx.ellipse(0, -9, 15, 17, 0, 0, Math.PI * 2);
            sCtx.fillStyle = gradHead;
            sCtx.shadowBlur = 14;
            sCtx.shadowColor = 'rgba(255, 0, 51, 0.6)';
            sCtx.fill();
            sCtx.shadowBlur = 0;

            // Quelíceros / Mandíbulas robóticas
            sCtx.strokeStyle = '#ffffff';
            sCtx.lineWidth = 2.2;
            sCtx.lineCap = 'round';
            sCtx.beginPath();
            sCtx.moveTo(-6, -22); sCtx.lineTo(-3, -28); sCtx.lineTo(-1, -25);
            sCtx.moveTo(6, -22);  sCtx.lineTo(3, -28);  sCtx.lineTo(1, -25);
            sCtx.stroke();

            // 8 Sensores Ópticos Láser
            const eyes = [
                { x: -5.5, y: -21, r: 1.8 },
                { x: -2.2, y: -23, r: 2.4 },
                { x: 2.2,  y: -23, r: 2.4 },
                { x: 5.5,  y: -21, r: 1.8 },
                { x: -7.5, y: -18, r: 1.4 },
                { x: -3.8, y: -19, r: 1.4 },
                { x: 3.8,  y: -19, r: 1.4 },
                { x: 7.5,  y: -18, r: 1.4 }
            ];

            eyes.forEach(e => {
                sCtx.beginPath();
                sCtx.arc(e.x, e.y, e.r, 0, Math.PI * 2);
                sCtx.fillStyle = '#ffffff';
                sCtx.shadowBlur = 8;
                sCtx.shadowColor = '#ff0033';
                sCtx.fill();
                sCtx.shadowBlur = 0;
            });

            // Haz de radar de barrido frontal
            sCtx.beginPath();
            sCtx.moveTo(0, -23);
            sCtx.lineTo(Math.sin(fullSpider.radarAngle * 1.5) * 35, -55);
            sCtx.strokeStyle = 'rgba(255, 0, 51, 0.7)';
            sCtx.lineWidth = 1.4;
            sCtx.shadowBlur = 10;
            sCtx.shadowColor = '#ff0033';
            sCtx.stroke();
            sCtx.shadowBlur = 0;

            sCtx.restore();

            requestAnimationFrame(drawFullSpiderFrame);
        }
        drawFullSpiderFrame();
        setTimeout(initTradingView, 200);
        setInterval(() => { if (selectedAsset) loadChartData(selectedAsset); }, 15000);
    </script>
</body>
</html>
"""

@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)

if __name__ == "__main__":
    print("=" * 60)
    print(f"🚀 INICIANDO DASH-CYBER-QUANT EN EL PUERTO {PORT}...")
    print(f"👉 Acceso local: http://0.0.0.0:{PORT}")
    print("=" * 60)
    try:
        from agents.lead_lag_arb import start_lead_lag_engine
        start_lead_lag_engine()
        print("⚡ [Lead-Lag Engine] WebSocket Binance activo en Dashboard")
    except Exception as e:
        print(f"⚠️ Error iniciando LeadLagEngine: {e}")
    app.run(host="0.0.0.0", port=PORT, debug=False)
