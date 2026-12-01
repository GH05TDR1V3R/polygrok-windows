"""
DASH NEON DESK — POLY-GROK (2026-11-05)
=======================================
Dashboard nuevo con 5 cajas, cada una al estilo de un tweet:
  01 DATA KRAKEN      (JEV Trading Desk / magenta neón)   -> operadores + matriz de evidencia + live log
  02 GROK TERMINAL    (VALIX / nube de partículas)         -> PnL wallet + decision trace + inventario + edge waterfall
  03 NIGHT CRAWLER    (RazeDen / embudo de decisiones)     -> señales -> modelo -> LLM -> ejecución -> tú
  04 JEV DESK         (kiosa / tornado rosa)               -> operadores con estado + posiciones + tickers
  05 WHALES -> NICHES (Paone / arco morado)                -> trades de ballenas + mercados donde se concentran
Sólo lee: data/scalper.db, logs/scalper.log, config/.env, data/agent_strategy_config.json.
Sin dependencias nuevas (stdlib + requests). http://localhost:8056
"""
import os, re, json, time, sqlite3, threading, collections
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "data", "scalper.db")
LOG = os.path.join(BASE, "logs", "scalper.log")
ENV = os.path.join(BASE, "config", ".env")
CFG = os.path.join(BASE, "data", "agent_strategy_config.json")
PORT = int(os.getenv("NEON_PORT", "8056"))

_prices = {s: collections.deque(maxlen=60) for s in ("BTCUSDT", "ETHUSDT", "SOLUSDT")}


def _env():
    d = {}
    try:
        for ln in open(ENV, encoding="utf-8", errors="ignore"):
            ln = ln.strip()
            if ln and not ln.startswith("#") and "=" in ln:
                k, v = ln.split("=", 1)
                d[k.strip()] = v.split(" #")[0].strip()
    except Exception:
        pass
    return d


def _price_loop():
    import requests
    while True:
        try:
            r = requests.get("https://api.binance.com/api/v3/ticker/price",
                             params={"symbols": json.dumps(list(_prices))}, timeout=4)
            if r.ok:
                for it in r.json():
                    _prices[it["symbol"]].append((time.time(), float(it["price"])))
        except Exception:
            pass
        time.sleep(4)


def _log_tail(max_bytes=600_000):
    try:
        with open(LOG, "rb") as f:
            f.seek(0, 2); size = f.tell()
            f.seek(max(0, size - max_bytes))
            return f.read().decode("utf-8", "ignore").splitlines()[1:]
    except Exception:
        return []


TS = re.compile(r"^\[(\d\d):(\d\d):(\d\d)\]\s?(.*)$")


def _age(hh, mm, ss):
    now = time.localtime()
    t = int(hh) * 3600 + int(mm) * 60 + int(ss)
    n = now.tm_hour * 3600 + now.tm_min * 60 + now.tm_sec
    return (n - t) % 86400


OPS = [  # nombre, regex en log, rol
    ("WATCHER",  r"\[WS\]|TERMINAL SNIPE|\[LeadLag|Binance|\[Scanner", "flujos de precio y libro"),
    ("ANALYST",  r"\[LateEntry\]|\[Quant|\[NewsEdge|\[ResolutionSniper", "modelo de probabilidad"),
    ("ORACLE",   r"\[LLM-Consensus\]|\[Grok|Claude", "Claude + Grok verifican"),
    ("RISK",     r"\[Risk\]|Circuit|Bloqueado", "límites y circuit breaker"),
    ("EXECUTOR", r"SIMULADO|FILLED|\[Exit\]|\[Executor\]|PARCIAL", "órdenes y salidas"),
    ("WHALES",   r"\[WhaleTrack\]", "12 wallets vigiladas"),
]


def _parse_log(lines):
    last = {o[0]: None for o in OPS}
    funnel = collections.Counter()
    stream, errors = [], 0
    for ln in lines:
        m = TS.match(ln)
        if not m:
            continue
        hh, mm, ss, msg = m.groups()
        for name, rx, _ in OPS:
            if re.search(rx, msg):
                last[name] = _age(hh, mm, ss)
        if "TERMINAL SNIPE DETECTADO" in msg or "[LateEntry]" in msg: funnel["signals"] += 1
        if "[LateEntry] skip" in msg or "[LateEntry] ⛔" in msg: funnel["dropped"] += 1
        if "[LateEntry] ✅" in msg: funnel["model_ok"] += 1
        if "[LLM-Consensus]" in msg and ("✅" in msg or "⛔" in msg): funnel["llm"] += 1
        if "SIMULADO" in msg or ("FILLED" in msg and "[Exit]" not in msg): funnel["executed"] += 1
        if re.search(r"error|Error|ERR", msg): errors += 1
        if re.search(r"✅|⛔|🎯|🛑|SIMULADO|FILLED|PARCIAL|\[Exit\]|\[LLM|\[WhaleTrack\]|\[LateEntry\]|Error", msg):
            stream.append(f"{hh}:{mm}:{ss} {msg[:120]}")
    status = []
    for name, _, role in OPS:
        a = last[name]
        st = "LIVE" if a is not None and a < 90 else ("IDLE" if a is not None and a < 1800 else "OFF")
        status.append({"name": name, "role": role, "age": a, "status": st})
    return status, dict(funnel), stream[-40:], errors


def _strategy_of(market, reason):
    m, r = (market or ""), (reason or "")
    if "[SNIPE]" in m or "Snipe" in r: return "SNIPER"
    if "Up or Down" in m: return "CRYPTO 5M/15M"
    if "Copy" in r: return "WHALE COPY"
    return "OTROS"


def _db():
    out = {"open": [], "closed": [], "whales": [], "niches": [], "by_strategy": [], "by_reason": [], "equity": []}
    try:
        c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=3)
        c.row_factory = sqlite3.Row
        out["open"] = [dict(r) for r in c.execute(
            "select id,timestamp,token_id,market,outcome,entry_price,size_usdc,size_shares from trades where status='open' order by id desc limit 12")]
        closed = [dict(r) for r in c.execute(
            "select id,timestamp,close_time,market,outcome,entry_price,exit_price,size_usdc,pnl_usdc,close_reason from trades where status='closed' order by close_time")]
        out["closed"] = closed[-15:][::-1]
        out["stats"] = _stats(closed)
        eq, acc = [], 0.0
        for t in closed:
            acc += t["pnl_usdc"] or 0; eq.append(round(acc, 3))
        out["equity"] = eq[-120:]
        agg = collections.defaultdict(lambda: [0, 0, 0.0])
        rs = collections.defaultdict(float)
        for t in closed:
            s = _strategy_of(t["market"], t["close_reason"]); p = t["pnl_usdc"] or 0
            agg[s][0] += 1; agg[s][1] += p > 0; agg[s][2] += p
            rs[re.sub(r"[+-]?\d+(\.\d+)?%|\d+min|\(.*", "", t["close_reason"] or "?").strip()[:22]] += p
        out["by_strategy"] = [{"name": k, "n": v[0], "wr": round(v[1] / v[0] * 100, 1) if v[0] else 0,
                               "pnl": round(v[2], 2)} for k, v in agg.items()]
        out["by_reason"] = sorted([{"reason": k, "pnl": round(v, 2)} for k, v in rs.items()], key=lambda x: x["pnl"])
        out["whales"] = [dict(r) for r in c.execute(
            "select timestamp,trader_name,side,outcome,price,size,market from whale_trades order by timestamp desc limit 40")]
        out["niches"] = [dict(r) for r in c.execute(
            """select substr(market,1,42) m, count(*) n, round(sum(price*size),0) usd from whale_trades
               where timestamp > strftime('%s','now') - 7*86400 group by m order by usd desc limit 6""")]
        out["whale_count"] = c.execute("select count(*) from whale_trades").fetchone()[0]
        c.close()
    except Exception as e:
        out["db_error"] = str(e)
    return out


_cache = {}
def _get(url, params=None, ttl=3.0, timeout=4):
    """GET con caché corta; prueba directo y luego por el proxy anti-DPI 127.0.0.1:1080 si existe."""
    import requests
    key = url + json.dumps(params or {}, sort_keys=True)
    c = _cache.get(key)
    if c and time.time() - c[0] < ttl:
        return c[1]
    proxies = [None]
    try:
        import socket; socket.create_connection(("127.0.0.1", 1080), timeout=.2).close()
        proxies.append({"http": "socks5h://127.0.0.1:1080", "https": "socks5h://127.0.0.1:1080"})
    except Exception:
        pass
    for px in proxies:
        try:
            r = requests.get(url, params=params, timeout=timeout, proxies=px)
            if r.ok:
                data = r.json(); _cache[key] = (time.time(), data); return data
        except Exception:
            continue
    return None


