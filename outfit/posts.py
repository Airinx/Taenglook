"""Members post, edit and delete their own looks."""
import re
import secrets
from pathlib import Path

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template, request,
                   send_from_directory, session, url_for)
from PIL import Image, ImageOps, UnidentifiedImageError

from .db import execute, get_db, query
from .looks import GENDERS, MAX_STYLES, OCCASIONS, SIZES, STYLES, get_look, occasion_list
from .affiliate import convert_look, is_short_link
from .security import detect_platform, login_required, safe_next
from .server_session import ts, utcnow

bp = Blueprint("posts", __name__)

MAX_PHOTOS = 3
MAX_PIECES = 8
MAX_PHOTO_BYTES = 12 * 1024 * 1024  # phone photos are often 5-10 MB


@bp.route("/uploads/<path:name>")
def upload(name):
    return send_from_directory(current_app.config["UPLOAD_DIR"], name, max_age=86400)


def save_photo(file_storage):
    """Re-encode every upload as JPEG: this checks it really is an image and
    strips hidden data such as GPS location from the phone's EXIF."""
    data = file_storage.read()
    if len(data) > MAX_PHOTO_BYTES:
        raise ValueError("Each photo must be under 12 MB.")
    from io import BytesIO

    try:
        img = Image.open(BytesIO(data))
        img = ImageOps.exif_transpose(img).convert("RGB")
    except (UnidentifiedImageError, OSError):
        raise ValueError("That file isn't a JPG, PNG or WebP photo. On iPhone, set Camera > Formats to Most Compatible.")
    img.thumbnail((1200, 1600))
    name = secrets.token_hex(12) + ".jpg"
    img.save(Path(current_app.config["UPLOAD_DIR"]) / name, "JPEG", quality=85)
    return url_for("posts.upload", name=name)


def read_form():
    f = request.form
    pieces = []
    names, urls, prices = f.getlist("item_name"), f.getlist("item_url"), f.getlist("item_price")
    sizes, fits, ids = f.getlist("item_size"), f.getlist("item_fit"), f.getlist("item_id")
    for i in range(min(len(names), MAX_PIECES)):
        if not (names[i].strip() or urls[i].strip()):
            continue
        pieces.append({
            "id": ids[i] if i < len(ids) else "",
            "name": names[i].strip()[:80],
            "url": urls[i].strip()[:3000],  # long Thai product links are shortened in resolve_pieces()
            "price": prices[i].strip() if i < len(prices) else "",
            "size": (sizes[i] if i < len(sizes) else "").strip()[:20],
            "fit_note": (fits[i] if i < len(fits) else "").strip()[:60],
        })
    return {
        "title": f.get("title", "").strip()[:60],
        "occasions": [o for o in OCCASIONS if o in f.getlist("occasion")],
        "gender": f.get("gender", ""),
        "styles": [s for s in STYLES if s in f.getlist("style")],
        "sizes": [],  # filled from the pieces' sizes in sizes_from_pieces()
        "pieces": pieces,
        "keep_photos": f.getlist("keep_photo"),
        "confirm": f.get("confirm") == "1",
    }


def validate(form, posting, photo_count):
    errors = {}
    if not form["title"]:
        errors["title"] = "Give the look a short name."
    if not form["occasions"]:
        errors["occasion"] = "Pick at least one occasion."
    if form["gender"] not in GENDERS:
        errors["gender"] = "Pick who this look is for."
    if not 1 <= len(form["styles"]) <= MAX_STYLES:
        errors["style"] = "Pick one or two styles."
    if not form["pieces"]:
        errors["pieces"] = "Add at least one piece with its shop link."
    for i, p in enumerate(form["pieces"]):
        p["platform"] = detect_platform(p["url"])
        if not p["name"]:
            errors[f"piece{i}"] = "Name this piece."
        elif not p["platform"]:
            errors[f"piece{i}"] = "This link doesn't open a shop item (Shopee, TikTok Shop or Lazada)."
        elif is_short_link(p["url"]):
            errors[f"piece{i}"] = ("We couldn't open this short link. Open the item in the shop and copy its "
                                   "full address instead.")
        else:
            try:
                price = int(str(p["price"]).replace(",", "").replace("฿", ""))
                if not 1 <= price <= 100000:
                    raise ValueError
                p["price"] = price
            except ValueError:
                errors[f"piece{i}"] = "Price must be a number in baht, 1 to 100,000."
    if posting:
        if photo_count == 0:
            errors["photos"] = "Add at least one full-body photo."
        if not form["confirm"]:
            errors["confirm"] = "Please confirm the photo is yours and the links are real."
    return errors


