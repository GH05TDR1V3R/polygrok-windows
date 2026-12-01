#!/usr/bin/env bash
cd "$(dirname "$0")"

mkdir -p logs

if [ ! -d ".venv" ]; then
    echo "El entorno virtual .venv no existe. Ejecuta primero ./install.sh"
    exit 1
fi

source .venv/bin/activate

echo "============================================================"
echo "  Arrancando POLY-GROK y DASHBOARD en segundo plano (24/7)"
echo "============================================================"

# Arrancar Scalper en background
nohup python3 run_scalper.py > logs/scalper.log 2>&1 &
SCALPER_PID=$!
echo "✅ Scalper iniciado (PID: $SCALPER_PID) -> logs/scalper.log"

# Arrancar Dashboard en background
nohup python3 DASH_X_BOARD.py > logs/dashboard.log 2>&1 &
DASH_PID=$!
echo "✅ Dashboard iniciado (PID: $DASH_PID) -> logs/dashboard.log"

IP_LOCAL=$(hostname -I | awk '{print $1}')
echo ""
echo "Accede al Dashboard desde cualquier PC o móvil en tu red:"
echo "👉 http://${IP_LOCAL:-localhost}:8055"
echo ""
echo "Para detener ambos procesos: ./stop_all.sh"
echo "============================================================"
