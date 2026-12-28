"""Simulated step-up verification (one-time code). Only a keyed hash of the code is stored."""
from ..extensions import db
from ..utils.helpers import utcnow


class VerificationRecord(db.Model):
    __tablename__ = "verification_records"
    __table_args__ = (
        db.CheckConstraint("verification_status IN ('pending','verified','failed','expired')",
                           name="ck_verif_status"),
    )

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), index=True)
    verification_status = db.Column(db.String(10), nullable=False, default="pending")
    verification_method = db.Column(db.String(30), nullable=False, default="simulated_otp")
    purpose = db.Column(db.String(60))           # e.g. "medium_risk", "high_risk", "email_change"
    code_hash = db.Column(db.String(128))
    attempts = db.Column(db.Integer, nullable=False, default=0)
    expires_at = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)
    timestamp = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    session = db.relationship("UserSession", back_populates="verifications")
    user = db.relationship("User")
