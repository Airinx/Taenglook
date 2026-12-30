"""Admin role: moderate posts, verify links, manage users, see earnings."""
from datetime import timedelta

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from .db import audit, execute, query, notify
from .looks import GENDERS, BASE_SQL, decorate
from .affiliate import (SHOPEE_AFFILIATE_HOSTS, convert_lazada_items, host_matches, lazada_ready,
                        sub_ids)
from .security import role_required
from .server_session import ts, utcnow

bp = Blueprint("admin", __name__, url_prefix="/admin")
admin_only = role_required("admin")


def sim(value, share=1.0):
    cfg = current_app.config
    return (value or 0) * cfg["SIM_PURCHASE_RATE"] * cfg["SIM_COMMISSION"] * share


def period_start(period):
    now = utcnow()
    if period == "year":
        return ts(now.replace(month=1, day=1, hour=0, minute=0, second=0))
    return ts(now - timedelta(days=30))


def open_reports(limit=None):
    rows = query(
        """SELECT l.id, l.title, u.username, COUNT(r.id) AS n, MIN(r.created_at) AS oldest,
                  (SELECT reason FROM reports r2 WHERE r2.look_id = l.id AND r2.status = 'open'
                   GROUP BY reason ORDER BY COUNT(*) DESC LIMIT 1) AS top_reason,
                  (SELECT COUNT(*) FROM items i WHERE i.look_id = l.id) AS pieces,
                  (SELECT COUNT(*) FROM items i WHERE i.look_id = l.id AND i.link_status = 'verified') AS verified,
                  (SELECT COUNT(*) FROM items i WHERE i.look_id = l.id AND i.link_status IN ('broken','rejected')) AS broken,
                  l.status
           FROM reports r JOIN looks l ON l.id = r.look_id JOIN users u ON u.id = l.user_id
           WHERE r.status = 'open' GROUP BY l.id, u.id ORDER BY n DESC, oldest ASC""" + (f" LIMIT {int(limit)}" if limit else ""))
    return [dict(r) for r in rows]


def pending_links(limit=None):
    return query(
        """SELECT i.*, l.title AS look_title FROM items i JOIN looks l ON l.id = i.look_id
           WHERE i.link_status = 'unchecked' AND l.status IN ('live', 'hidden')
           ORDER BY i.id""" + (f" LIMIT {int(limit)}" if limit else ""))


@bp.route("/")
@admin_only
def overview():
    period = request.args.get("period", "30d")
    start = period_start(period)
    clicks = query(
        """SELECT i.platform, COUNT(*) AS n, SUM(i.price) AS v FROM clicks c JOIN items i ON i.id = c.item_id
           WHERE c.created_at >= ? GROUP BY i.platform ORDER BY n DESC""", (start,))
    total_clicks = sum(r["n"] for r in clicks)
    total_value = sum(r["v"] or 0 for r in clicks)
    week_ago = ts(utcnow() - timedelta(days=7))
    live = query("SELECT COUNT(*) AS n FROM looks WHERE status = 'live' AND approval = 'approved'", one=True)["n"]
    new_week = query("SELECT COUNT(*) AS n FROM looks WHERE status = 'live' AND created_at >= ?", (week_ago,), one=True)["n"]
    reports = open_reports()
    weeks = []
    now = utcnow()
    for w in range(4, -1, -1):
        a, b = now - timedelta(days=7 * (w + 1)), now - timedelta(days=7 * w)
        v = query("SELECT SUM(i.price) AS v FROM clicks c JOIN items i ON i.id = c.item_id WHERE c.created_at >= ? AND c.created_at < ?",
                  (ts(a), ts(b)), one=True)["v"]
        weeks.append({"label": f"W{5 - w}", "value": sim(v)})
    peak = max(w["value"] for w in weeks) or 1
    return render_template(
        "admin/overview.html", period=period, total=sim(total_value), clicks=clicks,
        total_clicks=total_clicks, live=live, new_week=new_week, reports=reports[:3],
        report_count=len(reports), oldest=min((r["oldest"] for r in reports), default=None),
        pending=pending_looks(3), pending_count=len(pending_looks()), weeks=weeks, peak=peak,
        poster_share=int(current_app.config["POSTER_SHARE"] * 100),
    )


@bp.app_context_processor
def admin_counts():
    if getattr(g, "role", None) != "admin":
        return {}
    return {"pending_approvals": query("SELECT COUNT(*) AS n FROM looks WHERE status = 'live' AND approval = 'pending'", one=True)["n"]}


