"""Reading looks with their totals, shops and trust labels."""
import re

from flask import current_app, g

from .db import query

OCCASIONS = ["Formal / wedding", "Concert / themed", "Cafe / hangout", "Date", "Interview", "Work", "Party"]
STYLES = ["Casual", "Minimal", "Street", "Korean", "Sweet", "Y2K", "Vintage", "Sporty", "Smart casual", "Old money"]
MAX_STYLES = 2  # a look can mix two styles; more would make the style filter mean little
GENDERS = {"women": "Women", "men": "Men", "unisex": "Anyone"}  # what a poster picks
SIZES = ["XS", "S", "M", "L", "XL", "Free size"]
SHOPS = ["Shopee", "TikTok Shop", "Lazada"]
BUDGETS = {
    "u500": ("Under ฿500", 0, 499),
    "500-1000": ("฿500–1,000", 500, 1000),
    "1000-1500": ("฿1,000–1,500", 1001, 1500),
    "1500plus": ("฿1,500+", 1501, 10**9),
}
SORTS = {"random": "Random", "saved": "Most saved", "new": "Newest", "low": "Lowest total"}



def occasion_list(value):
    """A look can be for several occasions; they are kept as one comma-separated text."""
    return [o for o in (value or "").split(",") if o]

# Short names used by the swipe page and the phone chips.
SHORT = {"Concert / themed": "Concert", "Cafe / hangout": "Cafe"}

BASE_SQL = """
SELECT l.*, u.username, u.display_name,
       COALESCE(SUM(i.price), 0)                                   AS total,
       COUNT(i.id)                                                 AS pieces,
       SUM(CASE WHEN i.link_status = 'verified' THEN 1 ELSE 0 END) AS verified_count,
       GROUP_CONCAT(DISTINCT i.platform)                           AS platforms,
       (SELECT COUNT(*) FROM saves s WHERE s.look_id = l.id)       AS save_count,
       (SELECT path FROM look_photos p WHERE p.look_id = l.id ORDER BY position LIMIT 1) AS cover
FROM looks l
JOIN users u ON u.id = l.user_id
LEFT JOIN items i ON i.look_id = l.id
"""


def size_label(sizes):
    parts = [s for s in (sizes or "").split(",") if s]
    if not parts:
        return ""
    if parts == ["Free size"]:
        return "Free size"
    order = [s for s in SIZES if s in parts and s != "Free size"]
    if len(order) == 1:
        return order[0]
    return f"{order[0]}–{order[-1]}" if order else "Free size"


def decorate(rows):
    saved = set()
    if g.get("user") and rows:
        ids = [r["id"] for r in rows]
        marks = ",".join("?" * len(ids))
        saved = {
            r["look_id"]
            for r in query(
                f"SELECT look_id FROM saves WHERE user_id = ? AND look_id IN ({marks})",
                [g.user["id"], *ids],
            )
        }
    out = []
    for r in rows:
        d = dict(r)
        d["platform_list"] = sorted((d.get("platforms") or "").split(",")) if d.get("platforms") else []
        d["size_label"] = size_label(d["sizes"])
        d["all_verified"] = d["pieces"] > 0 and d["verified_count"] == d["pieces"]
        d["saved"] = d["id"] in saved
        out.append(d)
    return out


def parse_search(text):
    """'minimal interview outfit under ฿1,000' -> (words, max_budget)."""
    text = (text or "").strip()
    max_budget = None
    m = re.search(r"(?:under|below|ไม่เกิน|ต่ำกว่า|<)\s*฿?\s*([\d,]+)", text, re.I)
    if m:
        max_budget = int(m.group(1).replace(",", ""))
        text = (text[: m.start()] + text[m.end():]).strip()
    stop = {"outfit", "outfits", "look", "looks", "for", "a", "the", "ชุด"}
    words = [w for w in re.split(r"\s+", text) if w and w.lower() not in stop]
    return words, max_budget


