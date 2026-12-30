"""Turning shop links into the site's own affiliate links.

* Lazada: automatic, through the Lazada Affiliate Open API (/marketing/getlink).
* Shopee: by hand. Shopee's Open API needs 1,000+ sales a month, so an admin
  converts links in Shopee Affiliate > Custom Link and pastes them back
  (admin page "Affiliate links").

Only the site's own affiliate links are used. Shopee's terms (clause 8.5 ซ)
forbid placing other people's affiliate links on our media, so posters must
paste normal product links; short links are refused when they post.
"""
import hashlib
import hmac
import logging
import re
import time
from urllib.parse import urlparse

import requests
from flask import current_app

from .db import get_db

log = logging.getLogger(__name__)

# Short links: what the shop apps' Share button and affiliate tools hand out.
# We open them on the server and keep only the plain product link, so a poster's
# own affiliate tracking never reaches our pages (Shopee terms 8.5 ซ).
SHORT_LINK_HOSTS = {"s.shopee.co.th", "shope.ee", "shp.ee", "th.shp.ee", "c.lazada.co.th", "s.lazada.co.th",
                    "vt.tiktok.com", "vm.tiktok.com"}
SHOP_HOSTS = {"Shopee": ("shopee.co.th",), "Lazada": ("lazada.co.th",), "TikTok Shop": ("tiktok.com",)}

# Where a pasted (admin) affiliate link may point.
SHOPEE_AFFILIATE_HOSTS = ("s.shopee.co.th", "shope.ee", "shp.ee", "shopee.co.th")
LAZADA_AFFILIATE_HOSTS = ("c.lazada.co.th", "s.lazada.co.th", "lazada.co.th")


def host_of(url):
    try:
        return (urlparse(url.strip()).hostname or "").lower()
    except ValueError:
        return ""


def is_short_link(url):
    host = host_of(url)
    return host in SHORT_LINK_HOSTS or host.endswith(".shp.ee")


def clean_product_url(url):
    """Full product link without tracking (query string, fragment)."""
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if host_matches(url, SHOP_HOSTS["Lazada"]):
        pid = lazada_product_id(url)
        return f"https://www.lazada.co.th/products/pdp-i{pid}.html" if pid else None
    if host_matches(url, SHOP_HOSTS["Shopee"]):
        m = re.search(r"/product/(\d+)/(\d+)", parsed.path) or re.search(r"-i\.(\d+)\.(\d+)", parsed.path)
        return f"https://shopee.co.th/product/{m.group(1)}/{m.group(2)}" if m else None
    if host_matches(url, SHOP_HOSTS["TikTok Shop"]):
        return f"https://{host}{parsed.path}" if parsed.path.strip("/") else None
    return None


