"""Risk Manager — Control de riesgos del scalper con Circuit Breaker y Deflated Sharpe"""
import os, time, sqlite3, json, math
from dotenv import load_dotenv
from datetime import datetime

load_dotenv("config/.env", override=True)
_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(_BASE, "data", "scalper.db")

MAX_TRADE_USDC      = float(os.getenv("MAX_TRADE_USDC", "3.0"))
MAX_POSITIONS       = int(os.getenv("MAX_POSITIONS", "4"))        # 4 posiciones simultáneas máximo
MAX_DAILY_LOSS_PCT  = float(os.getenv("MAX_DAILY_LOSS_PCT", "0.15"))
MAX_DAILY_LOSS_USDC = float(os.getenv("MAX_DAILY_LOSS_USDC", "10.0"))
STOP_LOSS_PCT       = float(os.getenv("STOP_LOSS_PCT", "0.07"))   # -7% SL rápido ante giros
TAKE_PROFIT_PCT     = float(os.getenv("TAKE_PROFIT_PCT", "0.06")) # +6% TP scalping activo
MAX_TRADES_PER_HOUR = int(os.getenv("MAX_TRADES_PER_HOUR", "12")) # max 12/hora
MIN_CONFIDENCE      = int(os.getenv("MIN_CONFIDENCE", "7"))       # quant threshold alto
DYNAMIC_TIERS_ENABLED = os.getenv("DYNAMIC_TIERS_ENABLED", "true").lower() in ("true", "1", "yes")

# ── ESCALADO DINÁMICO POR TRAMOS DE CAPITAL (TIERED COMPOUND SYSTEM V2) ──
# Sube el techo de trade y el límite de pérdidas a medida que la cartera crece,
# pero protegiendo siempre contra el riesgo de expiración adversa a 0.00$ en Polymarket.
TIERS_CONFIG = [
    {
        "id": 1,
        "label": "TIER 1 (SEED $0 - $250)",
        "min_balance": 0.0,
        "max_balance": 250.0,
        "max_trade_usdc": 2.75,       # Techo base para cuentas seed ($35), permite comprar 5.1 shares
        "min_trade_pct": 0.025,       # 2.5% del balance
        "max_trade_pct": 0.040,       # 4.0% para alta confianza
        "max_daily_loss": 5.0,        # Stop diario seguro ($5.00)
        "max_positions": 4,
        "hwm_drop_threshold": 0.0
    },
    {
        "id": 2,
        "label": "TIER 2 (GROWTH $250 - $500)",
        "min_balance": 250.0,
        "max_balance": 500.0,
        "max_trade_usdc": 9.00,       # Crecimiento moderado
        "min_trade_pct": 0.020,       # 2.0% del balance
        "max_trade_pct": 0.035,       # 3.5%
        "max_daily_loss": 25.0,       # Stop diario $25
        "max_positions": 4,
        "hwm_drop_threshold": 235.0   # Buffer de histéresis anti-whipsaw ($15)
    },
    {
        "id": 3,
        "label": "TIER 3 (EXPANSION $500 - $1,000)",
        "min_balance": 500.0,
        "max_balance": 1000.0,
        "max_trade_usdc": 18.00,      # Aumento de techo seguro (+25% sobre tramo)
        "min_trade_pct": 0.020,       # 2.0% ($10 - $18 por trade)
        "max_trade_pct": 0.030,       # 3.0% max por posición
        "max_daily_loss": 50.0,       # Techo de pérdidas de $50 (solicitado por usuario)
        "max_positions": 4,
        "hwm_drop_threshold": 475.0   # Si baja de $475 desciende a Tier 2 para proteger
    },
    {
        "id": 4,
        "label": "TIER 4 (QUANT PRO >= $1,000)",
        "min_balance": 1000.0,
        "max_balance": 999999.0,
        "max_trade_usdc": 30.00,      # Techo acotado
        "min_trade_pct": 0.015,       # 1.5%
        "max_trade_pct": 0.025,       # 2.5%
        "max_daily_loss": 65.0,       # Stop diario institucional
        "max_positions": 5,
        "hwm_drop_threshold": 950.0
    }
]


# ── ILONMOK B: risk_multipliers desde data/agent_strategy_config.json ──
_AGENT_CFG_PATH = os.path.join(_BASE, "data", "agent_strategy_config.json")
_agent_risk_cache = {"ts": 0.0, "data": {}}

