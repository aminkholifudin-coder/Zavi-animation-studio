# Solana Market Team (paper-only)

Each role is a separate Python process. Processes poll periodically by default and share a local SQLite
database (`data/market_team.sqlite3` by default); set `MARKET_TEAM_DB` to change it.
There are no wallet integrations, private keys, or live orders.

Start each role in a separate terminal or under a process manager. The scanner polls every
60 seconds, the analysis/execution roles every 10 seconds, and the report every 24 hours.
Use `--once` for a single pass or `--interval SECONDS` to change a role's polling rate:

```bash
python -m market_team.market_scanner
python -m market_team.chart_analyzer
python -m market_team.signal_engine
python -m market_team.risk_manager
python -m market_team.paper_trading
python -m market_team.daily_report
```

For example, `python -m market_team.market_scanner --once` runs one scan and exits.
Keep the first five processes running together; SQLite lets later agents process snapshots
as they arrive. A process exits visibly if its API or database operation fails; use a
process manager restart policy for recovery.

The scanner reads DEX Screener's latest token profiles and pair data. It only finds
tokens represented in that feed and identifiable as Pump.fun from their profile, so it
does not guarantee discovery of every new launch. The chart analyzer uses DEX Screener
1-hour/6-hour price changes and snapshots collected by repeated scans; sampled trends
and volatility need historical snapshots to become meaningful.

BUY/SELL/HOLD are deterministic paper signals, not investment advice. The risk manager
limits paper position size, concurrent positions, daily drawdown, and stop loss. Paper
orders include configurable fees and slippage.

Optional environment settings:

| Variable | Default |
| --- | ---: |
| `PAPER_INITIAL_CASH_USD` | `1000` |
| `MIN_LIQUIDITY_USD` | `5000` |
| `MIN_VOLUME_LIQUIDITY_RATIO` | `0.05` |
| `MAX_POSITION_EQUITY_PCT` | `0.02` |
| `MAX_OPEN_POSITIONS` | `5` |
| `MAX_DAILY_DRAWDOWN_PCT` | `0.05` |
| `STOP_LOSS_PCT` | `0.10` |
| `PAPER_FEE_PCT` | `0.01` |
| `PAPER_SLIPPAGE_PCT` | `0.02` |
