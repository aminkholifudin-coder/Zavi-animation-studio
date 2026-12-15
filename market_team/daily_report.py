import argparse
import time
from datetime import datetime, timezone

from .runner import run_periodically
from .storage import add_report, open_trades, session


def build_report(now=None):
    now = int(now if now is not None else time.time())
    report_date = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
    start = int(
        datetime.fromisoformat(report_date).replace(tzinfo=timezone.utc).timestamp()
    )
    with session() as connection:
        account = connection.execute(
            "SELECT cash_usd FROM paper_account WHERE account_id = 1"
        ).fetchone()
        cash = account["cash_usd"] if account else 0
        closed = connection.execute(
            """
            SELECT COUNT(*) AS count,
                   COALESCE(SUM(pnl_usd), 0) AS pnl,
                   COALESCE(SUM(CASE WHEN pnl_usd > 0 THEN 1 ELSE 0 END), 0) AS wins
            FROM paper_trades
            WHERE status = 'closed' AND closed_at >= ?
            """,
            (start,),
        ).fetchone()
        signals = connection.execute(
            """
            SELECT action, COUNT(*) AS count FROM signals
            WHERE observed_at >= ? GROUP BY action
            """,
            (start,),
        ).fetchall()
        rejected = connection.execute(
            """
            SELECT COUNT(*) FROM risk_decisions
            WHERE created_at >= ? AND approved = 0 AND action != 'HOLD'
            """,
            (start,),
        ).fetchone()[0]
        open_positions = open_trades(connection)
        unrealized = sum(
            trade["units"] * (trade["current_price_usd"] or trade["entry_price_usd"])
            - trade["cost_usd"]
            for trade in open_positions
        )
        equity = cash + sum(
            trade["units"]
            * (trade["current_price_usd"] or trade["entry_price_usd"])
            for trade in open_positions
        )
        signal_summary = ", ".join(
            f"{row['action']}: {row['count']}" for row in signals
        ) or "belum ada"
        report = "\n".join(
            [
                f"# Laporan Paper Trading — {report_date} UTC",
                "",
                f"- Sinyal hari ini: {signal_summary}",
                f"- Posisi paper terbuka: {len(open_positions)}",
                f"- Posisi ditolak Risk Manager: {rejected}",
                f"- Transaksi tertutup: {closed['count']}",
                f"- P&L terealisasi: ${closed['pnl']:.2f}",
                f"- P&L belum terealisasi: ${unrealized:.2f}",
                f"- Saldo kas: ${cash:.2f}",
                f"- Ekuitas paper: ${equity:.2f}",
                f"- Win rate transaksi tertutup: "
                f"{(closed['wins'] / closed['count'] * 100) if closed['count'] else 0:.1f}%",
                "",
                "Semua angka adalah simulasi; tidak ada transaksi sungguhan.",
            ]
        )
        add_report(connection, report_date, report, now)
        print(report)
        return report


def main():
    parser = argparse.ArgumentParser(description="Daily Report process.")
    parser.add_argument("--interval", type=int, default=86400)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    run_periodically(build_report, args.interval, args.once)


if __name__ == "__main__":
    main()
