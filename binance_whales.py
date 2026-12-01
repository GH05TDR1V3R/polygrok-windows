"""
BINANCE WHALES — flujo de dinero grande en Binance (POLY-GROK, 2026-11-05)
=========================================================================
Fuentes públicas (sin clave):
  1. Trades gigantes spot en tiempo real  (wss stream.binance.com  <sym>@aggTrade)
  2. Liquidaciones de futuros             (wss fstream.binance.com <sym>@forceOrder)
  3. Posicionamiento futuros cada 5 min   (top traders L/S, cuentas L/S, taker buy/sell, open interest)
  4. On-chain (opcional, ETHERSCAN_API_KEY): movimientos grandes de WHALE_WALLETS hacia/desde Binance

Todo se guarda en data/binance_whales.db. Cada evento guarda el precio en ese momento y,
pasados 5/15/60 minutos, el precio posterior -> así medimos si la señal ACIERTA.
SOLO REGISTRA y hace PAPER TRADING (operaciones simuladas con precios reales). No envía órdenes.

Uso:
    python binance_whales.py            # arranca el vigilante
    python binance_whales.py --report   # informe de acierto de las señales
Configuración en config/.env (opcional):
    BW_ASSETS=BTC,ETH,SOL
    BW_MIN_USD_BTC=250000  BW_MIN_USD_ETH=150000  BW_MIN_USD_SOL=75000
    BW_MIN_LIQ_USD=50000   BW_ONCHAIN_MIN_ETH=100
"""
import os, sys, json, time, math, sqlite3, asyncio, threading
from collections import deque, defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "data", "binance_whales.db")
LOG = os.path.join(BASE, "logs", "binance_whales.log")


def _load_env():
    env = {}
    try:
        for ln in open(os.path.join(BASE, "config", ".env"), encoding="utf-8", errors="ignore"):
            ln = ln.strip()
            if ln and not ln.startswith("#") and "=" in ln:
                k, v = ln.split("=", 1)
                env[k.strip()] = v.split(" #")[0].strip()
    except Exception:
        pass
    return env


ENV = _load_env()
G = lambda k, d: os.getenv(k) or ENV.get(k) or d
ASSETS = [a.strip().upper() for a in G("BW_ASSETS", "BTC,ETH,SOL").split(",") if a.strip()]
MIN_USD = {a: float(G(f"BW_MIN_USD_{a}", {"BTC": 250000, "ETH": 150000, "SOL": 75000}.get(a, 100000))) for a in ASSETS}
MIN_LIQ = float(G("BW_MIN_LIQ_USD", 50000))
ONCHAIN_MIN_ETH = float(G("BW_ONCHAIN_MIN_ETH", 100))
ETHERSCAN = G("ETHERSCAN_API_KEY", "")
WATCH = [w.strip().lower() for w in G("WHALE_WALLETS", "").split(",") if w.strip().startswith("0x")]
# Monederos públicos conocidos de Binance (etiquetados en Etherscan)
BINANCE_WALLETS = {
    "0x0000000000000000000000000000000000000000": "Binance 14",
    "0x0000000000000000000000000000000000000000": "Binance 15",
    "0x0000000000000000000000000000000000000000": "Binance 16",
    "0x0000000000000000000000000000000000000000": "Binance 17",
    "0x0000000000000000000000000000000000000000": "Binance 7",
    "0x0000000000000000000000000000000000000000": "Binance 8",
}

# ── PAPER TRADING (fase 1: simulado, precios reales, comisiones reales) ──
PAPER = G("BW_PAPER", "true").lower() in ("true", "1", "yes")
P_BAL0 = float(G("BW_PAPER_BALANCE", 1000))       # saldo virtual inicial (USDT)
P_SIZE = float(G("BW_PAPER_USD", 100))            # tamaño por operación
P_ENTRY = float(G("BW_ENTRY_SCORE", 60))          # presión mínima para comprar
P_EXIT_SCORE = float(G("BW_EXIT_SCORE", -40))     # salir si la presión se gira
P_TP = float(G("BW_TP_PCT", 0.6)) / 100
P_SL = float(G("BW_SL_PCT", 0.4)) / 100
P_MAXMIN = float(G("BW_MAX_HOLD_MIN", 60))
P_FEE = float(G("BW_FEE", 0.001))                 # 0,1% por lado (spot Binance)
P_SLIP = float(G("BW_SLIPPAGE", 0.0002))          # 0,02% de deslizamiento
P_COOLDOWN = float(G("BW_COOLDOWN_MIN", 10)) * 60
P_MAX_DAILY_LOSS = float(G("BW_MAX_DAILY_LOSS", 30))
_cool = {}
_score = {}

