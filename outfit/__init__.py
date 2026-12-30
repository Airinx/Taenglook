import logging
import os
import secrets
import sqlite3
from datetime import timedelta
from pathlib import Path

from flask import Flask, flash, g, render_template, request, session
from werkzeug.middleware.proxy_fix import ProxyFix

from . import db
from .security import check_csrf, csrf_token, load_current_user
from .server_session import SQLiteSessionInterface

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv():
    """Read a local .env file if python-dotenv is installed (never commit .env)."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(BASE_DIR / ".env")


def create_app(test_config=None):
    _load_dotenv()
    production = os.environ.get("APP_ENV", "development") == "production"
    # DATA_DIR is where the database and uploaded photos live. On a server,
    # point it at a persistent disk so data survives redeploys.
    data_dir = Path(os.environ.get("DATA_DIR") or BASE_DIR / "instance")
    if not data_dir.is_absolute():
        data_dir = (BASE_DIR / data_dir).resolve()  # "./instance" means inside the project folder
    data_dir.mkdir(parents=True, exist_ok=True)
    app = Flask(__name__, instance_path=str(data_dir))

    secret = os.environ.get("SECRET_KEY")
    if production and not secret and not test_config:
        raise RuntimeError("Set SECRET_KEY in the environment before running in production.")

    app.config.update(
        APP_ENV="production" if production else "development",
        SECRET_KEY=secret or secrets.token_hex(32),
        # PostgreSQL: postgresql://user:password@host:5432/dbname. Empty = SQLite file below.
        DATABASE_URL=os.environ.get("DATABASE_URL", ""),
        DATABASE=os.environ.get("DATABASE", str(data_dir / "outfit.db")),
        UPLOAD_DIR=os.environ.get("UPLOAD_DIR", str(data_dir / "uploads")),
        MAX_CONTENT_LENGTH=40 * 1024 * 1024,  # up to 3 phone photos
        # Sessions live on the server. Idle timeout slides with each request;
        # the absolute lifetime does not.
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=int(os.environ.get("SESSION_IDLE_MINUTES", 30))),
        SESSION_ABSOLUTE_LIFETIME=timedelta(hours=int(os.environ.get("SESSION_MAX_HOURS", 12))),
        # HTTPS-only cookies by default in production.
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "1" if production else "0") == "1",
        PREFERRED_URL_SCHEME="https" if production else "http",
        GOOGLE_CLIENT_ID=os.environ.get("GOOGLE_CLIENT_ID", ""),
        GOOGLE_CLIENT_SECRET=os.environ.get("GOOGLE_CLIENT_SECRET", ""),
        # Must match one "Authorised redirect URI" in Google Cloud exactly.
        GOOGLE_REDIRECT_URI=os.environ.get("GOOGLE_REDIRECT_URI", ""),
        # Simulated earnings (no real money moves in this project).
        SIM_PURCHASE_RATE=0.05,   # share of shop-link clicks that become a purchase
        SIM_COMMISSION=0.05,      # shop commission on each purchase
        POSTER_SHARE=0.70,        # poster gets 70%, site keeps 30%
        POLICY_VERSION=1,         # raise this when the poster policy changes: everyone must accept again
        # Static preview build for GitHub Pages (scripts/build_static.py).
        # Lazada Affiliate Open API (automatic link conversion). Shopee is done by hand.
        LAZADA_APP_KEY=os.environ.get("LAZADA_APP_KEY", ""),
        LAZADA_APP_SECRET=os.environ.get("LAZADA_APP_SECRET", ""),
        LAZADA_USER_TOKEN=os.environ.get("LAZADA_USER_TOKEN", ""),
        LAZADA_API_URL=os.environ.get("LAZADA_API_URL", "https://api.lazada.co.th/rest"),
        SHOPEE_CUSTOM_LINK_URL="https://affiliate.shopee.co.th/offer/custom_link",
        # Two-step verification (Google Authenticator). Off by default; set TWO_STEP=on to bring it back.
        TWO_STEP=os.environ.get("TWO_STEP", "off").lower() in ("1", "on", "true", "yes"),
        # Look of the whole site: "retro" (desktop from the year 2000) or "classic" (the first design).
        SITE_THEME=os.environ.get("SITE_THEME", "retro").lower(),
        PREVIEW_MODE=False,
        FULL_SITE_URL=os.environ.get("FULL_SITE_URL", ""),
    )
    if test_config:
        app.config.update(test_config)

    Path(app.config["UPLOAD_DIR"]).mkdir(parents=True, exist_ok=True)
    app.session_interface = SQLiteSessionInterface()

    # Behind Nginx, Render, Railway etc. the real scheme and client IP come in
    # X-Forwarded-* headers. Trust exactly one proxy hop.
    if os.environ.get("BEHIND_PROXY", "1" if production else "0") == "1":
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    db.init_db(app)
    app.teardown_appcontext(db.close_db)
    from .server_session import purge_expired

    if not db.is_postgres(app.config["DATABASE_URL"]):
        with sqlite3.connect(app.config["DATABASE"]) as raw:
            raw.execute("PRAGMA journal_mode=WAL")  # lets several Gunicorn workers read while one writes
    conn = db.connect(app.config)
    try:
        purge_expired(conn)
    finally:
        conn.close()

    using_pg = db.is_postgres(app.config["DATABASE_URL"])
    app.logger.info("Database: %s", "PostgreSQL" if using_pg else f"SQLite ({app.config['DATABASE']})")

    @app.get("/healthz")
    def healthz():
        if using_pg:
            row = db.query("SELECT current_database() AS name, version() AS version", one=True)
            info = {"database": "postgresql", "name": row["name"], "version": row["version"].split(" on ")[0]}
        else:
            db.query("SELECT 1")
            info = {"database": "sqlite"}
        info["looks"] = db.query("SELECT COUNT(*) AS n FROM looks", one=True)["n"]
        return {"status": "ok", **info}

    from .auth import bp as auth_bp, init_oauth
    from .main import bp as main_bp
    from .posts import bp as posts_bp
    from .account import bp as account_bp
    from .admin import bp as admin_bp

    init_oauth(app)
    for bp in (auth_bp, main_bp, posts_bp, account_bp, admin_bp):
        app.register_blueprint(bp)

    @app.before_request
    def before():
        session.permanent = True
        if getattr(session, "was_expired", False):
            flash("Your session expired. Please log in again.", "warning")
        load_current_user()
        check_csrf()

    @app.after_request
    def security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src https://fonts.gstatic.com; script-src 'self'; "
            "form-action 'self' https://accounts.google.com; frame-ancestors 'none'"
        )
        if g.get("user"):
            resp.headers["Cache-Control"] = "no-store"
        if app.config["SESSION_COOKIE_SECURE"]:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return resp

    app.jinja_env.globals["two_step_on"] = lambda: app.config["TWO_STEP"]
    from . import i18n

    @app.context_processor
    def unread_notifications():
        from flask import g as _g
        if not getattr(_g, "user", None):
            return {"unread_count": 0}
        try:
            n = db.query("SELECT COUNT(*) AS n FROM notifications WHERE user_id = ? AND read_at IS NULL",
                         (_g.user["id"],), one=True)["n"]
        except Exception:  # never break a page over the bell
            n = 0
        return {"unread_count": n}

    i18n.init_app(app)
    app.jinja_env.globals["csrf_token"] = csrf_token  # also visible inside imported macros

    @app.context_processor
    def inject():
        return {
            "csrf_token": csrf_token,
            "current_user": g.get("user"),
            "role": g.get("role", "guest"),
            "google_enabled": bool(app.config["GOOGLE_CLIENT_ID"]),
            "preview_mode": app.config["PREVIEW_MODE"],
            "retro": app.config["SITE_THEME"] != "classic",
            "full_site_url": app.config["FULL_SITE_URL"],
        }

    @app.template_filter("occasions")
    def occasions_filter(value):
        from .looks import occasion_list
        return occasion_list(value)

    @app.template_filter("baht")
    def baht(value):
        return "฿{:,.0f}".format(value or 0)

    @app.template_filter("ago")
    def ago(value):
        from .server_session import parse_ts, utcnow

        try:
            delta = utcnow() - parse_ts(value)
        except (TypeError, ValueError):
            return ""
        days = delta.days
        if days >= 7:
            return f"{days // 7} week{'s' if days >= 14 else ''} ago"
        if days >= 1:
            return f"{days} day{'s' if days > 1 else ''} ago"
        hours = delta.seconds // 3600
        if hours >= 1:
            return f"{hours} hour{'s' if hours > 1 else ''} ago"
        return "just now"

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def errors(err):
        messages = {
            400: ("Something went wrong", getattr(err, "description", "") or "Please try again."),
            403: ("You can't open this page", "Your account doesn't have access to it."),
            404: ("Page not found", "The look may have been removed by its poster or an admin."),
            413: ("Files too large", "Photos must be under 12 MB each, 40 MB in total."),
        }
        title, body = messages.get(err.code, ("Error", ""))
        return render_template("error.html", title=title, body=body, code=err.code), err.code

    from .seed import seed_command

    app.cli.add_command(seed_command)

    import click

    @app.cli.command("refresh-prices")
    def refresh_prices_command():
        """Read current Lazada prices (run every few hours by a timer)."""
        from .affiliate import refresh_lazada_prices

        checked, changed = refresh_lazada_prices()
        click.echo(f"Lazada prices: checked {checked}, changed {changed}")

    @app.cli.command("repair-links")
    def repair_links_command():
        """Trim saved shop links to plain product links."""
        from .affiliate import repair_links

        fixed, broken = repair_links()
        click.echo(f"Links trimmed: {fixed}")
        for b in broken:
            click.echo(f"  can't repair (paste the link again): {b}")

    @app.cli.command("make-admin")
    @click.argument("email")
    def make_admin_command(email):
        """Give an existing account the admin role."""
        from .db import execute, get_db, query

        user = query("SELECT id, role FROM users WHERE lower(email) = lower(?)", (email,), one=True)
        if not user:
            click.echo(f"No account with {email}. Sign in on the site once, then run this again.")
            raise SystemExit(1)
        execute("UPDATE users SET role = 'admin' WHERE id = ?", (user["id"],))
        get_db().commit()
        click.echo(f"{email} is now an admin.")

    @app.cli.command("lock-demo-accounts")
    def lock_demo_accounts_command():
        """Give every seeded @outfitideas.test account a random, unknown password and the member role."""
        import secrets

        from .db import execute, get_db, query
        from .security import hash_password

        rows = query("SELECT id, email FROM users WHERE email LIKE ?", ("%@outfitideas.test",))
        for r in rows:
            execute(
                "UPDATE users SET password_hash = ?, role = 'member' WHERE id = ?",
                (hash_password(secrets.token_urlsafe(32)), r["id"]),
            )
        get_db().commit()
        click.echo(f"Demo accounts locked: {len(rows)}")
    return app
