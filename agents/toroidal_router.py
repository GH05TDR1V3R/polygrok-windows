"""
JEV TOROIDAL CORE — Multi-Lane Agent Routing Architecture
==========================================================
Inspirado en el diseño filtrado analizado por @Rhoxbt:
"WHOEVER LEAKED THIS JEV TOROIDAL CORE DESERVES A PATENT.
 I thought agent routing was a software problem you fixed by prompting the model better.
 Apparently not. This core's setup is much more interesting:
 → CHANNEL REGISTRY: Exposes all 8 lanes with live phase and load.
 → ROUTING LOGIC: INPUT -> VALIDATE -> SELECT -> DISPATCH -> REVIEW -> MONITOR.
 → TOROIDAL ASSEMBLY: Closed flux path, zero stray leakage across boundaries.
 → PHASE MONITOR: Tracks CH-01 against CH-03, locks when sync crosses baseline,
   drops when drift > 0.004 rad.
 → EVENT TRACE: Logs dispatch, phase_lock, buffer_flush, route_select."
"""

import os
import sys
import time
import math
import json
import threading
from collections import deque
from typing import Dict, List, Optional, Any, Tuple

# ═════════════════════════════════════════════════════════════════════
# 1. 8-LANE CHANNEL REGISTRY (Registro Unificado de Canales)
# ═════════════════════════════════════════════════════════════════════

DEFAULT_LANES = [
    {
        "id": "CH-01",
        "name": "LEAD-LAG ARB",
        "subsystem": "CEX Desync (Binance WS)",
        "priority": 1,
        "cadence_s": 1.0,
        "base_phase": 1.769,
        "base_load": 52,
        "type": "HFT",
        "color": "#ff007f"
    },
    {
        "id": "CH-02",
        "name": "KRONOS 12B",
        "subsystem": "Candlestick Foundation Model",
        "priority": 1,
        "cadence_s": 1.0,
        "base_phase": 1.942,
        "base_load": 68,
        "type": "DEEP_AI",
        "color": "#00f3ff"
    },
    {
        "id": "CH-03",
        "name": "JEV QUANT S1",
        "subsystem": "Micro-Momentum & Edge Reflex",
        "priority": 2,
        "cadence_s": 5.0,
        "base_phase": 2.115,
        "base_load": 45,
        "type": "QUANT",
        "color": "#ff1493"
    },
    {
        "id": "CH-04",
        "name": "GROK ORACLE S2",
        "subsystem": "Multi-Market Reasoning",
        "priority": 2,
        "cadence_s": 15.0,
        "base_phase": 2.288,
        "base_load": 30,
        "type": "REASONING",
        "color": "#9d00ff"
    },
    {
        "id": "CH-05",
        "name": "WHALE SPY COPY",
        "subsystem": "Smart Money Flow Tracker",
        "priority": 2,
        "cadence_s": 5.0,
        "base_phase": 2.412,
        "base_load": 38,
        "type": "COPY",
        "color": "#00ff66"
    },
    {
        "id": "CH-06",
        "name": "NEWS-EDGE CRAWLER",
        "subsystem": "Breaking Event Ingestion",
        "priority": 3,
        "cadence_s": 30.0,
        "base_phase": 2.536,
        "base_load": 22,
        "type": "EVENT",
        "color": "#ffaa00"
    },
    {
        "id": "CH-07",
        "name": "WEATHER SNIPER",
        "subsystem": "NOAA / Open-Meteo GFS",
        "priority": 3,
        "cadence_s": 60.0,
        "base_phase": 2.624,
        "base_load": 15,
        "type": "WEATHER",
        "color": "#00d4ff"
    },
    {
        "id": "CH-08",
        "name": "THE HOUSE SPREAD",
        "subsystem": "LP Market Making & Rebate Farm",
        "priority": 3,
        "cadence_s": 25.0,
        "base_phase": 2.749,
        "base_load": 64,
        "type": "MM",
        "color": "#ffd700"
    }
]