def store(form, look_id, status, new_photos):
    db = get_db()
    sizes = ",".join(sizes_from_pieces(form["pieces"]))
    occasion = ",".join(form["occasions"])
    style = ",".join(form["styles"])
    if look_id is None:
        cur = db.execute(
            "INSERT INTO looks (user_id, title, occasion, gender, style, sizes, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (g.user["id"], form["title"], occasion, form["gender"], style, sizes, status),
        )
        look_id = cur.lastrowid
        old_items = {}
    else:
        db.execute(
            "UPDATE looks SET title = ?, occasion = ?, gender = ?, style = ?, sizes = ?, status = ?, updated_at = datetime('now') WHERE id = ?",
            (form["title"], occasion, form["gender"], style, sizes, status, look_id),
        )
        old_items = {str(r["id"]): dict(r) for r in db.execute("SELECT * FROM items WHERE look_id = ?", (look_id,))}

    kept_ids = set()
    form["_links_changed"] = False
    for pos, p in enumerate(form["pieces"]):
        old = old_items.get(p["id"])
        if old:
            same = old["url"] == p["url"]
            if not same:
                form["_links_changed"] = True
            link_status = old["link_status"] if same else "unchecked"
            db.execute(
                "UPDATE items SET name=?, platform=?, url=?, price=?, size=?, fit_note=?, link_status=?, position=?, "
                "affiliate_url=?, affiliate_source=?, affiliate_error=?, reject_reason=? WHERE id=?",
                (p["name"], p["platform"], p["url"], p["price"], p["size"], p["fit_note"], link_status, pos,
                 old["affiliate_url"] if same else None, old["affiliate_source"] if same else "", "",
                 old["reject_reason"] if same else "", old["id"]),  # new link: back in the admin's queue
            )
            kept_ids.add(p["id"])
        else:
            form["_links_changed"] = True
            db.execute(
                "INSERT INTO items (look_id, name, platform, url, price, size, fit_note, position) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (look_id, p["name"], p["platform"], p["url"], p["price"], p["size"], p["fit_note"], pos),
            )
    for old_id in set(old_items) - kept_ids:
        db.execute("DELETE FROM items WHERE id = ?", (old_id,))

    keep = form["keep_photos"]  # already checked in handle(): this look's photos or this user's pending uploads
    db.execute("DELETE FROM look_photos WHERE look_id = ?", (look_id,))
    for pos, path in enumerate((keep + new_photos)[:MAX_PHOTOS]):
        db.execute("INSERT INTO look_photos (look_id, path, position) VALUES (?, ?, ?)", (look_id, path, pos))
    db.commit()
    return look_id


def sizes_from_pieces(pieces):
    """The look's sizes (shown on its card) come from what posters type in each piece's Size box."""
    found = set()
    for p in pieces:
        text = (p.get("size") or "").upper().replace("FREESIZE", "FREE SIZE")
        if "FREE" in text or "ONE SIZE" in text:
            found.add("Free size")
        for s in ("XS", "S", "M", "L", "XL"):
            if re.search(rf"(?<![A-Z]){s}(?![A-Z])", text):
                found.add(s)
    return [s for s in SIZES if s in found]


def resolve_pieces(form):
    """Open short share links (th.shp.ee, s.lazada.co.th, vt.tiktok.com) and trim long links
    (Thai product names, tracking) down to the plain product link."""
    from .affiliate import clean_product_url, is_short_link, resolve_link

    errors = {}
    for i, p in enumerate(form["pieces"]):
        url = p["url"]
        if url and not url.lower().startswith(("http://", "https://")):
            url = "https://" + url
        if url and is_short_link(url):
            full, err = resolve_link(url)
            if full:
                p["url"] = full
            else:
                errors[f"piece{i}"] = err
                continue
        elif url:
            p["url"] = url
        clean = clean_product_url(p["url"]) if p["url"] else None
        if clean:
            p["url"] = clean
        elif len(p["url"]) > 500:
            errors[f"piece{i}"] = "This link is too long. Open the item in the shop and copy its address again."
    return errors


