"""Whale Monitor — Rastrea ÚNICAMENTE la Whitelist VIP de ballenas auditadas (+1M$ PnL)"""
import os, sys, json, time, sqlite3, requests
from datetime import datetime
from dotenv import load_dotenv

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)

load_dotenv("config/.env", override=True)
DB_PATH = os.path.join(_BASE, "data", "scalper.db")

_seen_hashes: set = set()

# Whitelist verificada de los traders más rentables de Polymarket (+$1M - +$3M PnL auditado)
VERIFIED_WHALES = {
    "0x0000000000000000000000000000000000000000": "00gringo00 ($3.6M PnL)",
    "0x0000000000000000000000000000000000000000": "e46m3 ($2.2M PnL)",
    "0x0000000000000000000000000000000000000000": "Legendary Whale ($1.8M PnL)",
    "0x0000000000000000000000000000000000000000": "Macro Quant ($950k PnL)",
    "0x0000000000000000000000000000000000000000": "Prediction Pro ($1.1M PnL)",
    "0x0000000000000000000000000000000000000000": "Election Master ($800k PnL)",
}

ILLIQUID_KEYWORDS = [
    " vs ", " vs. ", " fc ", " fc", "kbo:", "ufc ", "wta ", "atp ",
    "challenger", "temperature", "o/u ", "will ", "win on ", "win the ",
    "premier league", "champions league", "la liga", "serie a", "bundesliga",
    "copa", "cup ", "afc", "cf ", "united", "city", "up or down", "5m", "15m",
    "spread:"
]

def _is_market_suitable(tx: dict) -> bool:
    title = (tx.get("title") or tx.get("market") or "").lower()
    slug = (tx.get("slug") or tx.get("eventSlug") or "").lower()
    combined = f"{title} {slug}"
    for kw in ILLIQUID_KEYWORDS:
        if kw in combined:
            return False
    return True

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""CREATE TABLE IF NOT EXISTS whale_trades (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp INTEGER, proxy_wallet TEXT, trader_name TEXT,
        side TEXT, market TEXT, slug TEXT, outcome TEXT,
        price REAL, size REAL, tx_hash TEXT UNIQUE
    )""")
    conn.commit()
    conn.close()

def fetch_recent_trades(limit=100) -> list:
    """Obtiene trades recientes de Polymarket"""
    try:
        r = requests.get(
            f"https://data-api.polymarket.com/trades?limit={limit}",
            timeout=10)
        return r.json() if r.ok else []
    except:
        return []

def save_new_trades(trades: list) -> list:
    global _seen_hashes
    nuevas = []
    conn = sqlite3.connect(DB_PATH)
    for tx in trades:
        try:
            proxy = (tx.get("proxyWallet") or "").lower()
            outcome = (tx.get("outcome") or "").lower()
            ts = tx.get("timestamp", 0)
            price = float(tx.get("price", 0))
            tx_hash = tx.get("transactionHash") or tx.get("tx_hash") or ""
            key = tx_hash if tx_hash else f"{proxy}_{outcome}_{ts}_{price:.4f}"

            if key in _seen_hashes:
                continue
            _seen_hashes.add(key)

            title = tx.get("title") or tx.get("market") or "?"
            slug = tx.get("slug") or tx.get("eventSlug") or ""
            tx["market"] = title
            tx["title"]  = title
            tx["slug"]   = slug

            cur = conn.execute("""INSERT OR IGNORE INTO whale_trades
                (timestamp, proxy_wallet, trader_name, side, market, slug,
                 outcome, price, size, tx_hash)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (ts, tx.get("proxyWallet"), tx.get("trader_name"),
                 tx.get("side"), title[:80], slug,
                 tx.get("outcome"), price,
                 float(tx.get("size", 0)), key))
            if cur.rowcount > 0:
                conn.commit()
                nuevas.append(tx)
        except Exception as e:
            print(f"  [DB] Error guardando trade: {e}")
    conn.close()
    return nuevas