_offset = 0.0           # reloj del PC - hora Binance (el PC puede ir adelantado)
_last_price = {}        # asset -> último precio
_flow = defaultdict(lambda: deque(maxlen=20000))   # asset -> (ts, signed_usd) de TODOS los trades
_lock = threading.Lock()


def now():
    return time.time() - _offset


def log(msg):
    line = time.strftime("[%H:%M:%S] ", time.localtime(now())) + msg
    print(line, flush=True)
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def db():
    c = sqlite3.connect(DB, timeout=10)
    c.execute("""CREATE TABLE IF NOT EXISTS events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, asset TEXT, kind TEXT, side TEXT,
        usd REAL, price REAL, detail TEXT, p5 REAL, p15 REAL, p60 REAL)""")
    c.execute("CREATE INDEX IF NOT EXISTS ix_ev_ts ON events(ts)")
    c.execute("""CREATE TABLE IF NOT EXISTS positioning(
        ts REAL, asset TEXT, top_pos_ls REAL, top_acc_ls REAL, global_ls REAL,
        taker_bs REAL, open_interest REAL, oi_usd REAL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS pressure(
        ts REAL, asset TEXT, buy_usd REAL, sell_usd REAL, whale_buy REAL, whale_sell REAL,
        liq_long REAL, liq_short REAL, score REAL, price REAL)""")
    c.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")
    c.execute("""CREATE TABLE IF NOT EXISTS paper(
        id INTEGER PRIMARY KEY AUTOINCREMENT, asset TEXT, side TEXT, ts_open REAL, entry REAL, qty REAL,
        usd REAL, score_open REAL, status TEXT DEFAULT 'open', ts_close REAL, exit REAL,
        fees REAL, pnl REAL, reason TEXT)""")
    return c


def save_event(asset, kind, side, usd, price, detail="", ts=None):
    with _lock:
        c = db()
        c.execute("INSERT INTO events(ts,asset,kind,side,usd,price,detail) VALUES (?,?,?,?,?,?,?)",
                  (ts or now(), asset, kind, side, round(usd, 2), price, detail[:200]))
        c.commit(); c.close()


# ─────────────────────────── REST ───────────────────────────
def _get(url, params=None, timeout=8):
    import requests
    try:
        r = requests.get(url, params=params, timeout=timeout, proxies={"http": None, "https": None})
        if r.ok:
            return r.json()
    except Exception:
        pass
    return None


def sync_clock():
    global _offset
    j = _get("https://api.binance.com/api/v3/time")
    if j and "serverTime" in j:
        _offset = time.time() - j["serverTime"] / 1000.0
        if abs(_offset) > 5:
            log(f"[Clock] ⚠️ Reloj del PC desfasado {_offset:+.0f}s respecto a Binance — corrigiendo")
        with _lock:
            c = db(); c.execute("INSERT OR REPLACE INTO meta VALUES('offset',?)", (str(_offset),)); c.commit(); c.close()


def price_at(asset, ts):
    """Cierre de la vela de 1 minuto que contiene ts (hora Binance)."""
    j = _get("https://api.binance.com/api/v3/klines",
             {"symbol": f"{asset}USDT", "interval": "1m", "startTime": int(ts * 1000), "limit": 1})
    try:
        return float(j[0][4])
    except Exception:
        return None


