from urllib.parse import urlsplit

from flask import current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ..extensions import db
from ..models import User
from . import bp
from .forms import LoginForm, RegistrationForm


def _safe_next(target: str | None) -> str | None:
    """Only allow relative redirects to prevent open-redirect attacks."""
    if not target:
        return None
    parts = urlsplit(target)
    if parts.scheme or parts.netloc or not target.startswith("/") or target.startswith("//"):
        return None
    return target


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))
    form = RegistrationForm()
    if form.validate_on_submit():
        user = User(name=form.name.data.strip(), email=form.email.data.strip().lower())
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()
        current_app.logger.info("User registered user_id=%s", user.id)
        session.clear()
        login_user(user)
        flash(f"Welcome, {user.name}! Your account is ready.", "success")
        return redirect(url_for("dashboard.index"))
    return render_template("auth/register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.strip().lower()).first()
        if user is None or not user.check_password(form.password.data):
            current_app.logger.warning("Failed login attempt")
            # Same message whether the email or the password was wrong.
            flash("Invalid email or password.", "danger")
            return render_template("auth/login.html", form=form), 401
        session.clear()  # prevent session fixation
        login_user(user, remember=form.remember.data)
        current_app.logger.info("User logged in user_id=%s", user.id)
        flash(f"Welcome back, {user.name}.", "success")
        return redirect(_safe_next(request.args.get("next")) or url_for("dashboard.index"))
    return render_template("auth/login.html", form=form)


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    current_app.logger.info("User logged out user_id=%s", current_user.id)
    logout_user()
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))
