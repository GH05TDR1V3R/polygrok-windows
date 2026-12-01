"""Polymarket Scalper — Motor Principal Copy-Trading"""
import sys, os, time, json, sqlite3, random, requests, functools
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
os.chdir(os.path.dirname(__file__))

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

# Forzar flush en cada print
print = functools.partial(print, flush=True)

# ── LOG A FICHERO (2026-11-05): copia toda la salida de consola en logs/scalper.log ──
class _Tee:
    """ILONMOK C: un solo handle compartido al fichero de log; errores de escritura visibles."""
    _shared_file = None
    _shared_path = None
    _write_errors = 0

    def __init__(self, stream, path, max_bytes=20 * 1024 * 1024):
        self.stream = stream
        self.path = path
        self.max_bytes = max_bytes
        self._bol = True
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if _Tee._shared_file is None or _Tee._shared_path != path or getattr(_Tee._shared_file, "closed", True):
            if _Tee._shared_file is not None:
                try:
                    if not _Tee._shared_file.closed:
                        _Tee._shared_file.close()
                except Exception:
                    pass
            _Tee._shared_file = open(path, "a", encoding="utf-8", errors="replace")
            _Tee._shared_path = path
        self.f = _Tee._shared_file

    def write(self, data):
        try:
            self.stream.write(data)
        except Exception:
            pass
        try:
            f = _Tee._shared_file
            if f is None or getattr(f, "closed", True):
                _Tee._shared_file = open(self.path, "a", encoding="utf-8", errors="replace")
                _Tee._shared_path = self.path
                f = _Tee._shared_file
                self.f = f
            if f.tell() > self.max_bytes:
                try:
                    f.close()
                except Exception as e:
                    sys.__stderr__.write(f"[Tee] close-on-rotate error: {e}\n")
                try:
                    os.replace(self.path, self.path + ".1")
                except Exception as e:
                    sys.__stderr__.write(f"[Tee] rotate error: {e}\n")
                _Tee._shared_file = open(self.path, "a", encoding="utf-8", errors="replace")
                _Tee._shared_path = self.path
                f = _Tee._shared_file
                self.f = f
            out = []
            for part in str(data).splitlines(True):
                if self._bol:
                    out.append(time.strftime("[%H:%M:%S] "))
                out.append(part)
                self._bol = part.endswith("\n")
            f.write("".join(out))
            f.flush()
        except Exception as e:
            _Tee._write_errors += 1
            if _Tee._write_errors <= 5 or (_Tee._write_errors % 50 == 0):
                try:
                    sys.__stderr__.write(f"[Tee] log write error #{_Tee._write_errors}: {e}\n")
                except Exception:
                    pass

    def flush(self):
        try:
            self.stream.flush()
        except Exception as e:
            try:
                sys.__stderr__.write(f"[Tee] stream flush error: {e}\n")
            except Exception:
                pass
        try:
            f = _Tee._shared_file
            if f is not None and not getattr(f, "closed", True):
                f.flush()
        except Exception as e:
            _Tee._write_errors += 1
            try:
                sys.__stderr__.write(f"[Tee] file flush error #{_Tee._write_errors}: {e}\n")
            except Exception:
                pass

    def __getattr__(self, name):
        return getattr(self.stream, name)

if os.getenv("LOG_TO_FILE", "true").lower() in ("true", "1", "yes"):
    _log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "scalper.log")
    # stdout y stderr comparten UN solo handle de fichero (_Tee._shared_file)
    sys.stdout = _Tee(sys.stdout, _log_path)
    sys.stderr = _Tee(sys.stderr, _log_path)
    print(f"\n===== POLY-GROK arrancado {time.strftime('%Y-%m-%d %H:%M:%S')} =====")

# ── Anti-DPI Proxy Bypass (Spanish ISP MasOrange / Movistar DPI) ──
def _ensure_dpi_proxy():
    import socket, subprocess
    proxy_url = "socks5h://127.0.0.1:1080"
    try:
        s = socket.create_connection(("127.0.0.1", 1080), timeout=0.5)
        s.close()
    except Exception:
        bin_name = "ciadpi.exe" if sys.platform == "win32" else "ciadpi"
        bin_path = os.path.join(os.path.dirname(__file__), "bin", bin_name)
        if os.path.exists(bin_path):
            if sys.platform == "win32":
                subprocess.Popen([bin_path, "--ip", "127.0.0.1", "--port", "1080"] + os.getenv("CIADPI_ARGS", "-o 1+s -q 1").split(),
                                 creationflags=0x08000000)
            else:
                subprocess.Popen([bin_path, "--ip", "127.0.0.1", "--port", "1080"] + os.getenv("CIADPI_ARGS", "-o 1+s -q 1").split() + ["-D"])
            time.sleep(0.8)

    try:
        s = socket.create_connection(("127.0.0.1", 1080), timeout=0.5)
        s.close()
        os.environ["HTTP_PROXY"] = proxy_url
        os.environ["HTTPS_PROXY"] = proxy_url
        os.environ["ALL_PROXY"] = proxy_url
        os.environ["NO_PROXY"] = "api.telegram.org,telegram.org,127.0.0.1,localhost"
    except Exception:
        pass

_ensure_dpi_proxy()

from agents import whale_monitor, risk_manager, grok_agent
from agents.ai_trader import run as ai_run
from agents.crypto_trader import run as crypto_run
from agents.resolution_sniper import scan_resolution_snipes
from agents.weather_sniper import run as weather_run
from agents.micro_arbitrage import run as micro_arb_run
from agents.lp_house_maker import run as lp_house_run
from agents.smart_wallet_spy import run as wallet_spy_run
from agents.skeptic_filter import audit_trade as skeptic_audit
from agents.telegram_agent import send_trade_alert, send_status_report, send_startup, send_critical_alert, send_daily_report
from agents.telegram_bot import start_telegram_bot_thread, is_bot_paused
from agents.redeemer import run_auto_redeem

# ── Config ───────────────────────────────────────────────────
CYCLE_SECONDS = 1   # ciclo cada 1s — velocidad del video
DRY_RUN = os.getenv("DRY_RUN", "true").lower() == "true"   # 🧪 DRY RUN por defecto

# ── Activación de Motores ─────────────────────────────────────
ENABLE_RESOLUTION_SNIPER = os.getenv("ENABLE_RESOLUTION_SNIPER", "true").lower() == "true"
ENABLE_CRYPTO5M          = os.getenv("ENABLE_CRYPTO5M", "false").lower() == "true"
ENABLE_WHALE_COPY        = os.getenv("ENABLE_WHALE_COPY", "true").lower() == "true"
ENABLE_NEWS_EDGE         = os.getenv("ENABLE_NEWS_EDGE", "true").lower() == "true"
ENABLE_WEATHER_SNIPER    = os.getenv("ENABLE_WEATHER_SNIPER", "true").lower() == "true"
ENABLE_MICRO_ARB         = os.getenv("ENABLE_MICRO_ARB", "true").lower() == "true"
ENABLE_LP_HOUSE          = os.getenv("ENABLE_LP_HOUSE", "true").lower() == "true"
ENABLE_SMART_SPY         = os.getenv("ENABLE_SMART_SPY", "true").lower() == "true"
ENABLE_LEAD_LAG_ARB      = os.getenv("ENABLE_LEAD_LAG_ARB", "true").lower() == "true"

try:
    from agents.toroidal_router import get_toroidal_core
    toroidal_core = get_toroidal_core()
    print("  [ToroidalCore] 🐙 JEV Toroidal Assembly activo (8 Lanes, Closed Flux Path)")
except Exception as _tr_init_err:
    print(f"  [ToroidalCore] ⚠️ No se pudo inicializar: {_tr_init_err}")
    toroidal_core = None


def get_agent_risk_multipliers_for_status() -> dict:
    """ILONMOK B: expone risk_multipliers del JSON vía risk_manager (mismo path que is_strategy_enabled)."""
    try:
        return risk_manager.load_agent_risk_multipliers()
    except Exception:
        return {}

def is_strategy_enabled(strategy_key: str, fallback: bool = True) -> bool:
    """Consulta la configuración dinámica adaptada por el Meta Supervisor en tiempo real."""
    try:
        from agents.meta_supervisor import load_strategy_config
        cfg = load_strategy_config()
        active = cfg.get("active_strategies", {})
        if strategy_key in active:
            return bool(active[strategy_key])
    except Exception:
        pass
    return fallback

ai_cycle_counter        = 0   # monótono (Meta Supervisor %300, health, learning)
megabrain_cycle_counter = 0   # periodo Path B (~15 ciclos); NO resetear ai_cycle_counter
whale_cycle_counter     = 0
whale_track_counter     = 0
crypto_cycle_counter    = 0
sniper_cycle_counter    = 0
lead_lag_cycle_counter  = 0
news_cycle_counter      = 0
weather_cycle_counter   = 0
micro_arb_cycle_counter = 0
lp_house_cycle_counter  = 0
spy_cycle_counter       = 0
merge_cycle_counter     = 0
status_counter          = 0
exit_counter            = 0
_last_daily_report      = 0   # timestamp del último reporte diario


# ── Cache de precios para exits ──────────────────────────────
_price_cache = {}
_clob_price_cache = {}   # token_id -> (price, timestamp)  — TTL 5s

_balance_cache = {"value": 40.41, "ts": 0}