def handle(look=None):
    form = read_form()
    short_errors = resolve_pieces(form)
    posting = request.form.get("action") != "draft"
    files = [f for f in request.files.getlist("photos") if f and f.filename]
    existing = look["photos"] if look else []
    # Photos uploaded on an earlier try of this form (it had an error) are kept,
    # so nobody has to pick the same photo again.
    pending = session.get("pending_photos", [])
    kept = [p for p in existing + pending if p in form["keep_photos"]]
    kept = list(dict.fromkeys(kept))
    errors = {}
    if len(kept) + len(files) > MAX_PHOTOS:
        errors["photos"] = f"Up to {MAX_PHOTOS} photos. Untick one to add another."
    new_photos = []
    if not errors:
        try:
            for f in files:
                new_photos.append(save_photo(f))
        except ValueError as e:
            errors["photos"] = str(e)
    errors.update(validate(form, posting, len(kept) + len(new_photos)))
    errors.update(short_errors)
    if errors:
        if new_photos:
            session["pending_photos"] = (pending + new_photos)[-12:]
        form["keep_photos"] = kept + new_photos
        form["pending_photos"] = [p for p in form["keep_photos"] if p not in existing]
        return None, form, errors
    session.pop("pending_photos", None)
    status = "live" if posting else "draft"
    if look and look["status"] == "hidden":
        status = "hidden"  # an admin hid it; editing must not bring it back by itself
    form["keep_photos"] = kept
    look_id = store(form, look["id"] if look else None, status, new_photos)
    convert_look(look_id)  # Lazada: automatic. Shopee waits for an admin.
    if status == "live":
        form["_approval"] = decide_approval(look_id, look["approval"] if look else None, form["_links_changed"])
    return look_id, form, {}


def decide_approval(look_id, previous, links_changed):
    """Live straight away when every link became our affiliate link automatically (Lazada).
    Any other link (Shopee, TikTok Shop, or a Lazada link that didn't convert) waits for an admin."""
    db = get_db()
    manual = db.execute(
        """SELECT COUNT(*) AS n FROM items WHERE look_id = ?
           AND NOT (platform = 'Lazada' AND affiliate_url IS NOT NULL AND affiliate_url <> '')""", (look_id,)).fetchone()["n"]
    if not manual:
        approval = "approved"
    elif previous == "approved" and not links_changed:
        approval = "approved"  # already approved; only the text or photos changed
    else:
        approval = "pending"
    db.execute("UPDATE looks SET approval = ?, approval_reason = CASE WHEN ? = 'pending' THEN '' ELSE approval_reason END WHERE id = ?",
               (approval, approval, look_id))
    db.commit()
    return approval


def flash_posted(approval, edited=False):
    if approval == "pending":
        flash("Thanks! An admin will check this look's links before it shows on Discover. We'll tell you under the bell.", "info")
    else:
        flash("Look updated." if edited else "Your look is live.", "success")


def blank_form():
    return {"title": "", "occasions": [], "gender": "", "styles": [], "sizes": [], "confirm": False,
            "pieces": [{"id": "", "name": "", "url": "", "price": "", "size": "", "fit_note": ""}],
            "keep_photos": [], "pending_photos": []}


def policy_ok():
    return (g.user["policy_version"] or 0) >= current_app.config["POLICY_VERSION"]


@bp.route("/policy")
def policy():
    return render_template("policy.html", next=safe_next(request.args.get("next")),
                           accepted=bool(g.user) and policy_ok(), share=current_app.config["POSTER_SHARE"],
                           version=current_app.config["POLICY_VERSION"])


@bp.route("/policy/accept", methods=["POST"])
@login_required
def policy_accept():
    if request.form.get("agree") != "1":
        flash("Tick the box to say you agree, or go back to browsing.", "warning")
        return redirect(url_for("posts.policy", next=request.form.get("next")))
    execute("UPDATE users SET policy_version = ?, policy_accepted_at = ? WHERE id = ?",
            (current_app.config["POLICY_VERSION"], ts(utcnow()), g.user["id"]))
    flash("Thanks! You can post looks now.", "success")
    return redirect(safe_next(request.form.get("next")) or url_for("posts.new"))


