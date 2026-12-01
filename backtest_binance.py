"""
BACKTEST 6 MESES — estrategia "ballenas Binance" (POLY-GROK, 2026-11-05)
=======================================================================
Reproduce con HISTÓRICO REAL las reglas del paper trading de binance_whales.py:
  - presión (-100..+100) = 0.6 * desequilibrio de los "minutos ballena" + 0.4 * desequilibrio total (15 min)
      · desequilibrio = (compra agresiva - venta agresiva) / total   (taker buy vs sell de las velas de 1m)
      · "minuto ballena" = minuto con volumen > WHALE_MULT × mediana de la última hora
  - entra LARGO si presión >= ENTRY y las ballenas compran más que venden
  - sale por TP / SL (con máximos y mínimos de cada minuto; si tocan ambos, cuenta SL), presión girada,
    tiempo máximo; comisión 0,1% por lado + deslizamiento; enfriamiento; freno de pérdida diaria
"Aprender" = walk-forward: optimiza en los primeros meses y VALIDA en los meses que no ha visto.

Uso:
    python backtest_binance.py                 # 6 meses, BTC ETH SOL
    python backtest_binance.py --months 3      # otro periodo
    python backtest_binance.py --synthetic     # prueba sin internet (datos inventados)
Resultado: reports/backtest_YYYYMMDD_HHMM.md  y  data/hist/ (caché de descargas)
"""
import os, sys, io, json, time, zipfile, itertools, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import numpy as np
np.seterr(all="ignore")

BASE = os.path.dirname(os.path.abspath(__file__))
HIST = os.path.join(BASE, "data", "hist")
REP = os.path.join(BASE, "reports")
ASSETS = ["BTC", "ETH", "SOL"]
FEE, SLIP = 0.001, 0.0002
SIZE, BAL0, MAX_DAILY_LOSS, COOLDOWN = 100.0, 1000.0, 30.0, 10
WHALE_MULT, WIN = 3.0, 15
CURRENT = dict(entry=60, tp=0.6, sl=0.4, hold=60, exit=-40)         # parámetros actuales del .env
GRID = dict(entry=[40, 50, 60, 70, 80], tp=[0.4, 0.6, 0.8, 1.0, 1.5],
            sl=[0.3, 0.4, 0.6, 0.8, 1.2], hold=[30, 60, 120, 240], exit=[-40, -80])
# Familias nuevas (v2): señal en velas de TF minutos, máx. MAX_PER_DAY operaciones/día por activo
MAX_PER_DAY = 4
STRATS = {
    "MOMENTUM_LENTO": dict(mode="momentum", grid=dict(tf=[5, 15, 60], entry=[60, 70, 80, 90], tp=[0.5, 1.0, 1.5, 2.0, 3.0],
                                                      sl=[0.5, 1.0, 1.5, 2.0], hold=[60, 240, 720], exit=[None])),
    "CONTRARIA": dict(mode="contrarian", grid=dict(tf=[5, 15, 60], entry=[60, 70, 80, 90], tp=[0.5, 1.0, 1.5, 2.0, 3.0],
                                                   sl=[0.5, 1.0, 1.5, 2.0], hold=[60, 240, 720], exit=[None])),
}


# ─────────────────────────── DATOS ───────────────────────────
def _dl(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    import requests
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=60, proxies={"http": None, "https": None})
            if r.status_code == 404:
                return None
            if r.ok:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                open(path, "wb").write(r.content)
                return path
        except Exception:
            time.sleep(2)
    return None


def _months_back(n):
    today = dt.date.today().replace(day=1)
    out = []
    for i in range(n, 0, -1):
        y, m = today.year, today.month - i
        while m <= 0:
            m += 12; y -= 1
        out.append(f"{y}-{m:02d}")
    return out