def get_usdc_balance() -> float:
    """Balance USDC real desde Polymarket CLOB autenticado.

    CRITICO: NO leer RPC on-chain — la wallet EOA solo tiene (your wallet balance),
    los fondos reales estan en el deposit wallet del CLOB.
    Solo el CLOB autenticado devuelve el balance real.
    """
    import time as _time
    now = _time.time()
    if now - _balance_cache["ts"] < 10:
        return _balance_cache["value"]

    # En DRY_RUN usar balance simulado para no bloquear por fondos reales
    if DRY_RUN:
        _balance_cache["value"] = 100.0
        _balance_cache["ts"]    = now
        return 100.0

    usdc = -1.0

    # 1. Intentar CLOB autenticado (unica fuente precisa — deposit wallet)
    try:
        from agents.executor import get_clob_balance
        usdc = get_clob_balance()
        if usdc >= 0:
            print(f"  [Balance] CLOB: ${usdc:.2f} USDC")
    except Exception as e:
        print(f"  [Balance] CLOB error: {e}")

    # 2. Consultar tambien el saldo de deposito on-chain en Polygon (deposit wallet)
    onchain_dep = 0.0
    try:
        import json
        dep_w = os.getenv("POLY_DEPOSIT_WALLET", "0x0000000000000000000000000000000000000000")
        data = "0x70a08231" + dep_w.lower().replace("0x", "").zfill(64)
        # Official Circle native USDC on Polygon PoS (public token contract)
        payload = json.dumps({"jsonrpc":"2.0","method":"eth_call","params":[{"to":"0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359","data":data},"latest"],"id":1})
        r_rpc = requests.post("https://polygon.rpc.thirdweb.com", data=payload, headers={"Content-Type":"application/json"}, timeout=3)
        if r_rpc.ok:
            onchain_dep = round(int(r_rpc.json().get("result","0x0"), 16) / 1e6, 2)
    except Exception:
        pass

    total_wallet = round((usdc if usdc >= 0 else 0.0) + onchain_dep, 2)
    if total_wallet > 0:
        usdc = total_wallet
        print(f"  [Balance] Total Cartera Polymarket: ${usdc:.2f} USDC (On-Chain Deposito: ${onchain_dep:.2f})")

    # 3. Si ambos fallaron, conservar ultimo valor conocido
    if usdc < 0:
        usdc = _balance_cache["value"]
        print(f"  [Balance] Balance fallo — manteniendo ultimo conocido: ${usdc:.2f}")

    _balance_cache["value"] = round(usdc, 2)
    _balance_cache["ts"] = now
    return _balance_cache["value"]


def fetch_current_price(token_id: str) -> float | None:
    """Obtiene precio actual via CLOB API — con caché 5s para no saturar en ciclos de 1s"""
    now = time.time()
    cached = _clob_price_cache.get(token_id)
    if cached and (now - cached[1]) < 5:
        return cached[0]
    # 0. WebSocket en tiempo real (agents/ws_feeds.py): mejor BID al instante si está fresco
    try:
        from agents import ws_feeds
        top = ws_feeds.get_top(token_id, max_age=3.0)
        if top and top[0]:
            _clob_price_cache[token_id] = (top[0], now)
            return top[0]
    except Exception:
        pass
    try:
        # 1. FIX 2026-11-05: /price side=BUY devuelve el MEJOR BID (lo que cobras al vender).
        #    Antes usaba side=sell = MEJOR ASK -> sobrevaloraba posiciones (TP falsos, SL tardíos).
        r = requests.get(
            f"https://clob.polymarket.com/price?token_id={token_id}&side=buy",
            timeout=3)
        if r.ok:
            price = float(r.json().get("price", 0))
            if price > 0:
                _clob_price_cache[token_id] = (price, now)
                return price
        # 2. Fallback a midpoint si el orderbook no tiene bid pero está activo
        r_mid = requests.get(
            f"https://clob.polymarket.com/midpoint?token_id={token_id}",
            timeout=3)
        if r_mid.ok:
            mid = float(r_mid.json().get("mid", 0))
            if mid > 0:
                _clob_price_cache[token_id] = (mid, now)
                return mid
    except:
        pass
    return None

# ═══════════════════════════════════════════════════════════════
# AUTO-EXITS (frenético — revisa cada ciclo)
# ═══════════════════════════════════════════════════════════════

def _sell_position(pos: dict, exit_price: float, reason: str):
    """
    Coloca SELL en CLOB con reintentos inteligentes.
    FIX 1: Si hay error de allowance → re-aprobar y reintentar.
    FIX 3: Si no hay liquidez al precio exacto → reintentar con precio 5% menor (market sell).
    """
    from agents.executor import place_sell_order, setup_approvals
    from agents.sell_logger import log_sell_attempt, log_sell_summary

    token_id    = pos.get("token_id", "")
    size_shares = pos.get("size_shares", 0)
    size_usdc   = pos.get("size_usdc", 0)
    outcome     = pos.get("outcome", "?")
    trade_id    = pos.get("id", 0)

    # Fix #3 — precio mínimo de salida: no vender por debajo de 0.03
    MIN_EXIT_PRICE = 0.03
    if exit_price < MIN_EXIT_PRICE and not DRY_RUN:
        print(f"  [Exit] ⛔ Precio de salida ${exit_price:.3f} < mínimo ${MIN_EXIT_PRICE} — skip")
        return 0

    # DRY RUN — simular con slippage realista (1.5% coste real estimado de Polymarket)
    if not token_id or size_shares <= 0 or DRY_RUN:
        # FIX 2026-11-05: simulación contra el libro REAL (bids) + comisión taker de entrada y salida.
        # Antes: vendía al ASK menos 1.5% -> la simulación salía en verde y la cuenta real en rojo.
        from agents.executor import simulate_book_sell, sim_taker_fee
        entry = float(pos.get("entry_price", exit_price) or exit_price)
        avg_px, fill_sh = (None, 0.0)
        if token_id and not str(token_id).startswith("sim_") and size_shares > 0:
            avg_px, fill_sh = simulate_book_sell(token_id, size_shares)
        if avg_px is None:
            avg_px, fill_sh = exit_price * 0.97, size_shares   # sin libro: castigo conservador 3%
        unfilled = max(size_shares - fill_sh, 0.0)
        gross = avg_px * fill_sh + unfilled * avg_px * 0.90   # lo que no cabe en el libro, 10% peor
        fees = sim_taker_fee(entry, size_usdc, token_id) + sim_taker_fee(avg_px, gross, token_id)
        pnl = round(gross - fees - size_usdc, 4)
        exit_price = round(avg_px, 4)
        log_sell_attempt(trade_id, outcome, token_id, reason, exit_price,
                         size_shares, size_usdc, 1,
                         {"ok": True, "filled": True}, pnl, dry_run=True)
        log_sell_summary(trade_id, outcome, 1, "DRY_RUN_OK", pnl)
        risk_manager.close_trade(trade_id, exit_price, reason, pnl)
        return pnl

    # LIVE — intentos progresivos con piso de seguridad (NUNCA liquidar a 0.01)
    entry_p = float(pos.get("entry_price", exit_price))
    safe_floor = max(round(exit_price * 0.85, 3), round(entry_p * 0.60, 3), 0.08)
    prices_to_try = sorted(list(set([
        exit_price,
        round(exit_price * 0.96, 3),
        round(exit_price * 0.92, 3),
        safe_floor,
    ])), reverse=True)

    for attempt, try_price in enumerate(prices_to_try):
        if try_price <= 0:
            try_price = 0.01

        result = place_sell_order(token_id, try_price, size_shares)

        # Fix 1: allowance error → re-aprobar y reintentar
        if result.get("needs_approval"):
            print(f"  [Exit] ⚠️ Allowance — re-aprobando...")
            apr = setup_approvals()
            if apr.get("ok"):
                result = place_sell_order(token_id, try_price, size_shares)
            else:
                print(f"  [Exit] ❌ Re-aprobación fallida: {apr.get('error','')[:60]}")

        filled = result.get("ok") and result.get("filled")
        pnl    = 0

        sold_sh = 0.0
        cost_part = size_usdc
        if filled:
            # FIX 2026-11-05: PnL sólo sobre las shares REALMENTE vendidas
            received_usdc = float(result.get("filled_usdc", 0) or 0)
            sold_sh = float(result.get("filled_shares", 0) or 0)
            if sold_sh <= 0:
                sold_sh = size_shares
            frac = min(sold_sh / size_shares, 1.0) if size_shares > 0 else 1.0
            cost_part = size_usdc * frac
            pnl = received_usdc - cost_part

        log_sell_attempt(trade_id, outcome, token_id, reason, try_price,
                         size_shares, size_usdc, attempt + 1, result, pnl)

        if filled and size_shares > 0 and sold_sh < size_shares * 0.98 and (size_shares - sold_sh) >= 0.5:
            print(f"  [Exit] ◐ PARCIAL #{trade_id}: vendidas {sold_sh:.2f}/{size_shares:.2f} shs "
                  f"| P&L parcial {pnl:+.3f} — el resto sigue abierto y se reintenta")
            log_sell_summary(trade_id, outcome, attempt + 1, "PARTIAL", pnl)
            risk_manager.record_partial_close(trade_id, sold_sh, cost_part, try_price, reason, pnl)
            return pnl

        if filled:
            log_sell_summary(trade_id, outcome, attempt + 1, "FILLED", pnl)
            risk_manager.close_trade(trade_id, try_price, reason, pnl)
            send_trade_alert("close", pos.get("side","SELL"), outcome,
                             try_price, size_usdc, 0, reason, pnl)
            return pnl

        # Mercado cerrado/resuelto: no vendible. Cerrar en DB para no
        # quedarnos en bucle intentandolo cada segundo.
        if result.get("no_market"):
            print(f"  [Exit] ⛔ #{trade_id} {outcome} mercado cerrado — cierro en DB")
            log_sell_summary(trade_id, outcome, attempt + 1, "NO_MARKET", 0)
            risk_manager.close_trade(trade_id, exit_price, "Mercado cerrado/resuelto", 0)
            return 0

        if result.get("no_liquidity"):
            continue  # bajar precio en siguiente intento

        # Error no recuperable
        log_sell_summary(trade_id, outcome, attempt + 1, "ERROR")
        break

    log_sell_summary(trade_id, outcome, len(prices_to_try), "NO_FILL_ALL_ATTEMPTS")
    return 0


def reconcile_positions():
    """Cierra en la DB los trades cuyo token ya NO esta activo on-chain.

    Los mercados crypto up/down de 5-15 min se resuelven antes de que el bot
    pueda venderlos (TP/SL/time-exit), asi que la fila se queda 'open' para
    siempre y bloquea MAX_POSITIONS. Polymarket liquida el resultado solo, pero
    la DB no se entera. Aqui se detecta via la Data API publica (sin auth, 1s).
    """
    if DRY_RUN:
        return  # En DRY_RUN los trades son simulados, no existen on-chain en el CLOB

    import requests as _rq
    from agents.executor import DEPOSIT_WALLET
    from agents.proxy_helper import get_proxies
    proxies = get_proxies()
    try:
        r = _rq.get(
            f"https://data-api.polymarket.com/positions?user={DEPOSIT_WALLET}&sizeThreshold=0",
            proxies=proxies,
            timeout=10)
        if not r.ok:
            return
        vivos = {str(p.get("asset", "")) for p in r.json() if float(p.get("size", 0) or 0) > 0}
    except Exception:
        return
    for pos in risk_manager.get_open_positions():
        tid = str(pos.get("token_id", ""))
        if not tid:
            continue
        # Gracia de 3 min: la Data API tarda unos segundos en indexar un fill
        # recien hecho. Sin esto se cerraban filas de posiciones vivas.
        if time.time() - int(pos.get("timestamp", 0) or 0) < 180:
            continue
        if tid not in vivos:
            risk_manager.close_trade(pos["id"], pos.get("entry_price", 0),
                                     "Resuelto on-chain", 0.0)
            print(f"  [Reconcile] #{pos['id']} {pos.get('outcome','?')} — "
                  f"ya no activo on-chain, slot liberado")


