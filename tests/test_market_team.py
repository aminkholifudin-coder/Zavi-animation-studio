import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from market_team import settings
from market_team.chart_analyzer import analyze as analyze_charts
from market_team.data_source import normalize_pairs
from market_team.daily_report import build_report
from market_team.market_scanner import scan
from market_team.paper_trading import execute_paper_trades
from market_team.risk_manager import manage_risk
from market_team.signal_engine import decide
from market_team.storage import (
    account,
    insert_feature,
    insert_signal,
    record_snapshot,
    session,
)


class MarketTeamTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous_database_path = settings.DATABASE_PATH
        settings.DATABASE_PATH = Path(self.temp_dir.name) / "market.sqlite3"

    def tearDown(self):
        settings.DATABASE_PATH = self.previous_database_path
        self.temp_dir.cleanup()

    def test_normalize_pairs_keeps_pump_profile_sol_pairs(self):
        profiles = [
            {"tokenAddress": "mint-a", "chainId": "solana", "url": "https://pump.fun/a"}
        ]
        pairs = [
            {
                "chainId": "solana",
                "baseToken": {"address": "mint-a", "name": "Token A", "symbol": "A"},
                "quoteToken": {"symbol": "SOL"},
                "priceUsd": "0.5",
                "liquidity": {"usd": 12000},
                "volume": {"h24": 8000},
                "marketCap": 40000,
                "priceChange": {"h1": 2, "h6": 7, "h24": 18},
                "pairAddress": "pair-a",
            },
            {
                "chainId": "solana",
                "baseToken": {"address": "mint-a", "name": "Token A", "symbol": "A"},
                "quoteToken": {"symbol": "USDC"},
                "priceUsd": "0.5",
            },
        ]

        result = normalize_pairs(profiles, pairs)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["mint"], "mint-a")
        self.assertEqual(result[0]["price_change_6h"], 7)

    def test_signal_requires_complete_positive_momentum_for_buy(self):
        feature = {
            "liquidity_usd": settings.MIN_LIQUIDITY_USD,
            "momentum_1h_pct": 3,
            "momentum_6h_pct": 6,
            "sampled_1h_pct": 1,
            "volume_liquidity_ratio": settings.MIN_VOLUME_LIQUIDITY_RATIO,
        }

        self.assertEqual(decide(feature)["action"], "BUY")
        feature["momentum_1h_pct"] = None
        self.assertEqual(decide(feature)["action"], "HOLD")

    def test_scanner_persists_and_chart_analyzer_creates_features(self):
        profile = {
            "tokenAddress": "mint-b",
            "chainId": "solana",
            "url": "https://pump.fun/b",
        }
        pair = {
            "chainId": "solana",
            "baseToken": {"address": "mint-b", "name": "Token B", "symbol": "B"},
            "quoteToken": {"symbol": "SOL"},
            "priceUsd": "2",
            "liquidity": {"usd": 15000},
            "volume": {"h24": 7500},
            "marketCap": 50000,
            "priceChange": {"h1": 1, "h6": 3},
            "pairAddress": "pair-b",
        }
        with patch(
            "market_team.market_scanner.pump_fun_profiles", return_value=[profile]
        ), patch("market_team.market_scanner.pair_details", return_value=[pair]):
            scan()
        analyze_charts()

        with session() as connection:
            row = connection.execute(
                "SELECT * FROM chart_features WHERE mint = 'mint-b'"
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["momentum_6h_pct"], 3)

    def test_risk_manager_and_paper_trader_enforce_stop_loss(self):
        now = 1_800_000_000
        token = {
            "mint": "mint-a",
            "name": "Token A",
            "symbol": "A",
            "profile_url": "https://pump.fun/a",
        }
        with session() as connection:
            snapshot_id = record_snapshot(
                connection,
                token,
                {
                    "price_usd": 1,
                    "market_cap_usd": 100000,
                    "liquidity_usd": 20000,
                    "volume_24h_usd": 10000,
                    "pair_address": "pair-a",
                },
                now,
            )
            insert_feature(
                connection,
                {
                    "snapshot_id": snapshot_id,
                    "mint": "mint-a",
                    "observed_at": now,
                    "momentum_1h_pct": 4,
                    "momentum_6h_pct": 8,
                    "volume_liquidity_ratio": 0.5,
                    "liquidity_usd": 20000,
                    "market_cap_usd": 100000,
                },
            )
            insert_signal(
                connection,
                {
                    "snapshot_id": snapshot_id,
                    "mint": "mint-a",
                    "observed_at": now,
                    "action": "BUY",
                    "score": 70,
                    "reason": "positive momentum",
                },
            )

        manage_risk(now)
        execute_paper_trades(now)

        with session() as connection:
            self.assertLess(account(connection)["cash_usd"], settings.INITIAL_CASH_USD)
            trade = connection.execute(
                "SELECT * FROM paper_trades WHERE status = 'open'"
            ).fetchone()
            self.assertIsNotNone(trade)
            stop_price = trade["entry_price_usd"] * (1 - settings.STOP_LOSS_PCT) - 0.001
            snapshot_id = record_snapshot(
                connection,
                token,
                {
                    "price_usd": stop_price,
                    "market_cap_usd": 90000,
                    "liquidity_usd": 20000,
                    "volume_24h_usd": 12000,
                    "pair_address": "pair-a",
                },
                now + 60,
            )
            insert_feature(
                connection,
                {
                    "snapshot_id": snapshot_id,
                    "mint": "mint-a",
                    "observed_at": now + 60,
                    "momentum_1h_pct": 0,
                    "momentum_6h_pct": 0,
                    "volume_liquidity_ratio": 0.6,
                    "liquidity_usd": 20000,
                    "market_cap_usd": 90000,
                },
            )
            insert_signal(
                connection,
                {
                    "snapshot_id": snapshot_id,
                    "mint": "mint-a",
                    "observed_at": now + 60,
                    "action": "HOLD",
                    "score": 50,
                    "reason": "neutral momentum",
                },
            )

        manage_risk(now + 60)
        execute_paper_trades(now + 60)

        with session() as connection:
            trade = connection.execute(
                "SELECT * FROM paper_trades WHERE status = 'closed'"
            ).fetchone()
            self.assertIsNotNone(trade)
            self.assertLess(trade["pnl_usd"], 0)
        self.assertIn("P&L terealisasi", build_report(now + 60))


if __name__ == "__main__":
    unittest.main()
