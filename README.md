# Zavi-animation-studio
Ai animated film production studio

## DEX Screener Pump.fun scanner

For a read-only Solana/Pump.fun scanner:

```bash
python dex_screener_pump_scanner.py --interval 60
```

Optional filters:

```bash
python dex_screener_pump_scanner.py \
  --interval 60 \
  --min-liquidity 5000 \
  --min-volume 1000 \
  --min-mcap 10000 \
  --max-mcap 500000 \
  --limit 10
```

This scanner only reads public DEX Screener data. It does not execute trades or predict which
tokens will rise. Verify contract ownership, holder concentration, liquidity, taxes, and
sellability before any investment.

## Solana market team

The six read-only/paper-only roles are implemented as independent Python processes. See
[`market_team/README.md`](market_team/README.md) for role descriptions and run instructions.