def _book(token):
    b = _get("https://clob.polymarket.com/book", {"token_id": token}, ttl=2.0)
    if not b:
        return None
    bids = sorted([(float(x["price"]), float(x["size"])) for x in b.get("bids", [])], key=lambda t: -t[0])[:10]
    asks = sorted([(float(x["price"]), float(x["size"])) for x in b.get("asks", [])], key=lambda t: t[0])[:10]
    return {"bids": bids, "asks": asks}


def _clob():
    """Libro del mercado BTC Up/Down 5m en curso (Up y Down)."""
    start = int(time.time()) // 300 * 300
    slug = f"btc-updown-5m-{start}"
    m = _get("https://gamma-api.polymarket.com/markets", {"slug": slug}, ttl=60)
    if not m:
        return {"slug": slug, "error": "sin conexión a Gamma/CLOB"}
    m = m[0]
    toks = json.loads(m.get("clobTokenIds") or "[]")
    out = {"slug": slug, "question": m.get("question"), "secs_left": start + 300 - int(time.time()), "sides": []}
    for name, tok in zip(["Up", "Down"], toks):
        bk = _book(tok) or {"bids": [], "asks": []}
        bb = bk["bids"][0][0] if bk["bids"] else None
        ba = bk["asks"][0][0] if bk["asks"] else None
        out["sides"].append({"name": name, **bk, "best_bid": bb, "best_ask": ba,
                             "spread": round(ba - bb, 3) if (bb and ba) else None})
    return out


def _marks(open_pos):
    """Precio de salida actual (mejor BID) y PnL sin realizar de cada posición abierta."""
    res = []
    for p in open_pos:
        tok = p.get("token_id")
        bid = None
        if tok and not str(tok).startswith("sim_"):
            j = _get("https://clob.polymarket.com/price", {"token_id": tok, "side": "BUY"}, ttl=4)
            try:
                bid = float(j["price"]) if j else None
            except Exception:
                bid = None
        sh = float(p.get("size_shares") or 0); cost = float(p.get("size_usdc") or 0)
        upnl = round(bid * sh - cost, 3) if bid is not None else None
        res.append({**p, "bid": bid, "upnl": upnl, "age_min": int((time.time() - (p.get("timestamp") or time.time())) / 60)})
    return res


def _stats(closed):
    pn = [float(t["pnl_usdc"] or 0) for t in closed]
    w = [x for x in pn if x > 0]; l = [x for x in pn if x < 0]
    today0 = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
    td = [float(t["pnl_usdc"] or 0) for t in closed if (t.get("close_time") or 0) >= today0]
    return {"n": len(pn), "wins": len(w), "losses": len(l),
            "wr": round(len(w) / (len(w) + len(l)) * 100, 1) if (w or l) else 0.0,
            "avg_win": round(sum(w) / len(w), 3) if w else 0, "avg_loss": round(sum(l) / len(l), 3) if l else 0,
            "pf": round(sum(w) / abs(sum(l)), 2) if l else (99 if w else 0),
            "best": round(max(pn), 3) if pn else 0, "worst": round(min(pn), 3) if pn else 0,
            "today_pnl": round(sum(td), 2), "today_n": len(td),
            "expectancy": round(sum(pn) / len(pn), 3) if pn else 0}


BWDB = os.path.join(BASE, "data", "binance_whales.db")


def _bw():
    out = {"ok": False, "events": [], "pressure": {}, "pos": {}, "hit": [], "n24": 0, "alive": None}
    if not os.path.exists(BWDB):
        return out
    try:
        c = sqlite3.connect(f"file:{BWDB}?mode=ro", uri=True, timeout=3)
        off = c.execute("select v from meta where k='offset'").fetchone()
        t = time.time() - (float(off[0]) if off else 0.0)
        out["events"] = [dict(zip(["ts", "asset", "kind", "side", "usd", "price", "detail"], r)) for r in c.execute(
            "select ts,asset,kind,side,usd,price,detail from events order by ts desc limit 30")]
        for a, b, se, wb, ws, ll, ls, sc, px, ts in c.execute(
                """select p.asset,buy_usd,sell_usd,whale_buy,whale_sell,liq_long,liq_short,score,price,ts from pressure p
                   join (select asset, max(ts) m from pressure group by asset) q on p.asset=q.asset and p.ts=q.m"""):
            hist = [r[0] for r in c.execute("select score from pressure where asset=? order by ts desc limit 60", (a,))][::-1]
            out["pressure"][a] = {"buy": b, "sell": se, "wb": wb, "ws": ws, "ll": ll, "ls": ls, "score": sc, "price": px, "hist": hist}
            out["alive"] = t - ts
        for a, tp, ta, g, tk, oi in c.execute(
                """select p.asset,top_pos_ls,top_acc_ls,global_ls,taker_bs,oi_usd from positioning p
                   join (select asset, max(ts) m from positioning group by asset) q on p.asset=q.asset and p.ts=q.m"""):
            out["pos"][a] = {"top_pos": tp, "top_acc": ta, "glob": g, "taker": tk, "oi_usd": oi}
        up = ("BUY", "SHORT_LIQ", "FROM_EXCHANGE")
        for kind, side, n, hits in c.execute(
                f"""select kind, side, count(*),
                    sum(case when (p15-price)*(case when side in {up} then 1 else -1 end) > 0 then 1 else 0 end)
                    from events where p15 is not null and price > 0 group by kind, side"""):
            out["hit"].append({"sig": f"{kind}:{side}", "n": n, "wr": round(hits / n * 100, 1) if n else 0})
        out["n24"] = c.execute("select count(*) from events where ts > ?", (t - 86400,)).fetchone()[0]
        try:
            env = _env(); bal0 = float(env.get("BW_PAPER_BALANCE", "1000") or 1000)
            cl = c.execute("select asset,ts_open,ts_close,entry,exit,pnl,fees,reason from paper where status='closed' order by ts_close").fetchall()
            op = c.execute("select asset,ts_open,entry,qty,usd from paper where status='open'").fetchall()
            pn = [r[5] or 0 for r in cl]; w = [p for p in pn if p > 0]
            day0 = t - (t % 86400)
            eq, acc = [], 0.0
            for p in pn:
                acc += p; eq.append(round(acc, 3))
            opos = []
            for a, ts0, e, q, u in op:
                last = _prices.get(f"{a}USDT")
                px = last[-1][1] if last else None
                upnl = (q * px * (1 - 0.001) - u - u * 0.001) if px else None
                opos.append({"asset": a, "entry": e, "usd": u, "px": px, "upnl": upnl, "min": int((t - ts0) / 60)})
            out["paper"] = {"n": len(pn), "wr": round(len(w) / len(pn) * 100, 1) if pn else 0, "pnl": round(sum(pn), 2),
                            "fees": round(sum(r[6] or 0 for r in cl), 2), "today": round(sum(r[5] or 0 for r in cl if (r[2] or 0) >= day0), 2),
                            "balance": round(bal0 + sum(pn), 2), "equity": eq[-120:], "open": opos,
                            "last": [{"asset": r[0], "entry": r[3], "exit": r[4], "pnl": r[5], "reason": r[7]} for r in cl[-8:][::-1]]}
        except Exception as _pe:
            out["paper"] = {"error": str(_pe)}
        out["ok"] = True
        c.close()
    except Exception as e:
        out["error"] = str(e)
    return out


def state():
    env = _env()
    try:
        cfg = json.load(open(CFG, encoding="utf-8"))
    except Exception:
        cfg = {}
    act = cfg.get("active_strategies", {})
    strategies = [{"key": k.replace("ENABLE_", ""), "on": bool(v) and env.get(k, "true").lower() != "false"}
                  for k, v in act.items()]
    status, funnel, stream, errors = _parse_log(_log_tail())
    d = _db()
    d["bw"] = _bw()
    try:
        d["open"] = _marks(d["open"])
    except Exception:
        pass
    try:
        d["clob"] = _clob()
    except Exception as e:
        d["clob"] = {"error": str(e)}
    sim_start = float(env.get("DRY_RUN_INITIAL_BALANCE", "100") or 100)
    pnl_total = d["equity"][-1] if d["equity"] else 0.0
    return {
        "now": time.strftime("%H:%M:%S"),
        "dry_run": env.get("DRY_RUN", "true").lower() == "true",
        "balance_cfg": env.get("POLYMARKET_USDC_BALANCE", "?"),
        "sim_balance": round(sim_start + pnl_total, 2),
        "pnl_total": round(pnl_total, 2),
        "strategies": strategies,
        "ops": status, "funnel": funnel, "stream": stream, "errors": errors,
        "prices": {k: [p for _, p in v] for k, v in _prices.items()},
        **d,
    }


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/api/state"):
            body = json.dumps(state(), default=str).encode()
            ctype = "application/json"
        else:
            body = HTML.encode("utf-8"); ctype = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