_last_reconcile = [0]
_last_redeem    = [0]

def resolve_crypto_5m(pos: dict) -> tuple[bool, float, str, float]:
    """Resuelve un contrato de Cripto 5M tras cumplirse el bucket de 5 minutos (>=300s).

    Retorna (resuelto, exit_price, reason, pnl).
    Si la predicción fue acertada -> exit_price = 1.000, payout completo (+100%).
    Si falló -> exit_price = 0.000, pérdida total del trade (-size_usdc).
    """
    raw_mkt = str(pos.get("market", ""))
    market = raw_mkt.lower()
    outcome = str(pos.get("outcome", "")).strip().capitalize()
    entry = float(pos.get("entry_price", 0.50))
    size_usdc = float(pos.get("size_usdc", 5.0))
    slug = str(pos.get("slug", ""))
    if not slug and "|" in raw_mkt:
        slug = raw_mkt.split("|")[-1].strip()

    # 1. Leer resolución oficial desde Gamma API vía Proxy SOCKS5 (en LIVE y en DRY_RUN)
    if slug:
        try:
            from agents.proxy_helper import get_proxies
            proxies = get_proxies()
            r = requests.get(f"https://gamma-api.polymarket.com/events?slug={slug}", proxies=proxies, timeout=5)
            if not r.ok or not r.json():
                r = requests.get(f"https://gamma-api.polymarket.com/markets?slug={slug}", proxies=proxies, timeout=5)
            if r.ok and r.json():
                ev_data = r.json()[0]
                m = ev_data.get("markets", [{}])[0] if "markets" in ev_data else ev_data
                if m.get("closed"):
                    prices = m.get("outcomePrices", [])
                    if isinstance(prices, str):
                        prices = json.loads(prices)
                    outcomes = m.get("outcomes", ["Up", "Down"])
                    if isinstance(outcomes, str):
                        outcomes = json.loads(outcomes)
                    idx = [o.lower() for o in outcomes].index(outcome.lower())
                    final_p = float(prices[idx])
                    won = (final_p >= 0.90)
                    exit_price = 1.000 if won else 0.000
                    pnl = round((1.000 - entry) / max(entry, 0.01) * size_usdc, 4) if won else -size_usdc
                    return True, exit_price, f"Resolución On-Chain Polymarket: {outcome}={'WIN' if won else 'LOSS'}", pnl
        except Exception:
            pass

    # 2. Si el slug tiene timestamp, verificar si la vela sigue en curso
    now = int(time.time())
    if slug:
        try:
            start_ts = int(slug.split("-")[-1])
            tf_sec = 900 if "15m" in slug else 300
            expiry_ts = start_ts + tf_sec
            if now < expiry_ts:
                return False, entry, f"Vela en curso ({expiry_ts - now}s restantes)", 0.0
        except Exception:
            pass

    # 2. Verificar la vela real de 5m en Binance
    symbol = "BTCUSDT"
    if "eth" in market or "ethereum" in market: symbol = "ETHUSDT"
    elif "sol" in market or "solana" in market: symbol = "SOLUSDT"
    elif "xrp" in market: symbol = "XRPUSDT"
    elif "bnb" in market: symbol = "BNBUSDT"

    tf = "15m" if "15m" in market else "5m"
    opened_at = int(pos.get("timestamp", 0))
    now = int(time.time())
    try:
        r = requests.get("https://api.binance.com/api/v3/klines",
                         params={"symbol": symbol, "interval": tf, "limit": 6},
                         timeout=5)
        if r.ok:
            klines = r.json()
            target_k = None
            for k in klines:
                k_open_ms = int(k[0])
                k_close_ms = int(k[6])
                if k_open_ms <= opened_at * 1000 <= k_close_ms:
                    target_k = k
                    break

            if not target_k and klines:
                target_k = klines[-1]

            if not target_k:
                return False, entry, "Vela no localizada", 0.0

            k_close_ts = float(target_k[6]) / 1000.0
            if now < k_close_ts:
                # La vela todavía está en curso — esperar a que finalice
                return False, entry, f"Vela en curso ({int(k_close_ts - now)}s restantes)", 0.0

            open_p  = float(target_k[1])
            close_p = float(target_k[4])
            candle_dir = "Up" if close_p >= open_p else "Down"
            # NO declarar victoria con Binance: esperar la resolución oficial de Polymarket Gamma/Oráculo
            return False, entry, f"Vela {tf.upper()} {symbol} cerrada ({candle_dir}) — esperando oráculo oficial Polymarket", 0.0
    except Exception as e:
        print(f"  [Crypto5M Resolution] Error Binance: {e}")

    return False, 0.50, "Pendiente", 0.0


def check_exits():
    """Verifica posiciones abiertas y ejecuta SL/TP/time-exit con SELL real o simulado"""
    positions = risk_manager.get_open_positions()
    if not positions:
        return

    now = int(time.time())
    MAX_HOLD_SECONDS  = 86400 * 2   # 48h para eventos y mercados normales
    MAX_STALE_SECONDS = 86400 * 3   # 72h límite absoluto de stale

    for pos in positions:
        entry = pos["entry_price"]
        if entry <= 0:
            continue

        sl        = pos["stop_loss"]
        tp        = pos["take_profit"]
        opened_at = pos.get("timestamp", 0)
        tid       = pos.get("token_id", "")
        outcome   = pos.get("outcome", "?")
        market_str = str(pos.get("market", ""))
        secs_open = (now - opened_at) if opened_at else 0
        mins_open = secs_open // 60

        is_snipe = ("[SNIPE]" in market_str) or ("Snipe" in market_str)
        is_5m    = ("Up or Down" in market_str) or ("5m" in market_str.lower())
        
        if is_snipe:
            # Los snipes de resolución se mantienen hasta que el oráculo resuelva (1.00$)
            # o el precio alcance >= 0.995$. No se cierran por time-exit corto.
            hold_limit  = 86400 * 3
            stale_limit = 86400 * 4
        elif is_5m:
            hold_limit  = 300
            stale_limit = 600
        else:
            hold_limit  = MAX_HOLD_SECONDS
            stale_limit = MAX_STALE_SECONDS

        # ── RESOLUCIÓN CRIPTO 5M / SNIPER (al vencer la vela) ──
        # Para trades de 5M normales: se evalúa a los >=300s de abiertos
        # Para Terminal Snipes: comprados a falta de 20-180s, se evalúan al pasar >=75s
        should_resolve = (is_5m and secs_open >= 300) or (is_snipe and is_5m and secs_open >= 75)
        if should_resolve:
            resolved, res_exit, res_reason, res_pnl = resolve_crypto_5m(pos)
            if resolved:
                icon = "🏆" if res_pnl > 0 else "❌"
                print(f"  [Exit] {icon} #{pos['id']} {outcome} {res_reason} | P&L: {res_pnl:+.3f} USDC")
                risk_manager.close_trade(pos["id"], res_exit, res_reason, res_pnl)
                send_trade_alert("close", pos.get("side","SELL"), outcome,
                                 res_exit, pos.get("size_usdc",0), 0, res_reason, res_pnl)
                continue

        # Precio actual via CLOB (petición pública solo lectura, funciona también en DRY_RUN)
        current = None
        if tid and not tid.startswith("sim_") and tid != "ai_signal":
            current = fetch_current_price(tid)

        if current is None or current <= 0:
            current = entry

        gain = (current - entry) / entry if entry > 0 else 0
        pnl  = pos["size_usdc"] * gain

        # ── FLASH-CUT REVERSIÓN DE EMERGENCIA BINANCE (Para contratos 5M/15M) ──
        if is_5m and not should_resolve:
            raw_mkt = market_str.lower()
            sym = "BTCUSDT"
            if "eth" in raw_mkt: sym = "ETHUSDT"
            elif "sol" in raw_mkt: sym = "SOLUSDT"
            elif "bnb" in raw_mkt: sym = "BNBUSDT"
            elif "xrp" in raw_mkt: sym = "XRPUSDT"
            flipped = False
            try:
                tf_k = "15m" if "15m" in raw_mkt else "5m"
                r_bn = requests.get(f"https://api.binance.com/api/v3/klines?symbol={sym}&interval={tf_k}&limit=1", timeout=1.2)
                if r_bn.ok:
                    kb = r_bn.json()[0]
                    o_bn, c_bn = float(kb[1]), float(kb[4])
                    if outcome == "Up" and c_bn < o_bn:
                        flipped = True
                    elif outcome == "Down" and c_bn > o_bn:
                        flipped = True
            except Exception:
                pass

            # Si Binance efectivamente giró en contra con la vela avanzada: salvar capital
            if flipped and secs_open >= 45 and current and current >= 0.20:
                cut_txt = f"Flash Cut Binance Reversión: {sym} giró (P&L {gain*100:.1f}%)"
                print(f"  [Exit] 🚨 {cut_txt} #{pos['id']} {outcome} Salvando capital @ ${current:.3f}")
                _sell_position(pos, current, cut_txt)
                continue

        # ── TAKE PROFIT ANTICIPADO / CAPTURA DE RESOLUCIÓN PREVIA ──
        # Para snipes/5M: salir en el CLOB si alguien paga >= 0.985$ (captura el 98.5% del payout antes de resolución)
        # Para trades estándar: salir si alcanza el TP o ganancia neta >= 8%
        if (is_5m and current >= 0.985) or (is_snipe and current >= 0.985) or (not is_5m and (current >= tp or gain >= 0.08)):
            reason_str = f"Snipe Take Profit (Payout {current:.3f}$)" if (is_snipe or is_5m) else f"Take Profit +{gain*100:.1f}%"
            print(f"  [Exit] 🎯 {reason_str} #{pos['id']} {outcome} "
                  f"P&L: +${pnl:.3f} ({gain*100:.1f}%)  @ ${current:.3f} (Reciclando capital)")
            _sell_position(pos, min(current, 0.990), reason_str)
            continue

        # ── STOP LOSS & DYNAMIC DELTA HEDGING ──
        # NOTA CRÍTICA: En mercados 5m NO se corta por spread del CLOB (el bid suele ser 15-20% inferior al ask).
        # Los mercados 5m se gestionan exclusivamente por Binance Flash-Cut o por Resolución final a 300s.
        elif not is_5m and (current <= sl or (secs_open >= 180 and gain <= -0.15)):
            hedged = False
            try:
                from agents.delta_hedger import attempt_delta_hedge
                usdc_bal = get_usdc_balance()
                hedged = attempt_delta_hedge(pos, current, usdc_bal, dry_run=DRY_RUN)
            except Exception as _hedge_err:
                print(f"  [DeltaHedger] Error: {_hedge_err}")

            if not hedged:
                print(f"  [Exit] 🛑 SL (Sin cobertura) #{pos['id']} {outcome} "
                      f"P&L: ${pnl:.3f} ({gain*100:.1f}%)  @ ${current:.3f}")
                _sell_position(pos, current, f"Stop Loss {gain*100:.1f}%")
                continue

        # ── TIME EXIT (SOLO si es mercado ultra-corto 5m que ya venció) ──
        elif is_5m and opened_at and secs_open > hold_limit:
            reason_txt = f"Time exit {mins_open}min"
            print(f"  [Exit] ⏰ {reason_txt} #{pos['id']} {outcome} "
                  f"P&L: ${pnl:.3f} ({gain*100:.1f}%)")
            _sell_position(pos, current, reason_txt)
            continue

        # ── FORCE CLOSE (posición fantasma sin cerrar tras varios días) ──
        # FIX 2026-11-05: antes cerraba SÓLO en la DB con PnL ficticio (0) y las shares
        # se quedaban en la wallet. Ahora intenta vender de verdad; si no vale nada,
        # registra la pérdida real.
        if opened_at and secs_open > stale_limit:
            print(f"  [Exit] 💀 Force close #{pos['id']} {outcome} — {mins_open}min sin cerrar")
            if current is not None and current >= 0.03:
                _sell_position(pos, current, "Force close (stale)")
            else:
                risk_manager.close_trade(pos["id"], current or 0.0,
                                         "Stale sin valor (pérdida total)",
                                         -float(pos.get("size_usdc", 0) or 0))

