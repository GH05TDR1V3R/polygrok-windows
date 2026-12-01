@echo off
title POLY-GROK - NEON DESK (8056)
color 0d
cd /d "%~dp0"
if not exist ".venv\Scripts\activate.bat" call 1_INSTALAR_DEPENDENCIAS.bat
call .venv\Scripts\activate.bat
start "" cmd /c "timeout /t 3 /nobreak >nul && start http://localhost:8056"
python DASH_NEON_DESK.py
pause
