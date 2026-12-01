"""Opportunity Cost Rebalancer — Rotación Dinámica de Capital (+EV)"""
import os, sys, time, requests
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

def find_rotatable_position(min_gain_pct: float = 0.035, min_price: float = 0.965) -> dict | None:
    """Busca entre las posiciones abiertas la más 'madura' con beneficio asegurado.
    
    Criterios inquebrantables de seguridad:
      1. NUNCA rotar posiciones en pérdida (gain debe ser >= +3.5%).
      2. El precio actual debe haber alcanzado al menos 0.965$ (recorrido restante <3.5%).
    """
    from agents import risk_manager
    from run_scalper import fetch_current_price

    positions = risk_manager.get_open_positions()
    if not positions:
        return None

    candidates = []
    for pos in positions:
        tid = pos.get("token_id", "")
        entry = float(pos.get("entry_price", 0) or 0)
        if entry <= 0 or not tid or tid.startswith("sim_"):
            continue

        current = fetch_current_price(tid)
        if current is None or current <= 0:
            continue

        gain = (current - entry) / entry
        remaining_upside = (1.00 - current) / current if current > 0 else 0

        # Regla 1: Debe estar en verde
        # Regla 2: El precio debe estar casi al 1.00 (madura)
        if gain >= min_gain_pct and current >= min_price:
            candidates.append({
                "pos": pos,
                "current": current,
                "gain_pct": round(gain * 100, 1),
                "remaining_upside": round(remaining_upside * 100, 1)
            })

    if not candidates:
        return None

    # Elegir la que tenga el menor recorrido restante (la más madura)
    candidates.sort(key=lambda x: x["remaining_upside"])
    return candidates[0]


def attempt_rotation_for_opportunity(new_trade: dict, min_target_ev: float = 5.0) -> bool:
    """Evalúa si vale la pena rotar capital de una posición madura hacia un nuevo setup de alto EV.
    
    Solo actúa si:
      - La nueva oportunidad tiene alta convicción / EV (>= +5.0%).
      - Hay una posición madura lista para recoger ganancias (+3.5% a +10%).
    """
    from run_scalper import _sell_position
    from agents.telegram_agent import send_message

    conf = int(new_trade.get("confidence", 7))
    ev_pct = float(new_trade.get("ev_pct", 5.0))
    title_new = str(new_trade.get("market") or new_trade.get("title") or "?")[:40]

    # Verificar si la nueva oportunidad tiene suficiente peso
    if conf < 7 and ev_pct < min_target_ev:
        return False

    rotatable = find_rotatable_position()
    if not rotatable:
        print("  [Rebalancer] 🛡️ No hay posiciones maduras para rotar (manteniendo cartera actual)")
        return False

    mature_pos = rotatable["pos"]
    cur_p = rotatable["current"]
    gain_pct = rotatable["gain_pct"]
    title_old = str(mature_pos.get("market", "?"))[:40]
    outcome_old = mature_pos.get("outcome", "?")

    print(f"\n  ═══ 🔄 ROTACIÓN DINÁMICA DE CAPITAL (+EV) ═══")
    print(f"  * Recogiendo beneficio en: {title_old} ({outcome_old}) @ ${cur_p:.3f} (+{gain_pct}%)")
    print(f"  * Liberando slot para entrar en: {title_new} (+{ev_pct}% EV esperado)")

    # 1. Vender la posición madura al precio actual (asegurando el profit)
    sell_price = min(cur_p, 0.990)
    pnl = _sell_position(mature_pos, sell_price, f"Rotación Dinámica (+{gain_pct}%)")

    # 2. Notificación en Telegram
    send_message(
        f"🔄 <b>ROTACIÓN DINÁMICA DE CAPITAL</b>\n\n"
        f"• <b>Venta con beneficio:</b> {outcome_old} en <i>{title_old}</i> (+{gain_pct}% ganado)\n"
        f"• <b>Nuevo destino (+EV):</b> <i>{title_new}</i> (+{ev_pct}% esperado)\n"
        f"• <b>Objetivo:</b> Multiplicar velocidad de la banca sin esperar liquidación UMA."
    )

    time.sleep(2)
    return True
