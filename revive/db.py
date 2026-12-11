"""Database. SQLite on your laptop, Postgres (Supabase) online. Same code for both.

Set DATABASE_URL to use Postgres. Leave it empty to use the local revive.db file.
One database holds many shops (each Telegram chat = one shop).
"""
import sqlite3
import threading
from contextlib import contextmanager

from . import config

IS_PG = config.DATABASE_URL.startswith("postgresql://")

_PK = "BIGSERIAL PRIMARY KEY" if IS_PG else "INTEGER PRIMARY KEY AUTOINCREMENT"
_BIG = "BIGINT" if IS_PG else "INTEGER"   # Telegram ids are bigger than 32 bits

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS shops(
    id {_BIG} PRIMARY KEY,
    name TEXT, token TEXT UNIQUE, created_on TEXT);

CREATE TABLE IF NOT EXISTS sales(
    id {_PK}, shop_id {_BIG},
    customer TEXT, phone TEXT, product TEXT, amount INTEGER DEFAULT 0,
    sold_on TEXT, service_days INTEGER DEFAULT 0, service_charge INTEGER DEFAULT 0,
    reminded INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS requests(
    id {_PK}, shop_id {_BIG},
    customer TEXT, phone TEXT, item TEXT, asked_on TEXT,
    status TEXT DEFAULT 'open');

CREATE TABLE IF NOT EXISTS stock(
    id {_PK}, shop_id {_BIG},
    item TEXT, qty INTEGER, price INTEGER, added_on TEXT,
    flagged INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS actions(
    id {_PK}, shop_id {_BIG},
    kind TEXT, ref_id {_BIG}, customer TEXT, phone TEXT, message TEXT,
    value INTEGER DEFAULT 0,
    status TEXT DEFAULT 'pending',
    notified INTEGER DEFAULT 0,
    created_on TEXT, done_on TEXT);

CREATE TABLE IF NOT EXISTS customers(
    id {_PK}, shop_id {_BIG}, name TEXT, phone TEXT DEFAULT '', birthday TEXT DEFAULT '', created_on TEXT);

CREATE TABLE IF NOT EXISTS udhaar(
    id {_PK}, shop_id {_BIG}, customer TEXT, phone TEXT DEFAULT '', amount INTEGER, note TEXT DEFAULT '',
    given_on TEXT, paid INTEGER DEFAULT 0, paid_on TEXT);

CREATE TABLE IF NOT EXISTS staff(
    chat_id {_BIG} PRIMARY KEY, shop_id {_BIG});

CREATE TABLE IF NOT EXISTS replies(
    action_id {_BIG} PRIMARY KEY, shop_id {_BIG}, at TEXT);

CREATE TABLE IF NOT EXISTS plans(
    shop_id {_BIG} PRIMARY KEY, trial_until TEXT, paid_until TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS otps(
    shop_id {_BIG} PRIMARY KEY, code_hash TEXT, expires_at DOUBLE PRECISION, tries INTEGER DEFAULT 0, sent_at DOUBLE PRECISION);
""".replace("DOUBLE PRECISION", "DOUBLE PRECISION" if IS_PG else "REAL")


class _Row(dict):
    """Postgres row that also allows row[0] (like SQLite)."""
    def __getitem__(self, k):
        if isinstance(k, int):
            return list(self.values())[k]
        return super().__getitem__(k)


def _row_factory(cursor):
    cols = [c.name for c in cursor.description or []]
    return lambda values: _Row(zip(cols, values))


class _Conn:
    """Tiny wrapper so the rest of the code can always write `?` placeholders."""
    def __init__(self, raw):
        self.raw = raw

    def _q(self, sql):
        return sql.replace("?", "%s") if IS_PG else sql

    def execute(self, sql, params=()):
        return self.raw.execute(self._q(sql), params)

    def executemany(self, sql, seq):
        if IS_PG:
            with self.raw.cursor() as cur:
                cur.executemany(self._q(sql), list(seq))
        else:
            self.raw.executemany(sql, seq)


_pool = None


def _get_pool():
    global _pool
    if _pool is None:
        from psycopg_pool import ConnectionPool
        _pool = ConnectionPool(
            config.DATABASE_URL, min_size=2, max_size=8, open=True,
            check=ConnectionPool.check_connection,   # reconnect if the host dropped an idle connection
            # prepare_threshold=None: needed for Supabase's connection pooler
            kwargs={"row_factory": _row_factory, "prepare_threshold": None},
        )
    return _pool


_local = threading.local()


@contextmanager
def conn():
    """One connection per thread at a time: nested calls reuse it (so a whole page = one checkout)."""
    cur = getattr(_local, "c", None)
    if cur is not None:
        yield cur
        return
    if IS_PG:
        with _get_pool().connection() as raw:   # commits on success, rolls back on error
            _local.c = _Conn(raw)
            try:
                yield _local.c
            finally:
                _local.c = None
    else:
        raw = sqlite3.connect(config.DB_PATH)
        raw.row_factory = sqlite3.Row
        _local.c = _Conn(raw)
        try:
            yield _local.c
            raw.commit()
        finally:
            _local.c = None
            raw.close()


def init():
    with conn() as c:
        for stmt in SCHEMA.split(";"):
            if stmt.strip():
                c.execute(stmt)


def close():
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
