"""Pages every role can use: feed, look, shop links, saved, swipe, compare."""
import secrets
from flask import (Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request,
                   session, url_for)

from .db import execute, query
from .looks import (BUDGETS, GENDERS, OCCASIONS, SHOPS, SHORT, SORTS, STYLES, find_looks, get_look,
                    looks_by_ids, occasion_list, parse_search)
from .security import detect_platform, login_required

bp = Blueprint("main", __name__)

PAGE = 24
FEATURED = 8  # looks that take turns on the retro home page
REPORT_REASONS = [
    "Photo doesn't match the items",
    "A link is broken or looks unsafe",
    "Wrong price or size",
    "Inappropriate content",
    "Something else",
]


def wants_json():
    return request.is_json or request.accept_mimetypes.best == "application/json"


def read_filters(args):
    words, max_budget = parse_search(args.get("q", ""))
    return {
        "occasion": args.get("occasion") if args.get("occasion") in OCCASIONS else None,
        "gender": args.get("gender") if args.get("gender") in ("women", "men") else None,
        "styles": [s for s in args.getlist("style") if s in STYLES],
        "budget": args.get("budget") if args.get("budget") in BUDGETS else None,
        "shops": [s for s in args.getlist("shop") if s in SHOPS],

        "sort": args.get("sort") if args.get("sort") in SORTS else "random",
        "seed": args.get("seed", type=int) or 0,
        "q": args.get("q", "").strip()[:80],
        "words": words,
        "max_budget": max_budget,
    }


def active_chips(f):
    """Each chip shows one filter and links to the same feed without it."""
    base = {k: v for k, v in request.args.lists() if k != "page"}

    def without(key, value=None):
        params = {k: list(v) for k, v in base.items()}
        if value is None:
            params.pop(key, None)
        else:
            params[key] = [v for v in params.get(key, []) if v != value]
        return url_for("main.feed", **params)

    chips = []
    if f["occasion"]:
        chips.append((f["occasion"], without("occasion")))
    if f["gender"]:
        chips.append((GENDERS[f["gender"]], without("gender")))
    for s in f["styles"]:
        chips.append((s, without("style", s)))
    if f["budget"]:
        chips.append((BUDGETS[f["budget"]][0], without("budget")))
    for s in f["shops"]:
        chips.append((s, without("shop", s)))
    if f["q"]:
        chips.append((f"“{f['q']}”", without("q")))
    return chips


@bp.route("/")
def feed():
    f = read_filters(request.args)
    page = max(1, min(request.args.get("page", 1, type=int), 20))
    if f["sort"] == "random" and not f["seed"]:
        f["seed"] = secrets.randbelow(10006) + 1  # new shuffle on every fresh visit
    per_page = 200 if current_app.config["PREVIEW_MODE"] else PAGE
    looks, count = find_looks(f, limit=per_page * page)
    more_args = {k: v for k, v in request.args.lists()}
    more_args["page"] = [str(page + 1)]
    if f["sort"] == "random":
        more_args["seed"] = [str(f["seed"])]
    # Retro theme: the plain home page opens on a "desktop" that takes turns showing a few looks with their shop links.
    featured = []
    if current_app.config["SITE_THEME"] != "classic" and looks and page == 1 and not active_chips(f) and "sort" not in request.args:
        featured = [get_look(l["id"]) for l in looks[:FEATURED]]
    return render_template(
        "feed.html", looks=looks, count=count, f=f, chips=active_chips(f), featured=featured,
        occasions=OCCASIONS, genders=GENDERS, styles=STYLES, budgets=BUDGETS, shops=SHOPS, sorts=SORTS,
        short=SHORT, more_url=url_for("main.feed", **more_args) if count > len(looks) else None,
    )


@bp.route("/looks/<int:look_id>")
def look(look_id):
    item = get_look(look_id, any_status=True)
    if item is None:
        abort(404)
    is_owner = g.user and g.user["id"] == item["user_id"]
    if (item["status"] != "live" or item["approval"] != "approved") and not (is_owner or g.role == "admin"):
        abort(404)
    more = [l for l in find_looks({"occasion": (occasion_list(item["occasion"]) or [None])[0]}, limit=5)[0] if l["id"] != look_id][:4]
    return render_template("look.html", genders=GENDERS, look=item, more=more, reasons=REPORT_REASONS, is_owner=is_owner)


