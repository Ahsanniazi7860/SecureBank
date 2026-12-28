"""Server-side consent for behavioural monitoring, plus data deletion and retention."""
from datetime import timedelta

from flask import current_app

from ..extensions import db
from ..models import BehaviorConsent, BehaviorDeletionRequest, BehavioralRecord, SecurityEvent, UserSession
from ..utils.helpers import utcnow


def current_consent(user_id: int):
    return (BehaviorConsent.query.filter_by(user_id=user_id)
            .order_by(BehaviorConsent.id.desc()).first())


def has_consent(user_id: int) -> bool:
    c = current_consent(user_id)
    return bool(c and c.granted and c.revoked_at is None
                and c.version == current_app.config["CONSENT_VERSION"])


def record_decision(user_id: int, granted: bool) -> None:
    db.session.add(BehaviorConsent(user_id=user_id, granted=granted,
                                   version=current_app.config["CONSENT_VERSION"]))
    db.session.commit()


def revoke(user_id: int) -> None:
    """Stop monitoring. Existing risk flags on a session are deliberately NOT cleared."""
    c = current_consent(user_id)
    if c and c.granted and c.revoked_at is None:
        c.revoked_at = utcnow()
        db.session.commit()


def delete_behavior_data(user_id: int) -> int:
    """Delete this user's behavioural records and the feature values copied into alerts."""
    session_ids = db.session.query(UserSession.id).filter(UserSession.user_id == user_id)
    deleted = (BehavioralRecord.query.filter(BehavioralRecord.session_id.in_(session_ids))
               .delete(synchronize_session=False))
    SecurityEvent.query.filter_by(user_id=user_id).update({"explanation": None})
    db.session.add(BehaviorDeletionRequest(user_id=user_id, records_deleted=deleted))
    db.session.commit()
    return deleted


def purge_expired() -> int:
    """Delete behavioural records older than the retention period."""
    cutoff = utcnow() - timedelta(days=current_app.config["BEHAVIOR_RETENTION_DAYS"])
    deleted = BehavioralRecord.query.filter(BehavioralRecord.recorded_at < cutoff).delete(synchronize_session=False)
    db.session.commit()
    return deleted
