#!/usr/bin/env bash
cd "$(dirname "$0")"
if [ ! -d ".venv" ]; then
    echo "El entorno virtual .venv no existe. Ejecuta primero ./install.sh"
    exit 1
fi
source .venv/bin/activate
echo "[POLY-GROK] Iniciando Bot Scalper en Orange Pi 5..."
exec python3 run_scalper.py