HTML = r"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>POLY-GROK · NEON DESK</title>
<style>
:root{--mono:ui-monospace,"JetBrains Mono","Cascadia Mono",Consolas,monospace}
*{box-sizing:border-box;margin:0;padding:0}
body{background:#050307;color:#e9e3ef;font-family:var(--mono);font-size:12px;padding:14px}
.top{display:flex;align-items:center;gap:18px;border:1px solid #2a1630;padding:10px 14px;margin-bottom:14px;background:#0a060d}
.top h1{font-size:18px;letter-spacing:4px;color:#ff3fb4;text-shadow:0 0 12px #ff3fb488}
.top .k{color:#8b7a95;font-size:10px;text-transform:uppercase;letter-spacing:1px}.top .v{font-size:15px}
.pill{padding:3px 8px;border:1px solid;font-size:10px;letter-spacing:1px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(620px,1fr));gap:14px}
.box{position:relative;overflow:hidden;min-height:470px;padding:14px;border:1px solid}
.box h2{font-size:13px;letter-spacing:3px;margin-bottom:10px;display:flex;justify-content:space-between}
.box canvas.bg{position:absolute;inset:0;width:100%;height:100%;z-index:0;pointer-events:none}
.box>*:not(canvas){position:relative;z-index:1}
.row{display:flex;gap:8px}.col{flex:1;min-width:0}
.panel{border:1px solid;padding:8px;margin-bottom:8px;background:#00000080}
.lbl{font-size:9px;letter-spacing:1.5px;text-transform:uppercase;opacity:.7;margin-bottom:4px}
.big{font-size:30px;font-weight:700}
.logl{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;line-height:15px;font-size:10.5px}
.ok{color:#43f5a0}.bad{color:#ff4d6d}.dim{opacity:.55}
.bar{height:5px;background:#ffffff18;margin-top:3px}.bar i{display:block;height:100%}
table{width:100%;border-collapse:collapse;font-size:10.5px}td{padding:2px 4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:190px}
/* 01 KRAKEN */
.kraken{border-color:#ff2fa8;background:radial-gradient(ellipse at 50% 40%,#2a0624 0,#08020a 70%)}
.kraken h2{color:#ff4fbd;text-shadow:0 0 10px #ff2fa8}.kraken .panel{border-color:#ff2fa855}
.ops{display:grid;grid-template-columns:repeat(6,1fr);gap:6px;margin-bottom:10px}
.op{border:1px solid #ff2fa855;padding:6px;background:#12030f}.op b{color:#ff7ccd;font-size:10px}
.matrix{display:grid;grid-template-columns:repeat(5,1fr);gap:2px}.matrix div{height:18px}
/* 02 GROK TERMINAL */
.grok{border-color:#222;background:#000}.grok h2{color:#ddd}.grok .panel{border-color:#ffffff22;background:#000000c0}
.grok .big{color:#fff}
/* 03 NIGHT CRAWLER */
.crawler{border-color:#34343a;background:#121214}.crawler h2{color:#fff}.crawler h2 span.t{color:#ff5c8a}
.card{border:1.5px solid;padding:8px;margin-bottom:7px;background:#18181b;display:flex;justify-content:space-between;align-items:center}
.card .n{font-size:28px;font-weight:700}
/* 04 JEV DESK */
.desk{border-color:#ff4fa3;background:radial-gradient(ellipse at 55% 60%,#3a0a2a 0,#0b0309 65%)}
.desk h2{color:#ff6fb8}.desk .panel{border-color:#ff4fa344;background:#0d040bcc}
.chip{float:right;font-size:9px;padding:1px 6px;border:1px solid}
.tick{display:flex;gap:14px;border-top:1px solid #ff4fa344;padding-top:6px;margin-top:6px}
/* 05 NICHES */
.niche{border-color:#7a2f8f;background:linear-gradient(135deg,#1a0820,#2b0d33 60%,#12051a)}
.niche h2{color:#f29bff}.niche .panel{border-color:#c05ad455;background:#1a0820cc}
.niche .hdr{display:flex;gap:14px;border:1px solid #c05ad455;padding:6px;margin-bottom:8px}
.arc{height:200px}

/* ── MOVIMIENTO GLOBAL ── */
@keyframes glowM{0%,100%{box-shadow:0 0 6px var(--g),inset 0 0 18px #0000}50%{box-shadow:0 0 22px var(--g),inset 0 0 30px var(--g2)}}
@keyframes scan{0%{transform:translateY(-100%)}100%{transform:translateY(100%)}}
@keyframes blink{0%,100%{opacity:1}50%{opacity:.25}}
@keyframes slideIn{from{opacity:0;transform:translateX(-14px)}to{opacity:1;transform:none}}
@keyframes flash{0%{background:#ffffff40}100%{background:transparent}}
@keyframes shimmer{0%{background-position:0% 50%}100%{background-position:200% 50%}}
@keyframes flick{0%,100%{opacity:1}45%{opacity:.35}55%{opacity:.9}}
@keyframes floaty{0%,100%{transform:translateY(0)}50%{transform:translateY(-3px)}}
.box{animation:glowM 4s ease-in-out infinite}
.kraken,.krk{--g:#ff2fa8aa;--g2:#ff2fa822}.grok{--g:#8be9ff55;--g2:#8be9ff11}.crawler{--g:#ff5c8a66;--g2:#ff5c8a11}
.desk{--g:#ff4fa3aa;--g2:#ff4fa322}.niche{--g:#c05ad4aa;--g2:#c05ad422}
.box::after{content:"";position:absolute;inset:0;pointer-events:none;z-index:2;background:linear-gradient(180deg,transparent 0,#ffffff09 50%,transparent 100%);height:100%;animation:scan 6s linear infinite}
.top h1{background:linear-gradient(90deg,#ff3fb4,#8be9ff,#f29bff,#ff3fb4);background-size:200% 100%;-webkit-background-clip:text;color:transparent;animation:shimmer 6s linear infinite}
.live-dot{display:inline-block;animation:blink 1.2s infinite}
.new{animation:slideIn .5s ease-out}
.flash{animation:flash 1s ease-out}
.matrix div{animation:flick 3s infinite}
.bar i{transition:width .9s cubic-bezier(.2,.8,.2,1)}
.op,.card,.chip,.panel{transition:border-color .5s, box-shadow .5s}
.card{animation:floaty 5s ease-in-out infinite}
.card:nth-child(2){animation-delay:.6s}.card:nth-child(3){animation-delay:1.2s}.card:nth-child(4){animation-delay:1.8s}.card:nth-child(5){animation-delay:2.4s}
.op.live{box-shadow:0 0 12px #ff2fa8aa;border-color:#ff6fc9}
/* ── 07 CLOB / POSICIONES / PNL ── */
.clob{grid-column:1/-1;min-height:430px;border-color:#43f5a0;background:radial-gradient(ellipse at 30% 0,#06241a 0,#020806 70%);--g:#43f5a088;--g2:#43f5a015}
.clob h2{color:#7dffc1;text-shadow:0 0 10px #43f5a0}.clob .panel{border-color:#43f5a033;background:#010805cc}
.ladder{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.lv{position:relative;display:flex;justify-content:space-between;font-size:11px;line-height:17px;padding:0 4px}
.lv i{position:absolute;top:1px;bottom:1px;z-index:-1;transition:width .8s cubic-bezier(.2,.8,.2,1)}
.lv.b i{right:0;background:#43f5a033}.lv.a i{right:0;background:#ff4d6d33}
.mid{text-align:center;padding:3px;margin:3px 0;border-top:1px dashed #ffffff22;border-bottom:1px dashed #ffffff22;font-size:10.5px}
.kpi{display:grid;grid-template-columns:repeat(3,1fr);gap:6px}.kpi div{border:1px solid #43f5a033;padding:6px}.kpi b{display:block;font-size:16px}
table.pos td{border-bottom:1px solid #ffffff10;padding:3px 4px}
/* ── 06 KRAKEN ── */
.krk{grid-column:1/-1;min-height:640px;border-color:#ff2fa8;background:#05010a}
.krk h2{color:#ff4fbd;text-shadow:0 0 12px #ff2fa8}
.krk .hud{position:absolute;z-index:3;border:1px solid #ff2fa866;background:#0a0210cc;padding:8px;font-size:10.5px}
.krk .title{position:absolute;z-index:3;left:24px;bottom:150px}
.krk .title b{font-size:30px;letter-spacing:3px;color:#fff;text-shadow:0 0 18px #ff2fa8}
.typed{color:#ff9bd8;white-space:pre;line-height:15px}
.caret{animation:blink .8s infinite;color:#ff2fa8}
</style></head><body>
<div class="top">
 <h1>POLY-GROK // NEON DESK</h1>
 <div><div class="k">modo</div><div class="v" id="mode">…</div></div>
 <div><div class="k">balance sim</div><div class="v" id="simbal">…</div></div>
 <div><div class="k">pnl total</div><div class="v" id="pnl">…</div></div>
 <div><div class="k">win rate</div><div class="v" id="hwr">…</div></div>
 <div><div class="k">pnl hoy</div><div class="v" id="htd">…</div></div>
 <div><div class="k">estrategias</div><div class="v" id="strats" style="font-size:11px">…</div></div>
 <div style="margin-left:auto"><div class="k">hora</div><div class="v" id="clock">…</div></div>
</div>
<div class="grid">

<!-- 01 DATA KRAKEN -->
<section class="box kraken"><canvas class="bg" id="cv1"></canvas>
 <h2><span>⟁ DATA KRAKEN · ABYSSAL SIGNAL ENGINE</span><span class="dim">01</span></h2>
 <div class="ops" id="k_ops"></div>
 <div class="row">
  <div class="col panel" style="max-width:250px"><div class="lbl">evidence matrix · estrategia × métrica</div><div class="matrix" id="k_matrix"></div>
   <div class="lbl" style="margin-top:8px">handoff · embudo</div><div id="k_hand"></div></div>
  <div class="col panel"><div class="lbl">live log</div><div id="k_log"></div></div>
 </div>
</section>

<!-- 02 GROK TERMINAL -->
<section class="box grok"><canvas class="bg" id="cv2"></canvas>
 <h2><span>◉ GROK BOT TERMINAL // POLY-GROK</span><span class="dim">02</span></h2>
 <div style="height:150px"></div>
 <div class="row">
  <div class="col panel"><div class="lbl">wallet · pnl</div><div class="big" id="g_pnl">…</div><canvas id="g_eq" height="60" style="width:100%"></canvas><div id="g_strat"></div></div>
  <div class="col panel"><div class="lbl">decision trace</div><div id="g_trace"></div></div>
  <div class="col panel"><div class="lbl">inventory · posiciones</div><div id="g_inv"></div><div class="lbl" style="margin-top:8px">edge waterfall · pnl por motivo</div><div id="g_wf"></div></div>
 </div>
</section>

<!-- 03 NIGHT CRAWLER -->
<section class="box crawler"><canvas class="bg" id="cv3"></canvas>
 <h2><span>NIGHT CRAWLER <span class="t">// SEÑALES → DECISIÓN</span></span><span class="dim">03</span></h2>
 <div class="row">
  <div class="col panel" style="border-color:#2c2c31"><div class="lbl">decision stream</div><div id="c_stream"></div></div>
  <div style="width:220px">
   <div class="card" style="border-color:#ff5c8a"><div><div class="lbl">señales</div>→ watcher</div><div class="n" id="c_sig">0</div></div>
   <div class="card" style="border-color:#9aa0a6"><div><div class="lbl">descartadas por código</div>→ modelo</div><div class="n" id="c_drop">0</div></div>
   <div class="card" style="border-color:#5ad1c8"><div><div class="lbl">con ventaja</div>→ late-entry ✅</div><div class="n" id="c_ok">0</div></div>
   <div class="card" style="border-color:#f39c4a"><div><div class="lbl">verificadas IA</div>→ claude + grok</div><div class="n" id="c_llm">0</div></div>
   <div class="card" style="border-color:#f5d04a"><div><div class="lbl">ejecutadas</div>→ executor</div><div class="n" id="c_exe">0</div></div>
  </div>
 </div>
</section>

<!-- 04 JEV DESK -->
<section class="box desk"><canvas class="bg" id="cv4"></canvas>
 <h2><span>J · JEV TRADING DESK</span><span class="dim">04</span></h2>
 <div class="row">
  <div class="panel" style="width:230px"><div class="lbl">operators</div><div id="d_ops"></div></div>
  <div class="col"></div>
  <div class="panel" style="width:280px"><div class="lbl">positions · sim</div><div id="d_pos"></div>
   <div class="lbl" style="margin-top:8px">risk</div><div id="d_risk"></div></div>
 </div>
 <div class="tick" id="d_tick"></div>
</section>

<!-- 05 BINANCE WHALES -> FLOW -->
<section class="box niche"><canvas class="bg" id="cv5"></canvas>
 <h2><span>BINANCE WHALES ⟶ FLOW</span><span class="dim">05</span></h2>
 <div class="hdr"><div><div class="lbl">eventos 24h</div><span id="n_cnt">0</span></div><div><div class="lbl">estado</div><span id="n_st">…</span></div><div style="flex:1"><div class="lbl">presión compradora / vendedora (15 min)</div><div id="n_press" style="display:flex;gap:14px"></div></div></div>
 <div class="arc"></div>
 <div class="row">
  <div class="col panel"><div class="lbl">ballenas · trades gigantes · liquidaciones · on-chain</div><div id="n_feed"></div></div>
  <div class="col panel" style="max-width:300px"><div class="lbl">futuros · posicionamiento</div><div id="n_pos"></div>
   <div class="lbl" style="margin-top:8px">¿aciertan? (dirección a 15 min)</div><div id="n_hit"></div></div>
 </div>
</section>

<!-- 07 CLOB · POSICIONES · PNL -->
<section class="box clob"><canvas class="bg" id="cv7"></canvas>
 <h2><span>◈ CLOB LIVE · POSICIONES · PNL</span><span class="dim" id="cl_q">07</span></h2>
 <div class="row">
  <div class="col panel"><div class="lbl">order book · <span id="cl_slug">…</span> · cierra en <span id="cl_left">…</span>s</div><div class="ladder" id="cl_ladder"></div></div>
  <div class="col panel"><div class="lbl">posiciones abiertas · pnl en vivo (al mejor bid)</div>
   <table class="pos" id="cl_pos"></table>
   <div style="margin-top:8px;display:flex;justify-content:space-between"><span class="lbl">pnl sin realizar</span><b id="cl_upnl">0</b></div>
   <div style="display:flex;justify-content:space-between"><span class="lbl">capital en juego</span><b id="cl_exp">0</b></div></div>
  <div class="col panel" style="max-width:420px"><div class="row"><canvas id="cl_wr" width="130" height="130" style="width:130px;height:130px"></canvas>
    <div class="col"><div class="lbl">pnl realizado</div><div class="big" id="cl_pnl">0</div><div class="lbl">hoy</div><div id="cl_today" style="font-size:15px">0</div></div></div>
   <div class="kpi" id="cl_kpi" style="margin-top:8px"></div>
   <canvas id="cl_eq" height="70" style="width:100%;margin-top:8px"></canvas></div>
 </div>
 <div class="row" style="margin-top:4px">
  <div class="col panel" style="border-color:#f5d04a55"><div class="lbl" style="color:#f5d04a">binance · paper trading (simulado · precios reales · comisiones 0,1%/lado)</div>
   <div class="kpi" id="bp_kpi" style="grid-template-columns:repeat(6,1fr)"></div></div>
  <div class="col panel" style="border-color:#f5d04a55"><div class="lbl">abiertas · últimas cerradas</div><div id="bp_list"></div></div>
  <div class="panel" style="width:300px;border-color:#f5d04a55"><div class="lbl">equity paper (usdt)</div><canvas id="bp_eq" height="90" style="width:100%"></canvas></div>
 </div>
</section>

<!-- 06 KRAKEN VIVO -->
<section class="box krk"><canvas class="bg" id="cv6"></canvas>
 <h2><span>⟁ JEV TRADING DESK · DATA KRAKEN</span><span class="dim">06 · ABYSSAL SIGNAL ENGINE</span></h2>
 <div class="hud" style="left:14px;top:46px;width:200px"><div class="lbl">signal in / flow</div><div id="kr_flow"></div></div>
 <div class="hud" style="right:14px;top:46px;width:230px"><div class="lbl">evidence matrix</div><div class="matrix" id="kr_matrix" style="grid-template-columns:repeat(8,1fr)"></div>
   <div class="lbl" style="margin-top:6px">handoff</div><div id="kr_hand"></div></div>
 <div class="hud" style="left:14px;top:250px;width:200px"><div class="lbl">route / ai</div><div id="kr_route"></div></div>
 <div class="title"><b>DATA KRAKEN ONLINE</b><div style="color:#ff9bd8">6 operadores · 1 señal · <span id="kr_mode"></span></div>
   <div style="color:#ff2fa8">› const kraken = new PolyGrok()<span class="caret">▌</span></div></div>
 <div class="hud" style="left:14px;bottom:14px;width:46%;height:120px;overflow:hidden"><div class="lbl">live code · engine/kraken.py</div><div class="typed" id="kr_code"></div></div>
 <div class="hud" style="right:14px;bottom:14px;width:48%;height:120px;overflow:hidden"><div class="lbl">live log</div><div id="kr_log"></div></div>
</section>
</div>
<script>
const $=id=>document.getElementById(id), S={};
const fmt=(x,d=2)=>(x>=0?'+':'')+Number(x).toFixed(d);
const esc=s=>String(s??'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
function spark(cv,arr,col){const c=cv.getContext('2d'),w=cv.width=cv.clientWidth,h=cv.height;c.clearRect(0,0,w,h);if(!arr||arr.length<2)return;
 const mn=Math.min(...arr),mx=Math.max(...arr),r=(mx-mn)||1;c.strokeStyle=col;c.lineWidth=1.5;c.beginPath();
 arr.forEach((v,i)=>{const x=i/(arr.length-1)*w,y=h-3-(v-mn)/r*(h-6);i?c.lineTo(x,y):c.moveTo(x,y)});c.stroke();}
function sparkSVG(arr,col,w=90,h=22){if(!arr||arr.length<2)return'';const mn=Math.min(...arr),mx=Math.max(...arr),r=(mx-mn)||1;
 return `<svg width="${w}" height="${h}"><polyline fill="none" stroke="${col}" stroke-width="1.3" points="${arr.map((v,i)=>`${i/(arr.length-1)*w},${h-2-(v-mn)/r*(h-4)}`).join(' ')}"/></svg>`;}
const stCol={LIVE:'#43f5a0',IDLE:'#f5d04a',OFF:'#ff4d6d'};
const NUM={};function tween(id,to,dec=0,suf=''){const el=$(id);if(!el)return;const from=NUM[id]??0;NUM[id]=to;if(from!==to){el.classList.remove('flash');void el.offsetWidth;el.classList.add('flash')}
 const t0=performance.now();(function st(t){const k=Math.min(1,(t-t0)/900),e=1-Math.pow(1-k,3),v=from+(to-from)*e;el.textContent=(dec?v.toFixed(dec):Math.round(v))+suf;if(k<1)requestAnimationFrame(st)})(t0)}
const SEEN={};function lines(key,arr,fn){const old=SEEN[key]||new Set(),nw=new Set(arr);SEEN[key]=nw;return arr.map(l=>fn(l,old.has(l)?'':'new')).join('')}

function render(s){
 $('mode').innerHTML=s.dry_run?'<span class="pill" style="color:#f5d04a">🧪 SIMULACIÓN</span>':'<span class="pill" style="color:#ff4d6d">● REAL</span>';
 $('simbal').textContent=s.sim_balance+' USDC';$('pnl').innerHTML=`<span class="${s.pnl_total>=0?'ok':'bad'}">${fmt(s.pnl_total)} USDC</span>`;
 $('strats').innerHTML=s.strategies.filter(x=>x.on).map(x=>x.key).join(' · ')||'—';$('clock').textContent=s.now;
 // 01
 $('k_ops').innerHTML=s.ops.map(o=>`<div class="op ${o.status=='LIVE'?'live':''}"><b>${o.name}</b><div style="color:${stCol[o.status]};font-size:10px"><span class="live-dot">●</span> ${o.status}</div><div class="dim" style="font-size:9px">${o.age==null?'sin datos':o.age+'s'}</div></div>`).join('');
 const cells=[];s.by_strategy.slice(0,5).forEach(b=>{const v=[b.n/50,b.wr/100,Math.max(0,b.pnl)/10,Math.max(0,-b.pnl)/10,0.3];v.forEach(x=>cells.push(Math.min(1,x)))});
 while(cells.length<25)cells.push(Math.random()*.15);
 $('k_matrix').innerHTML=cells.map((v,i)=>`<div style="background:rgba(255,47,168,${.12+v*.85});animation-delay:${(i*137%30)/10}s"></div>`).join('');
 const f=s.funnel||{},mx=Math.max(1,f.signals||0);
 $('k_hand').innerHTML=[['ANALYSIS',f.model_ok],['RISK→LLM',f.llm],['EXECUTION',f.executed]].map(([k,v])=>`<div style="display:flex;justify-content:space-between;font-size:10px"><span>${k}</span><span>${v||0}</span></div><div class="bar"><i style="width:${(v||0)/mx*100}%;background:#ff2fa8"></i></div>`).join('');
 $('k_log').innerHTML=lines('k',s.stream.slice(-14),(l,c)=>`<div class="logl ${c}" style="color:${/⛔|Error|🛑/.test(l)?'#ff6b8b':/✅|SIMULADO|FILLED|🎯/.test(l)?'#7dffc1':'#f3b6dc'}">${esc(l)}</div>`)||'<div class="dim">esperando logs/scalper.log…</div>';
 // 02
 $('g_pnl').innerHTML=`<span class="${s.pnl_total>=0?'ok':'bad'}">${fmt(s.pnl_total)}$</span>`;spark($('g_eq'),s.equity,'#8be9ff');
 $('g_strat').innerHTML=s.by_strategy.map(b=>`<div class="logl">${b.name.padEnd(14,' ')} n=${b.n} wr=${b.wr}% <span class="${b.pnl>=0?'ok':'bad'}">${fmt(b.pnl)}</span></div>`).join('');
 $('g_trace').innerHTML=lines('g',s.closed.slice(0,13).map(t=>JSON.stringify([t.id,t.pnl_usdc,t.outcome,t.market])),(j,c)=>{const t=JSON.parse(j);t.pnl_usdc=t[1];t.outcome=t[2];t.market=t[3];return `<div class="logl ${c}"><span class="${t.pnl_usdc>=0?'ok':'bad'}">${fmt(t.pnl_usdc||0,3)}</span> ${esc(t.outcome)} ${esc((t.market||'').slice(0,28))}</div>`})||'<div class="dim">sin trades cerrados</div>';
 $('g_inv').innerHTML=s.open.length?s.open.map(p=>`<div class="logl">${esc(p.outcome)} @${(+p.entry_price).toFixed(3)} $${(+p.size_usdc).toFixed(2)} ${esc((p.market||'').slice(0,22))}</div>`).join(''):'<div class="dim">0 abiertas</div>';
 const wm=Math.max(1,...s.by_reason.map(r=>Math.abs(r.pnl)));
 $('g_wf').innerHTML=s.by_reason.slice(0,7).map(r=>`<div style="display:flex;gap:6px;align-items:center;font-size:10px"><span style="width:110px" class="logl">${esc(r.reason)}</span><div style="flex:1;height:7px;background:#ffffff10"><i style="display:block;height:100%;width:${Math.abs(r.pnl)/wm*100}%;background:${r.pnl>=0?'#43f5a0':'#ff4d6d'}"></i></div><span>${fmt(r.pnl)}</span></div>`).join('');
 // 03
 tween('c_sig',f.signals||0);tween('c_drop',f.dropped||0);tween('c_ok',f.model_ok||0);tween('c_llm',f.llm||0);tween('c_exe',f.executed||0);
 $('c_stream').innerHTML=lines('c',s.stream.slice(-22),(l,c)=>`<div class="logl ${c}" style="color:${/skip|⛔/.test(l)?'#8d8d96':/✅/.test(l)?'#5ad1c8':/LLM/.test(l)?'#f39c4a':'#e8e8ea'}">${esc(l)}</div>`)||'<div class="dim">esperando decisiones…</div>';
 // 04
 const chip={LIVE:'RUN',IDLE:'IDLE',OFF:'OFF'};
 $('d_ops').innerHTML=s.ops.map(o=>{const v=o.age==null?0:Math.max(0,1-o.age/1800);return `<div style="margin-bottom:6px;font-size:10.5px">${o.name} <span class="chip" style="color:${stCol[o.status]};border-color:${stCol[o.status]}">${chip[o.status]}</span><div class="bar"><i style="width:${v*100}%;background:#ff4fa3"></i></div></div>`}).join('');
 $('d_pos').innerHTML=s.open.length?s.open.slice(0,6).map(p=>`<div class="logl">${esc(p.outcome).padEnd(5)} ${(+p.entry_price).toFixed(2)} $${(+p.size_usdc).toFixed(2)} <span class="dim">${esc((p.market||'').slice(0,20))}</span></div>`).join(''):'<div class="dim">FLAT · 0 posiciones</div>';
 $('d_risk').innerHTML=`<span class="pill" style="color:${s.errors>20?'#ff4d6d':'#43f5a0'}">RISK ${s.errors>20?'CHECK':'OK'} · errores log ${s.errors}</span>`;
 $('d_tick').innerHTML=Object.entries(s.prices).map(([k,a])=>{const l=a[a.length-1],o=a[0];const ch=l&&o?(l/o-1)*100:0;return `<div><div class="lbl">${k.replace('USDT','')}</div>${l?l.toFixed(k=='BTCUSDT'?0:2):'…'} <span class="${ch>=0?'ok':'bad'}">${fmt(ch,2)}%</span><br>${sparkSVG(a,'#ff6fb8')}</div>`}).join('')+`<div style="margin-left:auto;align-self:center" class="pill">${s.dry_run?'SIMULATED':'LIVE'}</div>`;
 // 05
 const bw=s.bw||{};tween('n_cnt',bw.n24||0);
 $('n_st').innerHTML=!bw.ok?'<span class="bad">sin datos · lanza 10_INICIAR_BINANCE_WHALES.bat</span>':(bw.alive!=null&&bw.alive<150)?'<span class="ok"><span class="live-dot">●</span> vigilando</span>':'<span style="color:#f5d04a">parado</span>';
 $('n_press').innerHTML=Object.entries(bw.pressure||{}).map(([a,p])=>{const sc=p.score||0,col=sc>=0?'#43f5a0':'#ff4d6d';return `<div style="flex:1"><b>${a}</b> <span style="color:${col}">${fmt(sc,0)}</span><div class="bar" style="position:relative;background:#ffffff14"><i style="position:absolute;left:${sc>=0?50:50+sc/2}%;width:${Math.abs(sc)/2}%;background:${col}"></i></div>${sparkSVG(p.hist,col,110,18)}</div>`}).join('')||'<span class="dim">esperando…</span>';
 const ico={BIG_TRADE:'🐋',LIQUIDATION:'💥',ONCHAIN:'⛓'};const k=n=>n>=1e6?(n/1e6).toFixed(2)+'M':(n/1e3).toFixed(0)+'k';
 $('n_feed').innerHTML=lines('n',(bw.events||[]).slice(0,13).map(e=>JSON.stringify(e)),(j,c)=>{const e=JSON.parse(j);const bull=['BUY','SHORT_LIQ','FROM_EXCHANGE'].includes(e.side);const t=new Date(e.ts*1000).toTimeString().slice(0,8);return `<div class="logl ${c}"><span class="dim">${t}</span> ${ico[e.kind]||'•'} <b>${e.asset}</b> <span style="color:${bull?'#7dffc1':'#ff8fb1'}">${e.side}</span> $${k(e.usd)} <span class="dim">${esc(e.detail)}</span></div>`})||'<div class="dim">sin eventos todavía</div>';
 $('n_pos').innerHTML=Object.entries(bw.pos||{}).map(([a,p])=>`<div class="logl"><b style="color:#f29bff">${a}</b> top L/S ${p.top_pos?.toFixed(2)??'—'} · cuentas ${p.glob?.toFixed(2)??'—'} · taker B/S ${p.taker?.toFixed(2)??'—'} · OI ${p.oi_usd?'$'+k(p.oi_usd):'—'}</div>`).join('')||'<div class="dim">—</div>';
 $('n_hit').innerHTML=(bw.hit||[]).map(h=>`<div class="logl">${esc(h.sig)} <span class="${h.wr>=55?'ok':h.wr<=45?'bad':''}">${h.wr}%</span> <span class="dim">n=${h.n}</span></div>`).join('')||'<div class="dim">se rellena tras 15 min de datos</div>';
 // 06
 $('kr_mode').textContent=s.dry_run?'SIMULATED':'LIVE';
 $('kr_flow').innerHTML=Object.entries(s.prices).map(([k,a])=>{const l=a[a.length-1],o=a[0],ch=l&&o?(l/o-1)*100:0;return `<div style="display:flex;justify-content:space-between;align-items:center"><span>${k.replace('USDT','')} <span class="${ch>=0?'ok':'bad'}">${fmt(ch,2)}%</span></span>${sparkSVG(a,'#ff2fa8',80,20)}</div>`}).join('');
 const kc=[];for(let i=0;i<64;i++)kc.push(Math.random()*.4+((i*7)%11)/22);
 $('kr_matrix').innerHTML=kc.map((v,i)=>`<div style="height:12px;background:rgba(255,47,168,${v});animation-delay:${(i%9)/3}s"></div>`).join('');
 $('kr_hand').innerHTML=s.ops.map(o=>{const v=o.age==null?.05:Math.max(.05,1-o.age/900);return `<div style="display:flex;justify-content:space-between;font-size:9.5px"><span>${o.name}</span><span>${Math.round(v*100)}%</span></div><div class="bar"><i style="width:${v*100}%;background:#ff2fa8"></i></div>`}).join('');
 $('kr_route').innerHTML=`<div>PATH  ws→model→llm</div><div>FEED  ${s.ops[0].status}</div><div>ORACLE ${s.ops[2].status}</div><div>STATUS <span class="live-dot" style="color:#43f5a0">STREAMING</span></div>`;
 $('kr_log').innerHTML=lines('kr',s.stream.slice(-7),(l,c)=>`<div class="logl ${c}" style="color:${/⛔|Error/.test(l)?'#ff6b8b':/✅|SIMULADO/.test(l)?'#7dffc1':'#f3b6dc'}">${esc(l)}</div>`)||'<div class="dim">esperando señales…</div>';
 // cabecera
 const st=s.stats||{};$('hwr').innerHTML=`<span class="${st.wr>=50?'ok':'bad'}">${st.wr||0}%</span> <span class="dim" style="font-size:10px">${st.wins||0}W/${st.losses||0}L</span>`;
 $('htd').innerHTML=`<span class="${(st.today_pnl||0)>=0?'ok':'bad'}">${fmt(st.today_pnl||0)}</span> <span class="dim" style="font-size:10px">${st.today_n||0} trades</span>`;
 // 07 CLOB
 const cb=s.clob||{};$('cl_slug').textContent=cb.question||cb.slug||'…';$('cl_left').textContent=cb.secs_left??'…';
 if(cb.sides&&cb.sides.length){const mxs=Math.max(1,...cb.sides.flatMap(x=>[...x.bids,...x.asks].map(l=>l[1])));
  $('cl_ladder').innerHTML=cb.sides.map(sd=>`<div><div style="text-align:center;color:${sd.name=='Up'?'#7dffc1':'#ff8fb1'}">${sd.name.toUpperCase()}</div>
   ${sd.asks.slice(0,7).reverse().map(([p,z])=>`<div class="lv a"><i style="width:${z/mxs*100}%"></i><span class="bad">${p.toFixed(2)}</span><span>${z.toFixed(0)}</span></div>`).join('')}
   <div class="mid">bid ${sd.best_bid??'—'} · ask ${sd.best_ask??'—'} · spread ${sd.spread??'—'}</div>
   ${sd.bids.slice(0,7).map(([p,z])=>`<div class="lv b"><i style="width:${z/mxs*100}%"></i><span class="ok">${p.toFixed(2)}</span><span>${z.toFixed(0)}</span></div>`).join('')}</div>`).join('');
 } else $('cl_ladder').innerHTML=`<div class="dim">${esc(cb.error||'cargando libro…')}</div>`;
 const op=s.open||[];let up=0,ex=0;op.forEach(p=>{up+=p.upnl||0;ex+=+p.size_usdc||0});
 $('cl_pos').innerHTML=op.length?'<tr class="dim"><td>lado</td><td>entrada</td><td>bid</td><td>$</td><td>pnl</td><td>min</td><td>mercado</td></tr>'+op.map(p=>`<tr><td>${esc(p.outcome)}</td><td>${(+p.entry_price).toFixed(3)}</td><td>${p.bid==null?'—':p.bid.toFixed(3)}</td><td>${(+p.size_usdc).toFixed(2)}</td><td class="${(p.upnl||0)>=0?'ok':'bad'}">${p.upnl==null?'—':fmt(p.upnl,3)}</td><td>${p.age_min}</td><td>${esc((p.market||'').slice(0,30))}</td></tr>`).join(''):'<tr><td class="dim">FLAT · sin posiciones abiertas</td></tr>';
 $('cl_upnl').innerHTML=`<span class="${up>=0?'ok':'bad'}">${fmt(up,3)} USDC</span>`;$('cl_exp').textContent=ex.toFixed(2)+' USDC';
 tween('cl_pnl',s.pnl_total||0,2,' $');$('cl_pnl').className='big '+((s.pnl_total||0)>=0?'ok':'bad');
 $('cl_today').innerHTML=`<span class="${(st.today_pnl||0)>=0?'ok':'bad'}">${fmt(st.today_pnl||0)} USDC</span>`;
 $('cl_kpi').innerHTML=[['trades',st.n],['win rate',(st.wr||0)+'%'],['profit factor',st.pf],['media gan.',fmt(st.avg_win||0,3)],['media pérd.',fmt(st.avg_loss||0,3)],['expectativa',fmt(st.expectancy||0,3)],['mejor',fmt(st.best||0,2)],['peor',fmt(st.worst||0,2)],['abiertas',op.length]].map(([k,v])=>`<div><span class="lbl">${k}</span><b>${v??0}</b></div>`).join('');
 spark($('cl_eq'),s.equity,'#43f5a0');
 const bp=(s.bw||{}).paper||{};
 $('bp_kpi').innerHTML=bp.error?`<div class="dim">${esc(bp.error)}</div>`:[['saldo',(bp.balance??'—')+' $'],['pnl',fmt(bp.pnl||0)],['hoy',fmt(bp.today||0)],['win rate',(bp.wr||0)+'%'],['operaciones',bp.n||0],['comisiones',(bp.fees||0)+' $']].map(([k,v])=>`<div><span class="lbl">${k}</span><b class="${k=='pnl'||k=='hoy'?((parseFloat(v)||0)>=0?'ok':'bad'):''}">${v}</b></div>`).join('');
 $('bp_list').innerHTML=((bp.open||[]).map(o=>`<div class="logl">🟡 ${o.asset} LONG @${(+o.entry).toFixed(2)} ahora ${o.px?(+o.px).toFixed(2):'…'} <span class="${(o.upnl||0)>=0?'ok':'bad'}">${o.upnl==null?'—':fmt(o.upnl,2)}</span> <span class="dim">${o.min}min</span></div>`).join('')+
   (bp.last||[]).map(r=>`<div class="logl"><span class="${(r.pnl||0)>=0?'ok':'bad'}">${fmt(r.pnl||0,2)}</span> ${r.asset} ${(+r.entry).toFixed(2)}→${(+r.exit).toFixed(2)} <span class="dim">${esc(r.reason)}</span></div>`).join(''))||'<div class="dim">esperando la primera señal (presión ≥ 60 y ballenas comprando)</div>';
 spark($('bp_eq'),bp.equity,'#f5d04a');S.wrTarget=st.wr||0;
 S.s=s;
}
// donut de win rate animado
S.wr=0;(function wr(){const c=$('cl_wr');if(c){const x=c.getContext('2d');S.wr+=((S.wrTarget||0)-S.wr)*.06;x.clearRect(0,0,130,130);
 x.lineWidth=11;x.strokeStyle='#ff4d6d55';x.beginPath();x.arc(65,65,50,0,6.28);x.stroke();
 x.strokeStyle='#43f5a0';x.shadowColor='#43f5a0';x.shadowBlur=12;x.beginPath();x.arc(65,65,50,-1.57,-1.57+S.wr/100*6.28);x.stroke();x.shadowBlur=0;
 const a=-1.57+S.wr/100*6.28+performance.now()/900;x.fillStyle='#fff';x.beginPath();x.arc(65+Math.cos(a)*50,65+Math.sin(a)*50,2.5,0,6.28);x.fill();
 x.fillStyle='#e9e3ef';x.font='bold 22px monospace';x.textAlign='center';x.fillText(S.wr.toFixed(1)+'%',65,70);x.font='9px monospace';x.fillText('WIN RATE',65,88)}
 requestAnimationFrame(wr)})();
// código que se escribe solo
const CODE=`# POLY-GROK // engine/kraken.py
kraken = Kraken(markets=['btc','eth','sol'], feeds=['clob_ws','chainlink'])
for tick in kraken.stream():
    p = late_entry.prob(tick.gap, tick.secs_left, sigma)
    edge = p - tick.ask - fee(tick.ask) - safety
    if edge < 0.03:   kraken.drop(tick)          # code says no
    elif risk.ok():   executor.fill(tick, kelly(edge))
    reporter.log(tick, p, edge)
`;let ci=0;setInterval(()=>{ci=(ci+2)%(CODE.length+120);$('kr_code').textContent=CODE.slice(0,Math.min(ci,CODE.length))},45);
async function tick(){try{render(await (await fetch('/api/state')).json())}catch(e){$('clock').textContent='sin conexión'}}
tick();setInterval(tick,3000);

// ── fondos animados (uno por estilo) ──
function setup(id){const c=$(id),x=c.getContext('2d');const rs=()=>{c.width=c.clientWidth;c.height=c.clientHeight};rs();addEventListener('resize',rs);return [c,x]}
const [c6,x6]=setup('cv6');const [c7,x7]=setup('cv7');const FLOW=[...Array(70)].map(()=>({x:Math.random(),y:Math.random(),v:.002+Math.random()*.006,b:Math.random()>.5}));const [c1,x1]=setup('cv1'),[c2,x2]=setup('cv2'),[c3,x3]=setup('cv3'),[c4,x4]=setup('cv4'),[c5,x5]=setup('cv5');
const P2=[...Array(900)].map((_,i)=>({g:i%3,a:Math.random()*6.28,r:Math.random(),s:.002+Math.random()*.006}));
const P4=[...Array(700)].map(()=>({y:Math.random(),a:Math.random()*6.28,s:.01+Math.random()*.03}));
let T=0;
function frame(){T+=1;
 // 01 tentáculos neón
 {const c=c1,x=x1,w=c.width,h=c.height;x.fillStyle='rgba(8,2,10,.25)';x.fillRect(0,0,w,h);const cx=w*.5,cy=h*.42;
  for(let k=0;k<8;k++){x.beginPath();const base=k/8*6.28+T*.002;for(let i=0;i<60;i++){const t=i/60,ang=base+Math.sin(T*.02+t*6+k)*.6*t,rad=40+t*Math.min(w,h)*.55;
   const px=cx+Math.cos(ang)*rad,py=cy+Math.sin(ang)*rad*.8;i?x.lineTo(px,py):x.moveTo(px,py)}x.strokeStyle=`rgba(255,47,168,${.25})`;x.lineWidth=2;x.stroke()}
  x.beginPath();x.arc(cx,cy,34+Math.sin(T*.05)*3,0,6.28);x.fillStyle='rgba(255,90,200,.25)';x.fill()}
 // 02 nubes de partículas por mercado
 {const c=c2,x=x2,w=c.width,h=c.height;x.fillStyle='rgba(0,0,0,.35)';x.fillRect(0,0,w,h);const ctr=[[w*.6,h*.14],[w*.35,h*.22],[w*.62,h*.3]];
  P2.forEach(p=>{p.a+=p.s;const [cx,cy]=ctr[p.g],R=60+p.r*55;x.fillStyle=p.g==1?'rgba(120,200,255,.55)':'rgba(255,90,160,.55)';x.fillRect(cx+Math.cos(p.a)*R*p.r*1.6,cy+Math.sin(p.a*1.3)*R*.5,1.4,1.4)});
  x.strokeStyle='rgba(255,255,255,.05)';for(let i=0;i<30;i++){x.beginPath();x.moveTo(ctr[0][0]+Math.sin(T*.01+i)*60,ctr[0][1]);x.lineTo(ctr[2][0]+Math.cos(T*.01+i)*60,ctr[2][1]);x.stroke()}
  x.fillStyle='#aaa';x.font='10px monospace';['BTC 15M','ETH 15M','BTC 5M'].forEach((l,i)=>x.fillText(l,ctr[i][0]+70,ctr[i][1]-20))}
 // 03 tela de araña radial
 {const c=c3,x=x3,w=c.width,h=c.height;x.clearRect(0,0,w,h);const cx=w*.55,cy=h*.5,R=Math.min(w,h)*.45;x.strokeStyle='rgba(255,255,255,.05)';
  for(let i=0;i<48;i++){const a=i/48*6.28+T*.001;x.beginPath();x.moveTo(cx,cy);x.lineTo(cx+Math.cos(a)*R,cy+Math.sin(a)*R);x.stroke()}
  for(let r=1;r<6;r++){x.beginPath();x.arc(cx,cy,R*r/6,0,6.28);x.stroke()}
  for(let k=0;k<14;k++){const a=k/14*6.28+T*.001,ph=((T*.006+k*.37)%1);x.fillStyle=['#ff5c8a','#5ad1c8','#f39c4a','#f5d04a'][k%4];x.beginPath();x.arc(cx+Math.cos(a)*R*(1-ph),cy+Math.sin(a)*R*(1-ph),2.2,0,6.28);x.fill()}
  const a=T*.01;x.strokeStyle='#ff5c8a';for(let l=0;l<8;l++){const la=a+l*.785;x.beginPath();x.moveTo(cx+Math.cos(a)*R*.8,cy+Math.sin(a)*R*.8);x.lineTo(cx+Math.cos(a)*R*.8+Math.cos(la+Math.sin(T*.2+l))*14,cy+Math.sin(a)*R*.8+Math.sin(la+Math.sin(T*.2+l))*14);x.stroke()}
  x.fillStyle='#ff5c8a';x.beginPath();x.arc(cx+Math.cos(a)*R*.8,cy+Math.sin(a)*R*.8,5,0,6.28);x.fill()}
 // 04 tornado
 {const c=c4,x=x4,w=c.width,h=c.height;x.fillStyle='rgba(11,3,9,.3)';x.fillRect(0,0,w,h);
  P4.forEach(p=>{p.a+=p.s;p.y-=.0015;if(p.y<0)p.y=1;const rad=(1-p.y)*w*.22+6;const px=w*.5+Math.cos(p.a)*rad,py=h*.08+p.y*h*.8;x.fillStyle=`rgba(255,${80+p.y*120},190,${.35+p.y*.5})`;x.fillRect(px,py,1.6,1.6)})}
 // 05 arco morado
 {const c=c5,x=x5,w=c.width,h=c.height;x.clearRect(0,0,w,h);const cx=w*.05,cy=h*.42,R=w*.5;
  for(let i=0;i<140;i++){const a=-.9+i/140*1.9,l=40+((i*37)%90)+Math.sin(T*.03+i)*8;x.strokeStyle=`rgba(242,155,255,${.12+((i*13)%10)/40})`;x.beginPath();x.moveTo(cx+Math.cos(a)*R,cy+Math.sin(a)*R);x.lineTo(cx+Math.cos(a)*(R+l),cy+Math.sin(a)*(R+l));x.stroke()}
  x.strokeStyle='rgba(255,140,255,.35)';x.lineWidth=2;x.beginPath();x.arc(cx,cy,R,-.95,1.05);x.stroke();x.lineWidth=1;
  const s=S.s;if(s&&s.bw&&s.bw.events){x.fillStyle='rgba(255,220,255,.7)';x.font='10px monospace';s.bw.events.slice(0,7).forEach((wh,i)=>{const y=108+i*18+Math.sin(T*.03+i)*3,dx=Math.pow(i-3,2)*9+Math.sin(T*.02+i*.7)*8;x.fillText(`${wh.asset} ${wh.side} $${Math.round(wh.usd/1000)}k @${(+wh.price).toFixed(2)}`.slice(0,40),w*.30+dx,y)})}}
 kraken(c6,x6);
 {const c=c7,x=x7,w=c.width,h=c.height;x.fillStyle='rgba(2,8,6,.25)';x.fillRect(0,0,w,h);FLOW.forEach(f=>{f.x+=f.b?f.v:-f.v;if(f.x>1)f.x=0;if(f.x<0)f.x=1;x.fillStyle=f.b?'rgba(67,245,160,.5)':'rgba(255,77,109,.5)';x.fillRect(f.x*w,f.y*h,8,1.5)})}
 requestAnimationFrame(frame)}
// ── KRAKEN propio (procedural): 8 tentáculos, ventosas, ojos, partículas; cada tentáculo = un operador ──
const BUB=[...Array(120)].map(()=>({x:Math.random(),y:Math.random(),s:.0006+Math.random()*.002,r:.5+Math.random()*2}));
const SPARK=[...Array(80)].map(()=>({k:Math.floor(Math.random()*8),t:Math.random(),s:.004+Math.random()*.01}));
function kraken(c,x){const w=c.width,h=c.height,cx=w*.5,cy=h*.33,S2=Math.min(w,h*1.4);
 x.fillStyle='rgba(5,1,10,.35)';x.fillRect(0,0,w,h);
 // anillos y rejilla de fondo
 x.strokeStyle='rgba(255,47,168,.07)';for(let r=1;r<7;r++){x.beginPath();x.arc(cx,cy+40,r*S2*.07+(T*.3%(S2*.07)),0,6.28);x.stroke()}
 BUB.forEach(b=>{b.y-=b.s;if(b.y<0){b.y=1;b.x=Math.random()}x.fillStyle='rgba(255,140,220,.35)';x.beginPath();x.arc(b.x*w,b.y*h,b.r,0,6.28);x.fill()});
 const ops=(S.s&&S.s.ops)||[];const act=k=>{const o=ops[k%Math.max(1,ops.length)];return o?(o.status=='LIVE'?1:o.status=='IDLE'?.55:.25):.5};
 const tips=[];
 // tentáculos (detrás del manto)
 for(let k=0;k<8;k++){const side=k<4?-1:1,idx=k%4;const base=Math.PI/2+side*(.25+idx*.42);
  const N=46,L=S2*(.29+.05*Math.sin(k*1.7)),bx=cx+Math.cos(base)*S2*.07,by=cy+S2*.07;
  let px=bx,py=by,ang=base;const pts=[];
  for(let i=0;i<=N;i++){const t=i/N;ang=base+side*(.9*t*t)+Math.sin(T*.025+t*5+k*1.3)*.55*t;pts.push([px,py,ang]);px+=Math.cos(ang)*L/N;py+=Math.sin(ang)*L/N}
  const a=act(k),L2=[],R2=[];pts.forEach(([X,Y,A],i)=>{const t=i/N,wd=S2*.026*(1-t)+1.2,nx=-Math.sin(A),ny=Math.cos(A);L2.push([X+nx*wd,Y+ny*wd]);R2.push([X-nx*wd,Y-ny*wd])});
  const g=x.createLinearGradient(bx,by,px,py);g.addColorStop(0,`rgba(${140+60*a},40,${190+40*a},.95)`);g.addColorStop(1,`rgba(255,${60+120*a},210,${.5+.4*a})`);
  x.beginPath();L2.forEach(([X,Y],i)=>i?x.lineTo(X,Y):x.moveTo(X,Y));R2.reverse().forEach(([X,Y])=>x.lineTo(X,Y));x.closePath();
  x.shadowColor='#ff2fa8';x.shadowBlur=14*a;x.fillStyle=g;x.fill();x.shadowBlur=0;
  // ventosas
  for(let i=4;i<N;i+=3){const [X,Y,A]=pts[i],t=i/N,wd=S2*.026*(1-t)+1.2,nx=-Math.sin(A),ny=Math.cos(A),r=Math.max(1,wd*.45);
   const sx=X-nx*wd*.55*side,sy=Y-ny*wd*.55*side;x.beginPath();x.arc(sx,sy,r,0,6.28);x.strokeStyle=`rgba(255,${180+60*a},240,${.35+.4*a})`;x.lineWidth=1.2;x.stroke();
   x.beginPath();x.arc(sx,sy,r*.4,0,6.28);x.fillStyle=`rgba(255,120,220,${.25+.5*a*(.5+.5*Math.sin(T*.1+i))})`;x.fill()}
  tips.push([px,py,k,a]);}
 // chispas de datos recorriendo tentáculos
 SPARK.forEach(sp=>{sp.t+=sp.s;if(sp.t>1)sp.t=0});
 // manto
 const mr=S2*.105,pulse=1+Math.sin(T*.04)*.03;
 const mg=x.createRadialGradient(cx-mr*.3,cy-mr*.5,mr*.1,cx,cy,mr*1.4);mg.addColorStop(0,'#ffd1f2');mg.addColorStop(.25,'#ff5fc8');mg.addColorStop(.7,'#9d1fbf');mg.addColorStop(1,'#3b0650');
 x.save();x.translate(cx,cy);x.scale(pulse,pulse);x.shadowColor='#ff2fa8';x.shadowBlur=40;x.beginPath();x.ellipse(0,-mr*.35,mr*.95,mr*1.35,0,0,6.28);x.fillStyle=mg;x.fill();x.shadowBlur=0;
 // circuitos en el manto
 x.strokeStyle='rgba(255,255,255,.35)';x.lineWidth=1;for(let i=-4;i<=4;i++){x.beginPath();x.moveTo(i*mr*.18,-mr*1.5);x.bezierCurveTo(i*mr*.25,-mr*.8,i*mr*.15+Math.sin(T*.03+i)*4,-mr*.2,i*mr*.12,mr*.6);x.stroke()}
 const sp=((T*.012)%1);x.fillStyle='rgba(255,255,255,.9)';for(let i=-4;i<=4;i+=2){x.beginPath();x.arc(i*mr*.18+(i*mr*.12-i*mr*.18)*sp,-mr*1.5+sp*mr*2.1,2.2,0,6.28);x.fill()}
 // ojos
 [-1,1].forEach(e=>{const ex=e*mr*.42,ey=mr*.35,bl=Math.sin(T*.013)>.97?.15:1;x.beginPath();x.ellipse(ex,ey,mr*.17,mr*.13*bl,0,0,6.28);x.fillStyle='#14001c';x.fill();
  x.beginPath();x.ellipse(ex+Math.sin(T*.01)*3,ey,mr*.07,mr*.07*bl,0,0,6.28);x.shadowColor='#fff';x.shadowBlur=18;x.fillStyle='#ffe6ff';x.fill();x.shadowBlur=0});
 x.restore();
 // etiquetas de operadores en las puntas
 x.font='10px monospace';tips.forEach(([X,Y,k,a])=>{const o=ops[k%Math.max(1,ops.length)];if(!o||k>=ops.length)return;x.fillStyle=a>.9?'#7dffc1':a>.5?'#f5d04a':'#ff6b8b';x.beginPath();x.arc(X,Y,3+2*Math.sin(T*.1+k),0,6.28);x.fill();x.fillStyle='#ffd6f3';x.fillText(o.name+' · '+o.status,X+8,Y+3)});
}
frame();
</script></body></html>"""

if __name__ == "__main__":
    threading.Thread(target=_price_loop, daemon=True).start()
    print(f"NEON DESK en http://localhost:{PORT}  (Ctrl+C para cerrar)")
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
