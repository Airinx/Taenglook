"""A member's own page: stats, simulated earnings, profile and security."""
import base64
import io
import re
from datetime import timedelta

import pyotp
import qrcode
from flask import Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for

from .db import execute, query
from .looks import decorate, BASE_SQL
from .security import hash_password, login_required, password_problems, verify_password
from .server_session import hash_sid, ts, utcnow

bp = Blueprint("account", __name__, url_prefix="/me")


def earnings(value):
    cfg = current_app.config
    return value * cfg["SIM_PURCHASE_RATE"] * cfg["SIM_COMMISSION"] * cfg["POSTER_SHARE"]


@bp.route("/")
@login_required
def me():
    uid = g.user["id"]
    month_ago = ts(utcnow() - timedelta(days=30))
    posts = decorate(query(BASE_SQL + " WHERE l.user_id = ? AND l.status != 'removed' GROUP BY l.id, u.id ORDER BY l.created_at DESC", (uid,)))
    per_look = {r["look_id"]: dict(r) for r in query(
        """SELECT c.look_id, COUNT(*) AS clicks, SUM(i.price) AS value,
                  SUM(CASE WHEN c.created_at >= ? THEN i.price ELSE 0 END) AS value_30
           FROM clicks c JOIN items i ON i.id = c.item_id JOIN looks l ON l.id = c.look_id
           WHERE l.user_id = ? GROUP BY c.look_id""", (month_ago, uid))}
    broken = {r["look_id"]: r["n"] for r in query(
        """SELECT i.look_id, COUNT(*) AS n FROM items i JOIN looks l ON l.id = i.look_id
           WHERE l.user_id = ? AND i.link_status IN ('broken', 'rejected') GROUP BY i.look_id""", (uid,))}
    for p in posts:
        stats = per_look.get(p["id"], {})
        p["clicks"] = stats.get("clicks", 0)
        p["earned"] = earnings(stats.get("value") or 0)
        p["broken"] = broken.get(p["id"], 0)

    by_shop = query(
        """SELECT i.platform, COUNT(*) AS n FROM clicks c JOIN items i ON i.id = c.item_id
           JOIN looks l ON l.id = c.look_id WHERE l.user_id = ? GROUP BY i.platform ORDER BY n DESC""", (uid,))
    total_clicks = sum(r["n"] for r in by_shop)
    month_value = sum((s.get("value_30") or 0) for s in per_look.values())
    saves_total = sum(p["save_count"] for p in posts)
    saves_month = query(
        "SELECT COUNT(*) AS n FROM saves s JOIN looks l ON l.id = s.look_id WHERE l.user_id = ? AND s.created_at >= ?",
        (uid, month_ago), one=True)["n"]

    days = []
    daily = {r["d"]: r["v"] for r in query(
        """SELECT substr(c.created_at, 1, 10) AS d, SUM(i.price) AS v FROM clicks c JOIN items i ON i.id = c.item_id
           JOIN looks l ON l.id = c.look_id WHERE l.user_id = ? AND c.created_at >= ? GROUP BY d""", (uid, month_ago))}
    today = utcnow().date()
    for back in range(29, -1, -1):
        d = today - timedelta(days=back)
        days.append({"date": d, "value": earnings(daily.get(d.isoformat(), 0))})
    peak = max((d["value"] for d in days), default=0) or 1

    return render_template(
        "me.html", posts=posts, by_shop=by_shop, total_clicks=total_clicks,
        month_earnings=earnings(month_value), saves_total=saves_total, saves_month=saves_month,
        drafts=sum(1 for p in posts if p["status"] == "draft"), days=days, peak=peak,
        poster_share=int(current_app.config["POSTER_SHARE"] * 100),
    )


@bp.route("/notifications")
@login_required
def notifications():
    rows = query("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 100", (g.user["id"],))
    execute("UPDATE notifications SET read_at = ? WHERE user_id = ? AND read_at IS NULL", (ts(utcnow()), g.user["id"]))
    return render_template("notifications.html", notes=rows)


