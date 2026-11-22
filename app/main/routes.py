from flask import current_app, jsonify, redirect, url_for
from flask_login import current_user
from sqlalchemy import text

from ..extensions import csrf, db
from . import bp


@bp.route("/")
def home():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))
    return redirect(url_for("auth.login"))


@bp.route("/health")
@csrf.exempt
def health():
    """Load-balancer health check. Reveals no versions, hostnames or secrets."""
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify(status="ok", database="ok"), 200
    except Exception as exc:  # noqa: BLE001 - any DB failure means unhealthy
        db.session.rollback()
        current_app.logger.error("Health check database failure error=%s", exc.__class__.__name__)
        return jsonify(status="unhealthy", database="unavailable"), 503
