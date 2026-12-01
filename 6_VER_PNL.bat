@echo off
title POLY-GROK WINDOWS - Historial de PnL
color 0e
cd /d "%~dp0"

if exist ".venv\Scripts\activate.bat" (
    call .venv\Scripts\activate.bat
    python check_pnl.py
) else (
    python check_pnl.py
)

echo.
pause
