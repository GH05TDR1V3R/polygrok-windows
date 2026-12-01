@echo off
title POLY-GROK WINDOWS - Instalador de Dependencias
color 0b
cd /d "%~dp0"

echo =====================================================================
echo        POLY-GROK - INSTALACION DE ENTORNO VIRTUAL Y DEPENDENCIAS
echo =====================================================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] No se ha detectado Python en el sistema.
    echo Por favor instala Python 3.10 o superior marcando "Add Python to PATH".
    echo.
    pause
    exit /b 1
)

echo [1/4] Comprobando entorno virtual (.venv)...
if not exist ".venv" (
    echo Creando entorno virtual local...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Fallo al crear el entorno virtual.
        pause
        exit /b 1
    )
)
echo Entorno virtual listo.

echo.
echo [2/4] Activando entorno virtual...
call .venv\Scripts\activate.bat

echo.
echo [3/4] Actualizando gestor de paquetes pip...
python -m pip install --upgrade pip

echo.
echo [4/4] Instalando librerias desde requirements.txt...
pip install -r requirements.txt --ignore-requires-python

:: Inyectar shim de compatibilidad Python 3.10 -> 3.11 para polymarket-client
python -c "import sys, os; p = os.path.join(sys.prefix, 'Lib', 'site-packages', 'patch_compat.pth'); open(p, 'w').write('import sys; exec(\'import datetime, typing, typing_extensions, enum\\nif not hasattr(datetime, \\\"UTC\\\"):\\n datetime.UTC = datetime.timezone.utc\\nfor n in (\\\"Self\\\", \\\"assert_never\\\", \\\"TypeAlias\\\", \\\"LiteralString\\\", \\\"Never\\\", \\\"reveal_type\\\"):\\n if not hasattr(typing, n):\\n  setattr(typing, n, getattr(typing_extensions, n))\\nif not hasattr(enum, \\\"StrEnum\\\"):\\n class StrEnum(str, enum.Enum): pass\\n enum.StrEnum = StrEnum\')\n')"

echo.
echo =====================================================================
echo  [OK] INSTALACION COMPLETADA CON EXITO!
echo.
echo  Puedes usar ahora:
echo    2_INICIAR_BOT_SCALPER.bat  -> Iniciar el bot de trading
echo    3_INICIAR_DASHBOARD.bat    -> Iniciar el panel visual (Dashboard)
echo    4_INICIAR_TODO.bat         -> Iniciar ambos a la vez
echo =====================================================================
echo.
pause
