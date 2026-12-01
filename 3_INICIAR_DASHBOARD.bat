@echo off
title POLY-GROK WINDOWS - Dashboard Visual
color 0d
cd /d "%~dp0"

echo =====================================================================
echo               POLY-GROK - DASHBOARD VISUAL (PUERTO 8055)
echo =====================================================================
echo.

if not exist ".venv\Scripts\activate.bat" (
    echo [AVISO] El entorno virtual no existe todavia.
    echo Ejecutando instalador primero...
    call 1_INSTALAR_DEPENDENCIAS.bat
)

call .venv\Scripts\activate.bat

echo Abriendo panel en el navegador (http://localhost:8055)...
start "" cmd /c "timeout /t 3 /nobreak >nul && start http://localhost:8055"

echo Iniciando servidor Dashboard (DASH_X_BOARD.py)...
python DASH_X_BOARD.py

echo.
echo El Dashboard se ha cerrado.
pause
