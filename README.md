# PolyGrok Windows

A multi-agent trading system for [Polymarket](https://polymarket.com), written in Python. It was originally built to run 24/7 on an Orange Pi 5 and later ported to Windows. The same tree still includes Linux helper scripts, so you can run it on a PC or on a small ARM64 board.

The bot can operate in **paper mode** (`DRY_RUN=true`, the default) or **live** on the Polymarket CLOB. Strategy agents emit signals; a risk layer, a late-entry model, a skeptic filter and an optional Grok/Claude check decide what is allowed through; a single executor places simulated or real orders. State lives in a local SQLite database under `data/`. Optional Dash dashboards and Telegram alerts let you watch and pause the system.

This software is for research and education. It is **not financial advice**. Trading prediction markets can lose money, including your entire bankroll. Start in paper mode and only switch to live trading if you understand the code, the fees, and the risk controls.

## Architecture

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

The main loop is [`run_scalper.py`](run_scalper.py). On each short cycle it asks the enabled strategy modules for signals, then routes anything that looks tradable through the filters and the executor.

### How a signal becomes an order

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
| `ENABLE_RESOLUTION_SNIPER` | `agents/resolution_sniper.py` | Looks for markets that have already resolved in the real world but still trade at a discount, with optional Claude + Grok checks. |
| `ENABLE_CRYPTO5M` | `agents/crypto_trader.py`, `quant_scalper.py`, `crypto_signals.py` | BTC/ETH/SOL style 5m/15m scalping (EMA/RSI/MACD and related signals). |
| `ENABLE_KRONOS_AI` | `agents/kronos_predictor.py`, `kronos_model/` | Candle-forecast model used by the crypto path and the Cyber Quant dashboard. Default is on, but it only matters when crypto trading is enabled. |
| `ENABLE_WHALE_COPY` | `agents/whale_monitor.py` | Copy-trades wallets you list. **You must fill `WHALE_WALLETS`** (and usually `WHALE_TRACK_WALLETS`); the shipped defaults are empty. |
| `ENABLE_SMART_SPY` | `agents/smart_wallet_spy.py` | Watches smart-wallet flow and can assist copy-trading. |
| `ENABLE_NEWS_EDGE` | `agents/news_crawler.py`, `ai_trader.py` | News and mispricing scanner. |
| `ENABLE_MICRO_ARB` | `agents/micro_arbitrage.py`, `pairing_merge.py` | Looks for YES+NO prices that sum to less than 1, then merge/redeem. |
| `ENABLE_WEATHER_SNIPER` | `agents/weather_sniper.py` | Temperature markets versus Open-Meteo. |
| `ENABLE_LEAD_LAG_ARB` | `agents/lead_lag_arb.py` | Trades lag between Binance and Polymarket. |
| `ENABLE_LP_HOUSE` | `agents/lp_house_maker.py`, `dynamic_spread.py` | Liquidity-provider / Avellaneda–Stoikov style quoting. |
| `ENABLE_WHALE_TRACKING` | `agents/whale_monitor.py` | On-chain / activity tracking without necessarily copying. |

Supporting modules:

- `agents/executor.py` — the only place that submits CLOB orders, approvals, balances and simulated sells.
- `agents/risk_manager.py` — position tiers, daily loss, drawdown, circuit breaker and sizing.
- `agents/fees.py`, `agents/clock.py`, `agents/ws_feeds.py` — fee schedule, CLOB time sync, live book and Chainlink RTDS.
- `agents/skeptic_filter.py`, `agents/grok_agent.py`, `agents/llm_consensus.py` — quality veto and optional LLM verification.
- `agents/redeemer.py`, `agents/rebalancer.py`, `agents/portfolio_tracker.py`, `agents/sell_logger.py` — redeem, rotate capital, track the book, log exits.
- `agents/telegram_agent.py`, `agents/telegram_bot.py` — alerts and a small control bot.
- `agents/proxy_helper.py` — optional local SOCKS5 DPI helper on `127.0.0.1:1080`.

A standalone Binance large-flow paper strategy lives in `binance_whales.py`, with a six-month backtest in `backtest_binance.py`. Those are separate from the main Polymarket loop.

## Folder structure

```text
polygrok-windows/
  run_scalper.py              Main trading loop
  DASH_*.py                   Alternative live dashboards
  1_…12_*.bat                 Windows install / start / stop / tools
  install.sh, start_*.sh, stop_all.sh   Linux / Orange Pi helpers
  config/.env.example         Configuration template (copy to config/.env)
  agents/                     Strategy, risk, execution and support modules
    kronos_model/             Kronos model code
  docs/                       Architecture notes and infographic
  bin/                        Optional. Place ByeDPI's ciadpi.exe here yourself
```

Runtime folders that are git-ignored and created as needed: `data/` (SQLite and locks), `logs/`, `reports/`, `.venv/`.

## Setup and run

### 1. Configure

```text
copy config\.env.example config\.env     (Windows)
cp config/.env.example config/.env       (Linux)
```

Edit `config/.env`. Leave `DRY_RUN=true`. Fill only the keys you will actually use. For copy-trading, set `WHALE_WALLETS`.

Python 3.10+ is required. Dependencies are listed in `requirements.txt` (`polymarket-client`, Dash, pandas, websockets, httpx/socks, and so on).

### 2. Windows

| Script | What it does |
| --- | --- |
| `1_INSTALAR_DEPENDENCIAS.bat` | Creates `.venv` and installs `requirements.txt`. |
| `2_INICIAR_BOT_SCALPER.bat` | Starts `run_scalper.py` in a console window. |
| `3_INICIAR_DASHBOARD.bat` | Starts `DASH_X_BOARD.py` on port 8055 and opens the browser. |
| `4_INICIAR_TODO.bat` | Recommended. Starts the scalper and the dashboard together. |
| `5_DETENER_TODO.bat` | Stops the bot, dashboards, Binance watcher and a local `ciadpi` helper, and clears the lock file. |
| `6_VER_PNL.bat` | Prints historical PnL from the local database. |
| `7_VER_WALLET.bat` | Prints the configured wallet's USDC and POL/MATIC balances. |
| `8_INICIAR_NEON_DESK.bat` | Starts `DASH_NEON_DESK.py` (port 8056 by default). |
| `9_TEST_DPI.bat` | Tests ByeDPI argument combinations against Polymarket (requires `bin/ciadpi.exe`). |
| `10_INICIAR_BINANCE_WHALES.bat` | Starts the Binance whale watcher (records only in the default script). |
| `11_INFORME_BINANCE_WHALES.bat` | Prints a Binance whale report. |
| `12_BACKTEST_6_MESES.bat` | Runs the six-month Binance backtest. |

The default dashboard is [http://localhost:8055](http://localhost:8055). Other desks: Cyber Quant `8056` (`DASH_CYBER_PORT`), Grok Desk `8057` (`DASH_GROK_PORT`), Toroidal Kraken `8058`. Neon Desk also defaults to `8056`, so do not run it at the same time as Cyber Quant unless you change a port.

Platform notes: [README_WINDOWS.md](README_WINDOWS.md).

### 3. Linux / Orange Pi 5

```bash
chmod +x *.sh
./install.sh
./start_all.sh      # scalper + DASH_X_BOARD in the background
# logs: tail -f logs/scalper.log   and   tail -f logs/dashboard.log
./stop_all.sh
```

You can also run `./start_bot.sh` and `./start_dashboard.sh` separately. This repository does **not** ship systemd unit files. For a 24/7 service, write your own units that call those scripts, or keep using `start_all.sh`. More detail: [README_OPI5.md](README_OPI5.md).

Optional `deploy_*.py` and `check_*_remote.py` helpers can SSH into a remote board. They need [paramiko](https://www.paramiko.org/) (not in `requirements.txt`) and the placeholders at the top of each file filled in. Some of them can upload `config/.env`, so treat them as privileged.

### DPI bypass (optional)

Some Spanish ISPs interfere with `data-api.polymarket.com`. The bot will use a local SOCKS5 proxy at `127.0.0.1:1080` if one is already running, and it will try to launch `bin/ciadpi.exe` (Windows) or `bin/ciadpi` (Linux) if that file exists.

**This repository does not include the ByeDPI binary.** If you need the helper, install [ByeDPI](https://github.com/hufrea/byedpi) yourself, place `ciadpi.exe` in `bin/`, and optionally set `CIADPI_ARGS`. `9_TEST_DPI.bat` can help you find working arguments. A VPN is a valid alternative.

## Configuration

All secrets go in `config/.env`. See [`config/.env.example`](config/.env.example) for the full list (134 variables). Typical groups:

- Polymarket CLOB key, secret and passphrase, plus a Polygon private key and wallet addresses.
- `DRY_RUN` and risk caps (`MAX_TRADE_USDC`, `MAX_DAILY_LOSS_USDC`, drawdown and circuit-breaker settings).
- Optional xAI, Anthropic and DeepSeek keys for LLM checks.
- Optional Telegram token and chat id.
- Optional exchange, Etherscan, NewsAPI and Alpha Vantage keys.
- Optional HTTP/SOCKS proxy URLs and dashboard ports.

Check the example file for the placeholder comments that describe what each secret field is for.

## Paper mode versus live trading

- `DRY_RUN` defaults to `true` in both the code and the example env file. In paper mode the executor simulates fills and does not place on-chain CLOB orders.
- Live mode is `DRY_RUN=false`. That spends real USDC on Polygon. Double-check the wallet, the CLOB credentials, position limits and daily-loss caps first.
- A process lock under `data/` tries to prevent two scalpers from running at once.

## Disclaimer

PolyGrok is experimental software provided under the MIT License, **as is**, without warranty of any kind. It can have bugs, miss markets, mis-handle fees or slips, or place orders you did not intend if you run it live.

This is not financial, investment or trading advice. You are solely responsible for any funds you connect, for complying with the law in your jurisdiction, and for any profits or losses. Do not use money you cannot afford to lose.

## License

[MIT](LICENSE) © 2026 GH05TDR1V3R.

A longer architecture write-up and an infographic are in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and [`docs/architecture.svg`](docs/architecture.svg).
