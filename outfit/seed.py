"""Demo data: `flask --app outfit seed` (add --reset to start over).

Creates three roles' worth of accounts, 30 looks with shop pieces, and
30 days of simulated clicks and saves so the dashboards have numbers.
All shop links are demo links and all earnings are simulated.
"""
import os
import random
from datetime import timedelta
from pathlib import Path

import click
from flask import current_app
from flask.cli import with_appcontext

from .db import connect
from .security import hash_password
from .server_session import ts, utcnow


USERS = [
    # email, username, display name, role, bio
    ("admin@outfitideas.test", "admin", "Admin team", "admin", "Keeps links checked and the feed tidy."),
    ("mint@outfitideas.test", "mintstyle", "Mint", "member", "Minimal · formal looks under ฿1,000"),
    ("kaew@outfitideas.test", "kaewkaew", "Kaew", "member", "Concert fits and Y2K thrift finds"),
    ("pp@outfitideas.test", "pp.ootd", "PP", "member", "Work and interview outfits for first jobbers"),
    ("namwan@outfitideas.test", "namwan.wears", "Namwan", "member", "Cafe days, linen and soft colours"),
    ("tonkla@outfitideas.test", "tonkla.fit", "Tonkla", "member", "Street and smart casual for guys"),
]

# title, occasion, style, sizes, poster, (bg, top, bottom, shape), pieces
# piece = (name, platform, price, size, fit note)
LOOKS = [
    ("Soft beige wedding guest", "Formal / wedding", "Minimal", "S,M", "mintstyle", ("#E9DFCF", "#CDB79A", "#CDB79A", "dress"),
     [("Satin slip dress, beige", "Shopee", 450, "M", "fits true to size"), ("Pearl hair clip set", "TikTok Shop", 89, "Free size", ""),
      ("Strappy block heels", "Shopee", 279, "EU 37–38", ""), ("Mini pearl shoulder bag", "Shopee", 72, "One size", "")]),
    ("All-black formal, minimal", "Formal / wedding", "Minimal", "M", "mintstyle", ("#E4E0D8", "#1E1E1E", "#1E1E1E", "pants"),
     [("Black crepe blazer", "Shopee", 390, "M", "slightly roomy"), ("Wide-leg black trousers", "Shopee", 290, "M", ""), ("Pointed black flats", "Shopee", 80, "EU 38", "")]),
    ("Pastel garden party", "Formal / wedding", "Korean", "Free size", "namwan.wears", ("#EEE6EA", "#E6C9D3", "#E6C9D3", "dress"),
     [("Puff-sleeve midi dress, pink", "Lazada", 590, "Free size", "stretchy waist"), ("Ribbon hair tie", "Lazada", 45, "Free size", ""),
      ("Mary Jane flats, cream", "Lazada", 260, "EU 37", ""), ("Woven mini bag", "Lazada", 85, "One size", "")]),
    ("Navy satin evening", "Formal / wedding", "Minimal", "S,M,L", "mintstyle", ("#E1E3E6", "#283A5B", "#283A5B", "dress"),
     [("Navy satin cowl dress", "Shopee", 520, "S–L", "size down if between"), ("Silver drop earrings", "Shopee", 120, "Free size", ""), ("Clear strap sandals", "Shopee", 300, "EU 36–40", "")]),
    ("Champagne midi + blazer", "Formal / wedding", "Smart casual", "S,M", "pp.ootd", ("#EDE5D6", "#D9C29C", "#E8D9BC", "skirt"),
     [("Oversized blazer, oat", "Shopee", 420, "S–M", ""), ("Champagne satin midi skirt", "Lazada", 330, "S–M", ""),
      ("Kitten heels, nude", "Shopee", 290, "EU 37", ""), ("Gold hoop earrings", "Lazada", 80, "Free size", "")]),
    ("Sage green wrap dress", "Formal / wedding", "Korean", "M,L", "namwan.wears", ("#E5E9E1", "#A9B89A", "#A9B89A", "dress"),
     [("Sage wrap midi dress", "TikTok Shop", 450, "M–L", "ties adjust the waist"), ("Beige slingback heels", "TikTok Shop", 190, "EU 38", ""), ("Pearl stud set", "TikTok Shop", 50, "Free size", "")]),
    ("Classic white shirt + slacks", "Interview", "Smart casual", "S,M,L,XL", "pp.ootd", ("#E7E5E0", "#F6F4EE", "#3A3A3A", "pants"),
     [("Cotton white shirt", "Shopee", 290, "S–XL", "crisp, not see-through"), ("Charcoal straight slacks", "Shopee", 350, "S–XL", ""),
      ("Black loafers", "Shopee", 150, "EU 36–41", ""), ("Thin leather belt", "Shopee", 60, "One size", "")]),
    ("Lilac two-piece set", "Formal / wedding", "Korean", "Free size", "namwan.wears", ("#ECE8F0", "#C7B9DA", "#C7B9DA", "skirt"),
     [("Lilac cropped jacket", "Shopee", 360, "Free size", ""), ("Lilac pleated skirt", "Shopee", 280, "Free size", ""), ("Cream ballet flats", "Shopee", 80, "EU 37", "")]),
    ("Y2K concert night", "Concert / themed", "Y2K", "Free size", "kaewkaew", ("#E8E3EC", "#3B2F4A", "#8FA7C9", "pants"),
     [("Silver baby tee", "Shopee", 190, "Free size", "short crop"), ("Low-rise flare jeans", "Shopee", 490, "Free size", ""),
      ("Chunky platform sneakers", "Shopee", 390, "EU 38", ""), ("Butterfly hair clips", "Shopee", 60, "Free size", ""), ("Star mini bag", "Shopee", 120, "One size", "")]),
    ("Pink-theme concert fit", "Concert / themed", "Y2K", "S,M", "kaewkaew", ("#F1E4E8", "#E7A9BE", "#F3F0EC", "skirt"),
     [("Pink ribbon cardigan", "TikTok Shop", 290, "S–M", ""), ("White tennis skirt", "TikTok Shop", 220, "S–M", "has shorts inside"),
      ("Pink knee socks", "TikTok Shop", 59, "Free size", ""), ("Heart glow stick holder", "TikTok Shop", 79, "One size", "")]),
    ("All-white fan meeting", "Concert / themed", "Korean", "M", "kaewkaew", ("#EAE8E2", "#F7F5F0", "#F7F5F0", "pants"),
     [("White oversized shirt", "Shopee", 250, "M", ""), ("White wide jeans", "Shopee", 390, "M", ""), ("White canvas shoes", "Shopee", 290, "EU 39", "")]),
    ("Black band-tee rock night", "Concert / themed", "Street", "M,L", "tonkla.fit", ("#E2E0DC", "#2A2A2A", "#4A4F57", "pants"),
     [("Band print tee", "Shopee", 199, "M–L", "boxy"), ("Grey cargo pants", "Shopee", 450, "M–L", ""), ("Black high-top sneakers", "Shopee", 590, "EU 41–43", "")]),
    ("Denim on denim festival", "Concert / themed", "Vintage", "S,M,L", "kaewkaew", ("#E3E6EA", "#7D95B5", "#5D7698", "pants"),
     [("Light denim shirt", "Lazada", 320, "S–L", ""), ("Straight dark jeans", "Lazada", 450, "S–L", ""), ("Brown cowboy boots", "Lazada", 690, "EU 38", ""), ("Bandana", "Lazada", 49, "Free size", "")]),
    ("Linen cafe set", "Cafe / hangout", "Minimal", "S", "namwan.wears", ("#ECE6DA", "#E2D6BF", "#E2D6BF", "pants"),
     [("Linen button shirt, oat", "TikTok Shop", 290, "S", "relaxed"), ("Linen drawstring pants", "TikTok Shop", 260, "S", ""), ("Woven slide sandals", "TikTok Shop", 70, "EU 37", "")]),
    ("Weekend cafe stripes", "Cafe / hangout", "Korean", "S,M,L", "namwan.wears", ("#E7E9EC", "#C4CFDE", "#E9E2D2", "skirt"),
     [("Blue stripe shirt", "Shopee", 240, "S–L", ""), ("Cream midi skirt", "Shopee", 290, "S–L", ""), ("White sneakers", "Shopee", 350, "EU 37–39", "")]),
    ("Brown tones coffee date", "Cafe / hangout", "Vintage", "M", "mintstyle", ("#ECE3D8", "#8C6A4F", "#D7C4A8", "pants"),
     [("Brown knit vest", "IG shop", 350, "M", ""), ("Cream wide trousers", "Shopee", 320, "M", ""), ("Brown loafers", "Shopee", 290, "EU 38", "")]),
    ("Oversized tee + shorts", "Cafe / hangout", "Street", "M,L,XL", "tonkla.fit", ("#E6E4E0", "#B6B9A4", "#3E4249", "pants"),
     [("Olive oversized tee", "Shopee", 199, "M–XL", ""), ("Black nylon shorts", "Shopee", 250, "M–XL", ""), ("Grey running shoes", "Shopee", 450, "EU 41–44", "")]),
    ("Red dinner date", "Date", "Minimal", "S,M", "mintstyle", ("#EFE4E0", "#A63A32", "#A63A32", "dress"),
     [("Red square-neck dress", "Shopee", 490, "S–M", ""), ("Black strappy heels", "Shopee", 320, "EU 37", ""), ("Gold chain necklace", "Shopee", 90, "Free size", "")]),
    ("Movie night knit", "Date", "Korean", "Free size", "namwan.wears", ("#E9E6E1", "#D8C6AE", "#46546A", "skirt"),
     [("Cream cable knit", "Lazada", 390, "Free size", "warm for cinemas"), ("Navy pleated mini", "Lazada", 250, "Free size", ""), ("Brown Mary Janes", "Lazada", 290, "EU 37", "")]),
    ("Smart casual first date", "Date", "Smart casual", "M,L", "tonkla.fit", ("#E4E6E8", "#DCE3EA", "#2F3B4C", "pants"),
     [("Light blue oxford shirt", "Shopee", 320, "M–L", ""), ("Navy chinos", "Shopee", 390, "M–L", ""), ("White leather sneakers", "Shopee", 490, "EU 42", "")]),
    ("Interview navy suit", "Interview", "Smart casual", "S,M,L", "pp.ootd", ("#E3E5E8", "#2D3C55", "#2D3C55", "pants"),
     [("Navy fitted blazer", "Shopee", 590, "S–L", ""), ("Navy tailored pants", "Shopee", 390, "S–L", ""), ("White silk-feel blouse", "Shopee", 250, "S–L", ""), ("Nude low pumps", "Shopee", 290, "EU 37", "")]),
    ("Minimal interview, grey", "Interview", "Minimal", "M", "mintstyle", ("#E6E5E2", "#BFBDB8", "#55565A", "skirt"),
     [("Grey fine knit top", "Lazada", 290, "M", ""), ("Charcoal pencil skirt", "Lazada", 260, "M", "knee length"), ("Black block pumps", "Lazada", 350, "EU 38", "")]),
    ("Office smart casual", "Work", "Smart casual", "S,M,L", "pp.ootd", ("#E8E6E1", "#EDE4D3", "#7A6A58", "pants"),
     [("Cream polo knit", "Shopee", 290, "S–L", ""), ("Taupe straight trousers", "Shopee", 350, "S–L", ""), ("Black loafers", "Shopee", 150, "EU 36–41", ""), ("Canvas tote", "Shopee", 120, "One size", "")]),
    ("Monday shirt dress", "Work", "Minimal", "M,L", "pp.ootd", ("#E5E8E6", "#9FB2AC", "#9FB2AC", "dress"),
     [("Sage shirt dress", "TikTok Shop", 420, "M–L", "belt included"), ("Tan flats", "TikTok Shop", 190, "EU 38", ""), ("Simple watch", "TikTok Shop", 150, "One size", "")]),
    ("Office knit + wide pants", "Work", "Korean", "Free size", "namwan.wears", ("#ECE7E1", "#E8D2C0", "#2F2F2F", "pants"),
     [("Peach knit vest", "Shopee", 220, "Free size", ""), ("Black wide pants", "Shopee", 290, "Free size", ""), ("White shirt", "Shopee", 190, "Free size", ""), ("Black mules", "Shopee", 250, "EU 37", "")]),
    ("Birthday party sparkle", "Party", "Y2K", "S,M", "kaewkaew", ("#ECE6EE", "#C9B3D6", "#2B2B2B", "skirt"),
     [("Sequin halter top", "Shopee", 290, "S–M", ""), ("Black satin mini skirt", "Shopee", 250, "S–M", ""), ("Silver strappy heels", "Shopee", 390, "EU 37", "")]),
    ("Pool party linen", "Party", "Minimal", "M,L", "tonkla.fit", ("#E4E9EA", "#F1EDE4", "#C6B79E", "pants"),
     [("White linen shirt", "Lazada", 320, "M–L", ""), ("Beige linen shorts", "Lazada", 260, "M–L", ""), ("Leather sandals", "Lazada", 350, "EU 42", "")]),
    ("Thai-theme party", "Party", "Vintage", "Free size", "namwan.wears", ("#ECE4D9", "#C9A15E", "#6B3B3B", "skirt"),
     [("Gold lace blouse", "IG shop", 450, "Free size", ""), ("Maroon wrap sarong skirt", "IG shop", 390, "Free size", ""), ("Gold flat sandals", "Shopee", 220, "EU 38", "")]),
    ("Street smart casual", "Work", "Street", "L,XL", "tonkla.fit", ("#E2E3E2", "#6E7468", "#2C2F33", "pants"),
     [("Olive overshirt", "Shopee", 450, "L–XL", ""), ("Black tapered pants", "Shopee", 350, "L–XL", ""), ("Black minimal sneakers", "Shopee", 590, "EU 43", "")]),
    ("Black tie for him", "Formal / wedding", "Smart casual", "M,L", "tonkla.fit", ("#E1E1E1", "#1F2125", "#1F2125", "pants"),
     [("Black slim suit jacket", "Shopee", 790, "M–L", ""), ("Black suit pants", "Shopee", 450, "M–L", ""), ("White dress shirt", "Shopee", 250, "M–L", ""), ("Black derby shoes", "Shopee", 590, "EU 42", "")]),
]