def load_agent_risk_multipliers(force: bool = False) -> dict:
    """Lee risk_multipliers del JSON del Meta Supervisor / operador. Cache 5s."""
    now = time.time()
    if (not force) and _agent_risk_cache["data"] is not None and (now - _agent_risk_cache["ts"] < 5.0):
        return dict(_agent_risk_cache["data"])
    out = {}
    try:
        if os.path.exists(_AGENT_CFG_PATH):
            with open(_AGENT_CFG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f) or {}
            raw = cfg.get("risk_multipliers") or {}
            for k in ("max_trade_usdc", "max_daily_loss_usdc", "stop_loss_pct", "take_profit_pct"):
                if k in raw and raw[k] is not None:
                    out[k] = float(raw[k])
    except Exception:
        out = {}
    _agent_risk_cache["ts"] = now
    _agent_risk_cache["data"] = out
    return dict(out)

def get_effective_stop_loss_pct() -> float:
    rm = load_agent_risk_multipliers()
    return float(rm["stop_loss_pct"]) if "stop_loss_pct" in rm else float(STOP_LOSS_PCT)

def get_effective_take_profit_pct() -> float:
    rm = load_agent_risk_multipliers()
    return float(rm["take_profit_pct"]) if "take_profit_pct" in rm else float(TAKE_PROFIT_PCT)

def apply_risk_multiplier_caps(tier: dict) -> dict:
    """Aplica techos del JSON sin romper la lógica de tiers (solo puede BAJAR caps)."""
    t = dict(tier)
    rm = load_agent_risk_multipliers()
    if "max_trade_usdc" in rm:
        t["max_trade_usdc"] = min(float(t.get("max_trade_usdc", MAX_TRADE_USDC)), float(rm["max_trade_usdc"]))
    if "max_daily_loss_usdc" in rm:
        t["max_daily_loss"] = min(float(t.get("max_daily_loss", MAX_DAILY_LOSS_USDC)), float(rm["max_daily_loss_usdc"]))
    return t

_tier_state = {
    "current_tier_id": 1,
    "peak_balance": 0.0,
    "last_logged_tier": 0
}

def get_current_tier(usdc_balance: float = None) -> dict:
    """Calcula el tramo correspondiente al balance con protección Ratchet / High Water Mark."""
    global _tier_state
    if not DYNAMIC_TIERS_ENABLED:
        return {
            "id": 0,
            "label": "TIER MANUAL (.ENV)",
            "max_trade_usdc": MAX_TRADE_USDC,
            "min_trade_pct": 0.025,
            "max_trade_pct": 0.040,
            "max_daily_loss": MAX_DAILY_LOSS_USDC,
            "max_positions": MAX_POSITIONS,
            "peak_balance": _tier_state["peak_balance"]
        }

    # Si no se provee un balance nuevo, solo devolver el tier actual sin modificar HWM ni estado
    if usdc_balance is None:
        curr_id = _tier_state["current_tier_id"]
        for t in TIERS_CONFIG:
            if t["id"] == curr_id:
                res = dict(t)
                res["peak_balance"] = _tier_state["peak_balance"]
                return res
        res = dict(TIERS_CONFIG[0])
        res["peak_balance"] = _tier_state["peak_balance"]
        return res

    # Actualizar High Water Mark (pico histórico alcanzado en sesión)
    if usdc_balance > _tier_state["peak_balance"]:
        _tier_state["peak_balance"] = round(usdc_balance, 2)

    # Determinar Tier aplicando umbral de caída anti-whipsaw
    selected_tier = TIERS_CONFIG[0]
    for tier in TIERS_CONFIG:
        if usdc_balance >= tier["min_balance"]:
            selected_tier = tier
        elif _tier_state["current_tier_id"] == tier["id"] and usdc_balance >= tier["hwm_drop_threshold"]:
            selected_tier = tier

    # Registrar en logs si ocurre una transición de nivel
    if selected_tier["id"] != _tier_state["last_logged_tier"]:
        direction = "[+] ASCENSO DE NIVEL" if selected_tier["id"] > _tier_state["last_logged_tier"] else "[-] AJUSTE PREVENTIVO"
        try:
            print(f"\n  [CAPITAL TIER V2] {direction} -> {selected_tier['label']}")
            print(f"  [CAPITAL TIER V2] Balance: ${usdc_balance:.2f} (Pico: ${_tier_state['peak_balance']:.2f}) | "
                  f"Max Trade: ${selected_tier['max_trade_usdc']:.2f} | Stop Diario: -${selected_tier['max_daily_loss']:.2f}\n")
        except Exception:
            pass
        _tier_state["last_logged_tier"] = selected_tier["id"]

    _tier_state["current_tier_id"] = selected_tier["id"]
    res = dict(selected_tier)
    res["peak_balance"] = _tier_state["peak_balance"]
    return res

