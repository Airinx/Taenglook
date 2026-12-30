# Outfit ideas

**Live preview (browse only):** https://airinx.github.io/outfit-ideas/  
**Full site (log in, post, swipe, admin):** https://outfit-ideas.onrender.com (free plan: first visit after a quiet spell takes ~1 minute to wake up)

A website where people who don't know what to wear can scroll real outfits, filter by occasion and budget, and buy every piece through its shop link. Built from our wireframes (phone + PC), design system and survey (n = 103).

**Stack:** Python 3.12 · Flask · PostgreSQL (SQLite fallback) · HTML/CSS/vanilla JS · Gunicorn · Docker. Why we chose each one: [docs/WHY_THIS_STACK.md](docs/WHY_THIS_STACK.md).

## Project requirements → where they are

| Requirement | How it works | Code |
| --- | --- | --- |
| More than 2 roles | **Guest** (not logged in) · **Member** · **Admin**, checked on the server for every request | `outfit/security.py` → `role_required` |
| No plain-text passwords | Salted **scrypt** hash (Werkzeug). Only the hash is stored | `security.py` → `hash_password` |
| Session memory on the server | Cookie holds only a random id. Session data and expiry live in the `sessions` table. Only the SHA-256 of the id is stored | `outfit/server_session.py` |
| Expired session is rejected | 30 min idle / 12 h max. Expired rows are deleted and the person is asked to log in again | `server_session.py` → `open_session` |
| Verify with Google | **Sign in with Google** (OpenID Connect, verified email only) + **2-step verification with Google Authenticator** (TOTP). Admins must turn on 2-step | `outfit/auth.py`, `outfit/account.py` |
| Use case diagram | Guest / Member / Admin, same names as the routes | [`docs/use-case.png`](docs/use-case.png) |

Also: CSRF tokens on every form, lock after 5 wrong passwords, new session id at log-in (stops session fixation), "log out other devices", shop links only redirect to known shops (`/go/<id>`), uploads re-encoded to strip GPS data, security headers (CSP, HSTS, X-Frame-Options), admin audit log. **15 automated tests** in `tests/` prove the requirements above.

## Run on your computer

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                 # then edit SECRET_KEY
flask --app outfit seed              # demo data
flask --app outfit run --debug       # http://127.0.0.1:5000
pytest -q                            # run the tests
```

The seed creates an admin and a few member accounts for local testing. Set their passwords with `SEED_ADMIN_PASSWORD` and `SEED_MEMBER_PASSWORD` in your `.env` before seeding. Start over with `flask --app outfit seed --reset`.

## Theme

The site opens in the **retro** theme (a desktop from the year 2000): `static/css/retro.css`, `static/js/retro.js` and `templates/_desktop.html`. To go back to the first cream design, set `SITE_THEME=classic` in `.env` and restart. No data changes.

## GitHub Pages preview

GitHub Pages can only host files, so `scripts/build_static.py` renders the public pages (feed, occasions, looks) from the app with demo data, and `.github/workflows/pages.yml` publishes them on every push. Log-in, posting and admin need the Python server, so those links go to the full site. Set the repo variable `FULL_SITE_URL` (Settings → Secrets and variables → Actions → Variables) to the full site address (default https://taenglook.duckdns.org).

## Put it on GitHub

```bash
git init
git add .
git commit -m "Outfit ideas: first version"
git branch -M main
git remote add origin https://github.com/YOUR-TEAM/outfit-ideas.git
git push -u origin main
```

`.gitignore` already keeps out `.env`, the database and uploads, so no secrets or user data go to GitHub. Every push runs the tests with **GitHub Actions** (`.github/workflows/ci.yml`); you'll see a green tick on the commit.

## Deploy to a server

The app reads all settings from environment variables (see `.env.example`). On any server you need:

- `APP_ENV=production` and a long random `SECRET_KEY` (the app refuses to start without it)
- `DATABASE_URL` pointing at PostgreSQL, and `DATA_DIR` on a **persistent disk** for photos (and the SQLite file if you don't use PostgreSQL)
- HTTPS in front (cookies are HTTPS-only in production)

### Option A: Render (easiest)
1. Push to GitHub, then on render.com choose **New → Blueprint** and pick the repo. `render.yaml` sets everything up, including a 1 GB disk at `/data` and the `/healthz` check.
2. Add `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in the service's Environment tab.
3. A persistent disk needs a paid instance. On a free instance the data resets on each restart.

### Option B: Docker (Railway, Fly.io, a VPS, a faculty server)
```bash
cp .env.example .env     # set APP_ENV=production and SECRET_KEY
docker compose up -d --build
```
The container runs Gunicorn on port 8000 with data in the `outfit-data` volume. Put HTTPS in front (Nginx + Let's Encrypt, or the host's own HTTPS), then set `COOKIE_SECURE=1`.

### Option C: Plain VPS without Docker (Ubuntu)
```bash
sudo apt install python3-venv nginx certbot python3-certbot-nginx
sudo git clone https://github.com/YOUR-TEAM/outfit-ideas.git /srv/outfit-ideas
cd /srv/outfit-ideas && sudo python3 -m venv .venv && sudo .venv/bin/pip install -r requirements.txt
sudo cp .env.example .env    # edit: APP_ENV=production, SECRET_KEY, DATA_DIR=/srv/outfit-data
sudo mkdir -p /srv/outfit-data && sudo chown -R www-data /srv/outfit-data /srv/outfit-ideas
sudo -u www-data .venv/bin/flask --app outfit seed
sudo cp deploy/outfit-ideas.service /etc/systemd/system/ && sudo systemctl enable --now outfit-ideas
sudo cp deploy/nginx.conf /etc/nginx/sites-available/outfit-ideas   # edit YOUR-DOMAIN
sudo ln -s /etc/nginx/sites-available/outfit-ideas /etc/nginx/sites-enabled/ && sudo systemctl reload nginx
sudo certbot --nginx -d YOUR-DOMAIN
```
Update later with `git pull && sudo systemctl restart outfit-ideas`.

