"""
Megabrain Engine — Orquestador Dual Sistema 1 (Reflejo) + Sistema 2 (Grok Oracle)
==================================================================================
Arquitectura de 2 etapas inspirada en 'Megabrain & Six Grok Bots':
  • SISTEMA 1 (Jev / Quant Reflex): Decisión ultrarrápida (<5ms) y 100% gratuita.
    Filtra el 90-95% de mercados basura basándose en matemática pura (+EV, Markov,
    Monte Carlo, spread y liquidez) sin gastar tokens de LLM.
  • SISTEMA 2 (Grok Oracle): Análisis semántico profundo en tiempo real (~1.5s).
    Solo se consulta para oportunidades seleccionadas por Sistema 1, verificando
    noticias de última hora y catalizadores.
"""
import os, sys, time, json, math, random
from dotenv import load_dotenv

load_dotenv("config/.env", override=True)

# Configuración Megabrain
MEGABRAIN_ENABLED = os.getenv("MEGABRAIN_ENABLED", "true").lower() == "true"
MIN_EV_THRESHOLD = float(os.getenv("MEGABRAIN_MIN_EV", "0.54")) # Mín 54% P(Win) matemática
TYPESAFE_API_KEY = os.getenv("TYPESAFE_API_KEY", "").strip()
USE_TYPESAFE = os.getenv("MEGABRAIN_USE_TYPESAFE", "false").lower() == "true" and bool(TYPESAFE_API_KEY)

# Telemetría en memoria para DASH-X-BOARD
TELEMETRY = {
    "s1_evaluated": 0,
    "s1_discarded": 0,
    "s1_routed_grok": 0,
    "s1_instant_exec": 0,
    "avg_s1_latency_ms": 1.8,
    "last_s1_eval": {
        "market": "En espera de mercados...",
        "action": "STANDBY",
        "prob": 0.50,
        "latency_ms": 0.0,
        "reason": "Megabrain listo"
    }
}

try:
    from agents.quant_scalper import (
        markov_momentum_probability,
        monte_carlo_polymarket,
        kelly_fraction,
        get_signal_weight
    )
    _QUANT_OK = True
except Exception:
    _QUANT_OK = False


