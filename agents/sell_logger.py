"""
Sell Logger — Logging detallado de cada intento de SELL.
Guarda en data/sell_log.txt y data/scalper.db para análisis posterior.
"""
import os, sqlite3, time
from datetime import datetime

_BASE    = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH  = os.path.join(_BASE, "data", "scalper.db")
LOG_PATH = os.path.join(_BASE, "data", "sell_log.txt")


def _init_table():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS sell_attempts (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp   INTEGER,
            trade_id    INTEGER,
            outcome     TEXT,
            token_id    TEXT,
            reason      TEXT,
            try_price   REAL,
            size_shares REAL,
            size_usdc   REAL,
            attempt_n   INTEGER,
            result      TEXT,
            error       TEXT,
            pnl         REAL,
            dry_run     INTEGER
        )
    """)
    conn.commit()
    conn.close()

_init_table()


def log_sell_attempt(trade_id: int, outcome: str, token_id: str,
                     reason: str, try_price: float, size_shares: float,
                     size_usdc: float, attempt_n: int, result: dict,
                     pnl: float = 0, dry_run: bool = False):
    """Registra un intento de SELL en DB y en el archivo de log."""
    ts  = int(time.time())
    ts_str = datetime.now().strftime("%H:%M:%S")

    ok      = result.get("ok", False)
    filled  = result.get("filled", False)
    error   = result.get("error", "")[:120]
    no_liq  = result.get("no_liquidity", False)
    need_ap = result.get("needs_approval", False)

    if dry_run:
        status = "DRY_RUN_OK"
    elif ok and filled:
        status = "FILLED"
    elif no_liq:
        status = "NO_LIQUIDITY"
    elif need_ap:
        status = "ALLOWANCE_ERROR"
    elif ok and not filled:
        status = "NOT_FILLED"
    else:
        status = "ERROR"

    # ── Archivo de log ────────────────────────────────────────────
    line = (
        f"[{ts_str}] #{trade_id} {outcome[:16]:16} "
        f"@ ${try_price:.3f}  shares={size_shares:.2f}  usdc=${size_usdc:.2f}  "
        f"attempt={attempt_n}  [{status}]"
    )
    if status == "FILLED":
        line += f"  P&L={pnl:+.3f}"
    elif error:
        line += f"  ERR: {error[:60]}"

    print(f"  [SellLog] {line}")
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

    # ── DB ────────────────────────────────────────────────────────
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.execute("""
            INSERT INTO sell_attempts
            (timestamp, trade_id, outcome, token_id, reason, try_price,
             size_shares, size_usdc, attempt_n, result, error, pnl, dry_run)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (ts, trade_id, outcome, token_id[:40], reason, try_price,
              size_shares, size_usdc, attempt_n, status, error, pnl,
              int(dry_run)))
        conn.commit()
        conn.close()
    except Exception:
        pass


def log_sell_summary(trade_id: int, outcome: str, total_attempts: int,
                     final_status: str, pnl: float = 0):
    """Log de resumen al terminar todos los intentos."""
    ts_str = datetime.now().strftime("%H:%M:%S")
    line = (
        f"[{ts_str}] RESUMEN #{trade_id} {outcome[:16]} — "
        f"{total_attempts} intentos → {final_status}"
        + (f"  P&L={pnl:+.3f}" if final_status == "FILLED" else "")
    )
    print(f"  [SellLog] {line}")
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n" + "-"*70 + "\n")
    except Exception:
        pass


def get_sell_stats() -> dict:
    """Estadísticas de SELLs para diagnóstico."""
    try:
        conn = sqlite3.connect(DB_PATH)
        total    = conn.execute("SELECT COUNT(*) FROM sell_attempts").fetchone()[0]
        filled   = conn.execute("SELECT COUNT(*) FROM sell_attempts WHERE result='FILLED'").fetchone()[0]
        no_liq   = conn.execute("SELECT COUNT(*) FROM sell_attempts WHERE result='NO_LIQUIDITY'").fetchone()[0]
        allow_e  = conn.execute("SELECT COUNT(*) FROM sell_attempts WHERE result='ALLOWANCE_ERROR'").fetchone()[0]
        errors   = conn.execute("SELECT COUNT(*) FROM sell_attempts WHERE result='ERROR'").fetchone()[0]
        dry      = conn.execute("SELECT COUNT(*) FROM sell_attempts WHERE result='DRY_RUN_OK'").fetchone()[0]
        avg_att  = conn.execute("SELECT AVG(attempt_n) FROM sell_attempts WHERE result='FILLED'").fetchone()[0] or 0
        total_pnl= conn.execute("SELECT SUM(pnl) FROM sell_attempts WHERE result='FILLED'").fetchone()[0] or 0
        conn.close()
        return {
            "total": total, "filled": filled, "no_liquidity": no_liq,
            "allowance_errors": allow_e, "errors": errors, "dry_run": dry,
            "fill_rate": round(filled/total*100, 1) if total > 0 else 0,
            "avg_attempts_to_fill": round(avg_att, 1),
            "total_pnl": round(total_pnl, 3),
        }
    except Exception:
        return {}