def load_klines(asset, months):
    rows = []
    for ym in months:
        f = _dl(f"https://data.binance.vision/data/spot/monthly/klines/{asset}USDT/1m/{asset}USDT-1m-{ym}.zip",
                os.path.join(HIST, f"{asset}USDT-1m-{ym}.zip"))
        if not f:
            print(f"   ⚠️ sin datos {asset} {ym}"); continue
        with zipfile.ZipFile(f) as z:
            raw = z.read(z.namelist()[0]).decode()
        for ln in raw.splitlines():
            p = ln.split(",")
            if not p[0].isdigit():
                continue
            t = int(p[0]); t = t // 1000 if t > 10**14 else t       # desde 2025 Binance usa microsegundos
            rows.append((t / 1000.0, float(p[1]), float(p[2]), float(p[3]), float(p[4]), float(p[7]), float(p[10])))
    a = np.array(sorted(rows), dtype=float)
    return {"t": a[:, 0], "o": a[:, 1], "h": a[:, 2], "l": a[:, 3], "c": a[:, 4], "qv": a[:, 5], "tbq": a[:, 6]}


def load_metrics(asset, months):
    """Métricas de futuros (5 min): open interest y ratio de top traders. Sólo informativas en el informe."""
    days = []
    for ym in months:
        y, m = map(int, ym.split("-"))
        d = dt.date(y, m, 1)
        while d.month == m:
            days.append(d.isoformat()); d += dt.timedelta(days=1)
    def one(day):
        f = _dl(f"https://data.binance.vision/data/futures/um/daily/metrics/{asset}USDT/{asset}USDT-metrics-{day}.zip",
                os.path.join(HIST, "metrics", f"{asset}USDT-metrics-{day}.zip"))
        if not f:
            return []
        out = []
        with zipfile.ZipFile(f) as z:
            for ln in z.read(z.namelist()[0]).decode().splitlines()[1:]:
                p = ln.split(",")
                try:
                    ts = dt.datetime.fromisoformat(p[0]).replace(tzinfo=dt.timezone.utc).timestamp()
                    out.append((ts, float(p[3] or 0), float(p[5] or 0)))   # oi_value, top trader L/S (posiciones)
                except Exception:
                    pass
        return out
    with ThreadPoolExecutor(8) as ex:
        res = [r for chunk in ex.map(one, days) for r in chunk]
    return np.array(sorted(res)) if res else np.zeros((0, 3))


def synthetic(asset, months, seed=0):
    """Mercado inventado con fases alcistas, bajistas y laterales (sólo para probar el programa)."""
    rng = np.random.default_rng(seed + hash(asset) % 1000)
    n = len(months) * 30 * 1440
    t0 = dt.datetime(2026, 5, 1, tzinfo=dt.timezone.utc).timestamp()
    t = t0 + np.arange(n) * 60.0
    drift = np.repeat(rng.choice([0.00003, -0.00003, 0.0], size=n // 10080 + 1), 10080)[:n]
    flow = rng.normal(0, 1, n)
    ret = drift + 0.0006 * rng.standard_t(4, n) + 0.00004 * np.convolve(flow, np.ones(5) / 5, "same")
    c = {"BTC": 100000, "ETH": 3500, "SOL": 150}[asset] * np.exp(np.cumsum(ret))
    o = np.r_[c[0], c[:-1]]; h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, .0004, n))); l = np.minimum(o, c) * (1 - np.abs(rng.normal(0, .0004, n)))
    qv = np.exp(rng.normal(13, .8, n)) * (1 + 4 * (rng.random(n) < .02))
    tbq = qv * np.clip(0.5 + 0.12 * flow + 0.6 * ret / 0.0006 * .1, 0.05, 0.95)
    return {"t": t, "o": o, "h": h, "l": l, "c": c, "qv": qv, "tbq": tbq}


# ─────────────────────────── SEÑAL ───────────────────────────
def rolling_sum(x, w):
    cs = np.cumsum(np.r_[0.0, x]); out = cs[w:] - cs[:-w]
    return np.r_[np.full(w - 1, np.nan), out]


