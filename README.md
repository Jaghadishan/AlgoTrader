# SpringPad Algo Trader

Single-user, local-only web app for NSE cash-equity strategy research, backtesting and **paper** trading, using
FYERS market data only. **There is no live order placement** — no route, task, control or flag; startup fails if
`LIVE_ORDERS_ENABLED=true`.

Status: early scaffolding. The UI, data import and strategies are not built yet.

## Quick start
```
python tasks.py setup --dev      # creates .venv and installs pinned dependencies (omit --dev to skip dev tools)
python tasks.py run              # starts the app on http://127.0.0.1:8000
python tasks.py check            # lint, types, tests, import contracts, secret scan, pip-audit
```
A SYNTHETIC demo CSV is in `sample_data/` (symbol `SYNTH`, timeframe `5m`, timezone `Asia/Kolkata`).

Python 3.11+ is required. No credentials are ever put in files; FYERS credentials (once FYERS support is added) are entered in
the app and kept in the OS keychain. User data lives in the per-user app-data directory, not in this repository.
