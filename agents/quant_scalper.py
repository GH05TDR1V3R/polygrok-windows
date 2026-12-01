"""
Quant Scalper — MARKOV + MONTE CARLO + SELF-LEARNING para Polymarket
=====================================================================
Adaptado para mercados binarios (YES/NO) de Polymarket:

  - Markov: tracking de transiciones de precio YES entre ciclos
  - Monte Carlo: P(alcanzar TP antes de SL) en mercado binario
  - Self-Learning: ajusta pesos de señales según historial real de trades
  - Kelly: sizing óptimo para scalping de prediction markets

Los precios de Polymarket van de 0.01 a 0.99 (probabilidades).
Un movimiento de 0.02 (2%) ya es significativo.
"""
import os, sys, json, sqlite3, time, math, random
from dotenv import load_dotenv

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

load_dotenv("config/.env", override=True)
DB_PATH  = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "scalper.db")
MC_PATHS = 500    # más rápido para Polymarket (mercado binario)
MC_STEPS = 20     # 20 ciclos x 3min = 60min horizonte


# ══════════════════════════════════════════════════════════════════════════════
# MARKOV CHAIN — Tracking de transiciones de precio en Polymarket
# ══════════════════════════════════════════════════════════════════════════════

# Historial de precios por slug: {slug: [price1, price2, ...]}
_price_history: dict = {}
MAX_HISTORY = 30   # guardar últimos 30 ciclos (~90 min)

STATES_POLY = ["UP2", "UP1", "FLAT", "DOWN1", "DOWN2"]

def _poly_state(change: float) -> str:
    if change >  0.02:  return "UP2"
    if change >  0.005: return "UP1"
    if change > -0.005: return "FLAT"
    if change > -0.02:  return "DOWN1"
    return "DOWN2"

def update_price_history(slug: str, price: float):
    """Registra el precio actual en el historial del slug."""
    if slug not in _price_history:
        _price_history[slug] = []
    _price_history[slug].append(price)
    if len(_price_history[slug]) > MAX_HISTORY:
        _price_history[slug].pop(0)

def build_markov_matrix(slug: str) -> dict:
    """Construye matriz de transición para este mercado con Laplace smoothing."""
    hist = _price_history.get(slug, [])
    n    = len(STATES_POLY)
    neutral = {s: {s2: 1/n for s2 in STATES_POLY} for s in STATES_POLY}
    if len(hist) < 3:
        return neutral

    # Laplace smoothing (prior = 1) para evitar probabilidades 0 en estados poco observados
    counts = {s: {s2: 1 for s2 in STATES_POLY} for s in STATES_POLY}
    for i in range(1, len(hist) - 1):
        c1 = (hist[i]   - hist[i-1])
        c2 = (hist[i+1] - hist[i])
        s1 = _poly_state(c1)
        s2 = _poly_state(c2)
        counts[s1][s2] += 2

    matrix = {}
    for s in STATES_POLY:
        total = sum(counts[s].values())
        matrix[s] = {s2: counts[s][s2] / total for s2 in STATES_POLY}
    return matrix

def markov_momentum_probability(slug: str, outcome: str = "Yes") -> float:
    """
    P(precio favorece la dirección elegida | últimas transiciones).
    Devuelve 0.0-1.0. Si el mercado está plano, retorna neutral 0.50.
    """
    hist = _price_history.get(slug, [])
    if len(hist) < 2:
        return 0.50

    last_change = hist[-1] - hist[-2]
    state = _poly_state(last_change)
    if state == "FLAT":
        return 0.50  # estado plano = neutral, no penalizar con 0%

    matrix = build_markov_matrix(slug)
    row = matrix[state]
    p_up = row["UP2"] + row["UP1"]
    p_down = row["DOWN2"] + row["DOWN1"]
    total = p_up + p_down
    if total <= 0:
        return 0.50

    is_down_side = str(outcome).lower() in ("no", "down", "under")
    return round(p_down / total if is_down_side else p_up / total, 4)



# ══════════════════════════════════════════════════════════════════════════════
# MONTE CARLO — Simulación de caminos en mercado binario
# ══════════════════════════════════════════════════════════════════════════════