def pressure(k, win=None):
    win = win or WIN
    buy = k["tbq"]; sell = k["qv"] - k["tbq"]
    med = np.array([np.median(k["qv"][max(0, i - 60):i]) if i >= 10 else np.inf for i in range(0, len(k["qv"]), 1)]) \
        if len(k["qv"]) < 50000 else _fast_median(k["qv"], 60)
    whale = k["qv"] > WHALE_MULT * med
    b15, s15 = rolling_sum(buy, win), rolling_sum(sell, win)
    wb15, ws15 = rolling_sum(np.where(whale, buy, 0), win), rolling_sum(np.where(whale, sell, 0), win)
    imb = np.where(b15 + s15 > 0, (b15 - s15) / (b15 + s15), 0)
    wimb = np.where(wb15 + ws15 > 0, (wb15 - ws15) / (wb15 + ws15), 0)
    score = 100 * np.tanh(1.6 * (0.6 * wimb + 0.4 * imb))
    return np.nan_to_num(score), np.nan_to_num(wb15 - ws15)


def _fast_median(x, w):
    """Mediana móvil aproximada (por bloques de w) — rápida para 260k minutos."""
    n = len(x); out = np.full(n, np.inf)
    blocks = n // w
    meds = np.median(x[:blocks * w].reshape(blocks, w), axis=1)
    for b in range(1, blocks + 1):
        out[b * w:(b + 1) * w] = meds[b - 1]
    return out