# ═══════════════════════════════════════════════════════════════
# LIVE EXECUTION (usando CLOB API)
# ═══════════════════════════════════════════════════════════════

def execute_crypto_trade(sig: dict, usdc_balance: float) -> bool:
    """Ejecuta señal crypto 5M — usa token_id ya conocido, sin lookup extra"""
    from agents.executor import place_buy_order

    token_id = sig.get("token_id", "")
    outcome  = sig.get("outcome", "?")
    price    = round(float(sig.get("price", 0)), 3)
    confidence = int(sig.get("confidence", 5))
    size     = float(sig.get("size", 0))
    safe_size = risk_manager.calculate_position(confidence, usdc_balance, price)
    if safe_size > 0:
        size = min(size, safe_size) if size > 0 else safe_size
    size = round(size, 2)
    market   = sig.get("market", "?")[:50]
    slug     = sig.get("slug", "")
    reason   = sig.get("reason", "crypto5m")
    asset    = sig.get("asset", "?")

    if not token_id:
        print(f"  [CRYPTO5M] Sin token_id para {asset}")
        return False
    if usdc_balance < size:
        print(f"  [CRYPTO5M] Balance ${usdc_balance:.2f} < orden ${size:.2f}")
        return False

    min_entry = float(os.getenv('MIN_ENTRY_PRICE', '0.30'))
    if price < min_entry:
        print(f"  [CRYPTO5M] ? Precio {price:.3f}$ < {min_entry:.2f}$ (Anti-Lottery Filter) ? skip {asset}")
        return False
    open_tokens = {p.get("token_id") for p in risk_manager.get_open_positions()}
    if token_id in open_tokens:
        return False  # ya tenemos posición en este mercado

    # Fix #2 — validar spread antes de comprar
    from agents.executor import check_spread
    spread_info = check_spread(token_id)
    if not spread_info["ok"]:
        print(f"  [CRYPTO5M] ⛔ Spread alto {spread_info.get('reason','')} — skip {asset}")
        return False

    print(f"  [CRYPTO5M] BUY {asset} {outcome} @ {price:.3f} x${size:.2f}  spread={spread_info.get('spread_pct',0)*100:.1f}%  {reason[:50]}")
    if DRY_RUN:
        filled_shares = round(size / max(price, 0.01), 4)
        filled_usdc   = size
        print(f"  [CRYPTO5M][DRY] ✅ SIMULADO {asset} {outcome} shares={filled_shares:.1f} usdc=${filled_usdc:.2f}")
        trade_id = risk_manager.open_trade(
            token_id=token_id or f"sim_{slug[:20]}_{outcome}", market=market,
            side="BUY", outcome=outcome,
            outcome_index=sig.get("outcome_index", 0),
            entry_price=price, size_usdc=filled_usdc,
            size_shares=filled_shares, confidence=confidence)
        if trade_id != -1:
            send_trade_alert("open", "BUY", outcome, price, filled_usdc, confidence,
                             f"[DRY] {asset} 5M {reason[:40]}")
            return True
        return False

    result = place_buy_order(token_id, price, size)

    if result.get("ok") and result.get("filled"):
        filled_shares = float(result.get("filled_shares", max(size / max(price, 0.01), 5.0)))
        filled_usdc   = float(result.get("filled_usdc", size))
        fill_price    = round(filled_usdc / filled_shares, 4) if filled_shares > 0 else price
        print(f"  [CRYPTO5M] ✅ FILLED {asset} {outcome}  shares={filled_shares:.1f}  usdc=${filled_usdc:.2f}  fill=${fill_price:.4f}")
        risk_manager.open_trade(
            token_id=token_id, market=market,
            side="BUY", outcome=outcome,
            outcome_index=sig.get("outcome_index", 0),
            entry_price=fill_price, size_usdc=filled_usdc,
            size_shares=filled_shares, confidence=confidence)
        send_trade_alert("open", "BUY", outcome, fill_price, filled_usdc, confidence,
                         f"{asset} 5M {reason[:40]}")
        return True
    elif result.get("ok") and not result.get("filled"):
        print(f"  [CRYPTO5M] Sin liquidez — no llenado: {result.get('error','')}")
        return False
    else:
        print(f"  [CRYPTO5M] Error: {result.get('error','desconocido')}")
        return False


def execute_snipe_trade(snipe: dict, usdc_balance: float) -> bool:
    """Ejecuta una oportunidad de Resolution Snipe (Arbitraje de Resolución).

    Compra tokens con descuento (0.85$ - 0.97$) previo a la resolución a 1.00$.
    Take Profit se fija en 0.998$ y Stop Loss de protección en 0.80$.
    """
    token_id = str(snipe.get("token_id", ""))
    outcome  = str(snipe.get("outcome", "Yes"))
    price    = round(float(snipe.get("price", 0)), 3)
    slug     = snipe.get("slug", "")
    market_q = snipe.get("market") or snipe.get("title") or slug
    market   = f"[SNIPE] {market_q}"[:50]
    conf     = int(snipe.get("confidence", 9))
    ev_pct   = float(snipe.get("ev_pct", 5.0))
    summary  = snipe.get("summary", "Resolution Snipe")
    reason   = f"Resolution Snipe (+{ev_pct}% EV): {summary}"

    if not token_id:
        print(f"  [SNIPER] ⚠️ Sin token_id para {slug}")
        return False

    if snipe.get('terminal_snipe'):
        # Dynamic Micro-Sizing Cuantitativo Prudente (Max 3-4% del bankroll, techo $1.50 USDC)
        conf_factor = float(snipe.get("size_factor", 1.0))
        max_target = min(round(usdc_balance * 0.04 * conf_factor, 2), 1.50)
        size = round(min(usdc_balance * 0.035, max_target), 2)
        size = max(size, 1.00)  # Mínimo absoluto para orden CLOB
        print(f"  [SNIPER TERMINAL] 🛡️ Micro-Sizing Prudente: ${size:.2f} USDC (balance ${usdc_balance:.2f})")
    else:
        size = min(max(round(usdc_balance * 0.03, 2), 1.00), 1.50)

    # Si el balance o los slots están al límite, evaluar rotación dinámica (+EV)
    if usdc_balance < size or risk_manager.count_open() >= risk_manager.MAX_POSITIONS:
        try:
            from agents.rebalancer import attempt_rotation_for_opportunity
            if attempt_rotation_for_opportunity(snipe):
                usdc_balance = get_usdc_balance()
        except Exception as _rx:
            print(f"  [Rebalancer] Error: {_rx}")

    if usdc_balance < size:
        print(f"  [SNIPER] ⛔ Balance ${usdc_balance:.2f} < tamaño ${size:.2f}")
        return False

    open_tokens = {p.get("token_id") for p in risk_manager.get_open_positions()}
    if token_id in open_tokens:
        return False

    print(f"  [SNIPER] 🎯 Disparando Snipe: {outcome} @ ${price:.3f} x${size:.2f} | {market}")

    if DRY_RUN:
        filled_shares = round(size / max(price, 0.01), 4)
        filled_usdc   = size
        snipe_sl = round(price * 0.92, 4)
        trade_id = risk_manager.open_trade(
            token_id=token_id,
            market=market,
            side="BUY",
            outcome=outcome,
            outcome_index=snipe.get("outcome_index", 0),
            entry_price=price,
            size_usdc=filled_usdc,
            size_shares=filled_shares,
            confidence=conf,
            custom_tp=0.998,
            custom_sl=snipe_sl
        )
        if trade_id != -1:
            send_trade_alert("open", "BUY", outcome, price, filled_usdc, conf, f"[DRY] {reason}")
            return True
        return False
    else:
        from agents.executor import place_buy_order, check_spread
        if not snipe.get('terminal_snipe'):
            spread_info = check_spread(token_id)
            if not spread_info.get('ok', True):
                print(f"  [SNIPER] ? Spread excesivo: {spread_info.get('reason','')}")
                return False
        else:
            print(f"  [SNIPER TERMINAL] ? Bypass de spread activo (Hold hasta payout 1.00$)")

        if snipe.get('terminal_snipe'):
            # Techo de compra estricto: NUNCA comprar por encima de 0.880$ para mantener R:R favorable
            max_snipe_p = round(min(price + 0.02, 0.880), 4)
        else:
            max_snipe_p = round(min(price + 0.015, 0.880), 4)
        res = place_buy_order(token_id, price, size, max_price=max_snipe_p)
        if res.get("ok") and res.get("filled"):
            filled_shares = float(res.get("filled_shares", size / max(price, 0.01)))
            filled_usdc   = float(res.get("filled_usdc", size))
            fill_price    = round(filled_usdc / filled_shares, 4) if filled_shares > 0 else price
            snipe_sl      = round(fill_price * 0.92, 4)  # SL estricto al -8%
            slug = snipe.get("slug", "")
            m_label = f"{market} | {slug}" if slug else market
            trade_id = risk_manager.open_trade(
                token_id=token_id,
                market=m_label,
                side="BUY",
                outcome=outcome,
                outcome_index=snipe.get("outcome_index", 0),
                entry_price=fill_price,
                size_usdc=filled_usdc,
                size_shares=filled_shares,
                confidence=conf,
                custom_tp=0.998,
                custom_sl=snipe_sl
            )
            # NITRO MAKER TP: Si está activado, cuelga de inmediato la Limit Sell a TP (0.985 / 0.990)
            if os.getenv("NITRO_PRE_ORDER_TP", "true").lower() in ("true", "1", "yes") and not snipe.get('terminal_snipe'):
                tp_price = float(os.getenv("NITRO_TP_PRICE", "0.985"))
                try:
                    from agents.executor import place_maker_limit_sell
                    maker_res = place_maker_limit_sell(token_id, tp_price, filled_shares)
                    if maker_res.get("ok"):
                        print(f"  [NITRO MAKER] ⚡ Limit Sell pre-colocada: {filled_shares:.2f} shs @ ${tp_price:.3f} (ID: {maker_res.get('order_id','')[:12]}...)")
                except Exception as _m_err:
                    print(f"  [NITRO MAKER] Aviso pre-orden: {_m_err}")
            send_trade_alert("open", "BUY", outcome, fill_price, filled_usdc, conf, reason)
            return True
        else:
            print(f"  [SNIPER] Orden no ejecutada: {res.get('error','')}")
            return False


