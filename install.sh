#!/usr/bin/env bash
# ============================================================
# POLY-GROK-OPI5 — Script de Instalación para Orange Pi 5 (ARM64)
# ============================================================
set -e

echo ""
echo "============================================================"
echo "  Instalando dependencias de POLY-GROK en Orange Pi 5 (ARM64)"
echo "============================================================"
echo ""

# 1. Actualizar repositorios e instalar librerías del sistema
echo "[1/4] Instalando paquetes base del sistema (Python, build-essential, SSL)..."
sudo apt update
sudo apt install -y python3 python3-pip python3-venv python3-dev build-essential libssl-dev libffi-dev curl git

# 2. Crear entorno virtual nativo ARM64
echo "[2/4] Creando entorno virtual .venv (ARM64)..."
if [ -d ".venv" ]; then
    echo "  El directorio .venv ya existe. Saltando creación."
else
    python3 -m venv .venv
fi

# 3. Activar y actualizar pip
echo "[3/4] Actualizando pip y herramientas de empaquetado..."
source .venv/bin/activate
pip install --upgrade pip setuptools wheel

# 4. Instalar librerías de Python
echo "[4/4] Instalando dependencias desde requirements.txt..."
pip install -r requirements.txt

# Dar permisos de ejecución a los scripts
chmod +x *.sh 2>/dev/null || true

echo ""
echo "============================================================"
echo "  ✅ Instalación completada con éxito en tu Orange Pi 5!"
echo "  Para arrancar el bot:        ./start_bot.sh"
echo "  Para arrancar el dashboard:  ./start_dashboard.sh"
echo "  Para arrancar ambos 24/7:    ./start_all.sh"
echo "============================================================"
echo ""
