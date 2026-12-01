#!/usr/bin/env bash
cd "$(dirname "$0")"
if [ ! -d ".venv" ]; then
    echo "El entorno virtual .venv no existe. Ejecuta primero ./install.sh"
    exit 1
fi
source .venv/bin/activate
echo "[DASH-X-BOARD] Iniciando Dashboard en puerto 8055..."
exec python3 DASH_X_BOARD.py
