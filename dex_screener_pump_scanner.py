import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen


DEX_API = "https://api.dexscreener.com"


def get_json(path):
    request = Request(
        f"{DEX_API}{path}",
        headers={"Accept": "application/json", "User-Agent": "SKYDIVE-Solana-Scanner/1.1"},
    )
    with urlopen(request, timeout=20) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return payload


def pump_profiles():
    profiles = get_json("/token-profiles/latest/v1")
    if not isinstance(profiles, list):
        raise ValueError("Unexpected token-profiles response: expected a JSON list")
    return [
        item for item in profiles
        if isinstance(item, dict)
        and item.get("chainId") == "solana"
        and (
            "pump.fun" in str(item.get("url", "")).lower()
            or "pumpfun" in str(item.get("description", "")).lower()
        )
    ]


def pair_details(token_addresses):
    if not token_addresses:
        return []
    address_query = ",".join(token_addresses[:30])
    payload = get_json(f"/tokens/{quote(address_query, safe=',')}")
    pairs = payload.get("pairs", []) if isinstance(payload, dict) else []
    if pairs is None:
        return []
    if not isinstance(pairs, list):
        raise ValueError("Unexpected token lookup response: pairs is not a list")
    return pairs


def analyze(pairs, min_liquidity, min_volume, min_mcap, max_mcap):
    candidates = []
    seen = set()

    for pair in pairs:
        if not isinstance(pair, dict):
            continue
        base = pair.get("baseToken") or {}
        quote_token = pair.get("quoteToken") or {}
        liquidity = (pair.get("liquidity") or {}).get("usd") or 0
        volume_24h = (pair.get("volume") or {}).get("h24") or 0
        market_cap = pair.get("marketCap") or pair.get("fdv") or 0
        pair_address = pair.get("pairAddress")

        if (
            pair.get("chainId") != "solana"
            or str(quote_token.get("symbol", "")).upper() != "SOL"
            or not pair_address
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
        candidates.append({
            "name": base.get("name") or "Unknown",
            "symbol": base.get("symbol") or "?",
            "address": base.get("address"),
            "market_cap": market_cap,
            "liquidity": liquidity,
            "volume_24h": volume_24h,
            "change_6h": change,
            "score": score,
            "url": pair.get("url"),
        })

    return sorted(candidates, key=lambda item: item["score"], reverse=True)


def make_report(args):
    report = {
        "scanner": "SKYDIVE Solana Pump.fun Scanner",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "READ_ONLY",
        "status": "STARTED",
        "filters": {
            "min_liquidity_usd": args.min_liquidity,
            "min_volume_24h_usd": args.min_volume,
            "min_market_cap_usd": args.min_mcap,
            "max_market_cap_usd": args.max_mcap,
            "limit": args.limit,
        },
        "profiles_matched": 0,
        "token_addresses_queried": 0,
        "pairs_received": 0,
        "candidate_count": 0,
        "candidates": [],
        "message": "",
    }
    try:
        profiles = pump_profiles()
        addresses = list(dict.fromkeys(
            item["tokenAddress"] for item in profiles
            if item.get("tokenAddress")
        ))
        pairs = pair_details(addresses)
        candidates = analyze(
            pairs, args.min_liquidity, args.min_volume, args.min_mcap, args.max_mcap
        )
        report.update({
            "status": "OK" if candidates else "NO_CANDIDATES",
            "profiles_matched": len(profiles),
            "token_addresses_queried": len(addresses[:30]),
            "pairs_received": len(pairs),
            "candidate_count": min(len(candidates), args.limit),
            "candidates": candidates[:args.limit],
            "message": (
                "Candidates passed all configured filters."
                if candidates else
                "API calls succeeded, but no pairs passed the configured filters."
            ),
        })
    except Exception as error:
        report.update({
            "status": "API_ERROR",
            "message": f"{type(error).__name__}: {error}",
        })
    return report


def render_report(report):
    lines = [
        report["scanner"],
        f"Generated (UTC): {report['generated_at_utc']}",
        f"Mode: {report['mode']}",
        f"Status: {report['status']}",
        f"Message: {report['message']}",
        "",
        "SCAN COUNTS",
        f"Pump.fun profiles matched: {report['profiles_matched']}",
        f"Token addresses queried: {report['token_addresses_queried']}",
        f"Pairs received: {report['pairs_received']}",
        f"Candidates: {report['candidate_count']}",
        "",
        "FILTERS (USD)",
        f"Minimum liquidity: {report['filters']['min_liquidity_usd']:,.0f}",
        f"Minimum 24h volume: {report['filters']['min_volume_24h_usd']:,.0f}",
        f"Market cap range: {report['filters']['min_market_cap_usd']:,.0f} - {report['filters']['max_market_cap_usd']:,.0f}",
        "",
    ]
    if report["candidates"]:
        lines.append("TOP CANDIDATES")
        for index, item in enumerate(report["candidates"], 1):
            lines.extend([
                f"{index}. {item['name']} ({item['symbol']}) | score {item['score']}",
                f"   MC ${item['market_cap']:,.0f} | LIQ ${item['liquidity']:,.0f} | VOL24 ${item['volume_24h']:,.0f} | 6H {item['change_6h']:+.1f}%",
                f"   Pair: {item['url'] or 'not available'}",
                f"   Token: {item['address'] or 'not available'}",
            ])
    else:
        lines.append("No candidate rows to display.")
    lines.extend([
        "",
        "IMPORTANT: This is market screening data, not a buy/sell recommendation.",
        "The scanner is read-only and does not execute trades or predict returns.",
    ])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(
        description="Read-only Solana/Pump.fun scanner using the public DEX Screener API."
    )
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--min-liquidity", type=float, default=5_000)
    parser.add_argument("--min-volume", type=float, default=1_000)
    parser.add_argument("--min-mcap", type=float, default=10_000)
    parser.add_argument("--max-mcap", type=float, default=500_000)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--once", action="store_true", help="Run one scan and exit.")
    parser.add_argument("--output", help="Write the latest text report to this path.")
    args = parser.parse_args()

    while True:
        report = make_report(args)
        text_report = render_report(report)
        print(text_report, end="", flush=True)
        if args.output:
            Path(args.output).write_text(text_report, encoding="utf-8")
        if args.once:
            return 0
        time.sleep(max(args.interval, 1))


if __name__ == "__main__":
    raise SystemExit(main())