GENDER = {t: "unisex" for t in ("Denim on denim festival", "Office smart casual", "All-white fan meeting", "Oversized tee + shorts")}

PLATFORM_URLS = {
    "Shopee": "https://shopee.co.th/product/{a}/{b}",
    "TikTok Shop": "https://shop.tiktok.com/view/product/{a}{b}",
    "Lazada": "https://www.lazada.co.th/products/i{a}-s{b}.html",
    "IG shop": "https://www.instagram.com/p/demo{a}/",
}


def figure_svg(bg, top, bottom, shape, seed):
    """A flat, editorial stand-in for a full-body photo (3:4)."""
    rnd = random.Random(seed)
    skin = rnd.choice(["#D9B99B", "#C9A27E", "#E3C6AA", "#B98C68"])
    hair = rnd.choice(["#2A2420", "#4A372B", "#1C1C1C", "#6B4A35"])
    shoe = "#2A2622" if rnd.random() < 0.6 else "#EFE9DE"
    floor = "#00000014"
    parts = [f'<rect width="300" height="400" fill="{bg}"/>',
             f'<rect y="330" width="300" height="70" fill="{floor}"/>',
             f'<ellipse cx="150" cy="352" rx="62" ry="8" fill="#00000012"/>',
             f'<path d="M128 62 Q150 30 172 62 L174 92 Q150 104 126 92 Z" fill="{hair}"/>',
             f'<ellipse cx="150" cy="70" rx="19" ry="23" fill="{skin}"/>',
             f'<rect x="143" y="90" width="14" height="14" fill="{skin}"/>']
    if shape == "dress":
        parts.append(f'<path d="M118 104 Q150 96 182 104 L188 160 L214 300 Q150 312 86 300 L112 160 Z" fill="{top}"/>')
        parts.append(f'<rect x="126" y="300" width="14" height="40" fill="{skin}"/><rect x="160" y="300" width="14" height="40" fill="{skin}"/>')
    elif shape == "skirt":
        parts.append(f'<path d="M116 104 Q150 96 184 104 L190 186 L110 186 Z" fill="{top}"/>')
        parts.append(f'<path d="M112 184 L188 184 L206 268 Q150 278 94 268 Z" fill="{bottom}"/>')
        parts.append(f'<rect x="128" y="268" width="14" height="72" fill="{skin}"/><rect x="158" y="268" width="14" height="72" fill="{skin}"/>')
    else:
        parts.append(f'<path d="M114 104 Q150 96 186 104 L192 196 L108 196 Z" fill="{top}"/>')
        parts.append(f'<path d="M112 194 L188 194 L184 340 L156 340 L150 230 L144 340 L116 340 Z" fill="{bottom}"/>')
    parts.append(f'<path d="M114 106 L96 196 L106 198 L124 120 Z" fill="{top}"/><path d="M186 106 L204 196 L194 198 L176 120 Z" fill="{top}"/>')
    parts.append(f'<circle cx="100" cy="202" r="6" fill="{skin}"/><circle cx="200" cy="202" r="6" fill="{skin}"/>')
    parts.append(f'<rect x="118" y="338" width="28" height="9" rx="4" fill="{shoe}"/><rect x="154" y="338" width="28" height="9" rx="4" fill="{shoe}"/>')
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 400">' + "".join(parts) + "</svg>"


