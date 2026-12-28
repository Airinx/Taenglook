# Production web server settings. Override with env vars on your host.
import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"
workers = int(os.environ.get("WEB_CONCURRENCY", 2))   # SQLite: keep this small (2-4)
threads = int(os.environ.get("GUNICORN_THREADS", 4))
timeout = 60
accesslog = "-"
errorlog = "-"
forwarded_allow_ips = os.environ.get("FORWARDED_ALLOW_IPS", "*")
