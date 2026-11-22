from datetime import date

from flask import abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Budget
from ..services.budget_service import budget_summary, category_summaries, evaluate_alerts, get_budget
from . import bp
from .forms import OVERALL, BudgetForm


def _selected_month() -> tuple[int, int]:
    value = request.args.get("month", "")
    try:
        y, m = (int(p) for p in value.split("-"))
        if 2000 <= y <= 2100 and 1 <= m <= 12:
            return y, m
    except ValueError:
        pass
    today = date.today()
    return today.year, today.month


@bp.route("/", methods=["GET", "POST"])
@login_required
def index():
    year, month = _selected_month()
    form = BudgetForm()
    if request.method == "GET":
        form.month.data = f"{year:04d}-{month:02d}"

    if form.validate_on_submit():
        y, m = (int(p) for p in form.month.data.split("-"))
        category = None if form.category.data == OVERALL else form.category.data
        budget = get_budget(current_user.id, y, m, category)
        if budget is None:
            budget = Budget(user_id=current_user.id, year=y, month=m, category=category)
            db.session.add(budget)
            action = "created"
        else:
            action = "updated"
        budget.monthly_limit = form.monthly_limit.data
        db.session.commit()
        current_app.logger.info("Budget %s user_id=%s budget_id=%s", action, current_user.id, budget.id)
        flash(f"{budget.label} budget {action}.", "success")
        for b in evaluate_alerts(current_user, y, m):
            flash(f"{b.label} budget is already exceeded for this month. An email alert has been sent.", "danger")
        return redirect(url_for("budgets.index", month=f"{y:04d}-{m:02d}"))

    return render_template(
        "budgets/index.html",
        form=form,
        overall=budget_summary(current_user.id, year, month),
        categories=category_summaries(current_user.id, year, month),
        month_value=f"{year:04d}-{month:02d}",
        month_label=date(year, month, 1).strftime("%B %Y"),
    ), (400 if form.errors else 200)


@bp.route("/<int:budget_id>/delete", methods=["POST"])
@login_required
def delete(budget_id):
    budget = Budget.query.filter_by(id=budget_id, user_id=current_user.id).first()
    if budget is None:
        abort(404)
    month_value = f"{budget.year:04d}-{budget.month:02d}"
    label = budget.label
    db.session.delete(budget)
    db.session.commit()
    flash(f"{label} budget removed.", "success")
    return redirect(url_for("budgets.index", month=month_value))
