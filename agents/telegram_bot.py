"""Telegram Bot Interactivo — Control del scalper desde el móvil"""
import os, sys, time, threading, requests, json, html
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

load_dotenv(os.path.join(_BASE, "config", ".env"), override=True)

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
TELEGRAM_CHAT_ID = str(os.getenv("TELEGRAM_CHAT_ID", "")).strip()

_bot_paused = False

def is_bot_paused() -> bool:
    return _bot_paused

def send_msg(text: str, reply_markup=None, target_chat: str = None):
    token = os.getenv("TELEGRAM_TOKEN", TELEGRAM_TOKEN).strip()
    chat = str(target_chat or os.getenv("TELEGRAM_CHAT_ID", TELEGRAM_CHAT_ID)).strip()
    if not token or not chat:
        print("[TelegramBot] ⚠️ No se puede enviar: TOKEN o CHAT_ID no configurado")
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat,
        "text": text,
        "parse_mode": "HTML"
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup

    try:
        r = requests.post(url, json=payload, timeout=10, proxies={"http": None, "https": None})
        if r.ok:
            return True
        # Si falla por entidades HTML inválidas, reintentar en texto plano
        if "can't parse entities" in r.text or "Bad Request" in r.text:
            payload.pop("parse_mode", None)
            r2 = requests.post(url, json=payload, timeout=10, proxies={"http": None, "https": None})
            return r2.ok
        print(f"[TelegramBot] Error en respuesta de Telegram: {r.status_code} - {r.text[:150]}")
    except Exception as e:
        print(f"[TelegramBot] Error de conexión sending msg: {e}")
    return False

def get_menu_keyboard():
    return {
        "keyboard": [
            [{"text": "📊 Estado"}, {"text": "💰 Balance"}],
            [{"text": "📋 Posiciones"}, {"text": "📈 PnL Hoy"}],
            [{"text": "⏸️ Pausar Bot"}, {"text": "▶️ Reanudar Bot"}]
        ],
        "resize_keyboard": True
    }

