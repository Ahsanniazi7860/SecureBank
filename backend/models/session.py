"""Server-side login sessions that carry the live behavioural risk state."""
from ..extensions import db
from ..utils.helpers import utcnow


class UserSession(db.Model):
    __tablename__ = "sessions"
    __table_args__ = (
        db.CheckConstraint("session_status IN ('active','ended','expired','terminated')", name="ck_sessions_status"),
        db.CheckConstraint("risk_level IN ('low','medium','high')", name="ck_sessions_risk"),
        db.Index("ix_sessions_user_status", "user_id", "session_status"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token = db.Column(db.String(64), unique=True, nullable=False)   # random id stored in the cookie session
    login_time = db.Column(db.DateTime, nullable=False, default=utcnow)
    last_activity = db.Column(db.DateTime, nullable=False, default=utcnow)
    logout_time = db.Column(db.DateTime)
    session_status = db.Column(db.String(12), nullable=False, default="active")
    risk_level = db.Column(db.String(8), nullable=False, default="low")
    risk_score = db.Column(db.Float, nullable=False, default=0.0)         # smoothed 0-100 score
    verification_required = db.Column(db.Boolean, nullable=False, default=False)
    restricted = db.Column(db.Boolean, nullable=False, default=False)     # high-risk lock
    verified_at = db.Column(db.DateTime)                                  # last successful step-up
    ip_masked = db.Column(db.String(45))
    device = db.Column(db.String(80))

    user = db.relationship("User", back_populates="sessions")
    behavioral_records = db.relationship("BehavioralRecord", back_populates="session",
                                         cascade="all, delete-orphan")
    security_events = db.relationship("SecurityEvent", back_populates="session",
                                      cascade="all, delete-orphan")
    verifications = db.relationship("VerificationRecord", back_populates="session",
                                    cascade="all, delete-orphan")

    @property
    def is_active_session(self):
        return self.session_status == "active"
