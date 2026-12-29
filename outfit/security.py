"""Roles, CSRF protection, password hashing and link safety."""
import hmac
import re
import secrets
from functools import wraps
from urllib.parse import urlparse

from flask import current_app, abort, flash, g, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .db import query

ROLES = ("guest", "member", "admin")  # guest = not logged in


# ---------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    # Werkzeug's scrypt: salted, slow on purpose. Only this hash is stored.
    return generate_password_hash(password, method="scrypt")


def verify_password(stored_hash, password) -> bool:
    if not stored_hash:
        return False
    return check_password_hash(stored_hash, password)


def password_problems(password: str):
    problems = []
    if len(password) < 8:
        problems.append("at least 8 characters")
    if not re.search(r"[A-Za-z]", password):
        problems.append("a letter")
    if not re.search(r"\d", password):
        problems.append("a number")
    return problems


# ---------------------------------------------------------------- current user
def load_current_user():
    g.user = None
    uid = session.get("uid")
    if uid:
        user = query("SELECT * FROM users WHERE id = ?", (uid,), one=True)
        if user is None or user["status"] != "active":
            session.clear()
            session.regenerate()
        else:
            g.user = user
    g.role = g.user["role"] if g.user else "guest"


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            if request.accept_mimetypes.best == "application/json" or request.is_json:
                return {"error": "login_required"}, 401
            flash("Log in to continue.", "info")
            return redirect(url_for("auth.login", next=request.full_path))
        return view(*args, **kwargs)

    return wrapped


def role_required(*roles):
    """Checked on the server for every request, not only by hiding buttons."""

    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if g.user["role"] not in roles:
                abort(403)
            if current_app.config["TWO_STEP"] and g.user["role"] == "admin" and not g.user["totp_enabled"]:
                flash("Admins must turn on two-step verification first.", "warning")
                return redirect(url_for("account.security"))
            return view(*args, **kwargs)

        return wrapped

    return decorator


# ---------------------------------------------------------------- CSRF
def csrf_token():
    token = session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf"] = token
    return token


def check_csrf():
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    if request.endpoint in ("auth.google_callback",):
        return
    sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
    expected = session.get("csrf", "")
    if not expected or not hmac.compare_digest(sent, expected):
        abort(400, description="Your form expired. Reload the page and try again.")


# ---------------------------------------------------------------- shop links
PLATFORMS = {
    "Shopee": ("shopee.co.th", "shope.ee", "shp.ee", "s.shopee.co.th", "shopee.com"),
    "TikTok Shop": ("tiktok.com", "vt.tiktok.com", "vm.tiktok.com", "shop.tiktok.com"),
    "Lazada": ("lazada.co.th", "s.lazada.co.th", "lazada.com"),
    "IG shop": ("instagram.com",),
}


def detect_platform(url: str):
    """Return the shop platform for a link, or None if it is not a shop link."""
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    for platform, domains in PLATFORMS.items():
        for d in domains:
            if host == d or host.endswith("." + d):
                return platform
    return None


def safe_next(target):
    """Only allow redirects back to this site."""
    if not target:
        return None
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc or not target.startswith("/") or target.startswith("//"):
        return None
    return target
