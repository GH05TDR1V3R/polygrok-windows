# PolyGrok user guide

This is the longer manual. The short version, badges and diagrams are in the root [README](../README.md). Windows-specific notes: [README_WINDOWS.md](../README_WINDOWS.md). Linux / Orange Pi notes: [README_OPI5.md](../README_OPI5.md).

## 1. What you will have after setup

- A `.venv` with the packages in `requirements.txt`
- A private `config/.env` copied from `config/.env.example`, with `DRY_RUN=true`
- The scalper (`run_scalper.py`) and at least one dashboard
- The default desk at [http://localhost:8055](http://localhost:8055)

You do **not** need CLOB keys or a wallet to explore paper mode.

## 2. Install, step by step

### Windows

1. Install [Python 3.10+](https://www.python.org/downloads/) and tick “Add Python to PATH”.
2. Clone the repo:

   ```text
   git clone https://github.com/GH05TDR1V3R/polygrok-windows.git
   cd polygrok-windows
   copy config\.env.example config\.env
   ```

3. Open `config/.env`. Keep `DRY_RUN=true`. Leave secret fields empty. If you want copy-trading later, you will fill `WHALE_WALLETS`.
4. Run `1_INSTALAR_DEPENDENCIAS.bat`.
5. Run `4_INICIAR_TODO.bat`.
6. Your browser should open `http://localhost:8055`.
7. Stop with `5_DETENER_TODO.bat`.

### Linux or Orange Pi 5

```bash
git clone https://github.com/GH05TDR1V3R/polygrok-windows.git
cd polygrok-windows
cp config/.env.example config/.env
chmod +x *.sh
./install.sh
./start_all.sh
tail -f logs/scalper.log
# stop:
./stop_all.sh
```

This repository does not include systemd units. Use the shell scripts, or write your own. Optional `deploy_*.py` helpers can SSH to a board: fill the placeholders `(your IP)`, `(your username)`, `(your SSH password)` and `(your personal path)` first, and install `paramiko` yourself. Some of those scripts can upload `config/.env`, so treat them as privileged.

## 3. First paper-mode session

1. Start the scalper and `DASH_X_BOARD`.
2. Confirm the console says paper / DRY_RUN, not live.
3. Click through the default desk. Try another desk only after you have set a free port (Cyber Quant and Neon Desk both default to 8056).
4. Optional tools, still in paper mode: `6_VER_PNL.bat`, `7_VER_WALLET.bat` (needs a wallet address in env), `10_INICIAR_BINANCE_WHALES.bat`, `12_BACKTEST_6_MESES.bat`.

## 4. Configuration in more detail

`config/.env` has 134 named variables. You rarely need all of them.

- **Always:** `DRY_RUN=true` until you are sure.
- **Live only:** `WALLET_PRIVATE_KEY` / `POLYGON_PK` (your Polygon wallet private key), `POLYMARKET_API_KEY`, `POLYMARKET_API_SECRET`, `POLYMARKET_PASSPHRASE`, `WALLET_ADDRESS` / `POLYGON_WALLET`.
- **Copy-trading:** `WHALE_WALLETS` and `WHALE_TRACK_WALLETS` as comma-separated addresses.
- **LLM:** `XAI_API_KEY`, `ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY`.
- **Telegram:** `TELEGRAM_TOKEN` (your Telegram bot token), `TELEGRAM_CHAT_ID` (your Telegram chat ID).
- **Risk:** `MAX_TRADE_USDC`, `MAX_DAILY_LOSS_USDC`, drawdown and circuit-breaker settings.
- **Desks:** `DASH_X_PORT`, `DASH_CYBER_PORT`, `DASH_GROK_PORT`, `NEON_PORT`.
- **DPI:** `CIADPI_ARGS`, plus a self-installed `bin/ciadpi.exe`.

Never commit a filled env file.

## 5. Moving to live trading (optional, high risk)

1. Keep a paper-mode backup of `config/.env`.
2. Fill CLOB and wallet fields privately.
3. Re-read `agents/executor.py` and `agents/risk_manager.py`.
4. Set tight caps first.
5. Set `DRY_RUN=false`.

This spends real USDC on Polygon. You can lose money, including the whole wallet.

## 6. Troubleshooting

| Symptom | What to try |
| --- | --- |
| Missing `ciadpi.exe` | Expected; install ByeDPI yourself or use a VPN |
| Port already in use | Change the desk's env port; do not run two desks on 8056 |
| Copy-trading idle | Fill `WHALE_WALLETS` |
| Wallet script shows zeros | Set `WALLET_ADDRESS` or `POLYGON_WALLET` |
| Two scalpers | Stop with `5_DETENER_TODO.bat` / `./stop_all.sh` and delete `data/scalper.lock` if it was left behind |

## 7. Disclaimer

PolyGrok is experimental software, provided under the MIT License, as is. It is not financial advice. `DRY_RUN=true` is the default. You are responsible for keys, funds, the law in your jurisdiction, and any configuration you enable.
