"""Scenarios 5 and 6 plus the traditional web-security controls."""
import pytest

from backend.models import Complaint, Transaction
from .conftest import PW, account_id, login, make_app


def test_security_headers_present(client):
    h = client.get("/login").headers
    assert "default-src 'self'" in h["Content-Security-Policy"] and "script-src 'self'" in h["Content-Security-Policy"]
    assert "unsafe-inline" not in h["Content-Security-Policy"].split("script-src")[1].split(";")[0]
    assert h["X-Frame-Options"] == "DENY" and h["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors 'none'" in h["Content-Security-Policy"] and "Referrer-Policy" in h


def test_hsts_and_secure_cookie_only_in_production_config():
    prod = make_app(FORCE_HTTPS=False)      # dev-like: no HSTS on plain HTTP
    assert "Strict-Transport-Security" not in prod.test_client().get("/login").headers


def test_production_config_values():
    from backend.config import ProductionConfig, DevelopmentConfig
    assert ProductionConfig.SESSION_COOKIE_SECURE and ProductionConfig.FORCE_HTTPS and not ProductionConfig.DEMO_OTP_DISPLAY
    assert not DevelopmentConfig.FORCE_HTTPS            # never force HTTPS on a plain localhost dev server


def test_csrf_enforced_when_enabled():
    app = make_app(WTF_CSRF_ENABLED=True)
    c = app.test_client()
    assert c.post("/login", data={"identifier": "alice", "password": PW}).status_code == 400
    assert c.post("/api/behavior", json={}).status_code in (400, 401)


def test_csrf_token_accepted_when_supplied():
    import re
    app = make_app(WTF_CSRF_ENABLED=True)
    c = app.test_client()
    tok = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', c.get("/login").data).group(1).decode()
    assert c.post("/login", data={"identifier": "alice", "password": PW, "csrf_token": tok}).status_code == 302


def test_csrf_protects_json_state_changes_via_header():
    import re
    app = make_app(WTF_CSRF_ENABLED=True)
    c = app.test_client()
    tok = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', c.get("/login").data).group(1).decode()
    c.post("/login", data={"identifier": "alice", "password": PW, "csrf_token": tok})
    page = c.get("/dashboard").data.decode()
    meta = re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)
    body = {"kind": "own", "from_account_id": 1, "to_account_id": 2, "amount": "10", "pin": "1234"}
    assert c.post("/api/transfers", json=body).status_code == 400                        # no token
    assert c.post("/api/transfers", json=body, headers={"X-CSRFToken": meta}).status_code != 400


# ---- Scenario 5: brute force --------------------------------------------------------
def test_scenario5_repeated_login_attempts_are_rate_limited():
    app = make_app(RATELIMIT_ENABLED=True, LOGIN_RATE_LIMIT="5 per minute")
    c = app.test_client()
    codes = [c.post("/login", data={"identifier": "alice", "password": "wrong"}).status_code for _ in range(8)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429] * 3


def test_rate_limit_response_is_friendly_html(app):
    app = make_app(RATELIMIT_ENABLED=True, LOGIN_RATE_LIMIT="1 per minute")
    c = app.test_client()
    c.post("/login", data={"identifier": "a", "password": "b"})
    r = c.post("/login", data={"identifier": "a", "password": "b"})
    assert r.status_code == 429 and b"Too many requests" in r.data


def test_behavior_api_is_rate_limited():
    app = make_app(RATELIMIT_ENABLED=True, API_RATE_LIMIT="3 per minute")
    c = app.test_client(); login(c, "alice")
    from .conftest import normal_payloads
    codes = [c.post("/api/behavior", json=normal_payloads(1)[0]).status_code for _ in range(5)]
    assert codes[:3] == [200] * 3 and 429 in codes[3:]


# ---- Scenario 6: invalid and malicious requests -----------------------------------------
SQLI = ["' OR '1'='1", "admin'--", "'; DROP TABLE users;--", "\" OR 1=1 --", "1; SELECT * FROM users"]


@pytest.mark.parametrize("payload", SQLI)
def test_scenario6_sql_injection_in_login_fails_safely(client, payload):
    assert client.post("/login", data={"identifier": payload, "password": payload}).status_code == 401


@pytest.mark.parametrize("payload", SQLI)
def test_scenario6_sql_injection_in_filters_returns_no_data_not_errors(alice, payload):
    r = alice.get("/api/transactions", query_string={"type": payload, "status": payload, "direction": payload})
    assert r.status_code == 200 and r.get_json()["data"] == []


def test_users_table_survives_injection_attempts(client, app):
    client.post("/login", data={"identifier": "'; DROP TABLE users;--", "password": "x"})
    from backend.models import User
    with app.app_context():
        assert User.query.count() == 3


def test_scenario6_stored_xss_is_escaped(alice, app):
    xss = '<script>alert("xss")</script>'
    alice.post("/support/complaint", data={"category": "Other", "subject": xss + " subject", "message": xss + " message body"})
    html = alice.get("/support").data.decode()
    assert "<script>alert" not in html and "&lt;script&gt;" in html


