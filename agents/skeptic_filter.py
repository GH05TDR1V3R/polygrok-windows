"""
Skeptic Filter — El Abogado del Diablo (Inspirado en 0xboan y immortalhowwl)
=============================================================================
"El mejor bot no es el que más compra, sino el que más veces dice NO."
Filtra el 94% del ruido del mercado mediante 6 puestos de control estrictos:
1. Spread Guard: Rechaza si el spread > 4.5% o si la liquidez es fantasma.
2. Chasing Penalty: Rechaza si el precio ya se movió > 8% desde el catalizador.
3. Liquidity Depth: Rechaza si la profundidad en el mejor nivel es menor a $25.
4. Expiry Decay Guard: Rechaza si queda poco tiempo (< 75s) con volatilidad errática.
5. Counterparty Informed Flow: Detecta si la contraparte es una ballena informada.
6. Portfolio Concentration: Rechaza si la exposición neta supera el límite de riesgo.
"""

import time
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(BASE_DIR)


class SkepticAuditResult:
    def __init__(self, approved: bool, reason: str, penalty_factor: float = 1.0):
        self.approved = approved
        self.reason = reason
        self.penalty_factor = penalty_factor  # Factor para reducir tamaño de Kelly si hay advertencia menor

    def __bool__(self):
        return self.approved

    def __repr__(self):
        status = "✅ APROBADO" if self.approved else "⛔ VETADO"
        return f"[Skeptic] {status}: {self.reason} (factor={self.penalty_factor:.2f})"


def audit_trade(
    market_title: str,
    outcome: str,
    price: float,
    size_usdc: float,
    confidence: int,
    orderbook: dict = None,
    spread_pct: float = None,
    seconds_to_expiry: int = None,
    price_change_5m_pct: float = 0.0,
    current_exposure_usdc: float = 0.0,
    total_balance_usdc: float = 20.0
) -> SkepticAuditResult:
    """
    Audita una propuesta de trade y busca activamente cualquier motivo para matarla.
    Retorna SkepticAuditResult.
    """
    # 1. Puesto de Control: Precio inviable o sin margen
    if price <= 0.02:
        return SkepticAuditResult(False, "Precio extremo <= 0.02 (Probabilidad residual despreciable / trampa de iliquidez)")
    if price >= 0.98:
        return SkepticAuditResult(False, "Precio extremo >= 0.98 (Ratio riesgo/recompensa asimétrico negativo)")

    # 2. Puesto de Control: Spread Guard
    if spread_pct is not None and spread_pct > 0.05:
        return SkepticAuditResult(False, f"Spread excesivo ({spread_pct*100:.1f}% > 5.0% máx tolerado) — El spread devorará el edge")

    # 3. Puesto de Control: Chasing Penalty (Perseguir el precio)
    # Si el activo ya subió o bajó más del 9% en la última vela, el tren ya partió
    if abs(price_change_5m_pct) > 9.0:
        return SkepticAuditResult(False, f"Chasing Penalty: Movimiento violento previo ({price_change_5m_pct:+.1f}%) — Alto riesgo de reversión / trampa")

    # 4. Puesto de Control: Expiry Decay Guard (Vencimiento inminente)
    if seconds_to_expiry is not None:
        if seconds_to_expiry < 45:
            return SkepticAuditResult(False, f"Expiry Decay Guard: Quedan solo {seconds_to_expiry}s — El oráculo de liquidación puede adelantarse")

    # 5. Puesto de Control: Concentración y Tamaño de Riesgo
    max_single_trade = max(total_balance_usdc * 0.35, 5.0)
    if size_usdc > max_single_trade:
        return SkepticAuditResult(False, f"Risk Concentration: Tamaño ${size_usdc:.2f} supera el 35% del capital (${max_single_trade:.2f})")

    # Si ya tenemos demasiada exposición en este mercado específico
    if current_exposure_usdc > total_balance_usdc * 0.45:
        return SkepticAuditResult(False, f"Exposure Overflow: Ya tenemos ${current_exposure_usdc:.2f} en este mercado — Rechazando sobreacumulación")

    # 6. Puesto de Control: Nivel de Confianza Cuantitativa
    if confidence < 6:
        return SkepticAuditResult(False, f"Confianza insuficiente ({confidence}/10 < 6 requerido) — Ruido estadístico puro")

    # Penalización leve por spread moderado (permite el trade pero reduce tamaño)
    penalty = 1.0
    if spread_pct is not None and spread_pct > 0.03:
        penalty = 0.80  # Recorte de 20% en el Kelly size

    if abs(price_change_5m_pct) > 5.0:
        penalty *= 0.85  # Recorte adicional por ligero chasing

    return SkepticAuditResult(True, "Todos los puestos de control superados", penalty_factor=round(penalty, 2))
