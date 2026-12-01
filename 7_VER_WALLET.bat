@echo off
title POLY-GROK WINDOWS - Consulta de Wallet
color 0b
cd /d "%~dp0"

if exist ".venv\Scripts\activate.bat" (
    call .venv\Scripts\activate.bat
    python check_wallet.py
) else (
    python check_wallet.py
)

echo.
pause
