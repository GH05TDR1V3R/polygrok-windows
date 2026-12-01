# PolyGrok on Linux / Orange Pi 5

Short notes for running this tree on Armbian, Ubuntu or Debian, including Orange Pi 5 / 5B / 5 Plus (RK3588S / RK3588, ARM64). The full guide, architecture diagrams and disclaimer are in [README.md](README.md).

The project folder name in this repository is `polygrok-windows`. You can copy or clone it to any directory you like, for example `(your personal path)`.

## Install and run

Transfer the project to the board (USB drive or `scp`), then:

```bash
cd "(your personal path)"
chmod +x *.sh
./install.sh
./start_all.sh
```

`install.sh` installs system build packages, creates a native `.venv`, and installs `requirements.txt`.

`start_all.sh` starts `run_scalper.py` and `DASH_X_BOARD.py` in the background and writes logs under `logs/`. Follow them with:

```bash
tail -f logs/scalper.log
tail -f logs/dashboard.log
```

Stop both processes with `./stop_all.sh`. To run them in the foreground instead, use `./start_bot.sh` and `./start_dashboard.sh`.

The dashboard binds all interfaces on port 8055. On the same machine open `http://localhost:8055`. From another device on the same network open `http://(your IP):8055`.

## systemd units are not included

This repository does **not** ship `systemd/poly-grok.service` or a dashboard unit. For 24/7 operation you can leave `start_all.sh` running under a terminal multiplexer, or write your own systemd units that call `start_bot.sh` / `start_dashboard.sh` (or `run_scalper.py` and `DASH_X_BOARD.py` inside `.venv`).

Optional `deploy_*.py` and `check_*_remote.py` scripts can SSH from a PC to the board. Fill the placeholders (`(your IP)`, `(your username)`, `(your SSH password)`, `(your personal path)`) first. They need the `paramiko` package, which is not in `requirements.txt`. Some deploy scripts can upload `config/.env`, so they will copy secrets if you use them that way.

## Configuration reminders

- Copy `config/.env.example` to `config/.env` and keep `DRY_RUN=true` until you are ready to trade live.
- For whale copy-trading, fill `WHALE_WALLETS`. The shipped defaults are empty.
- If you need a DPI helper on Linux, install ByeDPI yourself and place `ciadpi` in `bin/`. The binary is not included.

This is not financial advice. Live trading can lose money.
