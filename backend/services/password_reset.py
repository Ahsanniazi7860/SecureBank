"""Demonstration password recovery. No email is sent: the code is shown on screen in demo mode."""
import hashlib
import hmac
import secrets
from datetime import timedelta

from flask import current_app

from ..extensions import db
from ..models import LoginHistory, PasswordReset, User, UserSession
from ..utils.helpers import utcnow
from .authentication import AuthError, validate_password
from .notifications import notify

CODE_TTL = timedelta(minutes=10)
MAX_ATTEMPTS = 5
BAD_CODE = "That code is invalid or has expired. Request a new one."


def _hash(user_id: int, code: str) -> str:
    key = current_app.config["SECRET_KEY"].encode()
    return hmac.new(key, f"reset:{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


def _find_user(email: str):
    return User.query.filter(db.func.lower(User.email) == (email or "").strip().lower()).first()


def request_reset(email: str) -> str:
    """Always return a code so the screen looks the same whether or not the account exists."""
    code = f"{secrets.randbelow(10**6):06d}"
    user = _find_user(email)
    if user and user.account_status == "active":
        now = utcnow()
        PasswordReset.query.filter_by(user_id=user.id, used_at=None).update({"used_at": now})
        db.session.add(PasswordReset(user_id=user.id, code_hash=_hash(user.id, code), expires_at=now + CODE_TTL))
        db.session.commit()
    return code


def reset_password(email: str, code: str, new_password: str) -> None:
    validate_password(new_password)
    user = _find_user(email)
    rec = None
    if user:
        rec = (PasswordReset.query.filter_by(user_id=user.id, used_at=None)
               .order_by(PasswordReset.id.desc()).with_for_update().first())
    now = utcnow()
    if not rec or rec.expires_at < now or rec.attempts >= MAX_ATTEMPTS:
        raise AuthError(BAD_CODE)
    rec.attempts += 1
    if not hmac.compare_digest(rec.code_hash, _hash(user.id, (code or "").strip())):
        db.session.commit()
        raise AuthError(BAD_CODE)
    rec.used_at = now
    user.set_password(new_password)
    user.failed_logins, user.locked_until = 0, None
    UserSession.query.filter_by(user_id=user.id, session_status="active").update(
        {"session_status": "terminated", "logout_time": now})
    db.session.add(LoginHistory(user_id=user.id, username_attempted=user.username, success=True,
                                reason="password_reset"))
    notify(user.id, "security", "Password reset", "Your password was reset. All sessions were signed out.", force=True)
    db.session.commit()
