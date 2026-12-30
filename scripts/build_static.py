"""Build a browse-only copy of the site for GitHub Pages.

    python scripts/build_static.py            -> writes ./_site

GitHub Pages can only serve files, so this renders the public pages
(feed, each occasion, each look, swipe intro) from the real Flask app with
demo data. Anything that needs the server (log-in, saving, posting, admin)
links to the full site instead: set FULL_SITE_URL to the full site address.
"""
import html
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote_plus, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from outfit import create_app  # noqa: E402
from outfit.looks import OCCASIONS  # noqa: E402
from outfit.seed import run_seed  # noqa: E402

PREFIX = os.environ.get("PAGES_PREFIX", "/outfit-ideas")   # https://<user>.github.io/<repo>
FULL = os.environ.get("FULL_SITE_URL", "").rstrip("/")
OUT = ROOT / "_site"


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def main():
    tmp = Path(tempfile.mkdtemp())
    app = create_app({"DATABASE": str(tmp / "p.db"), "UPLOAD_DIR": str(tmp / "uploads"), "TESTING": True,
                      "PREVIEW_MODE": True, "FULL_SITE_URL": FULL, "SESSION_COOKIE_SECURE": False})
    run_seed(app.config["DATABASE"], upload_dir=app.config["UPLOAD_DIR"])
    client = app.test_client()

    from outfit.db import query
    with app.app_context():
        look_ids = [r["id"] for r in query("SELECT id FROM looks WHERE status = 'live'")]

    # path the app would link to  ->  (request path, output folder)
    pages = {"/": ("/", "")}
    for o in OCCASIONS:
        pages[f"/?occasion={o}"] = (f"/?occasion={o}", f"occasion/{slug(o)}")
    for i in look_ids:
        pages[f"/looks/{i}"] = (f"/looks/{i}", f"looks/{i}")
    pages["/swipe"] = ("/swipe", "swipe")

    def page_url(folder):
        return f"{PREFIX}/{folder + '/' if folder else ''}"

    def rewrite(match):
        attr, url = match.group(1), html.unescape(match.group(2))
        if not url.startswith(PREFIX + "/") and url != PREFIX:
            return match.group(0)
        rest = url[len(PREFIX):] or "/"
        parts = urlsplit(rest)
        if parts.path.startswith(("/static/", "/uploads/")):
            return match.group(0)
        key = parts.path + (f"?{unquote_plus(parts.query)}" if parts.query else "")
        if attr == "href" and key in pages:
            new = page_url(pages[key][1]) + (f"#{parts.fragment}" if parts.fragment else "")
        elif FULL:
            new = FULL + rest
        else:
            new = page_url("")
        return f'{attr}="{html.escape(new)}"'

    if OUT.exists():
        shutil.rmtree(OUT)
    for _, (req, folder) in pages.items():
        resp = client.get(req, base_url=f"http://localhost{PREFIX}/")
        assert resp.status_code == 200, (req, resp.status_code)
        text = resp.get_data(as_text=True)
        text = re.sub(r'(href|action)="([^"]*)"', rewrite, text)
        # Demo photo paths are stored as "/uploads/..."; add the Pages prefix.
        text = text.replace('"/uploads/', f'"{PREFIX}/uploads/').replace('\\"/uploads/', f'\\"{PREFIX}/uploads/')
        target = OUT / folder / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    shutil.copytree(ROOT / "outfit" / "static", OUT / "static")
    shutil.copytree(Path(app.config["UPLOAD_DIR"]), OUT / "uploads")
    (OUT / ".nojekyll").write_text("")
    (OUT / "404.html").write_text((OUT / "index.html").read_text(encoding="utf-8"), encoding="utf-8")
    print(f"Built {len(pages)} pages into {OUT}")


if __name__ == "__main__":
    main()
