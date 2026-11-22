import csv
import io
from datetime import date, datetime
from urllib.parse import urlsplit

from flask import (Response, abort, current_app, flash, redirect, render_template, request, send_file,
                   url_for)
from flask_login import current_user, login_required

from ..constants import ALL_CATEGORIES, CATEGORIES_BY_TYPE, TRANSACTION_TYPES
from ..extensions import db
from ..models import Transaction
from ..services import storage
from ..services.budget_service import evaluate_for_dates
from ..services.finance import month_bounds
from . import bp
from .forms import TransactionForm

PER_PAGE = 15


def _owned_or_404(tx_id: int) -> Transaction:
    """Fetch a transaction ONLY if it belongs to the logged-in user.

    Returning 404 (not 403) avoids revealing that another user's record exists.
    """
    tx = Transaction.query.filter_by(id=tx_id, user_id=current_user.id).first()
    if tx is None:
        abort(404)
    return tx


def _parse_date(value: str | None) -> date | None:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date() if value else None
    except ValueError:
        return None


def _filtered_query():
    """Build a user-scoped query from request.args filters (all parameterised by SQLAlchemy)."""
    args = request.args
    q = Transaction.query.filter(Transaction.user_id == current_user.id)
    filters = {
        "type": args.get("type", ""),
        "category": args.get("category", ""),
        "month": args.get("month", ""),
        "start": args.get("start", ""),
        "end": args.get("end", ""),
        "q": args.get("q", "").strip()[:100],
    }
    if filters["type"] in TRANSACTION_TYPES:
        q = q.filter(Transaction.transaction_type == filters["type"])
    else:
        filters["type"] = ""
    if filters["category"] in ALL_CATEGORIES:
        q = q.filter(Transaction.category == filters["category"])
    else:
        filters["category"] = ""
    if filters["month"]:
        try:
            y, m = (int(p) for p in filters["month"].split("-"))
            start, end = month_bounds(y, m)
            q = q.filter(Transaction.transaction_date.between(start, end))
        except (ValueError, TypeError):
            filters["month"] = ""
    start, end = _parse_date(filters["start"]), _parse_date(filters["end"])
    if start:
        q = q.filter(Transaction.transaction_date >= start)
    if end:
        q = q.filter(Transaction.transaction_date <= end)
    if filters["q"]:
        q = q.filter(Transaction.note.ilike(f"%{filters['q']}%"))
    return q.order_by(Transaction.transaction_date.desc(), Transaction.id.desc()), filters


def _apply_form(tx: Transaction, form: TransactionForm) -> None:
    tx.transaction_type = form.transaction_type.data
    tx.amount = form.amount.data
    tx.category = form.category.data
    tx.transaction_date = form.transaction_date.data
    tx.note = (form.note.data or "").strip() or None


def _handle_receipt(tx: Transaction, form: TransactionForm) -> bool:
    """Upload/replace/remove the receipt. Returns False if validation failed."""
    upload = form.receipt.data
    if upload and getattr(upload, "filename", ""):
        try:
            stored = storage.save_receipt(upload, current_user.id)
        except storage.ReceiptError as exc:
            form.receipt.errors.append(str(exc))
            return False
        except storage.StorageError as exc:
            flash(str(exc), "danger")
            return False
        old_key = tx.receipt_key
        tx.receipt_key, tx.receipt_filename = stored.key, stored.original_filename
        if old_key:
            storage.delete_receipt(old_key)
    elif form.remove_receipt.data and tx.receipt_key:
        storage.delete_receipt(tx.receipt_key)
        tx.receipt_key = tx.receipt_filename = None
    return True


def _flash_alerts(crossed):
    for budget in crossed:
        flash(f"{budget.label} budget exceeded for this month. An email alert has been sent.", "danger")


