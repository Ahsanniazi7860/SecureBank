"""Consent, password recovery, production configuration and payment step-up."""
import re

import pytest

from backend import create_app
from backend.extensions import db
from backend.models import (BehaviorConsent, BehaviorDeletionRequest, BehavioralRecord, PasswordReset, User,
                            UserSession)
from backend.seed import _check_seeding_allowed
from backend.services import banking_service as bs
from backend.services import catalog

from .conftest import PW, account_id, card_id, login, normal_payloads


def records(app):
    with app.app_context():
        return BehavioralRecord.query.count()


def consent(client, action):
    return client.post("/security/consent", data={"action": action})


# ---------------------------------------------------------------- consent
@pytest.mark.parametrize("ticked", [True, False])
def test_registration_stores_the_decision(client, app, ticked):
    data = dict(full_name="Carol Test", username="carol", email="carol@example.com", phone="0300 3333333",
                password="Carol@1234", confirm="Carol@1234", pin="1111")
    if ticked:
        data["accept"] = "y"
    assert client.post("/register", data=data).status_code == 302
    with app.app_context():
        c = BehaviorConsent.query.filter_by(user_id=User.query.filter_by(username="carol").one().id).one()
        assert c.granted is ticked and c.version == "1.0" and c.decided_at


def test_revoking_blocks_the_api_and_removes_the_monitor(alice, app):
    assert "behavior-monitor.js" in alice.get("/dashboard").text
    assert alice.post("/api/behavior", json=normal_payloads(1)[0]).status_code == 200
    consent(alice, "revoke")
    r = alice.post("/api/behavior", json=normal_payloads(1)[0])
    assert r.status_code == 403 and r.get_json()["code"] == "consent_required"
    assert alice.post("/api/security/simulate", json={"kind": "severe"}).status_code == 403
    assert "behavior-monitor.js" not in alice.get("/dashboard").text
    assert records(app) == 1
    with app.app_context():
        assert BehaviorConsent.query.filter(BehaviorConsent.revoked_at.isnot(None)).count() == 1


def test_old_consent_version_is_not_accepted(alice, app):
    app.config["CONSENT_VERSION"] = "2.0"
    assert alice.post("/api/behavior", json=normal_payloads(1)[0]).status_code == 403


def test_revoking_does_not_unlock_a_restricted_session(alice, app):
    alice.post("/api/security/simulate", json={"kind": "severe", "batches": 3})
    consent(alice, "revoke")
    with app.app_context():
        assert UserSession.query.filter_by(restricted=True).count() == 1


def test_deletion_request_removes_records(alice, app):
    alice.post("/api/behavior", json=normal_payloads(1)[0])
    consent(alice, "delete")
    assert records(app) == 0
    with app.app_context():
        assert BehaviorDeletionRequest.query.one().records_deleted == 1


# ---------------------------------------------------------------- password recovery
def start_reset(client, email="alice@example.com"):
    client.post("/forgot-password", data={"email": email})
    return re.search(r'class="code">(\d{6})<', client.get("/reset-password").text).group(1)


def finish(client, code, email="alice@example.com", password="Newpass@123"):
    return client.post("/reset-password", data={"email": email, "code": code, "password": password,
                                                "confirm": password})


def test_reset_changes_password_once(client, app):
    code = start_reset(client)
    assert finish(client, code).status_code == 302
    assert login(client, password=PW).status_code == 401
    assert finish(client, code, password="Another@123").status_code == 400     # single use
    assert login(client, password="Newpass@123").status_code == 302


def test_reset_attempt_limit_and_hashing(client, app):
    code = start_reset(client)
    with app.app_context():
        assert PasswordReset.query.one().code_hash != code
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        assert finish(client, wrong).status_code == 400
    assert finish(client, code).status_code == 400


def test_reset_looks_the_same_for_unknown_email(client, app):
    start_reset(client, "nobody@example.com")
    with app.app_context():
        assert PasswordReset.query.count() == 0


def test_expired_code_is_rejected(client, app):
    code = start_reset(client)
    with app.app_context():
        rec = PasswordReset.query.one()
        rec.expires_at = rec.created_at.replace(year=2000)
        db.session.commit()
    assert finish(client, code).status_code == 400


# ---------------------------------------------------------------- production configuration
GOOD_KEY = "k" * 64


@pytest.mark.parametrize("env", [
    {"SECRET_KEY": "", "DATABASE_URL": "sqlite://"},
    {"SECRET_KEY": GOOD_KEY, "DATABASE_URL": ""},
    {"SECRET_KEY": GOOD_KEY, "DATABASE_URL": "sqlite://", "SEED_DEMO": "1"},
])
def test_unsafe_production_refuses_to_start(monkeypatch, env):
    monkeypatch.setenv("SEED_DEMO", "0")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(RuntimeError):
        create_app("production")


def test_unknown_app_env_refuses_to_start():
    with pytest.raises(RuntimeError):
        create_app("prodution")


def test_seeding_needs_development_permission(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SEED_DEMO", "1")
    with pytest.raises(SystemExit):
        _check_seeding_allowed()


# ---------------------------------------------------------------- payments
def test_every_large_payment_needs_step_up(alice, app):
    aid = account_id(app)
    qr = bs_payload(app)
    alice.post("/api/goals", json={"name": "Car", "target": "500000"})
    alice.post(f"/api/cards/{card_id(app)}/limit", json={"value": 200000})
    for url, body in [("/api/qr/pay", {"account_id": aid, "payload": qr, "amount": 100000, "pin": "1234"}),
                      ("/api/goals/1/contribute", {"account_id": aid, "amount": 100000, "pin": "1234"}),
                      (f"/api/cards/{card_id(app)}/purchase", {"amount": 100000})]:
        r = alice.post(url, json=body)
        assert r.status_code == 403 and r.get_json()["code"] == "step_up_required", url


def bs_payload(app):
    with app.app_context():
        return bs.merchant_qr_payload(catalog.DEMO_MERCHANTS[0])


@pytest.mark.parametrize("amount", ["NaN", "Infinity", "-5", "abc"])
def test_bad_amounts_are_rejected_cleanly(alice, app, amount):
    r = alice.post("/api/qr/pay", json={"account_id": account_id(app), "payload": bs_payload(app),
                                        "amount": amount, "pin": "1234"})
    assert r.status_code == 400


def test_unknown_bank_is_rejected(alice):
    r = alice.post("/api/beneficiaries", json={"name": "Some One", "account_number": "ABCDEFGH123",
                                               "bank_name": "Made Up Bank"})
    assert r.status_code == 400
