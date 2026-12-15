import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError


DEX_API = "https://api.dexscreener.com"
# PublicNode is a documented, no-account public Solana RPC. Keep the
# Solana Labs endpoint as a fallback because all public endpoints are rate-limited.
SOLANA_RPCS = (
    "https://solana-rpc.publicnode.com",
    "https://api.mainnet-beta.solana.com",
)


def rpc_call(method, params):
    body = json.dumps({
        "jsonrpc": "2.0",
        "id": "skydive-read-only",
        "method": method,
        "params": params,
    }).encode("utf-8")
    errors = []
    for endpoint in SOLANA_RPCS:
        for attempt in range(2):
            request = Request(
                endpoint,
                data=body,
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                    "User-Agent": "SKYDIVE-Solana-Scanner/1.3",
                },
                method="POST",
            )
            try:
                with urlopen(request, timeout=20) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                if payload.get("error"):
                    raise ValueError(f"Solana RPC {method}: {payload['error']}")
                return payload.get("result", {}).get("value")
            except HTTPError as error:
                errors.append(f"{endpoint} HTTP {error.code}")
                if attempt == 0 and (error.code == 429 or 500 <= error.code < 600):
                    try:
                        delay = min(float(error.headers.get("Retry-After", "2")), 8)
                    except (TypeError, ValueError):
                        delay = 2
                    time.sleep(max(delay, 1))
                    continue
                break
            except (URLError, TimeoutError, ValueError) as error:
                errors.append(f"{endpoint} {type(error).__name__}")
                break
    raise RuntimeError("All Solana RPC endpoints failed: " + "; ".join(errors))


def security_check(mint_address):
    """Read-only mint authority and top-holder concentration checks."""
    result = {
        "security_status": "CHECK_UNAVAILABLE",
        "mint_authority_active": None,
        "freeze_authority_active": None,
        "top10_account_pct": None,
        "top1_account_pct": None,
        "security_flags": [],
    }
    try:
        account = rpc_call(
            "getAccountInfo",
            [mint_address, {"encoding": "jsonParsed", "commitment": "confirmed"}],
        )
        if not account:
            result["security_status"] = "REVIEW_REQUIRED"
            result["security_flags"].append("MINT_ACCOUNT_NOT_FOUND")
            return result

        parsed = (((account.get("data") or {}).get("parsed") or {}).get("info") or {})
        if not parsed:
            result["security_status"] = "CHECK_UNAVAILABLE"
            result["security_flags"].append("MINT_DATA_NOT_PARSED")
            return result

        mint_authority = parsed.get("mintAuthority")
        freeze_authority = parsed.get("freezeAuthority")
        result["mint_authority_active"] = bool(mint_authority)
        result["freeze_authority_active"] = bool(freeze_authority)

        supply_info = rpc_call("getTokenSupply", [mint_address, {"commitment": "confirmed"}])
        largest = rpc_call("getTokenLargestAccounts", [mint_address, {"commitment": "confirmed"}])
        supply_raw = int((supply_info or {}).get("amount") or 0)
        largest_rows = (largest or {}).get("value") or []
        if supply_raw > 0 and largest_rows:
            amounts = [int(row.get("amount") or 0) for row in largest_rows]
            result["top10_account_pct"] = round(sum(amounts[:10]) / supply_raw * 100, 2)
            result["top1_account_pct"] = round(max(amounts) / supply_raw * 100, 2)

        if mint_authority:
            result["security_flags"].append("MINT_AUTHORITY_ACTIVE")
        if freeze_authority:
            result["security_flags"].append("FREEZE_AUTHORITY_ACTIVE")
        if result["top10_account_pct"] is None:
            result["security_flags"].append("HOLDER_CONCENTRATION_UNAVAILABLE")
        elif result["top10_account_pct"] >= 50:
            result["security_flags"].append("TOP10_HOLDERS_OVER_50_PERCENT")

        result["security_status"] = "REVIEW_REQUIRED" if result["security_flags"] else "NO_FLAGS_IN_CHECKED_FIELDS"
        return result
    except Exception as error:
        result["security_status"] = "CHECK_UNAVAILABLE"
        result["mint_authority_active"] = None
        result["freeze_authority_active"] = None
        result["top10_account_pct"] = None
        result["top1_account_pct"] = None
        result["security_flags"].append(f"RPC_CHECK_ERROR:{str(error)[:220]}")
        return result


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

    solana_profiles = [
        item for item in profiles
        if isinstance(item, dict) and item.get("chainId") == "solana"
    ]

    # DEX Screener profile descriptions are optional and usually do not name
    # the launchpad. Use the common Pump.fun mint suffix plus explicit links
    # as a discovery heuristic; it is not proof of token provenance.
    matched = []
    for item in solana_profiles:
        address = str(item.get("tokenAddress", "")).lower()
        urls = [str(item.get("url", "")).lower()]
        urls.extend(
            str(link.get("url", "")).lower()
            for link in (item.get("links") or [])
            if isinstance(link, dict)
        )
        description = str(item.get("description", "")).lower()
        if (
            address.endswith("pump")
            or any("pump.fun" in url or "pumpfun" in url for url in urls)
            or "pump.fun" in description
            or "pumpfun" in description
        ):
            matched.append(item)

    return solana_profiles, matched