def positioning_loop():
    F = "https://fapi.binance.com"
    while True:
        for a in ASSETS:
            s = f"{a}USDT"
            def last(path, key):
                j = _get(F + path, {"symbol": s, "period": "5m", "limit": 1})
                try:
                    return float(j[-1][key])
                except Exception:
                    return None
            top_pos = last("/futures/data/topLongShortPositionRatio", "longShortRatio")
            top_acc = last("/futures/data/topLongShortAccountRatio", "longShortRatio")
            glob = last("/futures/data/globalLongShortAccountRatio", "longShortRatio")
            taker = last("/futures/data/takerlongshortRatio", "buySellRatio")
            oi = _get(F + "/fapi/v1/openInterest", {"symbol": s})
            oi_v = float(oi["openInterest"]) if oi and "openInterest" in oi else None
            px = _last_price.get(a)
            with _lock:
                c = db()
                c.execute("INSERT INTO positioning VALUES (?,?,?,?,?,?,?,?)",
                          (now(), a, top_pos, top_acc, glob, taker, oi_v, (oi_v * px) if (oi_v and px) else None))
                c.commit(); c.close()
        time.sleep(300)


def evaluator_loop():
    """Rellena p5/p15/p60 de cada evento cuando ha pasado el tiempo: así sabemos si acertó."""
    while True:
        try:
            with _lock:
                c = db()
                rows = c.execute("""SELECT id,ts,asset,p5,p15,p60 FROM events
                                    WHERE (p5 IS NULL AND ts < ?) OR (p15 IS NULL AND ts < ?) OR (p60 IS NULL AND ts < ?)
                                    ORDER BY ts LIMIT 40""", (now() - 330, now() - 930, now() - 3630)).fetchall()
                c.close()
            for eid, ts, a, p5, p15, p60 in rows:
                upd = {}
                if p5 is None and now() - ts > 330: upd["p5"] = price_at(a, ts + 300)
                if p15 is None and now() - ts > 930: upd["p15"] = price_at(a, ts + 900)
                if p60 is None and now() - ts > 3630: upd["p60"] = price_at(a, ts + 3600)
                upd = {k: v for k, v in upd.items() if v is not None}
                if upd:
                    with _lock:
                        c = db()
                        c.execute(f"UPDATE events SET {','.join(k + '=?' for k in upd)} WHERE id=?", (*upd.values(), eid))
                        c.commit(); c.close()
                time.sleep(0.25)
        except Exception as e:
            log(f"[Eval] error: {e}")
        time.sleep(30)


def pressure_loop():
    """Cada minuto: presión compradora/vendedora de los últimos 15 min por activo (score -100..+100)."""
    while True:
        time.sleep(60)
        pressure_step()


def pressure_step():
        t = now()
        try:
            with _lock:
                c = db()
                for a in ASSETS:
                    fl = [x for x in list(_flow[a]) if x[0] >= t - 900]
                    buy = sum(v for _, v in fl if v > 0); sell = -sum(v for _, v in fl if v < 0)
                    ev = c.execute("SELECT kind,side,usd FROM events WHERE asset=? AND ts>=?", (a, t - 900)).fetchall()
                    wb = sum(u for k, s, u in ev if k == "BIG_TRADE" and s == "BUY")
                    ws = sum(u for k, s, u in ev if k == "BIG_TRADE" and s == "SELL")
                    ll = sum(u for k, s, u in ev if k == "LIQUIDATION" and s == "LONG_LIQ")
                    ls = sum(u for k, s, u in ev if k == "LIQUIDATION" and s == "SHORT_LIQ")
                    tot = buy + sell
                    imb = (buy - sell) / tot if tot else 0.0                    # flujo agresor total
                    wimb = (wb - ws) / (wb + ws) if (wb + ws) else 0.0          # sólo ballenas
                    score = round(100 * math.tanh(1.6 * (0.6 * wimb + 0.4 * imb)), 1)
                    c.execute("INSERT INTO pressure VALUES (?,?,?,?,?,?,?,?,?,?)",
                              (t, a, buy, sell, wb, ws, ll, ls, score, _last_price.get(a)))
                    _score[a] = (score, wb, ws)
                c.execute("DELETE FROM pressure WHERE ts < ?", (t - 7 * 86400,))
                c.commit(); c.close()
            if PAPER:
                paper_entries()
        except Exception as e:
            log(f"[Pressure] error: {e}")