@bp.route("/api/lookup-price", methods=["POST"])
@login_required
def lookup_price():
    """Post form: fill the price (and name) when a member pastes a Lazada link."""
    from .affiliate import (clean_product_url, is_short_link, lazada_product_id, lazada_product_info, lazada_ready,
                            resolve_link)

    url = ((request.get_json(silent=True) or {}).get("url") or "").strip()[:3000]
    if url and not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    platform = detect_platform(url)
    if not platform:
        return {"ok": False, "reason": "not_supported"}
    resolved = None
    if is_short_link(url):
        full, err = resolve_link(url)
        if not full:
            return {"ok": False, "reason": "short_link", "message": err, "platform": platform}
        resolved = url = full
    clean = clean_product_url(url)
    if clean and clean != url:
        resolved = url = clean
    out = {"platform": platform, "url": resolved}
    if platform != "Lazada":
        return {"ok": False, "reason": "no_price", **out}
    if not lazada_ready():
        return {"ok": False, "reason": "not_set_up", **out}
    pid = lazada_product_id(url)
    info, err = lazada_product_info(pid) if pid else (None, "no product id")
    if not info:
        return {"ok": False, "reason": "not_found", "message": err, **out}
    return {"ok": True, **out, **info}


@bp.route("/post", methods=["GET", "POST"])
@login_required
def new():
    if not policy_ok():
        # First post: the member must read and accept how earnings are shared.
        return redirect(url_for("posts.policy", next=url_for("posts.new")))
    if request.method == "POST":
        look_id, form, errors = handle()
        if look_id:
            if request.form.get("action") == "draft":
                flash("Draft saved. Only you can see it.", "success")
                return redirect(url_for("account.my_posts"))
            flash_posted(form.get("_approval"))
            return redirect(url_for("main.look", look_id=look_id))
        return render_template("post_form.html", form=form, errors=errors, look=None,
                               occasions=OCCASIONS, genders=GENDERS, styles=STYLES, sizes=SIZES), 400
    return render_template("post_form.html", form=blank_form(), errors={}, look=None,
                           occasions=OCCASIONS, genders=GENDERS, styles=STYLES, sizes=SIZES)


def own_look(look_id):
    look = get_look(look_id, any_status=True)
    if look is None or look["status"] == "removed":
        abort(404)
    if look["user_id"] != g.user["id"]:
        abort(403)  # only the poster can edit; admins hide or remove instead
    return look


@bp.route("/looks/<int:look_id>/edit", methods=["GET", "POST"])
@login_required
def edit(look_id):
    look = own_look(look_id)
    if request.method == "POST":
        saved_id, form, errors = handle(look)
        if saved_id:
            if request.form.get("action") == "draft":
                flash("Draft saved. Only you can see it.", "success")
            else:
                flash_posted(form.get("_approval"), edited=True)
            return redirect(url_for("main.look", look_id=look_id) if request.form.get("action") != "draft"
                            else url_for("account.my_posts"))
        return render_template("post_form.html", form=form, errors=errors, look=look,
                               occasions=OCCASIONS, genders=GENDERS, styles=STYLES, sizes=SIZES), 400
    form = {
        "title": look["title"], "occasions": occasion_list(look["occasion"]), "gender": look["gender"], "styles": occasion_list(look["style"]),
        "sizes": [s for s in look["sizes"].split(",") if s], "confirm": True,
        "pieces": [{**i, "id": str(i["id"])} for i in look["items"]], "keep_photos": look["photos"],
    }
    return render_template("post_form.html", form=form, errors={}, look=look,
                           occasions=OCCASIONS, genders=GENDERS, styles=STYLES, sizes=SIZES)


@bp.route("/looks/<int:look_id>/delete", methods=["POST"])
@login_required
def delete(look_id):
    own_look(look_id)
    execute("DELETE FROM looks WHERE id = ?", (look_id,))
    flash("Look deleted.", "info")
    return redirect(url_for("account.my_posts"))
