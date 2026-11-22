from conftest import get_user, login, logout, register


def test_register_creates_user_with_hashed_password(client):
    r = register(client)
    assert r.status_code == 302 and r.location.endswith("/dashboard/")
    user = get_user()
    assert user is not None
    assert user.password_hash != "secret123"
    assert "secret123" not in user.password_hash
    assert user.password_hash.startswith(("scrypt:", "pbkdf2:"))
    assert user.check_password("secret123")


def test_register_rejects_duplicate_email_case_insensitive(client):
    register(client)
    logout(client)
    r = register(client, email="ASHA@example.com")
    assert r.status_code == 200
    assert b"already exists" in r.data


def test_register_validation(client):
    r = client.post("/auth/register", data={"name": "A", "email": "not-an-email", "password": "short",
                                            "confirm_password": "different"})
    assert r.status_code == 200
    assert get_user("not-an-email") is None
    r = register(client, password="onlyletters")
    assert b"at least one letter and one number" in r.data


def test_login_and_logout(client):
    register(client)
    logout(client)
    assert client.get("/dashboard/").status_code == 302  # protected after logout
    r = login(client)
    assert r.status_code == 302
    assert client.get("/dashboard/").status_code == 200
    r = logout(client)
    assert r.location.endswith("/auth/login")
    assert client.get("/dashboard/").status_code == 302


def test_invalid_login(client):
    register(client)
    logout(client)
    r = login(client, password="wrong-pass1")
    assert r.status_code == 401
    assert b"Invalid email or password" in r.data
    r = login(client, email="nobody@example.com")
    assert r.status_code == 401
    assert client.get("/dashboard/").status_code == 302


def test_logout_requires_post(client):
    register(client)
    assert client.get("/auth/logout").status_code == 405


def test_protected_routes_redirect_to_login(client):
    for path in ["/dashboard/", "/transactions/", "/transactions/new", "/budgets/", "/transactions/export.csv",
                 "/dashboard/api/summary"]:
        r = client.get(path)
        assert r.status_code == 302 and "/auth/login" in r.location, path


def test_open_redirect_blocked(client):
    register(client)
    logout(client)
    r = client.post("/auth/login?next=https://evil.example.com/", data={"email": "asha@example.com",
                                                                       "password": "secret123"})
    assert r.location.endswith("/dashboard/")
    logout(client)
    r = client.post("/auth/login?next=/budgets/", data={"email": "asha@example.com", "password": "secret123"})
    assert r.location.endswith("/budgets/")
