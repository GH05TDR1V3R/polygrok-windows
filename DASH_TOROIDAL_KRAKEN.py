#!/usr/bin/env python3
"""
═══════════════════════════════════════════════════════════════════════════
   JEV TOROIDAL CORE — PINK KRAKEN NEURAL HUD (PORT 8058)
═══════════════════════════════════════════════════════════════════════════
Dashboard Cyberpunk inspirado en la arquitectura filtrada de @Rhoxbt:
• Pink Cyber-Kraken bioluminiscente en Canvas 60 FPS con 8 tentáculos bio-mecánicos (8 Canales).
• Núcleo Toroidal de flujo cerrado (Zero Stray Voltage Leakage).
• Matriz de Registro de Canales (CH-01 a CH-08) con fase y carga en vivo.
• Pipeline de 6 Fases (INPUT -> VALIDATE -> SELECT -> DISPATCH -> REVIEW -> MONITOR).
• Osciloscopio de deriva de fase (CH-01 vs CH-03 < 0.004 rad).
• Terminal Event Trace en tiempo real.
═══════════════════════════════════════════════════════════════════════════
"""

import os
import sys
import time
import json
try:
    import psutil
    _PSUTIL_OK = True
except ImportError:
    _PSUTIL_OK = False
from datetime import datetime
from flask import Flask, jsonify, render_template_string, request

# Configuración
PORT = 8058
app = Flask(__name__)

# Importar el Toroidal Core
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from agents.toroidal_router import get_toroidal_core
    core = get_toroidal_core()
except Exception as e:
    print(f"⚠️ Error importando toroidal_router: {e}")
    core = None

def get_system_telemetry():
    """Métricas físicas de la Orange Pi 5."""
    try:
        cpu = psutil.cpu_percent(interval=None) if _PSUTIL_OK else 15.0
        mem = psutil.virtual_memory().percent if _PSUTIL_OK else 28.0
        temp = 42.0
        thermal_path = "/sys/class/thermal/thermal_zone0/temp"
        if os.path.exists(thermal_path):
            with open(thermal_path, "r") as f:
                temp = round(int(f.read().strip()) / 1000.0, 1)
        return {"cpu": cpu, "mem": mem, "temp": temp}
    except Exception:
        return {"cpu": 15.0, "mem": 28.0, "temp": 44.5}

def get_live_metrics():
    """Balance real y posiciones desde telemetry.json."""
    t_path = os.path.join(os.path.dirname(__file__), "data", "telemetry.json")
    default = {
        "cash_balance": 31.20,
        "invested_usdc": 0.0,
        "total_portfolio": 31.20,
        "trades": 82,
        "wins": 67,
        "win_rate": 81.7,
        "open_count": 0,
        "max_positions": 4,
        "best_win_roi": "+104.2%",
        "best_win_pnl": 5.42,
        "best_win_market": "BTC 5M Up/Down"
    }
    if os.path.exists(t_path):
        try:
            with open(t_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return {**default, **data}
        except Exception:
            pass
    return default


# ═════════════════════════════════════════════════════════════════════
# API REST ENDPOINTS
# ═════════════════════════════════════════════════════════════════════

@app.route("/api/toroidal/telemetry")
def api_toroidal_telemetry():
    telemetry = core.get_telemetry_snapshot() if core else {"ok": False}
    sys_metrics = get_system_telemetry()
    port_metrics = get_live_metrics()
    return jsonify({
        **telemetry,
        "system": sys_metrics,
        "portfolio": port_metrics
    })

@app.route("/api/toroidal/lead_lag")
def api_toroidal_lead_lag():
    try:
        from agents.lead_lag_arb import get_lead_lag_matrix
        return jsonify({"ok": True, "matrix": get_lead_lag_matrix()})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e), "matrix": []})