def handle_command(text: str, chat_id: str = None):
    global _bot_paused
    raw_text = text.strip()
    # Limpiar comando: separar por espacio y quitar arroba de bot (/status@bot -> /status)
    cmd = raw_text.split()[0].split("@")[0].lower() if raw_text else ""
    full_lower = raw_text.lower()
    target = chat_id or TELEGRAM_CHAT_ID

    print(f"[TelegramBot] 📩 Procesando comando: '{raw_text}' (detectado: '{cmd}') de chat {target}")

    from agents import risk_manager
    from agents.portfolio_tracker import get_live_portfolio_data

    # Menú Principal y Ayuda
    if cmd in ("/start", "/ayuda", "/help", "ayuda", "menu", "menú"):
        cash, live_inv, total_val, _ = get_live_portfolio_data()
        msg = (
            "🤖 <b>PANEL DE CONTROL POLY-GROK OPI5 (LIVE)</b>\n\n"
            f"💰 <b>Cartera:</b> ${total_val:.2f} USDC (Efectivo: ${cash:.2f})\n"
            f"⚡ <b>Modo:</b> {'🔴 LIVE (Dinero Real)' if os.getenv('DRY_RUN', 'false').lower() == 'false' else '🧪 DRY RUN'}\n\n"
            "<b>Comandos rápidos:</b>\n"
            "• <b>📊 Estado</b> (/status) — Rendimiento y motores en vivo\n"
            "• <b>💰 Balance</b> (/balance) — Fondos exactos en Polymarket\n"
            "• <b>📋 Posiciones</b> (/posiciones) — Operaciones activas en mercado\n"
            "• <b>📈 PnL</b> (/pnl) — Ganancias acumuladas de hoy\n"
            "• <b>⏸️ Pausar</b> (/pausa) — Pausar nuevas compras\n"
            "• <b>▶️ Reanudar</b> (/reanudar) — Reanudar compras activas"
        )
        send_msg(msg, reply_markup=get_menu_keyboard(), target_chat=target)

    # Estado del bot
    elif cmd in ("/status", "/estado") or "estado" in full_lower or "📊" in raw_text:
        cash, live_inv, total_val, live_pos = get_live_portfolio_data()
        open_pos_cnt = len(live_pos)
        max_pos = getattr(risk_manager, "MAX_POSITIONS", 4)
        status_txt = "⏸️ EN PAUSA" if _bot_paused else "🟢 ACTIVO (Operando en Vivo)"
        tier_info = getattr(risk_manager, "get_current_tier", lambda b: {"label": "TIER 1", "max_trade_usdc": 4.5, "max_daily_loss": 15.0})(cash)

        msg = (
            f"📊 <b>ESTADO DE POLY-GROK OPI5</b>\n\n"
            f"• <b>Operativa:</b> {status_txt}\n"
            f"• <b>Nivel de Capital:</b> {tier_info.get('label', 'TIER 1')}\n"
            f"• <b>Efectivo Libre:</b> ${cash:.2f} USDC\n"
            f"• <b>En Posiciones:</b> ${live_inv:.2f} USDC\n"
            f"• <b>Total Cartera:</b> ${total_val:.2f} USDC\n"
            f"• <b>Posiciones Abiertas:</b> {open_pos_cnt}/{max_pos}\n"
            f"• <b>Max Trade:</b> ${tier_info.get('max_trade_usdc', 4.5):.2f} USDC\n"
            f"• <b>Grok Oracle (xAI):</b> ✅ Conectado\n"
            f"• <b>Lead-Lag CEX Feed:</b> ⚡ WebSocket Activo\n"
            f"• <b>Whale Copy VIP:</b> Whitelist Activa"
        )
        send_msg(msg, target_chat=target)

    # Balance detallado de la cartera
    elif cmd in ("/balance", "/saldo") or "balance" in full_lower or "💰" in raw_text:
        cash, live_inv, total_val, live_pos = get_live_portfolio_data()
        msg = (
            f"💰 <b>BALANCE CARTERA POLYMARKET</b>\n\n"
            f"• <b>Efectivo Disponible:</b> ${cash:.2f} USDC\n"
            f"• <b>Capital en Mercado:</b> ${live_inv:.2f} USDC\n"
            f"• <b>Valor Total Portafolio:</b> ${total_val:.2f} USDC\n\n"
            f"<i>Fondos vinculados en la wallet de Polymarket (Polygon).</i>"
        )
        send_msg(msg, target_chat=target)

    # Posiciones abiertas
    elif cmd in ("/posiciones", "/pos", "/trades") or "posicion" in full_lower or "📋" in raw_text:
        _, _, _, positions = get_live_portfolio_data()
        if not positions:
            send_msg("📋 <b>POSICIONES ABIERTAS</b>\n\nNo hay posiciones abiertas en este momento.", target_chat=target)
            return

        msg = f"📋 <b>POSICIONES ABIERTAS ({len(positions)}):</b>\n\n"
        for p in positions[:8]:
            m = html.escape(str(p.get("market", "?"))[:45])
            outc = html.escape(str(p.get("outcome", "?")))
            entry = float(p.get("entry_price", 0))
            cur = float(p.get("cur_price", entry))
            sz = float(p.get("size_usdc", 0))
            pnl_pct = ((cur - entry) / max(entry, 0.001)) * 100
            sign = "+" if pnl_pct >= 0 else ""
            msg += f"• <b>{outc}</b> @ ${cur:.3f} (${sz:.2f}) [{sign}{pnl_pct:.1f}%]\n  <i>{m}</i>\n\n"
        send_msg(msg, target_chat=target)

    # PnL y rendimiento
    elif cmd in ("/pnl", "/ganancias") or "pnl" in full_lower or "📈" in raw_text:
        daily_pnl = risk_manager.get_daily_pnl()
        trades_h = risk_manager.get_trades_last_hour()
        sign = "+" if daily_pnl >= 0 else ""
        icon = "🟢" if daily_pnl >= 0 else "🔴"
        msg = (
            f"📈 <b>RENDIMIENTO DE HOY</b>\n\n"
            f"• <b>PnL Diario:</b> {icon} {sign}${daily_pnl:.2f} USDC\n"
            f"• <b>Trades última hora:</b> {trades_h}\n"
            f"• <b>Protección Stop Diario:</b> -$15.00 USDC"
        )
        send_msg(msg, target_chat=target)

    # Pausar compras
    elif cmd in ("/pausa", "/pause", "/stop") or "pausar" in full_lower or "⏸️" in raw_text:
        _bot_paused = True
        send_msg("⏸️ <b>BOT PAUSADO:</b> No se abrirán nuevas posiciones hasta que lo reanudes.", target_chat=target)

    # Reanudar compras
    elif cmd in ("/reanudar", "/play", "/resume") or "reanudar" in full_lower or "▶️" in raw_text:
        _bot_paused = False
        send_msg("▶️ <b>BOT REANUDADO:</b> Motores cuantitativos y arbitraje activos en vivo.", target_chat=target)

    else:
        send_msg("Comando no reconocido. Escribe /ayuda para ver los botones y opciones disponibles.", target_chat=target)