def run_seed(db_path, reset=False, upload_dir=None, database_url=""):
    # Demo photos go next to uploaded photos, on the persistent disk.
    seed_dir = Path(upload_dir or Path(db_path).parent / "uploads") / "seed"
    seed_dir.mkdir(parents=True, exist_ok=True)
    conn = connect({"DATABASE": db_path, "DATABASE_URL": database_url or os.environ.get("DATABASE_URL", "")})
    if reset:
        for table in ("audit_log", "reports", "clicks", "saves", "items", "look_photos", "looks", "sessions", "users"):
            conn.execute(f"DELETE FROM {table}")
        conn.commit()
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        conn.close()
        return None

    admin_pw = os.environ.get("SEED_ADMIN_PASSWORD", "Admin1234")
    member_pw = os.environ.get("SEED_MEMBER_PASSWORD", "Member1234")
    ids = {}
    for email, username, name, role, bio in USERS:
        cur = conn.execute(
            "INSERT INTO users (email, username, display_name, bio, role, password_hash, email_verified, policy_version) VALUES (?, ?, ?, ?, ?, ?, 1, 1)",
            (email, username, name, bio, role, hash_password(admin_pw if role == "admin" else member_pw)),
        )
        ids[username] = cur.lastrowid

    rnd = random.Random(42)
    now = utcnow()
    look_ids = []
    for n, (title, occasion, style, sizes, poster, palette, pieces) in enumerate(LOOKS):
        created = now - timedelta(days=rnd.randint(1, 40), hours=rnd.randint(0, 23))
        cur = conn.execute(
            "INSERT INTO looks (user_id, title, occasion, gender, style, sizes, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'live', ?, ?)",
            (ids[poster], title, occasion, GENDER.get(title) or ("men" if poster == "tonkla.fit" else "women"), style, sizes, ts(created), ts(created)),
        )
        look_id = cur.lastrowid
        look_ids.append(look_id)
        for view in range(3):
            name = f"look{look_id}_{view}.svg"
            bg = palette[0] if view == 0 else ("#E8E1D4" if view == 1 else "#DDD5C6")
            (seed_dir / name).write_text(figure_svg(bg, *palette[1:], seed=look_id * 10 + view), encoding="utf-8")
            conn.execute("INSERT INTO look_photos (look_id, path, position) VALUES (?, ?, ?)",
                         (look_id, f"/uploads/seed/{name}", view))
        for pos, (iname, platform, price, size, fit) in enumerate(pieces):
            url = PLATFORM_URLS[platform].format(a=rnd.randint(100000, 999999), b=rnd.randint(1000000, 9999999))
            status = "verified" if rnd.random() < 0.7 else "unchecked"
            conn.execute(
                "INSERT INTO items (look_id, name, platform, url, price, size, fit_note, link_status, position) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (look_id, iname, platform, url, price, size, fit, status, pos),
            )

    # Simulated activity for the last 30 days.
    members = [ids[u] for u in ids if u != "admin"]
    items = conn.execute("SELECT id, look_id FROM items").fetchall()
    weights = {lid: rnd.uniform(0.3, 3.0) for lid in look_ids}
    item_weights = [weights[i["look_id"]] for i in items]
    for _ in range(2400):
        it = rnd.choices(items, weights=item_weights)[0]
        when = now - timedelta(days=rnd.random() * 30)
        conn.execute("INSERT INTO clicks (item_id, look_id, user_id, created_at) VALUES (?, ?, ?, ?)",
                     (it["id"], it["look_id"], rnd.choice(members + [None, None]), ts(when)))
    for uid in members:
        for lid in rnd.sample(look_ids, 9):
            conn.execute("INSERT INTO saves (user_id, look_id, created_at) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                         (uid, lid, ts(now - timedelta(days=rnd.random() * 30))))

    # One broken link and a few open reports for the admin to handle.
    navy = conn.execute("SELECT id FROM looks WHERE title = 'Navy satin evening'").fetchone()["id"]
    conn.execute("UPDATE items SET link_status = 'broken' WHERE id = (SELECT id FROM items WHERE look_id = ? ORDER BY position DESC LIMIT 1)", (navy,))
    y2k = conn.execute("SELECT id FROM looks WHERE title = 'Y2K concert night'").fetchone()["id"]
    office = conn.execute("SELECT id FROM looks WHERE title = 'Office smart casual'").fetchone()["id"]
    for look_id, reason, who in [
        (navy, "A link is broken or looks unsafe", "kaewkaew"), (navy, "A link is broken or looks unsafe", "pp.ootd"),
        (navy, "Wrong price or size", "namwan.wears"), (y2k, "Photo doesn't match the items", "mintstyle"),
        (y2k, "Photo doesn't match the items", "tonkla.fit"), (office, "Wrong price or size", "namwan.wears"),
    ]:
        conn.execute("INSERT INTO reports (look_id, reporter_id, reason, created_at) VALUES (?, ?, ?, ?)",
                     (look_id, ids[who], reason, ts(now - timedelta(days=rnd.randint(0, 2), hours=rnd.randint(1, 20)))))
    conn.commit()
    conn.close()
    return admin_pw, member_pw


@click.command("seed")
@click.option("--reset", is_flag=True, help="Delete all data first.")
@with_appcontext
def seed_command(reset):
    result = run_seed(current_app.config["DATABASE"], reset=reset, upload_dir=current_app.config["UPLOAD_DIR"],
                      database_url=current_app.config["DATABASE_URL"])
    if result is None:
        click.echo("The database already has users. Run `flask --app outfit seed --reset` to start over.")
        return
    admin_pw, member_pw = result
    click.echo("Demo data added.")
    click.echo(f"  Admin:   admin@outfitideas.test / {admin_pw}")
    click.echo(f"  Members: mint@outfitideas.test, kaew@outfitideas.test, pp@outfitideas.test ... / {member_pw}")
