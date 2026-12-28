"""Registration, login/logout, session handling."""
from backend.extensions import db
from backend.models import LoginHistory, User, UserSession
from backend.utils.helpers import utcnow
from datetime import timedelta
from .conftest import PW, login

REG = dict(full_name="Carol Test", username="carol", email="carol@example.com", phone="0333 3333333",
           password="Carol@1234", confirm="Carol@1234", pin="1111", accept="y")


def test_registration_creates_user_accounts_and_card(client, app):
    r = client.post("/register", data=REG)
    assert r.status_code == 302
    with app.app_context():
        u = User.query.filter_by(username="carol").first()
        assert u and u.role == "user" and len(u.accounts) == 2 and u.profile.pin_hash


def test_password_and_pin_are_hashed(client, app):
    client.post("/register", data=REG)
    with app.app_context():
        u = User.query.filter_by(username="carol").first()
        assert "Carol@1234" not in u.password_hash and u.password_hash.startswith(("scrypt", "pbkdf2"))
        assert u.profile.pin_hash and "1111" not in u.profile.pin_hash


def test_registration_validation(client):
    for bad, key in [({**REG, "password": "short", "confirm": "short"}, "password"),
                     ({**REG, "email": "not-an-email"}, "email"),
                     ({**REG, "username": "a b"}, "username"),
                     ({**REG, "confirm": "Different@1"}, "confirm"),
                     ({**REG, "pin": "12"}, "pin"),
                     ({**REG, "phone": "123"}, "phone"),
                     ({**REG, "pin": "12"}, "pin")]:
        assert client.post("/register", data=bad).status_code == 400, key


def test_duplicate_username_and_email_rejected(client):
    assert client.post("/register", data={**REG, "username": "alice"}).status_code == 400
    assert client.post("/register", data={**REG, "email": "ALICE@example.com"}).status_code == 400


def test_weak_password_without_digit_rejected(client):
    assert client.post("/register", data={**REG, "password": "OnlyLetters", "confirm": "OnlyLetters"}).status_code == 400


def test_login_logout_flow(client):
    assert client.get("/dashboard").status_code == 302                     # anonymous
    assert login(client).status_code == 302
    assert client.get("/dashboard").status_code == 200
    assert client.post("/logout").status_code == 302
    assert client.get("/dashboard").status_code == 302


def test_wrong_password_is_generic_and_logged(client, app):
    r = client.post("/login", data={"identifier": "alice", "password": "nope"})
    r2 = client.post("/login", data={"identifier": "ghost", "password": "nope"})
    assert r.status_code == r2.status_code == 401
    assert b"Invalid username or password" in r.data and b"Invalid username or password" in r2.data  # no user enumeration
    with app.app_context():
        assert LoginHistory.query.filter_by(success=False).count() == 2


def test_login_by_email_works(client):
    assert client.post("/login", data={"identifier": "alice@example.com", "password": PW}).status_code == 302


def test_account_lockout_after_repeated_failures(client):
    for _ in range(5):
        client.post("/login", data={"identifier": "alice", "password": "wrong"})
    r = client.post("/login", data={"identifier": "alice", "password": PW})     # correct password, but locked
    assert r.status_code == 401 and b"temporarily locked" in r.data


def test_session_record_created_and_closed(alice, app):
    with app.app_context():
        s = UserSession.query.first()
        assert s.session_status == "active" and s.risk_level == "low" and len(s.token) == 64
    alice.post("/logout")
    with app.app_context():
        assert UserSession.query.first().session_status == "ended"


def test_idle_session_expires(alice, app):
    with app.app_context():
        s = UserSession.query.first()
        s.last_activity = utcnow() - timedelta(hours=2)
        db.session.commit()
    r = alice.get("/dashboard")
    assert r.status_code == 302 and "/login" in r.headers["Location"]
    with app.app_context():
        assert UserSession.query.first().session_status == "expired"


def test_terminated_session_is_rejected(alice, app):
    with app.app_context():
        s = UserSession.query.first(); s.session_status = "terminated"; db.session.commit()
    assert alice.get("/dashboard").status_code == 302


def test_suspended_user_cannot_login(client, app):
    with app.app_context():
        User.query.filter_by(username="alice").first().account_status = "suspended"; db.session.commit()
    assert login(client).status_code == 401


def test_open_redirect_is_blocked(client):
    r = client.post("/login?next=//evil.example", data={"identifier": "alice", "password": PW})
    assert r.status_code == 302 and "evil.example" not in r.headers["Location"]


def test_session_cookie_flags(client):
    r = login(client)
    cookie = [h for h in r.headers.getlist("Set-Cookie") if h.startswith("session=")][0]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie


def test_forgot_password_does_not_reveal_accounts(client):
    a = client.post("/forgot-password", data={"email": "alice@example.com"})
    b = client.post("/forgot-password", data={"email": "nobody@example.com"})
    assert a.status_code == b.status_code == 302 and a.location == b.location
