"""Executor — Ejecuta órdenes en Polymarket usando polymarket-client SDK"""
import os, sys, asyncio
from dotenv import load_dotenv

load_dotenv("config/.env", override=True)

HOST = "https://clob.polymarket.com"
CHAIN_ID = 137

_secure = None

def get_pk():
    pk = os.getenv("POLYGON_PK", "")
    return pk if pk.startswith("0x") else "0x" + pk


# ── Parches de red/wallet para esta maquina ──────────────────────────
# 1) Orange (MasOrange) intercepta polygon.drpc.org y *.publicnode.com con su
#    certificado "ciberproteccion.orange.es" -> el SDK falla con
#    SSLCertVerificationError y no puede derivar la wallet. Usamos otro RPC.
# 2) Si NO se pasa wallet, el SDK deriva la wallet "beacon". OJO 2026-10-01: el
#    shape legacy (UUPS) vive en OTRA direccion y ya NO se puede desplegar (solo
#    el rol legacy-deployer de Polymarket). Usar SIEMPRE el shape beacon vivo:
RPC_OK = os.getenv("POLY_RPC_URL", "https://polygon.rpc.thirdweb.com")
DEPOSIT_WALLET = os.getenv("POLY_DEPOSIT_WALLET",
                           "0x0000000000000000000000000000000000000000")


def _make_secure(pk, key, secret, passphrase):
    """Devuelve la coroutine de AsyncSecureClient bien configurada."""
    from dataclasses import replace
    from polymarket import AsyncSecureClient, BuilderApiKey
    from polymarket.environments import PRODUCTION
    return AsyncSecureClient.create(
        private_key=pk,
        wallet=DEPOSIT_WALLET,
        environment=replace(PRODUCTION, rpc_url=RPC_OK),
        api_key=BuilderApiKey(key=key, secret=secret, passphrase=passphrase),
    )


def get_client():
    """Crea/retorna SecureClient singleton usando BuilderApiKey"""
    global _secure
    if _secure is not None:
        return _secure
    try:
        from polymarket import AsyncSecureClient, BuilderApiKey
        pk = get_pk()
        # OJO 2026-10-01 (Hermes): POLYMARKET_API_KEY/SECRET/PASSPHRASE son
        # credenciales L2 del CLOB, NO valen para el relayer gasless -> el SDK
        # devolvia RequestRejectedError: "invalid authorization" (y tambien
        # enmascaraba fallos de balance). El relayer necesita credenciales
        # BUILDER: read POLY_BUILDER_* from config/.env. No default credentials are shipped.
        builder_key = os.getenv("POLY_BUILDER_KEY") or ""  # (your Polymarket builder API key)
        builder_secret = os.getenv("POLY_BUILDER_SECRET") or ""  # (your Polymarket builder API secret)
        builder_pass = os.getenv("POLY_BUILDER_PASSPHRASE") or ""  # (your Polymarket builder API passphrase)

        # No podemos guardar el async client como singleton fácilmente en sync code
        # Retornamos las credenciales para uso directo
        return {
            "pk": pk,
            "builder_key": builder_key,
            "builder_secret": builder_secret,
            "builder_pass": builder_pass,
        }
    except Exception as e:
        print(f"[Executor] Error: {e}")
        return None


