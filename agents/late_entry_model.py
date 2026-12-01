"""
Late-Entry Probability Model — Terminal Snipe 5m/15m (POLY-GROK)
================================================================
Idea (patrón tipo NIULAI4): en el último minuto de un mercado Up/Down cripto, la
probabilidad real de que gane el lado que va por delante se puede CALCULAR:

    P(gana lado líder) = Φ( |ln(S/S0)| - basis ) / (σ_seg · √t · mult) )

    S0   = precio de apertura de la vela      S = precio actual
    t    = segundos que faltan                σ_seg = volatilidad por segundo (velas 1s Binance)
    mult = colchón de colas gordas            basis = desfase Binance vs oráculo de resolución

Sólo se compra si   P  -  ask  -  comisión_taker  -  margen  >=  LE_MIN_EDGE.
Todo configurable en config/.env (ver claves LE_*). No usa LLM: decide en milisegundos.
"""
import os, math, time
import requests

BINANCE = "https://api.binance.com/api/v3"
_SIGMA_CACHE = {}   # symbol -> (sigma, ts)

LE_MIN_PROB    = float(os.getenv("LE_MIN_PROB", "0.80"))     # prob. mínima del lado comprado
LE_MIN_EDGE    = float(os.getenv("LE_MIN_EDGE", "0.03"))     # ventaja neta mínima (3 céntimos/share)
LE_SAFETY      = float(os.getenv("LE_SAFETY_MARGIN", "0.01"))
LE_SIGMA_MULT  = float(os.getenv("LE_SIGMA_MULT", "1.30"))   # colas gordas / saltos
LE_BASIS_BPS   = float(os.getenv("LE_BASIS_BPS", "1.5"))     # 1 bp = 0.01 %
LE_MAX_ASK     = float(os.getenv("LE_MAX_ASK", "0.95"))
LE_MIN_ASK     = float(os.getenv("LE_MIN_ASK", "0.50"))
LE_MAX_PROB    = float(os.getenv("LE_MAX_PROB", "0.97"))     # techo: el modelo nunca está "seguro"
LE_MAX_EDGE    = float(os.getenv("LE_MAX_EDGE", "0.15"))     # ventaja demasiado grande = datos desfasados
_SIGMA_FLOOR   = {"BTCUSDT": 0.00003, "ETHUSDT": 0.00004, "SOLUSDT": 0.00006,
                  "XRPUSDT": 0.00006, "BNBUSDT": 0.00004}
_SKIP_LOG_TS = {}  # market_key -> last skip-log ts (ILONMOK C)
_SKIP_LOG_WINDOW = float(os.getenv("LE_SKIP_LOG_WINDOW_S", "60"))

def _should_log_skip(market_key: str) -> bool:
    """Rate-limit: 1 log de skip por mercado y ventana."""
    now = time.time()
    last = _SKIP_LOG_TS.get(market_key, 0.0)
    if now - last >= _SKIP_LOG_WINDOW:
        _SKIP_LOG_TS[market_key] = now
        return True
    return False


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def sigma_per_second(symbol: str, lookback_s: int = 300) -> float:
    """Desv. típica de los log-retornos de 1s en los últimos `lookback_s` segundos (caché 20s)."""
    now = time.time()
    c = _SIGMA_CACHE.get(symbol)
    if c and now - c[1] < 20:
        return c[0]
    floor = _SIGMA_FLOOR.get(symbol, 0.00005)
    try:
        r = requests.get(f"{BINANCE}/klines",
                         params={"symbol": symbol, "interval": "1s", "limit": min(lookback_s, 1000)},
                         timeout=2.0)
        closes = [float(k[4]) for k in r.json()] if r.ok else []
        rets = [math.log(b / a) for a, b in zip(closes, closes[1:]) if a > 0 and b > 0]
        if len(rets) >= 30:
            m = sum(rets) / len(rets)
            sd = math.sqrt(sum((x - m) ** 2 for x in rets) / (len(rets) - 1))
            sigma = max(sd, floor)
            _SIGMA_CACHE[symbol] = (sigma, now)
            return sigma
    except Exception:
        pass
    return floor * 2   # sin datos: asumir el doble del suelo (conservador)


