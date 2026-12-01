<p align="center">
  <img src="docs/images/banner.jpg" alt="PolyGrok banner" width="100%">
</p>

<p align="center">
  <img src="docs/images/logo.png" alt="PolyGrok logo" width="160">
</p>

# PolyGrok Windows

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![Default: DRY_RUN](https://img.shields.io/badge/default-DRY__RUN%3Dtrue-brightgreen.svg)](#safety)

A multi-agent trading system for [Polymarket](https://polymarket.com), written in Python. It was originally built to run 24/7 on an Orange Pi 5 and later ported to Windows. The same tree still includes Linux helper scripts.

**Paper mode is the default** (`DRY_RUN=true`). A longer walkthrough is in the [User Guide](docs/USER_GUIDE.md). Architecture notes are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Platform notes: [README_WINDOWS.md](README_WINDOWS.md), [README_OPI5.md](README_OPI5.md).

## Table of contents

- [Overview](#overview)
- [Features](#features)
- [Screenshots](#screenshots)
- [Architecture](#architecture)
- [How it works](#how-it-works)
- [Agents and strategies](#agents-and-strategies)
- [Project structure](#project-structure)
- [Requirements](#requirements)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage](#usage)
- [Dashboard](#dashboard)
- [Safety](#safety)
- [Troubleshooting](#troubleshooting)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [License](#license)
- [Disclaimer](#disclaimer)

## Overview

Strategy agents emit signals; a risk layer, a late-entry model, a skeptic filter and an optional Grok/Claude check decide what is allowed through; a single executor places simulated or real orders. State lives in a local SQLite database under `data/`. Optional Dash dashboards and Telegram alerts let you watch and pause the system.

This software is for research and education. It is **not financial advice**. Trading prediction markets can lose money, including your entire bankroll. Start in paper mode and only switch to live trading if you understand the code, the fees, and the risk controls.

## Features

- Multiple Polymarket strategies, each toggled with an `ENABLE_*` flag.
- Risk manager, late-entry model, skeptic filter, optional LLM verification.
- One executor for paper fills or live CLOB orders.
- Dash dashboards on ports 8055–8058, plus optional Telegram control.
- Windows `.bat` launchers (install, start, stop, PnL, wallet, DPI test, Binance whales, backtest) and Linux `install.sh` / `start_all.sh` / `stop_all.sh`.
- Optional local SOCKS5 DPI helper. **ByeDPI is not shipped** — install it yourself if you need it.
- Copy-trading stays inert until you fill `WHALE_WALLETS`.

## Screenshots

<p align="center">
  <img src="docs/images/logo.png" alt="PolyGrok hexagonal emblem" width="200">
</p>

The live UIs are Dash apps that you start locally (default [http://localhost:8055](http://localhost:8055)). This repository does not ship screenshots of running sessions, so that no wallet, balance or personal path can leak. After `4_INICIAR_TODO.bat` (or `./start_all.sh`) open the dashboard in your browser to see the desks live.

## Architecture

![How PolyGrok works](docs/images/architecture.png)

```mermaid
flowchart TB
  subgraph sources [Market data]
    Gamma[Polymarket Gamma + CLOB REST]
    WS[CLOB / Chainlink RTDS websockets]
    Binance[Binance spot / futures / klines]
    News[News and RSS]
    Weather[Open-Meteo]
    Chain[Etherscan and Polygon RPCs]
  end

  subgraph strategies [Strategy agents]
    Sniper[Resolution sniper]
    Crypto[Crypto 5m + Kronos]
    Whale[Whale copy / smart spy]
    NewsEdge[News edge]
    Micro[Micro-arb + pairing]
    WeatherS[Weather sniper]
    LeadLag[Lead-lag arb]
    LP[LP house maker]
  end

  subgraph filters [Risk and validation]
    Risk[risk_manager]
    Late[late_entry_model]
    Skeptic[skeptic_filter]
    LLM[Optional Grok / Claude / Megabrain]
    Meta[meta_supervisor]
  end

  Exec[executor — paper or live CLOB]
  DB[(SQLite in data/)]
  UI[Dash dashboards + Telegram]

  sources --> strategies --> filters --> Exec
  Exec --> DB --> UI
  Meta --> strategies
```

The main loop is [`run_scalper.py`](run_scalper.py). A vector diagram is also in [docs/architecture.svg](docs/architecture.svg).

## How it works

![DRY_RUN vs live safety](docs/images/safety.png)

```mermaid
flowchart LR
  A[Strategy signal] --> B[risk_manager<br/>tiers, daily loss,<br/>drawdown, sizing]
  B --> C[late_entry_model<br/>probability and edge gates]
  C --> D[skeptic_filter<br/>veto low-quality setups]
  D --> E{Optional LLM<br/>Grok / Claude}
  E -->|approve or skip| F[executor]
  F -->|DRY_RUN=true| G[Simulated fill<br/>no on-chain order]
  F -->|DRY_RUN=false| H[Live CLOB order]
  H --> I[redeemer / rebalancer / sell logger]
  G --> I
```

`meta_supervisor` can pause or re-enable individual `ENABLE_*` strategies at runtime. `toroidal_router` and `megabrain` are optional multi-lane / fast-slow routers. Telegram can send alerts and accept start, pause and status commands if you set a bot token.

## Agents and strategies

Each strategy is toggled with an environment flag. If you omit the flag, the code default applies (most are on; crypto 5m is off unless you enable it).

| Flag | Module | Role |
| --- | --- | --- |
| `ENABLE_RESOLUTION_SNIPER` | `agents/resolution_sniper.py` | Late-resolved markets that still trade at a discount, with optional Claude + Grok checks |
| `ENABLE_CRYPTO5M` | `agents/crypto_trader.py`, `quant_scalper.py`, `crypto_signals.py` | BTC/ETH/SOL style 5m/15m scalping |
| `ENABLE_KRONOS_AI` | `agents/kronos_predictor.py`, `kronos_model/` | Candle-forecast model used by the crypto path and Cyber Quant |
| `ENABLE_WHALE_COPY` | `agents/whale_monitor.py` | Copy-trades wallets you list. **Fill `WHALE_WALLETS`** |
| `ENABLE_SMART_SPY` | `agents/smart_wallet_spy.py` | Watches smart-wallet flow |
| `ENABLE_NEWS_EDGE` | `agents/news_crawler.py`, `ai_trader.py` | News and mispricing scanner |
| `ENABLE_MICRO_ARB` | `agents/micro_arbitrage.py`, `pairing_merge.py` | YES+NO prices that sum to less than 1 |
| `ENABLE_WEATHER_SNIPER` | `agents/weather_sniper.py` | Temperature markets versus Open-Meteo |
| `ENABLE_LEAD_LAG_ARB` | `agents/lead_lag_arb.py` | Lag between Binance and Polymarket |
| `ENABLE_LP_HOUSE` | `agents/lp_house_maker.py`, `dynamic_spread.py` | Avellaneda–Stoikov style quoting |
| `ENABLE_WHALE_TRACKING` | `agents/whale_monitor.py` | Tracking without necessarily copying |

`agents/executor.py` is the only module that submits CLOB orders.

## Project structure

```text
polygrok-windows/
  run_scalper.py              Main trading loop
  logo.png                    Project emblem
  DASH_*.py                   Alternative live dashboards
  1_…12_*.bat                 Windows install / start / stop / tools
  install.sh, start_*.sh, stop_all.sh
  config/.env.example
  agents/                     Strategy, risk, execution
  docs/                       Manual, architecture, infographics
  bin/                        Optional. Place ByeDPI's ciadpi.exe here yourself
```

Runtime folders `data/`, `logs/`, `reports/` and `.venv/` are git-ignored.

## Requirements

- Python **3.10+**
- See [`requirements.txt`](requirements.txt): `polymarket-client`, Dash, pandas, websockets, httpx/socks, and so on.

## Installation

### Windows

```text
git clone https://github.com/GH05TDR1V3R/polygrok-windows.git
cd polygrok-windows
copy config\.env.example config\.env
```

Edit `config/.env`. Leave `DRY_RUN=true`. Then run `1_INSTALAR_DEPENDENCIAS.bat`.

### Linux / Orange Pi 5

```bash
git clone https://github.com/GH05TDR1V3R/polygrok-windows.git
cd polygrok-windows
cp config/.env.example config/.env
chmod +x *.sh
./install.sh
```

This repository does **not** ship systemd unit files. Use `start_all.sh` or write your own units. See [README_OPI5.md](README_OPI5.md).

## Configuration

All secrets go in `config/.env`. See [`config/.env.example`](config/.env.example) for the full list (134 variables). Typical groups:

- Polymarket CLOB key, secret and passphrase, plus a Polygon private key and wallet addresses.
- `DRY_RUN` and risk caps (`MAX_TRADE_USDC`, `MAX_DAILY_LOSS_USDC`, drawdown and circuit-breaker settings).
- Optional xAI, Anthropic and DeepSeek keys for LLM checks.
- Optional Telegram token and chat id.
- Optional exchange, Etherscan, NewsAPI and Alpha Vantage keys.
- Optional HTTP/SOCKS proxy URLs and dashboard ports.

For whale copy-trading, fill `WHALE_WALLETS` (and usually `WHALE_TRACK_WALLETS`). The shipped defaults are empty on purpose.

Never commit a real `.env`.

## Usage

### Quick start (Windows)

1. Copy `config/.env.example` to `config/.env` and keep `DRY_RUN=true`.
2. Run `1_INSTALAR_DEPENDENCIAS.bat`.
3. Run `4_INICIAR_TODO.bat` (scalper + dashboard).
4. Open [http://localhost:8055](http://localhost:8055).
5. Stop with `5_DETENER_TODO.bat`.

### Quick start (Linux)

```bash
./install.sh
./start_all.sh
# logs: tail -f logs/scalper.log   and   tail -f logs/dashboard.log
./stop_all.sh
```

### Command reference

| Script | What it does |
| --- | --- |
| `1_INSTALAR_DEPENDENCIAS.bat` | Creates `.venv` and installs `requirements.txt` |
| `2_INICIAR_BOT_SCALPER.bat` | Starts `run_scalper.py` in a console window |
| `3_INICIAR_DASHBOARD.bat` | Starts `DASH_X_BOARD.py` on port 8055 and opens the browser |
| `4_INICIAR_TODO.bat` | Recommended. Starts the scalper and the dashboard together |
| `5_DETENER_TODO.bat` | Stops the bot, dashboards, Binance watcher and a local `ciadpi` helper |
| `6_VER_PNL.bat` | Prints historical PnL from the local database |
| `7_VER_WALLET.bat` | Prints the configured wallet's USDC and POL/MATIC balances |
| `8_INICIAR_NEON_DESK.bat` | Starts `DASH_NEON_DESK.py` (port 8056 by default) |
| `9_TEST_DPI.bat` | Tests ByeDPI argument combinations (requires `bin/ciadpi.exe`) |
| `10_INICIAR_BINANCE_WHALES.bat` | Starts the Binance whale watcher |
| `11_INFORME_BINANCE_WHALES.bat` | Prints a Binance whale report |
| `12_BACKTEST_6_MESES.bat` | Runs the six-month Binance backtest |
| `./install.sh` | Linux / ARM64 virtualenv and dependencies |
| `./start_all.sh` / `./start_bot.sh` / `./start_dashboard.sh` | Background or foreground start |
| `./stop_all.sh` | Stops the Linux processes and removes the lock file |

### DPI bypass (optional)

Some Spanish ISPs interfere with `data-api.polymarket.com`. The bot will use a local SOCKS5 proxy at `127.0.0.1:1080` if one is already running, and it will try to launch `bin/ciadpi.exe` (Windows) or `bin/ciadpi` (Linux) if that file exists.

**This repository does not include the ByeDPI binary.** If you need the helper, install [ByeDPI](https://github.com/hufrea/byedpi) yourself, place `ciadpi.exe` in `bin/`, and optionally set `CIADPI_ARGS`. A VPN is a valid alternative.

## Dashboard

The default desk is `DASH_X_BOARD.py` on port **8055** (`DASH_X_PORT`). Other desks:

| Script | Default port | Env override |
| --- | ---: | --- |
| `DASH_X_BOARD.py` | 8055 | `DASH_X_PORT` |
| `DASH_CYBER_QUANT.py` | 8056 | `DASH_CYBER_PORT` |
| `DASH_NEON_DESK.py` | 8056 | `NEON_PORT` |
| `DASH_GROK_DESK.py` | 8057 | `DASH_GROK_PORT` |
| `DASH_TOROIDAL_KRAKEN.py` | 8058 | (hard-coded) |

Cyber Quant and Neon Desk share 8056 unless you change a port. Dashboards bind `0.0.0.0`; open them as `http://localhost:<port>` on the same machine, or `http://(your IP):<port>` from another device on your network. Do not expose them on the public internet without protection.

## Safety

- `DRY_RUN` defaults to `true` in both the code and the example env file. In paper mode the executor simulates fills and does not place on-chain CLOB orders.
- Live mode is `DRY_RUN=false`. That spends real USDC on Polygon. Double-check the wallet, the CLOB credentials, position limits and daily-loss caps first.
- A process lock under `data/` tries to prevent two scalpers from running at once.

## Troubleshooting

**`ciadpi.exe` is missing.** That is expected. ByeDPI is not shipped. Install it yourself into `bin/`, or use a VPN, or skip the DPI test.

**Port 8056 already in use.** Cyber Quant and Neon Desk both default to 8056. Change `DASH_CYBER_PORT` or `NEON_PORT`, or run only one of them.

**Copy-trading does nothing.** Fill `WHALE_WALLETS`. The shipped defaults are empty.

**Wallet helper shows a zero address.** Set `WALLET_ADDRESS` or `POLYGON_WALLET` in `config/.env`.

**Dashboard from another device.** Use `http://(your IP):8055` on the same network. Do not forward the port to the internet.

**I want live trading.** Fill CLOB and wallet secrets in a private `config/.env`, review risk caps, then set `DRY_RUN=false`. You can lose money.

## Roadmap

Possible next steps, not promises: a first-run wizard for `config/.env`, fewer overlapping dashboard ports, and an official systemd unit if people want one. Issues and pull requests are welcome.

## Contributing

Please do not commit `config/.env`, keys, wallets, `data/`, `logs/` or `bin/*.exe`. Keep `DRY_RUN=true` as the default. Mention in the PR if you changed a strategy default.

## License

MIT. See [LICENSE](LICENSE). Copyright (c) 2026 GH05TDR1V3R.

## Disclaimer

PolyGrok is experimental software provided under the MIT License, **as is**, without warranty of any kind. It can have bugs, miss markets, mis-handle fees or slips, or place orders you did not intend if you run it live.

This is not financial, investment or trading advice. You are solely responsible for any funds you connect, for complying with the law in your jurisdiction, and for any profits or losses. Do not use money you cannot afford to lose.
