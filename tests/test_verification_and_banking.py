"""Step-up verification, high-risk restrictions and the simulated banking operations."""
import json
from decimal import Decimal

import pytest
from sqlalchemy import func

from backend.extensions import db
from backend.models import Account, Beneficiary, Card, Notification, SecurityEvent, Transaction, VerificationRecord
from backend.services import banking_service as bs
from backend.services import catalog
from .conftest import account_id, account_number, anomaly_payloads, card_id, login, session_of


def go_high(client):
    for p in anomaly_payloads(4, "severe", seed=9):
        client.post("/api/behavior", json=p)


def transfer(client, app, amount="500", pin="1234", **kw):
    return client.post("/api/transfers", json={"kind": "own", "from_account_id": account_id(app, "alice", "savings"),
                       "to_account_id": account_id(app, "alice", "current"), "amount": amount, "pin": pin, **kw})


def verify(client):
    code = client.post("/api/security/challenge").get_json()["demo_code"]
    return client.post("/api/security/verify", json={"code": code})


# ------------------------------------------------------------------ adaptive security
def test_low_risk_allows_sensitive_actions(alice, app):
    assert transfer(alice, app).status_code == 200


def test_high_risk_blocks_sensitive_actions_with_423(alice, app):
    go_high(alice)
    r = transfer(alice, app)
    assert r.status_code == 423 and r.get_json()["code"] == "high_risk_restricted"
    with app.app_context():
        assert Transaction.query.filter_by(transaction_type="own_transfer").count() == 0     # nothing moved


def test_high_risk_still_allows_read_only_pages(alice):
    go_high(alice)
    assert alice.get("/dashboard").status_code == 200 and alice.get("/transactions").status_code == 200


def test_medium_risk_requires_verification_403(alice, app):
    with app.app_context():
        from backend.models import UserSession
        s = UserSession.query.order_by(UserSession.id.desc()).first()
        s.risk_level, s.verification_required = "medium", True
        db.session.commit()
    r = transfer(alice, app)
    assert r.status_code == 403 and r.get_json()["code"] == "verification_required"


def test_html_pages_redirect_to_verification_when_restricted(alice, app):
    go_high(alice)
    r = alice.post("/profile/password", data={"current": "x", "new": "y", "confirm": "y"})
    assert r.status_code == 302 and "/security/verify" in r.headers["Location"]


def test_recovery_after_successful_verification(alice, app):
    go_high(alice)
    body = verify(alice).get_json()
    assert body["ok"] and body["risk_category"] == "low" and not body["restricted"] and not body["verification_required"]
    assert transfer(alice, app).status_code == 200
    with app.app_context():
        types = {e.event_type for e in SecurityEvent.query}
        assert {"risk_escalation", "verification_success"} <= types
        assert VerificationRecord.query.one().verification_status == "verified"


def test_wrong_code_does_not_restore_access_and_locks_after_3(alice, app):
    go_high(alice)
    alice.post("/api/security/challenge")
    codes = [alice.post("/api/security/verify", json={"code": "000000"}).status_code for _ in range(3)]
    assert codes[:2] == [400, 400] and codes[2] == 429
    assert transfer(alice, app).status_code == 423
    with app.app_context():
        assert VerificationRecord.query.one().verification_status == "failed"


def test_expired_code_rejected(alice, app):
    from datetime import timedelta
    from backend.utils.helpers import utcnow
    go_high(alice)
    code = alice.post("/api/security/challenge").get_json()["demo_code"]
    with app.app_context():
        v = VerificationRecord.query.one(); v.expires_at = utcnow() - timedelta(seconds=1); db.session.commit()
    assert alice.post("/api/security/verify", json={"code": code}).status_code == 400


def test_otp_never_stored_in_plaintext_or_logged(alice, app, caplog):
    go_high(alice)
    with caplog.at_level("DEBUG"):
        code = alice.post("/api/security/challenge").get_json()["demo_code"]
    with app.app_context():
        v = VerificationRecord.query.one()
        assert code not in json.dumps({c.name: str(getattr(v, c.name)) for c in v.__table__.columns})
        assert v.code_hash and len(v.code_hash) == 64
    assert code not in caplog.text


def test_demo_code_hidden_in_production_style_config():
    from .conftest import make_app
    app = make_app(DEMO_OTP_DISPLAY=False)
    c = app.test_client(); login(c, "alice")
    assert "demo_code" not in c.post("/api/security/challenge").get_json()


def test_high_value_transfer_needs_fresh_step_up(alice, app):
    r = transfer(alice, app, amount="100000")
    assert r.status_code == 403 and r.get_json()["code"] == "step_up_required"
    assert verify(alice).status_code == 200
    assert transfer(alice, app, amount="100000").status_code == 200


def test_simulator_endpoint_runs_real_pipeline(alice, app):
    r = alice.post("/api/security/simulate", json={"kind": "severe", "batches": 3}).get_json()
    assert r["simulated"] and r["risk_category"] == "high"
    with app.app_context():
        assert "simulated input" in SecurityEvent.query.first().details


