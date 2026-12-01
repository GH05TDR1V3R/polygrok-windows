#!/usr/bin/env bash
cd "$(dirname "$0")"

echo "Deteniendo procesos de POLY-GROK..."

# Buscar y matar procesos de python que ejecuten run_scalper o DASH_X_BOARD
pkill -f "run_scalper.py" 2>/dev/null && echo "🛑 Scalper detenido." || echo "ℹ️ Scalper no estaba en ejecución."
pkill -f "DASH_X_BOARD.py" 2>/dev/null && echo "🛑 Dashboard detenido." || echo "ℹ️ Dashboard no estaba en ejecución."

# Limpiar fichero de candado si quedara
rm -f data/scalper.lock

echo "Todos los procesos han sido detenidos."