def taker_fee_rate(price: float, token_id: str = None) -> float:
    """Tasa de comisión taker sobre el importe, con el feeSchedule REAL del mercado (agents/fees.py)."""
    from agents.fees import taker_fee_per_share
    return taker_fee_per_share(price, token_id) / max(price, 0.01)


def prob_leader_wins(open_p: float, cur_p: float, rem_sec: float, sigma_s: float,
                     basis_bps: float = None) -> float:
    if open_p <= 0 or cur_p <= 0:
        return 0.5
    b = LE_BASIS_BPS if basis_bps is None else basis_bps
    gap = abs(math.log(cur_p / open_p)) - b / 10000.0
    if gap <= 0:
        return 0.5
    denom = sigma_s * math.sqrt(max(rem_sec, 1.0)) * LE_SIGMA_MULT
    return _norm_cdf(gap / denom)


def evaluate_late_entry(symbol: str, open_p: float, cur_p: float, rem_sec: float,
                        ask_price: float, outcome: str = "", token_id: str = None,
                        basis_bps: float = None) -> dict:
    """Devuelve {ok, prob, edge, fee, sigma, size_factor, why, log_skip}."""
    market_key = str(token_id or f"{symbol}:{outcome}")
    # ILONMOK C: short-circuit asks >= 0.95 (evita spam 0.98–1.00 y trabajo de sigma)
    if ask_price >= 0.95:
        return {
            "ok": False, "prob": 0.0, "edge": 0.0, "fee": 0.0, "sigma": 0.0,
            "size_factor": 0.0,
            "why": f"ask {ask_price:.3f} >= 0.95 (late/no-edge short-circuit)",
            "log_skip": _should_log_skip(market_key + "|ask95"),
        }
    sigma = sigma_per_second(symbol)
    prob = min(prob_leader_wins(open_p, cur_p, rem_sec, sigma, basis_bps), LE_MAX_PROB)
    fee = taker_fee_rate(ask_price, token_id) * ask_price   # comisión REAL por share
    edge = prob - ask_price - fee - LE_SAFETY
    out = {"ok": False, "prob": round(prob, 4), "edge": round(edge, 4),
           "fee": round(fee, 4), "sigma": sigma, "size_factor": 0.0, "log_skip": True}
    if not (LE_MIN_ASK <= ask_price <= LE_MAX_ASK):
        out["why"] = f"ask {ask_price:.3f} fuera de [{LE_MIN_ASK},{LE_MAX_ASK}]"
        out["log_skip"] = _should_log_skip(market_key + "|ask_range")
        return out
    if prob < LE_MIN_PROB:
        out["why"] = f"prob {prob:.3f} < {LE_MIN_PROB}"
        out["log_skip"] = _should_log_skip(market_key + "|prob")
        return out
    if edge < LE_MIN_EDGE:
        out["why"] = f"edge {edge:+.3f} < {LE_MIN_EDGE}"
        out["log_skip"] = _should_log_skip(market_key + "|edge_lo")
        return out
    if edge > LE_MAX_EDGE:
        out["why"] = f"edge {edge:+.3f} > {LE_MAX_EDGE}: el mercado sabe algo (oráculo/latencia) — skip"
        out["log_skip"] = _should_log_skip(market_key + "|edge_hi")
        return out
    # Sizing: fracción de Kelly prudente (1/4) normalizada a 0.3–1.0
    kelly = edge / max(1.0 - ask_price, 0.01)
    out["size_factor"] = round(min(1.0, max(0.3, kelly * 0.25 / 0.10)), 2)
    out["ok"] = True
    out["log_skip"] = True
    out["why"] = f"P={prob:.3f} ask={ask_price:.3f} fee={fee:.4f} edge={edge:+.3f}"
    return out
