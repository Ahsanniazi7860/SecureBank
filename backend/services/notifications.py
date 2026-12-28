"""In-app notifications. Security alerts always send; others respect user preferences."""
import json

from ..extensions import db
from ..models import Notification, UserProfile

PREF_KEY = {"transaction": "transactions", "receipt": "receipts", "login": "login", "security": "security"}


def notify(user_id, kind, title, message, force=False):
    if not force and kind in PREF_KEY:
        prof = UserProfile.query.filter_by(user_id=user_id).first()
        try:
            prefs = json.loads(prof.notification_prefs) if prof and prof.notification_prefs else {}
        except ValueError:
            prefs = {}
        if prefs.get(PREF_KEY[kind], True) is False:
            return None
    n = Notification(user_id=user_id, kind=kind, title=title[:120], message=message[:400])
    db.session.add(n)
    return n