def find_looks(filters, limit=48, offset=0, status="live"):
    where = ["l.status = ?"]
    params = [status]
    if status == "live":
        where.append("l.approval = 'approved'")  # posts waiting for an admin stay off the public pages
    having = []

    if filters.get("occasion"):
        where.append("(',' || l.occasion || ',') LIKE ?")
        params.append("%," + filters["occasion"] + ",%")
    if filters.get("gender") in ("women", "men"):
        where.append("l.gender IN (?, 'unisex')")  # looks for anyone show up in both
        params.append(filters["gender"])
    if filters.get("styles"):
        where.append("(%s)" % " OR ".join(["(',' || l.style || ',') LIKE ?"] * len(filters["styles"])))
        params.extend("%," + s + ",%" for s in filters["styles"])
    if filters.get("shops"):
        marks = ",".join("?" * len(filters["shops"]))
        where.append(f"EXISTS (SELECT 1 FROM items x WHERE x.look_id = l.id AND x.platform IN ({marks}))")
        params.extend(filters["shops"])
    for word in filters.get("words", []):
        like = f"%{word}%"
        where.append(
            "(l.title LIKE ? OR l.occasion LIKE ? OR l.style LIKE ? OR "
            "EXISTS (SELECT 1 FROM items y WHERE y.look_id = l.id AND y.name LIKE ?))"
        )
        params.extend([like] * 4)

    lo, hi = None, None
    if filters.get("budget") in BUDGETS:
        _, lo, hi = BUDGETS[filters["budget"]]
    if filters.get("max_budget"):
        hi = min(hi or 10**9, filters["max_budget"])
        lo = lo or 0
    if hi is not None:
        having.append("COALESCE(SUM(i.price), 0) BETWEEN ? AND ?")

    sort = filters.get("sort") if filters.get("sort") in SORTS else "saved"
    order_params = []
    if sort == "random":
        # A shuffle that stays the same for one visit (same seed), so "Show more" adds new looks
        # instead of repeating. Plain arithmetic works the same in PostgreSQL and SQLite.
        order = "((l.id * 7919 + ?) % 10007), l.id"
        order_params = [int(filters.get("seed") or 1)]
    else:
        order = {"saved": "save_count DESC, l.id DESC", "new": "l.created_at DESC, l.id DESC", "low": "total ASC"}[sort]
    sql = BASE_SQL + " WHERE " + " AND ".join(where) + " GROUP BY l.id, u.id"
    hparams = []
    if having:
        sql += " HAVING " + " AND ".join(having)
        if hi is not None:
            hparams = [lo, hi]
    count = query(f"SELECT COUNT(*) AS n FROM ({sql}) AS found", params + hparams, one=True)["n"]
    rows = query(sql + f" ORDER BY {order} LIMIT ? OFFSET ?", params + hparams + order_params + [limit, offset])
    return decorate(rows), count


def get_look(look_id, any_status=False):
    sql = BASE_SQL + " WHERE l.id = ?" + ("" if any_status else " AND l.status = 'live' AND l.approval = 'approved'") + " GROUP BY l.id, u.id"
    row = query(sql, (look_id,), one=True)
    if row is None or row["id"] is None:
        return None
    look = decorate([row])[0]
    look["items"] = [dict(i) for i in query("SELECT * FROM items WHERE look_id = ? ORDER BY position, id", (look_id,))]
    look["photos"] = [p["path"] for p in query("SELECT path FROM look_photos WHERE look_id = ? ORDER BY position", (look_id,))]
    return look


def looks_by_ids(ids):
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    rows = query(BASE_SQL + f" WHERE l.id IN ({marks}) AND l.status = 'live' AND l.approval = 'approved' GROUP BY l.id, u.id", ids)
    by_id = {r["id"]: r for r in decorate(rows)}
    return [by_id[i] for i in ids if i in by_id]


def simulated_earnings(click_value_sum):
    """Clicks x purchase rate x commission. Labelled 'Simulated' everywhere."""
    cfg = current_app.config
    return click_value_sum * cfg["SIM_PURCHASE_RATE"] * cfg["SIM_COMMISSION"]
