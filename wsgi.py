"""Production WSGI entry point used by Gunicorn: gunicorn -c gunicorn.conf.py wsgi:app"""
import os

os.environ.setdefault("FLASK_CONFIG", "production")

from app import create_app  # noqa: E402

app = create_app()