# ─────────────────────────── PAPER TRADING ───────────────────────────
def paper_state(c):
    closed = c.execute("SELECT pnl, ts_close FROM paper WHERE status='closed'").fetchall()
    realized = sum(p or 0 for p, _ in closed)
    day0 = now() - (now() % 86400)
    today = sum(p or 0 for p, tc in closed if (tc or 0) >= day0)
    used = c.execute("SELECT COALESCE(SUM(usd),0) FROM paper WHERE status='open'").fetchone()[0]
    return P_BAL0 + realized, today, used


def paper_entries():
    """Compra (simulada) si la presión supera el umbral y las ballenas compran más de lo que venden."""
    with _lock:
        c = db()
        bal, today, used = paper_state(c)
        for a, (score, wb, ws) in list(_score.items()):
            px = _last_price.get(a)
            if not px or score < P_ENTRY or wb <= ws:
                continue
            if today <= -P_MAX_DAILY_LOSS:
                continue
            if now() - _cool.get(a, 0) < P_COOLDOWN:
                continue
            if c.execute("SELECT 1 FROM paper WHERE asset=? AND status='open'", (a,)).fetchone():
                continue
            if bal - used < P_SIZE:
                continue
            entry = px * (1 + P_SLIP)
            qty = P_SIZE / entry
            c.execute("INSERT INTO paper(asset,side,ts_open,entry,qty,usd,score_open) VALUES (?,?,?,?,?,?,?)",
                      (a, "LONG", now(), entry, qty, P_SIZE, score))
            used += P_SIZE
            log(f"[Paper] 🟢 COMPRA {a} ${P_SIZE:.0f} @ {entry:,.2f} (presión {score:+.0f}, ballenas compra ${wb:,.0f} vs venta ${ws:,.0f})")
        c.commit(); c.close()


def paper_exits_loop():
    while True:
        time.sleep(3)
        if not PAPER:
            continue
        try:
            with _lock:
                c = db()
                for pid, a, ts0, entry, qty, usd in c.execute(
                        "SELECT id,asset,ts_open,entry,qty,usd FROM paper WHERE status='open'").fetchall():
                    px = _last_price.get(a)
                    if not px:
                        continue
                    ch = px / entry - 1
                    sc = _score.get(a, (0, 0, 0))[0]
                    reason = None
                    if ch >= P_TP: reason = f"TP +{ch*100:.2f}%"
                    elif ch <= -P_SL: reason = f"SL {ch*100:.2f}%"
                    elif sc <= P_EXIT_SCORE: reason = f"Presión girada ({sc:+.0f})"
                    elif now() - ts0 >= P_MAXMIN * 60: reason = f"Tiempo {P_MAXMIN:.0f}min"
                    if reason:
                        exitp = px * (1 - P_SLIP)
                        fees = usd * P_FEE + qty * exitp * P_FEE
                        pnl = qty * exitp - usd - fees
                        c.execute("UPDATE paper SET status='closed',ts_close=?,exit=?,fees=?,pnl=?,reason=? WHERE id=?",
                                  (now(), exitp, fees, pnl, reason, pid))
                        _cool[a] = now()
                        log(f"[Paper] {'✅' if pnl > 0 else '❌'} VENTA {a} @ {exitp:,.2f} | {reason} | PnL {pnl:+.2f} USDT (comisiones {fees:.2f})")
                c.commit(); c.close()
        except Exception as e:
            log(f"[Paper] error: {e}")