def execute_live_trade(side: str, outcome: str, price: float, size: float,
                       market_question: str, slug: str, confidence: int,
                       reason: str, trader_name: str = "AI"):
    """Ejecuta una orden real o simulada (DRY RUN) en Polymarket"""
    from agents.executor import copy_trade, get_token_id

    # 1. Guardia de balance y rotación dinámica (+EV)
    bal = _balance_cache["value"]
    if bal < size or risk_manager.count_open() >= risk_manager.MAX_POSITIONS:
        try:
            from agents.rebalancer import attempt_rotation_for_opportunity
            if attempt_rotation_for_opportunity({"market": market_question, "confidence": confidence, "ev_pct": 7.0}):
                bal = get_usdc_balance()
        except Exception as _re:
            print(f"  [Rebalancer] Error: {_re}")

    if bal < size:
        print(f"  [LIVE] ⛔ Balance ${bal:.4f} < orden ${size:.2f}")
        return False

    if not slug:
        print(f"  [LIVE] ⚠️ Sin slug")
        return False

    # 2. Resolver token_id
    token_id = get_token_id(slug, outcome)
    if not token_id and not DRY_RUN:
        print(f"  [LIVE] ⚠️ No se encontro token_id para {slug}/{outcome}")
        return False

    # 3. Anti-duplicado ANTES de gastar dinero
    open_tokens = {p.get("token_id") for p in risk_manager.get_open_positions()}
    if token_id and token_id in open_tokens:
        return False  # silencioso — ya tenemos posición

    # Fix #7 — blacklist
    if token_id and risk_manager.is_blacklisted(token_id):
        print(f"  [LIVE] ⛔ Token en blacklist 24h — skip")
        return False

    # Fix #2 — validar spread
    from agents.executor import check_spread
    if token_id:
        spread_info = check_spread(token_id)
        if not spread_info["ok"]:
            print(f"  [LIVE] ⛔ {spread_info.get('reason','')} — skip")
            return False

    price = round(float(price), 2)
    min_entry = float(os.getenv('MIN_ENTRY_PRICE', '0.30'))
    if price < min_entry:
        print(f"  [LIVE] ? Precio {price:.2f}$ < {min_entry:.2f}$ (Anti-Lottery Filter) ? skip {outcome}")
        return False

    # ── SKEPTIC FILTER: Veto del Abogado del Diablo (94% Noise Reject) ──
    audit = skeptic_audit(
        market_title=market_question,
        outcome=outcome,
        price=price,
        size_usdc=size,
        confidence=confidence,
        total_balance_usdc=bal
    )
    if not audit.approved:
        if toroidal_core:
            toroidal_core.log_event("VETO", "CH-AUTO", f"Skeptic: {audit.reason}")
        print(f"  [SKEPTIC GUARD] ⛔ VETO: {audit.reason}")
        return False
    if audit.penalty_factor < 1.0:
        size = max(round(size * audit.penalty_factor, 2), 2.0)

    # Guarda de precio minimo: por debajo de 0.05 el SL/TP no funciona
    MIN_ENTRY = 0.05
    if price < MIN_ENTRY:
        print(f"  [LIVE] ⛔ Precio ${price:.4f} < ${MIN_ENTRY} — skip (no gestionable)")
        return False

    if DRY_RUN:
        filled_shares = round(size / max(price, 0.01), 4)
        filled_usdc   = size
        fill_price    = price
        print(f"  [DRY-RUN] ✅ SIMULADO {outcome} @ ${fill_price:.2f} shares={filled_shares:.1f} usdc=${filled_usdc:.2f}")
        trade_id = risk_manager.open_trade(
            token_id=token_id or f"sim_{slug[:20]}_{outcome}",
            market=market_question[:50],
            side=side, outcome=outcome,
            outcome_index=0 if str(outcome).lower() in ("yes", "up", "over") else 1,
            entry_price=fill_price, size_usdc=filled_usdc,
            size_shares=filled_shares, confidence=confidence)
        if trade_id == -1:
            return False
        send_trade_alert("open", side, outcome, price, filled_usdc, confidence,
                        f"[DRY] {reason} (via {trader_name})")
        return True

    result = copy_trade(market_question, slug, outcome, price, size)

    if result.get("ok") and result.get("filled"):
        # Fill real confirmado — registrar con datos exactos del fill
        filled_shares = float(result.get("filled_shares", max(size / max(price, 0.01), 5.0)))
        filled_usdc   = float(result.get("filled_usdc", size))
        # Precio REAL del fill (el precio de la señal puede estar obsoleto en
        # mercados de 5 min: se han visto señales a 0.28 que llenan a 0.04).
        # De aquí salen SL/TP, así que tiene que ser el real.
        fill_price = round(filled_usdc / filled_shares, 4) if filled_shares > 0 else price
        if not (0 < fill_price <= 1):
            fill_price = price
        print(f"  [LIVE] BUY FILLED: {outcome} señal=${price:.2f} fill=${fill_price:.4f} "
              f"shares={filled_shares:.1f} usdc=${filled_usdc:.2f}  order={result.get('order_id','')[:12]}")
        if toroidal_core:
            toroidal_core.record_review_and_monitor("CH-AUTO", True, f"{outcome} fill=${fill_price:.4f} order={result.get('order_id','')[:12]}")
        trade_id = risk_manager.open_trade(
            token_id=token_id, market=market_question[:50],
            side=side, outcome=outcome,
            # Los mercados crypto up/down usan "Up"/"Down", no "Yes"/"No"
            outcome_index=0 if str(outcome).lower() in ("yes", "up", "over") else 1,
            entry_price=fill_price, size_usdc=filled_usdc,
            size_shares=filled_shares, confidence=confidence)
        if trade_id == -1:
            return False
        send_trade_alert("open", side, outcome, price, filled_usdc, confidence,
                        f"{reason} (via {trader_name})")
        return True
    elif result.get("ok") and not result.get("filled"):
        print(f"  [LIVE] Sin liquidez — orden no llenada: {result.get('error','')}")
        return False
    else:
        print(f"  [LIVE] Error: {result.get('error','desconocido')}")
        return False


def execute_weather_trade(sig: dict, usdc_balance: float) -> bool:
    """Ejecuta una oportunidad de Weather Markets Snipe."""
    token_id = sig.get("token_id", "")
    outcome = sig.get("outcome", "Yes")
    price = round(float(sig.get("price", 0.5)), 3)
    size = round(float(sig.get("size", 3.0)), 2)
    market = f"[WEATHER] {sig.get('market', '')}"[:50]
    conf = int(sig.get("confidence", 9))
    reason = sig.get("reason", "Weather Snipe")
    city = sig.get("city", "Tokyo")

    if not token_id or usdc_balance < size:
        return False

    open_tokens = {p.get("token_id") for p in risk_manager.get_open_positions()}
    if token_id in open_tokens:
        return False

    print(f"  [WEATHER EXEC] 🌤️ {city} {outcome} @ {price:.3f}$ x${size:.2f} | {market}")
    if DRY_RUN:
        filled_shares = round(size / max(price, 0.01), 4)
        trade_id = risk_manager.open_trade(
            token_id=token_id, market=market, side="BUY", outcome=outcome,
            outcome_index=0 if outcome.lower() == "yes" else 1,
            entry_price=price, size_usdc=size, size_shares=filled_shares,
            confidence=conf, custom_tp=0.995, custom_sl=round(price * 0.90, 4)
        )
        if trade_id != -1:
            send_trade_alert("open", "BUY", outcome, price, size, conf, f"[DRY] {reason}")
            return True
        return False
    else:
        from agents.executor import place_buy_order
        res = place_buy_order(token_id, price, size)
        if res.get("ok") and res.get("filled"):
            filled_shares = float(res.get("filled_shares", size / max(price, 0.01)))
            filled_usdc = float(res.get("filled_usdc", size))
            fill_price = round(filled_usdc / filled_shares, 4) if filled_shares > 0 else price
            risk_manager.open_trade(
                token_id=token_id, market=market, side="BUY", outcome=outcome,
                outcome_index=0 if outcome.lower() == "yes" else 1,
                entry_price=fill_price, size_usdc=filled_usdc, size_shares=filled_shares,
                confidence=conf, custom_tp=0.995, custom_sl=round(fill_price * 0.90, 4)
            )
            send_trade_alert("open", "BUY", outcome, fill_price, filled_usdc, conf, reason)
            return True
        return False


