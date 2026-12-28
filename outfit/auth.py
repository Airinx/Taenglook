"""Sign up, log in (password or Google), two-step verification and log out."""
import re
import time
from datetime import timedelta

import pyotp
from authlib.integrations.flask_client import OAuth
from flask import Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for

from .db import execute, query
from .security import hash_password, password_problems, safe_next, verify_password
from .server_session import parse_ts, ts, utcnow

bp = Blueprint("auth", __name__)
oauth = OAuth()

MAX_FAILED = 5
LOCK_MINUTES = 10
TWO_FA_WINDOW = 300  # seconds to finish the second step


def init_oauth(app):
    oauth.init_app(app)
    if app.config["GOOGLE_CLIENT_ID"] and app.config["GOOGLE_CLIENT_SECRET"]:
        oauth.register(
            "google",
            client_id=app.config["GOOGLE_CLIENT_ID"],
            client_secret=app.config["GOOGLE_CLIENT_SECRET"],
            server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
            client_kwargs={"scope": "openid email profile"},
        )


def login_user(user):
    """Start a fresh server session for this user (new id stops session fixation)."""
    next_url = session.get("next")
    session.clear()
    session.regenerate()
    session["uid"] = user["id"]
    execute(
        "UPDATE users SET last_login_at = ?, failed_logins = 0, locked_until = NULL WHERE id = ?",
        (ts(utcnow()), user["id"]),
    )
    return safe_next(next_url)


def begin_second_step(user):
    """Password or Google was right; now ask for the authenticator code."""
    next_url = session.get("next")
    session.clear()
    session.regenerate()
    session["pending_uid"] = user["id"]
    session["pending_at"] = int(time.time())
    session["pending_tries"] = 0
    if next_url:
        session["next"] = next_url
    return redirect(url_for("auth.two_factor"))