def onchain_loop():
    if not ETHERSCAN or not WATCH:
        log("[OnChain] desactivado (falta ETHERSCAN_API_KEY o WHALE_WALLETS)")
        return
    seen = set()
    first = True
    while True:
        for w in WATCH:
            j = _get("https://api.etherscan.io/v2/api", {"chainid": 1, "module": "account", "action": "txlist",
                     "address": w, "page": 1, "offset": 15, "sort": "desc", "apikey": ETHERSCAN})
            for tx in (j or {}).get("result", []) if isinstance((j or {}).get("result"), list) else []:
                h = tx.get("hash")
                if not h or h in seen:
                    continue
                seen.add(h)
                if first:
                    continue                      # no inundar con el histórico al arrancar
                eth = int(tx.get("value", "0") or 0) / 1e18
                if eth < ONCHAIN_MIN_ETH:
                    continue
                to, fr = tx.get("to", "").lower(), tx.get("from", "").lower()
                if to in BINANCE_WALLETS:
                    side, det = "TO_EXCHANGE", f"{fr[:10]} -> {BINANCE_WALLETS[to]}"
                elif fr in BINANCE_WALLETS:
                    side, det = "FROM_EXCHANGE", f"{BINANCE_WALLETS[fr]} -> {to[:10]}"
                else:
                    side, det = "WALLET_MOVE", f"{fr[:10]} -> {to[:10]}"
                px = _last_price.get("ETH") or 0
                save_event("ETH", "ONCHAIN", side, eth * px, px, f"{eth:.1f} ETH {det}", ts=float(tx.get("timeStamp", now())))
                log(f"[OnChain] 🐋 {eth:,.1f} ETH {side} {det}")
            time.sleep(0.4)
        first = False
        time.sleep(120)


# ─────────────────────────── WebSockets ───────────────────────────
async def _ws(url, handler, name):
    import websockets
    while True:
        try:
            async with websockets.connect(url, proxy=None, ping_interval=20, ping_timeout=20, max_size=2**22) as ws:
                log(f"[WS] ✅ {name} conectado")
                async for raw in ws:
                    try:
                        handler(json.loads(raw).get("data") or {})
                    except Exception:
                        pass
        except TypeError:
            # websockets antiguo sin parámetro proxy
            async with websockets.connect(url, ping_interval=20, ping_timeout=20) as ws:
                async for raw in ws:
                    handler(json.loads(raw).get("data") or {})
        except Exception as e:
            log(f"[WS] {name} reconectando: {str(e)[:80]}")
            await asyncio.sleep(5)


def on_agg(d):
    """aggTrade: m=True -> el comprador es maker -> el agresor VENDIÓ."""
    s = d.get("s", "")
    a = s.replace("USDT", "")
    if a not in MIN_USD:
        return
    p, q, ts = float(d["p"]), float(d["q"]), d.get("T", 0) / 1000.0
    usd = p * q
    _last_price[a] = p
    side = "SELL" if d.get("m") else "BUY"
    _flow[a].append((ts, usd if side == "BUY" else -usd))
    if usd >= MIN_USD[a]:
        save_event(a, "BIG_TRADE", side, usd, p, f"{q:,.3f} {a} @ {p:,.2f}", ts=ts)
        log(f"[BigTrade] {'🟢' if side == 'BUY' else '🔴'} {a} {side} ${usd:,.0f} @ {p:,.2f}")


def on_liq(d):
    """forceOrder: S=SELL -> se liquida un LARGO (venta forzada); S=BUY -> se liquida un CORTO."""
    o = d.get("o") or {}
    a = o.get("s", "").replace("USDT", "")
    if a not in MIN_USD:
        return
    px = float(o.get("ap") or o.get("p") or 0)
    usd = px * float(o.get("z") or o.get("q") or 0)
    if usd < MIN_LIQ:
        return
    side = "LONG_LIQ" if o.get("S") == "SELL" else "SHORT_LIQ"
    save_event(a, "LIQUIDATION", side, usd, px, f"{side} ${usd:,.0f} @ {px:,.2f}", ts=o.get("T", 0) / 1000.0 or None)
    log(f"[Liq] 💥 {a} {side} ${usd:,.0f} @ {px:,.2f}")