# ------------------------------------------------------------------ banking
def balances(app, user):
    with app.app_context():
        from backend.models import User
        u = User.query.filter_by(username=user).first()
        return {a.account_type: a.balance for a in u.accounts}


def test_own_transfer_moves_money_and_writes_two_ledger_rows(alice, app):
    before = balances(app, "alice")
    r = transfer(alice, app, amount="1000"); assert r.status_code == 200
    after = balances(app, "alice")
    assert after["savings"] == before["savings"] - 1000 and after["current"] == before["current"] + 1000
    with app.app_context():
        assert Transaction.query.filter_by(transaction_type="own_transfer").count() == 2


def test_same_bank_transfer_credits_the_receiver(alice, app):
    with app.app_context():
        from backend.models import User
        uid = User.query.filter_by(username="alice").first().id
    b = alice.post("/api/beneficiaries", json={"name": "Bob Test", "account_number": account_number(app), "bank_name": "SecureBank"})
    assert b.status_code == 200
    with app.app_context():
        ben_id = Beneficiary.query.one().id
    before = balances(app, "bob")["current"]
    r = alice.post("/api/transfers", json={"kind": "bank", "from_account_id": account_id(app, "alice", "current"), "beneficiary_id": ben_id, "amount": "2500", "pin": "1234"})
    assert r.status_code == 200
    assert balances(app, "bob")["current"] == before + 2500
    with app.app_context():
        assert Notification.query.filter(Notification.title == "Money received").count() == 1


def test_interbank_transfer_charges_fee(alice, app):
    alice.post("/api/beneficiaries", json={"name": "Usman Tariq", "account_number": "PK36HBLB0000123456789012", "bank_name": "HBL (simulated)"})
    with app.app_context():
        ben_id = Beneficiary.query.one().id
    before = balances(app, "alice")["current"]
    r = alice.post("/api/transfers", json={"kind": "interbank", "from_account_id": account_id(app, "alice", "current"), "beneficiary_id": ben_id, "amount": "1000", "pin": "1234"})
    assert r.status_code == 200 and balances(app, "alice")["current"] == before - 1025


@pytest.mark.parametrize("amount,code", [("0", "invalid_amount"), ("-50", "invalid_amount"), ("abc", "invalid_amount"),
                                         ("999999999", "limit_exceeded"), ("400000", "insufficient_funds")])
def test_invalid_amounts_rejected(alice, app, amount, code):
    r = alice.post("/api/transfers", json={"kind": "own", "from_account_id": account_id(app, "alice", "current"),
                   "to_account_id": account_id(app, "alice", "savings"), "amount": amount, "pin": "1234"})
    assert r.status_code in (400, 403) and r.get_json()["code"] in (code, "step_up_required")


def test_wrong_pin_rejected_and_no_money_moves(alice, app):
    before = balances(app, "alice")
    assert transfer(alice, app, pin="0000").get_json()["code"] == "bad_pin"
    assert balances(app, "alice") == before


def test_cannot_transfer_to_same_account(alice, app):
    a = account_id(app, "alice", "savings")
    r = alice.post("/api/transfers", json={"kind": "own", "from_account_id": a, "to_account_id": a, "amount": "10", "pin": "1234"})
    assert r.get_json()["code"] == "same_account"


def test_beneficiary_validation(alice, app):
    for bad in [{"name": "<script>alert(1)</script>", "account_number": "PK36HBLB0000123456789012", "bank_name": "HBL (simulated)"},
                {"name": "Ok Name", "account_number": "x", "bank_name": "HBL (simulated)"},
                {"name": "Ok Name", "account_number": "PK00SBAI0000000000000000", "bank_name": "SecureBank"}]:
        assert alice.post("/api/beneficiaries", json=bad).status_code == 400


def test_bill_payment_and_duplicate_protection(alice, app):
    inq = alice.post("/api/bills/inquiry", json={"category": "electricity", "biller": "LESCO", "consumer_no": "1234567890"}).get_json()["bill"]
    body = {"account_id": account_id(app, "alice", "current"), "category": "electricity", "biller": "LESCO", "consumer_no": "1234567890", "pin": "1234"}
    assert alice.post("/api/bills/pay", json=body).status_code == 200
    with app.app_context():
        assert float(Transaction.query.filter_by(transaction_type="bill_payment").one().amount) == inq["amount"]
    assert alice.post("/api/bills/pay", json=body).get_json()["code"] == "already_paid"
    assert alice.post("/api/bills/inquiry", json={"category": "electricity", "biller": "Nope", "consumer_no": "1234567890"}).status_code == 400
    assert alice.post("/api/bills/inquiry", json={"category": "gas", "biller": "SNGPL", "consumer_no": "12ab"}).status_code == 400