def execute_micro_arb_pair(arb: dict, usdc_balance: float) -> bool:
    """Ejecuta micro-arbitraje at?mico YES + NO con pre-check de profundidad, sesi?n ?nica y rollback autom?tico."""
    from agents.pairing_merge import merge_positions_gasless
    from agents.executor import place_atomic_pair_buy
    from agents.binance_feed import get_preferred_pair_leg

    cond_id = arb.get("condition_id", "")
    y_token = arb.get("yes_token", "")
    n_token = arb.get("no_token", "")
    y_price = float(arb.get("yes_price", 0.5))
    n_price = float(arb.get("no_price", 0.5))
    size_leg = round(float(arb.get("size_per_leg", 1.5)), 2)
    market = f"[MICRO-ARB] {arb.get('market', '')}"[:50]
    max_pair_ceiling = float(os.getenv("MAX_COMBINED_PAIR_COST", "0.985"))

    if not y_token or not n_token or usdc_balance < (size_leg * 2):
        return False

    combined_quoted = round(y_price + n_price, 4)
    if combined_quoted > max_pair_ceiling:
        return False

    pref_leg = get_preferred_pair_leg(arb.get('market', ''))
    print(f"  [MICRO-ARB ATOMIC] ? Verificando par YES({y_price:.3f}$) + NO({n_price:.3f}$) sum={combined_quoted:.3f}$ x${size_leg*2:.2f} (Lead Binance: {pref_leg}) en '{market}'")
    if DRY_RUN:
        print(f"  [MICRO-ARB][DRY] ? Par simulado ejecutado -> Gasless Merge disparado!")
        return True

    # Pata prioritaria seg?n el feed lead-lag de Binance
    buy_no_first = (pref_leg == "NO")
    if buy_no_first:
        tok1, pr1, tok2, pr2 = n_token, n_price, y_token, y_price
        leg1_name, leg2_name = "NO", "YES"
    else:
        tok1, pr1, tok2, pr2 = y_token, y_price, n_token, n_price
        leg1_name, leg2_name = "YES", "NO"

    max_p1 = round(min(pr1 + 0.02, max_pair_ceiling - pr2), 4)
    max_p2 = round(min(pr2 + 0.02, max_pair_ceiling - pr1), 4)

    # Disparo at?mico en sesi?n ?nica con pre-inspecci?n de profundidad y rollback autom?tico
    pair_res = place_atomic_pair_buy(tok1, max_p1, size_leg, tok2, max_p2, size_leg, max_combined=max_pair_ceiling)

    if pair_res.get("ok") and pair_res.get("filled"):
        total_fill_cost = float(pair_res.get("total_cost", combined_quoted))
        margin_pct = float(pair_res.get("margin_pct", (1.0 - total_fill_cost) * 100))
        p1 = pair_res.get("leg1", {}).get("price", pr1)
        p2 = pair_res.get("leg2", {}).get("price", pr2)
        print(f"  [MICRO-ARB] ?????? PAR AT?MICO COMPLETADO! {leg1_name}({p1:.3f}$) + {leg2_name}({p2:.3f}$) = {total_fill_cost:.3f}$ | Margen: +{margin_pct:.2f}%")
        print(f"  [MICRO-ARB] ? Fusionando posiciones gasless...")
        merge_positions_gasless(cond_id)
        return True
    else:
        err = pair_res.get("error", "Error desconocido")
        if pair_res.get("unwound"):
            print(f"  [MICRO-ARB] ??? {err} -> Riesgo neutralizado al 100%, saldo protegido.")
        else:
            print(f"  [MICRO-ARB] ? Pre-check / Abortado: {err}")
        return False


def execute_whale_copy_trade(sig: dict, usdc_balance: float) -> bool:
    """Copia microfracción de una entrada institucional fresca de una super-wallet."""
    from agents.executor import place_buy_order

    token_id = sig.get("token_id", "")
    outcome = sig.get("outcome", "Yes")
    price = round(float(sig.get("price", 0.5)), 3)
    size = round(float(sig.get("size_usdc", 3.0)), 2)
    market = f"[SPY] {sig.get('market', '')}"[:50]
    conf = int(sig.get("confidence", 8))
    reason = sig.get("reason", "Whale Copy")

    if not token_id or usdc_balance < size:
        return False

    open_tokens = {p.get("token_id") for p in risk_manager.get_open_positions()}
    if token_id in open_tokens:
        return False

    print(f"  [SPY EXEC] 🕵️ Copiando {sig.get('whale_name')}: {outcome} @ {price:.3f}$ x${size:.2f} | {market}")
    if DRY_RUN:
        filled_shares = round(size / max(price, 0.01), 4)
        risk_manager.open_trade(
            token_id=token_id, market=market, side="BUY", outcome=outcome,
            outcome_index=0 if outcome.lower() == "yes" else 1,
            entry_price=price, size_usdc=size, size_shares=filled_shares,
            confidence=conf, custom_tp=round(price * 1.15, 3), custom_sl=round(price * 0.90, 3)
        )
        return True
    else:
        res = place_buy_order(token_id, price, size)
        if res.get("ok") and res.get("filled"):
            filled_shares = float(res.get("filled_shares", size / max(price, 0.01)))
            filled_usdc = float(res.get("filled_usdc", size))
            fill_price = round(filled_usdc / filled_shares, 4) if filled_shares > 0 else price
            risk_manager.open_trade(
                token_id=token_id, market=market, side="BUY", outcome=outcome,
                outcome_index=0 if outcome.lower() == "yes" else 1,
                entry_price=fill_price, size_usdc=filled_usdc, size_shares=filled_shares,
                confidence=conf, custom_tp=round(fill_price * 1.15, 3), custom_sl=round(fill_price * 0.90, 3)
            )
            return True
        return False


# ═══════════════════════════════════════════════════════════════
# SELF-LEARNING
# ═══════════════════════════════════════════════════════════════

def run_self_learning():
    """Aprende de trades pasados para mejorar estrategia"""
    try:
        conn = sqlite3.connect("data/scalper.db")
        closed = conn.execute("""
            SELECT token_id, outcome, pnl_usdc, confidence
            FROM trades WHERE status='closed' ORDER BY timestamp DESC LIMIT 100
        """).fetchall()
        conn.close()
    except:
        return

    if len(closed) < 3:
        return

    stats = {}
    for tid, outcome, pnl, conf in closed:
        key = str(tid) if tid else "unknown"
        if key not in stats:
            stats[key] = {"wins": 0, "losses": 0, "total_pnl": 0, "count": 0}
        stats[key]["count"] += 1
        stats[key]["total_pnl"] += (pnl or 0)
        if (pnl or 0) > 0:
            stats[key]["wins"] += 1
        else:
            stats[key]["losses"] += 1

    print("  [Learning] Resultados:")
    for key, s in sorted(stats.items(), key=lambda x: x[1]["total_pnl"], reverse=True):
        if s["count"] > 0:
            wr = round(s["wins"] / s["count"] * 100)
            print(f"    {key[:20]:20} WR: {wr}%  P&L: ${s['total_pnl']:.2f}  ({s['count']} trades)")

# ═══════════════════════════════════════════════════════════════
# CICLO PRINCIPAL
# ═══════════════════════════════════════════════════════════════

merge_cycle_counter = 0
_last_heartbeat = [0.0]