def pending_looks(limit=None):
    rows = decorate(query(BASE_SQL + " WHERE l.status = 'live' AND l.approval = 'pending' GROUP BY l.id, u.id ORDER BY l.updated_at"
                          + (f" LIMIT {int(limit)}" if limit else "")))
    for r in rows:
        r["items"] = [dict(i) for i in query("SELECT * FROM items WHERE look_id = ? ORDER BY position, id", (r["id"],))]
        r["shopee_waiting"] = sum(1 for i in r["items"] if i["platform"] == "Shopee" and not i["affiliate_url"])
        for i in r["items"]:
            i["no_commission"] = not i["affiliate_url"] and (
                i["platform"] not in ("Shopee", "Lazada")
                or (i["platform"] == "Lazada" and not (i["affiliate_error"] or "").startswith("Couldn't reach")))
        r["no_commission"] = sum(1 for i in r["items"] if i["no_commission"])
    return rows


@bp.route("/approvals")
@admin_only
def approvals():
    return render_template("admin/approvals.html", looks=pending_looks())


@bp.route("/looks/<int:look_id>/approval", methods=["POST"])
@admin_only
def approve(look_id):
    look = query("SELECT * FROM looks WHERE id = ?", (look_id,), one=True)
    if look is None:
        abort(404)
    action = request.form.get("action")
    reason = request.form.get("reason", "").strip()[:500]
    if action == "approve":
        execute("UPDATE looks SET approval = 'approved', approval_reason = '' WHERE id = ?", (look_id,))
        notify(look["user_id"], "look_approved", f"Your look “{look['title']}” was approved and is now on Discover.", "",
               url_for("main.look", look_id=look_id))
        flash(f"“{look['title']}” is approved and live.", "success")
    elif action == "reject":
        if not reason:
            flash("Write a reason so the poster knows what to fix.", "warning")
            return redirect(request.referrer or url_for("admin.approvals"))
        execute("UPDATE looks SET approval = 'rejected', approval_reason = ? WHERE id = ?", (reason, look_id))
        notify(look["user_id"], "look_rejected", f"Your look “{look['title']}” wasn't approved yet.", reason,
               url_for("posts.edit", look_id=look_id))
        flash(f"“{look['title']}” was sent back to the poster with your reason.", "success")
    else:
        abort(400)
    audit(g.user["id"], f"look.{action}", f"look:{look_id}" + (f" reason: {reason}" if reason else ""))
    return redirect(request.referrer or url_for("admin.approvals"))


@bp.route("/reports")
@admin_only
def reports():
    details = {}
    for r in query("""SELECT r.*, u.username AS reporter FROM reports r LEFT JOIN users u ON u.id = r.reporter_id
                      WHERE r.status = 'open' ORDER BY r.created_at"""):
        details.setdefault(r["look_id"], []).append(dict(r))
    return render_template("admin/reports.html", reports=open_reports(), details=details)


@bp.route("/looks/<int:look_id>/moderate", methods=["POST"])
@admin_only
def moderate(look_id):
    action = request.form.get("action")
    look = query("SELECT * FROM looks WHERE id = ?", (look_id,), one=True)
    if look is None:
        abort(404)
    reason = request.form.get("reason", "").strip()[:500]
    if action in ("hide", "remove"):
        verb = "hid" if action == "hide" else "removed"
        notify(look["user_id"], f"look_{action}", f"An admin {verb} your look “{look['title']}”.", reason,
               url_for("posts.edit", look_id=look_id) if action == "hide" else url_for("account.my_posts"))
    if action == "hide":
        execute("UPDATE looks SET status = 'hidden' WHERE id = ?", (look_id,))
        execute("UPDATE reports SET status = 'resolved', resolved_by = ?, resolved_at = datetime('now') WHERE look_id = ? AND status = 'open'", (g.user["id"], look_id))
        flash(f"“{look['title']}” is hidden from the feed.", "success")
    elif action == "remove":
        execute("UPDATE looks SET status = 'removed' WHERE id = ?", (look_id,))
        execute("UPDATE reports SET status = 'resolved', resolved_by = ?, resolved_at = datetime('now') WHERE look_id = ? AND status = 'open'", (g.user["id"], look_id))
        flash(f"“{look['title']}” was removed.", "success")
    elif action == "restore":
        execute("UPDATE looks SET status = 'live' WHERE id = ?", (look_id,))
        flash(f"“{look['title']}” is live again.", "success")
    elif action == "dismiss":
        execute("UPDATE reports SET status = 'dismissed', resolved_by = ?, resolved_at = datetime('now') WHERE look_id = ? AND status = 'open'", (g.user["id"], look_id))
        flash("Reports dismissed. The look stays live.", "info")
    else:
        abort(400)
    audit(g.user["id"], f"look.{action}", f"look:{look_id}")
    return redirect(request.referrer or url_for("admin.reports"))


