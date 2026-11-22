"""Financial calculations. Every query is scoped to a single user_id."""
from calendar import monthrange
from datetime import date
from decimal import Decimal

from sqlalchemy import func

from ..constants import EXPENSE, INCOME
from ..extensions import db
from ..models import Transaction

ZERO = Decimal("0.00")


def month_bounds(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


def shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + delta
    return index // 12, index % 12 + 1


def _sum(user_id: int, tx_type: str, start: date | None = None, end: date | None = None,
         category: str | None = None) -> Decimal:
    q = db.session.query(func.coalesce(func.sum(Transaction.amount), 0)).filter(
        Transaction.user_id == user_id, Transaction.transaction_type == tx_type
    )
    if start:
        q = q.filter(Transaction.transaction_date >= start)
    if end:
        q = q.filter(Transaction.transaction_date <= end)
    if category:
        q = q.filter(Transaction.category == category)
    return Decimal(q.scalar() or 0).quantize(Decimal("0.01"))


def monthly_totals(user_id: int, year: int, month: int) -> dict:
    start, end = month_bounds(year, month)
    income = _sum(user_id, INCOME, start, end)
    expense = _sum(user_id, EXPENSE, start, end)
    return {"income": income, "expense": expense, "net": income - expense}


def month_expense(user_id: int, year: int, month: int, category: str | None = None) -> Decimal:
    start, end = month_bounds(year, month)
    return _sum(user_id, EXPENSE, start, end, category)


def overall_balance(user_id: int) -> Decimal:
    return _sum(user_id, INCOME) - _sum(user_id, EXPENSE)


def expense_by_category(user_id: int, year: int, month: int) -> list[tuple[str, Decimal]]:
    start, end = month_bounds(year, month)
    rows = (
        db.session.query(Transaction.category, func.sum(Transaction.amount))
        .filter(
            Transaction.user_id == user_id,
            Transaction.transaction_type == EXPENSE,
            Transaction.transaction_date >= start,
            Transaction.transaction_date <= end,
        )
        .group_by(Transaction.category)
        .order_by(func.sum(Transaction.amount).desc())
        .all()
    )
    return [(cat, Decimal(total).quantize(Decimal("0.01"))) for cat, total in rows]


def monthly_trend(user_id: int, year: int, month: int, months: int = 6) -> list[dict]:
    """Income vs expense for the last `months` months ending at (year, month)."""
    trend = []
    for offset in range(months - 1, -1, -1):
        y, m = shift_month(year, month, -offset)
        totals = monthly_totals(user_id, y, m)
        trend.append({"label": date(y, m, 1).strftime("%b %Y"), **totals})
    return trend


def recent_transactions(user_id: int, limit: int = 5):
    return (
        Transaction.query.filter_by(user_id=user_id)
        .order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
        .limit(limit)
        .all()
    )
