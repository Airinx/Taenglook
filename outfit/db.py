"""SQLite helpers. One connection per request, closed when the request ends."""
import sqlite3
from pathlib import Path

from flask import current_app, g


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        conn = sqlite3.connect(current_app.config["DATABASE"], detect_types=0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        g.db = conn
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def query(sql, params=(), one=False):
    cur = get_db().execute(sql, params)
    rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows


def execute(sql, params=()):
    db = get_db()
    cur = db.execute(sql, params)
    db.commit()
    return cur


def init_db(app):
    schema = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.executescript(schema)
    # Small migrations for databases made before a column existed.
    cols = {r[1] for r in conn.execute("PRAGMA table_info(items)")}
    for name, ddl in (("affiliate_url", "TEXT"), ("affiliate_source", "TEXT NOT NULL DEFAULT ''"),
                      ("affiliate_error", "TEXT NOT NULL DEFAULT ''")):
        if name not in cols:
            conn.execute(f"ALTER TABLE items ADD COLUMN {name} {ddl}")
    conn.commit()
    conn.close()


def audit(actor_id, action, target):
    execute(
        "INSERT INTO audit_log (actor_id, action, target) VALUES (?, ?, ?)",
        (actor_id, action, target),
    )