async def _setup_approvals_async() -> dict:
    """Verifica y configura approvals ERC20 + ERC1155 necesarios para buy y sell"""
    cfg = get_client()
    if not cfg:
        return {"ok": False, "error": "No config"}
    try:
        secure = await asyncio.wait_for(
            _make_secure(cfg["pk"], cfg["builder_key"],
                         cfg["builder_secret"], cfg["builder_pass"]),
            timeout=15
        )
        # 1. Comprobar si ya tenemos allowances activos (caso normal: instantáneo ~1-2s)
        try:
            bal = await asyncio.wait_for(
                secure.get_balance_allowance(asset_type="COLLATERAL"),
                timeout=8
            )
            allowances = getattr(bal, "allowances", {}) or {}
            if any(v and int(v) > 0 for v in allowances.values()):
                await secure.close()
                return {"ok": True, "result": "Approvals ya activos"}
        except Exception:
            pass

        # 2. Si faltaran allowances, solicitar las aprobaciones necesarias
        from polymarket.environments import PRODUCTION
        from polymarket._internal.actions.relayer.approvals import _required_trading_approvals
        BLOCKED = "0x0000000000000000000000000000000000000000"
        erc20, erc1155 = _required_trading_approvals(PRODUCTION)
        ok_count = 0
        for a in erc20:
            if a.spender.lower() == BLOCKED:
                continue
            try:
                await asyncio.wait_for(
                    secure.approve_erc20(token_address=a.token_address,
                                          spender_address=a.spender, amount="max"),
                    timeout=5
                )
                ok_count += 1
            except Exception:
                pass
        for a in erc1155:
            if a.operator.lower() == BLOCKED:
                continue
            try:
                await asyncio.wait_for(
                    secure.approve_erc1155_for_all(token_address=a.token_address,
                                                    operator_address=a.operator,
                                                    approved=True),
                    timeout=5
                )
                ok_count += 1
            except Exception:
                pass
        await secure.close()
        return {"ok": True, "result": f"Aprobados {ok_count} operadores"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def setup_approvals() -> dict:
    """Setup approvals sync — llamar una vez al arrancar"""
    try:
        return asyncio.run(_setup_approvals_async())
    except Exception as e:
        return {"ok": False, "error": str(e)}


async def _get_secure_client(cfg):
    return await asyncio.wait_for(
        _make_secure(cfg["pk"], cfg["builder_key"],
                     cfg["builder_secret"], cfg["builder_pass"]),
        timeout=30
    )


async def _place_order_async(token_id: str, side: str, price: str, size: str) -> dict:
    """
    Coloca MARKET order (FAK).
    FIX 1: Para SELL — verifica allowance ERC1155 antes de enviar.
    FIX 2: Para SELL — aplica margen 0.999 sobre shares para evitar rechazo por decimales.
    FIX 4: Try/catch robusto con timeouts explícitos en cada await.
    """
    cfg = get_client()
    if not cfg:
        return {"ok": False, "error": "No config"}

    try:
        # FIX 4: timeout en creación del cliente
        try:
            secure = await asyncio.wait_for(_get_secure_client(cfg), timeout=20)
        except asyncio.TimeoutError:
            return {"ok": False, "error": "Timeout conectando al cliente CLOB"}

        kwargs = {
            "token_id": token_id,
            "side":     side,
            "order_type": "FAK",
        }

        if side == "BUY":
            kwargs["amount"] = float(size)
        else:
            # FIX 2: margen de seguridad 0.999 para evitar rechazo por decimales
            raw_shares = float(size)
            safe_shares = round(raw_shares * 0.999, 4)
            safe_shares = max(safe_shares, MIN_SHARES)
            kwargs["shares"] = safe_shares

        # FIX 4: timeout en place_market_order
        try:
            response = await asyncio.wait_for(
                secure.place_market_order(**kwargs),
                timeout=25
            )
        except asyncio.TimeoutError:
            await secure.close()
            return {"ok": False, "error": "Timeout en place_market_order"}
        except Exception as e:
            err = str(e)
            await secure.close()
            # FIX 1: detectar error de allowance y reportar claramente
            if "allowance" in err.lower() or "approve" in err.lower():
                return {"ok": False, "error": f"ALLOWANCE_ERROR: {err[:80]}",
                        "needs_approval": True}
            # Mercado ya cerrado/resuelto: no tiene sentido reintentar la venta
            if "no orderbook" in err.lower() or "orderbook does not exist" in err.lower():
                return {"ok": False, "error": err[:100], "no_market": True}
            return {"ok": False, "error": err[:100]}

        await secure.close()

        ok_flag  = getattr(response, 'ok', False)
        status   = getattr(response, 'status', 'unknown')
        order_id = getattr(response, 'order_id', '')
        making   = float(getattr(response, 'making_amount', 0) or 0)
        taking   = float(getattr(response, 'taking_amount', 0) or 0)

        if not ok_flag:
            msg = getattr(response, 'message', str(response))
            needs_approval = "allowance" in msg.lower() or "approve" in msg.lower()
            return {"ok": False, "error": msg[:100],
                    "needs_approval": needs_approval}

        if status == "matched":
            # CLOB: `making` = lo que ENTREGAS, `taking` = lo que RECIBES.
            #   BUY  -> entregas USDC (making) y recibes shares (taking)
            #   SELL -> entregas shares (making) y recibes USDC (taking)
            # (Verificado 2026-10-01 contra las posiciones reales: la version
            #  anterior lo tenia invertido y registraba $1010 por una orden de $2)
            if side == "BUY":
                filled_usdc, filled_shares = making, taking
            else:
                filled_shares, filled_usdc = making, taking
            return {
                "ok": True, "filled": True, "status": "matched",
                "order_id": order_id,
                "filled_usdc":   filled_usdc,
                "filled_shares": filled_shares,
                "raw_making": making,
                "raw_taking": taking,
            }
        else:
            # FIX 3: status live/delayed = sin liquidez — el caller puede reintentar
            return {"ok": False, "filled": False,
                    "error": f"No fill (status={status})",
                    "no_liquidity": True,
                    "order_id": order_id}

    except Exception as e:
        return {"ok": False, "error": f"Error inesperado: {str(e)[:100]}"}


async def _get_clob_balance_async() -> float:
    """Obtiene balance USDC real desde CLOB autenticado"""
    cfg = get_client()
    if not cfg:
        return -1.0
    try:
        secure = await asyncio.wait_for(
            _make_secure(cfg["pk"], cfg["builder_key"],
                         cfg["builder_secret"], cfg["builder_pass"]),
            timeout=30
        )
        bal = await asyncio.wait_for(
            secure.get_balance_allowance(asset_type="COLLATERAL"),
            timeout=15
        )
        await secure.close()
        # El SDK devuelve el balance en unidades base (6 decimales USDC)
        raw = getattr(bal, "balance", None) or getattr(bal, "asset_balance", None) or 0
        return float(raw) / 1e6
    except Exception as e:
        print(f"[Executor] Error balance CLOB: {e}")
        return -1.0


def get_clob_balance() -> float:
    """Balance USDC real en Polymarket CLOB (sync wrapper)"""
    try:
        return asyncio.run(_get_clob_balance_async())
    except Exception as e:
        print(f"[Executor] get_clob_balance error: {e}")
        return -1.0


MIN_SHARES = 5.0  # Polymarket requiere mínimo 5 shares por orden


def _matched_size(order_obj) -> float:
    """FIX 2026-11-05: lee cuántas shares se llenaron realmente de una orden (SDK/dict)."""
    if order_obj is None:
        return 0.0
    for k in ("size_matched", "sizeMatched", "matched_size", "filled_size"):
        v = order_obj.get(k) if isinstance(order_obj, dict) else getattr(order_obj, k, None)
        if v not in (None, ""):
            try:
                return float(v)
            except Exception:
                pass
    return 0.0


def simulate_book_sell(token_id: str, shares: float):
    """FIX 2026-11-05 (DRY_RUN realista): recorre los BIDS reales del libro.
    Devuelve (precio_medio, shares_llenables) o (None, 0) si no hay libro."""
    import requests as _rq
    try:
        r = _rq.get(f"https://clob.polymarket.com/book?token_id={token_id}", timeout=5)
        if not r.ok:
            return None, 0.0
        bids = [(float(b.get("price", 0) or 0), float(b.get("size", 0) or 0)) for b in r.json().get("bids", [])]
        bids = sorted([b for b in bids if b[0] > 0 and b[1] > 0], key=lambda x: -x[0])
        left, got_usdc, got_sh = float(shares), 0.0, 0.0
        for px, sz in bids:
            take = min(left, sz)
            got_usdc += take * px; got_sh += take; left -= take
            if left <= 1e-9:
                break
        if got_sh <= 0:
            return None, 0.0
        return got_usdc / got_sh, got_sh
    except Exception:
        return None, 0.0


def sim_taker_fee(price: float, notional_usdc: float, token_id: str = None) -> float:
    """Comisión taker REAL (feeSchedule del mercado vía agents/fees.py) para un importe en USDC."""
    from agents.fees import taker_fee_usdc
    p = max(float(price), 0.01)
    return taker_fee_usdc(p, max(notional_usdc, 0.0) / p, token_id)

def _usdc_to_shares(size_usdc: float, price: float) -> float:
    """Convierte USDC a shares respetando mínimo de 5"""
    if price <= 0:
        return MIN_SHARES
    return max(size_usdc / price, MIN_SHARES)


async def _place_limit_buy_async(token_id: str, max_price: float, size_usdc: float) -> dict:
    """BUY con orden LIMIT al mejor ask del libro (cruce inmediato garantizado al mejor precio disponible).
    Verifica que el mejor ask no exceda el precio máximo permitido (filtro anti-slippage).
    """
    cfg = get_client()
    if not cfg:
        return {"ok": False, "error": "No config"}
    secure = await asyncio.wait_for(_get_secure_client(cfg), timeout=20)
    try:
        ob = await asyncio.wait_for(secure.get_order_book(token_id=token_id), timeout=15)
        asks = [float(getattr(a, "price", 0) or 0) for a in (getattr(ob, "asks", []) or [])]
        asks = [a for a in asks if a > 0]
        if not asks:
            return {"ok": False, "filled": False, "error": "No fill (sin asks en el libro)"}
        best_ask = min(asks)
        if best_ask > max_price:
            return {"ok": False, "filled": False, "error": f"Slippage rechazado: best ask {best_ask:.4f} > máx permitido {max_price:.4f}"}

        # Calcular shares necesarias respetando mínimo de Polymarket
        shares = round(float(size_usdc) / best_ask, 2)
        shares = max(shares, MIN_SHARES)

        resp = await asyncio.wait_for(
            secure.place_limit_order(token_id=token_id, price=best_ask, size=shares, side="BUY"),
            timeout=25
        )

        ok_flag = getattr(resp, "ok", False)
        status = getattr(resp, "status", "unknown")
        making = float(getattr(resp, "making_amount", 0) or 0)
        taking = float(getattr(resp, "taking_amount", 0) or 0)
        order_id = getattr(resp, "order_id", "")

        # Si no se matcheó de inmediato pero la orden quedó 'live', darle 1.5s o cancelar
        # para NO dejar una orden huérfana en el libro que se llene sin seguimiento
        if ok_flag and status != "matched" and order_id:
            try:
                await asyncio.sleep(1.5)
                ord_chk = await secure.get_order(order_id)
                chk_st = getattr(ord_chk, "status", "")
                if chk_st == "matched":
                    status = "matched"
                    making = float(getattr(ord_chk, "making_amount", 0) or 0)
                    taking = float(getattr(ord_chk, "taking_amount", 0) or 0)
                else:
                    await secure.cancel_order(order_id)
                    # FIX 2026-11-05: antes se ignoraban los fills parciales -> shares sin registrar
                    part = _matched_size(ord_chk)
                    try:
                        part = max(part, _matched_size(await secure.get_order(order_id)))
                    except Exception:
                        pass
                    if part > 0:
                        return {"ok": True, "filled": True, "status": "partial",
                                "order_id": order_id,
                                "filled_usdc": round(part * best_ask, 6),
                                "filled_shares": part, "fill_price": best_ask,
                                "partial": True}
                    return {"ok": False, "filled": False, "error": f"No fill inmediato: orden {order_id[:16]} cancelada"}
            except Exception as _chk_err:
                try:
                    await secure.cancel_order(order_id)
                except Exception:
                    pass
                return {"ok": False, "filled": False, "error": f"Orden cancelada tras fallo: {_chk_err}"}

        # FIX 2026-11-05: si sólo se llenó parte, cancelar el resto para no dejar orden huérfana
        if ok_flag and status == "matched" and order_id and 0 < taking < shares * 0.98:
            try:
                await secure.cancel_order(order_id)
            except Exception:
                pass
        if ok_flag and status == "matched":
            filled_usdc = making if making > 0 else round(shares * best_ask, 4)
            filled_shares = taking if taking > 0 else shares
            fill_price = round(filled_usdc / filled_shares, 4) if filled_shares > 0 else best_ask
            return {
                "ok": True, "filled": True, "status": "matched",
                "order_id": order_id,
                "filled_usdc": filled_usdc,
                "filled_shares": filled_shares,
                "fill_price": fill_price,
                "raw_making": making, "raw_taking": taking,
            }
        msg = str(getattr(resp, "message", resp) or "")
        return {"ok": False, "filled": False, "error": f"No fill (status={status}) {msg[:80]}"}
    finally:
        try:
            await secure.close()
        except Exception:
            pass


def place_buy_order(token_id: str, price: float, size_usdc: float) -> dict:
    """BUY protegido con control estricto de slippage y orden LIMIT al mejor ask."""
    try:
        max_slippage = float(os.getenv("MAX_SLIPPAGE_PCT", "0.025"))
        max_allowed = round(price * (1 + max_slippage), 4)
        # 1. Intentar orden limit al mejor ask con límite de precio
        res = asyncio.run(_place_limit_buy_async(token_id, max_allowed, float(size_usdc)))
        if res.get("ok"):
            return res
        # Si fue rechazado por slippage, abortar inmediatamente para no perder dinero
        if "Slippage" in res.get("error", ""):
            print(f"  [Executor] ⛔ {res.get('error')}")
            return res
        # Si falló por otra razón, reintentar con mercado FAK sólo si el precio no se dispara
        return res
    except Exception as e:
        return {"ok": False, "error": str(e)}


async def _place_limit_sell_async(token_id: str, size_shares: float) -> dict:
    """SELL con orden LIMIT al mejor bid (cruce inmediato = se llena igual que a mercado).

    OJO 2026-10-01 (Hermes): el market FAK del SDK devuelve un falso ALLOWANCE_ERROR
    ("not enough balance -> balance: <shares reales>") cuando la posicion es pequena,
    dejando la posicion atrapada. Verificado: con limit al mejor bid se llena
    (2.7 y 4.65 shares, status=matched).
    """
    cfg = get_client()
    if not cfg:
        return {"ok": False, "error": "No config"}
    secure = await asyncio.wait_for(_get_secure_client(cfg), timeout=20)
    try:
        ob = await asyncio.wait_for(secure.get_order_book(token_id=token_id), timeout=15)
        bids = [float(getattr(b, "price", 0) or 0) for b in (getattr(ob, "bids", []) or [])]
        bids = [b for b in bids if b > 0]
        if not bids:
            return {"ok": False, "filled": False, "error": "No fill (sin bids)"}
        best = max(bids)
        resp = None
        for size in (round(float(size_shares), 6), round(float(size_shares) * 0.999, 6)):
            if size <= 0:
                continue
            try:
                resp = await asyncio.wait_for(
                    secure.place_limit_order(token_id=token_id, price=best, size=size, side="SELL"),
                    timeout=25)
                break
            except Exception as e:
                last = e
                continue
        if resp is None:
            raise last

        ok_flag = getattr(resp, "ok", False)
        status = getattr(resp, "status", "unknown")
        making = float(getattr(resp, "making_amount", 0) or 0)
        taking = float(getattr(resp, "taking_amount", 0) or 0)
        order_id = getattr(resp, "order_id", "") or ""
        req_size = float(size_shares)

        # FIX 2026-11-05: si queda resto en el libro (parcial o 'live'), esperar 1.5s,
        # leer lo llenado y CANCELAR el resto. Antes quedaban órdenes colgadas sin control.
        if ok_flag and order_id and (status != "matched" or making < req_size * 0.98):
            try:
                await asyncio.sleep(1.5)
                chk = await secure.get_order(order_id)
                part = _matched_size(chk)
                try:
                    await secure.cancel_order(order_id)
                except Exception:
                    pass
                if part > making:
                    making = part
                    taking = round(part * best, 6)
                    status = "matched"
            except Exception:
                try:
                    await secure.cancel_order(order_id)
                except Exception:
                    pass
    finally:
        try:
            await secure.close()
        except Exception:
            pass

    if ok_flag and status == "matched" and making > 0:
        return {"ok": True, "filled": True, "status": "matched",
                "order_id": getattr(resp, "order_id", ""),
                "filled_usdc": taking, "filled_shares": making,
                "raw_making": making, "raw_taking": taking, "sell_price": best}
    msg = str(getattr(resp, "message", resp) or "")
    return {"ok": False, "filled": False, "error": f"No fill (status={status}) {msg[:80]}"}


def place_sell_order(token_id: str, price: float, size_shares: float) -> dict:
    """Vende la posicion. Primero limit al mejor bid; si no, market FAK de respaldo.

    FIX 2026-10-01 (Hermes): antes inflaba el tamano a MIN_SHARES=5 con
    `max(size_shares, MIN_SHARES)` -> en posiciones de 2-4 shares el CLOB rechazaba
    y el bot lo marcaba como ALLOWANCE_ERROR (1.073 casos en el log), dejando el
    capital atrapado en posiciones que no se cerraban nunca.
    """
    try:
        if float(size_shares) <= 0:
            return {"ok": False, "error": "sin shares que vender"}
        res = asyncio.run(_place_limit_sell_async(token_id, float(size_shares)))
        if res.get("ok"):
            return res
        # respaldo: market FAK con el tamano exacto (por si el book esta raro)
        shares = round(float(size_shares) * 0.999, 6)
        res2 = asyncio.run(_place_order_async(token_id, "SELL", f"{price:.2f}", f"{shares:.6f}"))
        if res2.get("ok"):
            return res2
        return res if res.get("error") else res2
    except Exception as e:
        return {"ok": False, "error": str(e)}


MAX_SPREAD_PCT = float(os.getenv("MAX_SPREAD_PCT", "0.04"))   # máx 4% de spread para entrar

# Re-exportar funciones del modelo cuantitativo Avellaneda-Stoikov
from agents.dynamic_spread import (
    calculate_dynamic_spread,
    get_reservation_price,
    get_dynamic_quote
)


def check_spread(token_id: str, inventory: float = 0.0, max_inventory: float = 8.0) -> dict:
    """
    Comprueba el spread bid/ask del token en el CLOB y calcula el spread dinámico
    según el modelo Avellaneda-Stoikov (ajuste por inventario e incertidumbre).
    Retorna {"ok": bool, "spread_pct": float, "bid": float, "ask": float,
            "mid": float, "optimal_bid": float, "optimal_ask": float}
    """
    import requests
    try:
        r = requests.get(
            f"https://clob.polymarket.com/book?token_id={token_id}",
            timeout=6)
        if not r.ok:
            return {"ok": False, "spread_pct": 1.0, "reason": "No se pudo verificar el libro de órdenes (CLOB HTTP error)"}
        data  = r.json()
        bids  = [float(b.get("price", 0)) for b in data.get("bids", []) if float(b.get("price", 0) or 0) > 0]
        asks  = [float(a.get("price", 0)) for a in data.get("asks", []) if float(a.get("price", 0) or 0) > 0]
        if not bids or not asks:
            return {"ok": False, "spread_pct": 1.0, "reason": "Sin liquidez (sin bids/asks)"}
        best_bid = max(bids)     # mejor bid = el mas alto
        best_ask = min(asks)     # mejor ask = el mas bajo
        mid      = (best_bid + best_ask) / 2.0
        spread   = (best_ask - best_bid) / mid if mid > 0 else 1.0
        spread   = round(spread, 4)
        ok       = spread <= MAX_SPREAD_PCT

        # Cálculo dinámico Avellaneda-Stoikov
        dyn_bid, dyn_ask = calculate_dynamic_spread(
            mid_price=mid,
            inventory=inventory,
            max_inventory=max_inventory,
            base_spread=0.02,
            gamma=0.08,
            decimals=3
        )

        return {
            "ok": ok,
            "spread_pct": spread,
            "bid": best_bid,
            "ask": best_ask,
            "mid": round(mid, 4),
            "optimal_bid": dyn_bid,
            "optimal_ask": dyn_ask,
            "reason": "" if ok else f"Spread {spread*100:.1f}% > {MAX_SPREAD_PCT*100:.0f}%"
        }
    except Exception as e:
        return {"ok": False, "spread_pct": 1.0, "reason": f"Error verificando libro: {e}"}



def get_token_id(market_slug: str, outcome: str) -> str | None:
    """Busca el token_id de un mercado por slug y outcome via Gamma API"""
    import requests, json
    try:
        r = requests.get(
            f"https://gamma-api.polymarket.com/markets?slug={market_slug}",
            timeout=15)
        data = r.json()
        if data:
            m = data[0]
            outcomes = m.get("outcomes", [])
            if isinstance(outcomes, str):
                outcomes = json.loads(outcomes)
            token_ids = m.get("clobTokenIds", [])
            if isinstance(token_ids, str):
                token_ids = json.loads(token_ids)
            for i, o in enumerate(outcomes):
                if o.lower() == outcome.lower() and i < len(token_ids):
                    return token_ids[i]
    except Exception as e:
        print(f"[Executor] Error get_token_id: {e}")
    return None


def copy_trade(market_title: str, market_slug: str, outcome: str,
               price: float, size_usdc: float) -> dict:
    """Copia un trade de whale en Polymarket"""
    # Guard de balance: verificar contra CLOB real antes de enviar
    real_bal = get_clob_balance()
    if 0 <= real_bal < size_usdc:
        print(f"[Executor] ⛔ Balance CLOB ${real_bal:.4f} < orden ${size_usdc:.2f} — abortado")
        return {"ok": False, "error": f"Balance insuficiente: ${real_bal:.4f}"}
    print(f"[Executor] Copiando: {outcome} @ ${price:.2f} x ${size_usdc:.2f}  (balance CLOB ${real_bal:.4f})")
    token_id = get_token_id(market_slug, outcome)
    if not token_id:
        return {"ok": False, "error": f"No se encontro token_id para {market_slug}/{outcome}"}
    result = place_buy_order(token_id, price, size_usdc)
    return result
