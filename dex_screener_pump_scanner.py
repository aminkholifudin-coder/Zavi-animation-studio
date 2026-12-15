import argparse
import json
import time
from urllib.parse import quote
from urllib.request import Request, urlopen


DEX_API = "https://api.dexscreener.com"


def get_json(path):
    request = Request(
        f"{DEX_API}{path}",
        headers={"Accept": "application/json", "User-Agent": "PumpFun-DexScanner/1.0"},
    )
    with urlopen(request, timeout=20) as response:
        return json.loads(response.read())


def pump_profiles():
    profiles = get_json("/token-profiles/latest/v1")
    return [
        item
        for item in profiles
        if item.get("chainId") == "solana"
        and (
            "pump.fun" in str(item.get("url", ""))
            or "pumpfun" in str(item.get("description", "")).lower()
        )
    ]


def pair_details(token_addresses):
    if not token_addresses:
        return []
    address_query = ",".join(token_addresses[:30])
    return get_json(f"/tokens/{quote(address_query, safe=',')}")["pairs"]


def analyze(pairs, min_liquidity, min_volume, min_mcap, max_mcap):
    candidates = []
    seen = set()

    for pair in pairs:
        base = pair.get("baseToken") or {}
        quote = pair.get("quoteToken") or {}
        liquidity = (pair.get("liquidity") or {}).get("usd") or 0
        volume_24h = (pair.get("volume") or {}).get("h24") or 0
        market_cap = pair.get("marketCap") or pair.get("fdv") or 0
        pair_address = pair.get("pairAddress")

        if (
            pair.get("chainId") != "solana"
            or quote.get("symbol") != "SOL"
            or pair_address in seen
            or liquidity < min_liquidity
            or volume_24h < min_volume
            or market_cap < min_mcap
            or market_cap > max_mcap
        ):
            continue

        seen.add(pair_address)
        change = (pair.get("priceChange") or {}).get("h6") or 0
        volume_score = min(volume_24h / max(liquidity, 1), 5)
        liquidity_score = min(liquidity / 10_000, 5)
        growth_score = max(min(change / 10, 5), -5)
        risk_score = 0
        if liquidity < 10_000:
            risk_score += 2
        if volume_24h < liquidity:
            risk_score += 1
        if market_cap > 500_000:
            risk_score += 1

        score = round(growth_score + volume_score + liquidity_score - risk_score, 2)
        candidates.append(
            {
                "name": base.get("name") or "Unknown",
                "symbol": base.get("symbol") or "?",
                "address": base.get("address"),
                "market_cap": market_cap,
                "liquidity": liquidity,
                "volume_24h": volume_24h,
                "change_6h": change,
                "score": score,
                "url": pair.get("url"),
            }
        )

    return sorted(candidates, key=lambda item: item["score"], reverse=True)


def print_candidates(candidates, limit):
    if not candidates:
        print("Tidak ada kandidat yang memenuhi filter.")
        return
    print("\nKandidat momentum terbaru:")
    for index, item in enumerate(candidates[:limit], start=1):
        print(
            f"{index}. {item['name']} ({item['symbol']}) "
            f"| score {item['score']} "
            f"| MC ${item['market_cap']:,.0f} "
            f"| LIQ ${item['liquidity']:,.0f} "
            f"| VOL24 ${item['volume_24h']:,.0f} "
            f"| 6H {item['change_6h']:+.1f}%"
        )
        print(f"   {item['url']}")
        print(f"   {item['address']}")


def main():
    parser = argparse.ArgumentParser(
        description="Pantau kandidat baru Pump.fun melalui API publik DEX Screener."
    )
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--min-liquidity", type=float, default=5_000)
    parser.add_argument("--min-volume", type=float, default=1_000)
    parser.add_argument("--min-mcap", type=float, default=10_000)
    parser.add_argument("--max-mcap", type=float, default=500_000)
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()

    while True:
        try:
            profiles = pump_profiles()
            addresses = [item["tokenAddress"] for item in profiles if item.get("tokenAddress")]
            pairs = pair_details(addresses)
            candidates = analyze(
                pairs,
                args.min_liquidity,
                args.min_volume,
                args.min_mcap,
                args.max_mcap,
            )
            print(time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()))
            print_candidates(candidates, args.limit)
        except Exception as error:
            print(f"API error: {error}")

        time.sleep(args.interval)


if __name__ == "__main__":
    main()