def get_tier_status(usdc_balance: float = None) -> dict:
    """Devuelve resumen estructurado del nivel actual para dashboards y monitorización."""
    tier = apply_risk_multiplier_caps(get_current_tier(usdc_balance))
    return {
        "enabled": DYNAMIC_TIERS_ENABLED,
        "current_tier": tier["label"],
        "tier_id": tier["id"],
        "max_trade_usdc": tier["max_trade_usdc"],
        "max_daily_loss": tier["max_daily_loss"],
        "max_positions": tier.get("max_positions", MAX_POSITIONS),
        "peak_balance": _tier_state["peak_balance"],
        "stop_loss_pct": get_effective_stop_loss_pct(),
        "take_profit_pct": get_effective_take_profit_pct(),
        "risk_multipliers": load_agent_risk_multipliers(),
    }

# ── CIRCUIT BREAKER / KILL-SWITCH PREVENTIVO ────────────────────────
MAX_CONSECUTIVE_LOSSES    = int(os.getenv("MAX_CONSECUTIVE_LOSSES", "3"))
CIRCUIT_BREAKER_COOLDOWN  = int(os.getenv("CIRCUIT_BREAKER_COOLDOWN", "1800")) # 30 min pausa preventiva
MAX_SESSION_DRAWDOWN_PCT  = float(os.getenv("MAX_SESSION_DRAWDOWN_PCT", "0.15")) # 15% drawdown

_circuit_breaker = {
    "active": False,
    "reason": "",
    "tripped_at": 0,
    "cooldown_seconds": CIRCUIT_BREAKER_COOLDOWN,
    "consecutive_losses": 0,
    "peak_balance": 0.0
}

def trip_circuit_breaker(reason: str):
    global _circuit_breaker
    _circuit_breaker["active"] = True
    _circuit_breaker["reason"] = reason
    _circuit_breaker["tripped_at"] = int(time.time())
    print(f"\n  [CIRCUIT BREAKER] 🚨 ACTIVADO: {reason} | Pausa preventiva de {_circuit_breaker['cooldown_seconds']//60} min.")

def reset_circuit_breaker():
    global _circuit_breaker
    _circuit_breaker["active"] = False
    _circuit_breaker["reason"] = ""
    _circuit_breaker["tripped_at"] = 0
    _circuit_breaker["consecutive_losses"] = 0
    print(f"  [CIRCUIT BREAKER] 🟢 Desarmado y restablecido a modo activo.")

def is_circuit_breaker_active() -> tuple[bool, str]:
    global _circuit_breaker
    if not _circuit_breaker["active"]:
        return False, ""
    elapsed = time.time() - _circuit_breaker["tripped_at"]
    if elapsed >= _circuit_breaker["cooldown_seconds"]:
        print(f"  [CIRCUIT BREAKER] ⏳ Cooldown finalizado ({elapsed//60:.0f} min). Reanudando operaciones.")
        reset_circuit_breaker()
        return False, ""
    remaining = int(_circuit_breaker["cooldown_seconds"] - elapsed)
    return True, f"{_circuit_breaker['reason']} (restante: {remaining//60}m {remaining%60}s)"

def get_circuit_breaker_status() -> dict:
    active, reason = is_circuit_breaker_active()
    return {
        "active": active,
        "reason": reason,
        "consecutive_losses": _circuit_breaker["consecutive_losses"],
        "max_consecutive": MAX_CONSECUTIVE_LOSSES,
        "cooldown_remaining": int(max(0, _circuit_breaker["tripped_at"] + _circuit_breaker["cooldown_seconds"] - time.time())) if active else 0
    }