def run() -> list:
    """Ciclo principal: copia EXCLUSIVAMENTE operaciones de ballenas VIP en mercados adecuados"""
    trades = fetch_recent_trades(200)
    if not trades:
        return []

    filtered = []
    for tx in trades:
        w = str(tx.get("proxyWallet", "")).lower()
        if w in VERIFIED_WHALES:
            if str(tx.get("side", "")).upper() == "BUY":
                p = float(tx.get("price", 0) or 0)
                if 0.15 <= p <= 0.88 and _is_market_suitable(tx):
                    tx["trader_name"] = VERIFIED_WHALES[w]
                    filtered.append(tx)

    nuevas = save_new_trades(filtered)
    if nuevas:
        print(f"[WhaleVIP] 🌟 {len(nuevas)} trade(s) institucional(es) nuevo(s) detectado(s)!")
        for tx in nuevas:
            print(f"  🌟 {tx.get('trader_name')}: {tx.get('side')} {tx.get('outcome')} @ ${float(tx.get('price',0)):.2f} | {tx.get('title')[:45]}")
    return nuevas

init_db()


# ════════════════════════════════════════════════════════════════════
# SEGUIMIENTO (sin copiar) — 2026-11-05
# Consulta wallet por wallet (data-api ?user=) en vez de los últimos 200 trades globales,
# guarda TODO (BUY/SELL, cualquier mercado) en whale_trades para el dashboard y el análisis.
# Lista = VERIFIED_WHALES + WHALE_WALLETS (.env) + WHALE_TRACK_WALLETS (.env, "0xaddr:nombre,...")
# ════════════════════════════════════════════════════════════════════
def _watchlist() -> dict:
    wl = {k.lower(): v for k, v in VERIFIED_WHALES.items()}
    for a in os.getenv("WHALE_WALLETS", "").split(","):
        a = a.strip().lower()
        if a.startswith("0x") and a not in wl:
            wl[a] = f"whale {a[:6]}"
    for item in os.getenv("WHALE_TRACK_WALLETS", "").split(","):
        if ":" in item:
            a, n = item.split(":", 1)
            if a.strip().startswith("0x"):
                wl[a.strip().lower()] = n.strip()
    return wl


def _get_user_trades(wallet: str, limit: int = 50) -> list:
    """2026-11-05: /trades devuelve 410 Gone -> se usa /activity?user=&type=TRADE (endpoint vigente)."""
    rows = _get_json(f"https://data-api.polymarket.com/activity?user={wallet}&type=TRADE&limit={limit}")
    if rows:
        return [r for r in rows if str(r.get("type", "TRADE")).upper() == "TRADE"]
    return _get_json(f"https://data-api.polymarket.com/trades?user={wallet}&limit={limit}") or []


def _get_json(url: str):
    try:
        from agents.proxy_helper import get_proxies
        prox = get_proxies()
    except Exception:
        prox = None
    for px in ([prox, None] if prox else [None]):
        try:
            r = requests.get(url, timeout=10, proxies=px)
            if r.ok:
                data = r.json()
                return data if isinstance(data, list) else (data.get("data") or [])
        except Exception:
            continue
    return []


_track_stats = {"ok": 0, "fail": 0}


def track(limit_per_wallet: int = 50) -> list:
    """Guarda los trades nuevos de cada wallet vigilada. NO opera. Devuelve los nuevos."""
    nuevas_total = []
    for wallet, name in _watchlist().items():
        trades = _get_user_trades(wallet, limit_per_wallet)
        if not trades:
            _track_stats["fail"] += 1
            continue
        _track_stats["ok"] += 1
        for tx in trades:
            tx["trader_name"] = name
            h = tx.get("transactionHash") or ""
            tx["transactionHash"] = f"{h}:{wallet[:8]}:{str(tx.get('asset',''))[-6:]}:{tx.get('size','')}"
        nuevas_total += save_new_trades(trades)
    if nuevas_total:
        print(f"  [WhaleTrack] 🐋 {len(nuevas_total)} trade(s) nuevo(s) de wallets vigiladas")
        for tx in sorted(nuevas_total, key=lambda t: t.get("timestamp", 0))[-5:]:
            print(f"    🐋 {tx.get('trader_name')}: {tx.get('side')} {tx.get('outcome')} "
                  f"@ ${float(tx.get('price', 0)):.2f} x{float(tx.get('size', 0)):.0f} | {str(tx.get('title'))[:45]}")
    elif _track_stats["ok"] == 0 and _track_stats["fail"] > 0:
        print("  [WhaleTrack] ⚠️ data-api inaccesible (¿bloqueo DPI? revisa ciadpi/proxy 1080)")
    return nuevas_total
