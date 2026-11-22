import logging
import os
import sys
import time
import uuid

from flask import Flask, g, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

from config import apply_runtime_env, config_by_name

from .extensions import csrf, db, login_manager


def create_app(config_name: str | None = None) -> Flask:
    config_name = config_name or os.environ.get("FLASK_CONFIG", "development")
    config_class = config_by_name[config_name]
    if hasattr(config_class, "validate"):
        config_class.validate()

    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)
    apply_runtime_env(app.config, config_name)
    try:
        # Only needed for the local SQLite file / local receipts; production uses RDS + S3
        # and may run from a read-only directory as an unprivileged user.
        os.makedirs(app.instance_path, exist_ok=True)
    except OSError:
        pass

    _configure_logging(app)

    if app.config["PROXY_COUNT"]:
        # Trust X-Forwarded-* from the ALB and Nginx only.
        n = app.config["PROXY_COUNT"]
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=n, x_proto=n, x_host=n)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    from . import models  # noqa: F401  (register models)
    from .auth import bp as auth_bp
    from .budgets import bp as budgets_bp
    from .dashboard import bp as dashboard_bp
    from .main import bp as main_bp
    from .transactions import bp as transactions_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(dashboard_bp, url_prefix="/dashboard")
    app.register_blueprint(transactions_bp, url_prefix="/transactions")
    app.register_blueprint(budgets_bp, url_prefix="/budgets")

    from .filters import register_filters

    register_filters(app)
    _register_error_handlers(app)
    _register_request_hooks(app)
    _register_cli(app)

    if app.config["AUTO_CREATE_DB"]:
        with app.app_context():
            db.create_all()

    return app


def _configure_logging(app: Flask) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
    app.logger.handlers = [handler]
    app.logger.setLevel(logging.DEBUG if app.debug else logging.INFO)
    app.logger.propagate = False
    for name in ("botocore", "boto3", "urllib3"):
        logging.getLogger(name).setLevel(logging.WARNING)


def _register_request_hooks(app: Flask) -> None:
    @app.before_request
    def _start_timer():
        g.request_id = request.headers.get("X-Amzn-Trace-Id") or uuid.uuid4().hex[:12]
        g.start = time.perf_counter()

    @app.after_request
    def _security_headers_and_log(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            # All CSS/JS/fonts are served from /static (no CDN). Inline style
            # attributes are allowed only for dynamic progress-bar widths.
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "font-src 'self'; img-src 'self' data:; object-src 'none'; "
            "base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
        )
        if request.path != "/health":
            elapsed_ms = (time.perf_counter() - g.get("start", time.perf_counter())) * 1000
            # Never log bodies, cookies or headers - they can contain secrets.
            app.logger.info(
                "request id=%s method=%s path=%s status=%s duration_ms=%.1f",
                g.get("request_id"), request.method, request.path, response.status_code, elapsed_ms,
            )
        return response


def _register_error_handlers(app: Flask) -> None:
    from flask_wtf.csrf import CSRFError

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("errors/error.html", code=404, title="Page not found",
                               message="The page you're looking for doesn't exist or you don't have access to it."), 404

    @app.errorhandler(413)
    def too_large(_e):
        return render_template("errors/error.html", code=413, title="File too large",
                               message=f"Receipts must be {app.config['MAX_RECEIPT_MB']} MB or smaller."), 413

    @app.errorhandler(CSRFError)
    def csrf_error(_e):
        return render_template("errors/error.html", code=400, title="Session expired",
                               message="Your form session expired. Please go back, refresh the page and try again."), 400

    @app.errorhandler(500)
    def server_error(_e):
        db.session.rollback()
        app.logger.exception("Unhandled server error id=%s", g.get("request_id"))
        return render_template("errors/error.html", code=500, title="Something went wrong",
                               message="An unexpected error occurred. Please try again."), 500


def _register_cli(app: Flask) -> None:
    import click

    @app.cli.command("init-db")
    def init_db():
        """Create database tables."""
        db.create_all()
        click.echo("Database tables created.")

    @app.cli.command("seed-demo")
    @click.option("--email", default="demo@example.com")
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def seed_demo(email, password):
        """Create a demo user with sample transactions for presentations."""
        from .services.demo import seed_demo_user

        user = seed_demo_user(email, password)
        click.echo(f"Demo data ready for {user.email}")