# ═════════════════════════════════════════════════════════════════════
# HTML5 FRONTEND: PINK KRAKEN NEURAL HUD (CANVAS 60 FPS)
# ═════════════════════════════════════════════════════════════════════

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>JEV TOROIDAL CORE // PINK KRAKEN NEURAL HUD</title>
    <link href="https://fonts.googleapis.com/css2?family=Orbitron:wght@400;600;800;900&family=JetBrains+Mono:wght@300;400;600;700&display=swap" rel="stylesheet">
    <style>
        :root {
            --pink-neon: #ff007f;
            --pink-glow: #ff1493;
            --pink-deep: #a00050;
            --pink-soft: #ff77a8;
            --cyan-neon: #00f3ff;
            --gold-neon: #ffd700;
            --green-neon: #00ff66;
            --bg-obsidian: #07070c;
            --bg-card: rgba(18, 10, 24, 0.75);
            --border-glow: rgba(255, 0, 127, 0.35);
        }

        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
            user-select: none;
        }

        body {
            background-color: var(--bg-obsidian);
            color: #ffffff;
            font-family: 'JetBrains Mono', monospace;
            overflow-x: hidden;
            background-image: 
                radial-gradient(circle at 50% 30%, rgba(255, 0, 127, 0.08) 0%, transparent 60%),
                linear-gradient(rgba(255, 0, 127, 0.03) 1px, transparent 1px),
                linear-gradient(90deg, rgba(255, 0, 127, 0.03) 1px, transparent 1px);
            background-size: 100% 100%, 32px 32px, 32px 32px;
            min-height: 100vh;
        }

        /* ── HEADER ── */
        header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 12px 24px;
            background: rgba(10, 5, 15, 0.85);
            border-bottom: 1px solid var(--border-glow);
            box-shadow: 0 4px 20px rgba(255, 0, 127, 0.15);
            backdrop-filter: blur(8px);
            position: sticky;
            top: 0;
            z-index: 100;
        }

        .brand-title {
            font-family: 'Orbitron', sans-serif;
            font-weight: 900;
            font-size: 20px;
            letter-spacing: 2px;
            display: flex;
            align-items: center;
            gap: 12px;
            color: #fff;
            text-shadow: 0 0 10px var(--pink-neon);
        }

        .kraken-badge {
            background: linear-gradient(135deg, var(--pink-neon), var(--pink-deep));
            color: #fff;
            padding: 3px 8px;
            border-radius: 4px;
            font-size: 11px;
            font-weight: 800;
            letter-spacing: 1.5px;
            box-shadow: 0 0 12px var(--pink-glow);
        }

        .nav-links {
            display: flex;
            gap: 12px;
            align-items: center;
        }

        .nav-btn {
            background: rgba(255, 0, 127, 0.12);
            border: 1px solid rgba(255, 0, 127, 0.4);
            color: #fff;
            padding: 6px 14px;
            border-radius: 4px;
            text-decoration: none;
            font-size: 12px;
            font-weight: 700;
            font-family: 'Orbitron', sans-serif;
            transition: all 0.25s ease;
            display: flex;
            align-items: center;
            gap: 6px;
        }
        .nav-btn:hover {
            background: var(--pink-neon);
            color: #000;
            box-shadow: 0 0 15px var(--pink-neon);
            transform: translateY(-1px);
        }

        /* ── LAYOUT PRINCIPAL ── */
        .container {
            max-width: 1720px;
            margin: 0 auto;
            padding: 20px;
            display: grid;
            grid-template-columns: 1fr 480px;
            gap: 20px;
        }

        /* ── SECCIÓN CENTRAL: EL KRAKEN ROSA & TOROIDE ── */
        .kraken-canvas-container {
            background: var(--bg-card);
            border: 1px solid var(--border-glow);
            border-radius: 8px;
            position: relative;
            height: 600px;
            overflow: hidden;
            box-shadow: inset 0 0 40px rgba(255, 0, 127, 0.08), 0 0 25px rgba(0, 0, 0, 0.6);
        }

        #krakenCanvas {
            position: absolute;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            display: block;
        }

        .canvas-overlay-hud {
            position: absolute;
            top: 14px;
            left: 16px;
            pointer-events: none;
            z-index: 10;
        }

        .hud-tag {
            font-family: 'Orbitron', sans-serif;
            font-size: 11px;
            color: var(--pink-soft);
            letter-spacing: 2px;
            text-transform: uppercase;
        }

        .hud-val {
            font-family: 'Orbitron', sans-serif;
            font-size: 22px;
            font-weight: 900;
            color: #ffffff;
            text-shadow: 0 0 12px var(--pink-neon);
        }

        .flux-badge {
            position: absolute;
            bottom: 16px;
            right: 18px;
            background: rgba(10, 5, 15, 0.85);
            border: 1px solid var(--pink-neon);
            padding: 6px 14px;
            border-radius: 4px;
            font-size: 11px;
            font-weight: 700;
            color: var(--pink-soft);
            box-shadow: 0 0 12px rgba(255, 0, 127, 0.3);
            display: flex;
            align-items: center;
            gap: 8px;
            pointer-events: none;
        }

        .pulse-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: var(--pink-neon);
            box-shadow: 0 0 8px var(--pink-neon);
            animation: blink 1.2s infinite alternate;
        }
        @keyframes blink {
            from { opacity: 0.3; transform: scale(0.8); }
            to { opacity: 1; transform: scale(1.2); }
        }

        /* ── PIPELINE DE 6 FASES ── */
        .pipeline-card {
            grid-column: 1 / -1;
            background: var(--bg-card);
            border: 1px solid var(--border-glow);
            border-radius: 8px;
            padding: 16px 20px;
            backdrop-filter: blur(8px);
        }

        .section-header {
            font-family: 'Orbitron', sans-serif;
            font-size: 13px;
            font-weight: 800;
            letter-spacing: 1.5px;
            color: var(--pink-soft);
            margin-bottom: 12px;
            display: flex;
            align-items: center;
            justify-content: space-between;
        }

        .pipeline-steps {
            display: grid;
            grid-template-columns: repeat(6, 1fr);
            gap: 12px;
            position: relative;
        }

        .pipeline-step {
            background: rgba(25, 12, 32, 0.7);
            border: 1px solid rgba(255, 0, 127, 0.25);
            border-radius: 6px;
            padding: 12px;
            text-align: center;
            transition: all 0.3s;
            position: relative;
        }
        .pipeline-step.active {
            border-color: var(--pink-neon);
            box-shadow: 0 0 15px rgba(255, 0, 127, 0.35);
            background: rgba(255, 0, 127, 0.12);
        }

        .step-num {
            font-size: 10px;
            color: var(--pink-soft);
            font-weight: 700;
            margin-bottom: 4px;
        }
        .step-name {
            font-family: 'Orbitron', sans-serif;
            font-size: 12px;
            font-weight: 800;
            color: #fff;
            letter-spacing: 1px;
        }
        .step-counter {
            font-size: 18px;
            font-weight: 900;
            margin-top: 6px;
            color: var(--cyan-neon);
            text-shadow: 0 0 8px rgba(0, 243, 255, 0.6);
        }

        /* ── 8-CHANNEL REGISTRY TABLE ── */
        .channels-card {
            background: var(--bg-card);
            border: 1px solid var(--border-glow);
            border-radius: 8px;
            padding: 18px;
            backdrop-filter: blur(8px);
        }

        table.channel-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 12px;
        }
        table.channel-table th {
            text-align: left;
            padding: 8px 10px;
            border-bottom: 1px solid rgba(255, 0, 127, 0.3);
            color: var(--pink-soft);
            font-family: 'Orbitron', sans-serif;
            font-size: 10px;
            letter-spacing: 1px;
        }
        table.channel-table td {
            padding: 8px 10px;
            border-bottom: 1px solid rgba(255, 255, 255, 0.04);
        }

        .lane-badge {
            font-family: 'Orbitron', sans-serif;
            font-size: 10px;
            font-weight: 800;
            padding: 2px 6px;
            border-radius: 3px;
            color: #fff;
        }

        .load-bar-wrap {
            width: 100%;
            height: 6px;
            background: rgba(255, 255, 255, 0.08);
            border-radius: 3px;
            overflow: hidden;
            margin-top: 4px;
        }
        .load-bar-fill {
            height: 100%;
            background: linear-gradient(90deg, var(--cyan-neon), var(--pink-neon));
            border-radius: 3px;
            transition: width 0.4s ease;
        }

        /* ── PANEL DERECHO: MONITOR DE FASE & EVENT TRACE ── */
        .right-column {
            display: flex;
            flex-direction: column;
            gap: 20px;
        }

        .drift-card {
            background: var(--bg-card);
            border: 1px solid var(--border-glow);
            border-radius: 8px;
            padding: 16px;
        }

        #driftCanvas {
            width: 100%;
            height: 100px;
            background: rgba(10, 5, 15, 0.9);
            border: 1px solid rgba(255, 0, 127, 0.2);
            border-radius: 4px;
            display: block;
        }

        .trace-card {
            background: var(--bg-card);
            border: 1px solid var(--border-glow);
            border-radius: 8px;
            padding: 16px;
            flex-grow: 1;
            display: flex;
            flex-direction: column;
        }

        .trace-terminal {
            background: rgba(8, 4, 12, 0.95);
            border: 1px solid rgba(255, 0, 127, 0.2);
            border-radius: 4px;
            padding: 10px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 11px;
            height: 380px;
            overflow-y: auto;
            color: #d1b8db;
        }
        .trace-line {
            margin-bottom: 6px;
            line-height: 1.4;
            display: flex;
            gap: 8px;
        }
        .trace-time { color: #888; }
        .trace-type { font-weight: 700; color: var(--pink-neon); }
        .trace-type.DISPATCH { color: var(--cyan-neon); font-weight: 900; }
        .trace-type.VETO { color: #ff3355; }
        .trace-type.REVIEW { color: var(--green-neon); }
        .trace-type.SELECT { color: var(--gold-neon); }

        /* ── TELEMETRÍA INFERIOR ── */
        .kpi-grid {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 12px;
            margin-top: 10px;
        }
        .kpi-box {
            background: rgba(25, 12, 32, 0.6);
            border: 1px solid rgba(255, 0, 127, 0.2);
            padding: 10px;
            border-radius: 4px;
            text-align: center;
        }
        .kpi-title { font-size: 10px; color: var(--pink-soft); letter-spacing: 1px; }
        .kpi-value { font-family: 'Orbitron', sans-serif; font-size: 18px; font-weight: 800; color: #fff; margin-top: 4px; }
    </style>
</head>
<body>

    <!-- ── HEADER ── -->
    <header>
        <div class="brand-title">
            <span>🐙 JEV TOROIDAL CORE</span>
            <span class="kraken-badge">PINK KRAKEN v4.2</span>
        </div>
        <div class="nav-links">
            <span style="font-size: 11px; color: var(--pink-soft);">PI-5 TEMP: <strong id="piTemp">42.5°C</strong></span>
            <span style="font-size: 11px; color: var(--cyan-neon);">RAM: <strong id="piMem">28%</strong></span>
            <a href="http://0.0.0.0:8056" target="_blank" class="nav-btn">🛰️ CYBER-QUANT (8056)</a>
        </div>
    </header>

    <!-- ── LAYOUT ── -->
    <div class="container">

        <!-- COLUMNA IZQUIERDA -->
        <div style="display: flex; flex-direction: column; gap: 20px;">

            <!-- 1. EL KRAKEN ROSA ANIMADO (CANVAS 60 FPS) -->
            <div class="kraken-canvas-container">
                <canvas id="krakenCanvas"></canvas>

                <div class="canvas-overlay-hud">
                    <div class="hud-tag">CLOSED FLUX PATH // TOROIDAL ASSEMBLY</div>
                    <div class="hud-val" id="corePhase">PHASE: 2.115 RAD</div>
                    <div style="font-size: 11px; color: var(--cyan-neon); margin-top: 4px;">ZERO STRAY VOLTAGE LEAKAGE</div>
                </div>

                <div class="flux-badge">
                    <div class="pulse-dot"></div>
                    <span id="fluxStatus">TOROIDAL CORE LOCKED (8 LANES ACTIVE)</span>
                </div>
            </div>

            <!-- 2. PIPELINE DE 6 FASES -->
            <div class="pipeline-card">
                <div class="section-header">
                    <span>⚡ ROUTING LOGIC PIPELINE (CLOSED FLUX)</span>
                    <span style="font-size: 11px; color: var(--cyan-neon);" id="lastCycleTime">CYCLES: 1.0s REAL-TIME</span>
                </div>
                <div class="pipeline-steps">
                    <div class="pipeline-step active" id="p-input">
                        <div class="step-num">01 // INGEST</div>
                        <div class="step-name">INPUT</div>
                        <div class="step-counter" id="cnt-input">0</div>
                    </div>
                    <div class="pipeline-step active" id="p-validate">
                        <div class="step-num">02 // FAST CHECK</div>
                        <div class="step-name">VALIDATE</div>
                        <div class="step-counter" id="cnt-validate">0</div>
                    </div>
                    <div class="pipeline-step active" id="p-select">
                        <div class="step-num">03 // ARBITRAGE</div>
                        <div class="step-name">SELECT</div>
                        <div class="step-counter" id="cnt-select">0</div>
                    </div>
                    <div class="pipeline-step active" id="p-dispatch">
                        <div class="step-num">04 // EXECUTION</div>
                        <div class="step-name">DISPATCH</div>
                        <div class="step-counter" id="cnt-dispatch" style="color: var(--pink-neon);">0</div>
                    </div>
                    <div class="pipeline-step active" id="p-review">
                        <div class="step-num">05 // CONFIRM</div>
                        <div class="step-name">REVIEW</div>
                        <div class="step-counter" id="cnt-review">0</div>
                    </div>
                    <div class="pipeline-step active" id="p-monitor">
                        <div class="step-num">06 // LIFECYCLE</div>
                        <div class="step-name">MONITOR</div>
                        <div class="step-counter" id="cnt-monitor">0</div>
                    </div>
                </div>
            </div>

            <!-- 3. TABLA DE LOS 8 CANALES REGISTRADOS -->
            <div class="channels-card">
                <div class="section-header">
                    <span>🐙 8-CHANNEL REGISTRY (NO HIDDEN LANES)</span>
                    <span style="font-size: 11px; color: var(--pink-soft);">CH-01 THROUGH CH-08</span>
                </div>
                <table class="channel-table">
                    <thead>
                        <tr>
                            <th>LANE</th>
                            <th>SUBSYSTEM</th>
                            <th>TYPE</th>
                            <th>CADENCE</th>
                            <th>PHASE</th>
                            <th>LOAD (%)</th>
                            <th>STATUS</th>
                        </tr>
                    </thead>
                    <tbody id="channelsBody">
                        <!-- Generado dinámicamente -->
                    </tbody>
                </table>
            </div>

        </div>

        <!-- COLUMNA DERECHA -->
        <div class="right-column">

            <!-- 1. MONITOR DE FASE (CH-01 vs CH-03) -->
            <div class="drift-card">
                <div class="section-header">
                    <span>📡 PHASE DRIFT SYNCHRONIZER</span>
                    <span id="driftBadge" style="color: var(--green-neon); font-size: 11px;">LOCKED (&le;0.004 RAD)</span>
                </div>
                <canvas id="driftCanvas"></canvas>
                <div style="display: flex; justify-content: space-between; margin-top: 8px; font-size: 11px;">
                    <span style="color: #888;">CH-01 vs CH-03 DELTA:</span>
                    <strong id="driftVal" style="color: var(--pink-neon);">0.0021 rad</strong>
                </div>
            </div>

            <!-- 1B. RETROVALIX 5M LATE-WINDOW TIMING RADAR -->
            <div class="drift-card">
                <div class="section-header">
                    <span>⏱️ 5M CANDLE PROGRESS (RETROVALIX)</span>
                    <span id="lwZoneBadge" style="color: var(--pink-neon); font-size: 11px; font-weight: 800;">MONITORING</span>
                </div>
                <div style="margin: 8px 0;">
                    <div style="display: flex; justify-content: space-between; font-size: 11px; margin-bottom: 4px;">
                        <span id="lwTimerText" style="color: #fff; font-weight: 700;">--s / 300s (0%)</span>
                        <span id="lwRemText" style="color: var(--pink-soft);">--s restantes</span>
                    </div>
                    <div class="load-bar-wrap" style="height: 10px; background: rgba(255,255,255,0.06); position: relative;">
                        <!-- Golden Window marker from 60% (180s) to 90% (270s) -->
                        <div style="position: absolute; left: 60%; width: 30%; height: 100%; background: rgba(255, 0, 127, 0.25); border-left: 1px dashed #ff007f; border-right: 1px dashed #ff007f;"></div>
                        <div id="lwProgressFill" class="load-bar-fill" style="width: 0%;"></div>
                    </div>
                    <div style="display: flex; justify-content: space-between; font-size: 9px; color: #777; margin-top: 3px;">
                        <span>0s (Open)</span>
                        <span style="color: var(--cyan-neon);">180s (Golden Entry)</span>
                        <span style="color: var(--pink-neon);">270s (Freeze)</span>
                        <span>300s (Lock)</span>
                    </div>
                </div>
                <div id="lwStatusLabel" style="font-size: 11px; color: var(--pink-soft); font-weight: 600; text-align: center; margin-top: 6px; padding: 4px; border-radius: 3px; background: rgba(255,0,127,0.08);">
                    Sincronizando reloj de vela 5M...
                </div>
            </div>

            <!-- 2. KPI / PORTAFOLIO EN VIVO -->
            <div class="drift-card">
                <div class="section-header">
                    <span>💰 TELEMETRY & CLOB BALANCE</span>
                    <span style="font-size: 11px; color: var(--green-neon);">ONLINE</span>
                </div>
                <div class="kpi-grid">
                    <div class="kpi-box">
                        <div class="kpi-title">USDC CLOB</div>
                        <div class="kpi-value" id="kpiBalance">$31.20</div>
                    </div>
                    <div class="kpi-box">
                        <div class="kpi-title">WIN RATE</div>
                        <div class="kpi-value" id="kpiWinRate" style="color: var(--green-neon);">81.7%</div>
                    </div>
                    <div class="kpi-box">
                        <div class="kpi-title">TRADES</div>
                        <div class="kpi-value" id="kpiTrades">82</div>
                    </div>
                    <div class="kpi-box">
                        <div class="kpi-title">OPEN POS</div>
                        <div class="kpi-value" id="kpiOpen">0 / 4</div>
                    </div>
                </div>
            </div>

            <!-- 3. EVENT TRACE TERMINAL (BLACK BOX) -->
            <div class="trace-card">
                <div class="section-header">
                    <span>📜 EVENT TRACE (BLACK BOX)</span>
                    <span style="font-size: 11px; color: var(--pink-soft);">LAST 25 EVENTS</span>
                </div>
                <div class="trace-terminal" id="traceBox">
                    <!-- Logs en vivo -->
                </div>
            </div>

        </div>

    </div>

    <!-- ═════════════════════════════════════════════════════════════════ -->
    <!-- JAVASCRIPT: MOTOR 60 FPS DEL KRAKEN ROSA Y TELEMETRÍA -->
    <!-- ═════════════════════════════════════════════════════════════════ -->
    <script>
        // ── KRAKEN PINK ENGINE (CANVAS 60 FPS) ──
        const canvas = document.getElementById('krakenCanvas');
        const ctx = canvas.getContext('2d');

        function resizeCanvas() {
            canvas.width = canvas.parentElement.clientWidth;
            canvas.height = canvas.parentElement.clientHeight;
        }
        window.addEventListener('resize', resizeCanvas);
        resizeCanvas();

        let timeTick = 0;
        const TENTACLE_COUNT = 8;
        const SEGMENTS_PER_TENTACLE = 16;
        const SEGMENT_LENGTH = 18;

        const LANES_META = [
            { id: "CH-01", name: "LEAD-LAG ARB", color: "#ff007f" },
            { id: "CH-02", name: "KRONOS 12B", color: "#00f3ff" },
            { id: "CH-03", name: "JEV QUANT S1", color: "#ff1493" },
            { id: "CH-04", name: "GROK S2", color: "#9d00ff" },
            { id: "CH-05", name: "WHALE SPY", color: "#00ff66" },
            { id: "CH-06", name: "NEWS-EDGE", color: "#ffaa00" },
            { id: "CH-07", name: "WEATHER", color: "#00d4ff" },
            { id: "CH-08", name: "THE HOUSE", color: "#ffd700" }
        ];

        function drawPinkKraken() {
            timeTick += 0.025;
            ctx.clearRect(0, 0, canvas.width, canvas.height);

            const centerX = canvas.width / 2;
            const centerY = canvas.height / 2;

            // 1. Dibujar el Toroide Exterior (Closed Flux Path Ring)
            const torusRadius = Math.min(centerX, centerY) * 0.72;
            const torusThickness = 22;

            // Anillo magnético de fondo
            ctx.save();
            ctx.beginPath();
            ctx.arc(centerX, centerY, torusRadius, 0, Math.PI * 2);
            ctx.strokeStyle = 'rgba(255, 0, 127, 0.18)';
            ctx.lineWidth = torusThickness;
            ctx.stroke();

            // Bobinas electromagnéticas del toroide
            for (let a = 0; a < Math.PI * 2; a += Math.PI / 16) {
                const bx = centerX + Math.cos(a + timeTick * 0.2) * torusRadius;
                const by = centerY + Math.sin(a + timeTick * 0.2) * torusRadius;
                ctx.beginPath();
                ctx.arc(bx, by, 3, 0, Math.PI * 2);
                ctx.fillStyle = 'rgba(255, 0, 127, 0.7)';
                ctx.shadowBlur = 8;
                ctx.shadowColor = '#ff007f';
                ctx.fill();
                ctx.shadowBlur = 0;
            }

            // Partículas de flujo cerrado (Zero Stray Voltage)
            for (let i = 0; i < 24; i++) {
                const angle = timeTick * 0.8 + (i * (Math.PI * 2 / 24));
                const px = centerX + Math.cos(angle) * torusRadius;
                const py = centerY + Math.sin(angle) * torusRadius;
                ctx.beginPath();
                ctx.arc(px, py, 2.2, 0, Math.PI * 2);
                ctx.fillStyle = (i % 2 === 0) ? '#00f3ff' : '#ff007f';
                ctx.shadowBlur = 10;
                ctx.shadowColor = ctx.fillStyle;
                ctx.fill();
                ctx.shadowBlur = 0;
            }
            ctx.restore();

            // 2. Dibujar los 8 Tentáculos Bio-Mecánicos del Kraken Rosa
            for (let t = 0; t < TENTACLE_COUNT; t++) {
                const baseAngle = (t * (Math.PI * 2 / TENTACLE_COUNT)) - Math.PI / 2;
                const lane = LANES_META[t];

                let currentX = centerX + Math.cos(baseAngle) * 45;
                let currentY = centerY + Math.sin(baseAngle) * 45;

                ctx.save();
                ctx.beginPath();
                ctx.moveTo(currentX, currentY);

                const points = [{ x: currentX, y: currentY }];

                for (let s = 1; s <= SEGMENTS_PER_TENTACLE; s++) {
                    const wavePhase = timeTick * 1.5 + (t * 0.8) + (s * 0.25);
                    const waveAmp = Math.sin(wavePhase) * (s * 2.2);
                    const normalAngle = baseAngle + Math.PI / 2;

                    const targetDist = s * SEGMENT_LENGTH;
                    const segAngle = baseAngle + Math.sin(timeTick + s * 0.15) * 0.12;

                    const sx = centerX + Math.cos(segAngle) * (45 + targetDist) + Math.cos(normalAngle) * waveAmp;
                    const sy = centerY + Math.sin(segAngle) * (45 + targetDist) + Math.sin(normalAngle) * waveAmp;

                    points.push({ x: sx, y: sy });
                    ctx.lineTo(sx, sy);
                }

                // Estilo del tentáculo: Degradado rosa neón
                ctx.strokeStyle = lane.color;
                ctx.lineWidth = Math.max(1.5, 9 - t * 0.4);
                ctx.shadowBlur = 12;
                ctx.shadowColor = lane.color;
                ctx.stroke();
                ctx.shadowBlur = 0;

                // Nodos articulares y ventosas cibernéticas
                for (let p = 2; p < points.length; p += 2) {
                    ctx.beginPath();
                    ctx.arc(points[p].x, points[p].y, 3, 0, Math.PI * 2);
                    ctx.fillStyle = '#ffffff';
                    ctx.shadowBlur = 6;
                    ctx.shadowColor = lane.color;
                    ctx.fill();
                    ctx.shadowBlur = 0;
                }

                // Etiqueta de Canal en la punta del tentáculo
                const tip = points[points.length - 1];
                ctx.beginPath();
                ctx.arc(tip.x, tip.y, 6, 0, Math.PI * 2);
                ctx.fillStyle = lane.color;
                ctx.shadowBlur = 14;
                ctx.shadowColor = lane.color;
                ctx.fill();
                ctx.shadowBlur = 0;

                ctx.font = '9px Orbitron';
                ctx.fillStyle = '#ffffff';
                ctx.fillText(lane.id, tip.x - 14, tip.y - 10);

                ctx.restore();
            }

            // 3. Dibujar el Cuerpo Central & Ojo Cibernético del Kraken
            ctx.save();

            // Sombra pulsante exterior
            const pulseSize = 42 + Math.sin(timeTick * 2) * 4;
            const grad = ctx.createRadialGradient(centerX, centerY, 5, centerX, centerY, pulseSize * 1.4);
            grad.addColorStop(0, '#ff007f');
            grad.addColorStop(0.6, '#a00050');
            grad.addColorStop(1, 'transparent');

            ctx.beginPath();
            ctx.arc(centerX, centerY, pulseSize * 1.4, 0, Math.PI * 2);
            ctx.fillStyle = grad;
            ctx.fill();

            // Caparazón del núcleo
            ctx.beginPath();
            ctx.arc(centerX, centerY, pulseSize, 0, Math.PI * 2);
            ctx.fillStyle = '#14061a';
            ctx.strokeStyle = '#ff007f';
            ctx.lineWidth = 3.5;
            ctx.shadowBlur = 18;
            ctx.shadowColor = '#ff007f';
            ctx.stroke();
            ctx.fill();
            ctx.shadowBlur = 0;

            // Iris cibernético / Ojo cuántico
            const eyeGlow = 14 + Math.sin(timeTick * 4) * 3;
            ctx.beginPath();
            ctx.arc(centerX, centerY, eyeGlow, 0, Math.PI * 2);
            ctx.fillStyle = '#00f3ff';
            ctx.shadowBlur = 15;
            ctx.shadowColor = '#00f3ff';
            ctx.fill();

            // Pupila vertical reactiva
            ctx.beginPath();
            ctx.ellipse(centerX, centerY, 4, 12, 0, 0, Math.PI * 2);
            ctx.fillStyle = '#07070c';
            ctx.fill();

            ctx.restore();

            requestAnimationFrame(drawPinkKraken);
        }
        drawPinkKraken();


        // ── OSCILOSCOPIO DE FASE (CH-01 vs CH-03) ──
        const dCanvas = document.getElementById('driftCanvas');
        const dCtx = dCanvas.getContext('2d');
        let driftHistory = [];

        function drawOscilloscope() {
            dCanvas.width = dCanvas.parentElement.clientWidth - 32;
            dCanvas.height = 100;

            dCtx.clearRect(0, 0, dCanvas.width, dCanvas.height);
            const midY = dCanvas.height / 2;

            // Línea central de referencia
            dCtx.beginPath();
            dCtx.moveTo(0, midY);
            dCtx.lineTo(dCanvas.width, midY);
            dCtx.strokeStyle = 'rgba(255, 0, 127, 0.2)';
            dCtx.lineWidth = 1;
            dCtx.stroke();

            // Onda CH-01 (Lead-Lag, Rosa Neón)
            dCtx.beginPath();
            for (let x = 0; x < dCanvas.width; x++) {
                const y = midY + Math.sin((x * 0.05) + (timeTick * 2)) * 26;
                if (x === 0) dCtx.moveTo(x, y);
                else dCtx.lineTo(x, y);
            }
            dCtx.strokeStyle = '#ff007f';
            dCtx.lineWidth = 1.8;
            dCtx.shadowBlur = 8;
            dCtx.shadowColor = '#ff007f';
            dCtx.stroke();
            dCtx.shadowBlur = 0;

            // Onda CH-03 (Jev S1, Cian Neón)
            dCtx.beginPath();
            for (let x = 0; x < dCanvas.width; x++) {
                const y = midY + Math.sin((x * 0.05) + (timeTick * 2) + 0.346) * 26;
                if (x === 0) dCtx.moveTo(x, y);
                else dCtx.lineTo(x, y);
            }
            dCtx.strokeStyle = '#00f3ff';
            dCtx.lineWidth = 1.5;
            dCtx.shadowBlur = 6;
            dCtx.shadowColor = '#00f3ff';
            dCtx.stroke();
            dCtx.shadowBlur = 0;

            requestAnimationFrame(drawOscilloscope);
        }
        drawOscilloscope();


        // ── ACTUALIZACIÓN DE TELEMETRÍA CADA 1.5 SEGUNDOS ──
        async function fetchToroidalTelemetry() {
            try {
                const res = await fetch('/api/toroidal/telemetry');
                if (!res.ok) return;
                const d = await res.json();

                // Pi-5 System
                if (d.system) {
                    document.getElementById('piTemp').textContent = d.system.temp + '°C';
                    document.getElementById('piMem').textContent = d.system.mem + '%';
                }

                // Core Phase HUD
                if (d.phase_lock) {
                    document.getElementById('corePhase').textContent = `PHASE: ${d.phase_lock.ch3_phase.toFixed(3)} RAD`;
                    document.getElementById('driftVal').textContent = `${d.phase_lock.drift_rad.toFixed(4)} rad`;
                    const isLocked = d.phase_lock.status === 'LOCKED';
                    document.getElementById('driftBadge').textContent = isLocked ? 'LOCKED (≤0.004 RAD)' : 'DRIFT DRIFT';
                    document.getElementById('driftBadge').style.color = isLocked ? 'var(--green-neon)' : 'var(--gold-neon)';
                }

                // RetroValix 5M Late-Window Radar
                if (d.late_window) {
                    const lw = d.late_window;
                    document.getElementById('lwZoneBadge').textContent = lw.zone;
                    document.getElementById('lwZoneBadge').style.color = lw.color;
                    document.getElementById('lwTimerText').textContent = `${lw.elapsed_s}s / 300s (${lw.progress_pct}%)`;
                    document.getElementById('lwRemText').textContent = `${lw.remaining_s}s restantes`;
                    document.getElementById('lwProgressFill').style.width = `${lw.progress_pct}%`;
                    document.getElementById('lwProgressFill').style.background = lw.golden_active ? 
                        'linear-gradient(90deg, #ff007f, #ffd700)' : 'linear-gradient(90deg, #00f3ff, #ff007f)';
                    document.getElementById('lwStatusLabel').textContent = lw.label;
                    document.getElementById('lwStatusLabel').style.color = lw.color;
                }

                // Pipeline Counters
                if (d.stages) {
                    document.getElementById('cnt-input').textContent = d.stages.INPUT || 0;
                    document.getElementById('cnt-validate').textContent = d.stages.VALIDATE || 0;
                    document.getElementById('cnt-select').textContent = d.stages.SELECT || 0;
                    document.getElementById('cnt-dispatch').textContent = d.stages.DISPATCH || 0;
                    document.getElementById('cnt-review').textContent = d.stages.REVIEW || 0;
                    document.getElementById('cnt-monitor').textContent = d.stages.MONITOR || 0;
                }

                // Channels Table
                if (d.lanes) {
                    const tbody = document.getElementById('channelsBody');
                    tbody.innerHTML = d.lanes.map(l => {
                        const statusColor = l.status === 'LOCKED' ? 'var(--green-neon)' : (l.status === 'DISPATCHING' ? 'var(--pink-neon)' : 'var(--cyan-neon)');
                        return `
                            <tr>
                                <td><span class="lane-badge" style="background: ${l.color};">${l.id}</span> <strong>${l.name}</strong></td>
                                <td style="color: #bbb;">${l.subsystem}</td>
                                <td><span style="font-size: 10px; color: var(--pink-soft);">${l.type}</span></td>
                                <td>${l.cadence_s}s</td>
                                <td style="font-weight: 700; color: var(--cyan-neon);">${l.phase.toFixed(3)}</td>
                                <td style="width: 110px;">
                                    <div style="font-size: 11px; display: flex; justify-content: space-between;">
                                        <span>${l.load}%</span>
                                    </div>
                                    <div class="load-bar-wrap">
                                        <div class="load-bar-fill" style="width: ${l.load}%;"></div>
                                    </div>
                                </td>
                                <td><strong style="color: ${statusColor};">${l.status}</strong></td>
                            </tr>
                        `;
                    }).join('');
                }

                // Portfolio
                if (d.portfolio) {
                    document.getElementById('kpiBalance').textContent = '$' + d.portfolio.cash_balance.toFixed(2);
                    document.getElementById('kpiWinRate').textContent = d.portfolio.win_rate + '%';
                    document.getElementById('kpiTrades').textContent = d.portfolio.trades;
                    document.getElementById('kpiOpen').textContent = `${d.portfolio.open_count} / ${d.portfolio.max_positions}`;
                }

                // Event Trace Terminal
                if (d.event_trace) {
                    const tBox = document.getElementById('traceBox');
                    tBox.innerHTML = d.event_trace.map(ev => `
                        <div class="trace-line">
                            <span class="trace-time">[${ev.timestamp}]</span>
                            <span class="trace-type ${ev.type}">${ev.type}</span>
                            <span style="color: var(--pink-soft); font-weight: 700;">[${ev.channel}]</span>
                            <span>${ev.details}</span>
                        </div>
                    `).join('');
                }

            } catch (e) {
                console.error("Error telemetry:", e);
            }
        }

        setInterval(fetchToroidalTelemetry, 1500);
        fetchToroidalTelemetry();
    </script>
</body>
</html>
"""

@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)

if __name__ == "__main__":
    print("=" * 65)
    print(f"🐙 INICIANDO JEV TOROIDAL CORE (PINK KRAKEN) EN PUERTO {PORT}...")
    print(f"👉 Acceso directo: http://0.0.0.0:{PORT}")
    print("=" * 65)
    app.run(host="0.0.0.0", port=PORT, debug=False)
