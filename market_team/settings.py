import os
from pathlib import Path


DATABASE_PATH = Path(os.environ.get("MARKET_TEAM_DB", "data/market_team.sqlite3"))
INITIAL_CASH_USD = float(os.environ.get("PAPER_INITIAL_CASH_USD", "1000"))
MIN_LIQUIDITY_USD = float(os.environ.get("MIN_LIQUIDITY_USD", "5000"))
MIN_VOLUME_LIQUIDITY_RATIO = float(
    os.environ.get("MIN_VOLUME_LIQUIDITY_RATIO", "0.05")
)
MAX_POSITION_EQUITY_PCT = float(os.environ.get("MAX_POSITION_EQUITY_PCT", "0.02"))
MAX_OPEN_POSITIONS = int(os.environ.get("MAX_OPEN_POSITIONS", "5"))
MAX_DAILY_DRAWDOWN_PCT = float(
    os.environ.get("MAX_DAILY_DRAWDOWN_PCT", "0.05")
)
STOP_LOSS_PCT = float(os.environ.get("STOP_LOSS_PCT", "0.10"))
PAPER_FEE_PCT = float(os.environ.get("PAPER_FEE_PCT", "0.01"))
PAPER_SLIPPAGE_PCT = float(os.environ.get("PAPER_SLIPPAGE_PCT", "0.02"))
DEX_API = "https://api.dexscreener.com"

if INITIAL_CASH_USD <= 0:
    raise ValueError("PAPER_INITIAL_CASH_USD must be positive.")
if MIN_LIQUIDITY_USD < 0 or MIN_VOLUME_LIQUIDITY_RATIO < 0:
    raise ValueError("Liquidity and volume thresholds cannot be negative.")
if not 0 < MAX_POSITION_EQUITY_PCT <= 1:
    raise ValueError("MAX_POSITION_EQUITY_PCT must be in (0, 1].")
if MAX_OPEN_POSITIONS < 1:
    raise ValueError("MAX_OPEN_POSITIONS must be at least 1.")
if not 0 < MAX_DAILY_DRAWDOWN_PCT <= 1:
    raise ValueError("MAX_DAILY_DRAWDOWN_PCT must be in (0, 1].")
if not 0 < STOP_LOSS_PCT < 1:
    raise ValueError("STOP_LOSS_PCT must be in (0, 1).")
if not 0 <= PAPER_FEE_PCT < 1 or not 0 <= PAPER_SLIPPAGE_PCT < 1:
    raise ValueError("Paper fee and slippage must be in [0, 1).")
