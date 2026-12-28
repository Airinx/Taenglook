"""Server-side sessions.

Flask's built-in session stores everything in a signed cookie on the
user's browser. This project must keep session memory on the server, so
this module replaces it:

* The cookie holds only a random 256-bit id (``secrets.token_urlsafe``).
* The database stores the SHA-256 hash of that id plus the session data,
  so a leaked database cannot be replayed as a cookie.
* Every session has an idle timeout (default 30 minutes) and an absolute
  lifetime (default 12 hours). An expired session is deleted and the
  request continues as a Guest, with ``session.was_expired = True`` so the
  app can ask the person to log in again.
* ``session.regenerate()`` issues a new id, used at log-in and log-out to
  stop session fixation.
"""
import hashlib
import json
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from flask.sessions import SessionInterface, SessionMixin
from werkzeug.datastructures import CallbackDict

FMT = "%Y-%m-%d %H:%M:%S"


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def ts(dt):
    return dt.strftime(FMT)


def parse_ts(value):
    return datetime.strptime(value, FMT)


def hash_sid(sid):
    return hashlib.sha256(sid.encode("utf-8")).hexdigest()


class ServerSession(CallbackDict, SessionMixin):
    def __init__(self, initial=None, sid=None, new=False, created_at=None):
        def on_update(_self):
            _self.modified = True

        super().__init__(initial, on_update)
        self.sid = sid
        self.new = new
        self.modified = False
        self.created_at = created_at or utcnow()
        self.was_expired = False
        self._regenerate = False

    def regenerate(self):
        """Give this session a fresh id (call at log-in and log-out)."""
        self._regenerate = True
        self.modified = True


class SQLiteSessionInterface(SessionInterface):
    cookie_name = "oi_sid"

    def _connect(self, app):
        conn = sqlite3.connect(app.config["DATABASE"])
        conn.row_factory = sqlite3.Row
        return conn

    def open_session(self, app, request):
        sid = request.cookies.get(self.cookie_name)
        if not sid:
            return ServerSession(new=True)

        now = utcnow()
        conn = self._connect(app)
        try:
            row = conn.execute(
                "SELECT * FROM sessions WHERE id_hash = ?", (hash_sid(sid),)
            ).fetchone()
            if row is None:
                return ServerSession(new=True)

            created = parse_ts(row["created_at"])
            absolute_end = created + app.config["SESSION_ABSOLUTE_LIFETIME"]
            if parse_ts(row["expires_at"]) <= now or absolute_end <= now:
                # Expired: reject it, delete it, and continue as a Guest.
                conn.execute("DELETE FROM sessions WHERE id_hash = ?", (row["id_hash"],))
                conn.commit()
                fresh = ServerSession(new=True)
                fresh.was_expired = row["user_id"] is not None
                return fresh

            data = json.loads(row["data"] or "{}")
            return ServerSession(data, sid=sid, created_at=created)
        finally:
            conn.close()

    def save_session(self, app, session, response):
        domain = self.get_cookie_domain(app)
        path = self.get_cookie_path(app)
        conn = self._connect(app)
        try:
            old_hash = hash_sid(session.sid) if session.sid else None

            # Empty session: nothing to keep on the server.
            if not session:
                if old_hash:
                    conn.execute("DELETE FROM sessions WHERE id_hash = ?", (old_hash,))
                    conn.commit()
                    response.delete_cookie(self.cookie_name, domain=domain, path=path)
                elif session.was_expired:
                    response.delete_cookie(self.cookie_name, domain=domain, path=path)
                return

            now = utcnow()
            if session._regenerate or session.sid is None:
                if old_hash:
                    conn.execute("DELETE FROM sessions WHERE id_hash = ?", (old_hash,))
                session.sid = secrets.token_urlsafe(32)
                session.created_at = now
                session._regenerate = False

            expires = now + app.permanent_session_lifetime
            user_id = session.get("uid")
            from flask import request  # local import: only valid inside a request

            conn.execute(
                """
                INSERT INTO sessions (id_hash, user_id, data, created_at, last_seen, expires_at, ip, user_agent)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id_hash) DO UPDATE SET
                    user_id = excluded.user_id,
                    data = excluded.data,
                    last_seen = excluded.last_seen,
                    expires_at = excluded.expires_at
                """,
                (
                    hash_sid(session.sid),
                    user_id,
                    json.dumps(dict(session)),
                    ts(session.created_at),
                    ts(now),
                    ts(expires),
                    (request.remote_addr or "")[:64],
                    (request.user_agent.string or "")[:200],
                ),
            )
            conn.commit()

            response.set_cookie(
                self.cookie_name,
                session.sid,
                httponly=True,
                secure=app.config["SESSION_COOKIE_SECURE"],
                samesite="Lax",
                domain=domain,
                path=path,
            )
        finally:
            conn.close()


def purge_expired(conn):
    """Delete sessions that expired more than a day ago."""
    cutoff = ts(utcnow() - timedelta(days=1))
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (cutoff,))
    conn.commit()