@bp.route("/posts")
@admin_only
def posts():
    status = request.args.get("status", "live")
    if status not in ("live", "hidden", "removed", "draft"):
        status = "live"
    looks = decorate(query(BASE_SQL + " WHERE l.status = ? GROUP BY l.id, u.id ORDER BY l.created_at DESC LIMIT 200", (status,)))
    counts = {r["status"]: r["n"] for r in query("SELECT status, COUNT(*) AS n FROM looks GROUP BY status")}
    return render_template("admin/posts.html", looks=looks, status=status, counts=counts, genders=GENDERS)


@bp.route("/looks/<int:look_id>/gender", methods=["POST"])
@admin_only
def set_gender(look_id):
    gender = request.form.get("gender")
    look = query("SELECT title FROM looks WHERE id = ?", (look_id,), one=True)
    if look is None or gender not in GENDERS:
        abort(400)
    execute("UPDATE looks SET gender = ? WHERE id = ?", (gender, look_id))
    audit(g.user["id"], f"look.gender.{gender}", f"look:{look_id}")
    flash("Look updated.", "success")
    return redirect(request.referrer or url_for("admin.posts"))


@bp.route("/items/<int:item_id>/link", methods=["POST"])
@admin_only
def set_link(item_id):
    action = request.form.get("action")
    status = {"verify": "verified", "reject": "rejected", "broken": "broken", "reset": "unchecked"}.get(action)
    item = query("""SELECT i.id, i.name, i.look_id, l.title, l.user_id FROM items i JOIN looks l ON l.id = i.look_id
                    WHERE i.id = ?""", (item_id,), one=True)
    if status is None or item is None:
        abort(400)
    reason = request.form.get("reason", "").strip()[:500]
    if action == "reject" and not reason:
        flash("Write a reason so the poster knows what to fix.", "warning")
        return redirect(request.referrer or url_for("admin.posts"))
    execute("UPDATE items SET link_status = ?, reject_reason = ? WHERE id = ?",
            (status, reason if action == "reject" else "", item_id))
    if action == "reject":
        notify(item["user_id"], "link_rejected",
               f"An admin rejected the link for “{item['name']}” in your look “{item['title']}”.",
               reason, url_for("posts.edit", look_id=item["look_id"]))
    audit(g.user["id"], f"link.{action}", f"item:{item_id}" + (f" reason: {reason}" if reason else ""))
    flash(f"Link marked {status}." + (" The poster was told why." if action == "reject" else ""), "success")
    return redirect(request.referrer or url_for("admin.posts"))


@bp.route("/users")
@admin_only
def users():
    q = request.args.get("q", "").strip()
    sql = """SELECT u.*, (SELECT COUNT(*) FROM looks l WHERE l.user_id = u.id AND l.status != 'removed') AS posts
             FROM users u"""
    params = []
    if q:
        sql += " WHERE u.email LIKE ? OR u.username LIKE ? OR u.display_name LIKE ?"
        params = [f"%{q}%"] * 3
    rows = query(sql + " ORDER BY u.created_at DESC LIMIT 200", params)
    return render_template("admin/users.html", users=rows, q=q)


@bp.route("/users/<int:user_id>", methods=["POST"])
@admin_only
def update_user(user_id):
    if user_id == g.user["id"]:
        flash("You can't change your own role or status here.", "warning")
        return redirect(url_for("admin.users"))
    action = request.form.get("action")
    target = query("SELECT * FROM users WHERE id = ?", (user_id,), one=True)
    if target is None:
        abort(404)
    if action == "make_admin":
        execute("UPDATE users SET role = 'admin' WHERE id = ?", (user_id,))
        flash(f"@{target['username']} is now an admin." + (" They must turn on two-step verification before using admin pages."
                                                              if current_app.config["TWO_STEP"] else ""), "success")
    elif action == "make_member":
        execute("UPDATE users SET role = 'member' WHERE id = ?", (user_id,))
        flash(f"@{target['username']} is now a member.", "success")
    elif action == "ban":
        execute("UPDATE users SET status = 'banned' WHERE id = ?", (user_id,))
        execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))  # end their sessions now
        execute("UPDATE looks SET status = 'hidden' WHERE user_id = ? AND status = 'live'", (user_id,))
        flash(f"@{target['username']} is suspended and logged out. Their looks are hidden.", "success")
    elif action == "unban":
        execute("UPDATE users SET status = 'active' WHERE id = ?", (user_id,))
        flash(f"@{target['username']} can log in again. Restore their looks from Posts & links if needed.", "success")
    else:
        abort(400)
    audit(g.user["id"], f"user.{action}", f"user:{user_id}")
    return redirect(url_for("admin.users"))