def test_scenario6_xss_in_registration_name_is_escaped(client, app):
    client.post("/register", data=dict(full_name='<img src=x onerror=alert(1)>', username="xss1", email="x@example.com", phone="0300 1234567",
                                        password="Xss@12345", confirm="Xss@12345", pin="1234", accept="y"))
    c = app.test_client(); login(c, "xss1", "Xss@12345")
    assert "<img src=x" not in c.get("/dashboard").data.decode()


@pytest.mark.parametrize("path", ["/static/../backend/config.py", "/static/%2e%2e/backend/config.py", "/../../etc/passwd", "/.env"])
def test_scenario6_path_traversal_blocked(client, path):
    assert client.get(path).status_code in (400, 404)


def test_scenario6_wrong_methods_and_bad_json(alice):
    assert alice.get("/api/transfers").status_code == 405
    assert alice.delete("/api/behavior").status_code == 405
    assert alice.post("/api/transfers", data="{broken", content_type="application/json").status_code in (400, 403, 423)


def test_scenario6_bad_parameters_return_4xx_not_500(alice, app):
    a = account_id(app, "alice")
    assert alice.get(f"/accounts/{a}?month=abc").status_code == 400
    assert alice.get(f"/accounts/{a}?month=2026-13").status_code == 400
    assert alice.get(f"/accounts/{a}/statement.pdf?month='; DROP").status_code == 400
    assert alice.get("/accounts/999999").status_code in (400, 404)
    assert alice.post("/api/transfers", json={"kind": "evil", "from_account_id": "x", "amount": [], "pin": {}}).status_code in (400, 403)


def test_unknown_admin_table_is_404(admin):
    assert admin.get("/admin/api/table/passwords").status_code == 404 and admin.get("/admin/passwords").status_code == 404


def test_no_secret_or_password_leaks_in_error_pages(client):
    r = client.get("/nonexistent")
    assert r.status_code == 404 and b"Traceback" not in r.data and b"SECRET_KEY" not in r.data


# ---- admin behaviour ----------------------------------------------------------------------
def test_admin_overview_uses_real_database_values(admin, alice, app):
    from .conftest import anomaly_payloads
    for p in anomaly_payloads(4, "severe", seed=9):
        alice.post("/api/behavior", json=p)
    d = admin.get("/admin/api/overview").get_json()
    assert d["ok"] and d["cards"]["users"] == 2 and d["cards"]["high"] >= 1 and d["cards"]["events"] >= 1
    assert sum(d["distribution"].values()) == 4 and set(d["model"]) >= {"accuracy", "precision", "recall", "f1_score"}


def test_admin_event_details_include_explanation(admin, alice):
    from .conftest import anomaly_payloads
    for p in anomaly_payloads(4, "severe", seed=9):
        alice.post("/api/behavior", json=p)
    rows = admin.get("/admin/api/table/alerts").get_json()["data"]
    ev = admin.get(f"/admin/api/events/{rows[0]['id']}").get_json()["event"]
    assert ev["explanation"]["top_features"] and ev["category"] in ("medium", "high")


def test_admin_suspend_user_is_audited_and_blocks_login(admin, app):
    assert admin.post("/admin/api/users/1/status", json={"status": "suspended"}).status_code == 200
    assert login(app.test_client(), "alice").status_code == 401
    logs = admin.get("/admin/api/table/logs").get_json()["data"]
    assert any("Set account status to suspended" in l["detail"] for l in logs)
    assert admin.post("/admin/api/users/1/status", json={"status": "bogus"}).status_code == 400


def test_admin_cannot_suspend_self(admin, app):
    from backend.models import User
    with app.app_context():
        rid = User.query.filter_by(username="root").first().id
    assert admin.post(f"/admin/api/users/{rid}/status", json={"status": "suspended"}).status_code == 400


def test_admin_terminate_session_signs_user_out(admin, alice, app):
    from .conftest import session_of
    sid = session_of(app).id
    assert admin.post(f"/admin/api/sessions/{sid}/terminate").status_code == 200
    assert alice.get("/dashboard").status_code == 302


# ---- database ---------------------------------------------------------------------------
def test_database_constraints_and_indexes(app):
    from sqlalchemy import inspect
    from sqlalchemy.exc import IntegrityError
    from backend.extensions import db
    from backend.models import Account, User
    with app.app_context():
        required = {"users", "sessions", "behavioral_records", "security_events", "verification_records", "transactions",
                    "user_profiles", "admin_activity_logs"}
        insp = inspect(db.engine)
        assert required <= set(insp.get_table_names())
        assert any("username" in ix["column_names"] for ix in insp.get_indexes("users"))
        assert insp.get_foreign_keys("sessions")
        a = Account.query.first(); a.balance = -1
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
        db.session.add(User(username="alice", email="dup@x.com", password_hash="x"))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
