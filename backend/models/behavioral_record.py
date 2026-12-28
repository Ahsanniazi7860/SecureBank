"""One row per behavioural feature batch. No raw keystrokes or typed text are ever stored."""
from ..extensions import db
from ..utils.helpers import utcnow


class BehavioralRecord(db.Model):
    __tablename__ = "behavioral_records"
    __table_args__ = (db.Index("ix_behavior_session_time", "session_id", "recorded_at"),)

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False)
    average_typing_interval = db.Column(db.Float)   # ms between key events
    typing_variation = db.Column(db.Float)          # std-dev of intervals, ms
    typing_speed = db.Column(db.Float)              # keys per second
    average_click_interval = db.Column(db.Float)    # ms between clicks
    click_variation = db.Column(db.Float)           # std-dev of click intervals, ms
    navigation_frequency = db.Column(db.Float)      # page changes per minute
    avg_page_time = db.Column(db.Float)             # seconds on page
    idle_time = db.Column(db.Float)                 # share of the window spent idle (0-1)
    interaction_frequency = db.Column(db.Float)     # interaction events per minute
    key_count = db.Column(db.Integer, default=0)
    click_count = db.Column(db.Integer, default=0)
    window_seconds = db.Column(db.Float)
    scored = db.Column(db.Boolean, default=False)   # False if too little activity to score
    ml_raw_score = db.Column(db.Float)              # -decision_function (higher = stranger)
    ml_risk = db.Column(db.Float)                   # 0-100 from the model
    deviation_risk = db.Column(db.Float)            # 0-100 from baseline rules
    risk_score = db.Column(db.Float)                # final smoothed 0-100
    risk_category = db.Column(db.String(8))
    recorded_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    session = db.relationship("UserSession", back_populates="behavioral_records")