def monte_carlo_polymarket(
    slug: str,
    entry_price: float,
    sl_price: float,
    tp_price: float,
    n_paths: int = MC_PATHS,
    n_steps: int = MC_STEPS,
) -> float:
    """
    Simula N caminos de precio binario.
    Retorna P(WIN) = fracción de paths que tocan TP antes que SL.
    """
    if entry_price <= 0 or entry_price >= 1.0:
        return 0.5

    hist = _price_history.get(slug, [])
    matrix = build_markov_matrix(slug)

    # Volatilidad histórica del slug
    if len(hist) >= 5:
        changes = [hist[i] - hist[i-1] for i in range(1, len(hist))]
        sigma   = math.sqrt(sum(c**2 for c in changes) / len(changes))
        mu      = sum(changes) / len(changes)
    else:
        sigma = 0.015   # 1.5% volatilidad típica
        mu    = 0.0

    # Suelo mínimo de volatilidad para que el MC no se congele cuando el historial es plano
    sigma = max(sigma, 0.015)

    state_drift = {
        "UP2":   mu + 1.5 * sigma,
        "UP1":   mu + 0.6 * sigma,
        "FLAT":  mu,
        "DOWN1": mu - 0.6 * sigma,
        "DOWN2": mu - 1.5 * sigma,
    }

    # Estado actual
    if len(hist) >= 2:
        last_c = hist[-1] - hist[-2]
        state0 = _poly_state(last_c)
    else:
        state0 = "FLAT"

    wins = 0
    for _ in range(n_paths):
        price  = entry_price
        state  = state0
        result = "timeout"
        for _ in range(n_steps):
            row   = matrix[state]
            rand  = random.random()
            cumul = 0.0
            next_state = state
            for s2, prob in row.items():
                cumul += prob
                if rand <= cumul:
                    next_state = s2
                    break

            drift  = state_drift[next_state]
            noise  = random.gauss(0, sigma * 0.5)
            price  = price + drift + noise
            # Clamp a [0.01, 0.99]
            price  = max(0.01, min(0.99, price))
            state  = next_state

            if price >= tp_price:
                result = "win"
                break
            if price <= sl_price:
                result = "loss"
                break

        if result == "win":
            wins += 1
        elif result == "timeout" and price >= entry_price:
            wins += 0.5  # ganancia o neutralidad en timeout

    return round(wins / n_paths, 4)



# ══════════════════════════════════════════════════════════════════════════════
# SELF-LEARNING — Ajuste de pesos por tipo de señal
# ══════════════════════════════════════════════════════════════════════════════

_signal_weights: dict = {
    "repricing":  1.0,
    "crypto5m":   1.0,
    "arb":        1.0,
}

def update_signal_weights():
    """
    Lee trades cerrados y ajusta pesos de tipos de señal.
    Se llama cada N ciclos para auto-aprender.
    """
    try:
        conn = sqlite3.connect(DB_PATH, timeout=10)
        # Necesitamos guardar el tipo de señal en la BD — usamos campo 'market'
        # que contiene el tipo al inicio si seguimos el formato "repricing|..."
        rows = conn.execute("""
            SELECT market, pnl_usdc FROM trades
            WHERE status='closed' AND close_time > ?
            ORDER BY close_time DESC LIMIT 100
        """, (int(time.time()) - 7 * 86400,)).fetchall()
        conn.close()

        if len(rows) < 10:
            return  # no hay suficientes datos aún

        by_type: dict = {}
        for market, pnl in rows:
            sig_type = "repricing"
            if "crypto5m" in str(market).lower() or "crypto" in str(market).lower():
                sig_type = "crypto5m"
            elif "arb" in str(market).lower():
                sig_type = "arb"
            if sig_type not in by_type:
                by_type[sig_type] = {"wins": 0, "total": 0}
            by_type[sig_type]["total"] += 1
            if pnl > 0:
                by_type[sig_type]["wins"] += 1

        for sig_type, data in by_type.items():
            if data["total"] >= 5:
                wr = data["wins"] / data["total"]
                # Peso entre 0.5 y 1.5 según win rate vs baseline 50%
                weight = 0.5 + wr
                _signal_weights[sig_type] = round(weight, 2)
                print(f"  [Self-Learn] {sig_type}: WR={wr:.0%} → peso={weight:.2f}")
    except Exception as e:
        pass

def get_signal_weight(signal_type: str) -> float:
    return _signal_weights.get(signal_type, 1.0)


# ══════════════════════════════════════════════════════════════════════════════
# KELLY CRITERION — Sizing para Polymarket
# ══════════════════════════════════════════════════════════════════════════════

def kelly_polymarket(win_rate: float, tp_pct: float, sl_pct: float) -> float:
    """
    Kelly para mercado binario.
    b = tp_pct / sl_pct (ratio ganancia/pérdida)
    f* = (p*b - q) / b  → Half-Kelly
    """
    if sl_pct <= 0 or tp_pct <= 0:
        return 0.05
    b = tp_pct / sl_pct
    q = 1 - win_rate
    f = (win_rate * b - q) / b
    return round(max(0.02, min(0.20, f * 0.5)), 4)