@bp.route("/posts")
@login_required
def my_posts():
    """Every look the member posted (drafts too), with Edit and Delete."""
    status = request.args.get("status", "all")
    sql = BASE_SQL + " WHERE l.user_id = ? AND l.status != 'removed'"
    params = [g.user["id"]]
    if status in ("live", "draft", "hidden"):
        sql += " AND l.status = ?"
        params.append(status)
    posts = decorate(query(sql + " GROUP BY l.id, u.id ORDER BY l.updated_at DESC, l.id DESC", params))
    rejected = {r["look_id"]: r["n"] for r in query(
        """SELECT i.look_id, COUNT(*) AS n FROM items i JOIN looks l ON l.id = i.look_id
           WHERE l.user_id = ? AND i.link_status = 'rejected' GROUP BY i.look_id""", (g.user["id"],))}
    for p in posts:
        p["rejected"] = rejected.get(p["id"], 0)
    counts = {r["status"]: r["n"] for r in query(
        "SELECT status, COUNT(*) AS n FROM looks WHERE user_id = ? AND status != 'removed' GROUP BY status", (g.user["id"],))}
    return render_template("my_posts.html", posts=posts, counts=counts, status=status)


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def edit_profile():
    errors = {}
    form = dict(g.user)
    if request.method == "POST":
        form = {k: request.form.get(k, "").strip() for k in ("display_name", "username", "bio", "payout_account")}
        form["username"] = form["username"].lower().lstrip("@")
        if not form["display_name"]:
            errors["display_name"] = "Tell people what to call you."
        if not re.match(r"^[a-z0-9._]{3,20}$", form["username"]):
            errors["username"] = "3–20 characters: a–z, 0–9, dot or underscore."
        elif query("SELECT 1 FROM users WHERE username = ? AND id != ?", (form["username"], g.user["id"]), one=True):
            errors["username"] = "Someone already has this username."
        if not errors:
            execute("UPDATE users SET display_name = ?, username = ?, bio = ?, payout_account = ? WHERE id = ?",
                    (form["display_name"][:40], form["username"], form["bio"][:160], form["payout_account"][:80], g.user["id"]))
            flash("Profile saved.", "success")
            return redirect(url_for("account.me"))
    return render_template("edit_profile.html", form=form, errors=errors)


def qr_data_uri(text):
    img = qrcode.make(text, box_size=6, border=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


@bp.route("/security", methods=["GET", "POST"])
@login_required
def security():
    user = g.user
    action = request.form.get("action") if request.method == "POST" else None

    if action == "enable_2fa":
        secret = session.get("totp_setup")
        code = re.sub(r"\D", "", request.form.get("code", ""))
        if secret and pyotp.TOTP(secret).verify(code, valid_window=1):
            execute("UPDATE users SET totp_secret = ?, totp_enabled = 1 WHERE id = ?", (secret, user["id"]))
            session.pop("totp_setup", None)
            flash("Two-step verification is on. You'll enter a code from Google Authenticator when you log in.", "success")
            return redirect(url_for("account.security"))
        flash("That code didn't match. Scan the QR code again and enter the newest 6 digits.", "danger")

    elif action == "disable_2fa":
        if user["role"] == "admin":
            flash("Admins must keep two-step verification on.", "warning")
        elif pyotp.TOTP(user["totp_secret"]).verify(re.sub(r"\D", "", request.form.get("code", "")), valid_window=1):
            execute("UPDATE users SET totp_secret = NULL, totp_enabled = 0 WHERE id = ?", (user["id"],))
            flash("Two-step verification is off.", "info")
            return redirect(url_for("account.security"))
        else:
            flash("That code didn't work.", "danger")

    elif action == "password":
        current, new = request.form.get("current", ""), request.form.get("new", "")
        if user["password_hash"] and not verify_password(user["password_hash"], current):
            flash("Your current password is wrong.", "danger")
        elif password_problems(new):
            flash("New password needs " + ", ".join(password_problems(new)) + ".", "danger")
        elif new != request.form.get("confirm", ""):
            flash("The two new passwords don't match.", "danger")
        else:
            execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new), user["id"]))
            # Changing the password ends every other session.
            execute("DELETE FROM sessions WHERE user_id = ? AND id_hash != ?", (user["id"], hash_sid(session.sid)))
            flash("Password changed. Other devices were logged out.", "success")
            return redirect(url_for("account.security"))

    elif action == "signout_others":
        execute("DELETE FROM sessions WHERE user_id = ? AND id_hash != ?", (user["id"], hash_sid(session.sid)))
        flash("Logged out of every other device.", "success")
        return redirect(url_for("account.security"))

    user = query("SELECT * FROM users WHERE id = ?", (user["id"],), one=True)
    qr = secret = None
    if not user["totp_enabled"]:
        secret = session.get("totp_setup") or pyotp.random_base32()
        session["totp_setup"] = secret
        uri = pyotp.TOTP(secret).provisioning_uri(name=user["email"], issuer_name="Taenglook")
        qr = qr_data_uri(uri)

    current_hash = hash_sid(session.sid) if session.sid else None
    sessions = [dict(s, current=(s["id_hash"] == current_hash)) for s in query(
        "SELECT id_hash, created_at, last_seen, expires_at, ip, user_agent FROM sessions WHERE user_id = ? ORDER BY last_seen DESC",
        (user["id"],))]
    return render_template("security.html", user=user, qr=qr, secret=secret, sessions=sessions,
                           idle_minutes=int(current_app.permanent_session_lifetime.total_seconds() // 60))
