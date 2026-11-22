from datetime import datetime, timezone
from decimal import Decimal

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from .constants import EXPENSE, INCOME
from .extensions import db, login_manager


def utcnow():
    return datetime.now(timezone.utc)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    transactions = db.relationship(
        "Transaction", back_populates="user", cascade="all, delete-orphan", lazy="dynamic"
    )
    budgets = db.relationship("Budget", back_populates="user", cascade="all, delete-orphan", lazy="dynamic")

    def set_password(self, password: str) -> None:
        # scrypt (Werkzeug default) - salted, slow hash; plaintext is never stored.
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f"<User {self.id}>"


class Transaction(db.Model):
    __tablename__ = "transactions"
    __table_args__ = (
        db.CheckConstraint("amount > 0", name="ck_transaction_amount_positive"),
        db.CheckConstraint(f"transaction_type IN ('{INCOME}', '{EXPENSE}')", name="ck_transaction_type"),
        db.Index("ix_transactions_user_date", "user_id", "transaction_date"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    transaction_type = db.Column(db.String(10), nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    category = db.Column(db.String(50), nullable=False)
    transaction_date = db.Column(db.Date, nullable=False)
    note = db.Column(db.String(255), nullable=True)
    receipt_key = db.Column(db.String(512), nullable=True)
    receipt_filename = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user = db.relationship("User", back_populates="transactions")

    @property
    def is_expense(self) -> bool:
        return self.transaction_type == EXPENSE

    @property
    def signed_amount(self) -> Decimal:
        return -self.amount if self.is_expense else self.amount


class Budget(db.Model):
    """Monthly spending limit.

    category = NULL means the overall monthly budget; otherwise a per-category
    budget. alert_sent tracks whether the "exceeded" SNS email was already
    sent for this month so reloads never re-send it.
    """

    __tablename__ = "budgets"
    __table_args__ = (
        db.UniqueConstraint("user_id", "year", "month", "category", name="uq_budget_user_period_category"),
        db.CheckConstraint("monthly_limit > 0", name="ck_budget_limit_positive"),
        db.CheckConstraint("month BETWEEN 1 AND 12", name="ck_budget_month"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False)
    month = db.Column(db.Integer, nullable=False)
    category = db.Column(db.String(50), nullable=True)
    monthly_limit = db.Column(db.Numeric(12, 2), nullable=False)
    alert_sent = db.Column(db.Boolean, default=False, nullable=False)
    alert_sent_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    user = db.relationship("User", back_populates="budgets")

    @property
    def label(self) -> str:
        return self.category or "Overall"


@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None
