import argparse

from .runner import run_periodically
from .settings import MIN_LIQUIDITY_USD, MIN_VOLUME_LIQUIDITY_RATIO
from .storage import insert_signal, latest_features_without_signals, session


def decide(feature):
    momentum_1h = feature["momentum_1h_pct"]
    momentum_6h = feature["momentum_6h_pct"]
    liquidity = feature["liquidity_usd"]
    volume_ratio = feature["volume_liquidity_ratio"]

    if liquidity < MIN_LIQUIDITY_USD:
        action, reason = "HOLD", "Likuiditas di bawah batas minimum."
    elif momentum_1h is None or momentum_6h is None:
        action, reason = "HOLD", "Data momentum 1 jam/6 jam belum tersedia."
    elif momentum_1h <= -8 or momentum_6h <= -20:
        action, reason = "SELL", "Momentum turun melewati ambang sinyal."
    elif (
        momentum_1h > 0
        and momentum_6h > 0
        and volume_ratio >= MIN_VOLUME_LIQUIDITY_RATIO
        and (feature["sampled_1h_pct"] is None or feature["sampled_1h_pct"] > 0)
    ):
        action, reason = "BUY", "Momentum positif dan volume relatif memadai."
    else:
        action, reason = "HOLD", "Kriteria momentum belum terpenuhi."

    score = 50
    if momentum_1h is not None:
        score += momentum_1h * 1.2
    if momentum_6h is not None:
        score += momentum_6h * 0.35
    score += min(volume_ratio, 2) * 5
    score = round(max(0, min(100, score)), 2)
    return {"action": action, "score": score, "reason": reason}


def generate_signals():
    count = 0
    with session() as connection:
        features = latest_features_without_signals(connection)
        for feature in features:
            decision = decide(feature)
            insert_signal(
                connection,
                {
                    "snapshot_id": feature["snapshot_id"],
                    "mint": feature["mint"],
                    "observed_at": feature["observed_at"],
                    **decision,
                },
            )
            count += 1
    print(f"Signal Engine: dibuat {count} sinyal paper-only.")


def main():
    parser = argparse.ArgumentParser(description="Signal Engine process.")
    parser.add_argument("--interval", type=int, default=10)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    run_periodically(generate_signals, args.interval, args.once)


if __name__ == "__main__":
    main()