# ── BAILEY & LÓPEZ DE PRADO DEFLATED SHARPE RATIO (DSR) ─────────────
def norm_cdf(x: float) -> float:
    """CDF de distribución normal estándar en Python puro (100% libre de dependencias)."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))

def norm_ppf(p: float) -> float:
    """Función cuantil (inversa de CDF normal) mediante aproximación de Acklam."""
    if p <= 0.0:
        return -999.0
    if p >= 1.0:
        return 999.0
    a = [-3.969683028665376e+01,  2.209460984245205e+02,
         -2.759285104469687e+02,  1.383577518672690e+02,
         -3.066479806614716e+01,  2.506628277459239e+00]
    b = [-5.447609879822406e+01,  1.615858368580409e+02,
         -1.556989798598866e+02,  6.680131188771972e+01,
         -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01,
         -2.400758277161838e+00, -2.549732539343734e+00,
          4.374664141464968e+00,  2.938163982698783e+00]
    d = [ 7.784695709041462e-03,  3.224671290700398e-01,
          2.445134137142996e+00,  3.754408661907416e+00]
    if p < 0.02425:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / \
               ((((d[0]*q + d[1])*q + d[2])*q + d[3])*q + 1.0)
    elif p <= 0.97575:
        q = p - 0.5
        r = q * q
        return (((((a[0]*r + a[1])*r + a[2])*r + a[3])*r + a[4])*r + a[5])*q / \
               (((((b[0]*r + b[1])*r + b[2])*r + b[3])*r + b[4])*r + 1.0)
    else:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        return -(((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / \
                ((((d[0]*q + d[1])*q + d[2])*q + d[3])*q + 1.0)

def deflated_sharpe(sharpe: float, n_trials: int, n_obs: int, skew: float = 0.0, kurtosis: float = 3.0) -> dict:
    """Calcula el Deflated Sharpe Ratio (DSR) de Marcos López de Prado y David Bailey."""
    if n_trials <= 1 or n_obs < 3 or sharpe <= 0:
        return {
            'deflated_sharpe': 0.0,
            'expected_max_noise': 0.0,
            'verdict': 'ACCUMULATING'
        }
    euler = 0.5772156649
    expected_max = (
        (1 - euler) * norm_ppf(1 - 1.0 / n_trials)
        + euler * norm_ppf(1 - 1.0 / (n_trials * math.e))
    )
    denom = math.sqrt(
        max(1e-6, 1 - skew * sharpe + ((kurtosis - 1) / 4.0) * (sharpe ** 2))
    )
    dsr = norm_cdf((sharpe - expected_max) * math.sqrt(max(1, n_obs - 1)) / denom)
    
    verdict = 'PROVEN EDGE' if dsr > 0.95 else ('BORDERLINE' if dsr > 0.80 else 'NOISE')
    return {
        'deflated_sharpe': round(dsr, 3),
        'expected_max_noise': round(expected_max, 2),
        'verdict': verdict
    }

def calculate_quant_health(usdc_balance: float = None) -> dict:
    """Calcula métricas estadísticas institucionales de scalper.db"""
    try:
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute("SELECT pnl_usdc, size_usdc FROM trades WHERE status='closed' ORDER BY close_time ASC").fetchall()
        conn.close()
    except Exception:
        rows = []

    n_obs = len(rows)
    cb_status = get_circuit_breaker_status()
    if n_obs < 3:
        return {
            "n_obs": n_obs,
            "sharpe": 0.0,
            "deflated_sharpe": 0.0,
            "expected_max_noise": 0.0,
            "verdict": "ACCUMULATING (N<3)",
            "win_rate": 0.0,
            "consecutive_losses": _circuit_breaker["consecutive_losses"],
            "circuit_breaker": cb_status,
            "tier": get_tier_status(usdc_balance)
        }

    returns = []
    wins = 0
    total_pnl = 0.0
    for pnl, sz in rows:
        pnl = float(pnl or 0.0)
        sz = max(float(sz or 2.0), 0.5)
        total_pnl += pnl
        if pnl > 0:
            wins += 1
        returns.append(pnl / sz)

    mean_r = sum(returns) / n_obs
    variance = sum((r - mean_r) ** 2 for r in returns) / max(1, n_obs - 1)
    std_r = math.sqrt(variance) if variance > 0 else 0.001

    ann_factor = math.sqrt(365 * 12)  # rotación intradiaria
    sharpe = round((mean_r / std_r) * ann_factor, 2) if std_r > 0 else 0.0

    # Deflated Sharpe con 50 ensayos estimados de screening
    dsr_data = deflated_sharpe(sharpe, n_trials=50, n_obs=n_obs)
    win_rate = round((wins / n_obs) * 100, 1)

    return {
        "n_obs": n_obs,
        "sharpe": sharpe,
        "deflated_sharpe": dsr_data["deflated_sharpe"],
        "expected_max_noise": dsr_data["expected_max_noise"],
        "verdict": dsr_data["verdict"],
        "win_rate": win_rate,
        "total_pnl": round(total_pnl, 2),
        "consecutive_losses": _circuit_breaker["consecutive_losses"],
        "circuit_breaker": cb_status,
        "tier": get_tier_status(usdc_balance)
    }

# ── Blacklist de mercados perdedores ─────────────────────────────
_blacklist: dict = {}   # token_id → timestamp de bloqueo
BLACKLIST_HOURS = 24

def add_to_blacklist(token_id: str, reason: str = ""):
    _blacklist[token_id] = int(time.time())
    print(f"  [Blacklist] ⛔ {token_id[:20]}... bloqueado 24h — {reason}")

def is_blacklisted(token_id: str) -> bool:
    ts = _blacklist.get(token_id, 0)
    if ts and (int(time.time()) - ts) < BLACKLIST_HOURS * 3600:
        return True
    if token_id in _blacklist:
        del _blacklist[token_id]
    return False

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""CREATE TABLE IF NOT EXISTS trades (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp INTEGER, token_id TEXT, market TEXT,
        side TEXT, outcome TEXT, outcome_index INTEGER,
        entry_price REAL, size_usdc REAL, size_shares REAL,
        confidence INTEGER, status TEXT DEFAULT 'open',
        stop_loss REAL, take_profit REAL,
        exit_price REAL, pnl_usdc REAL DEFAULT 0,
        close_time INTEGER, close_reason TEXT
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS performance (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT, total_trades INTEGER, wins INTEGER,
        losses INTEGER, winrate REAL, pnl_usdc REAL
    )""")
    conn.commit()
    conn.close()

