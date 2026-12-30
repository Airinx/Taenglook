"""Checks for the project requirements. Run: pytest -q"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import os
from datetime import timedelta

import pyotp
import pytest

from outfit import create_app
from outfit.db import connect
from outfit.seed import run_seed

# Run the same tests against PostgreSQL with:
#   TEST_DATABASE_URL=postgresql://user:pass@localhost:5432/outfit_test pytest -q
# (that database is wiped before every test). Without it, tests use SQLite.
PG_URL = os.environ.get("TEST_DATABASE_URL", "")


def make_app(tmp_path, **extra):
    if PG_URL:
        import psycopg

        with psycopg.connect(PG_URL, autocommit=True) as c:
            c.execute("DROP SCHEMA public CASCADE")
            c.execute("CREATE SCHEMA public")
    os.environ.pop("DATABASE_URL", None)
    config = {"DATABASE": str(tmp_path / "test.db"), "DATABASE_URL": PG_URL,
              "UPLOAD_DIR": str(tmp_path / "up"), "TESTING": True,
              # ignore keys from a developer's .env so tests behave the same everywhere
              "GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": "", "GOOGLE_REDIRECT_URI": "",
              "LAZADA_APP_KEY": "", "LAZADA_APP_SECRET": "", "LAZADA_USER_TOKEN": "", "TWO_STEP": False, **extra}
    app = create_app(config)
    run_seed(app.config["DATABASE"], upload_dir=app.config["UPLOAD_DIR"], database_url=PG_URL)
    return app
from outfit.server_session import ts, utcnow


@pytest.fixture()
def app(tmp_path):
    return make_app(tmp_path)


@pytest.fixture()
def client(app):
    return app.test_client()


def csrf(client, path="/login"):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf-token" content="([^"]+)"', html).group(1)


def login(client, email="mint@outfitideas.test", password="Member1234"):
    token = csrf(client)
    return client.post("/login", data={"email": email, "password": password, "csrf_token": token})


def db(app):
    return connect(app.config)


# ------------------------------------------------------------ passwords
def test_passwords_are_hashed_never_plain(app, client):
    token = csrf(client, "/signup")
    client.post("/signup", data={"email": "new@x.test", "username": "newbie", "display_name": "New",
                                 "password": "Secret123", "confirm": "Secret123", "csrf_token": token})
    row = db(app).execute("SELECT password_hash FROM users WHERE email = 'new@x.test'").fetchone()
    assert row["password_hash"].startswith("scrypt:")
    assert "Secret123" not in row["password_hash"]


def test_wrong_password_rejected_and_account_locks(client):
    for _ in range(5):
        assert login(client, password="wrong").status_code == 401
    assert login(client).status_code == 429  # locked even with the right password


# ------------------------------------------------------------ server sessions
def test_session_lives_on_server_cookie_is_only_an_id(app, client):
    login(client)
    cookie = client.get_cookie("oi_sid")
    assert cookie is not None and "uid" not in cookie.value and len(cookie.value) >= 40
    rows = db(app).execute("SELECT * FROM sessions WHERE user_id IS NOT NULL").fetchall()
    assert len(rows) == 1 and cookie.value not in rows[0]["id_hash"]  # only the hash is stored


def test_expired_session_is_rejected_and_user_must_log_in_again(app, client):
    login(client)
    assert client.get("/saved").status_code == 200
    conn = db(app)
    conn.execute("UPDATE sessions SET expires_at = ?", (ts(utcnow() - timedelta(minutes=1)),))
    conn.commit()
    r = client.get("/saved")
    assert r.status_code == 302 and "/login" in r.headers["Location"]
    assert db(app).execute("SELECT COUNT(*) FROM sessions WHERE user_id IS NOT NULL").fetchone()[0] == 0
    assert "session expired" in client.get("/login").get_data(as_text=True).lower()


def test_logout_deletes_server_session(app, client):
    login(client)
    token = csrf(client, "/")
    client.post("/logout", data={"csrf_token": token})
    assert db(app).execute("SELECT COUNT(*) FROM sessions WHERE user_id IS NOT NULL").fetchone()[0] == 0
    assert client.get("/saved").status_code == 302


def test_login_issues_a_new_session_id(client):
    csrf(client)
    before = client.get_cookie("oi_sid").value
    login(client)
    assert client.get_cookie("oi_sid").value != before  # stops session fixation


# ------------------------------------------------------------ roles
def test_guest_can_browse_but_not_save_or_post(client):
    assert client.get("/").status_code == 200
    assert client.get("/looks/1").status_code == 200
    assert client.get("/post").status_code == 302
    token = csrf(client, "/")
    r = client.post("/looks/1/save", data={"csrf_token": token}, headers={"Accept": "application/json"})
    assert r.status_code == 401


def test_member_cannot_open_admin(client):
    login(client)
    assert client.get("/admin/").status_code == 403
    token = csrf(client, "/")
    assert client.post("/admin/users/3", data={"action": "make_admin", "csrf_token": token}).status_code == 403


def test_member_cannot_edit_someone_elses_look(app, client):
    login(client, "kaew@outfitideas.test")
    mint_look = db(app).execute("SELECT l.id FROM looks l JOIN users u ON u.id = l.user_id WHERE u.username = 'mintstyle'").fetchone()[0]
    assert client.get(f"/looks/{mint_look}/edit").status_code == 403


def test_admin_opens_admin_without_two_step_by_default(client):
    login(client, "admin@outfitideas.test", "Admin1234")
    assert client.get("/admin/").status_code == 200


def test_admin_needs_two_step_then_can_open_admin(app, client):
    app.config["TWO_STEP"] = True
    login(client, "admin@outfitideas.test", "Admin1234")
    r = client.get("/admin/")
    assert r.status_code == 302 and "/me/security" in r.headers["Location"]
    client.get("/me/security")
    with client.session_transaction() as s:
        secret = s["totp_setup"]
    token = csrf(client, "/me/security")
    client.post("/me/security", data={"action": "enable_2fa", "code": pyotp.TOTP(secret).now(), "csrf_token": token})
    assert client.get("/admin/").status_code == 200


def test_two_step_login_requires_code(app, client):
    app.config["TWO_STEP"] = True
    secret = pyotp.random_base32()
    conn = db(app)
    conn.execute("UPDATE users SET totp_secret = ?, totp_enabled = 1 WHERE email = 'mint@outfitideas.test'", (secret,))
    conn.commit()
    r = login(client)
    assert "/login/verify" in r.headers["Location"]
    assert client.get("/saved").status_code == 302  # not logged in yet
    token = csrf(client, "/login/verify")
    client.post("/login/verify", data={"code": "000000", "csrf_token": token})
    assert client.get("/saved").status_code == 302
    client.post("/login/verify", data={"code": pyotp.TOTP(secret).now(), "csrf_token": token})
    assert client.get("/saved").status_code == 200


# ------------------------------------------------------------ safety
def test_post_without_csrf_token_is_refused(client):
    login(client)
    assert client.post("/looks/1/save").status_code == 400


def test_shop_redirect_only_goes_to_known_shops(app, client):
    conn = db(app)
    conn.execute("UPDATE items SET url = 'https://evil.example/phish' WHERE id = 1")
    conn.commit()
    assert client.get("/go/1").status_code == 410
    r = client.get("/go/2")
    assert r.status_code == 302 and any(d in r.headers["Location"] for d in ("shopee", "tiktok", "lazada", "instagram"))


def test_member_can_post_a_look(app, client):
    login(client)
    token = csrf(client, "/post")
    from io import BytesIO
    from PIL import Image
    buf = BytesIO()
    Image.new("RGB", (300, 400), "#ccbbaa").save(buf, "PNG")
    buf.seek(0)
    r = client.post("/post", content_type="multipart/form-data", data={
        "csrf_token": token, "title": "Test look", "occasion": "Date", "gender": "women", "style": "Minimal", "sizes": "M",
        "item_id": "", "item_name": "Shirt", "item_url": "https://shopee.co.th/product/1/2", "item_price": "250",
        "item_size": "M", "item_fit": "", "confirm": "1", "action": "post", "photos": (buf, "me.png"),
    })
    assert r.status_code == 302
    row = db(app).execute("SELECT * FROM looks WHERE title = 'Test look'").fetchone()
    assert row["status"] == "live"


def test_health_check(client):
    body = client.get("/healthz").get_json()
    assert body["status"] == "ok" and body["database"] == ("postgresql" if PG_URL else "sqlite") and body["looks"] > 0


# ------------------------------------------------------------ Google sign-in
def test_google_button_shows_and_explains_when_not_set_up(client):
    assert "Log in with Google" in client.get("/login").get_data(as_text=True)
    assert "Sign up with Google" in client.get("/signup").get_data(as_text=True)
    r = client.get("/login/google?from=signup")
    assert r.status_code == 302 and "/signup" in r.headers["Location"]
    assert "GOOGLE_CLIENT_ID" in client.get("/signup").get_data(as_text=True)


@pytest.fixture()
def google_app(tmp_path):
    return make_app(tmp_path, GOOGLE_CLIENT_ID="test-id", GOOGLE_CLIENT_SECRET="test-secret",
                    GOOGLE_REDIRECT_URI="http://localhost/login/google/callback")


def fake_google(monkeypatch, info):
    from outfit import auth
    monkeypatch.setattr(auth.oauth.google, "authorize_access_token", lambda: {"userinfo": info})


def test_google_sign_up_creates_member_and_logs_in(google_app, monkeypatch):
    client = google_app.test_client()
    fake_google(monkeypatch, {"sub": "g-123", "email": "Fern@Gmail.com", "email_verified": True, "name": "Fern"})
    r = client.get("/login/google/callback")
    assert r.status_code == 302
    row = db(google_app).execute("SELECT * FROM users WHERE google_sub = 'g-123'").fetchone()
    assert row["email"] == "fern@gmail.com" and row["role"] == "member" and row["password_hash"] is None
    assert client.get("/saved").status_code == 200  # logged in
    # Second time: same Google account logs in, no duplicate account.
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    client.get("/login/google/callback")
    assert db(google_app).execute("SELECT COUNT(*) FROM users WHERE email = 'fern@gmail.com'").fetchone()[0] == 1


def test_google_links_existing_email_account(google_app, monkeypatch):
    client = google_app.test_client()
    fake_google(monkeypatch, {"sub": "g-mint", "email": "mint@outfitideas.test", "email_verified": True, "name": "Mint"})
    client.get("/login/google/callback")
    row = db(google_app).execute("SELECT google_sub FROM users WHERE email = 'mint@outfitideas.test'").fetchone()
    assert row["google_sub"] == "g-mint"


def test_google_unverified_email_is_refused(google_app, monkeypatch):
    client = google_app.test_client()
    fake_google(monkeypatch, {"sub": "g-x", "email": "x@x.test", "email_verified": False})
    client.get("/login/google/callback")
    assert db(google_app).execute("SELECT COUNT(*) FROM users WHERE google_sub = 'g-x'").fetchone()[0] == 0


def test_google_login_redirects_to_google(google_app, monkeypatch):
    from outfit import auth
    monkeypatch.setattr(auth.oauth.google, "load_server_metadata",
                        lambda: {"authorization_endpoint": "https://accounts.google.com/o/oauth2/v2/auth"})
    client = google_app.test_client()
    r = client.get("/login/google")
    assert r.status_code == 302 and r.headers["Location"].startswith("https://accounts.google.com/")


# ------------------------------------------------------------ affiliate links
def admin_client(app):
    app.config["TWO_STEP"] = True
    client = app.test_client()
    secret = pyotp.random_base32()
    conn = db(app)
    conn.execute("UPDATE users SET totp_secret = ?, totp_enabled = 1 WHERE role = 'admin'", (secret,))
    conn.commit()
    login(client, "admin@outfitideas.test", "Admin1234")
    token = csrf(client, "/login/verify")
    client.post("/login/verify", data={"code": pyotp.TOTP(secret).now(), "csrf_token": token})
    return client


def test_lazada_signature_matches_lazop_rule():
    from outfit.affiliate import lazada_sign
    import hashlib, hmac
    params = {"b": "2", "a": "1"}
    expected = hmac.new(b"secret", b"/marketing/getlinka1b2", hashlib.sha256).hexdigest().upper()
    assert lazada_sign("secret", "/marketing/getlink", params) == expected


def test_short_link_that_cannot_be_opened_is_refused(app, client, monkeypatch):
    from outfit import affiliate
    monkeypatch.setattr(affiliate, "_follow", lambda url: None)  # e.g. link expired
    login(client)
    token = csrf(client, "/post")
    r = client.post("/post", data={
        "csrf_token": token, "title": "Short", "occasion": "Date", "gender": "women", "style": "Minimal", "sizes": "M",
        "item_id": "", "item_name": "Shirt", "item_url": "https://s.shopee.co.th/abc123", "item_price": "250",
        "item_size": "M", "item_fit": "", "confirm": "1", "action": "draft"})
    assert r.status_code == 400 and "couldn" in r.get_data(as_text=True)


def test_phone_share_links_are_opened_into_plain_product_links(app, client, monkeypatch):
    from outfit import affiliate
    targets = {
        "https://th.shp.ee/JDaJvTZk": "https://shopee.co.th/product/1407243387/27323674597?d_id=5c870&uls_trackid=57g4&utm_content=42tu",
        "https://vt.tiktok.com/ZSabc/": "https://shop.tiktok.com/view/product/1729?utm_source=share&u_code=xyz",
    }
    monkeypatch.setattr(affiliate, "_follow", lambda url: targets.get(url))
    login(client)
    token = csrf(client, "/post")
    r = client.post("/post", data={
        "csrf_token": token, "title": "From my phone", "occasion": "Date", "gender": "women", "style": "Minimal", "sizes": "M",
        "item_id": ["", ""], "item_name": ["Top", "Bag"], "item_url": ["th.shp.ee/JDaJvTZk", "https://vt.tiktok.com/ZSabc/"],
        "item_price": ["200", "300"], "item_size": ["M", ""], "item_fit": ["", ""], "confirm": "1", "action": "draft"})
    assert r.status_code == 302
    urls = {row["name"]: row["url"] for row in db(app).execute("SELECT name, url FROM items WHERE name IN ('Top', 'Bag')").fetchall()}
    assert urls["Top"] == "https://shopee.co.th/product/1407243387/27323674597"  # tracking removed
    assert urls["Bag"] == "https://shop.tiktok.com/view/product/1729"


def test_lazada_short_link_resolved_through_api(app, monkeypatch):
    app.config.update(LAZADA_APP_KEY="k", LAZADA_APP_SECRET="s", LAZADA_USER_TOKEN="t")

    class FakeResp:
        def json(self):
            return {"code": "0", "result": {"data": {"urlBatchGetLinkInfoList": [{"productId": "5133454218"}]}}}

    from outfit import affiliate
    monkeypatch.setattr(affiliate.requests, "post", lambda url, data, timeout: FakeResp())
    with app.test_request_context():
        full, err = affiliate.resolve_link("https://s.lazada.co.th/s.0JxqWB?t=p-i5bPRwg-sNf5guY")
    assert full == "https://www.lazada.co.th/products/pdp-i5133454218.html" and err is None

def test_admin_pastes_shopee_affiliate_link_and_shop_button_uses_it(app):
    client = admin_client(app)
    item = db(app).execute("SELECT i.id FROM items i WHERE i.platform = 'Shopee' LIMIT 1").fetchone()["id"]
    page = client.get("/admin/affiliate")
    assert page.status_code == 200 and "Sub_id 1" in page.get_data(as_text=True)
    token = csrf(client, "/admin/affiliate")
    client.post("/admin/affiliate/shopee", data={"csrf_token": token, f"aff_{item}": "https://s.shopee.co.th/9zAbCd"})
    assert db(app).execute("SELECT affiliate_url FROM items WHERE id = ?", (item,)).fetchone()[0] == "https://s.shopee.co.th/9zAbCd"
    r = client.get(f"/go/{item}")
    assert r.headers["Location"] == "https://s.shopee.co.th/9zAbCd"


def test_admin_cannot_paste_a_non_shopee_link(app):
    client = admin_client(app)
    item = db(app).execute("SELECT i.id FROM items i WHERE i.platform = 'Shopee' LIMIT 1").fetchone()["id"]
    token = csrf(client, "/admin/affiliate")
    client.post("/admin/affiliate/shopee", data={"csrf_token": token, f"aff_{item}": "https://evil.example/x"})
    assert db(app).execute("SELECT affiliate_url FROM items WHERE id = ?", (item,)).fetchone()[0] is None


def test_lazada_link_converted_automatically_when_posting(app, monkeypatch):
    app.config.update(LAZADA_APP_KEY="k", LAZADA_APP_SECRET="s", LAZADA_USER_TOKEN="t")
    sent = {}

    class FakeResp:
        def json(self):
            return {"code": "0", "result": {"data": {"url_batch_get_link_info_list": [
                {"regular_promotion_link": "https://c.lazada.co.th/t/c.TEST01", "original_url": sent["data"]["inputValue"]}]}}}

    def fake_post(url, data, timeout):
        sent["url"], sent["data"] = url, data
        return FakeResp()

    from outfit import affiliate
    monkeypatch.setattr(affiliate.requests, "post", fake_post)
    client = app.test_client()
    login(client)
    token = csrf(client, "/post")
    client.post("/post", data={
        "csrf_token": token, "title": "Lazada look", "occasion": "Date", "gender": "women", "style": "Minimal", "sizes": "M",
        "item_id": "", "item_name": "Dress", "item_url": "https://www.lazada.co.th/products/i123-s456.html",
        "item_price": "390", "item_size": "M", "item_fit": "", "confirm": "1", "action": "draft"})
    row = db(app).execute("SELECT affiliate_url, affiliate_source FROM items WHERE name = 'Dress'").fetchone()
    assert row["affiliate_url"] == "https://c.lazada.co.th/t/c.TEST01" and row["affiliate_source"] == "lazada_api"
    assert sent["url"].endswith("/marketing/getlink") and sent["data"]["inputType"] == "url"
    assert sent["data"]["subId1"].startswith("look") and sent["data"]["sign"].isupper()


def test_lazada_failure_does_not_block_posting(app, monkeypatch):
    app.config.update(LAZADA_APP_KEY="k", LAZADA_APP_SECRET="s", LAZADA_USER_TOKEN="t")
    from outfit import affiliate
    import requests as rq
    def boom(*a, **k):
        raise rq.ConnectionError("down")
    monkeypatch.setattr(affiliate.requests, "post", boom)
    client = app.test_client()
    login(client)
    token = csrf(client, "/post")
    r = client.post("/post", data={
        "csrf_token": token, "title": "Down", "occasion": "Date", "gender": "women", "style": "Minimal", "sizes": "M",
        "item_id": "", "item_name": "Skirt", "item_url": "https://www.lazada.co.th/products/i9-s9.html",
        "item_price": "200", "item_size": "M", "item_fit": "", "confirm": "1", "action": "draft"})
    assert r.status_code == 302
    row = db(app).execute("SELECT affiliate_url, affiliate_error FROM items WHERE name = 'Skirt'").fetchone()
    assert row["affiliate_url"] is None and "Lazada" in row["affiliate_error"]


# ------------------------------------------------------------ list from the team (Dec 29)
def signup(client, email="poster@x.test", username="poster1"):
    token = csrf(client, "/signup")
    client.post("/signup", data={"email": email, "username": username, "display_name": "Poster",
                                 "password": "Secret123", "confirm": "Secret123", "csrf_token": token})


def tiny_jpeg():
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (300, 400), (120, 90, 60)).save(buf, "JPEG")
    buf.seek(0)
    return buf


def post_data(token, **extra):
    data = {"csrf_token": token, "title": "One photo look", "occasion": "Date", "gender": "women", "style": "Minimal", "sizes": "M",
            "item_id": "", "item_name": "Shirt", "item_url": "https://shopee.co.th/product/1/2", "item_price": "250",
            "item_size": "M", "item_fit": "", "confirm": "1", "action": "post"}
    data.update(extra)
    return data


def test_new_member_must_accept_policy_before_first_post(app, client):
    signup(client)
    r = client.get("/post")
    assert r.status_code == 302 and "/policy" in r.headers["Location"]
    page = client.get("/policy?next=/post").get_data(as_text=True)
    assert "70%" in page and "30%" in page and "Agree and continue" in page
    token = csrf(client, "/policy")
    client.post("/policy/accept", data={"csrf_token": token, "next": "/post"})  # box not ticked
    assert client.get("/post").status_code == 302
    r = client.post("/policy/accept", data={"csrf_token": token, "next": "/post", "agree": "1"})
    assert r.headers["Location"].endswith("/post")
    assert client.get("/post").status_code == 200


def test_one_photo_is_enough_to_post(app, client):
    login(client)
    token = csrf(client, "/post")
    r = client.post("/post", data={**post_data(token), "photos": (tiny_jpeg(), "a.jpg")},
                    content_type="multipart/form-data")
    assert r.status_code == 302 and "/looks/" in r.headers["Location"]


def test_photo_is_kept_when_the_form_has_an_error(app, client):
    login(client)
    token = csrf(client, "/post")
    r = client.post("/post", data={**post_data(token, title=""), "photos": (tiny_jpeg(), "a.jpg")},
                    content_type="multipart/form-data")
    assert r.status_code == 400
    kept = re.search(r'name="keep_photo" value="([^"]+)" checked', r.get_data(as_text=True)).group(1)
    r = client.post("/post", data={**post_data(token), "keep_photo": kept})  # no new file this time
    assert r.status_code == 302
    look_id = int(r.headers["Location"].rsplit("/", 1)[1])
    assert db(app).execute("SELECT path FROM look_photos WHERE look_id = ?", (look_id,)).fetchone()[0] == kept


def test_cannot_keep_someone_elses_photo(app, client):
    login(client)
    token = csrf(client, "/post")
    r = client.post("/post", data={**post_data(token), "keep_photo": "/uploads/seed/look1_0.svg"})
    assert r.status_code == 400  # not this member's photo, so there are no photos


def test_my_posts_page_lists_edit_and_delete(app, client):
    login(client)
    page = client.get("/me/posts").get_data(as_text=True)
    look_id = db(app).execute(
        "SELECT l.id FROM looks l JOIN users u ON u.id = l.user_id WHERE u.email = 'mint@outfitideas.test' LIMIT 1").fetchone()[0]
    assert f"/looks/{look_id}/edit" in page and f"/looks/{look_id}/delete" in page
    token = csrf(client, "/me/posts")
    r = client.post(f"/looks/{look_id}/delete", data={"csrf_token": token})
    assert r.headers["Location"].endswith("/me/posts")
    assert db(app).execute("SELECT COUNT(*) FROM looks WHERE id = ?", (look_id,)).fetchone()[0] == 0


def test_guest_can_swipe_but_must_log_in_to_save(app, client):
    r = client.get("/swipe/deck?occasion=Date")
    assert r.status_code == 200
    look_id = db(app).execute("SELECT id FROM looks WHERE occasion = 'Date' LIMIT 1").fetchone()[0]
    token = csrf(client, "/swipe")
    r = client.post("/api/swipe", json={"action": "like", "look_id": look_id}, headers={"X-CSRF-Token": token})
    assert r.status_code == 200 and r.get_json()["liked"][0]["id"] == look_id
    assert "Log in to save" in client.get(f"/compare?ids={look_id},{look_id + 1}&from=swipe").get_data(as_text=True)
    r = client.post("/compare/save", data={"csrf_token": token, "keep": str(look_id)})
    assert r.status_code == 302 and "/login" in r.headers["Location"]



def test_admin_database_viewer_hides_secrets(app):
    client = admin_client(app)
    page = client.get("/admin/database/users").get_data(as_text=True)
    assert "mint@outfitideas.test" in page and "scrypt" not in page and "hidden" in page
    assert client.get("/admin/database/sessions").status_code == 200
    assert client.get("/admin/database/not_a_table").status_code == 404
    member = app.test_client()
    login(member)
    assert member.get("/admin/database").status_code == 403



def test_mixed_post_converts_lazada_now_and_queues_shopee_for_admin(app, monkeypatch):
    """One look with a Lazada piece and a Shopee piece."""
    app.config.update(LAZADA_APP_KEY="k", LAZADA_APP_SECRET="s", LAZADA_USER_TOKEN="t")
    calls = []

    class FakeResp:
        def json(self):
            return {"code": "0", "result": {"data": {"url_batch_get_link_info_list": [
                {"regular_promotion_link": "https://c.lazada.co.th/t/c.MIX001"}]}}}

    def fake_post(url, data, timeout):
        calls.append(data["inputValue"])
        return FakeResp()

    from outfit import affiliate
    monkeypatch.setattr(affiliate.requests, "post", fake_post)
    client = app.test_client()
    login(client)
    token = csrf(client, "/post")
    r = client.post("/post", data={
        "csrf_token": token, "title": "Mixed shops", "occasion": "Date", "gender": "women", "style": "Minimal", "sizes": "M",
        "item_id": ["", ""], "item_name": ["Lazada skirt", "Shopee top"],
        "item_url": ["https://www.lazada.co.th/products/i11-s22.html", "https://shopee.co.th/product/33/44"],
        "item_price": ["300", "200"], "item_size": ["M", "M"], "item_fit": ["", ""],
        "confirm": "1", "action": "draft"})
    assert r.status_code == 302
    rows = {r["name"]: r for r in db(app).execute("SELECT name, affiliate_url, affiliate_source FROM items WHERE name IN ('Lazada skirt', 'Shopee top')").fetchall()}
    assert rows["Lazada skirt"]["affiliate_url"] == "https://c.lazada.co.th/t/c.MIX001"
    assert rows["Lazada skirt"]["affiliate_source"] == "lazada_api"
    assert rows["Shopee top"]["affiliate_url"] is None          # waits for an admin
    assert calls == ["https://www.lazada.co.th/products/i11-s22.html"]  # Shopee never sent to Lazada



def test_lazada_real_camelcase_reply_is_understood(app, monkeypatch):
    """Shape copied from a real /marketing/getlink reply (Dec 2026)."""
    app.config.update(LAZADA_APP_KEY="k", LAZADA_APP_SECRET="s", LAZADA_USER_TOKEN="t")

    class FakeResp:
        def json(self):
            return {"result": {"data": {"urlBatchGetLinkInfoList": [{
                "regularCommission": "5%", "productId": "5133454218",
                "regularPromotionLink": "https://s.lazada.co.th/s.0JFLk0?t=p-abc",
                "originalUrl": "https://www.lazada.co.th/products/pdp-i5133454218-s21678241506.html"}],
                "errorInfoList": [], "errorCount": 0}, "success": True}, "code": "0"}

    from outfit import affiliate
    monkeypatch.setattr(affiliate.requests, "post", lambda url, data, timeout: FakeResp())
    with app.test_request_context():
        link, err = affiliate.lazada_get_link("https://www.lazada.co.th/products/pdp-i5133454218-s21678241506.html", 1, "mint")
    assert link == "https://s.lazada.co.th/s.0JFLk0?t=p-abc" and err is None



def test_lazada_product_id_from_links():
    from outfit.affiliate import lazada_product_id
    assert lazada_product_id("https://www.lazada.co.th/products/pdp-i5133454218-s21678241506.html?c=&x=1") == "5133454218"
    assert lazada_product_id("https://www.lazada.co.th/products/some-shirt-i123456789-s987.html") == "123456789"
    assert lazada_product_id("https://www.lazada.co.th/products/i5877983218-s25053452624.html") == "5877983218"
    assert lazada_product_id("https://www.lazada.co.th/products/i5877983218-s250534") == "5877983218"  # cut link
    assert lazada_product_id("https://shopee.co.th/product/1/2") is None
    assert lazada_product_id("https://evil.example/products/pdp-i5133454218-s1.html") is None


def test_price_lookup_fills_from_lazada_feed(app, monkeypatch):
    app.config.update(LAZADA_APP_KEY="k", LAZADA_APP_SECRET="s", LAZADA_USER_TOKEN="t")
    sent = {}

    class FakeResp:
        def json(self):
            return {"code": "0", "result": {"success": True, "data": [{
                "productId": 5133454218, "productName": "เสื้อยืด Chaewon", "discountPrice": 169.0, "currency": "฿",
                "outOfStock": False, "pictures": ["https://img.example/a.jpg"]}]}}

    def fake_post(url, data, timeout):
        sent.update(data)
        return FakeResp()

    from outfit import affiliate
    monkeypatch.setattr(affiliate.requests, "post", fake_post)
    client = app.test_client()
    login(client)
    token = csrf(client, "/post")
    r = client.post("/api/lookup-price", json={"url": "https://www.lazada.co.th/products/pdp-i5133454218-s21678241506.html"},
                    headers={"X-CSRF-Token": token})
    body = r.get_json()
    assert body["ok"] and body["price"] == 169 and body["name"] == "เสื้อยืด Chaewon"
    assert sent["productIds"] == "[5133454218]" and sent["offerType"] == "1"
    # other shops are not looked up
    r = client.post("/api/lookup-price", json={"url": "https://shopee.co.th/product/1/2"}, headers={"X-CSRF-Token": token})
    assert r.get_json()["ok"] is False and r.get_json()["reason"] == "no_price"


def test_price_lookup_needs_login(client):
    token = csrf(client, "/login")
    r = client.post("/api/lookup-price", json={"url": "https://www.lazada.co.th/products/pdp-i1-s2.html"},
                    headers={"X-CSRF-Token": token, "Accept": "application/json"})
    assert r.status_code == 401



def test_long_thai_shopee_link_is_trimmed_not_cut(app, client):
    """Shopee links carry the Thai product name; percent-encoded they pass 500 characters."""
    long_url = ("https://shopee.co.th/" + "%E0%B9%80%E0%B8%AA%E0%B8%B7%E0%B9%89%E0%B8%AD-" * 20 +
                "KPA096--i.1116648358.25092367898?extraParams=%7B%22display_model_id%22%3A215855604654%7D&image_ids=th-111")
    assert len(long_url) > 500
    login(client)
    token = csrf(client, "/post")
    r = client.post("/post", data={**post_data(token, title="Long link", item_url=long_url, action="draft")})
    assert r.status_code == 302
    url = db(app).execute("SELECT url FROM items WHERE look_id = (SELECT MAX(id) FROM looks)").fetchone()[0]
    assert url == "https://shopee.co.th/product/1116648358/25092367898"



def test_lazada_prices_follow_lazada_after_posting(app, monkeypatch):
    app.config.update(LAZADA_APP_KEY="k", LAZADA_APP_SECRET="s", LAZADA_USER_TOKEN="t")
    live = {"price": 199.0}

    class FakeResp:
        def __init__(self, data):
            self.data = data

        def json(self):
            if self.data.get("productIds"):
                ids = self.data["productIds"].strip("[]").split(",")
                return {"code": "0", "result": {"data": [{"productId": int(i), "discountPrice": live["price"]} for i in ids]}}
            return {"code": "0", "result": {"data": {"urlBatchGetLinkInfoList": [{"regularPromotionLink": "https://s.lazada.co.th/s.X1"}]}}}

    from outfit import affiliate
    monkeypatch.setattr(affiliate.requests, "post", lambda url, data, timeout: FakeResp(data))
    client = app.test_client()
    login(client)
    token = csrf(client, "/post")
    client.post("/post", data=post_data(token, title="Live price", item_name="Laz top", item_price="250",
                                        item_url="https://www.lazada.co.th/products/pdp-i5133454218-s1.html", action="draft"))
    row = db(app).execute("SELECT price, price_checked_at FROM items WHERE name = 'Laz top'").fetchone()
    assert row["price"] == 199 and row["price_checked_at"]   # posted ฿250, Lazada says ฿199
    live["price"] = 149.0                                    # price drops on Lazada later
    with app.app_context():
        from outfit.affiliate import refresh_lazada_prices
        checked, changed = refresh_lazada_prices()
    assert changed >= 1
    assert db(app).execute("SELECT price FROM items WHERE name = 'Laz top'").fetchone()[0] == 149


def test_repair_links_trims_cut_lazada_links(app):
    conn = db(app)
    item = conn.execute("SELECT id FROM items WHERE platform = 'Lazada' LIMIT 1").fetchone()[0]
    conn.execute("UPDATE items SET url = ? WHERE id = ?", ("https://www.lazada.co.th/products/qrhyk-2026-i16349790620-s1" + "x" * 30, item))
    conn.commit()
    with app.app_context():
        from outfit.affiliate import repair_links
        fixed, broken = repair_links()
    assert db(app).execute("SELECT url FROM items WHERE id = ?", (item,)).fetchone()[0] == "https://www.lazada.co.th/products/pdp-i16349790620.html"



def test_thai_and_english_switch(app, client):
    page = client.get("/", headers={"Accept-Language": "en"}).get_data(as_text=True)
    assert "Discover" in page and "Taenglook" in page
    r = client.get("/lang/th?next=/swipe")
    assert r.status_code == 302 and r.headers["Location"].endswith("/swipe")
    page = client.get("/").get_data(as_text=True)
    assert '<html lang="th">' in page and "ค้นหาลุค" in page and "ทางการ / งานแต่ง" in page
    look = client.get("/looks/1").get_data(as_text=True)
    assert "Soft beige wedding guest" in look          # what people typed stays as typed
    client.get("/lang/en?next=/")
    assert "ค้นหาลุค" not in client.get("/").get_data(as_text=True)


def test_thai_browser_gets_thai_by_default(client):
    assert '<html lang="th">' in client.get("/", headers={"Accept-Language": "th-TH,th;q=0.9"}).get_data(as_text=True)



def test_post_form_has_no_sizes_box_and_sizes_come_from_pieces(app, client):
    login(client)
    page = client.get("/post").get_data(as_text=True)
    assert "Sizes this look comes in" not in page
    token = csrf(client, "/post")
    r = client.post("/post", data={**post_data(token, title="No sizes box", sizes="", item_size="M / L"),
                                   "photos": (tiny_jpeg(), "a.jpg")}, content_type="multipart/form-data")
    assert r.status_code == 302
    assert db(app).execute("SELECT sizes FROM looks WHERE title = 'No sizes box'").fetchone()[0] == "M,L"



def test_feed_is_random_by_default_and_stable_with_a_seed(client):
    import re as _re
    ids = lambda html: list(dict.fromkeys(_re.findall(r'href="/looks/(\d+)"', html)))
    page = client.get("/").get_data(as_text=True)
    assert 'value="random" selected' in page
    a = ids(client.get("/?seed=11").get_data(as_text=True))
    b = ids(client.get("/?seed=11").get_data(as_text=True))
    c = ids(client.get("/?seed=4321").get_data(as_text=True))
    assert a == b and a != c
    more = client.get("/?seed=11&page=2").get_data(as_text=True)
    assert len(set(ids(more))) == len(ids(more))  # no look twice



def test_admin_reject_needs_a_reason_and_tells_the_poster(app):
    admin = admin_client(app)
    conn = db(app)
    item = conn.execute("""SELECT i.id, i.name, l.user_id, u.email FROM items i JOIN looks l ON l.id = i.look_id
                           JOIN users u ON u.id = l.user_id WHERE l.status = 'live' AND u.role = 'member' LIMIT 1""").fetchone()
    token = csrf(admin, "/admin/posts")
    admin.post(f"/admin/items/{item['id']}/link", data={"csrf_token": token, "action": "reject", "reason": ""})
    assert db(app).execute("SELECT link_status FROM items WHERE id = ?", (item["id"],)).fetchone()[0] != "rejected"
    admin.post(f"/admin/items/{item['id']}/link", data={"csrf_token": token, "action": "reject", "reason": "Opens a different shirt"})
    row = db(app).execute("SELECT link_status, reject_reason FROM items WHERE id = ?", (item["id"],)).fetchone()
    assert row["link_status"] == "rejected" and row["reject_reason"] == "Opens a different shirt"
    poster = app.test_client()
    login(poster, item["email"], "Member1234")
    assert 'class="bell-count"' in poster.get("/").get_data(as_text=True)
    page = poster.get("/me/notifications").get_data(as_text=True)
    assert "Opens a different shirt" in page and item["name"] in page
    assert 'class="bell-count"' not in poster.get("/").get_data(as_text=True)  # read now
    look_id = db(app).execute("SELECT look_id FROM items WHERE id = ?", (item["id"],)).fetchone()[0]
    assert db(app).execute("SELECT status FROM looks WHERE id = ?", (look_id,)).fetchone()[0] == "live"  # post stays up
    # poster pastes a new link -> rejection cleared, back to "not checked yet" for the admin
    look = poster.get(f"/looks/{look_id}/edit").get_data(as_text=True)
    assert "Opens a different shirt" in look
    conn = db(app)
    rows = conn.execute("SELECT id, name, url, price, size, fit_note FROM items WHERE look_id = ? ORDER BY position, id", (look_id,)).fetchall()
    lk = conn.execute("SELECT title, occasion, gender, style FROM looks WHERE id = ?", (look_id,)).fetchone()
    photos = [r[0] for r in conn.execute("SELECT path FROM look_photos WHERE look_id = ?", (look_id,)).fetchall()]
    token = csrf(poster, f"/looks/{look_id}/edit")
    data = {"csrf_token": token, "title": lk["title"], "occasion": lk["occasion"], "gender": lk["gender"], "style": lk["style"], "confirm": "1",
            "action": "post", "keep_photo": photos, "item_id": [str(r["id"]) for r in rows], "item_name": [r["name"] for r in rows],
            "item_url": ["https://shopee.co.th/product/999/888" if r["id"] == item["id"] else r["url"] for r in rows],
            "item_price": [str(r["price"]) for r in rows], "item_size": [r["size"] for r in rows], "item_fit": [r["fit_note"] for r in rows]}
    assert poster.post(f"/looks/{look_id}/edit", data=data).status_code == 302
    row = db(app).execute("SELECT link_status, reject_reason FROM items WHERE id = ?", (item["id"],)).fetchone()
    assert row["link_status"] == "unchecked" and row["reject_reason"] == ""



def _fake_lazada(monkeypatch, app):
    app.config.update(LAZADA_APP_KEY="k", LAZADA_APP_SECRET="s", LAZADA_USER_TOKEN="t")

    class FakeResp:
        def __init__(self, data):
            self.data = data

        def json(self):
            if "productIds" in self.data:
                return {"code": "0", "result": {"data": []}}
            return {"code": "0", "result": {"data": {"urlBatchGetLinkInfoList": [{"regularPromotionLink": "https://s.lazada.co.th/s.OK1"}]}}}

    from outfit import affiliate
    monkeypatch.setattr(affiliate.requests, "post", lambda url, data, timeout: FakeResp(data))


def test_all_lazada_post_goes_live_at_once(app, client, monkeypatch):
    _fake_lazada(monkeypatch, app)
    login(client)
    token = csrf(client, "/post")
    r = client.post("/post", data={**post_data(token, title="Only Lazada", item_url="https://www.lazada.co.th/products/pdp-i123456-s1.html"),
                                   "photos": (tiny_jpeg(), "a.jpg")}, content_type="multipart/form-data")
    look_id = int(r.headers["Location"].rsplit("/", 1)[1])
    assert db(app).execute("SELECT approval FROM looks WHERE id = ?", (look_id,)).fetchone()[0] == "approved"
    assert f'href="/looks/{look_id}"' in app.test_client().get("/?sort=new").get_data(as_text=True)


def test_shopee_post_waits_for_admin_then_goes_live(app, client):
    login(client)
    token = csrf(client, "/post")
    r = client.post("/post", data={**post_data(token, title="Has Shopee"), "photos": (tiny_jpeg(), "a.jpg")},
                    content_type="multipart/form-data")
    look_id = int(r.headers["Location"].rsplit("/", 1)[1])
    assert db(app).execute("SELECT approval FROM looks WHERE id = ?", (look_id,)).fetchone()[0] == "pending"
    guest = app.test_client()
    assert f'href="/looks/{look_id}"' not in guest.get("/?sort=new").get_data(as_text=True)
    assert guest.get(f"/looks/{look_id}").status_code == 404           # not public yet
    assert "Waiting for an admin" in client.get(f"/looks/{look_id}").get_data(as_text=True)  # poster sees it
    admin = admin_client(app)
    assert "Has Shopee" in admin.get("/admin/approvals").get_data(as_text=True)
    t = csrf(admin, "/admin/approvals")
    admin.post(f"/admin/looks/{look_id}/approval", data={"csrf_token": t, "action": "reject", "reason": ""})
    assert db(app).execute("SELECT approval FROM looks WHERE id = ?", (look_id,)).fetchone()[0] == "pending"  # reason required
    admin.post(f"/admin/looks/{look_id}/approval", data={"csrf_token": t, "action": "reject", "reason": "Photo is blurry"})
    assert "Photo is blurry" in client.get("/me/posts").get_data(as_text=True)
    admin.post(f"/admin/looks/{look_id}/approval", data={"csrf_token": t, "action": "approve"})
    assert f'href="/looks/{look_id}"' in guest.get("/?sort=new").get_data(as_text=True)
    assert "approved" in client.get("/me/notifications").get_data(as_text=True)


def test_no_more_link_verification_on_public_pages(client):
    page = client.get("/").get_data(as_text=True)
    assert "Only verified links" not in page and ">Verified<" not in page
    assert "Not checked yet" not in client.get("/looks/1").get_data(as_text=True)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))


# ------------------------------------------------------------ retro theme
def test_retro_home_shows_a_look_with_its_shop_links(client):
    html = client.get("/").get_data(as_text=True)
    desk = html.split("data-desk", 1)[1].split("</section>", 1)[0]
    assert "css/retro.css" in html
    assert "/go/" in desk and "/looks/" in desk and 'href="/swipe"' in desk
    assert "data-desk" not in client.get("/?occasion=Date").get_data(as_text=True)  # a filtered feed goes straight to the looks


def test_classic_theme_brings_the_first_design_back(tmp_path):
    html = make_app(tmp_path, SITE_THEME="classic").test_client().get("/").get_data(as_text=True)
    assert "retro" not in html and "data-desk" not in html


def test_shared_links_show_the_logo_not_a_random_photo(client):
    for path in ("/", "/looks/1", "/login"):
        html = client.get(path).get_data(as_text=True)
        image = re.search(r'property="og:image" content="(http[^"]+)"', html).group(1)
        assert "/static/img/share.png" in image
    assert client.get("/static/img/share.png").status_code == 200


def test_retro_home_takes_turns_with_matching_links_and_budget(client):
    html = client.get("/").get_data(as_text=True)
    for part in ("win-look", "win-list", "win-budget"):
        assert len(re.findall(rf'class="win {part}" data-feature=', html)) == 8


# ------------------------------------------------------------ looks for women / men
def feed_ids(client, path):
    page = client.get(path).get_data(as_text=True).split('id="feed-title"', 1)[1]
    return {int(i) for i in re.findall(r'data-look="(\d+)"', page)}


def test_gender_filter_includes_looks_for_anyone(app, client):
    ids = {g: {r["id"] for r in db(app).execute("SELECT id FROM looks WHERE gender = ?", (g,))} for g in ("women", "men", "unisex")}
    assert all(ids.values())
    assert feed_ids(client, "/?gender=men&page=5") == ids["men"] | ids["unisex"]
    assert feed_ids(client, "/?gender=women&page=5") == ids["women"] | ids["unisex"]
    assert client.get("/?gender=nonsense").status_code == 200
    assert client.get("/swipe/deck?occasion=Date&gender=men").status_code == 200


def test_posting_needs_gender_and_admin_can_change_it(app, client):
    login(client)
    r = client.post("/post", data={**post_data(csrf(client, "/post")), "gender": "", "photos": (tiny_jpeg(), "a.jpg")},
                    content_type="multipart/form-data")
    assert r.status_code == 400 and "Pick who this look is for." in r.get_data(as_text=True)
    assert client.post("/admin/looks/1/gender", data={"csrf_token": csrf(client, "/"), "gender": "men"}).status_code == 403
    admin = app.test_client()
    login(admin, "admin@outfitideas.test", "Admin1234")
    admin.post("/admin/looks/1/gender", data={"csrf_token": csrf(admin, "/"), "gender": "men"})
    assert db(app).execute("SELECT gender FROM looks WHERE id = 1").fetchone()["gender"] == "men"


def test_old_database_gets_the_gender_column_and_keeps_its_looks(app):
    conn = db(app)
    n = conn.execute("SELECT COUNT(*) AS n FROM looks").fetchone()["n"]
    conn.execute("ALTER TABLE looks DROP COLUMN gender")
    conn.commit()
    conn.close()
    from outfit.db import init_db
    init_db(app)
    init_db(app)  # running it twice is fine
    rows = db(app).execute("SELECT gender FROM looks").fetchall()
    assert len(rows) == n and {r["gender"] for r in rows} == {"unisex"}


def test_no_size_filter_and_old_size_links_still_work(client):
    assert 'name="size"' not in client.get("/").get_data(as_text=True)
    assert feed_ids(client, "/?size=M&page=5") == feed_ids(client, "/?page=5")


def test_a_look_can_be_for_several_occasions(app, client):
    login(client)
    token = csrf(client, "/post")
    r = client.post("/post", data={**post_data(token, occasion=["Work", "Date"], title="Two occasions"),
                                   "photos": (tiny_jpeg(), "a.jpg")}, content_type="multipart/form-data")
    assert r.status_code == 302
    with app.app_context():
        from outfit.db import query
        from outfit.db import execute
        row = query("SELECT id, occasion FROM looks WHERE title = 'Two occasions'", one=True)
        execute("UPDATE looks SET approval = 'approved' WHERE id = ?", (row["id"],))  # Shopee link: an admin approves
    assert row["occasion"] == "Date,Work"
    for o in ("Date", "Work"):
        assert "Two occasions" in client.get(f"/?occasion={o}").get_data(as_text=True)
    assert "Two occasions" not in client.get("/?occasion=Party").get_data(as_text=True)
    r = client.post("/post", data={**post_data(token, occasion=[]), "photos": (tiny_jpeg(), "a.jpg")},
                    content_type="multipart/form-data")
    assert r.status_code == 400 and "Pick at least one occasion." in r.get_data(as_text=True)


def test_ig_links_are_no_longer_accepted(app, client):
    login(client)
    token = csrf(client, "/post")
    r = client.post("/post", data={**post_data(token, item_url="https://www.instagram.com/p/abc/"),
                                   "photos": (tiny_jpeg(), "a.jpg")}, content_type="multipart/form-data")
    assert r.status_code == 400 and "Shopee, TikTok Shop or Lazada" in r.get_data(as_text=True)


def test_swipe_can_use_every_occasion(client):
    page = client.get("/swipe").get_data(as_text=True)
    assert 'value="all"' in page and "Every occasion" in page
    deck = client.get("/swipe/deck?occasion=all").get_data(as_text=True)
    assert deck.count('"id":') > 7 or deck.count("data-id") > 7 or "Every occasion" in deck


def test_card_photo_links_to_the_look(client):
    page = client.get("/").get_data(as_text=True)
    assert '<a class="photo" href="/looks/' in page


def test_a_look_can_mix_two_styles_but_not_three(app, client):
    login(client)
    token = csrf(client, "/post")
    r = client.post("/post", data={**post_data(token, style=["Korean", "Minimal", "Street"]),
                                   "photos": (tiny_jpeg(), "a.jpg")}, content_type="multipart/form-data")
    assert r.status_code == 400 and "Pick one or two styles." in r.get_data(as_text=True)
    r = client.post("/post", data={**post_data(token, style=["Korean", "Sweet"], title="Two styles"),
                                   "photos": (tiny_jpeg(), "a.jpg")}, content_type="multipart/form-data")
    assert r.status_code == 302
    with app.app_context():
        from outfit.db import execute, query
        row = query("SELECT id, style FROM looks WHERE title = 'Two styles'", one=True)
        execute("UPDATE looks SET approval = 'approved' WHERE id = ?", (row["id"],))
    assert row["style"] == "Korean,Sweet"
    assert "Two styles" in client.get("/?style=Sweet").get_data(as_text=True)
    assert "Two styles" in client.get("/?style=Korean").get_data(as_text=True)
    assert "Two styles" not in client.get("/?style=Street").get_data(as_text=True)


def test_lazada_link_is_asked_by_product_id(app, monkeypatch):
    """A short link opens to /products/pdp-i123.html, which Lazada rejects as a url ("Invalid product")."""
    app.config.update(LAZADA_APP_KEY="k", LAZADA_APP_SECRET="s", LAZADA_USER_TOKEN="t")
    asked = []

    class FakeResp:
        def __init__(self, data):
            self.data = data

        def json(self):
            if self.data["inputType"] == "productId":
                return {"code": "0", "result": {"data": {"productBatchGetLinkInfoList": [
                    {"productId": self.data["inputValue"], "regularPromotionLink": "https://s.lazada.co.th/s.ours?sub_id1=look36"}]}}}
            return {"code": "0", "result": {"data": {"urlBatchGetLinkInfoList": [],
                                                     "errorInfoList": [{"errorMsg": "Invalid product"}]}}}

    from outfit import affiliate
    monkeypatch.setattr(affiliate.requests, "post",
                        lambda url, data, timeout: asked.append(data["inputType"]) or FakeResp(data))
    with app.test_request_context():
        link, err = affiliate.lazada_get_link("https://www.lazada.co.th/products/pdp-i5956700789.html", 36, "t")
    assert link == "https://s.lazada.co.th/s.ours?sub_id1=look36" and err is None
    assert asked == ["productId"]


def test_admin_sees_a_note_when_a_piece_earns_no_commission(app):
    client = admin_client(app)
    d = db(app)
    look = d.execute("SELECT id FROM looks WHERE status = 'live' LIMIT 1").fetchone()["id"]
    d.execute("UPDATE looks SET approval = 'pending' WHERE id = ?", (look,))
    d.execute("UPDATE items SET platform = 'Lazada', affiliate_url = NULL, affiliate_error = 'Lazada didn''t return a link for this product.' WHERE look_id = ?", (look,))
    first = d.execute("SELECT id FROM items WHERE look_id = ? ORDER BY id LIMIT 1", (look,)).fetchone()["id"]
    d.execute("UPDATE items SET affiliate_url = 'https://s.lazada.co.th/s.ours', affiliate_error = '', commission = '9%' WHERE id = ?", (first,))
    d.commit()
    page = client.get("/admin/approvals").get_data(as_text=True)
    assert "No commission: Lazada gives no affiliate link" in page
    assert "Commission 9%" in page
    assert "earn no commission" in page or "earns no commission" in page