def evaluate_system1(opp: dict) -> dict:
    """
    SISTEMA 1 (Reflejo Instantáneo):
    Analiza una oportunidad en <5 ms y decide si descartarla, enviarla a Grok o ejecutarla.
    Devuelve:
      - action: 'DISCARD' | 'CALL_GROK' | 'INSTANT_EXEC'
      - ev_prob: float (0.0 a 1.0)
      - confidence: int (1 a 10)
      - latency_ms: float
      - reason: str
      - mode: str
    """
    t0 = time.time()
    TELEMETRY["s1_evaluated"] += 1

    if not MEGABRAIN_ENABLED:
        return {
            "action": "CALL_GROK",
            "ev_prob": 0.55,
            "confidence": opp.get("confidence", 6),
            "latency_ms": 0.1,
            "reason": "Megabrain deshabilitado (pass-through)",
            "mode": "Passthrough"
        }

    market = opp.get("market", {})
    slug = market.get("slug", "") or opp.get("slug", "")
    outcome = opp.get("outcome", "Yes")
    price = float(opp.get("price", 0.50))
    volume = float(market.get("volume", 0) or 0)
    liquidity = float(market.get("liquidity", 0) or 0)

    # 1. Filtro rápido de microestructura (<0.2ms)
    # Spreads excesivos o precios extremos destruyen el EV en scalping
    if price < 0.05 or price > 0.92:
        return _finish_s1("DISCARD", 0.20, 1, t0, slug, "Precio extremo fuera de rango scalper (0.05-0.92)")

    if liquidity < 200:
        return _finish_s1("DISCARD", 0.30, 2, t0, slug, f"Liquidez baja (${liquidity:.0f} < $200)")

    # 2. Evaluación con TypeSafe Jev (si el usuario tiene key configurada)
    if USE_TYPESAFE:
        try:
            from typesafe_sdk import TypeSafeClient, Noul, Choice, Score
            with TypeSafeClient(api_key=TYPESAFE_API_KEY) as client:
                res = client.system_one(
                    state={"market": market.get("question", slug), "price": price, "vol": volume, "liq": liquidity},
                    questions={
                        "has_edge": Noul(instructions="Is this prediction market bet +EV at the given price?"),
                        "decision": Choice(instructions="Routing decision", choices=["DISCARD", "CONSULT_GROK", "EXECUTE"])
                    }
                )
            action = "CALL_GROK" if res.decision.value == "CONSULT_GROK" else res.decision.value
            return _finish_s1(action, float(res.has_edge.value), 7, t0, slug, "Evaluado por TypeSafe Jev")
        except Exception as e:
            # Fallback a Quant local en caso de error en API externa
            pass

    # 3. Motor Cuantitativo Local (Markov + Monte Carlo + Kelly) — 100% GRATIS y en <3ms
    p_markov = 0.50
    p_mc = 0.50
    kelly = 0.02
    w_type = 1.0

    if _QUANT_OK:
        try:
            p_markov = markov_momentum_probability(slug, outcome)
            sl = round(price * 0.92, 4)
            tp = round(price * 1.05, 4)
            p_mc = monte_carlo_polymarket(slug, price, sl, tp, n_paths=250, n_steps=15)
            kelly = kelly_fraction(p_mc, 0.05, 0.08)
            w_type = get_signal_weight(opp.get("type", "repricing"))
        except Exception:
            pass

    # Probabilidad combinada ponderada por calibración
    # En prediction markets, p_mc (probabilidad de tocar TP antes de SL) es el driver de EV
    ev_prob = round((p_mc * 0.60 + p_markov * 0.40) * w_type, 3)
    ev_prob = max(0.01, min(0.99, ev_prob))

    # Reglas de enrutamiento Megabrain:
    # A) Si el EV probabilístico no supera el umbral base -> DESCARTAR
    if ev_prob < MIN_EV_THRESHOLD:
        return _finish_s1("DISCARD", ev_prob, 4, t0, slug, f"EV insuficiente ({ev_prob*100:.1f}% < {MIN_EV_THRESHOLD*100:.0f}%)")

    # B) Si el EV es sobresaliente (>72%) con alta liquidez -> INSTANT EXECUTE
    if ev_prob >= 0.72 and liquidity >= 1000:
        TELEMETRY["s1_instant_exec"] += 1
        return _finish_s1("INSTANT_EXEC", ev_prob, 9, t0, slug, f"Alta convicción cuantitativa ({ev_prob*100:.1f}%)")

    # C) Si tiene edge prometedor (54%-71%) -> CONSULTAR GROK PARA NOTICIAS / CATALIZADOR
    TELEMETRY["s1_routed_grok"] += 1
    conf = min(10, max(5, int(ev_prob * 10)))
    return _finish_s1("CALL_GROK", ev_prob, conf, t0, slug, f"Setup cuantitativo +EV ({ev_prob*100:.1f}%) -> Requiere Grok")


def _finish_s1(action: str, prob: float, conf: int, t0: float, slug: str, reason: str) -> dict:
    elapsed_ms = round((time.time() - t0) * 1000, 2)
    if action == "DISCARD":
        TELEMETRY["s1_discarded"] += 1

    # Actualizar media de latencia móvil
    n = TELEMETRY["s1_evaluated"]
    TELEMETRY["avg_s1_latency_ms"] = round((TELEMETRY["avg_s1_latency_ms"] * (n - 1) + elapsed_ms) / max(n, 1), 2)

    TELEMETRY["last_s1_eval"] = {
        "market": slug[:40],
        "action": action,
        "prob": prob,
        "latency_ms": elapsed_ms,
        "reason": reason
    }

    return {
        "action": action,
        "ev_prob": prob,
        "confidence": conf,
        "latency_ms": elapsed_ms,
        "reason": reason,
        "mode": "TypeSafe-Jev" if USE_TYPESAFE else "Local-Quant-S1"
    }


def get_megabrain_telemetry() -> dict:
    """Devuelve métricas en tiempo real para DASH-X-BOARD."""
    ev = TELEMETRY["s1_evaluated"]
    disc = TELEMETRY["s1_discarded"]
    grok = TELEMETRY["s1_routed_grok"]
    ratio = round((disc / max(ev, 1)) * 100, 1) if ev > 0 else 0.0

    return {
        "evaluated": ev,
        "discarded": disc,
        "routed_to_grok": grok,
        "discard_ratio": ratio,
        "avg_latency_ms": TELEMETRY["avg_s1_latency_ms"],
        "last_eval": TELEMETRY["last_s1_eval"],
        "mode": "TypeSafe-Jev" if USE_TYPESAFE else "Local-Quant-S1 (Gratis)"
    }