def finish_login(user):
    if current_app.config["TWO_STEP"] and user["totp_enabled"]:
        return begin_second_step(user)
    target = login_user(user)
    flash(f"Welcome back, {user['display_name']}.", "success")
    if user["role"] == "admin" and current_app.config["TWO_STEP"] and not user["totp_enabled"]:
        return redirect(url_for("account.security"))
    return redirect(target or url_for("main.feed"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("main.feed"))
    nxt = safe_next(request.values.get("next"))
    if nxt:
        session["next"] = nxt

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = query("SELECT * FROM users WHERE email = ?", (email,), one=True)

        if user and user["locked_until"] and parse_ts(user["locked_until"]) > utcnow():
            flash("Too many wrong passwords. Try again in a few minutes.", "danger")
            return render_template("auth/login.html", email=email), 429

        if not user or not verify_password(user["password_hash"], password):
            if user:
                fails = user["failed_logins"] + 1
                locked = ts(utcnow() + timedelta(minutes=LOCK_MINUTES)) if fails >= MAX_FAILED else None
                execute("UPDATE users SET failed_logins = ?, locked_until = ? WHERE id = ?",
                        (0 if locked else fails, locked, user["id"]))
            flash("That email and password don't match.", "danger")
            return render_template("auth/login.html", email=email), 401

        if user["status"] != "active":
            flash("This account has been suspended. Contact the admin team.", "danger")
            return render_template("auth/login.html", email=email), 403

        return finish_login(user)

    return render_template("auth/login.html", email="")


USERNAME_RE = re.compile(r"^[a-z0-9._]{3,20}$")


@bp.route("/signup", methods=["GET", "POST"])
def signup():
    if g.user:
        return redirect(url_for("main.feed"))
    form = {"email": "", "username": "", "display_name": ""}
    errors = {}
    if request.method == "POST":
        form = {k: request.form.get(k, "").strip() for k in form}
        form["email"] = form["email"].lower()
        form["username"] = form["username"].lower().lstrip("@")
        password = request.form.get("password", "")

        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", form["email"]):
            errors["email"] = "Enter a real email address."
        elif query("SELECT 1 FROM users WHERE email = ?", (form["email"],), one=True):
            errors["email"] = "An account already uses this email. Log in instead."
        if not USERNAME_RE.match(form["username"]):
            errors["username"] = "3–20 characters: a–z, 0–9, dot or underscore."
        elif query("SELECT 1 FROM users WHERE username = ?", (form["username"],), one=True):
            errors["username"] = "Someone already has this username."
        if not form["display_name"]:
            errors["display_name"] = "Tell people what to call you."
        problems = password_problems(password)
        if problems:
            errors["password"] = "Use " + ", ".join(problems) + "."
        if password != request.form.get("confirm", ""):
            errors["confirm"] = "The two passwords don't match."

        if not errors:
            cur = execute(
                "INSERT INTO users (email, username, display_name, password_hash) VALUES (?, ?, ?, ?)",
                (form["email"], form["username"], form["display_name"][:40], hash_password(password)),
            )
            user = query("SELECT * FROM users WHERE id = ?", (cur.lastrowid,), one=True)
            target = login_user(user)
            flash("Account created. You can now save, post and swipe.", "success")
            return redirect(target or url_for("main.feed"))
    return render_template("auth/signup.html", form=form, errors=errors)


@bp.route("/login/verify", methods=["GET", "POST"])
def two_factor():
    uid = session.get("pending_uid")
    started = session.get("pending_at", 0)
    if not uid or time.time() - started > TWO_FA_WINDOW:
        session.pop("pending_uid", None)
        flash("That step timed out. Log in again.", "warning")
        return redirect(url_for("auth.login"))
    user = query("SELECT * FROM users WHERE id = ?", (uid,), one=True)
    if user is None:
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        code = re.sub(r"\D", "", request.form.get("code", ""))
        tries = session.get("pending_tries", 0) + 1
        session["pending_tries"] = tries
        if tries > 5:
            session.clear()
            session.regenerate()
            flash("Too many wrong codes. Log in again.", "danger")
            return redirect(url_for("auth.login"))
        if pyotp.TOTP(user["totp_secret"]).verify(code, valid_window=1):
            target = login_user(user)
            flash(f"Welcome back, {user['display_name']}.", "success")
            default = url_for("admin.overview") if user["role"] == "admin" else url_for("main.feed")
            return redirect(target or default)
        flash("That code didn't work. Check the 6 digits in Google Authenticator.", "danger")
    return render_template("auth/two_factor.html", email=user["email"])


def google_ready():
    cfg = current_app.config
    return bool(cfg["GOOGLE_CLIENT_ID"] and cfg["GOOGLE_CLIENT_SECRET"])


@bp.route("/login/google")
def google_login():
    """Send the person to Google. Used by both "Log in" and "Sign up" buttons:
    a Google account we haven't seen before gets a new Member account."""
    back = "auth.signup" if request.args.get("from") == "signup" else "auth.login"
    if not google_ready():
        flash("Google sign-in isn't set up yet: add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to the .env file "
              "and restart the server (steps in README).", "warning")
        return redirect(url_for(back))
    nxt = safe_next(request.args.get("next"))
    if nxt:
        session["next"] = nxt
    redirect_uri = current_app.config["GOOGLE_REDIRECT_URI"] or url_for("auth.google_callback", _external=True)
    # The session cookie belongs to one host name. If Google will come back to
    # 127.0.0.1 but this page is on localhost (or the other way round), switch
    # host first, or the "state" check fails after Google.
    from urllib.parse import urlparse

    want = urlparse(redirect_uri)
    if want.netloc and want.netloc != request.host:
        return redirect(f"{want.scheme}://{want.netloc}{request.full_path}")
    # prompt=select_account lets people pick which Google account to use.
    return oauth.google.authorize_redirect(redirect_uri, prompt="select_account")


@bp.route("/login/google/callback")
def google_callback():
    if not google_ready():
        return redirect(url_for("auth.login"))
    if request.args.get("error"):
        flash("Google sign-in was cancelled.", "info")
        return redirect(url_for("auth.login"))
    try:
        token = oauth.google.authorize_access_token()
    except Exception:  # noqa: BLE001 - any OAuth failure goes back to log in
        flash("Google sign-in was cancelled or failed. Try again.", "danger")
        return redirect(url_for("auth.login"))
    info = token.get("userinfo") or {}
    if not info.get("email_verified"):
        flash("Your Google email isn't verified, so we can't use it.", "danger")
        return redirect(url_for("auth.login"))

    sub, email = info["sub"], info["email"].lower()
    user = query("SELECT * FROM users WHERE google_sub = ?", (sub,), one=True)
    if user is None:
        user = query("SELECT * FROM users WHERE email = ?", (email,), one=True)
        if user:
            execute("UPDATE users SET google_sub = ?, email_verified = 1 WHERE id = ?", (sub, user["id"]))
        else:
            base = re.sub(r"[^a-z0-9._]", "", email.split("@")[0].lower())[:16] or "user"
            username, n = base, 1
            while query("SELECT 1 FROM users WHERE username = ?", (username,), one=True):
                n += 1
                username = f"{base}{n}"
            cur = execute(
                "INSERT INTO users (email, username, display_name, google_sub, email_verified) VALUES (?, ?, ?, ?, 1)",
                (email, username, (info.get("name") or username)[:40], sub),
            )
            flash("Account created with Google.", "success")
            user = {"id": cur.lastrowid}
        user = query("SELECT * FROM users WHERE id = ?", (user["id"],), one=True)
    if user["status"] != "active":
        flash("This account has been suspended. Contact the admin team.", "danger")
        return redirect(url_for("auth.login"))
    return finish_login(user)


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    session.regenerate()
    flash("You're logged out.", "info")
    return redirect(url_for("main.feed"))