@bp.route("/earnings")
@admin_only
def earnings():
    share = current_app.config["POSTER_SHARE"]
    rows = query(
        """SELECT l.id, l.title, u.username, COUNT(c.id) AS clicks, SUM(i.price) AS v
           FROM clicks c JOIN items i ON i.id = c.item_id JOIN looks l ON l.id = c.look_id JOIN users u ON u.id = l.user_id
           GROUP BY l.id, u.id ORDER BY v DESC LIMIT 50""")
    looks = [dict(r, total=sim(r["v"]), poster=sim(r["v"], share), site=sim(r["v"], 1 - share)) for r in rows]
    log = query("""SELECT a.*, u.username FROM audit_log a LEFT JOIN users u ON u.id = a.actor_id
                   ORDER BY a.id DESC LIMIT 30""")
    cfg = current_app.config
    return render_template("admin/earnings.html", looks=looks, log=log,
                           rate=int(cfg["SIM_PURCHASE_RATE"] * 100), commission=int(cfg["SIM_COMMISSION"] * 100),
                           poster_share=int(share * 100))


# ------------------------------------------------------------------ affiliate links
AFF_SQL = """SELECT i.*, l.title AS look_title, l.status AS look_status, u.username
             FROM items i JOIN looks l ON l.id = i.look_id JOIN users u ON u.id = l.user_id
             WHERE i.platform = ? AND l.status IN ('live', 'hidden') AND i.link_status != 'rejected'"""


@bp.route("/affiliate")
@admin_only
def affiliate():
    pending_shopee = [dict(r) for r in query(AFF_SQL + " AND (i.affiliate_url IS NULL OR i.affiliate_url = '') ORDER BY CASE WHEN l.approval = 'pending' THEN 0 ELSE 1 END, i.look_id, i.position", ("Shopee",))]
    # Shopee's Custom Link takes up to 5 links and ONE set of Sub_ids per request,
    # so each batch is (part of) one look: Sub_id 1 = look, Sub_id 2 = poster.
    by_look = {}
    for r in pending_shopee:
        by_look.setdefault(r["look_id"], []).append(r)
    batches = []
    for look_id, rows in by_look.items():
        sub1, sub2 = sub_ids(look_id, rows[0]["username"])
        for i in range(0, len(rows), 5):
            batches.append({"look_id": look_id, "title": rows[0]["look_title"], "sub1": sub1, "sub2": sub2,
                            "items": rows[i:i + 5]})
    lazada = [dict(r) for r in query(AFF_SQL + " ORDER BY (i.affiliate_url IS NULL OR i.affiliate_url = '') DESC, i.look_id", ("Lazada",))]
    done_shopee = query(AFF_SQL + " AND i.affiliate_url != '' ORDER BY i.look_id DESC LIMIT 50", ("Shopee",))
    counts = {r["platform"]: (r["done"], r["total"]) for r in query(
        """SELECT i.platform, SUM(CASE WHEN i.affiliate_url != '' THEN 1 ELSE 0 END) AS done, COUNT(*) AS total
           FROM items i JOIN looks l ON l.id = i.look_id WHERE l.status IN ('live','hidden') GROUP BY i.platform""")}
    return render_template("admin/affiliate.html", batches=batches, pending_count=len(pending_shopee),
                           lazada=lazada, done_shopee=done_shopee, counts=counts, lazada_ready=lazada_ready(),
                           custom_link_url=current_app.config["SHOPEE_CUSTOM_LINK_URL"])


