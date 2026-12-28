"""Entry point for production servers: gunicorn wsgi:app"""
from outfit import create_app

app = create_app()
