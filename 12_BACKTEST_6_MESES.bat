@echo off
title POLY-GROK - BACKTEST 6 MESES (Binance)
color 0b
cd /d "%~dp0"
if not exist ".venv\Scripts\activate.bat" call 1_INSTALAR_DEPENDENCIAS.bat
call .venv\Scripts\activate.bat
echo Descargando 6 meses de historico de Binance y simulando (unos minutos la primera vez)...
python backtest_binance.py --months 6
echo.
echo El informe completo esta en la carpeta reports
start "" reports
pause
