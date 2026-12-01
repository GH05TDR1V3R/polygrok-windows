# PolyGrok on Windows

Short notes for running this tree on Windows 10 or 11. The full guide, architecture diagrams and disclaimer are in [README.md](README.md).

## Quick start

1. Copy `config/.env.example` to `config/.env` and fill in the values you need. Keep `DRY_RUN=true`.
2. If you want whale copy-trading, set `WHALE_WALLETS` to a comma-separated list of Polygon addresses. The shipped defaults are empty on purpose.
3. Run `1_INSTALAR_DEPENDENCIAS.bat` to create `.venv` and install dependencies.
4. Run `4_INICIAR_TODO.bat` to start the scalper and the dashboard at [http://localhost:8055](http://localhost:8055).
5. Stop everything with `5_DETENER_TODO.bat`.

The other numbered `.bat` scripts cover starting the bot or a dashboard alone, PnL, wallet balance, Neon Desk, a DPI test, the Binance whale watcher and the six-month backtest. See the table in the main README.

To open the dashboard from another device on the same network, use `http://(your IP):8055`.

## DPI helper (not included)

Some Spanish ISPs interfere with `data-api.polymarket.com` (TCP resets such as error 10054). The scalper will use a local SOCKS5 proxy at `127.0.0.1:1080` if one is already running, and it will try to launch `bin/ciadpi.exe` if that file is present.

**This repository does not ship `bin/ciadpi.exe`.** If you need a DPI bypass, install [ByeDPI](https://github.com/hufrea/byedpi) yourself, place the Windows x64 `ciadpi.exe` in a `bin` folder next to `run_scalper.py`, and optionally set `CIADPI_ARGS` in `config/.env`. `9_TEST_DPI.bat` (`TEST_DPI.ps1`) can try a few argument combinations. A VPN is a valid alternative.

The process lock uses `msvcrt.locking` on Windows so two scalpers are less likely to run at once after a crash or reboot.

## Safety

Leave `DRY_RUN=true` until you are ready to risk real funds. Live trading is `DRY_RUN=false` and uses the Polymarket CLOB credentials and Polygon private key in `config/.env`. This is not financial advice; you can lose money.
