"""Behaviour-monitoring consent, data-deletion requests and password-reset challenges."""
from ..extensions import db
from ..utils.helpers import utcnow


class BehaviorConsent(db.Model):
    """One row per decision. The newest row for a user is the current state."""
    __tablename__ = "behavior_consents"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    version = db.Column(db.String(10), nullable=False)
    granted = db.Column(db.Boolean, nullable=False)
    decided_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    revoked_at = db.Column(db.DateTime)


class BehaviorDeletionRequest(db.Model):
    __tablename__ = "behavior_deletion_requests"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    requested_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    records_deleted = db.Column(db.Integer, nullable=False, default=0)


class PasswordReset(db.Model):
    __tablename__ = "password_resets"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    code_hash = db.Column(db.String(64), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    used_at = db.Column(db.DateTime)
