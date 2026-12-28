"""Registration, login (with lockout), session lifecycle."""
import re
import secrets
from datetime import timedelta

from flask import current_app, request, session as flask_session
from flask_login import login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..models import (Account, Card, LoginHistory, Transaction, User, UserProfile, UserSession)
from ..utils.helpers import device_label, mask_ip, new_reference, utcnow
from .notifications import notify

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,32}$")
_DUMMY_HASH = generate_password_hash("dummy-password-for-timing")


class AuthError(Exception):
    pass


def validate_password(pw):
    if len(pw) < 8 or not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        raise AuthError("Password must be at least 8 characters and include a letter and a number.")


def _account_number():
    while True:
        num = f"PK{secrets.randbelow(90) + 10}SBAI{secrets.randbelow(10**16):016d}"
        if not Account.query.filter_by(account_number=num).first():
            return num


def create_user(username, email, password, full_name=None, phone=None, pin=None, role="user",
                opening=True, city=None, monitoring_consent=None):
    """Create a user with profile, two simulated accounts and a virtual card."""
    if not USERNAME_RE.match(username or ""):
        raise AuthError("Username must be 3-32 characters: letters, numbers, underscore.")
    validate_password(password)
    if User.query.filter(db.func.lower(User.username) == username.lower()).first():
        raise AuthError("That username is already taken.")
    if User.query.filter(db.func.lower(User.email) == email.lower()).first():
        raise AuthError("An account with that email already exists.")
    user = User(username=username, email=email.lower(), role=role)
    user.set_password(password)
    user.profile = UserProfile(full_name=full_name or username, phone=phone, city=city,
                               pin_hash=generate_password_hash(pin) if pin else None)
    db.session.add(user)
    db.session.flush()
    if role == "user":
        sav = Account(user_id=user.id, account_number=_account_number(), account_title=user.display_name,
                      account_type="savings", balance=0)
        cur = Account(user_id=user.id, account_number=_account_number(), account_title=user.display_name,
                      account_type="current", balance=0)
        db.session.add_all([sav, cur])
        db.session.flush()
        exp = utcnow() + timedelta(days=365 * 4)
        db.session.add(Card(user_id=user.id, account_id=cur.id, last4=f"{secrets.randbelow(10000):04d}",
                            holder_name=(user.display_name or username).upper()[:26],
                            expiry=f"{exp.month:02d}/{exp.year % 100:02d}"))
        if opening:
            from decimal import Decimal
            for acct, amt in ((sav, Decimal("150000")), (cur, Decimal("35000"))):
                acct.balance = amt
                db.session.add(Transaction(
                    user_id=user.id, account_id=acct.id, transaction_type="deposit", direction="credit",
                    amount=amt, balance_after=amt, description="Simulated opening balance",
                    category="other", counterparty=f"{current_app.config['BRAND_NAME']} (simulated)", reference=new_reference("DEP")))
        notify(user.id, "system", f"Welcome to {current_app.config['BRAND_NAME']}",
               "Your simulated accounts are ready. No real money is involved.", force=True)
    db.session.commit()
    if role == "user" and monitoring_consent is not None:
        from .consent_service import record_decision
        record_decision(user.id, monitoring_consent)
    return user


def _log_login(user, username, ok, reason):
    db.session.add(LoginHistory(user_id=user.id if user else None, username_attempted=(username or "")[:64],
                                success=ok, reason=reason, ip_masked=mask_ip(request.remote_addr),
                                device=device_label(request.headers.get("User-Agent"))))


def attempt_login(identifier, password):
    """Return the User on success or raise AuthError with a deliberately generic message."""
    cfg = current_app.config
    identifier = (identifier or "").strip()
    user = User.query.filter((db.func.lower(User.username) == identifier.lower()) |
                             (db.func.lower(User.email) == identifier.lower())).first()
    generic = AuthError("Invalid username or password.")
    if not user:
        check_password_hash(_DUMMY_HASH, password or "")      # equalise timing
        _log_login(None, identifier, False, "unknown_user")
        db.session.commit()
        raise generic
    now = utcnow()
    if user.locked_until and user.locked_until > now:
        mins = int((user.locked_until - now).total_seconds() // 60) + 1
        _log_login(user, identifier, False, "locked")
        db.session.commit()
        raise AuthError(f"Account temporarily locked. Try again in about {mins} minute(s).")
    if not user.check_password(password or ""):
        user.failed_logins += 1
        if user.failed_logins >= cfg["MAX_FAILED_LOGINS"]:
            user.locked_until = now + timedelta(minutes=cfg["LOCKOUT_MINUTES"])
            user.failed_logins = 0
            notify(user.id, "security", "Account temporarily locked",
                   "Too many failed sign-in attempts.", force=True)
        _log_login(user, identifier, False, "bad_password")
        db.session.commit()
        raise generic
    if user.account_status != "active":
        _log_login(user, identifier, False, "suspended")
        db.session.commit()
        raise AuthError("This account is not active. Contact support.")
    user.failed_logins, user.locked_until = 0, None
    return user


def start_session(user, remember=False):
    """Create the server-side session record and sign the user in."""
    now = utcnow()
    flask_session.clear()                       # prevent session fixation
    user.previous_login_at, user.last_login_at = user.last_login_at, now
    us = UserSession(user_id=user.id, token=secrets.token_hex(32), login_time=now, last_activity=now,
                     ip_masked=mask_ip(request.remote_addr),
                     device=device_label(request.headers.get("User-Agent")))
    db.session.add(us)
    _log_login(user, user.username, True, "ok")
    notify(user.id, "login", "New sign-in",
           f"Signed in from {us.device} ({us.ip_masked}).")
    db.session.commit()
    login_user(user, remember=False)
    flask_session["sid"] = us.token
    flask_session.permanent = True
    return us


def current_user_session():
    token = flask_session.get("sid")
    if not token:
        return None
    return UserSession.query.filter_by(token=token, session_status="active").first()


def end_session(status="ended"):
    us = current_user_session()
    if us:
        us.session_status, us.logout_time = status, utcnow()
        db.session.commit()
    logout_user()
    flask_session.clear()
