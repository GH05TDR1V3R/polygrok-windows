@echo off
title POLY-GROK WINDOWS - Detener Procesos
color 0c
cd /d "%~dp0"

echo =====================================================================
echo               DETENIENDO PROCESOS DE POLY-GROK
echo =====================================================================
echo.

echo Buscando y cerrando procesos...

:: Detener ciadpi si estuviera corriendo
taskkill /f /im ciadpi.exe >nul 2>&1

:: Buscar procesos de Python asociados al bot y dashboard (PowerShell: wmic ya no existe en Windows 11 reciente)
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'run_scalper.py|DASH_|binance_whales.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1
:: Respaldo para Windows antiguos
wmic process where "CommandLine like '%%run_scalper.py%%' or CommandLine like '%%DASH_%%'" call terminate >nul 2>&1

:: Limpiar fichero de candado
if exist "data\scalper.lock" (
    del /f /q "data\scalper.lock" >nul 2>&1
    echo Candado liberado.
)

echo.
echo =====================================================================
echo  [OK] Todos los procesos de POLY-GROK han sido detenidos.
echo =====================================================================
echo.
timeout /t 3