def get_open_positions():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT * FROM trades WHERE status='open' ORDER BY timestamp DESC"
    ).fetchall()
    conn.close()
    cols = ["id","timestamp","token_id","market","side","outcome","outcome_index",
            "entry_price","size_usdc","size_shares","confidence","status",
            "stop_loss","take_profit","exit_price","pnl_usdc","close_time","close_reason"]
    return [dict(zip(cols, r)) for r in rows]

def count_open():
    return len(get_open_positions())

def get_trades_last_hour():
    conn = sqlite3.connect(DB_PATH)
    cutoff = int(time.time()) - 3600
    n = conn.execute(
        "SELECT COUNT(*) FROM trades WHERE timestamp >= ?", (cutoff,)
    ).fetchone()[0]
    conn.close()
    return n

def get_daily_pnl():
    conn = sqlite3.connect(DB_PATH)
    # Usar date(..., 'unixepoch', 'localtime') para coincidir exactamente con el día local de la máquina
    row = conn.execute(
        "SELECT SUM(pnl_usdc) FROM trades WHERE status='closed' AND date(close_time, 'unixepoch', 'localtime') = date('now', 'localtime')"
    ).fetchone()
    conn.close()
    return float(row[0] or 0)

def can_trade(confidence: int, usdc_balance: float, token_id: str = "", strategy: str = "scalper") -> tuple:
    """Verifica si se puede abrir un trade con protección activa de Circuit Breaker y Tiers dinámicos. Retorna (bool, razon)"""
    # 0. Verificación prioritaria de Circuit Breaker
    cb_active, cb_reason = is_circuit_breaker_active()
    if cb_active:
        return False, f"CIRCUIT BREAKER: {cb_reason}"

    tier = apply_risk_multiplier_caps(get_current_tier(usdc_balance))
    max_positions_allowed = tier.get("max_positions", MAX_POSITIONS)

    if confidence < MIN_CONFIDENCE:
        return False, f"Confianza {confidence} < mínima {MIN_CONFIDENCE}"
    if count_open() >= max_positions_allowed:
        return False, f"Máximo de posiciones ({max_positions_allowed} en {tier['label']}) alcanzado"
    # El Resolution Sniper, Lead-Lag Arbitrage y Crypto 5M tienen cupo prioritario
    if strategy not in ("sniper", "crypto", "lead_lag", "arbitrage") and get_trades_last_hour() >= MAX_TRADES_PER_HOUR:
        return False, f"Máximo de trades por hora ({MAX_TRADES_PER_HOUR})"
    if usdc_balance < 1.5:
        return False, f"USDC insuficiente ({usdc_balance:.2f})"
    if token_id and is_blacklisted(token_id):
        return False, f"Token en blacklist 24h"
    daily_pnl = get_daily_pnl()
    
    # Límite de pérdida diaria calculado dinámicamente según el tramo de capital actual
    max_loss = tier["max_daily_loss"] if DYNAMIC_TIERS_ENABLED else max(usdc_balance * MAX_DAILY_LOSS_PCT, MAX_DAILY_LOSS_USDC)
    if daily_pnl <= -max_loss:
        trip_circuit_breaker(f"Pérdida diaria máxima alcanzada ({daily_pnl:.2f} <= -{max_loss:.2f} USDC en {tier['label']})")
        return False, f"Pérdida diaria máxima alcanzada ({daily_pnl:.2f} USDC <= -{max_loss:.2f})"
    return True, "OK"

