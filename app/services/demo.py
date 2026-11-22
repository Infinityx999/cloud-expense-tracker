"""Sample data for demonstrations (flask seed-demo)."""
import random
from datetime import date
from decimal import Decimal

from ..extensions import db
from ..models import Budget, Transaction, User
from .finance import month_bounds, shift_month

EXPENSE_SAMPLES = [
    ("Food", "Groceries", 400, 2500), ("Food", "Swiggy order", 200, 700),
    ("Transportation", "Metro card recharge", 200, 600), ("Bills", "Electricity bill", 800, 2000),
    ("Bills", "Mobile recharge", 249, 599), ("Entertainment", "Movie tickets", 300, 900),
    ("Shopping", "Clothes", 800, 3500), ("Education", "Online course", 500, 3000),
    ("Healthcare", "Pharmacy", 150, 900), ("Travel", "Weekend trip", 1500, 6000),
]


def seed_demo_user(email: str, password: str) -> User:
    user = User.query.filter_by(email=email.lower()).first()
    if user is None:
        user = User(name="Demo User", email=email.lower())
        user.set_password(password)
        db.session.add(user)
        db.session.flush()

    Transaction.query.filter_by(user_id=user.id).delete()
    Budget.query.filter_by(user_id=user.id).delete()

    rng = random.Random(42)
    today = date.today()
    for offset in range(5, -1, -1):
        y, m = shift_month(today.year, today.month, -offset)
        start, end = month_bounds(y, m)
        last_day = today.day if offset == 0 else end.day
        db.session.add(Transaction(user_id=user.id, transaction_type="income", amount=Decimal("45000"),
                                   category="Salary", transaction_date=start, note="Monthly salary"))
        if rng.random() > 0.5:
            db.session.add(Transaction(user_id=user.id, transaction_type="income",
                                       amount=Decimal(rng.randint(3000, 9000)), category="Freelance",
                                       transaction_date=date(y, m, min(15, last_day)), note="Freelance project"))
        db.session.add(Transaction(user_id=user.id, transaction_type="expense", amount=Decimal("12000"),
                                   category="Rent", transaction_date=date(y, m, min(2, last_day)), note="Room rent"))
        for _ in range(rng.randint(6, 10)):
            cat, note, lo, hi = rng.choice(EXPENSE_SAMPLES)
            db.session.add(Transaction(user_id=user.id, transaction_type="expense",
                                       amount=Decimal(rng.randint(lo, hi)), category=cat,
                                       transaction_date=date(y, m, rng.randint(1, last_day)), note=note))
    db.session.add(Budget(user_id=user.id, year=today.year, month=today.month, monthly_limit=Decimal("30000")))
    db.session.add(Budget(user_id=user.id, year=today.year, month=today.month, category="Food",
                          monthly_limit=Decimal("4000")))
    db.session.commit()
    return user