@bp.route("/")
@login_required
def index():
    query, filters = _filtered_query()
    page = request.args.get("page", 1, type=int)
    pagination = query.paginate(page=page, per_page=PER_PAGE, error_out=False)
    return render_template(
        "transactions/index.html",
        pagination=pagination,
        transactions=pagination.items,
        filters=filters,
        categories=ALL_CATEGORIES,
        active_filters=any(filters.values()),
    )


@bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    form = TransactionForm()
    if request.method == "GET" and request.args.get("type") in TRANSACTION_TYPES:
        form.transaction_type.data = request.args["type"]
    if form.validate_on_submit():
        tx = Transaction(user_id=current_user.id)
        _apply_form(tx, form)
        if _handle_receipt(tx, form):
            db.session.add(tx)
            db.session.commit()
            current_app.logger.info("Transaction created user_id=%s tx_id=%s", current_user.id, tx.id)
            flash("Transaction added.", "success")
            _flash_alerts(evaluate_for_dates(current_user, tx.transaction_date))
            return redirect(url_for("transactions.index"))
    return render_template("transactions/form.html", form=form, tx=None,
                           categories_by_type=CATEGORIES_BY_TYPE), (400 if form.errors else 200)


@bp.route("/<int:tx_id>/edit", methods=["GET", "POST"])
@login_required
def edit(tx_id):
    tx = _owned_or_404(tx_id)
    form = TransactionForm(obj=tx)
    if form.validate_on_submit():
        old_date = tx.transaction_date
        _apply_form(tx, form)
        if _handle_receipt(tx, form):
            db.session.commit()
            current_app.logger.info("Transaction updated user_id=%s tx_id=%s", current_user.id, tx.id)
            flash("Transaction updated.", "success")
            _flash_alerts(evaluate_for_dates(current_user, old_date, tx.transaction_date))
            return redirect(url_for("transactions.index"))
        db.session.rollback()
    return render_template("transactions/form.html", form=form, tx=tx,
                           categories_by_type=CATEGORIES_BY_TYPE), (400 if form.errors else 200)


@bp.route("/<int:tx_id>/delete", methods=["POST"])
@login_required
def delete(tx_id):
    tx = _owned_or_404(tx_id)
    tx_date, key = tx.transaction_date, tx.receipt_key
    db.session.delete(tx)
    db.session.commit()
    storage.delete_receipt(key)
    current_app.logger.info("Transaction deleted user_id=%s tx_id=%s", current_user.id, tx_id)
    flash("Transaction deleted.", "success")
    evaluate_for_dates(current_user, tx_date)  # may re-arm an alert if back under budget
    ref = request.referrer
    same_site = ref and urlsplit(ref).netloc == request.host
    return redirect(ref if same_site else url_for("transactions.index"))


@bp.route("/<int:tx_id>/receipt")
@login_required
def receipt(tx_id):
    tx = _owned_or_404(tx_id)
    if not tx.receipt_key:
        abort(404)
    if storage.uses_s3():
        # Short-lived presigned URL: bucket stays private, link expires in minutes.
        return redirect(storage.presigned_url(tx.receipt_key, tx.receipt_filename))
    path, mimetype = storage.local_file(tx.receipt_key)
    return send_file(path, mimetype=mimetype, download_name=tx.receipt_filename)


@bp.route("/export.csv")
@login_required
def export_csv():
    query, _ = _filtered_query()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Date", "Type", "Category", "Amount", "Note", "Has receipt"])
    for tx in query.all():
        note = tx.note or ""
        if note[:1] in ("=", "+", "-", "@"):
            note = "'" + note  # neutralise spreadsheet formula injection
        writer.writerow([tx.transaction_date.isoformat(), tx.transaction_type, tx.category,
                         f"{tx.amount:.2f}", note, "yes" if tx.receipt_key else "no"])
    filename = f"transactions_{date.today():%Y%m%d}.csv"
    return Response(
        "﻿" + buffer.getvalue(),  # BOM so Excel reads UTF-8 (₹) correctly
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