def calculate_position(confidence: int, usdc_balance: float, price: float = 0.40) -> float:
    """
    Sizing cuantitativo dinámico con interés compuesto (Compound Growth) por Tramos (Tiers):
    - Escala el tamaño de cada trade a medida que el balance de la cuenta crece.
    - Asigna porcentaje prudente del balance según confianza y tier actual.
    - Garantiza cumplir con el mínimo de 5.1 shares requerido por el CLOB de Polymarket y suelo de $2.0 USDC.
    - Respeta el techo del Tier actual para prevenir el riesgo de pérdidas severas ante expiraciones adversas a $0.00.
    - ILONMOK B: risk_multipliers del JSON pueden BAJAR max_trade / usar SL efectivo.
    """
    tier = apply_risk_multiplier_caps(get_current_tier(usdc_balance))
    sl_pct = get_effective_stop_loss_pct()

    # 1. Asignación proporcional por nivel de confianza (entre min_trade_pct y max_trade_pct del Tier)
    conf = max(6, min(int(confidence), 10))
    min_pct = tier.get("min_trade_pct", 0.020)
    max_pct = tier.get("max_trade_pct", 0.035)
    pct_allocation = min_pct + (conf - 6) * ((max_pct - min_pct) / 4.0)
    compound_size = usdc_balance * pct_allocation

    # 2. Control de riesgo por distancia de stop-loss (riesgo máx 2.5% de balance)
    target_risk_usdc = usdc_balance * 0.025
    risk_based_size = target_risk_usdc / max(sl_pct, 0.05)

    # 3. Combinar modelo compuesto con modelo de riesgo
    base_size = max(compound_size, risk_based_size)

    # 4. Mínimos obligatorios del CLOB (5.1 shares) y suelo de $2.0 USDC
    min_for_shares = round(5.1 * max(price, 0.01), 2)
    amount = max(base_size, min_for_shares, 1.0)

    # 5. Techo dinámico del Tier actual (cap JSON puede bajarlo, p.ej. 2.5)
    tier_cap = tier.get("max_trade_usdc", MAX_TRADE_USDC)
    # Si el JSON fija un techo explícito, no forzar subida por min_for_shares por encima de ese techo
    rm = load_agent_risk_multipliers()
    if "max_trade_usdc" in rm:
        tier_cap = min(tier_cap, float(rm["max_trade_usdc"]))
    else:
        tier_cap = max(tier_cap, min_for_shares)
    amount = min(amount, tier_cap, usdc_balance)
    return round(amount, 2)

