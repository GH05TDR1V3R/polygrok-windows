# PolyGrok architecture

This note describes how the code in this repository is wired together. It was written by reading the source, not by running the bot. Defaults below are what the code uses when a flag is unset; confirm them in `run_scalper.py` and the agent modules before you trade live.

## Purpose

PolyGrok is a multi-agent Polymarket trading system. The Windows build is a port of a 24/7 Orange Pi 5 tree. One process, `run_scalper.py`, owns the main loop. Strategy modules propose trades; risk, late-entry, skeptic and optional LLM layers filter them; `agents/executor.py` is the only module that talks to the Polymarket CLOB for orders. Paper mode (`DRY_RUN=true`) is the default.

## Process layout

```text
Windows:  1_INSTALAR_DEPENDENCIAS.bat  ->  .venv
          4_INICIAR_TODO.bat           ->  run_scalper.py  +  DASH_X_BOARD.py :8055
          5_DETENER_TODO.bat           ->  stops those processes and ciadpi.exe

Linux:    ./install.sh                 ->  .venv
          ./start_all.sh               ->  run_scalper.py  +  DASH_X_BOARD.py (background)
          ./stop_all.sh                ->  pkill those processes, remove data/scalper.lock
```

Dashboards are read-mostly HTTP UIs. They do not place orders themselves. Alternative desks:

| Script | Default port | Env override |
| --- | ---: | --- |
| `DASH_X_BOARD.py` | 8055 | `DASH_X_PORT` |
| `DASH_CYBER_QUANT.py` | 8056 | `DASH_CYBER_PORT` |
| `DASH_NEON_DESK.py` | 8056 | `NEON_PORT` |
| `DASH_GROK_DESK.py` | 8057 | `DASH_GROK_PORT` |
| `DASH_TOROIDAL_KRAKEN.py` | 8058 | (hard-coded) |

Cyber Quant and Neon Desk share 8056 unless you change a port. All dashboards bind `0.0.0.0` so they are reachable on the local network; open them as `http://localhost:<port>` on the same machine, or `http://(your IP):<port>` from another device.

This repository does not include `systemd/poly-grok.service` or a dashboard unit. Use the shell scripts, or write your own units.

## Configuration

Most modules call `load_dotenv("config/.env", override=True)`. Copy `config/.env.example` to `config/.env`. The root `.env.example` lists the same 134 names. Runtime state, logs, backups, wallets, keys and real `.env` files are git-ignored.

## Data in

| Source | Typical use |
| --- | --- |
| `clob.polymarket.com`, `gamma-api.polymarket.com`, `data-api.polymarket.com` | Books, markets, trades, positions, resolution |
| CLOB / RTDS websockets (`agents/ws_feeds.py`) | Live book and Chainlink prices |
| Binance spot, futures and klines | Crypto signals, lead-lag, whale watcher, backtest |
| Open-Meteo | Weather-sniper temperatures |
| RSS / news (Google News, BBC, Politico, CoinDesk, optional NewsAPI) | News-edge |
| Etherscan, public Polygon RPCs (`publicnode`, `thirdweb`, `1rpc`) | Wallet balances, optional on-chain whale flow |
| xAI, Anthropic, DeepSeek | Optional verification and consensus |
| Telegram Bot API | Alerts and pause/start/status |

If a local SOCKS5 proxy is listening on `127.0.0.1:1080`, HTTP and websocket clients can be pointed at it. The scalper will try to start `bin/ciadpi.exe` or `bin/ciadpi` when that file is present. **The binary is not shipped**; install ByeDPI yourself if you need it.

## Main loop

`run_scalper.py` approximately:

1. Optionally tees stdout to `logs/scalper.log`.
2. Tries to attach or start the DPI helper.
3. Imports agents and reads `DRY_RUN` plus the `ENABLE_*` flags (default `DRY_RUN=true`).
4. Takes a process lock under `data/`.
5. Every cycle (about one second):
   - Refreshes balances and open positions.
   - Manages exits, take-profit, stop-loss, redeem and rebalance.
   - Asks each enabled strategy for signals.
   - Pushes candidates through risk, late-entry, skeptic and optional LLM checks.
   - Hands approved orders to the executor.
6. Writes trades and heartbeats to SQLite in `data/` and optionally notifies Telegram.

`meta_supervisor.is_strategy_enabled(...)` can disable a strategy even if its env flag is on.

## Strategy defaults when flags are unset

These are the defaults in `run_scalper.py` / the agent, not recommendations.

| Flag | Default |
| --- | --- |
| `ENABLE_RESOLUTION_SNIPER` | on |
| `ENABLE_CRYPTO5M` | off |
| `ENABLE_KRONOS_AI` | on (only used if the crypto path runs) |
| `ENABLE_WHALE_COPY` | on, but inert until `WHALE_WALLETS` is filled |
| `ENABLE_SMART_SPY` | on |
| `ENABLE_NEWS_EDGE` | on |
| `ENABLE_MICRO_ARB` | on |
| `ENABLE_WEATHER_SNIPER` | on |
| `ENABLE_LEAD_LAG_ARB` | on |
| `ENABLE_LP_HOUSE` | on |
| `ENABLE_WHALE_TRACKING` | on |

Whale address tables in the code were cleared to the zero address for this public copy. You must supply your own watch list.

## Risk and execution

- `risk_manager` applies tiers, a daily-loss cap, session drawdown, a circuit breaker, and position sizing.
- `late_entry_model` gates probability, edge, ask bounds and a safety margin (`LE_*`).
- `skeptic_filter` can veto a trade that looks thin, late or low quality.
- `grok_agent` / `llm_consensus` can require an xAI or Anthropic vote, depending on `GROK_VALIDATION_ENABLED`, `LLM_VERIFIER` and related flags. Resolution sniper can be allowed to run without an LLM via `SNIPER_ALLOW_NO_LLM`.
- In `DRY_RUN=true`, the executor records a simulated fill and does not call `place_order` on the CLOB. In live mode it uses CLOB credentials and the Polygon private key from the environment.

USDC balances on Polygon are read against Circle's **native USDC** contract:

`0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359`

That address is the official native USDC token on Polygon PoS, published by Circle. It is not a user wallet. Bridged USDC.e (`0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174`) is a different token and is not hard-coded in the wallet helpers.

## Persistence and UI

- SQLite under `data/` stores trades, simulated fills and related state. The directory is git-ignored.
- `check_pnl.py`, `check_wallet.py` and `reconstruct_trades.py` are read-only helpers.
- Telegram alerts use `TELEGRAM_TOKEN` and `TELEGRAM_CHAT_ID`.
- Optional SSH helpers (`deploy_*.py`, `check_db_remote.py`, `check_status_remote.py`) are for pushing code to a remote Linux board. Fill the `(your IP)`, `(your username)`, `(your SSH password)` and `(your personal path)` placeholders before use. They depend on paramiko, which is not in `requirements.txt`. Some deploy scripts can upload `config/.env`; that copies secrets, so use them deliberately.

## What this document does not claim

The following were inferred from the source and not traced at runtime: exact paper-versus-live fill semantics in every agent; the default enablement of every nested helper; dashboard behaviour when two desks share a port; and how the DPI helper behaves when `ciadpi` is missing. Treat live trading as unsafe until you have read the executor and risk manager yourself.

See also the infographic in [architecture.svg](architecture.svg) and the setup guide in the root [README.md](../README.md).
