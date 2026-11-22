from datetime import date

from flask import jsonify, render_template, request
from flask_login import current_user, login_required

from ..services import finance
from ..services.budget_service import budget_summary, category_summaries
from . import bp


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


def chart_data(user_id: int, year: int, month: int) -> dict:
    """Chart.js data built from the logged-in user's real transactions."""
    by_category = finance.expense_by_category(user_id, year, month)
    trend = finance.monthly_trend(user_id, year, month, months=6)
    return {
        "category": {"labels": [c for c, _ in by_category], "values": [float(v) for _, v in by_category]},
        "trend": {
            "labels": [t["label"] for t in trend],
            "income": [float(t["income"]) for t in trend],
            "expense": [float(t["expense"]) for t in trend],
        },
    }


@bp.route("/")
@login_required
def index():
    year, month = _selected_month()
    uid = current_user.id
    prev_y, prev_m = finance.shift_month(year, month, -1)
    next_y, next_m = finance.shift_month(year, month, 1)
    return render_template(
        "dashboard/index.html",
        totals=finance.monthly_totals(uid, year, month),
        balance=finance.overall_balance(uid),
        budget=budget_summary(uid, year, month),
        category_budgets=category_summaries(uid, year, month),
        recent=finance.recent_transactions(uid, 6),
        charts=chart_data(uid, year, month),
        month_label=date(year, month, 1).strftime("%B %Y"),
        month_value=f"{year:04d}-{month:02d}",
        prev_month=f"{prev_y:04d}-{prev_m:02d}",
        next_month=f"{next_y:04d}-{next_m:02d}",
        is_current_month=(year, month) == (date.today().year, date.today().month),
    )


@bp.route("/api/summary")
@login_required
def api_summary():
    year, month = _selected_month()
    uid = current_user.id
    totals = finance.monthly_totals(uid, year, month)
    budget = budget_summary(uid, year, month)
    return jsonify({
        "month": f"{year:04d}-{month:02d}",
        "income": float(totals["income"]),
        "expense": float(totals["expense"]),
        "net": float(totals["net"]),
        "balance": float(finance.overall_balance(uid)),
        "budget": {
            "limit": float(budget["limit"]) if budget["limit"] else None,
            "spent": float(budget["spent"]),
            "remaining": float(budget["remaining"]) if budget["remaining"] is not None else None,
            "percent": budget["percent"],
            "status": budget["key"],
        },
        "charts": chart_data(uid, year, month),
    })
