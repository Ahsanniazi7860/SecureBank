"""Scenario 4: unauthorised users must not reach admin pages or APIs. Also object-level access."""
import pytest
from .conftest import account_id, login

ADMIN_PAGES = ["/admin/", "/admin/model", "/admin/users", "/admin/sessions", "/admin/alerts", "/admin/risk",
               "/admin/behavior", "/admin/verifications", "/admin/transactions", "/admin/logs"]
ADMIN_APIS = ["/admin/api/overview", "/admin/api/table/users", "/admin/api/table/alerts", "/admin/api/events/1"]


@pytest.mark.parametrize("path", ADMIN_PAGES + ADMIN_APIS)
def test_anonymous_cannot_access_admin(client, path):
    assert client.get(path).status_code in (302, 401)


@pytest.mark.parametrize("path", ADMIN_PAGES + ADMIN_APIS)
def test_regular_user_gets_403_on_admin(alice, path):
    assert alice.get(path).status_code == 403


def test_regular_user_cannot_run_admin_actions(alice):
    assert alice.post("/admin/api/users/2/status", json={"status": "suspended"}).status_code == 403
    assert alice.post("/admin/api/sessions/1/terminate").status_code == 403


def test_admin_can_access_admin_pages(admin):
    for p in ADMIN_PAGES:
        assert admin.get(p).status_code == 200, p


def test_admin_redirected_away_from_customer_banking(admin):
    r = admin.get("/dashboard")
    assert r.status_code == 302 and "/admin" in r.headers["Location"]


def test_user_cannot_view_another_users_account_or_receipt(app, alice):
    bob_acct = account_id(app, "bob")
    assert alice.get(f"/accounts/{bob_acct}").status_code == 404
    assert alice.get(f"/accounts/{bob_acct}/statement.pdf?month=2026-11").status_code in (400, 404)


def test_user_cannot_use_another_users_account_for_payment(app, alice):
    r = alice.post("/api/transfers", json={"kind": "own", "from_account_id": account_id(app, "bob"),
                                          "to_account_id": account_id(app, "alice"), "amount": "100", "pin": "1234"})
    assert r.status_code == 400 and r.get_json()["code"] == "bad_account"


def test_admin_api_hides_full_emails(admin):
    rows = admin.get("/admin/api/table/users").get_json()["data"]
    assert rows and all("@" in r["email"] and "alice@example.com" != r["email"] for r in rows)


def test_banking_api_requires_authentication(client):
    assert client.post("/api/transfers", json={}).status_code == 401
    assert client.post("/api/behavior", json={}).status_code == 401
    assert client.get("/api/transactions").status_code == 401
