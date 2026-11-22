"""Budget status calculation and edge-triggered alerting.

Alert-state machine per budget (per user, per month):

    spent <= limit, alert_sent=False  --spending crosses limit-->  send SNS, alert_sent=True
    spent >  limit, alert_sent=True   --more spending---------->  nothing (no duplicate email)
    spent >  limit, alert_sent=True   --drops to <= limit------>  alert_sent=False (re-armed)

The check runs only when data changes (transaction add/edit/delete, budget
save) - never on dashboard page loads.
"""
from datetime import date
from decimal import Decimal

from flask import current_app

from ..constants import STATUS_EXCEEDED, STATUS_NONE, STATUS_SAFE, STATUS_WARNING
from ..extensions import db
from ..models import Budget, utcnow
from . import finance
from .notifications import send_budget_alert

STATUS_META = {
    STATUS_NONE: {"label": "No budget set", "icon": "bi-dash-circle", "css": "secondary"},
    STATUS_SAFE: {"label": "Safe", "icon": "bi-check-circle-fill", "css": "success"},
    STATUS_WARNING: {"label": "Approaching limit", "icon": "bi-exclamation-triangle-fill", "css": "warning"},
    STATUS_EXCEEDED: {"label": "Budget exceeded", "icon": "bi-x-octagon-fill", "css": "danger"},
}


def get_budget(user_id: int, year: int, month: int, category: str | None = None) -> Budget | None:
    q = Budget.query.filter_by(user_id=user_id, year=year, month=month)
    q = q.filter(Budget.category.is_(None)) if category is None else q.filter(Budget.category == category)
    return q.first()


def status_for(limit: Decimal | None, spent: Decimal) -> dict:
    if not limit:
        key, percent, remaining = STATUS_NONE, 0.0, None
    else:
        percent = float(spent / limit * 100)
        remaining = limit - spent
        warning = current_app.config["BUDGET_WARNING_PERCENT"]
        if spent > limit:
            key = STATUS_EXCEEDED
        elif percent >= warning:
            key = STATUS_WARNING
        else:
            key = STATUS_SAFE
    return {
        "key": key,
        "limit": limit,
        "spent": spent,
        "remaining": remaining,
        "percent": round(percent, 1),
        "bar_percent": min(round(percent, 1), 100),
        **STATUS_META[key],
    }


def budget_summary(user_id: int, year: int, month: int) -> dict:
    overall = get_budget(user_id, year, month)
    spent = finance.month_expense(user_id, year, month)
    summary = status_for(overall.monthly_limit if overall else None, spent)
    summary["budget"] = overall
    return summary


def category_summaries(user_id: int, year: int, month: int) -> list[dict]:
    budgets = (
        Budget.query.filter(Budget.user_id == user_id, Budget.year == year, Budget.month == month,
                            Budget.category.isnot(None))
        .order_by(Budget.category)
        .all()
    )
    results = []
    for b in budgets:
        s = status_for(b.monthly_limit, finance.month_expense(user_id, year, month, b.category))
        s["budget"] = b
        results.append(s)
    return results


def evaluate_alerts(user, year: int, month: int) -> list[Budget]:
    """Check every budget for the month, send alerts on upward crossings.

    Returns the budgets that newly crossed their limit in this call.
    """
    newly_exceeded = []
    month_label = date(year, month, 1).strftime("%B %Y")
    # Row lock (PostgreSQL) so two app instances can't both send the same alert.
    budgets = Budget.query.filter_by(user_id=user.id, year=year, month=month).with_for_update().all()

    for budget in budgets:
        spent = finance.month_expense(user.id, year, month, budget.category)
        if spent > budget.monthly_limit:
            if not budget.alert_sent:
                if send_budget_alert(user, budget, spent, month_label):
                    budget.alert_sent = True
                    budget.alert_sent_at = utcnow()
                newly_exceeded.append(budget)
        elif budget.alert_sent:
            budget.alert_sent = False  # re-arm so a future crossing alerts again
            budget.alert_sent_at = None

    db.session.commit()
    return newly_exceeded


def evaluate_for_dates(user, *dates: date) -> list[Budget]:
    """Evaluate alerts for every distinct month touched by a change."""
    crossed = []
    for y, m in sorted({(d.year, d.month) for d in dates if d}):
        crossed.extend(evaluate_alerts(user, y, m))
    return crossed
