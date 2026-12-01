@echo off
title POLY-GROK - BINANCE WHALES
color 0e
cd /d "%~dp0"
if not exist ".venv\Scripts\activate.bat" call 1_INSTALAR_DEPENDENCIAS.bat
call .venv\Scripts\activate.bat
echo Vigilando ballenas de Binance (solo registra, no opera). Ctrl+C para parar.
python binance_whales.py
pause
