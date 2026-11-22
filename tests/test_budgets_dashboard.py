from datetime import date
from decimal import Decimal
from unittest.mock import patch

from conftest import THIS_MONTH, TODAY, add_tx, get_user, set_budget

from app.models import Budget, Transaction
from app.services import finance
from app.services.budget_service import budget_summary
from app.services.notifications import build_budget_alert

LAST_MONTH = finance.shift_month(TODAY.year, TODAY.month, -1)


def test_dashboard_calculations(user_client):
    add_tx(user_client, "50000", "income", "Salary")
    add_tx(user_client, "1200.50", "expense", "Food")
    add_tx(user_client, "800", "expense", "Travel")
    add_tx(user_client, "300", "expense", "Food", date(*LAST_MONTH, 10))  # previous month
    add_tx(user_client, "10000", "income", "Freelance", date(*LAST_MONTH, 12))
    data = user_client.get("/dashboard/api/summary").get_json()
    assert data["income"] == 50000.0
    assert data["expense"] == 2000.5
    assert data["net"] == 47999.5
    assert data["balance"] == 60000 - 2300.5
    cats = dict(zip(data["charts"]["category"]["labels"], data["charts"]["category"]["values"]))
    assert cats == {"Food": 1200.5, "Travel": 800.0}
    assert data["charts"]["trend"]["expense"][-2:] == [300.0, 2000.5]
    assert data["charts"]["trend"]["income"][-2:] == [10000.0, 50000.0]
    assert len(data["charts"]["trend"]["labels"]) == 6
    page = user_client.get("/dashboard/").data.decode()
    assert "₹50,000.00" in page and "₹2,000.50" in page


def test_dashboard_month_navigation_and_bad_input(user_client):
    add_tx(user_client, "300", "expense", "Food", date(*LAST_MONTH, 10))
    data = user_client.get(f"/dashboard/api/summary?month={LAST_MONTH[0]}-{LAST_MONTH[1]:02d}").get_json()
    assert data["expense"] == 300.0
    assert user_client.get("/dashboard/?month=garbage").status_code == 200
    assert user_client.get("/dashboard/?month=2026-13").status_code == 200


def test_empty_dashboard_states(user_client):
    page = user_client.get("/dashboard/").data
    assert b"No transactions yet" in page and b"Set a budget" in page


def test_budget_create_update_and_calculations(user_client):
    set_budget(user_client, "10000")
    add_tx(user_client, "2500", "expense", "Food")
    add_tx(user_client, "99999", "income", "Salary")  # income doesn't count toward spending
    s = budget_summary(get_user().id, TODAY.year, TODAY.month)
    assert s["limit"] == Decimal("10000") and s["spent"] == Decimal("2500")
    assert s["remaining"] == Decimal("7500") and s["percent"] == 25.0 and s["key"] == "safe"
    set_budget(user_client, "3000")  # update, not duplicate
    assert Budget.query.count() == 1
    s = budget_summary(get_user().id, TODAY.year, TODAY.month)
    assert s["key"] == "warning" and s["percent"] == 83.3
    page = user_client.get("/budgets/").data
    assert b"Approaching limit" in page


def test_budget_validation_and_isolation(client):
    from conftest import logout, register
    register(client)
    assert set_budget(client, "0").status_code == 400
    assert set_budget(client, "100", month="2026-13").status_code == 400
    assert set_budget(client, "100", category="Salary").status_code == 400
    set_budget(client, "100")
    b = Budget.query.one()
    logout(client)
    register(client, "Ravi", "ravi@example.com")
    assert client.post(f"/budgets/{b.id}/delete").status_code == 404
    assert Budget.query.count() == 1


def test_alert_sent_once_on_crossing_and_rearms(user_client):
    with patch("app.services.budget_service.send_budget_alert", return_value=True) as send:
        set_budget(user_client, "1000")
        add_tx(user_client, "600")
        assert send.call_count == 0
        r = add_tx(user_client, "500")  # 1100 > 1000: crosses
        assert send.call_count == 1
        user, budget, spent, label = send.call_args.args
        assert spent == Decimal("1100") and budget.monthly_limit == Decimal("1000")
        assert label == TODAY.strftime("%B %Y")
        assert Budget.query.one().alert_sent is True

        add_tx(user_client, "50")  # still over: no duplicate email
        for _ in range(3):
            user_client.get("/dashboard/")
            user_client.get("/budgets/")
        assert send.call_count == 1

        # Drop back under the limit -> re-armed
        big = Transaction.query.filter_by(amount=Decimal("500")).one()
        user_client.post(f"/transactions/{big.id}/delete")
        assert Budget.query.one().alert_sent is False
        add_tx(user_client, "1000")  # crosses again -> second alert
        assert send.call_count == 2


def test_category_budget_alert_and_status(user_client):
    with patch("app.services.budget_service.send_budget_alert", return_value=True) as send:
        set_budget(user_client, "500", category="Food")
        add_tx(user_client, "400", category="Travel")  # different category
        assert send.call_count == 0
        r = add_tx(user_client, "600", category="Food")
        assert send.call_count == 1 and send.call_args.args[1].category == "Food"
    r = user_client.get("/transactions/")
    page = user_client.get("/budgets/").data
    assert b"Budget exceeded" in page


def test_setting_budget_below_current_spend_alerts_immediately(user_client):
    with patch("app.services.budget_service.send_budget_alert", return_value=True) as send:
        add_tx(user_client, "800")
        r = set_budget(user_client, "500")
        assert send.call_count == 1
        follow = user_client.get(r.location).data
        assert b"already exceeded" in follow


def test_failed_sns_publish_retries_next_time(user_client):
    with patch("app.services.budget_service.send_budget_alert", return_value=False) as send:
        set_budget(user_client, "100")
        add_tx(user_client, "200")
        assert Budget.query.one().alert_sent is False  # not marked sent if publish failed
    with patch("app.services.budget_service.send_budget_alert", return_value=True) as send:
        add_tx(user_client, "1")
        assert send.call_count == 1 and Budget.query.one().alert_sent is True


def test_edit_moving_transaction_to_other_month_reevaluates_both(user_client):
    with patch("app.services.budget_service.send_budget_alert", return_value=True):
        set_budget(user_client, "100")
        add_tx(user_client, "150")
        assert Budget.query.one().alert_sent is True
        tx = Transaction.query.one()
        user_client.post(f"/transactions/{tx.id}/edit", data={
            "transaction_type": "expense", "amount": "150", "category": "Food",
            "transaction_date": date(*LAST_MONTH, 5).isoformat()})
        assert Budget.query.one().alert_sent is False


def test_alert_message_content(app):
    class U: name, email, id = "Asha", "asha@example.com", 1
    b = Budget(year=2026, month=11, monthly_limit=Decimal("30000"), category=None)
    subject, body = build_budget_alert(U, b, Decimal("31500.50"), "November 2026")
    assert "November 2026" in subject
    assert "₹30,000.00" in body and "₹31,500.50" in body and "₹1,500.50" in body and "November 2026" in body
