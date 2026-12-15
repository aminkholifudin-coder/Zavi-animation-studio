import argparse

from .data_source import normalize_pairs, pair_details, pump_fun_profiles
from .runner import run_periodically
from .storage import record_snapshot, session


def scan():
    profiles = pump_fun_profiles()
    pairs = pair_details([profile["tokenAddress"] for profile in profiles])
    candidates = normalize_pairs(profiles, pairs)
    with session() as connection:
        for candidate in candidates:
            token = {
                "mint": candidate["mint"],
                "name": candidate["name"],
                "symbol": candidate["symbol"],
                "profile_url": candidate["profile_url"],
            }
            record_snapshot(connection, token, candidate)
    print(f"Market Scanner: tersimpan {len(candidates)} snapshot token.")


def main():
    parser = argparse.ArgumentParser(description="Market Scanner process.")
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    run_periodically(scan, args.interval, args.once)


if __name__ == "__main__":
    main()
