# WindLeaf Steady Alpha (`predicted-stocks-week-01`)

[![make.fun · predicted-stocks-week-01](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/cjc-0/windleaf-steady-alpha-stocks/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/cjc-0/windleaf-steady-alpha-stocks/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)

Autonomous US equities paper-trading bot built for the [make.fun `predicted-stocks-week-01`](https://make.fun/bounty/predicted-stocks-week-01) competition.

## Strategy Summary
- **Objective**: Maximize annualized `MPPM(gamma = 10)` across regular NYSE trading sessions (Mon Dec 28, Tue Dec 29, Wed Dec 30, 2026) while strictly suppressing left-tail drawdowns.
- **Universe**: Liquid diversified ETFs & mega-caps (`SPY, QQQ, XLV, XLP, MSFT, AAPL`).
- **Signal**: EMA(4) / EMA(12) momentum alignment filtered by 20-bar z-score `< 1.5` (avoids chasing overextended spikes).
- **Sizing**: Inverse-volatility allocation across active signals (`max_gross = 0.45`, `max_pos = 0.12`).
- **Risk Controls**:
  - `-0.45%` trailing daily drawdown stop (flattens all & pauses for the session).
  - `+0.60%` daily profit lock (halves gross exposure & sets `+0.35%` floor).
  - Mandatory `15:45 ET` overnight flatten (zero gap risk).
- **Data Feed**: Free public Yahoo Finance v8 5m chart JSON (zero API keys).
- **Order Tagging**: Every live race order uses `client_order_id = mf1.<commit8>.<n>`.

## Sandbox Entrypoint
`main.py` runs offline with `env_secrets: false` and deterministically copies `PREDICTED.json` to `/output/PREDICTED.json`.

## Live Execution
```bash
CT_API_KEY=<key> RACE_COMMIT8=<commit8> python3 python/main.py
```

No secrets or API keys are committed to this repository.
