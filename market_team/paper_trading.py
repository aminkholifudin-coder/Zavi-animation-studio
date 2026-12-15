import argparse
import time

from . import settings
from .runner import run_periodically
from .storage import (
    account,
    ensure_account,
    latest_pending_paper_decisions,
    session,
)


def execute_paper_trades(now=None):
    now = int(now if now is not None else time.time())
    count = 0
    with session() as connection:
        ensure_account(connection, now)
        decisions = latest_pending_paper_decisions(connection)
        for decision in decisions:
            if not decision["approved"] or decision["action"] == "HOLD":
                connection.execute(
                    "UPDATE risk_decisions SET status = 'executed' WHERE signal_id = ?",
                    (decision["signal_id"],),
                )
                continue

            price = decision["price_usd"]
            if price <= 0:
                raise ValueError(f"Invalid price for token {decision['mint']}")
            if decision["action"] == "BUY":
                position_usd = min(decision["position_usd"], account(connection)["cash_usd"])
                if position_usd <= 0:
                    connection.execute(
                        "UPDATE risk_decisions SET status = 'executed' WHERE signal_id = ?",
                        (decision["signal_id"],),
                    )
                    continue
                execution_price = price * (1 + settings.PAPER_SLIPPAGE_PCT)
                units = position_usd * (1 - settings.PAPER_FEE_PCT) / execution_price
                fee = position_usd * settings.PAPER_FEE_PCT
                connection.execute(
                    """
                    INSERT INTO paper_trades (
                        mint, opened_at, entry_price_usd, units, cost_usd,
                        fees_usd, status
                    ) VALUES (?, ?, ?, ?, ?, ?, 'open')
                    """,
                    (
                        decision["mint"],
                        now,
                        execution_price,
                        units,
                        position_usd,
                        fee,
                    ),
                )
                connection.execute(
                    "UPDATE paper_account SET cash_usd = cash_usd - ? WHERE account_id = 1",
                    (position_usd,),
                )
            elif decision["action"] == "SELL":
                trade = connection.execute(
                    """
                    SELECT * FROM paper_trades
                    WHERE mint = ? AND status = 'open'
                    ORDER BY opened_at DESC LIMIT 1
                    """,
                    (decision["mint"],),
                ).fetchone()
                if trade:
                    execution_price = price * (1 - settings.PAPER_SLIPPAGE_PCT)
                    proceeds = (
                        trade["units"]
                        * execution_price
                        * (1 - settings.PAPER_FEE_PCT)
                    )
                    pnl = proceeds - trade["cost_usd"]
                    fee = trade["units"] * execution_price * settings.PAPER_FEE_PCT
                    connection.execute(
                        """
                        UPDATE paper_trades
                        SET closed_at = ?, exit_price_usd = ?, proceeds_usd = ?,
                            pnl_usd = ?, fees_usd = fees_usd + ?, status = 'closed'
                        WHERE id = ?
                        """,
                        (now, execution_price, proceeds, pnl, fee, trade["id"]),
                    )
                    connection.execute(
                        "UPDATE paper_account SET cash_usd = cash_usd + ? WHERE account_id = 1",
                        (proceeds,),
                    )
            connection.execute(
                "UPDATE risk_decisions SET status = 'executed' WHERE signal_id = ?",
                (decision["signal_id"],),
            )
            count += 1

        account_row = account(connection)
        print(
            f"Paper Trading: memproses {count} order; "
            f"saldo kas ${account_row['cash_usd']:.2f}."
        )


def main():
    parser = argparse.ArgumentParser(description="Paper Trading process.")
    parser.add_argument("--interval", type=int, default=10)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    run_periodically(execute_paper_trades, args.interval, args.once)


if __name__ == "__main__":
    main()
