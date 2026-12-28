"""Simulated step-up verification with a one-time code.

The code is shown ONCE in the API response when DEMO_OTP_DISPLAY is on (it stands in for an
SMS). The database only keeps an HMAC of the code; the code is never logged.
"""
import hashlib
import hmac
import secrets
from datetime import timedelta

from flask import current_app

from ..extensions import db
from ..models import SecurityEvent, VerificationRecord
from ..utils.helpers import utcnow
from .notifications import notify


def _hash(record_id, code):
    key = current_app.config["SECRET_KEY"].encode()
    return hmac.new(key, f"{record_id}:{code}".encode(), hashlib.sha256).hexdigest()


def create_challenge(sess, purpose):
    now = utcnow()
    for old in VerificationRecord.query.filter_by(session_id=sess.id, verification_status="pending"):
        old.verification_status = "expired"
    rec = VerificationRecord(session_id=sess.id, user_id=sess.user_id, purpose=purpose,
                             verification_method="simulated_otp", verification_status="pending",
                             expires_at=now + timedelta(seconds=current_app.config["OTP_TTL_SECONDS"]))
    db.session.add(rec)
    db.session.flush()
    code = f"{secrets.randbelow(10**6):06d}"
    rec.code_hash = _hash(rec.id, code)
    db.session.commit()
    out = {"challenge_id": rec.id, "expires_in": current_app.config["OTP_TTL_SECONDS"],
           "channel": "Simulated SMS (demo)"}
    if current_app.config["DEMO_OTP_DISPLAY"]:
        out["demo_code"] = code
    return out


def check_challenge(sess, code):
    """Returns (ok, message, status_code)."""
    now = utcnow()
    rec = (VerificationRecord.query.filter_by(session_id=sess.id, verification_status="pending")
           .order_by(VerificationRecord.id.desc()).first())
    if not rec:
        return False, "No active verification request. Request a new code.", 400
    if rec.expires_at and rec.expires_at < now:
        rec.verification_status = "expired"
        db.session.commit()
        return False, "This code has expired. Request a new one.", 400
    rec.attempts += 1
    code = (code or "").strip()
    if code.isdigit() and len(code) == 6 and hmac.compare_digest(_hash(rec.id, code), rec.code_hash):
        rec.verification_status, rec.completed_at = "verified", now
        prior = sess.risk_level
        sess.verification_required, sess.restricted = False, False
        sess.risk_level, sess.risk_score, sess.verified_at = "low", 10.0, now
        db.session.add(SecurityEvent(
            session_id=sess.id, user_id=sess.user_id, event_type="verification_success",
            risk_score=10.0, risk_category="low", anomaly_status="normal",
            applied_response="access_restored",
            details=f"Step-up verification passed (was {prior} risk). Access restored."))
        notify(sess.user_id, "security", "Verification successful", "Your session access has been restored.", force=True)
        db.session.commit()
        return True, "Verified. Access restored.", 200
    left = current_app.config["OTP_MAX_ATTEMPTS"] - rec.attempts
    if left <= 0:
        rec.verification_status = "failed"
        db.session.add(SecurityEvent(
            session_id=sess.id, user_id=sess.user_id, event_type="verification_failed",
            risk_score=sess.risk_score or 0, risk_category=sess.risk_level if sess.risk_level != "low" else "medium",
            anomaly_status="suspicious", applied_response="code_invalidated",
            details="Too many incorrect verification codes."))
        db.session.commit()
        return False, "Too many incorrect attempts. Request a new code.", 429
    db.session.commit()
    return False, f"Incorrect code. {left} attempt(s) left.", 400