def get_polymarket_wr() -> float:
    """Win rate de los últimos 50 trades del scalper."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=10)
        rows = conn.execute("""
            SELECT pnl_usdc FROM trades
            WHERE status='closed' ORDER BY close_time DESC LIMIT 50
        """).fetchall()
        conn.close()
        if len(rows) < 5:
            return 0.45
        wins = sum(1 for r in rows if r[0] > 0)
        return round(wins / len(rows), 4)
    except:
        return 0.45


# ══════════════════════════════════════════════════════════════════════════════
# ANÁLISIS CUÁNTICO UNIFICADO
# ══════════════════════════════════════════════════════════════════════════════

_learn_counter = 0

def analyze_opportunity(opp: dict) -> dict:
    """
    Enriquece una oportunidad de scalping con análisis cuántico.
    opp debe tener: type, market (dict con slug), price, confidence
    Retorna opp enriquecido con quant_score, mc_prob, markov_p, kelly_f, approved
    """
    global _learn_counter
    _learn_counter += 1
    if _learn_counter % 20 == 0:
        update_signal_weights()

    market      = opp.get("market", {})
    slug        = market.get("slug", "")
    entry_price = float(opp.get("price", 0.5))
    sig_type    = opp.get("type", "repricing")
    conf        = int(opp.get("confidence", 7))
    tp_pct      = 0.05
    sl_pct      = 0.10
    sl_price    = entry_price * (1 - sl_pct)
    tp_price    = entry_price * (1 + tp_pct)

    # 1. Actualizar historial de precios
    prices = market.get("outcomePrices", [])
    if isinstance(prices, list) and len(prices) >= 1:
        try:
            update_price_history(slug, float(prices[0]))
        except:
            pass

    # 2. Markov momentum
    outcome = opp.get("outcome", "Yes")
    markov_p = markov_momentum_probability(slug, outcome=outcome)

    # 3. Monte Carlo
    mc_p = monte_carlo_polymarket(slug, entry_price, sl_price, tp_price)

    # 4. Self-learning weight
    weight = get_signal_weight(sig_type)

    # 5. Kelly
    wr_hist = get_polymarket_wr()
    kelly_f = kelly_polymarket(wr_hist, tp_pct, sl_pct)

    # 6. Modelo Avellaneda-Stoikov: Precios óptimos y precio de reserva
    from agents.dynamic_spread import calculate_dynamic_spread, get_reservation_price
    inv_count = 0
    try:
        from agents.risk_manager import get_open_positions
        open_pos = get_open_positions()
        inv_count = sum(1 for p in open_pos if slug in str(p.get("market","")) or opp.get("token_id") == p.get("token_id"))
    except Exception:
        inv_count = 0

    opt_bid, opt_ask = calculate_dynamic_spread(
        mid_price=entry_price,
        inventory=inv_count,
        max_inventory=4.0,
        base_spread=0.02,
        gamma=0.08,
        decimals=3
    )
    reservation_price = get_reservation_price(entry_price, inv_count, 4.0, gamma=0.08)

    # 7. Score cuántico (ajuste de confianza)
    quant_boost = 0
    if markov_p > 0.60: quant_boost += 1
    if mc_p > 0.55:     quant_boost += 1
    if weight > 1.10:   quant_boost += 1
    if entry_price <= reservation_price: quant_boost += 1

    quant_confidence = min(10, conf + quant_boost)

    # 8. Filtro Anti-Selección Adversa (Avellaneda-Stoikov):
    # Si el precio exigido por el libro supera ampliamente el ask óptimo del modelo AS,
    # el trade está entrando con spread desfavorable.
    spread_favorable = entry_price <= (opt_ask + 0.02)

    # 9. Aprobación equilibrada:
    #   - arb: edge matemático garantizado -> MC >= 45%
    #   - repricing: sobre-reacción de precio -> MC >= 47% y Markov >= 42%
    #   - liquid: masa crítica y buen precio -> MC >= 48% y Markov >= 45%
    if sig_type == "arb":
        approved = (mc_p >= 0.45) and spread_favorable
    elif sig_type == "repricing":
        approved = (mc_p >= 0.47 and markov_p >= 0.42) and spread_favorable
    else:
        approved = (mc_p >= 0.48 and markov_p >= 0.45) and spread_favorable

    result = {
        **opp,
        "confidence":        quant_confidence,
        "markov_p":          markov_p,
        "mc_prob":           mc_p,
        "kelly_f":           kelly_f,
        "signal_weight":     weight,
        "optimal_bid":       opt_bid,
        "optimal_ask":       opt_ask,
        "reservation_price": reservation_price,
        "quant_approved":    approved,
        "quant_boost":       quant_boost,
    }
    return result

def format_quant_log(opp: dict) -> str:
    res_p = opp.get('reservation_price', opp.get('price', 0))
    return (
        f"[QUANT] {opp.get('type','?'):10} "
        f"Markov={opp.get('markov_p', 0):.0%} "
        f"MC={opp.get('mc_prob', 0):.0%} "
        f"ResP={res_p:.3f} "
        f"Kelly={opp.get('kelly_f', 0):.1%} "
        f"w={opp.get('signal_weight', 1):.2f} "
        f"{'✅ APROBADO' if opp.get('quant_approved') else '❌ RECHAZADO'}"
    )

