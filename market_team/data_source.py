import json
import time
from urllib.parse import quote
from urllib.request import Request, urlopen

from .settings import DEX_API


def get_json(path):
    request = Request(
        f"{DEX_API}{path}",
        headers={"Accept": "application/json", "User-Agent": "MarketTeam/1.0"},
    )
    with urlopen(request, timeout=20) as response:
        return json.loads(response.read())


def pump_fun_profiles():
    profiles = get_json("/token-profiles/latest/v1")
    return [
        profile
        for profile in profiles
        if profile.get("chainId") == "solana"
        and profile.get("tokenAddress")
        and (
            "pump.fun" in str(profile.get("url", "")).lower()
            or "pumpfun" in str(profile.get("description", "")).lower()
        )
    ]


def pair_details(token_addresses):
    pairs = []
    addresses = sorted(set(token_addresses))
    for offset in range(0, len(addresses), 30):
        batch = addresses[offset : offset + 30]
        if pairs:
            time.sleep(0.25)
        encoded = quote(",".join(batch), safe=",")
        response = get_json(f"/tokens/{encoded}")
        pairs.extend(response.get("pairs") or [])
    return pairs


def as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_pairs(profiles, pairs):
    by_address = {profile["tokenAddress"]: profile for profile in profiles}
    normalized = {}
    for pair in pairs:
        base = pair.get("baseToken") or {}
        quote_token = pair.get("quoteToken") or {}
        mint = base.get("address")
        if (
            pair.get("chainId") != "solana"
            or mint not in by_address
            or str(quote_token.get("symbol", "")).upper() not in ("SOL", "WSOL")
        ):
            continue

        liquidity = as_float((pair.get("liquidity") or {}).get("usd")) or 0
        volume = as_float((pair.get("volume") or {}).get("h24")) or 0
        market_cap = as_float(pair.get("marketCap")) or as_float(pair.get("fdv")) or 0
        price = as_float(pair.get("priceUsd"))
        if price is None or price <= 0:
            continue

        changes = pair.get("priceChange") or {}
        item = {
            "mint": mint,
            "name": base.get("name") or "Unknown",
            "symbol": base.get("symbol") or "?",
            "profile_url": by_address[mint].get("url"),
            "pair_address": pair.get("pairAddress"),
            "price_usd": price,
            "market_cap_usd": market_cap,
            "liquidity_usd": liquidity,
            "volume_24h_usd": volume,
            "price_change_1h": as_float(changes.get("h1")),
            "price_change_6h": as_float(changes.get("h6")),
            "price_change_24h": as_float(changes.get("h24")),
            "url": pair.get("url"),
        }
        existing = normalized.get(mint)
        if existing is None or item["liquidity_usd"] > existing["liquidity_usd"]:
            normalized[mint] = item
    return list(normalized.values())
