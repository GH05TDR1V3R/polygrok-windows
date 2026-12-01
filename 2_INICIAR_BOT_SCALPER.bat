@echo off
title POLY-GROK WINDOWS - Bot Scalper
color 0a
cd /d "%~dp0"

echo =====================================================================
echo                    POLY-GROK BOT SCALPER (WINDOWS)
echo =====================================================================
echo.

if not exist ".venv\Scripts\activate.bat" (
    echo [AVISO] El entorno virtual no existe todavia.
    echo Ejecutando instalador primero...
    call 1_INSTALAR_DEPENDENCIAS.bat
)

call .venv\Scripts\activate.bat

if not exist "logs" mkdir logs

:: Limpiar candado residual si el bot se cerro bruscamente
if exist "data\scalper.lock" del /f /q "data\scalper.lock" >nul 2>&1

echo Iniciando run_scalper.py...
echo Presiona Ctrl+C en esta ventana para detener el bot.
echo.
python run_scalper.py

echo.
echo El bot se ha detenido.
pause
