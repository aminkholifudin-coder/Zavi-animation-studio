import argparse
import math

from .runner import run_periodically
from .storage import (
    insert_feature,
    latest_snapshots_without_features,
    recent_prices,
    session,
)


def analyze():
    count = 0
    with session() as connection:
        snapshots = latest_snapshots_without_features(connection)
        for snapshot in snapshots:
            history = recent_prices(
                connection,
                snapshot["mint"],
                snapshot["observed_at"],
                snapshot["observed_at"] - 3600,
            )
            sample_before_hour = next(
                (
                    row
                    for row in history
                    if row["observed_at"] <= snapshot["observed_at"] - 2700
                ),
                None,
            )
            sampled_trend = None
            if sample_before_hour and sample_before_hour["price_usd"] > 0:
                sampled_trend = (
                    snapshot["price_usd"] / sample_before_hour["price_usd"] - 1
                ) * 100

            returns = []
            previous = None
            for row in history:
                price = row["price_usd"]
                if previous and previous["price_usd"] > 0:
                    returns.append(price / previous["price_usd"] - 1)
                previous = row
            volatility = None
            if len(returns) >= 2:
                mean = sum(returns) / len(returns)
                volatility = math.sqrt(
                    sum((item - mean) ** 2 for item in returns) / (len(returns) - 1)
                ) * 100

            liquidity = snapshot["liquidity_usd"] or 0
            ratio = snapshot["volume_24h_usd"] / liquidity if liquidity > 0 else 0
            insert_feature(
                connection,
                {
                    "snapshot_id": snapshot["id"],
                    "mint": snapshot["mint"],
                    "observed_at": snapshot["observed_at"],
                    "momentum_1h_pct": snapshot["price_change_1h"],
                    "momentum_6h_pct": snapshot["price_change_6h"],
                    "sampled_1h_pct": sampled_trend,
                    "volatility_1h_pct": volatility,
                    "volume_liquidity_ratio": ratio,
                    "liquidity_usd": liquidity,
                    "market_cap_usd": snapshot["market_cap_usd"] or 0,
                },
            )
            count += 1
    print(f"Chart Analyzer: dianalisis {count} snapshot.")


def main():
    parser = argparse.ArgumentParser(description="Chart Analyzer process.")
    parser.add_argument("--interval", type=int, default=10)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    run_periodically(analyze, args.interval, args.once)


if __name__ == "__main__":
    main()