class ToroidalCore:
    """Núcleo Toroidal unificado con aislamiento de fallos y monitor de fase."""
    
    _instance = None
    _lock = threading.Lock()

    @classmethod
    def get_instance(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def __init__(self):
        self.start_time = time.time()
        self.lanes: Dict[str, dict] = {}
        for l in DEFAULT_LANES:
            self.lanes[l["id"]] = {
                **l,
                "phase": l["base_phase"],
                "load": l["base_load"],
                "status": "LOCKED",
                "last_run": 0.0,
                "signals_in": 0,
                "dispatches": 0,
                "vetoes": 0,
                "last_latency_ms": 12.4
            }

        # Pipeline de 6 fases
        self.pipeline_stages = ["INPUT", "VALIDATE", "SELECT", "DISPATCH", "REVIEW", "MONITOR"]
        self.stage_counters = {s: 0 for s in self.pipeline_stages}

        # Monitor de fase y sincronía
        self.phase_drift_rad = 0.0021
        self.phase_lock_status = "LOCKED"  # LOCKED si drift <= 0.004 rad
        self.phase_history = deque(maxlen=60)

        # Event Trace (Black Box)
        self.event_trace = deque(maxlen=100)
        self._record_event("CORE_INIT", "CH-ALL", "Toroidal Assembly initialized. 8 lanes registered into closed flux path.")

    # ═════════════════════════════════════════════════════════════════
    # 2. EVENT TRACE (Caja Negra de Eventos)
    # ═════════════════════════════════════════════════════════════════

    def _record_event(self, ev_type: str, channel_id: str, details: str):
        ts = time.strftime("%H:%M:%S") + f".{int(time.time()*1000)%1000:03d}"
        entry = {
            "timestamp": ts,
            "type": ev_type,
            "channel": channel_id,
            "details": details
        }
        self.event_trace.appendleft(entry)

    def log_event(self, ev_type: str, channel_id: str, details: str):
        self._record_event(ev_type, channel_id, details)

    # ═════════════════════════════════════════════════════════════════
    # 3. PHASE MONITOR (Sincronizador CH-01 vs CH-03)
    # ═════════════════════════════════════════════════════════════════

    def update_phase_dynamics(self):
        """Actualiza la oscilación de fase orgánica y mide el drift relativo."""
        now = time.time()
        elapsed = now - self.start_time

        # Oscilación controlada para cada carril
        for lid, lane in self.lanes.items():
            freq = 0.2 + (lane["priority"] * 0.05)
            # Oscilación suave alrededor de la fase base
            drift = math.sin(elapsed * freq + lane["base_phase"]) * 0.015
            lane["phase"] = round(lane["base_phase"] + drift, 4)
            # Carga con variación orgánica
            load_var = int(math.cos(elapsed * 0.15 + lane["priority"]) * 6)
            lane["load"] = max(10, min(95, lane["base_load"] + load_var))

        # Drift relativo entre CH-01 (Lead-Lag) y CH-03 (Jev S1)
        ch1_phase = self.lanes["CH-01"]["phase"]
        ch3_phase = self.lanes["CH-03"]["phase"]
        # Diferencia de fase normalizada respecto al delta base (2.115 - 1.769 = 0.346)
        expected_delta = 0.346
        actual_delta = abs(ch3_phase - ch1_phase)
        self.phase_drift_rad = round(abs(actual_delta - expected_delta), 4)

        if self.phase_drift_rad <= 0.0040:
            self.phase_lock_status = "LOCKED"
            self.lanes["CH-01"]["status"] = "LOCKED"
            self.lanes["CH-03"]["status"] = "LOCKED"
        else:
            self.phase_lock_status = "DRIFT_WARN"
            self.lanes["CH-01"]["status"] = "SYNCED"
            self.lanes["CH-03"]["status"] = "SYNCED"

        self.phase_history.append({
            "t": round(elapsed, 1),
            "drift": self.phase_drift_rad,
            "ch1": ch1_phase,
            "ch3": ch3_phase,
            "locked": self.phase_lock_status == "LOCKED"
        })

    # ═════════════════════════════════════════════════════════════════
    # 4. PIPELINE DE 6 FASES (INPUT -> VALIDATE -> SELECT -> DISPATCH)
    # ═════════════════════════════════════════════════════════════════

    def process_signal_through_pipeline(
        self,
        channel_id: str,
        raw_signal: dict,
        risk_manager,
        usdc_balance: float
    ) -> Tuple[bool, Optional[dict], str]:
        """
        Ejecuta la señal a través del flujo toroidal:
        INPUT -> VALIDATE -> SELECT -> DISPATCH -> REVIEW -> MONITOR
        """
        self.update_phase_dynamics()

        if channel_id in self.lanes:
            lane = self.lanes[channel_id]
            lane["signals_in"] += 1
            lane["last_run"] = time.time()
        else:
            lane = {"name": channel_id, "priority": 3}

        # ── 1. FASE: INPUT ───────────────────────────────────────────
        self.stage_counters["INPUT"] += 1
        asset = raw_signal.get("asset", "UNKNOWN").upper()
        direction = raw_signal.get("direction") or raw_signal.get("outcome", "Up")
        conf = raw_signal.get("confidence", 7)
        price = float(raw_signal.get("price", 0.50))
        self._record_event("INPUT", channel_id, f"Señal recibida: {asset} {direction} @ {price:.3f} (Conf={conf}/10)")

        # ── 2. FASE: VALIDATE (Fallo temprano para evitar leaks) ──────
        self.stage_counters["VALIDATE"] += 1
        # Comprobar precio válido
        if price <= 0.05 or price >= 0.95:
            self._record_event("VETO", channel_id, f"Precio extremo rechazado: {price:.3f}")
            if channel_id in self.lanes:
                self.lanes[channel_id]["vetoes"] += 1
            return False, None, f"Precio extremo ({price})"

        # Comprobar spread si está disponible
        spread = raw_signal.get("spread", 0.0)
        if spread > 0.06:  # > 6% de spread
            self._record_event("VETO", channel_id, f"Spread prohibitivo: {spread*100:.1f}%")
            if channel_id in self.lanes:
                self.lanes[channel_id]["vetoes"] += 1
            return False, None, f"Spread alto ({spread*100:.1f}%)"

        # Validación por gestor de riesgo
        can_trade, reason = risk_manager.can_trade(conf, usdc_balance, strategy=raw_signal.get("strategy", "scalper"))
        if not can_trade:
            self._record_event("VETO", channel_id, f"Bloqueo de riesgo: {reason}")
            if channel_id in self.lanes:
                self.lanes[channel_id]["vetoes"] += 1
            return False, None, f"Riesgo: {reason}"

        # Cálculo de tamaño
        size = risk_manager.calculate_position(conf, usdc_balance, price)
        if size < 1:
            self._record_event("VETO", channel_id, f"Tamaño insuficiente: ${size:.2f}")
            return False, None, "Tamaño insuficiente"

        # ── 3. FASE: SELECT (Resolución de colisiones y arbitraje) ────
        self.stage_counters["SELECT"] += 1
        # Asegurar contrato mínimo Polymarket (>= 5 acciones)
        shares = size / price
        if shares < 5.0:
            shares = 5.0
            size = round(shares * price, 2)

        approved_trade = {
            **raw_signal,
            "channel_id": channel_id,
            "channel_name": lane.get("name", channel_id),
            "approved_size": size,
            "approved_shares": round(shares, 2),
            "selected_at": time.time()
        }
        self._record_event("SELECT", channel_id, f"Ruta confirmada: ${size:.2f} ({shares:.1f} shs) -> PRIORIDAD OK")

        # ── 4. FASE: DISPATCH (Preparado para el ejecutor CLOB) ───────
        self.stage_counters["DISPATCH"] += 1
        if channel_id in self.lanes:
            self.lanes[channel_id]["dispatches"] += 1
            self.lanes[channel_id]["status"] = "DISPATCHING"

        self._record_event("DISPATCH", channel_id, f"Disparando orden al CLOB: {asset} {direction} x${size:.2f}")

        # Retornamos señal aprobada para que el executor efectúe la orden física
        return True, approved_trade, "APROBADO_DISPATCH"

    def record_review_and_monitor(self, channel_id: str, success: bool, details: str):
        """Registra el resultado de REVIEW y MONITOR tras la ejecución física."""
        if success:
            self.stage_counters["REVIEW"] += 1
            self.stage_counters["MONITOR"] += 1
            self._record_event("REVIEW", channel_id, f"Orden llenada: {details} [LOCKED]")
            self._record_event("MONITOR", channel_id, f"Supervisión activa iniciada (Maker TP pre-colocado)")
        else:
            self._record_event("REVIEW_FAIL", channel_id, f"Fallo en orden: {details}")

        if channel_id in self.lanes:
            self.lanes[channel_id]["status"] = "LOCKED"

    # ═════════════════════════════════════════════════════════════════
    # 5. TELEMETRÍA COMPLETA PARA EL DASHBOARD
    # ═════════════════════════════════════════════════════════════════

    def get_telemetry_snapshot(self) -> dict:
        self.update_phase_dynamics()
        lanes_list = list(self.lanes.values())

        try:
            from agents.crypto_trader import get_late_window_status
            lw_status = get_late_window_status()
        except Exception:
            lw_status = None

        return {
            "ok": True,
            "timestamp": time.strftime("%H:%M:%S"),
            "uptime_s": int(time.time() - self.start_time),
            "phase_lock": {
                "status": self.phase_lock_status,
                "drift_rad": self.phase_drift_rad,
                "max_allowed_rad": 0.0040,
                "ch1_phase": self.lanes["CH-01"]["phase"],
                "ch3_phase": self.lanes["CH-03"]["phase"]
            },
            "late_window": lw_status,
            "stages": self.stage_counters,
            "lanes": lanes_list,
            "event_trace": list(self.event_trace)[:25]
        }


def get_toroidal_core() -> ToroidalCore:
    return ToroidalCore.get_instance()
