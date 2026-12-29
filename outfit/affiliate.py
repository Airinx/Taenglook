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

# Short links are what affiliate tools hand out. Posters may not use them.
SHORT_LINK_HOSTS = {"s.shopee.co.th", "shope.ee", "shp.ee", "c.lazada.co.th", "s.lazada.co.th"}

# Where a pasted (admin) affiliate link may point.
SHOPEE_AFFILIATE_HOSTS = ("s.shopee.co.th", "shope.ee", "shp.ee", "shopee.co.th")
LAZADA_AFFILIATE_HOSTS = ("c.lazada.co.th", "s.lazada.co.th", "lazada.co.th")


def host_of(url):
    try:
        return (urlparse(url.strip()).hostname or "").lower()
    except ValueError:
        return ""


def is_short_link(url):
    return host_of(url) in SHORT_LINK_HOSTS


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
    cfg = current_app.config
    api = "/marketing/getlink"
    sub1, sub2 = sub_ids(look_id, username)
    params = {
        "app_key": cfg["LAZADA_APP_KEY"],
        "timestamp": str(int(time.time() * 1000)),
        "sign_method": "sha256",
        "userToken": cfg["LAZADA_USER_TOKEN"],
        "inputType": "url",
        "inputValue": url.strip(),
        "subId1": sub1,
        "subId2": sub2,
    }
    params["sign"] = lazada_sign(cfg["LAZADA_APP_SECRET"], api, params)
    try:
        resp = requests.post(cfg["LAZADA_API_URL"].rstrip("/") + api, data=params, timeout=10)
        body = resp.json()
    except (requests.RequestException, ValueError) as exc:
        log.warning("Lazada getlink failed: %s", exc)
        return None, "Couldn't reach Lazada. Try again later."
    if str(body.get("code")) != "0":
        return None, f"Lazada said: {body.get('message') or body.get('code')}"
    data = (body.get("result") or {}).get("data") or {}
    # The live API answers in camelCase; the docs show snake_case. Accept both.
    entries = []
    for key in ("urlBatchGetLinkInfoList", "url_batch_get_link_info_list",
                "productBatchGetLinkInfoList", "product_batch_get_link_info_list"):
        entries += _as_list(data.get(key))
    for entry in entries:
        link = (_pick(entry, "regularPromotionLink", "regular_promotion_link") or "").strip()
        if link and link.lower() != "null" and host_matches(link, LAZADA_AFFILIATE_HOSTS):
            return link, None
    errors = _as_list(data.get("errorInfoList")) + _as_list(data.get("error_info_list"))
    if errors:
        return None, f"Lazada said: {_pick(errors[0], 'errorMsg', 'error_msg') or 'no link for this product'}"
    return None, "Lazada didn't return a link for this product."


def _pick(d, *keys):
    for k in keys:
        if isinstance(d, dict) and d.get(k):
            return d[k]
    return None


def lazada_product_id(url):
    """Item id from a Lazada product link: .../products/pdp-i5133454218-s21678241506.html"""
    if not host_matches(url or "", ("lazada.co.th",)):
        return None
    m = re.search(r"-i(\d{5,})(?:-s\d+)?(?:\.html)?", urlparse(url.strip()).path)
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


def convert_lazada_items(items):
    """items: rows with id, url, look_id, username. Returns (converted, failed)."""
    if not lazada_ready():
        return 0, 0
    db = get_db()
    ok = bad = 0
    for it in items:
        link, err = lazada_get_link(it["url"], it["look_id"], it["username"])
        if link:
            db.execute("UPDATE items SET affiliate_url = ?, affiliate_source = 'lazada_api', affiliate_error = '' WHERE id = ?",
                       (link, it["id"]))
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