def pair_details(token_addresses):
    if not token_addresses:
        return []
    address_query = ",".join(token_addresses[:30])
    # Official DEX Screener route: /tokens/v1/{chainId}/{comma-separated addresses}
    payload = get_json(f"/tokens/v1/solana/{quote(address_query, safe=',')}")
    if payload is None:
        return []
    if isinstance(payload, dict):
        pairs = payload.get("pairs", [])
    else:
        pairs = payload
    if not isinstance(pairs, list):
        raise ValueError("Unexpected token lookup response: expected a JSON list of pairs")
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
        turnover_ratio = round(volume_24h / max(liquidity, 1), 2)
        risk_flags = []
        if liquidity < 10_000:
            risk_flags.append("LOW_LIQUIDITY")
        if turnover_ratio >= 10:
            risk_flags.append("VERY_HIGH_VOLUME_LIQUIDITY_RATIO")
        if change >= 100:
            risk_flags.append("EXTREME_6H_PRICE_RISE")
        if change <= -10:
            risk_flags.append("NEGATIVE_6H_MOMENTUM")
        if not risk_flags:
            risk_flags.append("NO_BASIC_MARKET_FLAG")

        if change <= -10:
            review_label = "AVOID_REVIEW"
        elif risk_flags[0] != "NO_BASIC_MARKET_FLAG":
            review_label = "HIGH_RISK_REVIEW"
        else:
            review_label = "WATCH"

        mint_address = base.get("address")
        security = security_check(mint_address) if mint_address else {
            "security_status": "CHECK_UNAVAILABLE",
            "mint_authority_active": None,
            "freeze_authority_active": None,
            "top10_account_pct": None,
            "top1_account_pct": None,
            "security_flags": ["TOKEN_MINT_ADDRESS_MISSING"],
        }

        candidates.append({
            "name": base.get("name") or "Unknown",
            "symbol": base.get("symbol") or "?",
            "address": base.get("address"),
            "market_cap": market_cap,
            "liquidity": liquidity,
            "volume_24h": volume_24h,
            "volume_liquidity_ratio": turnover_ratio,
            "change_6h": change,
            "score": score,
            "review_label": review_label,
            "risk_flags": risk_flags,
            **security,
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
        "solana_profiles_available": 0,
        "profiles_matched": 0,
        "token_addresses_queried": 0,
        "pairs_received": 0,
        "candidate_count": 0,
        "candidates": [],
        "message": "",
    }
    try:
        solana_profiles, profiles = pump_profiles()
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
            "solana_profiles_available": len(solana_profiles),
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
        f"Solana profiles available: {report['solana_profiles_available']}",
        f"Pump.fun-like profiles matched (heuristic): {report['profiles_matched']}",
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
                f"   Review: {item['review_label']} | VOL/LIQ {item['volume_liquidity_ratio']:.2f}x",
                f"   Market risk flags: {', '.join(item['risk_flags'])}",
                f"   Security: {item['security_status']}",
                f"   Mint authority active: {item['mint_authority_active'] if item['mint_authority_active'] is not None else 'UNKNOWN (not verified)'}",
                f"   Freeze authority active: {item['freeze_authority_active'] if item['freeze_authority_active'] is not None else 'UNKNOWN (not verified)'}",
                f"   Top 10 token accounts: {item['top10_account_pct']}% | Top 1: {item['top1_account_pct']}%",
                f"   Security flags: {', '.join(item['security_flags']) or 'none in checked fields'}",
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
