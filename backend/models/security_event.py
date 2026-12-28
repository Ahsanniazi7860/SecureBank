"""Every security decision (risk changes, verification, lockouts) is recorded here."""
from ..extensions import db
from ..utils.helpers import utcnow


class SecurityEvent(db.Model):
    __tablename__ = "security_events"
    __table_args__ = (
        db.CheckConstraint("risk_category IN ('low','medium','high')", name="ck_events_category"),
    )

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), index=True)
    event_type = db.Column(db.String(40), nullable=False, default="risk_assessment")
    risk_score = db.Column(db.Float, nullable=False, default=0)
    risk_category = db.Column(db.String(8), nullable=False, default="low", index=True)
    anomaly_status = db.Column(db.String(12), nullable=False, default="normal")
    applied_response = db.Column(db.String(60), nullable=False, default="allow")
    details = db.Column(db.Text)          # short human-readable reason
    explanation = db.Column(db.Text)      # JSON: top contributing features (SHAP / z-score)
    acknowledged = db.Column(db.Boolean, nullable=False, default=False)
    event_timestamp = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    session = db.relationship("UserSession", back_populates="security_events")
    user = db.relationship("User")
