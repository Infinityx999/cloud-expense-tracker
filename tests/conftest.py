import io
from datetime import date

import pytest

from app import create_app
from app.extensions import db as _db
from app.models import User

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PDF_BYTES = b"%PDF-1.4\n%test\n"
TODAY = date.today()
THIS_MONTH = f"{TODAY:%Y-%m}"


@pytest.fixture()
def app(tmp_path):
    app = create_app("testing")
    app.config["LOCAL_UPLOAD_DIR"] = str(tmp_path / "uploads")
    with app.app_context():
        _db.create_all()
        yield app
        _db.session.remove()
        _db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def register(client, name="Asha Rao", email="asha@example.com", password="secret123"):
    return client.post("/auth/register", data={"name": name, "email": email, "password": password,
                                               "confirm_password": password})


def login(client, email="asha@example.com", password="secret123"):
    return client.post("/auth/login", data={"email": email, "password": password})


def logout(client):
    return client.post("/auth/logout")


def add_tx(client, amount="100.00", tx_type="expense", category="Food", tx_date=None, note="", receipt=None):
    data = {"transaction_type": tx_type, "amount": amount, "category": category,
            "transaction_date": (tx_date or TODAY).isoformat(), "note": note}
    if receipt:
        data["receipt"] = receipt
    return client.post("/transactions/new", data=data, content_type="multipart/form-data")


def set_budget(client, limit="1000", category="__overall__", month=THIS_MONTH):
    return client.post("/budgets/", data={"month": month, "category": category, "monthly_limit": limit})


def png(name="receipt.png"):
    return (io.BytesIO(PNG_BYTES), name)


@pytest.fixture()
def user_client(client):
    register(client)
    return client


def get_user(email="asha@example.com"):
    return User.query.filter_by(email=email).first()