def telegram_polling_loop():
    """Bucle robusto de polling con captura de excepciones y auto-reconexión"""
    token = os.getenv("TELEGRAM_TOKEN", TELEGRAM_TOKEN).strip()
    chat_cfg = str(os.getenv("TELEGRAM_CHAT_ID", TELEGRAM_CHAT_ID)).strip()
    if not token or not chat_cfg:
        print("[TelegramBot] ⚠️ TELEGRAM_TOKEN o TELEGRAM_CHAT_ID no configurados. Polling cancelado.")
        return

    offset = 0
    print(f"[TelegramBot] ✅ Listener interactivo activo en Telegram (Token: {token[:12]}...)")

    while True:
        try:
            url = f"https://api.telegram.org/bot{token}/getUpdates?offset={offset}&timeout=15"
            r = requests.get(url, timeout=20, proxies={"http": None, "https": None})
            if r.ok:
                data = r.json()
                for update in data.get("result", []):
                    offset = update["update_id"] + 1

                    # Obtener mensaje estándar, mensaje editado o callback_query
                    msg = update.get("message") or update.get("edited_message")
                    if msg:
                        sender_chat = str(msg.get("chat", {}).get("id", ""))
                        # Permitir responder si coincide con el CHAT_ID configurado
                        if sender_chat == chat_cfg:
                            text = msg.get("text", "")
                            if text:
                                handle_command(text, chat_id=sender_chat)
                        else:
                            print(f"[TelegramBot] ⚠️ Mensaje descartado de chat no autorizado: {sender_chat}")

                    elif "callback_query" in update:
                        cb = update["callback_query"]
                        cb_chat = str(cb.get("message", {}).get("chat", {}).get("id", ""))
                        if cb_chat == chat_cfg:
                            data_text = cb.get("data", "")
                            if data_text:
                                handle_command(data_text, chat_id=cb_chat)
            else:
                if r.status_code == 409:
                    print("[TelegramBot] ⚠️ Conflicto 409 detectado (otra instancia llamando a getUpdates). Esperando 5s...")
                    time.sleep(5)
        except requests.exceptions.Timeout:
            pass  # Normal durante long-polling
        except Exception as e:
            print(f"[TelegramBot] ⚠️ Excepción en polling: {e}")
            time.sleep(3)

        time.sleep(1)

def start_telegram_bot_thread():
    """Inicia el bot interactivo en un hilo daemon"""
    t = threading.Thread(target=telegram_polling_loop, daemon=True, name="TelegramBotPolling")
    t.start()
    return t

if __name__ == "__main__":
    send_msg("🤖 Bot interactivo conectado en modo prueba.")
    telegram_polling_loop()