@bp.route("/go/<int:item_id>")
def go(item_id):
    """Every shop link goes through here: we count the click, then send people
    only to the link stored for that item, and only if it is a shop we know."""
    item = query(
        "SELECT i.*, l.status AS look_status FROM items i JOIN looks l ON l.id = i.look_id WHERE i.id = ?",
        (item_id,), one=True,
    )
    if item is None or item["look_status"] != "live":
        abort(404)
    if item["link_status"] == "rejected" or detect_platform(item["url"]) is None:
        return render_template("blocked_link.html", item=item), 410
    execute("INSERT INTO clicks (item_id, look_id, user_id) VALUES (?, ?, ?)",
            (item["id"], item["look_id"], g.user["id"] if g.user else None))
    target = item["url"]
    aff = item["affiliate_url"] or ""
    if aff and detect_platform(aff) == item["platform"]:
        target = aff  # the site's own affiliate link
    return redirect(target, code=302)


@bp.route("/looks/<int:look_id>/save", methods=["POST"])
def toggle_save(look_id):
    if g.user is None:
        if wants_json():
            return jsonify(error="login_required"), 401
        flash("Log in to save this look.", "info")
        return redirect(url_for("auth.login", next=url_for("main.look", look_id=look_id)))
    if query("SELECT 1 FROM looks WHERE id = ? AND status = 'live' AND approval = 'approved'", (look_id,), one=True) is None:
        abort(404)
    exists = query("SELECT 1 FROM saves WHERE user_id = ? AND look_id = ?", (g.user["id"], look_id), one=True)
    if exists:
        execute("DELETE FROM saves WHERE user_id = ? AND look_id = ?", (g.user["id"], look_id))
    else:
        execute("INSERT INTO saves (user_id, look_id) VALUES (?, ?)", (g.user["id"], look_id))
    if wants_json():
        return jsonify(saved=not exists)
    return redirect(request.referrer or url_for("main.look", look_id=look_id))


@bp.route("/looks/<int:look_id>/report", methods=["POST"])
@login_required
def report(look_id):
    if query("SELECT 1 FROM looks WHERE id = ? AND status = 'live' AND approval = 'approved'", (look_id,), one=True) is None:
        abort(404)
    reason = request.form.get("reason")
    if reason not in REPORT_REASONS:
        flash("Pick a reason for the report.", "danger")
        return redirect(url_for("main.look", look_id=look_id) + "#report")
    already = query("SELECT 1 FROM reports WHERE look_id = ? AND reporter_id = ? AND status = 'open'",
                    (look_id, g.user["id"]), one=True)
    if not already:
        execute("INSERT INTO reports (look_id, reporter_id, reason, details) VALUES (?, ?, ?, ?)",
                (look_id, g.user["id"], reason, request.form.get("details", "").strip()[:500]))
    flash("Thanks. Your report went to the admin team.", "success")
    return redirect(url_for("main.look", look_id=look_id))


@bp.route("/saved")
@login_required
def saved():
    occasion = request.args.get("occasion")
    rows = query("SELECT look_id FROM saves WHERE user_id = ? ORDER BY created_at DESC", (g.user["id"],))
    looks = looks_by_ids([r["look_id"] for r in rows])
    counts = {}
    for l in looks:
        for o in occasion_list(l["occasion"]):
            counts[o] = counts.get(o, 0) + 1
    shown = [l for l in looks if not occasion or occasion in occasion_list(l["occasion"])]
    return render_template("saved.html", looks=shown, total=len(looks), counts=counts,
                           occasion=occasion, short=SHORT, selecting=request.args.get("select") == "1")