def run_cycle():
    global ai_cycle_counter, megabrain_cycle_counter, crypto_cycle_counter, status_counter, exit_counter, _last_daily_report
    global whale_track_counter
    global whale_cycle_counter, sniper_cycle_counter, news_cycle_counter, merge_cycle_counter, lead_lag_cycle_counter
    global weather_cycle_counter, micro_arb_cycle_counter, lp_house_cycle_counter, spy_cycle_counter

    if toroidal_core:
        toroidal_core.update_phase_dynamics()

    # ILONMOK C: heartbeat al log cada ~45s
    if time.time() - _last_heartbeat[0] >= 45:
        _last_heartbeat[0] = time.time()
        try:
            print(f"  [HEARTBEAT] alive ts={time.strftime('%H:%M:%S')} cycle={ai_cycle_counter} "
                  f"dry_run={DRY_RUN} open={risk_manager.count_open()} bal≈{_balance_cache.get('value', '?')}")
        except Exception as _hb_e:
            print(f"  [HEARTBEAT] error: {_hb_e}")

    status_counter += 1
    if status_counter >= 720:
        status_counter = 0
        send_status_report()

    # Fix #4 — alerta si balance bajo
    bal = _balance_cache["value"]
    if 0 < bal < 5.0:
        send_critical_alert("balance_low",
            f"Balance CLOB: ${bal:.2f} USDC — recarga para seguir operando.")

    # Fix #8 — reporte diario a las 8:00 AM
    from datetime import datetime as _dt
    now_dt = _dt.now()
    if now_dt.hour == 8 and now_dt.minute < 1:
        day_key = now_dt.strftime("%Y-%m-%d")
        if _last_daily_report != day_key:
            _last_daily_report = day_key
            send_daily_report()
        # Reporte de SELLs cada hora
        from agents.sell_logger import get_sell_stats
        s = get_sell_stats()
        if s.get("total", 0) > 0:
            print(f"\n  ═══ SELL STATS (última hora) ═══")
            print(f"  Total intentos : {s['total']}")
            print(f"  Llenados       : {s['filled']} ({s['fill_rate']}%)")
            print(f"  Sin liquidez   : {s['no_liquidity']}")
            print(f"  Allowance err  : {s['allowance_errors']}")
            print(f"  Errores        : {s['errors']}")
            print(f"  DRY RUN sims   : {s['dry_run']}")
            print(f"  Intentos/fill  : {s['avg_attempts_to_fill']}")
            print(f"  P&L total SELL : ${s['total_pnl']:+.3f}")
            print(f"  ════════════════════════════════")

    # Auto-exits cada ~5s (frenético!)
    check_exits()

    # Reconciliacion con on-chain cada 60s (libera slots de mercados resueltos)
    if time.time() - _last_reconcile[0] > 60:
        _last_reconcile[0] = time.time()
        try:
            reconcile_positions()
        except Exception as _e:
            print(f"  [Reconcile] error: {_e}")

    # Auto-Redeem cada 120s (2 min) para canjear contratos ganadores
    if time.time() - _last_redeem[0] > 120:
        _last_redeem[0] = time.time()
        try:
            run_auto_redeem()
        except Exception as _re:
            print(f"  [Redeemer] error: {_re}")

    # ── CIRCUIT BREAKER (Health Check / Kill-Switch Institucional) ──────
    cb_active, cb_reason = risk_manager.is_circuit_breaker_active()
    if cb_active:
        if ai_cycle_counter % 20 == 0:
            print(f"  [CIRCUIT BREAKER] ⏸️ PAUSA ACTIVA: {cb_reason} — solo gestionando salidas/SL/TP")
        return

    # Si el bot está en pausa desde Telegram, gestionar solo salidas y no abrir nuevos trades
    if is_bot_paused():
        return

    # Periodic Quant Health Check (DSR + Sharpe cada ~60 ciclos = 1 min)
    if ai_cycle_counter > 0 and ai_cycle_counter % 60 == 0:
        try:
            qh = risk_manager.calculate_quant_health()
            print(f"  [QUANT HEALTH] DSR: {qh['deflated_sharpe']} [{qh['verdict']}] | Sharpe: {qh['sharpe']} | Trades: {qh['n_obs']}")
        except Exception:
            pass

    # Self-learning cada 120 ciclos (~10 min)
    if ai_cycle_counter > 0 and ai_cycle_counter % 120 == 0:
        run_self_learning()

    # ── Meta Supervisor Autónomo (evaluación y ajuste dinámico cada ~300 ciclos = ~5 min) ──
    if ai_cycle_counter > 0 and ai_cycle_counter % 300 == 0:
        try:
            from agents.meta_supervisor import run_supervisor_evaluation
            run_supervisor_evaluation(current_balance=get_usdc_balance(), notify=True)
        except Exception as _e_sup:
            print(f"  [Supervisor] Error en evaluación periódica: {_e_sup}")

    # ── SEGUIMIENTO DE WHALES (sin copiar) cada ~60 ciclos ──────
    if os.getenv("ENABLE_WHALE_TRACKING", "true").lower() in ("true", "1", "yes"):
        whale_track_counter += 1
        if whale_track_counter == 1 or whale_track_counter >= 60:
            whale_track_counter = 1
            try:
                whale_monitor.track()
            except Exception as _wt_e:
                print(f"  [WhaleTrack] Error: {_wt_e}")

    # ── PATH A: Copy Whales (cada 5 ciclos = 5s) ───────────────
    if ENABLE_WHALE_COPY and is_strategy_enabled("ENABLE_WHALE_COPY", False):
        whale_cycle_counter += 1
        if whale_cycle_counter >= 5:
            whale_cycle_counter = 0
            open_positions = risk_manager.get_open_positions()
            already_open = {(p.get("market",""), p.get("outcome","")) for p in open_positions}

            nuevas = whale_monitor.run()
            if nuevas:
                print(f"  [Path A] {len(nuevas)} whale(s) activa(s)")
                usdc = get_usdc_balance()
                for trade in nuevas[:2]:  # max 2 trades por ciclo
                    title = trade.get("title") or trade.get("market", "?")
                    outcome = trade.get("outcome", "?")
                    market_key = (title, outcome)
                    if market_key in already_open:
                        continue
                    can, reason = risk_manager.can_trade(7, usdc)
                    if not can:
                        print(f"  [Path A] Bloqueado: {reason}")
                        break
                    size = risk_manager.calculate_position(7, usdc, float(trade.get("price", 0.40)))
                    if size < 1:
                        continue
                    already_open.add(market_key)
                    print(f"  [LIVE-COPY] {trade.get('trader_name','?')}: "
                          f"{trade.get('side')} {outcome} @ "
                          f"${trade.get('price',0):.2f} x${size:.2f}")
                    execute_live_trade(
                            side=trade.get("side","BUY"),
                            outcome=outcome,
                            price=float(trade.get("price",0)),
                            size=size,
                            market_question=title,
                            slug=trade.get("slug") or trade.get("eventSlug",""),
                            confidence=6,
                            reason=f"Copy {trade.get('trader_name','whale')}",
                            trader_name=trade.get("trader_name","whale"))

    # ── Contador monótono (ILONMOK C3): permite Meta Supervisor %300 ──
    ai_cycle_counter += 1

    # ── PATH B: QUANT cada 15 ciclos = ~15s (rápido y responsivo) ──
    megabrain_cycle_counter += 1
    if megabrain_cycle_counter >= 15:
        megabrain_cycle_counter = 0
        if is_strategy_enabled("ENABLE_MEGABRAIN", False):
            print("\n  ═══ PATH B: AI TRADER (Megabrain + Grok) ═══")
            ai_signals = ai_run()
            usdc = get_usdc_balance()
            for sig in ai_signals[:10]:  # Hasta 10 senales por ciclo
                can, reason = risk_manager.can_trade(sig["confidence"], usdc)
                if not can:
                    print(f"  [Path B] Bloqueado: {reason}")
                    continue
                size = risk_manager.calculate_position(sig["confidence"], usdc, float(sig.get("price", 0.40)))
                if size < 1:
                    continue
                if DRY_RUN:
                    print(f"  [Path B][DRY] {sig['side']} {sig['outcome']} "
                          f"@ ${sig['price']:.2f} x${size:.2f}")
                    risk_manager.open_trade(
                        token_id="ai_signal", market=sig["market"],
                        side=sig["side"], outcome=sig["outcome"],
                        outcome_index=sig["outcome_index"],
                        entry_price=sig["price"], size_usdc=size,
                        size_shares=size/max(sig["price"], 0.01),
                        confidence=sig["confidence"])
                    send_trade_alert("open", sig["side"], sig["outcome"],
                                    sig["price"], size, sig["confidence"],
                                    sig["reason"])
                else:
                    # LIVE execution via CLOB
                    execute_live_trade(
                        side=sig["side"], outcome=sig["outcome"],
                        price=sig["price"], size=size,
                        market_question=sig["market"],
                        slug=sig.get("slug",""),
                        confidence=sig["confidence"],
                        reason=sig.get("reason","AI signal"))

    # ── PATH C: CRYPTO 5M cada 30 ciclos = ~30s ───────────────
    if ENABLE_CRYPTO5M and is_strategy_enabled("ENABLE_CRYPTO5M", False):
        crypto_cycle_counter += 1
        if crypto_cycle_counter >= 30:
            crypto_cycle_counter = 0
            can_open, _ = risk_manager.can_trade(risk_manager.MIN_CONFIDENCE, get_usdc_balance(), strategy="crypto")
            if can_open:
                usdc = get_usdc_balance()
                crypto_signals = crypto_run(usdc)
                for sig in crypto_signals[:3]:  # max 3 crypto trades por ciclo
                    can, reason = risk_manager.can_trade(sig["confidence"], usdc, strategy="crypto")
                    if not can:
                        print(f"  [Path C] Bloqueado: {reason}")
                        break
                    execute_crypto_trade(sig, usdc)

    # ── PATH S: RESOLUTION SNIPER (Terminal Crypto Sniper Cero Latencia) ──────────
    if ENABLE_RESOLUTION_SNIPER and is_strategy_enabled("ENABLE_RESOLUTION_SNIPER", False):
        sniper_cycle_counter += 1
        if sniper_cycle_counter >= 1:  # Evaluar ventana terminal en cada ciclo (0.1ms fuera de ventana)
            sniper_cycle_counter = 0
            can_open, _ = risk_manager.can_trade(10, get_usdc_balance(), strategy='sniper')
            if can_open:
                usdc = get_usdc_balance()
                snipes = scan_resolution_snipes(max_candidates=3, verify_ai=False)
                for sn in snipes[:1]:
                    can, reason = risk_manager.can_trade(int(sn.get('confidence', 10)), usdc, strategy='sniper')
                    if not can:
                        print(f"  [Path S] Bloqueado: {reason}")
                        break
                    print(f"  [Path S] 🎯 Terminal Snipe aprobado: {sn.get('market')} ({sn.get('outcome')})")
                    execute_snipe_trade(sn, usdc)

    # ── PATH L: LEAD-LAG ARBITRAGE (Sub-Second Binance vs Polymarket Desync) ──
    if ENABLE_LEAD_LAG_ARB and is_strategy_enabled("ENABLE_LEAD_LAG_ARB", True):
        lead_lag_cycle_counter += 1
        if lead_lag_cycle_counter >= 1:  # Evaluar en cada ciclo (cero latencia)
            lead_lag_cycle_counter = 0
            can_open, _ = risk_manager.can_trade(10, get_usdc_balance(), strategy="lead_lag")
            if can_open:
                usdc = get_usdc_balance()
                try:
                    from agents.lead_lag_arb import scan_lead_lag_opportunities
                    ll_opps = scan_lead_lag_opportunities(usdc)
                    for opp in ll_opps[:1]:  # max 1 trade por ciclo
                        can, reason = risk_manager.can_trade(opp["confidence"], usdc, strategy="lead_lag")
                        if not can:
                            print(f"  [Path L] Bloqueado: {reason}")
                            break
                        print(f"  [Path L] ⚡ Lead-Lag Desync Trade: {opp['asset']} {opp['outcome']} @ {opp['price']:.3f}$ ({opp['reason']})")
                        execute_crypto_trade(opp, usdc)
                except Exception as _ll_err:
                    pass

    # ── PATH N: NEWS-EDGE CRAWLER (cada 12 ciclos = ~12s) ───────────────
    if ENABLE_NEWS_EDGE and is_strategy_enabled("ENABLE_NEWS_EDGE", True):
        news_cycle_counter += 1
        if news_cycle_counter >= 12:
            news_cycle_counter = 0
            can_open, _ = risk_manager.can_trade(8, get_usdc_balance(), strategy="news")
            if can_open:
                try:
                    from agents.news_crawler import scan_news_edge
                    news_opps = scan_news_edge()
                    if news_opps:
                        usdc = get_usdc_balance()
                        for opp in news_opps[:2]:
                            can, reason = risk_manager.can_trade(int(opp.get("confidence", 9)), usdc, strategy="news")
                            if not can:
                                print(f"  [Path N] Bloqueado: {reason}")
                                break
                            size = risk_manager.calculate_position(int(opp.get("confidence", 9)), usdc, float(opp.get("price", 0.50)))
                            if size < 1.0:
                                continue
                            print(f"\n  [NEWS-EDGE EXEC] 🚀 {opp['outcome']} @ ${opp['price']:.2f} x${size:.2f} en '{opp['market'][:45]}'")
                            execute_live_trade(
                                side="BUY",
                                outcome=opp["outcome"],
                                price=float(opp["price"]),
                                size=size,
                                market_question=opp["market"],
                                slug=opp["slug"],
                                confidence=int(opp["confidence"]),
                                reason=opp["reason"],
                                trader_name="News-Crawler"
                            )
                except Exception as _ne_err:
                    print(f"  [Path N] Error en News-Edge: {_ne_err}")

    # ── PATH M: ASYNC PAIRING & AUTO-MERGE (cada 10 ciclos = ~10s) ────────
    merge_cycle_counter += 1
    if merge_cycle_counter >= 10:
        merge_cycle_counter = 0
        try:
            from agents import pairing_merge
            open_pos = risk_manager.get_open_positions()
            if open_pos:
                usdc = get_usdc_balance()
                merge_opps = pairing_merge.scan_pairing_opportunities(open_pos, usdc)
                if merge_opps:
                    for mopp in merge_opps[:2]:
                        pairing_merge.execute_pairing_and_merge(mopp, usdc, dry_run=DRY_RUN)
        except Exception as _m_err:
            print(f"  [Auto-Merge] Error: {_m_err}")

    # ── PATH W: WEATHER MARKETS SNIPER (cada 35 ciclos = ~35s) ────────
    if ENABLE_WEATHER_SNIPER and is_strategy_enabled("ENABLE_WEATHER_SNIPER", True):
        weather_cycle_counter += 1
        if weather_cycle_counter >= 35:
            weather_cycle_counter = 0
            try:
                usdc = get_usdc_balance()
                weather_signals = weather_run(usdc)
                for wsig in weather_signals[:2]:
                    can, reason = risk_manager.can_trade(int(wsig.get("confidence", 9)), usdc, strategy="weather")
                    if not can:
                        print(f"  [Path W] Bloqueado por riesgo: {reason}")
                        break
                    execute_weather_trade(wsig, usdc)
            except Exception as _w_err:
                print(f"  [Path W] Error: {_w_err}")

    # ── PATH MA: MICRO-ARBITRAGE PENNY CLIPPER (cada 15 ciclos = ~15s) ───
    if ENABLE_MICRO_ARB and is_strategy_enabled("ENABLE_MICRO_ARB", False):
        micro_arb_cycle_counter += 1
        if micro_arb_cycle_counter >= 15:
            micro_arb_cycle_counter = 0
            try:
                usdc = get_usdc_balance()
                arb_opps = micro_arb_run(usdc)
                for aopp in arb_opps[:1]:
                    execute_micro_arb_pair(aopp, usdc)
            except Exception as _ma_err:
                print(f"  [Path MA] Error: {_ma_err}")

    # ── PATH H: THE HOUSE (Market Making & Spread Farming) (cada 25 ciclos = ~25s) ───
    if ENABLE_LP_HOUSE and is_strategy_enabled("ENABLE_LP_HOUSE", False):
        lp_house_cycle_counter += 1
        if lp_house_cycle_counter >= 25:
            lp_house_cycle_counter = 0
            try:
                usdc = get_usdc_balance()
                lp_quotes = lp_house_run(usdc)
                # Las cotizaciones maker se registran y colocan en el CLOB
            except Exception as _h_err:
                print(f"  [Path H] Error: {_h_err}")

    # ── PATH SPY: THE SPY (Smart Wallet Copy Tracking) (cada 30 ciclos = ~30s) ───
    if ENABLE_SMART_SPY and is_strategy_enabled("ENABLE_SMART_SPY", True):
        spy_cycle_counter += 1
        if spy_cycle_counter >= 30:
            spy_cycle_counter = 0
            try:
                usdc = get_usdc_balance()
                spy_signals = wallet_spy_run(usdc)
                for ssig in spy_signals[:2]:
                    can, reason = risk_manager.can_trade(int(ssig.get("confidence", 8)), usdc, strategy="spy")
                    if not can:
                        print(f"  [Path SPY] Bloqueado por riesgo: {reason}")
                        break
                    execute_whale_copy_trade(ssig, usdc)
            except Exception as _spy_err:
                print(f"  [Path SPY] Error: {_spy_err}")