@bp.route("/affiliate/shopee", methods=["POST"])
@admin_only
def affiliate_shopee_save():
    saved, bad = 0, []
    for key, value in request.form.items():
        if not key.startswith("aff_") or not value.strip():
            continue
        item_id = key[4:]
        if not item_id.isdigit():
            continue
        link = value.strip()
        if not host_matches(link, SHOPEE_AFFILIATE_HOSTS):
            bad.append(item_id)
            continue
        execute("UPDATE items SET affiliate_url = ?, affiliate_source = 'manual', affiliate_error = '' WHERE id = ? AND platform = 'Shopee'",
                (link[:500], int(item_id)))
        saved += 1
    if saved:
        audit(g.user["id"], "affiliate.shopee_save", f"{saved} items")
        flash(f"Saved {saved} Shopee affiliate link{'s' if saved != 1 else ''}. Shop buttons now use them.", "success")
    if bad:
        flash(f"{len(bad)} link{'s' if len(bad) != 1 else ''} weren't Shopee links (they must start with https://s.shopee.co.th/ or https://shopee.co.th/), so they weren't saved.", "danger")
    if not saved and not bad:
        flash("Paste at least one affiliate link first.", "info")
    return redirect(url_for("admin.affiliate"))


@bp.route("/affiliate/<int:item_id>/clear", methods=["POST"])
@admin_only
def affiliate_clear(item_id):
    execute("UPDATE items SET affiliate_url = NULL, affiliate_source = '', affiliate_error = '' WHERE id = ?", (item_id,))
    audit(g.user["id"], "affiliate.clear", f"item:{item_id}")
    flash("Affiliate link removed. The Shop button uses the normal link again.", "info")
    return redirect(url_for("admin.affiliate"))


@bp.route("/affiliate/lazada/prices", methods=["POST"])
@admin_only
def affiliate_lazada_prices():
    from .affiliate import refresh_lazada_prices

    if not lazada_ready():
        flash("Lazada API isn't set up.", "warning")
    else:
        checked, changed = refresh_lazada_prices()
        audit(g.user["id"], "affiliate.lazada_prices", f"{checked} checked, {changed} changed")
        flash(f"Lazada prices checked: {checked}, changed: {changed}.", "success")
    return redirect(url_for("admin.affiliate"))


@bp.route("/affiliate/lazada", methods=["POST"])
@admin_only
def affiliate_lazada_convert():
    if not lazada_ready():
        flash("Lazada API isn't set up: add LAZADA_APP_KEY, LAZADA_APP_SECRET and LAZADA_USER_TOKEN, then restart.", "warning")
        return redirect(url_for("admin.affiliate"))
    only = request.form.get("item_id")
    rows = query(AFF_SQL + (" AND i.id = ?" if only else " AND (i.affiliate_url IS NULL OR i.affiliate_url = '') LIMIT 40"),
                 ("Lazada", int(only)) if only else ("Lazada",))
    ok, failed = convert_lazada_items(rows)
    audit(g.user["id"], "affiliate.lazada_convert", f"{ok} ok, {failed} failed")
    flash(f"Lazada: converted {ok}, failed {failed}." + (" See the reason next to each failed link." if failed else ""),
          "success" if ok and not failed else ("warning" if ok else "danger"))
    return redirect(url_for("admin.affiliate"))


# ------------------------------------------------------------------ database viewer (read-only)
DB_TABLES = ["users", "looks", "look_photos", "items", "saves", "clicks", "reports", "audit_log", "sessions"]
# Never shown, even to admins: hashes, secrets and session contents.
HIDDEN = {"password_hash", "totp_secret", "id_hash", "data", "payout_account"}


@bp.route("/database")
@bp.route("/database/<table>")
@admin_only
def database(table=None):
    from .db import is_postgres

    engine = "PostgreSQL" if is_postgres(current_app.config["DATABASE_URL"]) else "SQLite"
    counts = {t: query(f"SELECT COUNT(*) AS n FROM {t}", one=True)["n"] for t in DB_TABLES}
    rows, columns, page, pages = [], [], 1, 1
    if table is not None:
        if table not in DB_TABLES:
            abort(404)
        per = 50
        pages = max(1, -(-counts[table] // per))
        page = min(max(1, request.args.get("page", 1, type=int)), pages)
        order = "created_at DESC" if table in ("saves", "sessions") else "id DESC"
        raw = query(f"SELECT * FROM {table} ORDER BY {order} LIMIT ? OFFSET ?", (per, (page - 1) * per))
        if raw:
            columns = list(dict(raw[0]).keys())
        rows = [{c: ("•••• hidden" if c in HIDDEN and r[c] else r[c]) for c in columns} for r in raw]
    return render_template("admin/database.html", engine=engine, counts=counts, table=table,
                           columns=columns, rows=rows, page=page, pages=pages)