# ─────────────────────────── SIMULADOR ───────────────────────────
def simulate(k, score, wnet, p, i0=0, i1=None, mask=None, max_per_day=None):
    """Devuelve lista de operaciones (i_entrada, i_salida, pnl, motivo) entre los índices i0..i1."""
    i1 = len(k["c"]) - 1 if i1 is None else i1
    cand = np.where(mask if mask is not None else ((score >= p["entry"]) & (wnet > 0)))[0]
    cand = cand[(cand >= max(i0, WIN + 60)) & (cand < i1 - 1)]
    trades, free_at, day, day_pnl, day_n = [], -1, None, 0.0, 0
    tp, sl, hold = p["tp"] / 100, p["sl"] / 100, int(p["hold"])
    ptr = 0
    while ptr < len(cand):
        ptr = int(np.searchsorted(cand, free_at)) if free_at > (cand[ptr] if ptr < len(cand) else 0) else ptr
        if ptr >= len(cand):
            break
        i = int(cand[ptr]); ptr += 1
        d = int(k["t"][i] // 86400)
        if d != day:
            day, day_pnl, day_n = d, 0.0, 0
        if day_pnl <= -MAX_DAILY_LOSS or (max_per_day and day_n >= max_per_day):
            continue
        e = k["c"][i] * (1 + SLIP)                       # se compra al cierre del minuto de la señal
        j1 = min(i + hold, i1)
        hi, lo, sc = k["h"][i + 1:j1 + 1], k["l"][i + 1:j1 + 1], score[i + 1:j1 + 1]
        hit_sl = np.where(lo <= e * (1 - sl))[0]; hit_tp = np.where(hi >= e * (1 + tp))[0]; hit_sc = np.where(sc <= p["exit"])[0] if p.get("exit") is not None else np.array([], dtype=int)
        cands = [(hit_sl[0], 0, e * (1 - sl), "SL") if len(hit_sl) else None,
                 (hit_tp[0], 1, e * (1 + tp), "TP") if len(hit_tp) else None,
                 (hit_sc[0], 2, None, "Presión") if len(hit_sc) else None]
        cands = [x for x in cands if x]
        if cands:
            off, _, px, why = min(cands, key=lambda x: (x[0], x[1]))   # mismo minuto: SL antes que TP
            j = i + 1 + off
            px = px if px else k["c"][j]
        else:
            j, px, why = j1, k["c"][j1], "Tiempo"
        x = px * (1 - SLIP); q = SIZE / e
        pnl = q * x - SIZE - SIZE * FEE - q * x * FEE
        trades.append((i, j, pnl, why)); day_pnl += pnl; day_n += 1
        free_at = j + COOLDOWN
    return trades


def stats(trs):
    if not trs:
        return dict(n=0, wr=0.0, pnl=0.0, pf=0.0, avg=0.0, dd=0.0)
    p = np.array([t[2] for t in trs]); eq = np.cumsum(p)
    w, l = p[p > 0], p[p <= 0]
    return dict(n=len(p), wr=round(len(w) / len(p) * 100, 1), pnl=round(float(p.sum()), 2),
                pf=round(float(w.sum() / abs(l.sum())), 2) if l.sum() else 99.0, avg=round(float(p.mean()), 3),
                dd=round(float((np.maximum.accumulate(eq) - eq).max()), 2))


def regime_labels(k):
    """Por día: ALCISTA si el precio subió > +2% en los últimos 3 días, BAJISTA si bajó > -2%, si no LATERAL."""
    day = (k["t"] // 86400).astype(int)
    closes = {}
    for d, c in zip(day, k["c"]):
        closes[d] = c
    ds = sorted(closes); lab = {}
    for idx, d in enumerate(ds):
        prev = closes[ds[max(0, idx - 3)]]; r = closes[d] / prev - 1
        lab[d] = "ALCISTA" if r > 0.02 else ("BAJISTA" if r < -0.02 else "LATERAL")
    return day, lab


# ─────────────────────────── PRINCIPAL ───────────────────────────
def main():
    months_n = int(sys.argv[sys.argv.index("--months") + 1]) if "--months" in sys.argv else 6
    syn = "--synthetic" in sys.argv
    months = _months_back(months_n)
    T0 = time.time()
    print(f"\n=== BACKTEST {months_n} MESES · {months[0]} → {months[-1]} · {'SINTÉTICO' if syn else 'HISTÓRICO REAL Binance'} ===")
    data = {}
    for a in ASSETS:
        print(f" · {a}: {'generando' if syn else 'descargando/cargando'} velas 1m…", flush=True)
        k = synthetic(a, months) if syn else load_klines(a, months)
        if len(k["c"]) < 1000:
            print(f"   ✗ {a} sin datos suficientes"); continue
        sc, wn = pressure(k)
        data[a] = (k, sc, wn)
        print(f"   {len(k['c']):,} minutos · precio {k['c'][0]:,.2f} → {k['c'][-1]:,.2f} ({(k['c'][-1]/k['c'][0]-1)*100:+.1f}%)")
    metrics = {}
    if not syn:
        for a in data:
            print(f" · {a}: métricas de futuros (OI, top traders)…", flush=True)
            metrics[a] = load_metrics(a, months)
    if not data:
        print("Sin datos. ¿Hay internet hacia data.binance.vision?"); return

    # división train / test (walk-forward simple: 2/3 aprender, 1/3 validar)
    split_t = None
    any_k = next(iter(data.values()))[0]
    split_t = any_k["t"][0] + (any_k["t"][-1] - any_k["t"][0]) * (2 / 3)

    def run(p, part):
        allt = []
        for a, (k, sc, wn) in data.items():
            cut = int(np.searchsorted(k["t"], split_t))
            i0, i1 = (0, cut) if part == "train" else ((cut, None) if part == "test" else (0, None))
            allt += [(a,) + t for t in simulate(k, sc, wn, p, i0, i1)]
        return allt

    base_all = run(CURRENT, "all")
    print(f"\n · Parámetros actuales en 6 meses: {stats([t[1:] for t in base_all])}")
    combos = [dict(zip(GRID, v)) for v in itertools.product(*GRID.values())]
    print(f" · Probando {len(combos)} combinaciones en el periodo de APRENDIZAJE…", flush=True)
    res = []
    for n, p in enumerate(combos):
        st = stats([t[1:] for t in run(p, "train")])
        if st["n"] >= 30:
            res.append((st["pnl"], p, st))
        if n % 100 == 0:
            print(f"   {n}/{len(combos)}", end="\r", flush=True)
    res.sort(key=lambda x: -x[0])
    top = res[:5]
    print("\n · Validando las 5 mejores en meses NO vistos…")
    val = [(p, st_tr, stats([t[1:] for t in run(p, "test")])) for _, p, st_tr in top]
    best_p = val[0][0] if val else CURRENT
    best_all = run(best_p, "all")

    # buy & hold y regímenes
    lines = []
    L = lines.append
    L(f"# Backtest {months_n} meses — estrategia ballenas Binance ({'SINTÉTICO' if syn else 'histórico real'})")
    L(f"Periodo: **{months[0]} → {months[-1]}** · activos {', '.join(data)} · comisión {FEE*100:.1f}%/lado + deslizamiento {SLIP*100:.2f}% · ${SIZE:.0f}/operación · saldo inicial ${BAL0:.0f}")
    L(f"Aprendizaje: primeros 2/3 del periodo · Validación: último 1/3 (hasta {dt.datetime.fromtimestamp(split_t, dt.timezone.utc):%Y-%m-%d} aprendiendo)\n")
    L("## 1. Mercado (comprar y mantener)")
    L("| Activo | Inicio | Fin | Variación |"); L("|---|---|---|---|")
    for a, (k, _, _) in data.items():
        L(f"| {a} | {k['c'][0]:,.2f} | {k['c'][-1]:,.2f} | {(k['c'][-1]/k['c'][0]-1)*100:+.1f}% |")
    def tbl(title, trs):
        L(f"\n## {title}")
        st = stats([t[1:] for t in trs])
        L(f"**{st['n']} operaciones · acierto {st['wr']}% · PnL {st['pnl']:+.2f} $ · factor beneficio {st['pf']} · media {st['avg']:+.3f} $ · caída máx {st['dd']:.2f} $**\n")
        L("| Activo | Ops | Acierto | PnL $ |"); L("|---|---|---|---|")
        for a in data:
            s = stats([t[1:] for t in trs if t[0] == a]); L(f"| {a} | {s['n']} | {s['wr']}% | {s['pnl']:+.2f} |")
        L("\n| Régimen | Ops | Acierto | PnL $ |"); L("|---|---|---|---|")
        for rg in ("ALCISTA", "BAJISTA", "LATERAL"):
            sub = []
            for a, (k, _, _) in data.items():
                day, lab = regime_labels(k)
                sub += [t for t in trs if t[0] == a and lab.get(int(day[t[1]])) == rg]
            s = stats([t[1:] for t in sub]); L(f"| {rg} | {s['n']} | {s['wr']}% | {s['pnl']:+.2f} |")
        L("\n| Motivo de salida | Ops | PnL $ |"); L("|---|---|---|")
        for why in ("TP", "SL", "Presión", "Tiempo"):
            sub = [t for t in trs if t[4] == why]; L(f"| {why} | {len(sub)} | {sum(t[3] for t in sub):+.2f} |")
        months_pnl = {}
        for a, (k, _, _) in data.items():
            for t in trs:
                if t[0] == a:
                    m = dt.datetime.fromtimestamp(k["t"][t[1]], dt.timezone.utc).strftime("%Y-%m"); months_pnl[m] = months_pnl.get(m, 0) + t[3]
        L("\n| Mes | PnL $ |"); L("|---|---|")
        for m in sorted(months_pnl):
            L(f"| {m} | {months_pnl[m]:+.2f} |")
    tbl(f"2. Parámetros ACTUALES ({CURRENT})", base_all)
    L("\n## 3. Aprendizaje: mejores combinaciones y su validación en meses no vistos")
    L("| # | Entrada | TP% | SL% | Máx min | Salida presión | APRENDIZAJE ops / acierto / PnL | VALIDACIÓN ops / acierto / PnL |")
    L("|---|---|---|---|---|---|---|---|")
    for i, (p, tr, te) in enumerate(val, 1):
        L(f"| {i} | {p['entry']} | {p['tp']} | {p['sl']} | {p['hold']} | {p['exit']} | {tr['n']} / {tr['wr']}% / {tr['pnl']:+.2f} | {te['n']} / {te['wr']}% / **{te['pnl']:+.2f}** |")
    if val:
        tbl(f"4. Mejor combinación en TODO el periodo ({best_p})", best_all)
    # veredicto
    te_best = val[0][2] if val else stats([])
    L("\n## 5. Veredicto")
    if not val:
        L("No hubo combinaciones con suficientes operaciones (≥30) en el aprendizaje.")
    elif te_best["pnl"] > 0 and te_best["n"] >= 20 and te_best["pf"] >= 1.1:
        L(f"✅ La mejor combinación **también gana en los meses que no vio** ({te_best['n']} ops, PnL {te_best['pnl']:+.2f} $, factor {te_best['pf']}). "
          "Hay indicios de ventaja: pasar a paper trading en vivo con estos parámetros y comparar.")
    else:
        L(f"⚠️ La mejor combinación del aprendizaje **no se sostiene en los meses no vistos** (PnL {te_best['pnl']:+.2f} $, {te_best['n']} ops). "
          "Es sobreajuste: la señal, tal como está, no tiene ventaja fiable después de comisiones. No operar en real.")
    if val:
        p = val[0][0]
        L("\nLíneas para `config/.env` si decides probarla en paper:")
        L(f"```\nBW_ENTRY_SCORE={p['entry']}\nBW_TP_PCT={p['tp']}\nBW_SL_PCT={p['sl']}\nBW_MAX_HOLD_MIN={p['hold']}\nBW_EXIT_SCORE={p['exit']}\n```")
    for a, m in metrics.items():
        if len(m):
            L(f"\n_{a}: {len(m):,} registros de futuros (OI medio ${np.mean(m[:,1])/1e9:.2f}B, ratio top traders medio {np.mean(m[:,2]):.2f})._")
    L(f"\n_Simulación completada en {time.time()-T0:.0f} s. Limitación: las ballenas se aproximan con minutos de volumen anómalo (el histórico de trades individuales pesa decenas de GB). Resultados pasados no garantizan resultados futuros._")
    # ───────── v2: familias nuevas (momentum lento y contraria) ─────────
    print("\n · Familias nuevas: precalculando presión en velas de 5/15/60 min…", flush=True)
    tfs = sorted({tf for f in STRATS.values() for tf in f["grid"]["tf"]})
    pre = {}
    for a, (k, _, _) in data.items():
        mins = np.round(k["t"] / 60).astype(np.int64)
        for tf in tfs:
            sc, wn = pressure(k, win=max(WIN, tf))
            pre[(a, tf)] = (sc, wn, (mins + 1) % tf == 0)
    mcache = {}
    def mask(a, tf, entry, mode):
        key = (a, tf, entry, mode)
        if key not in mcache:
            sc, wn, onbar = pre[(a, tf)]
            mcache[key] = ((sc >= entry) & (wn > 0) & onbar) if mode == "momentum" else ((sc <= -entry) & (wn < 0) & onbar)
        return mcache[key]
    def run_f(p, part, mode):
        allt = []
        for a, (k, _, _) in data.items():
            sc, wn, _ = pre[(a, p["tf"])]
            cut = int(np.searchsorted(k["t"], split_t))
            i0, i1 = (0, cut) if part == "train" else ((cut, None) if part == "test" else (0, None))
            allt += [(a,) + t for t in simulate(k, sc, wn, p, i0, i1, mask=mask(a, p["tf"], p["entry"], mode), max_per_day=MAX_PER_DAY)]
        return allt
    summary = [("MOMENTUM 1 MIN (actual)", CURRENT, stats([t[1:] for t in run(CURRENT, "train")]),
                stats([t[1:] for t in run(CURRENT, "test")]))]
    if val:
        summary.append(("MOMENTUM 1 MIN (mejor del grid)", val[0][0], val[0][1], val[0][2]))
    fam_best = {}
    for fname, f in STRATS.items():
        combos_f = [dict(zip(f["grid"], v)) for v in itertools.product(*f["grid"].values())]
        print(f" · {fname}: {len(combos_f)} combinaciones…", flush=True)
        rs = []
        for p in combos_f:
            st = stats([t[1:] for t in run_f(p, "train", f["mode"])])
            if st["n"] >= 30:
                rs.append((st["pnl"], p, st))
        rs.sort(key=lambda x: -x[0])
        vf = [(p, tr, stats([t[1:] for t in run_f(p, "test", f["mode"])])) for _, p, tr in rs[:5]]
        L(f"\n## 6.{len(fam_best)+1} Familia {fname} — señal en velas de {f['grid']['tf']} min, máx {MAX_PER_DAY} ops/día/activo")
        if not vf:
            L("Sin combinaciones con ≥30 operaciones en el aprendizaje."); continue
        L("| # | Vela | Umbral | TP% | SL% | Máx min | APRENDIZAJE ops / acierto / PnL | VALIDACIÓN ops / acierto / PnL / factor |")
        L("|---|---|---|---|---|---|---|---|")
        for i, (p, tr, te) in enumerate(vf, 1):
            L(f"| {i} | {p['tf']}m | {'≥ +' if f['mode']=='momentum' else '≤ -'}{p['entry']} | {p['tp']} | {p['sl']} | {p['hold']} | {tr['n']} / {tr['wr']}% / {tr['pnl']:+.2f} | {te['n']} / {te['wr']}% / **{te['pnl']:+.2f}** / {te['pf']} |")
        fam_best[fname] = (vf[0][0], f["mode"])
        summary.append((fname, vf[0][0], vf[0][1], vf[0][2]))
        tbl(f"6.{len(fam_best)}b {fname}: mejor combinación en TODO el periodo", run_f(vf[0][0], "all", f["mode"]))
    L("\n## 7. Comparativa final (lo que importa es la columna VALIDACIÓN: meses que el bot no vio)")
    L("| Estrategia | Parámetros | Aprendizaje PnL | Validación ops | Validación acierto | **Validación PnL** | Factor |")
    L("|---|---|---|---|---|---|---|")
    for name, p, tr, te in summary:
        L(f"| {name} | {p} | {tr['pnl']:+.2f} | {te['n']} | {te['wr']}% | **{te['pnl']:+.2f}** | {te['pf']} |")
    winners = [x for x in summary if x[3]["pnl"] > 0 and x[3]["n"] >= 30 and x[3]["pf"] >= 1.1 and x[2]["pnl"] > 0]
    L("\n## 8. Veredicto final")
    if winners:
        w = max(winners, key=lambda x: x[3]["pnl"])
        L(f"✅ **{w[0]}** gana tanto en aprendizaje ({w[2]['pnl']:+.2f} $) como en los meses NO vistos ({w[3]['pnl']:+.2f} $, {w[3]['n']} ops, factor {w[3]['pf']}). "
          "Siguiente paso: paper trading en vivo con estos parámetros durante 2–4 semanas antes de pensar en dinero real.")
        if w[3]["n"] < 100 or w[3]["pf"] < 1.3:
            L(f"⚠️ Muestra pequeña o ventaja justa ({w[3]['n']} ops, factor {w[3]['pf']}): puede ser suerte. "
              "Con 1.000+ combinaciones probadas, alguna sale positiva por azar; trátalo como hipótesis, no como prueba.")
        L(f"```\n{json.dumps(w[1])}\n```")
    else:
        L("❌ **Ninguna familia gana a la vez en aprendizaje y en validación** después de comisiones. "
          "Con estos datos (flujo comprador/vendedor por minuto) no hay una ventaja explotable en spot. No operar en real con esta señal.")
    os.makedirs(REP, exist_ok=True)
    out = os.path.join(REP, f"backtest_{dt.datetime.now():%Y%m%d_%H%M}{'_SINTETICO' if syn else ''}.md")
    open(out, "w", encoding="utf-8").write("\n".join(lines))
    print("\n" + "\n".join(lines[-(len(summary) + 12):]))
    print(f"\n📄 Informe completo: {out}  ({time.time()-T0:.0f} s)")


if __name__ == "__main__":
    main()