def _follow(url):
    """Follow redirects from a short link. Only the shops' own short-link hosts are fetched."""
    if not is_short_link(url) or urlparse(url).scheme != "https":
        return None
    session = requests.Session()
    session.max_redirects = 5
    try:
        r = session.get(url, timeout=6, allow_redirects=True, stream=True,
                        headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"})
        r.close()
        return r.url
    except requests.RequestException as exc:
        log.info("Short link didn't open: %s", exc)
        return None


def resolve_link(url):
    """Turn a shop short link into its plain product link. Returns (full_url, error)."""
    url = (url or "").strip()
    if not is_short_link(url):
        return url, None
    host = host_of(url)
    if host.endswith("lazada.co.th"):
        # Lazada's short links open with JavaScript, so ask the API which product it is.
        if lazada_ready():
            pid, err = lazada_product_id_from_short(url)
            if pid:
                return f"https://www.lazada.co.th/products/pdp-i{pid}.html", None
        return None, ("We couldn't open this Lazada short link. In the Lazada app tap Share → Copy link, "
                      "or open the item in a browser and copy the address.")
    final = _follow(url)
    clean = clean_product_url(final) if final else None
    if clean:
        return clean, None
    return None, "We couldn't open this short link. Open the item in the shop and copy its full address instead."


def lazada_product_id_from_short(url):
    cfg = current_app.config
    api = "/marketing/getlink"
    params = {"app_key": cfg["LAZADA_APP_KEY"], "timestamp": str(int(time.time() * 1000)), "sign_method": "sha256",
              "userToken": cfg["LAZADA_USER_TOKEN"], "inputType": "url", "inputValue": url}
    params["sign"] = lazada_sign(cfg["LAZADA_APP_SECRET"], api, params)
    try:
        body = requests.post(cfg["LAZADA_API_URL"].rstrip("/") + api, data=params, timeout=8).json()
    except (requests.RequestException, ValueError):
        return None, "unreachable"
    data = (body.get("result") or {}).get("data") or {}
    for e in _as_list(data.get("urlBatchGetLinkInfoList")) + _as_list(data.get("url_batch_get_link_info_list")):
        pid = _pick(e, "productId", "product_id")
        if pid and str(pid).isdigit():
            return str(pid), None
    return None, "not_found"


def host_matches(url, allowed):
    host = host_of(url)
    return urlparse(url.strip()).scheme == "https" and any(host == d or host.endswith("." + d) for d in allowed)


def sub_ids(look_id, username):
    """Labels that show up in the shop's report, so we know which post sold."""
    # Shopee and Lazada accept letters and numbers only.
    clean = re.sub(r"[^A-Za-z0-9]", "", username or "")[:30]
    return f"look{look_id}", clean or "unknown"


# ------------------------------------------------------------------ Lazada API
def lazada_ready():
    cfg = current_app.config
    return bool(cfg["LAZADA_APP_KEY"] and cfg["LAZADA_APP_SECRET"] and cfg["LAZADA_USER_TOKEN"])


def lazada_sign(secret, api_path, params):
    """LazOP signature: HMAC-SHA256 over api path + sorted key/value pairs, upper-case hex."""
    message = api_path + "".join(f"{k}{params[k]}" for k in sorted(params))
    return hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest().upper()


def _as_list(value):
    if not value:
        return []
    return value if isinstance(value, list) else [value]


def lazada_get_link(url, look_id, username):
    """Return (affiliate_link, error). Never raises."""
    link, error, _commission = lazada_affiliate(url, look_id, username)
    return link, error


def lazada_affiliate(url, look_id, username):
    """Return (affiliate_link, error, commission) where commission is Lazada's rate such as "9%". Never raises.

    Asks by product id when the link has one: Lazada answers "Invalid product" for some
    product-page links (e.g. /products/pdp-i123.html, which a mobile short link opens to)."""
    pid = lazada_product_id(url)
    if pid:
        link, error, rate = _lazada_get_link("productId", pid, look_id, username)
        if link:
            return link, None, rate
    link, url_error, rate = _lazada_get_link("url", url.strip(), look_id, username)
    if link:
        return link, None, rate
    return None, url_error if not pid else (error or url_error), ""


def _lazada_get_link(input_type, value, look_id, username):
    cfg = current_app.config
    api = "/marketing/getlink"
    sub1, sub2 = sub_ids(look_id, username)
    params = {
        "app_key": cfg["LAZADA_APP_KEY"],
        "timestamp": str(int(time.time() * 1000)),
        "sign_method": "sha256",
        "userToken": cfg["LAZADA_USER_TOKEN"],
        "inputType": input_type,
        "inputValue": value,
        "subId1": sub1,
        "subId2": sub2,
    }
    params["sign"] = lazada_sign(cfg["LAZADA_APP_SECRET"], api, params)
    try:
        resp = requests.post(cfg["LAZADA_API_URL"].rstrip("/") + api, data=params, timeout=10)
        body = resp.json()
    except (requests.RequestException, ValueError) as exc:
        log.warning("Lazada getlink failed: %s", exc)
        return None, "Couldn't reach Lazada. Try again later.", ""
    if str(body.get("code")) != "0":
        return None, f"Lazada said: {body.get('message') or body.get('code')}", ""
    data = (body.get("result") or {}).get("data") or {}
    # The live API answers in camelCase; the docs show snake_case. Accept both.
    entries = []
    for key in ("urlBatchGetLinkInfoList", "url_batch_get_link_info_list",
                "productBatchGetLinkInfoList", "product_batch_get_link_info_list"):
        entries += _as_list(data.get(key))
    for entry in entries:
        link = (_pick(entry, "regularPromotionLink", "regular_promotion_link") or "").strip()
        if link and link.lower() != "null" and host_matches(link, LAZADA_AFFILIATE_HOSTS):
            return link, None, str(_pick(entry, "regularCommission", "regular_commission") or "").strip()[:12]
    errors = _as_list(data.get("errorInfoList")) + _as_list(data.get("error_info_list"))
    if errors:
        return None, f"Lazada said: {_pick(errors[0], 'errorMsg', 'error_msg') or 'no link for this product'}", ""
    return None, "Lazada didn't return a link for this product.", ""


def _pick(d, *keys):
    for k in keys:
        if isinstance(d, dict) and d.get(k):
            return d[k]
    return None


def lazada_product_id(url):
    """Item id from a Lazada product link: .../products/pdp-i5133454218-s21678241506.html"""
    if not host_matches(url or "", ("lazada.co.th",)):
        return None
    m = re.search(r"[-/]i(\d{5,})(?:-s\d+)?", urlparse(url.strip()).path)
    return m.group(1) if m else None


def lazada_product_info(product_id):
    """Name, price and photo from Lazada's product feed. Returns (info, error). Never raises."""
    cfg = current_app.config
    api = "/marketing/product/feed"
    params = {
        "app_key": cfg["LAZADA_APP_KEY"], "timestamp": str(int(time.time() * 1000)), "sign_method": "sha256",
        "userToken": cfg["LAZADA_USER_TOKEN"], "offerType": "1", "productIds": f"[{product_id}]",
        "page": "1", "limit": "1",
    }
    params["sign"] = lazada_sign(cfg["LAZADA_APP_SECRET"], api, params)
    try:
        body = requests.post(cfg["LAZADA_API_URL"].rstrip("/") + api, data=params, timeout=8).json()
    except (requests.RequestException, ValueError) as exc:
        log.warning("Lazada product feed failed: %s", exc)
        return None, "Couldn't reach Lazada."
    if str(body.get("code")) != "0":
        return None, f"Lazada said: {body.get('message') or body.get('code')}"
    for p in _as_list((body.get("result") or {}).get("data")):
        if str(p.get("productId")) != str(product_id):
            continue
        price = p.get("discountPrice") or p.get("price")
        try:
            price = int(round(float(price)))
        except (TypeError, ValueError):
            price = None
        if price is not None and not 1 <= price <= 100000:
            price = None  # Lazada uses 9999999999 for "no price"
        pics = _as_list(p.get("pictures"))
        return {"name": (p.get("productName") or "")[:200], "price": price,
                "picture": pics[0] if pics else None, "out_of_stock": bool(p.get("outOfStock"))}, None
    return None, "Lazada doesn't list this product for affiliates."


def lazada_prices(product_ids):
    """{product_id: price} for up to 20 Lazada products in one call. Missing ids are left out."""
    ids = [str(p) for p in product_ids if str(p).isdigit()][:20]
    if not ids:
        return {}
    cfg = current_app.config
    api = "/marketing/product/feed"
    params = {"app_key": cfg["LAZADA_APP_KEY"], "timestamp": str(int(time.time() * 1000)), "sign_method": "sha256",
              "userToken": cfg["LAZADA_USER_TOKEN"], "offerType": "1", "productIds": "[" + ",".join(ids) + "]",
              "page": "1", "limit": str(len(ids))}
    params["sign"] = lazada_sign(cfg["LAZADA_APP_SECRET"], api, params)
    try:
        body = requests.post(cfg["LAZADA_API_URL"].rstrip("/") + api, data=params, timeout=15).json()
    except (requests.RequestException, ValueError) as exc:
        log.warning("Lazada price refresh failed: %s", exc)
        return {}
    out = {}
    for p in _as_list((body.get("result") or {}).get("data")):
        try:
            price = int(round(float(p.get("discountPrice") or p.get("price"))))
        except (TypeError, ValueError):
            continue
        if 1 <= price <= 100000:
            out[str(p.get("productId"))] = price
    return out


def refresh_lazada_prices():
    """Update every Lazada piece to its current price on Lazada. Returns (checked, changed)."""
    if not lazada_ready():
        return 0, 0
    db = get_db()
    rows = db.execute("SELECT id, url, price FROM items WHERE platform = 'Lazada'").fetchall()
    by_pid = {}
    for r in rows:
        pid = lazada_product_id(r["url"])
        if pid:
            by_pid.setdefault(pid, []).append(r)
    pids = list(by_pid)
    checked = changed = 0
    from .server_session import ts, utcnow
    now = ts(utcnow())
    for i in range(0, len(pids), 20):
        prices = lazada_prices(pids[i:i + 20])
        for pid, price in prices.items():
            for r in by_pid.get(pid, []):
                checked += 1
                if r["price"] != price:
                    changed += 1
                db.execute("UPDATE items SET price = ?, price_checked_at = ? WHERE id = ?", (price, now, r["id"]))
    db.commit()
    return checked, changed


def repair_links():
    """Trim saved links to the plain product link (fixes links cut at 500 characters)."""
    db = get_db()
    fixed, broken = 0, []
    for r in db.execute("SELECT id, name, url FROM items").fetchall():
        clean = clean_product_url(r["url"])
        if clean and clean != r["url"]:
            db.execute("UPDATE items SET url = ? WHERE id = ?", (clean, r["id"]))
            fixed += 1
        elif not clean and host_of(r["url"]).endswith(("shopee.co.th", "lazada.co.th")):
            broken.append(f'{r["id"]}: {r["name"]}')
    db.commit()
    return fixed, broken


def convert_lazada_items(items):
    """items: rows with id, url, look_id, username. Returns (converted, failed)."""
    if not lazada_ready():
        return 0, 0
    db = get_db()
    ok = bad = 0
    for it in items:
        link, err, rate = lazada_affiliate(it["url"], it["look_id"], it["username"])
        if link:
            db.execute("UPDATE items SET affiliate_url = ?, affiliate_source = 'lazada_api', affiliate_error = '', commission = ? WHERE id = ?",
                       (link, rate, it["id"]))
            ok += 1
        else:
            db.execute("UPDATE items SET affiliate_error = ? WHERE id = ?", (err[:200], it["id"]))
            bad += 1
    db.commit()
    return ok, bad


def convert_look(look_id):
    """Called after a member posts or edits: convert that look's Lazada links."""
    if not lazada_ready():
        return
    rows = get_db().execute(
        """SELECT i.id, i.url, i.look_id, u.username FROM items i JOIN looks l ON l.id = i.look_id
           JOIN users u ON u.id = l.user_id
           WHERE i.look_id = ? AND i.platform = 'Lazada' AND (i.affiliate_url IS NULL OR i.affiliate_url = '')""",
        (look_id,)).fetchall()
    convert_lazada_items(rows)
    # Start the "live price" clock for this look's Lazada pieces right away.
    db = get_db()
    items = db.execute("SELECT id, url FROM items WHERE look_id = ? AND platform = 'Lazada'", (look_id,)).fetchall()
    pids = {r["id"]: lazada_product_id(r["url"]) for r in items}
    prices = lazada_prices([p for p in pids.values() if p])
    if prices:
        from .server_session import ts, utcnow
        now = ts(utcnow())
        for item_id, pid in pids.items():
            if pid in prices:
                db.execute("UPDATE items SET price = ?, price_checked_at = ? WHERE id = ?", (prices[pid], now, item_id))
        db.commit()