def open_trade(token_id: str, market: str, side: str, outcome: str,
               outcome_index: int, entry_price: float, size_usdc: float,
               size_shares: float, confidence: int,
               custom_tp: float = None, custom_sl: float = None) -> int:
    conn_check = sqlite3.connect(DB_PATH)
    dup = conn_check.execute(
        "SELECT id FROM trades WHERE token_id=? AND status='open' LIMIT 1", (token_id,)
    ).fetchone()
    conn_check.close()
    if dup and token_id and token_id != "ai_signal" and not token_id.startswith("sim_"):
        print(f"  [Risk] ⛔ Duplicado bloqueado: token {token_id[:20]}... ya abierto (#{dup[0]})")
        return -1
    
    if custom_tp is not None:
        tp = custom_tp
    else:
        tp = entry_price * (1 + get_effective_take_profit_pct())

    if custom_sl is not None:
        sl = custom_sl
    else:
        sl = entry_price * (1 - get_effective_stop_loss_pct())
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute("""INSERT INTO trades
        (timestamp, token_id, market, side, outcome, outcome_index,
         entry_price, size_usdc, size_shares, confidence, stop_loss, take_profit)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (int(time.time()), token_id, market, side, outcome, outcome_index,
         entry_price, size_usdc, size_shares, confidence, sl, tp))
    conn.commit()
    conn.close()
    return cur.lastrowid

def record_partial_close(trade_id: int, sold_shares: float, cost_usdc: float,
                         exit_price: float, reason: str, pnl: float):
    """FIX 2026-11-05: registra la parte vendida como trade cerrado y deja el resto ABIERTO
    con shares/coste reducidos. Antes se cerraba todo con PnL = cobrado parcial - coste total."""
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute("""SELECT timestamp, token_id, market, side, outcome, outcome_index,
        entry_price, confidence, stop_loss, take_profit FROM trades WHERE id=?""", (trade_id,)).fetchone()
    if row:
        conn.execute("""INSERT INTO trades (timestamp, token_id, market, side, outcome, outcome_index,
            entry_price, size_usdc, size_shares, confidence, status, stop_loss, take_profit,
            exit_price, pnl_usdc, close_time, close_reason)
            VALUES (?,?,?,?,?,?,?,?,?,?,'closed',?,?,?,?,?,?)""",
            (row[0], row[1], row[2], row[3], row[4], row[5], row[6], cost_usdc, sold_shares,
             row[7], row[8], row[9], exit_price, pnl, int(time.time()),
             f"{reason} [PARCIAL de #{trade_id}]"))
        conn.execute("""UPDATE trades SET size_shares = MAX(size_shares - ?, 0),
            size_usdc = MAX(size_usdc - ?, 0) WHERE id=?""", (sold_shares, cost_usdc, trade_id))
        conn.commit()
    conn.close()


def close_trade(trade_id: int, exit_price: float, reason: str, pnl: float):
    global _circuit_breaker
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""UPDATE trades SET status='closed', exit_price=?,
        pnl_usdc=?, close_time=?, close_reason=? WHERE id=?""",
        (exit_price, pnl, int(time.time()), reason, trade_id))
    conn.commit()

    # Control de racha para Circuit Breaker
    if pnl < 0:
        _circuit_breaker["consecutive_losses"] += 1
        print(f"  [Risk] ⚠️ Trade perdedor #{trade_id} ({pnl:+.2f} USDC). Racha de pérdidas: {_circuit_breaker['consecutive_losses']}/{MAX_CONSECUTIVE_LOSSES}")
        if _circuit_breaker["consecutive_losses"] >= MAX_CONSECUTIVE_LOSSES:
            trip_circuit_breaker(f"{MAX_CONSECUTIVE_LOSSES} pérdidas consecutivas registradas")
    elif pnl > 0:
        _circuit_breaker["consecutive_losses"] = 0

    row = conn.execute("SELECT token_id, entry_price, size_usdc FROM trades WHERE id=?",
                       (trade_id,)).fetchone()
    conn.close()
    if row and pnl < 0:
        token_id, entry, size_usdc = row
        loss_pct = abs(pnl) / max(size_usdc, 0.01) * 100
        if loss_pct >= 15 and token_id:
            add_to_blacklist(token_id, f"Pérdida {loss_pct:.1f}%")

def update_trailing_stop(current_prices: dict, positions: list):
    """Actualiza trailing stop para posiciones abiertas"""
    for pos in positions:
        token_id = pos.get("token_id", "")
        if not token_id or token_id == "dry_run":
            continue
        current = current_prices.get(token_id)
        if not current:
            continue
        entry = pos["entry_price"]
        gain = (current - entry) / entry if entry > 0 else 0
        current_sl = pos.get("stop_loss", entry * (1 - get_effective_stop_loss_pct()))

        new_sl = current_sl
        if gain >= 0.045:
            new_sl = max(current_sl, entry * 1.025)
        elif gain >= 0.030:
            new_sl = max(current_sl, entry * 1.002)

        if new_sl > current_sl:
            conn = sqlite3.connect(DB_PATH)
            conn.execute("UPDATE trades SET stop_loss=? WHERE id=?", (round(new_sl, 6), pos["id"]))
            conn.commit()
            conn.close()
            print(f"  [Trailing] #{pos['id']} SL movido: {current_sl:.4f} → {new_sl:.4f}")

init_db()