def run():
    os.makedirs(os.path.join(BASE, "data"), exist_ok=True)
    db().close()
    sync_clock()
    log(f"===== BINANCE WHALES arrancado · activos {ASSETS} · umbrales {MIN_USD} · liq ≥ ${MIN_LIQ:,.0f} =====")
    if PAPER:
        log(f"[Paper] Modo papel ON · saldo {P_BAL0:.0f} USDT · ${P_SIZE:.0f}/op · entrada presión ≥ {P_ENTRY:.0f} · TP {P_TP*100:.2f}% · SL {P_SL*100:.2f}% · comisión {P_FEE*100:.2f}%/lado")
    for fn in (positioning_loop, evaluator_loop, pressure_loop, onchain_loop, paper_exits_loop):
        threading.Thread(target=fn, daemon=True).start()
    def _resync():
        while True:
            time.sleep(600); sync_clock()
    threading.Thread(target=_resync, daemon=True).start()
    spot = "wss://stream.binance.com:9443/stream?streams=" + "/".join(f"{a.lower()}usdt@aggTrade" for a in ASSETS)
    fut = "wss://fstream.binance.com/stream?streams=" + "/".join(f"{a.lower()}usdt@forceOrder" for a in ASSETS)

    async def main():
        await asyncio.gather(_ws(spot, on_agg, "spot aggTrade"), _ws(fut, on_liq, "futuros liquidaciones"))
    asyncio.run(main())


def report():
    """¿Aciertan las señales? Dirección esperada: BUY/SHORT_LIQ/FROM_EXCHANGE -> sube; SELL/LONG_LIQ/TO_EXCHANGE -> baja."""
    c = db()
    rows = c.execute("SELECT kind,side,asset,usd,price,p5,p15,p60 FROM events WHERE price>0").fetchall()
    up = {"BUY", "SHORT_LIQ", "FROM_EXCHANGE"}
    stats = defaultdict(lambda: {"n": 0, "h5": [0, 0], "h15": [0, 0], "h60": [0, 0], "r15": []})
    for kind, side, a, usd, p, p5, p15, p60 in rows:
        k = f"{kind}:{side}"
        st = stats[k]; st["n"] += 1
        sign = 1 if side in up else -1
        for lbl, pp in (("h5", p5), ("h15", p15), ("h60", p60)):
            if pp:
                st[lbl][1] += 1
                st[lbl][0] += (pp - p) * sign > 0
        if p15:
            st["r15"].append((p15 / p - 1) * 100 * sign)
    print(f"\n{'SEÑAL':<26}{'N':>6}{'acierto 5m':>13}{'acierto 15m':>13}{'acierto 60m':>13}{'mov.medio 15m':>15}")
    for k, st in sorted(stats.items()):
        f = lambda h: f"{h[0] / h[1] * 100:5.1f}% ({h[1]})" if h[1] else "   —"
        r = f"{sum(st['r15']) / len(st['r15']):+.3f}%" if st["r15"] else "—"
        print(f"{k:<26}{st['n']:>6}{f(st['h5']):>13}{f(st['h15']):>13}{f(st['h60']):>13}{r:>15}")
    print("\nAcierto > 55% con bastantes muestras (N>100) = señal con posible ventaja. Cerca de 50% = ruido.\n")
    pr = c.execute("SELECT asset,pnl,fees,reason FROM paper WHERE status='closed'").fetchall()
    if pr:
        w = [p for _, p, _, _ in pr if p > 0]; l = [p for _, p, _, _ in pr if p <= 0]
        print(f"PAPER TRADING: {len(pr)} operaciones · win rate {len(w)/len(pr)*100:.1f}% · PnL {sum(p for _,p,_,_ in pr):+.2f} USDT"
              f" · comisiones {sum(f for _,_,f,_ in pr):.2f} · media gan {sum(w)/len(w) if w else 0:+.2f} · media pérd {sum(l)/len(l) if l else 0:+.2f}")
        for a in sorted({x[0] for x in pr}):
            sub = [p for aa, p, _, _ in pr if aa == a]
            print(f"   {a}: {len(sub)} ops · PnL {sum(sub):+.2f}")
    else:
        print("PAPER TRADING: aún sin operaciones cerradas.")


if __name__ == "__main__":
    if "--report" in sys.argv:
        report()
    else:
        try:
            run()
        except KeyboardInterrupt:
            log("Detenido por el usuario")
