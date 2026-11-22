"""Health check, persistence, production config, security headers, error pages."""
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from conftest import add_tx, login, register

from app import create_app
from app.extensions import db

ROOT = Path(__file__).resolve().parents[1]


def test_health_ok(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.get_json() == {"status": "ok", "database": "ok"}


def test_health_reports_db_failure(app, client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("db down")
    monkeypatch.setattr(db.session, "execute", boom)
    r = client.get("/health")
    assert r.status_code == 503
    assert r.get_json() == {"status": "unhealthy", "database": "unavailable"}
    assert b"db down" not in r.data


def test_persistence_across_app_restart(tmp_path, monkeypatch):
    """Data written by one app instance is visible to a fresh instance (like a new EC2 in the ASG)."""
    db_path = tmp_path / "persist.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setenv("LOCAL_UPLOAD_DIR", str(tmp_path / "uploads"))

    app1 = create_app("development")
    assert app1.config["SQLALCHEMY_DATABASE_URI"].endswith("persist.db")
    app1.config["WTF_CSRF_ENABLED"] = False
    c1 = app1.test_client()
    register(c1)
    add_tx(c1, "4321.00", note="Persisted")
    with app1.app_context():
        db.engine.dispose()
    assert db_path.exists()

    app2 = create_app("development")  # "restart"
    app2.config["WTF_CSRF_ENABLED"] = False
    c2 = app2.test_client()
    assert login(c2).status_code == 302
    assert b"Persisted" in c2.get("/transactions/").data
    with app2.app_context():
        db.engine.dispose()


def test_production_requires_secrets(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app("production")


def test_production_config_safe_defaults(monkeypatch, tmp_path):
    monkeypatch.setenv("SECRET_KEY", "x" * 32)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'p.db'}")
    app = create_app("production")
    assert app.config["SQLALCHEMY_DATABASE_URI"].endswith("p.db")  # env read at start-up
    assert app.config["SECRET_KEY"] == "x" * 32
    assert app.debug is False
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config.get("WTF_CSRF_ENABLED", True) is True
    assert app.config["PROXY_COUNT"] == 2


def test_csrf_enforced_in_production(monkeypatch, tmp_path):
    monkeypatch.setenv("SECRET_KEY", "x" * 32)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'p.db'}")
    app = create_app("production")
    r = app.test_client().post("/auth/register", data={"name": "X Y", "email": "x@example.com",
                                                       "password": "secret123", "confirm_password": "secret123"})
    assert r.status_code == 400 and b"Session expired" in r.data


def test_security_headers(client):
    r = client.get("/auth/login")
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]


def test_404_page(user_client):
    r = user_client.get("/does-not-exist")
    assert r.status_code == 404 and b"Page not found" in r.data


def test_postgres_url_normalised():
    from config import _normalise_db_url
    assert _normalise_db_url("postgres://u:p@h:5432/d").startswith("postgresql+psycopg2://")
    assert _normalise_db_url("postgresql://u:p@h/d").startswith("postgresql+psycopg2://")


def test_gunicorn_serves_app(tmp_path):
    """Boot the real production server (Gunicorn + wsgi.py) and hit /health and /auth/login."""
    port = 8765
    env = {**os.environ, "SECRET_KEY": "y" * 32, "DATABASE_URL": f"sqlite:///{tmp_path / 'g.db'}",
           "GUNICORN_BIND": f"127.0.0.1:{port}", "GUNICORN_WORKERS": "2", "FLASK_CONFIG": "production"}
    proc = subprocess.Popen([sys.executable, "-m", "gunicorn", "-c", "gunicorn.conf.py", "wsgi:app"],
                            cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        for _ in range(50):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as r:
                    assert r.status == 200
                    break
            except OSError:
                time.sleep(0.2)
        else:
            pytest.fail("Gunicorn did not start")
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/auth/login", timeout=2) as r:
            assert r.status == 200 and b"Welcome back" in r.read()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/static/css/app.css", timeout=2) as r:
            assert r.status == 200
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_starts_when_instance_folder_not_writable(monkeypatch, tmp_path):
    """On EC2 the code folder is root-owned and Gunicorn runs as an unprivileged user."""
    import app as app_pkg

    def deny(*a, **k):
        raise PermissionError("read-only")
    monkeypatch.setattr(app_pkg.os, "makedirs", deny)
    monkeypatch.setenv("SECRET_KEY", "x" * 32)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'ro.db'}")
    application = create_app("production")
    assert application.test_client().get("/health").status_code == 200
