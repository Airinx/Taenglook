"""Checks for the project requirements. Run: pytest -q"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sqlite3
from datetime import timedelta

import pyotp
import pytest

from outfit import create_app
from outfit.seed import run_seed
from outfit.server_session import ts, utcnow


@pytest.fixture()
def app(tmp_path):
    app = create_app({"DATABASE": str(tmp_path / "test.db"), "UPLOAD_DIR": str(tmp_path / "up"), "TESTING": True})
    run_seed(app.config["DATABASE"], upload_dir=app.config["UPLOAD_DIR"])
    return app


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
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    return conn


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
        "csrf_token": token, "title": "Test look", "occasion": "Date", "style": "Minimal", "sizes": "M",
        "item_id": "", "item_name": "Shirt", "item_url": "https://shopee.co.th/product/1/2", "item_price": "250",
        "item_size": "M", "item_fit": "", "confirm": "1", "action": "post", "photos": (buf, "me.png"),
    })
    assert r.status_code == 302
    row = db(app).execute("SELECT * FROM looks WHERE title = 'Test look'").fetchone()
    assert row["status"] == "live"


def test_health_check(client):
    assert client.get("/healthz").get_json() == {"status": "ok"}


# ------------------------------------------------------------ Google sign-in
def test_google_button_shows_and_explains_when_not_set_up(client):
    assert "Log in with Google" in client.get("/login").get_data(as_text=True)
    assert "Sign up with Google" in client.get("/signup").get_data(as_text=True)
    r = client.get("/login/google?from=signup")
    assert r.status_code == 302 and "/signup" in r.headers["Location"]
    assert "GOOGLE_CLIENT_ID" in client.get("/signup").get_data(as_text=True)


@pytest.fixture()
def google_app(tmp_path):
    app = create_app({"DATABASE": str(tmp_path / "g.db"), "UPLOAD_DIR": str(tmp_path / "up"), "TESTING": True,
                      "GOOGLE_CLIENT_ID": "test-id", "GOOGLE_CLIENT_SECRET": "test-secret",
                      "GOOGLE_REDIRECT_URI": "http://localhost/login/google/callback"})
    run_seed(app.config["DATABASE"], upload_dir=app.config["UPLOAD_DIR"])
    return app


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


def test_poster_cannot_paste_short_affiliate_links(app, client):
    login(client)
    token = csrf(client, "/post")
    r = client.post("/post", data={
        "csrf_token": token, "title": "Short", "occasion": "Date", "style": "Minimal", "sizes": "M",
        "item_id": "", "item_name": "Shirt", "item_url": "https://s.shopee.co.th/abc123", "item_price": "250",
        "item_size": "M", "item_fit": "", "confirm": "1", "action": "draft"})
    assert r.status_code == 400 and "full product link" in r.get_data(as_text=True)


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
        "csrf_token": token, "title": "Lazada look", "occasion": "Date", "style": "Minimal", "sizes": "M",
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
        "csrf_token": token, "title": "Down", "occasion": "Date", "style": "Minimal", "sizes": "M",
        "item_id": "", "item_name": "Skirt", "item_url": "https://www.lazada.co.th/products/i9-s9.html",
        "item_price": "200", "item_size": "M", "item_fit": "", "confirm": "1", "action": "draft"})
    assert r.status_code == 302
    row = db(app).execute("SELECT affiliate_url, affiliate_error FROM items WHERE name = 'Skirt'").fetchone()
    assert row["affiliate_url"] is None and "Lazada" in row["affiliate_error"]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
