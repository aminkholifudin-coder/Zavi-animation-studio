import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from . import settings


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS tokens (
    mint TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    symbol TEXT NOT NULL,
    profile_url TEXT,
    pair_url TEXT
);
CREATE TABLE IF NOT EXISTS market_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mint TEXT NOT NULL REFERENCES tokens(mint),
    observed_at INTEGER NOT NULL,
    pair_address TEXT,
    price_usd REAL NOT NULL,
    market_cap_usd REAL NOT NULL,
    liquidity_usd REAL NOT NULL,
    volume_24h_usd REAL NOT NULL,
    price_change_1h REAL,
    price_change_6h REAL,
    price_change_24h REAL,
    dex_url TEXT
);
CREATE INDEX IF NOT EXISTS idx_snapshots_mint_time
    ON market_snapshots(mint, observed_at);
CREATE TABLE IF NOT EXISTS chart_features (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL UNIQUE REFERENCES market_snapshots(id),
    mint TEXT NOT NULL REFERENCES tokens(mint),
    observed_at INTEGER NOT NULL,
    momentum_1h_pct REAL,
    momentum_6h_pct REAL,
    sampled_1h_pct REAL,
    volatility_1h_pct REAL,
    volume_liquidity_ratio REAL NOT NULL,
    liquidity_usd REAL NOT NULL,
    market_cap_usd REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL UNIQUE REFERENCES market_snapshots(id),
    mint TEXT NOT NULL REFERENCES tokens(mint),
    observed_at INTEGER NOT NULL,
    action TEXT NOT NULL CHECK(action IN ('BUY', 'SELL', 'HOLD')),
    score REAL NOT NULL,
    reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS risk_decisions (
    signal_id INTEGER PRIMARY KEY REFERENCES signals(id),
    mint TEXT NOT NULL REFERENCES tokens(mint),
    action TEXT NOT NULL CHECK(action IN ('BUY', 'SELL', 'HOLD')),
    approved INTEGER NOT NULL CHECK(approved IN (0, 1)),
    position_usd REAL NOT NULL DEFAULT 0,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending', 'executed')),
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS paper_account (
    account_id INTEGER PRIMARY KEY CHECK(account_id = 1),
    cash_usd REAL NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS paper_trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mint TEXT NOT NULL REFERENCES tokens(mint),
    opened_at INTEGER NOT NULL,
    closed_at INTEGER,
    entry_price_usd REAL NOT NULL,
    exit_price_usd REAL,
    units REAL NOT NULL,
    cost_usd REAL NOT NULL,
    proceeds_usd REAL,
    pnl_usd REAL,
    fees_usd REAL NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('open', 'closed'))
);
CREATE INDEX IF NOT EXISTS idx_paper_trades_mint_status
    ON paper_trades(mint, status);
CREATE TABLE IF NOT EXISTS daily_reports (
    report_date TEXT PRIMARY KEY,
    generated_at INTEGER NOT NULL,
    content TEXT NOT NULL
);
"""


def connect(path=None):
    database_path = Path(path or settings.DATABASE_PATH)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode = WAL")
    connection.executescript(SCHEMA)
    return connection


@contextmanager
def session(path=None):
    connection = connect(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def record_snapshot(connection, token, pair, now=None):
    observed_at = int(now if now is not None else time.time())
    connection.execute(
        """
        INSERT INTO tokens (mint, name, symbol, profile_url, pair_url)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(mint) DO UPDATE SET
            name = excluded.name,
            symbol = excluded.symbol,
            profile_url = COALESCE(excluded.profile_url, tokens.profile_url),
            pair_url = excluded.pair_url
        """,
        (
            token["mint"],
            token["name"],
            token["symbol"],
            token.get("profile_url"),
            pair.get("url"),
        ),
    )
    cursor = connection.execute(
        """
        INSERT INTO market_snapshots (
            mint, observed_at, pair_address, price_usd, market_cap_usd,
            liquidity_usd, volume_24h_usd, price_change_1h,
            price_change_6h, price_change_24h, dex_url
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            token["mint"],
            observed_at,
            pair.get("pair_address") or pair.get("pairAddress"),
            pair["price_usd"],
            pair["market_cap_usd"],
            pair["liquidity_usd"],
            pair["volume_24h_usd"],
            pair.get("price_change_1h"),
            pair.get("price_change_6h"),
            pair.get("price_change_24h"),
            pair.get("url"),
        ),
    )
    return cursor.lastrowid


