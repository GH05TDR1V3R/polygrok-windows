@echo off
title POLY-GROK WINDOWS - Lanzador Global
color 0e
cd /d "%~dp0"

echo =====================================================================
echo              INICIANDO POLY-GROK Y DASHBOARD (WINDOWS)
echo =====================================================================
echo.

if not exist ".venv\Scripts\activate.bat" (
    echo [AVISO] El entorno virtual no existe todavia.
    echo Ejecutando instalador primero...
    call 1_INSTALAR_DEPENDENCIAS.bat
)

:: Limpiar candado previo
if exist "data\scalper.lock" del /f /q "data\scalper.lock" >nul 2>&1

echo [1/2] Arrancando Bot Scalper en ventana independiente...
start "POLY-GROK - Scalper" cmd /k "cd /d ""%~dp0"" && call .venv\Scripts\activate.bat && python run_scalper.py"

echo [2/2] Arrancando Dashboard en ventana independiente...
start "POLY-GROK - Dashboard" cmd /k "cd /d ""%~dp0"" && call .venv\Scripts\activate.bat && python DASH_X_BOARD.py"

echo.
echo Abriendo Dashboard en tu navegador...
start "" cmd /c "timeout /t 3 /nobreak >nul && start http://localhost:8055"

echo.
echo =====================================================================
echo  Los dos procesos se estan ejecutando en sus ventanas correspondientes.
echo  Para detenerlos por completo cuando quieras, ejecuta: 5_DETENER_TODO.bat
echo =====================================================================
echo.
timeout /t 5