def test_mobile_topup_rules(alice, app):
    base = {"account_id": account_id(app, "alice", "current"), "operator": "Jazz", "phone": "0300 1234567", "mode": "prepaid", "amount": "500", "pin": "1234"}
    assert alice.post("/api/topup", json=base).status_code == 200
    assert alice.post("/api/topup", json={**base, "operator": "Zong"}).get_json()["code"] == "operator_mismatch"
    assert alice.post("/api/topup", json={**base, "phone": "12345"}).get_json()["code"] == "bad_phone"
    assert alice.post("/api/topup", json={**base, "amount": "10"}).status_code == 400
    pkg = catalog.OPERATORS["Jazz"]["packages"][0]
    assert alice.post("/api/topup", json={**base, "mode": "package", "package": pkg[0]}).status_code == 200


def test_qr_payment_and_tamper_detection(alice, app):
    with app.app_context():
        payload = bs.merchant_qr_payload(catalog.DEMO_MERCHANTS[0])
    ok = alice.post("/api/qr/pay", json={"account_id": account_id(app, "alice", "current"), "payload": payload, "amount": "300", "pin": "1234"})
    assert ok.status_code == 200
    tampered = payload.replace("Metro", "Evil")
    assert alice.post("/api/qr/resolve", json={"payload": tampered}).get_json()["code"] == "bad_qr"
    assert alice.post("/api/qr/resolve", json={"payload": "garbage"}).status_code == 400


def test_card_controls_are_enforced(alice, app):
    cid = card_id(app)
    buy = lambda **k: alice.post(f"/api/cards/{cid}/purchase", json={"merchant": "Demo Shop", "amount": "500", "online": True, **k})
    assert buy().status_code == 200
    assert alice.post(f"/api/cards/{cid}/freeze", json={"value": True}).status_code == 200
    assert buy().get_json()["code"] == "card_frozen"
    alice.post(f"/api/cards/{cid}/freeze", json={"value": False})
    alice.post(f"/api/cards/{cid}/online", json={"value": False})
    assert buy().get_json()["code"] == "online_disabled" and buy(online=False).status_code == 200
    alice.post(f"/api/cards/{cid}/limit", json={"value": 2000})
    assert buy(amount="5000", online=False).get_json()["code"] == "limit_exceeded"
    alice.post(f"/api/cards/{cid}/active", json={"value": False})
    assert buy(online=False).get_json()["code"] == "card_inactive"


def test_card_actions_blocked_for_other_users_cards(alice, app):
    from .conftest import card_id as cid_of
    assert alice.post(f"/api/cards/{cid_of(app, 'bob')}/freeze", json={"value": True}).status_code == 400


def test_savings_goal_and_budget_flow(alice, app):
    assert alice.post("/api/goals", json={"name": "Trip", "target": "20000"}).status_code == 200
    assert alice.post("/api/goals/1/contribute", json={"amount": "5000", "account_id": account_id(app, "alice", "savings"), "pin": "1234"}).status_code == 200
    assert alice.post("/api/budgets", json={"category": "food", "limit": "10000"}).status_code == 200
    assert alice.post("/api/budgets", json={"category": "bogus", "limit": "10000"}).status_code == 400


def test_ledger_is_consistent_with_balances(alice, app):
    transfer(alice, app, amount="1234")
    alice.post("/api/topup", json={"account_id": account_id(app, "alice", "current"), "operator": "Jazz", "phone": "03001234567", "mode": "prepaid", "amount": "500", "pin": "1234"})
    with app.app_context():
        for a in Account.query.all():
            cr = db.session.query(func.coalesce(func.sum(Transaction.amount), 0)).filter_by(account_id=a.id, direction="credit").scalar()
            dr = db.session.query(func.coalesce(func.sum(Transaction.amount + Transaction.fee), 0)).filter_by(account_id=a.id, direction="debit").scalar()
            assert Decimal(cr) - Decimal(dr) == a.balance, a.account_number


def test_statement_pdf_and_receipt_access(alice, app):
    transfer(alice, app)
    r = alice.get(f"/accounts/{account_id(app, 'alice', 'savings')}/statement.pdf?month=2026-11")
    assert r.status_code == 200 and r.data[:4] == b"%PDF"
    with app.app_context():
        ref = Transaction.query.first().reference
    assert alice.get(f"/receipt/{ref}").status_code == 200


def test_receipt_of_another_user_is_not_visible(app):
    a, b = app.test_client(), app.test_client()
    login(a, "alice"); login(b, "bob")
    transfer(a, app)
    with app.app_context():
        ref = Transaction.query.filter_by(user_id=1).first().reference
    assert b.get(f"/receipt/{ref}").status_code == 404


def test_transaction_api_filters(alice, app):
    transfer(alice, app)
    rows = alice.get("/api/transactions?type=own_transfer&direction=debit").get_json()["data"]
    assert len(rows) == 1 and rows[0]["direction"] == "debit"
    assert alice.get("/api/transactions?from=not-a-date").status_code == 400