def latest_snapshots_without_features(connection):
    return connection.execute(
        """
        SELECT s.*, t.name, t.symbol, t.profile_url
        FROM market_snapshots s
        JOIN tokens t ON t.mint = s.mint
        LEFT JOIN chart_features f ON f.snapshot_id = s.id
        WHERE f.snapshot_id IS NULL
        ORDER BY s.id
        """
    ).fetchall()


def recent_prices(connection, mint, before, since):
    return connection.execute(
        """
        SELECT observed_at, price_usd
        FROM market_snapshots
        WHERE mint = ? AND observed_at >= ? AND observed_at <= ?
        ORDER BY observed_at
        """,
        (mint, since, before),
    ).fetchall()


def insert_feature(connection, feature):
    connection.execute(
        """
        INSERT OR IGNORE INTO chart_features (
            snapshot_id, mint, observed_at, momentum_1h_pct, momentum_6h_pct,
            sampled_1h_pct, volatility_1h_pct, volume_liquidity_ratio,
            liquidity_usd, market_cap_usd
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            feature["snapshot_id"],
            feature["mint"],
            feature["observed_at"],
            feature.get("momentum_1h_pct"),
            feature.get("momentum_6h_pct"),
            feature.get("sampled_1h_pct"),
            feature.get("volatility_1h_pct"),
            feature["volume_liquidity_ratio"],
            feature["liquidity_usd"],
            feature["market_cap_usd"],
        ),
    )


def latest_features_without_signals(connection):
    return connection.execute(
        """
        SELECT f.*, t.name, t.symbol
        FROM chart_features f
        JOIN tokens t ON t.mint = f.mint
        LEFT JOIN signals s ON s.snapshot_id = f.snapshot_id
        WHERE s.snapshot_id IS NULL
        ORDER BY f.id
        """
    ).fetchall()


def insert_signal(connection, signal):
    connection.execute(
        """
        INSERT OR IGNORE INTO signals (
            snapshot_id, mint, observed_at, action, score, reason
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            signal["snapshot_id"],
            signal["mint"],
            signal["observed_at"],
            signal["action"],
            signal["score"],
            signal["reason"],
        ),
    )


def latest_signals_without_risk(connection):
    return connection.execute(
        """
        SELECT s.*, ms.price_usd, ms.liquidity_usd, ms.market_cap_usd
        FROM signals s
        JOIN market_snapshots ms ON ms.id = s.snapshot_id
        LEFT JOIN risk_decisions r ON r.signal_id = s.id
        WHERE r.signal_id IS NULL
        ORDER BY s.id
        """
    ).fetchall()


def insert_risk_decision(connection, decision, now=None):
    connection.execute(
        """
        INSERT OR IGNORE INTO risk_decisions (
            signal_id, mint, action, approved, position_usd, reason,
            status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
        """,
        (
            decision["signal_id"],
            decision["mint"],
            decision["action"],
            int(decision["approved"]),
            decision["position_usd"],
            decision["reason"],
            int(now if now is not None else time.time()),
        ),
    )


def open_trades(connection):
    return connection.execute(
        """
        SELECT p.*, s.price_usd AS current_price_usd
        FROM paper_trades p
        LEFT JOIN (
            SELECT mint, price_usd
            FROM market_snapshots
            WHERE id IN (SELECT MAX(id) FROM market_snapshots GROUP BY mint)
        ) s ON s.mint = p.mint
        WHERE p.status = 'open'
        """
    ).fetchall()


def latest_pending_paper_decisions(connection):
    return connection.execute(
        """
        SELECT r.*, s.observed_at, ms.price_usd
        FROM risk_decisions r
        JOIN signals s ON s.id = r.signal_id
        JOIN market_snapshots ms ON ms.id = s.snapshot_id
        WHERE r.status = 'pending'
        ORDER BY r.created_at, r.signal_id
        """
    ).fetchall()


def ensure_account(connection, now=None):
    connection.execute(
        """
        INSERT OR IGNORE INTO paper_account (account_id, cash_usd, created_at)
        VALUES (1, ?, ?)
        """,
        (settings.INITIAL_CASH_USD, int(now if now is not None else time.time())),
    )


def account(connection):
    ensure_account(connection)
    return connection.execute(
        "SELECT * FROM paper_account WHERE account_id = 1"
    ).fetchone()


def token_name(connection, mint):
    return connection.execute(
        "SELECT name, symbol FROM tokens WHERE mint = ?", (mint,)
    ).fetchone()


def add_report(connection, report_date, content, now=None):
    connection.execute(
        """
        INSERT INTO daily_reports (report_date, generated_at, content)
        VALUES (?, ?, ?)
        ON CONFLICT(report_date) DO UPDATE SET
            generated_at = excluded.generated_at,
            content = excluded.content
        """,
        (report_date, int(now if now is not None else time.time()), content),
    )
