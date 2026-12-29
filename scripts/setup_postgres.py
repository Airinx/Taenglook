"""One-time PostgreSQL setup for your computer.

Run from the project folder:   python scripts/setup_postgres.py

It asks for the password of the "postgres" user (the one you set while
installing PostgreSQL), then:
  1. creates a user "outfit" with a new random password,
  2. creates a database "outfit" owned by it,
  3. writes DATABASE_URL=... into .env (the password never goes anywhere else).
"""
import re
import secrets
import sys
from pathlib import Path

try:
    import psycopg
    from psycopg import sql
except ImportError:
    sys.exit("psycopg isn't installed. Run:  pip install -r requirements.txt")

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"
DB_NAME = DB_USER = "outfit"

print("PostgreSQL setup for Outfit ideas")
host = input("Server [localhost]: ").strip() or "localhost"
port = input("Port [5432]: ").strip() or "5432"
admin_pw = input("Password of the 'postgres' user (set when you installed PostgreSQL): ")

try:
    admin = psycopg.connect(host=host, port=port, user="postgres", password=admin_pw, dbname="postgres",
                            autocommit=True, connect_timeout=5)
except psycopg.OperationalError as e:
    msg = str(e)
    if "password authentication failed" in msg:
        sys.exit("\nWrong password for 'postgres'. Check the keyboard is in English and try again.")
    sys.exit(f"\nCouldn't connect to PostgreSQL at {host}:{port}. Is it running?\n{msg}")

app_pw = secrets.token_urlsafe(18)  # letters, digits, - and _ only: safe inside a URL
with admin:
    exists = admin.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (DB_USER,)).fetchone()
    if exists:
        admin.execute(sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(sql.Identifier(DB_USER), sql.Literal(app_pw)))
        print(f"User '{DB_USER}' already existed: gave it a new password.")
    else:
        admin.execute(sql.SQL("CREATE ROLE {} WITH LOGIN PASSWORD {}").format(sql.Identifier(DB_USER), sql.Literal(app_pw)))
        print(f"Created user '{DB_USER}'.")
    if admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,)).fetchone():
        print(f"Database '{DB_NAME}' already exists: keeping its data.")
    else:
        admin.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(DB_NAME), sql.Identifier(DB_USER)))
        print(f"Created database '{DB_NAME}'.")

url = f"postgresql://{DB_USER}:{app_pw}@{host}:{port}/{DB_NAME}"
text = ENV.read_text(encoding="utf-8") if ENV.exists() else ""
line = f"DATABASE_URL={url}"
if re.search(r"^\s*#?\s*DATABASE_URL=.*$", text, flags=re.M):
    text = re.sub(r"^\s*#?\s*DATABASE_URL=.*$", line, text, count=1, flags=re.M)
else:
    text = text.rstrip("\n") + ("\n" if text else "") + line + "\n"
ENV.write_text(text, encoding="utf-8")
print("Saved DATABASE_URL in .env")

with psycopg.connect(url, connect_timeout=5) as check:
    check.execute("SELECT 1")
print("\nDone! Next:\n  flask --app outfit seed\n  flask --app outfit run")