## Turn on Google sign-in

"Log in with Google" and "Sign up with Google" are on the log-in and sign-up pages. A Google account we haven't seen gets a new **Member** account (no password). If its email already has an account, Google is linked to it. Only emails Google has verified are accepted.

1. Open [Google Cloud Console](https://console.cloud.google.com/) and create a project (e.g. "Outfit ideas").
2. **APIs & Services → OAuth consent screen**: choose **External**, fill in the app name and your email. Under **Test users**, add the Gmail accounts of everyone who will test it (needed while the app is in "Testing").
3. **APIs & Services → Credentials → Create credentials → OAuth client ID** → **Web application**.
4. **Authorised redirect URIs**, add:
   - `http://127.0.0.1:5000/login/google/callback` (your computer)
   - `https://YOUR-DOMAIN/login/google/callback` (the server, later)
5. Copy the **Client ID** and **Client secret** into `.env`:
   ```
   GOOGLE_CLIENT_ID=123...apps.googleusercontent.com
   GOOGLE_CLIENT_SECRET=GOCSPX-...
   GOOGLE_REDIRECT_URI=http://127.0.0.1:5000/login/google/callback
   ```
   On the server, set `GOOGLE_REDIRECT_URI=https://YOUR-DOMAIN/login/google/callback` instead.
6. Stop the site (Ctrl + C) and start it again.

If Google shows **redirect_uri_mismatch**, the address in `GOOGLE_REDIRECT_URI` and the one in Google Cloud must match letter for letter (`127.0.0.1` is not the same as `localhost`).

## Database: PostgreSQL

The app uses PostgreSQL when `DATABASE_URL` is set, and a SQLite file when it isn't (handy for tests and quick demos). Tables are created automatically on start.

**On Windows**

1. Install PostgreSQL 16 from postgresql.org/download/windows (keep the default port 5432 and remember the password you set for the `postgres` user).
2. Easiest: run `python scripts/setup_postgres.py` (it creates the user and database and writes `DATABASE_URL` into `.env`), then skip to step 4. Or by hand: open **SQL Shell (psql)** from the Start menu, press Enter for the defaults, type your `postgres` password, then:
   ```sql
   CREATE USER outfit WITH PASSWORD 'pick-a-password';
   CREATE DATABASE outfit OWNER outfit;
   ```
3. Add to `.env`: `DATABASE_URL=postgresql://outfit:pick-a-password@localhost:5432/outfit`
4. `pip install -r requirements.txt`, then `flask --app outfit seed` and `flask --app outfit run`.

To view the data, use **pgAdmin** (installed with PostgreSQL).

**On AWS:** create an RDS PostgreSQL database and set `DATABASE_URL` to its address on the server. With Docker, `docker compose up --build` starts PostgreSQL next to the app.

**Tests on PostgreSQL:** `TEST_DATABASE_URL=postgresql://outfit:...@localhost:5432/outfit_test pytest -q` (that database is wiped by every test).

## AWS (EC2) with HTTPS

On an Amazon Linux 2023 EC2 instance (t3.micro is enough):

```bash
sudo dnf install -y docker git && sudo systemctl enable --now docker
# docker compose plugin: https://docs.docker.com/compose/install/linux/
git clone https://github.com/Airinx/outfit-ideas && cd outfit-ideas
printf 'SECRET_KEY=%s\nPOSTGRES_PASSWORD=%s\nDOMAIN=1-2-3-4.sslip.io\n' "$(openssl rand -hex 32)" "$(openssl rand -hex 16)" > .env
sudo docker compose -f docker-compose.yml -f docker-compose.https.yml up -d --build
```

Open ports 80 and 443 in the security group. `1-2-3-4.sslip.io` is a free name that points at IP 1.2.3.4; an Elastic IP keeps it from changing. Add `https://DOMAIN/login/google/callback` to the Google OAuth client and put `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` in `.env` for Google sign-in.

Update later: `git pull && sudo docker compose -f docker-compose.yml -f docker-compose.https.yml up -d --build`

## Affiliate links

Posters paste normal product links (short or affiliate links are refused, since Shopee's terms forbid placing other people's affiliate links on our site). The **Shop** button then uses the site's own affiliate link when there is one:

- **Lazada, automatic:** set `LAZADA_APP_KEY`, `LAZADA_APP_SECRET` and `LAZADA_USER_TOKEN`. New Lazada pieces are converted when someone posts (`/marketing/getlink`, Sub IDs `look<id>` and the poster's username). Admin → Affiliate links → **Convert all waiting Lazada links** does older ones.
- **Shopee, by hand:** Shopee's Open API needs 1,000+ sales a month, so admins use Shopee Affiliate → Custom Link. Admin → Affiliate links groups pieces by look with copy buttons for the links and both Sub_ids; paste the results back and save.

Clicks are counted in `/go/<id>` either way.

## Scaling note

With PostgreSQL the app can run several Gunicorn workers or servers behind a load balancer. Photos are stored on disk in `UPLOAD_DIR`; for several servers, move them to S3.

## Demo data

Shop links in the demo data point at made-up product ids, and all earnings are **simulated**: clicks × 5% assumed purchase rate × 5% commission, split 70% poster / 30% site (from our Business Model Canvas). Pages label these as "Simulated".
