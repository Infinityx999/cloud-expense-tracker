import io
from datetime import date
from decimal import Decimal

from conftest import PDF_BYTES, add_tx, get_user, logout, png, register

from app.models import Transaction


def test_add_income_and_expense(user_client):
    assert add_tx(user_client, "50000", "income", "Salary", note="Nov salary").status_code == 302
    assert add_tx(user_client, "1250.75", "expense", "Food", note="Groceries").status_code == 302
    txs = Transaction.query.order_by(Transaction.id).all()
    assert [(t.transaction_type, t.amount, t.category) for t in txs] == [
        ("income", Decimal("50000.00"), "Salary"), ("expense", Decimal("1250.75"), "Food")]
    page = user_client.get("/transactions/").data
    assert b"Groceries" in page and b"Nov salary" in page


def test_transaction_validation(user_client):
    assert add_tx(user_client, "0").status_code == 400
    assert add_tx(user_client, "-5").status_code == 400
    assert add_tx(user_client, "abc").status_code == 400
    # Salary is not an expense category
    r = add_tx(user_client, "100", "expense", "Salary")
    assert r.status_code == 400 and b"not an expense category" in r.data
    r = add_tx(user_client, "100", "income", "Rent")
    assert r.status_code == 400
    r = add_tx(user_client, "100", tx_date=date(1999, 1, 1))
    assert r.status_code == 400
    assert Transaction.query.count() == 0


def test_edit_transaction(user_client):
    add_tx(user_client, "100", note="Old note")
    tx = Transaction.query.one()
    r = user_client.post(f"/transactions/{tx.id}/edit", data={
        "transaction_type": "expense", "amount": "180.50", "category": "Shopping",
        "transaction_date": date.today().isoformat(), "note": "New note"})
    assert r.status_code == 302
    tx = Transaction.query.one()
    assert tx.amount == Decimal("180.50") and tx.category == "Shopping" and tx.note == "New note"


def test_delete_transaction(user_client):
    add_tx(user_client, "100")
    tx = Transaction.query.one()
    assert user_client.get(f"/transactions/{tx.id}/delete").status_code == 405  # GET not allowed
    assert user_client.post(f"/transactions/{tx.id}/delete").status_code == 302
    assert Transaction.query.count() == 0


def test_user_data_isolation(client):
    register(client, "Asha", "asha@example.com")
    add_tx(client, "999.99", note="Asha private expense")
    asha_tx = Transaction.query.one()
    logout(client)

    register(client, "Ravi", "ravi@example.com")
    assert b"Asha private expense" not in client.get("/transactions/").data
    assert b"999.99" not in client.get("/dashboard/").data
    assert b"Asha private" not in client.get("/transactions/export.csv").data
    assert client.get(f"/transactions/{asha_tx.id}/edit").status_code == 404
    assert client.post(f"/transactions/{asha_tx.id}/edit", data={
        "transaction_type": "expense", "amount": "1", "category": "Food",
        "transaction_date": date.today().isoformat()}).status_code == 404
    assert client.post(f"/transactions/{asha_tx.id}/delete").status_code == 404
    assert client.get(f"/transactions/{asha_tx.id}/receipt").status_code == 404
    summary = client.get("/dashboard/api/summary").get_json()
    assert summary["expense"] == 0
    # Asha's data untouched
    tx = Transaction.query.get(asha_tx.id)
    assert tx.amount == Decimal("999.99")


def test_filters_and_search(user_client):
    add_tx(user_client, "100", "expense", "Food", date(2026, 3, 5), "Pizza night")
    add_tx(user_client, "200", "expense", "Travel", date(2026, 3, 20), "Train ticket")
    add_tx(user_client, "5000", "income", "Salary", date(2026, 4, 1), "April pay")
    r = user_client.get("/transactions/?type=income").data
    assert b"April pay" in r and b"Pizza night" not in r
    r = user_client.get("/transactions/?category=Travel").data
    assert b"Train ticket" in r and b"Pizza night" not in r
    r = user_client.get("/transactions/?month=2026-03").data
    assert b"Pizza night" in r and b"April pay" not in r
    r = user_client.get("/transactions/?start=2026-03-10&end=2026-03-31").data
    assert b"Train ticket" in r and b"Pizza night" not in r
    r = user_client.get("/transactions/?q=pizza").data
    assert b"Pizza night" in r and b"Train ticket" not in r
    # malicious / bad filter values are ignored, not errors
    assert user_client.get("/transactions/?type=' OR 1=1--&month=bad&category=<script>").status_code == 200
    r = user_client.get("/transactions/?q=' OR '1'='1").data
    assert b"Pizza night" not in r


def test_csv_export(user_client):
    add_tx(user_client, "100", note="=HYPERLINK(\"evil\")")
    r = user_client.get("/transactions/export.csv")
    assert r.status_code == 200 and r.mimetype == "text/csv"
    text = r.data.decode("utf-8-sig")
    assert text.splitlines()[0] == "Date,Type,Category,Amount,Note,Has receipt"
    assert "'=HYPERLINK" in text  # formula injection neutralised


def test_receipt_upload_local_and_view(user_client, app):
    r = add_tx(user_client, "100", receipt=png())
    assert r.status_code == 302
    tx = Transaction.query.one()
    assert tx.receipt_key.startswith(f"receipts/user_{get_user().id}/")
    assert tx.receipt_key.endswith(".png") and tx.receipt_filename == "receipt.png"
    r = user_client.get(f"/transactions/{tx.id}/receipt")
    assert r.status_code == 200 and r.mimetype == "image/png"


def test_receipt_validation(user_client, app):
    bad = [
        ((io.BytesIO(b"MZ\x90\x00 fake exe"), "virus.exe"), b"Only JPG"),
        ((io.BytesIO(b"not really a png"), "fake.png"), b"doesn"),
        ((io.BytesIO(b""), "empty.pdf"), b"empty"),
        ((io.BytesIO(PDF_BYTES), "noext"), b"file name ending"),
    ]
    for upload, msg in bad:
        r = add_tx(user_client, "100", receipt=upload)
        assert r.status_code == 400 and msg in r.data, msg
    big = (io.BytesIO(b"%PDF-" + b"0" * (app.config["MAX_RECEIPT_MB"] * 1024 * 1024 + 10)), "big.pdf")
    r = add_tx(user_client, "100", receipt=big)
    assert r.status_code in (400, 413)
    assert Transaction.query.count() == 0


def test_receipt_unique_keys_and_safe_names(user_client):
    add_tx(user_client, "1", receipt=png("../../etc/passwd.png"))
    add_tx(user_client, "2", receipt=png("../../etc/passwd.png"))
    keys = [t.receipt_key for t in Transaction.query.all()]
    assert len(set(keys)) == 2
    assert all(".." not in k for k in keys)
    assert all(t.receipt_filename == "etc_passwd.png" for t in Transaction.query.all())


def test_replace_and_remove_receipt(user_client):
    add_tx(user_client, "100", receipt=png())
    tx = Transaction.query.one()
    first_key = tx.receipt_key
    base = {"transaction_type": "expense", "amount": "100", "category": "Food",
            "transaction_date": date.today().isoformat()}
    user_client.post(f"/transactions/{tx.id}/edit", data={**base, "receipt": (io.BytesIO(PDF_BYTES), "bill.pdf")},
                     content_type="multipart/form-data")
    tx = Transaction.query.one()
    assert tx.receipt_key != first_key and tx.receipt_key.endswith(".pdf")
    user_client.post(f"/transactions/{tx.id}/edit", data={**base, "remove_receipt": "y"})
    assert Transaction.query.one().receipt_key is None
