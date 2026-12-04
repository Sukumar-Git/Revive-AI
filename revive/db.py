"""SQLite database. One file, many shops (each Telegram chat = one shop)."""
import sqlite3
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS shops(
    id INTEGER PRIMARY KEY,            -- Telegram chat id
    name TEXT, token TEXT UNIQUE, created_on TEXT);

CREATE TABLE IF NOT EXISTS sales(
    id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER,
    customer TEXT, phone TEXT, product TEXT, amount INTEGER DEFAULT 0,
    sold_on TEXT, service_days INTEGER DEFAULT 0, service_charge INTEGER DEFAULT 0,
    reminded INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS requests(
    id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER,
    customer TEXT, phone TEXT, item TEXT, asked_on TEXT,
    status TEXT DEFAULT 'open');       -- open / informed

CREATE TABLE IF NOT EXISTS stock(
    id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER,
    item TEXT, qty INTEGER, price INTEGER, added_on TEXT,
    flagged INTEGER DEFAULT 0);        -- 1 = dead-stock offer already made

CREATE TABLE IF NOT EXISTS actions(
    id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER,
    kind TEXT,                         -- service / lost / dead
    ref_id INTEGER, customer TEXT, phone TEXT, message TEXT,
    value INTEGER DEFAULT 0,
    status TEXT DEFAULT 'pending',     -- pending / won / skipped
    notified INTEGER DEFAULT 0,        -- sent to Telegram yet?
    created_on TEXT, done_on TEXT);
"""


@contextmanager
def conn():
    con = sqlite3.connect(config.DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init():
    with conn() as c:
        c.executescript(SCHEMA)