@bp.route("/compare")
def compare():
    try:
        ids = [int(x) for x in request.args.get("ids", "").split(",") if x.strip()][:4]
    except ValueError:
        ids = []
    looks = looks_by_ids(list(dict.fromkeys(ids)))
    if len(looks) < 2:
        flash("Pick at least 2 looks to compare.", "info")
        return redirect(url_for("main.saved") if g.user else url_for("main.feed"))
    sort = request.args.get("sort", "low")
    if sort == "low":
        looks.sort(key=lambda l: l["total"])
    shared = set(OCCASIONS)
    for l in looks:
        shared &= set(occasion_list(l["occasion"]))
    occasions = shared if len(shared) == 1 else set()
    return render_template("compare.html", looks=looks, sort=sort,
                           heading=occasions.pop() if len(occasions) == 1 else "Mixed occasions",
                           from_swipe=request.args.get("from") == "swipe")


@bp.route("/compare/save", methods=["POST"])
@login_required
def compare_save():
    kept = [int(x) for x in request.form.getlist("keep") if x.isdigit()][:4]
    for look_id in kept:
        if query("SELECT 1 FROM looks WHERE id = ? AND status = 'live' AND approval = 'approved'", (look_id,), one=True):
            execute("INSERT INTO saves (user_id, look_id) VALUES (?, ?) ON CONFLICT DO NOTHING", (g.user["id"], look_id))
    session.pop("swipe", None)
    flash(f"Saved {len(kept)} look{'s' if len(kept) != 1 else ''}.", "success")
    return redirect(url_for("main.saved"))


# ------------------------------------------------------------------ swipe
SWIPE_BUDGETS = {"any": ("Any", None), "500": ("≤ ฿500", 500), "1000": ("≤ ฿1,000", 1000), "1500": ("≤ ฿1,500", 1500)}


@bp.route("/swipe")
def swipe_start():
    rows = query("SELECT occasion FROM looks WHERE status = 'live' AND approval = 'approved'")
    counts = {}
    for r in rows:
        for o in occasion_list(r["occasion"]):
            counts[o] = counts.get(o, 0) + 1
    return render_template("swipe_start.html", occasions=OCCASIONS, counts=counts, total=len(rows), short=SHORT, genders=GENDERS,
                           budgets=SWIPE_BUDGETS)


@bp.route("/swipe/deck")
def swipe_deck():  # guests can swipe too; saving needs an account
    occasion = request.args.get("occasion")
    if occasion not in OCCASIONS and occasion != "all":
        return redirect(url_for("main.swipe_start"))
    budget_key = request.args.get("budget", "any")
    budget = SWIPE_BUDGETS.get(budget_key, SWIPE_BUDGETS["any"])
    looks, _ = find_looks({"occasion": None if occasion == "all" else occasion, "gender": request.args.get("gender"), "max_budget": budget[1], "sort": "saved"}, limit=40)

    state = session.get("swipe")
    if not state or state.get("occasion") != occasion:
        state = {"occasion": occasion, "liked": [], "history": []}
        session["swipe"] = state
    liked = looks_by_ids(state["liked"])
    deck = [{
        "id": l["id"], "title": l["title"], "total": l["total"], "pieces": l["pieces"],
        "size": l["size_label"], "shops": ", ".join(l["platform_list"]), "cover": l["cover"],
        "url": url_for("main.look", look_id=l["id"]),
    } for l in looks if l["id"] not in state["liked"]]
    return render_template("swipe_deck.html", occasion=occasion, short=SHORT, deck=deck, liked=liked,
                           budget_label=budget[0], budget_key=budget_key, total=len(looks))


@bp.route("/api/swipe", methods=["POST"])
def swipe_api():
    data = request.get_json(silent=True) or {}
    action = data.get("action")
    state = session.get("swipe") or {"occasion": None, "liked": [], "history": []}
    if action in ("like", "skip"):
        look_id = int(data.get("look_id", 0))
        if action == "like" and look_id not in state["liked"]:
            state["liked"].append(look_id)
        state["history"].append([action, look_id])
        state["history"] = state["history"][-50:]
    elif action == "undo" and state["history"]:
        last_action, look_id = state["history"].pop()
        if last_action == "like" and look_id in state["liked"]:
            state["liked"].remove(look_id)
    session["swipe"] = state
    liked = looks_by_ids(state["liked"])
    return jsonify(liked=[{"id": l["id"], "title": l["title"], "total": l["total"], "cover": l["cover"]}
                          for l in liked])