_LOCK_PATH = os.path.join(os.path.dirname(__file__), "data", "scalper.lock")
_lock_fh   = None


def acquire_singleton():
    """Candado anti-duplicados: aborta si ya hay otro run_scalper.py vivo.

    Usa bloqueo de fichero del SO (se libera solo al morir el proceso),
    asi no depende de wmic/PowerShell ni deja candados huerfanos.
    """
    global _lock_fh
    try:
        os.makedirs(os.path.dirname(_LOCK_PATH), exist_ok=True)
        fh = open(_LOCK_PATH, "a+")
        if sys.platform == "win32":
            import msvcrt
            if os.path.getsize(_LOCK_PATH) == 0:
                fh.write("0")
                fh.flush()
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("[Scalper] ⛔ Ya hay OTRA instancia de run_scalper.py activa. "
              "Salgo para no duplicar ordenes (anti-duplicados).")
        sys.exit(0)
    except Exception as e:
        print(f"[Scalper] Aviso candado: {e}")
        return
    fh.seek(0)
    fh.truncate()
    fh.write(str(os.getpid()))
    fh.flush()
    _lock_fh = fh
    print(f"[Scalper] ✅ Candado unico adquirido (PID {os.getpid()})")


def main():
    acquire_singleton()
    grok_status = f"✅ Conectado ({grok_agent.GROK_MODEL})" if grok_agent.is_grok_configured() else "⚠️ No configurado"
    print("\n" + "=" * 55)
    print("  POLY-GROK NITRO — Low-Latency & Compound Tiers")
    print("=" * 55)
    usdc_init = get_usdc_balance()
    tier_init = risk_manager.get_current_tier(usdc_init)
    print(f"  Modo:        {'🧪 DRY RUN' if DRY_RUN else '🔴 LIVE'}")
    print(f"  Nivel Riesgo: {tier_init['label']}")
    _tier_eff = risk_manager.apply_risk_multiplier_caps(tier_init)
    print(f"  Max Trade:   ${_tier_eff['max_trade_usdc']:.2f} USDC | Stop Diario: -${_tier_eff['max_daily_loss']:.2f} USDC")
    print(f"  Keep-Alive:  {'⚡ ACTIVO (Persistent Session)' if os.getenv('NITRO_PERSISTENT_SESSION', 'true').lower() == 'true' else 'Desactivado'}")
    print(f"  Maker TP:    {'⚡ ACTIVO (Pre-colocación en libro)' if os.getenv('NITRO_PRE_ORDER_TP', 'true').lower() == 'true' else 'Desactivado'}")
    print(f"  Grok Oracle: {grok_status}")
    print(f"  Ciclo:       cada {CYCLE_SECONDS}s")
    print(f"  Max pos:     {tier_init.get('max_positions', risk_manager.MAX_POSITIONS)}")
    print(f"  SL / TP:     SL: {risk_manager.get_effective_stop_loss_pct()*100:.0f}%  |  TP: {risk_manager.get_effective_take_profit_pct()*100:.0f}%")
    print(f"  Dashboard:   http://localhost:8052")
    print("=" * 55 + "\n")

    # Setup ERC20+ERC1155 approvals (necesario para SELLs)
    print("  [Setup] Verificando approvals para trading...")
    try:
        from agents.executor import setup_approvals
        apr = setup_approvals()
        if apr.get("ok"):
            print(f"  [Setup] ✅ Approvals OK ({apr.get('result', 'listo')})")
        else:
            print(f"  [Setup] ⚠️  Approvals: {apr.get('error','')[:80]}")
    except Exception as e:
        print(f"  [Setup] ⚠️  Approvals error: {e}")

    print_status()
    send_startup()

    # Iniciar bot interactivo de Telegram (control móvil)
    try:
        start_telegram_bot_thread()
        print("  [Telegram] ✅ Bot interactivo iniciado (comandos móviles activos)")
    except Exception as _te:
        print(f"  [Telegram] Aviso bot interactivo: {_te}")

    # Iniciar Lead-Lag WebSocket Engine (Binance Multi-Stream 120ms)
    try:
        from agents.lead_lag_arb import start_lead_lag_engine
        start_lead_lag_engine()
        print("  [LeadLagArb] ⚡ Feed WebSocket en tiempo real activo (BTC, ETH, SOL, XRP, BNB)")
    except Exception as _lle:
        print(f"  [LeadLagArb] Aviso inicio feed: {_lle}")

    while True:
        try:
            run_cycle()
        except KeyboardInterrupt:
            print("\n[POLY-GROK NITRO] Detenido por usuario")
            break
        except Exception as e:
            print(f"[POLY-GROK NITRO] Error: {e}")
        time.sleep(CYCLE_SECONDS)

def print_status():
    usdc = get_usdc_balance()
    open_pos = risk_manager.count_open()
    grok_info = f"Grok: ON ({grok_agent.GROK_MODEL})" if grok_agent.is_grok_configured() else "Grok: OFF"
    tier_info = risk_manager.apply_risk_multiplier_caps(risk_manager.get_current_tier(usdc))
    print()
    print("=" * 55)
    print(f"  POLY-GROK NITRO — {datetime.now().strftime('%H:%M:%S')}  [{grok_info}]")
    print(f"  Nivel: {tier_info['label']} | Modo: {'🧪 DRY RUN' if DRY_RUN else '🔴 LIVE'} | USDC: ${usdc:.2f}")
    print(f"  Max Trade: ${tier_info['max_trade_usdc']:.2f} | Stop Diario: -${tier_info['max_daily_loss']:.2f}")
    print(f"  Pos: {open_pos}/{tier_info.get('max_positions', risk_manager.MAX_POSITIONS)} | Stop: {risk_manager.get_effective_stop_loss_pct()*100:.0f}% | TP: {risk_manager.get_effective_take_profit_pct()*100:.0f}%")
    print(f"  Trades/h: {risk_manager.get_trades_last_hour()}/{risk_manager.MAX_TRADES_PER_HOUR}")
    print("=" * 55)

if __name__ == "__main__":
    main()
