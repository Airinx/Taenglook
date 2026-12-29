# Why we built it this way

Short answers for "why did you use X?"

## Python + Flask (back end)
- **Readable for a 3-person team.** Every route is a plain function (`@bp.route("/looks/<id>")`), so anyone on the team can explain what a page does by reading one file.
- **Small and explicit.** Flask doesn't hide security behind magic. We wrote the server-side sessions, role checks and CSRF ourselves in about 200 lines, so we can show and explain each requirement in the code (`server_session.py`, `security.py`).
- **Good libraries for the hard parts:** Werkzeug for scrypt password hashing, Authlib for Google sign-in (OpenID Connect), pyotp for Google Authenticator codes, Pillow for safe photo uploads.
- **We already use Python** in our stats and data courses, so survey analysis and the website share one language.

## PostgreSQL (database)
- **Many people at once:** several web workers can write at the same time without locking each other out, which a single-file database can't do well.
- **Runs on AWS as a managed service (RDS)** with automatic backups, so posts and accounts aren't lost when the server restarts.
- **Real constraints:** foreign keys, unique emails and usernames, and CHECK rules on roles and statuses are enforced by the database itself, not only by our code.
- **Free and standard SQL**, the same as what we learn in class. `outfit/db.py` is the only file that talks to the database.
- SQLite stays as a fallback when `DATABASE_URL` isn't set, so tests and quick demos need nothing installed.

## HTML templates + CSS + small vanilla JavaScript (front end)
- **Server-rendered HTML (Jinja)** loads fast on phones. 95.1% of our survey respondents browse on their phone, so speed on mobile data matters.
- **Every page works without JavaScript.** JS only adds comfort: heart-to-save without reload, swipe gestures, live total price while posting. No build step, no Node.js on the server.
- **Plain CSS with design tokens** copied straight from our design system file (`--surface-100 #F5F0E6`, `--ink #141414`, `--accent #B4432B`, Instrument Serif + IBM Plex Sans Thai, 20 px card corners, 44 px touch targets). The UI follows our tested wireframes, not a template kit.

## Server-side sessions instead of Flask's default
Flask normally stores the session in a signed cookie on the browser. The requirement says the memory must be on the server, so:
1. The cookie holds only a random 256-bit id.
2. The `sessions` table holds the data, the expiry time, the device and IP.
3. We store only the SHA-256 hash of the id, so a leaked database can't be turned into a working cookie.
4. Expired sessions (30 min idle, 12 h max) are deleted and the person must log in again.
5. A new id is issued at log-in and log-out, and "Log out other devices" just deletes rows.

## Google verification
- **Sign in with Google** uses Google's OpenID Connect. We only accept Google accounts whose email Google has verified.
- **2-step verification** uses time-based codes (TOTP, RFC 6238) from Google Authenticator. Admins must turn it on before admin pages open, because they can hide posts and suspend users.

## Gunicorn + Docker (deployment)
- Flask's built-in server is for development only. **Gunicorn** runs several workers and restarts them if they crash.
- **Docker** packs Python, the libraries and the app into one image, so it runs the same on a laptop, Render, Railway or a faculty server.
- **GitHub Actions** runs the 15 tests on every push, so the team sees at once if a change broke log-in, sessions or roles.
