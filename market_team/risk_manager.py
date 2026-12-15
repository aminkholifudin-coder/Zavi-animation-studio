import argparse
import time
from datetime import datetime, timezone

from . import settings
from .runner import run_periodically
from .storage import (
    ensure_account,
    insert_risk_decision,
    latest_signals_without_risk,
    open_trades,
    session,
)


def _daily_loss(connection, now):
    today = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
    start = int(
        datetime.fromisoformat(today).replace(tzinfo=timezone.utc).timestamp()
    )
    realized = connection.execute(
        """
        SELECT COALESCE(SUM(pnl_usd), 0)
        FROM paper_trades
        WHERE status = 'closed' AND closed_at >= ?
        """,
        (start,),
    ).fetchone()[0]
    unrealized = 0
    for trade in open_trades(connection):
        current = trade["current_price_usd"]
        if current is not None:
            unrealized += trade["units"] * current - trade["cost_usd"]
    return realized + unrealized


def manage_risk(now=None):
    now = int(now if now is not None else time.time())
    count = 0
    with session() as connection:
        ensure_account(connection, now)
        signals = latest_signals_without_risk(connection)
        trades = open_trades(connection)
        open_by_mint = {trade["mint"]: trade for trade in trades}
        account = connection.execute(
            "SELECT cash_usd FROM paper_account WHERE account_id = 1"
        ).fetchone()
        equity = account["cash_usd"] + sum(
            (trade["current_price_usd"] or trade["entry_price_usd"]) * trade["units"]
            for trade in trades
        )
        daily_loss = _daily_loss(connection, now)
        daily_loss_limit = equity * settings.MAX_DAILY_DRAWDOWN_PCT
        available_cash = account["cash_usd"]
        open_count = len(open_by_mint)

        for signal in signals:
            action = signal["action"]
            approved = False
            position_usd = 0.0
            reason = "HOLD tidak menghasilkan order."
            trade = open_by_mint.get(signal["mint"])

            if trade and signal["price_usd"] <= trade["entry_price_usd"] * (
                1 - settings.STOP_LOSS_PCT
            ):
                action = "SELL"
                approved = True
                reason = "Stop-loss paper tercapai."
            elif action == "SELL":
                approved = trade is not None
                reason = (
                    "Sinyal jual diterima untuk posisi paper terbuka."
                    if approved
                    else "Tidak ada posisi paper untuk dijual."
                )
            elif action == "BUY":
                if signal["liquidity_usd"] < settings.MIN_LIQUIDITY_USD:
                    reason = "Ditolak: likuiditas di bawah batas risiko."
                elif daily_loss <= -daily_loss_limit:
                    reason = "Ditolak: batas kerugian harian tercapai."
                elif trade is not None:
                    reason = "Ditolak: posisi untuk token ini sudah terbuka."
                elif open_count >= settings.MAX_OPEN_POSITIONS:
                    reason = "Ditolak: jumlah posisi terbuka maksimum tercapai."
                else:
                    position_usd = round(
                        min(
                            equity * settings.MAX_POSITION_EQUITY_PCT,
                            available_cash,
                        ),
                        2,
                    )
                    approved = position_usd > 0
                    reason = (
                        f"Disetujui untuk simulasi; batas posisi ${position_usd:.2f}."
                        if approved
                        else "Ditolak: saldo paper tidak mencukupi."
                    )
                    if approved:
                        available_cash -= position_usd
                        open_count += 1
                        open_by_mint[signal["mint"]] = {
                            "entry_price_usd": signal["price_usd"]
                            * (1 + settings.PAPER_SLIPPAGE_PCT)
                        }
            if action == "SELL" and approved and trade is not None:
                open_count -= 1
                open_by_mint.pop(signal["mint"], None)

            insert_risk_decision(
                connection,
                {
                    "signal_id": signal["id"],
                    "mint": signal["mint"],
                    "action": action,
                    "approved": approved,
                    "position_usd": position_usd,
                    "reason": reason,
                },
                now,
            )
            count += 1
    print(f"Risk Manager: mengevaluasi {count} sinyal paper.")


def main():
    parser = argparse.ArgumentParser(description="Risk Manager process.")
    parser.add_argument("--interval", type=int, default=10)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    run_periodically(manage_risk, args.interval, args.once)


if __name__ == "__main__":
    main()
