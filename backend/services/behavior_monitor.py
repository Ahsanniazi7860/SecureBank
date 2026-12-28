"""Receives validated behavioural batches, scores them and updates the session's risk state."""
import json
import math
from datetime import timedelta

from flask import current_app

from ..extensions import db
from ..ml.feature_extraction import complete_features, validate_batch
from ..ml.predict import get_detector
from ..models import BehavioralRecord, SecurityEvent, UserSession
from ..utils.helpers import utcnow
from .notifications import notify
from .risk_engine import RiskEngine

ORDER = {"low": 0, "medium": 1, "high": 2}
MIN_BASELINE_RECORDS = 12


def get_engine():
    c = current_app.config
    return RiskEngine(c["RISK_MEDIUM_THRESHOLD"], c["RISK_HIGH_THRESHOLD"], c["RISK_EMA_ALPHA"])


def user_baseline(user_id):
    """Mean/std of the user's past LOW-risk observations (log scale for timing features)."""
    rows = (BehavioralRecord.query.join(UserSession)
            .filter(UserSession.user_id == user_id, BehavioralRecord.scored.is_(True),
                    BehavioralRecord.risk_category == "low")
            .order_by(BehavioralRecord.id.desc()).limit(300).all())
    if len(rows) < MIN_BASELINE_RECORDS:
        return {}
    from .risk_engine import LOG_TIMED
    baseline = {}
    for name, col in [("avg_typing_interval", "average_typing_interval"), ("typing_variation", "typing_variation"),
                      ("typing_speed", "typing_speed"), ("avg_click_interval", "average_click_interval"),
                      ("click_variation", "click_variation"), ("navigation_frequency", "navigation_frequency"),
                      ("avg_page_time", "avg_page_time"), ("idle_ratio", "idle_time"),
                      ("interaction_frequency", "interaction_frequency")]:
        vals = [getattr(r, col) for r in rows if getattr(r, col) is not None]
        if name.startswith(("avg_typing", "typing_")):
            vals = [getattr(r, col) for r in rows if (r.key_count or 0) >= 5 and getattr(r, col) is not None]
        if name in ("avg_click_interval", "click_variation"):
            vals = [getattr(r, col) for r in rows if (r.click_count or 0) >= 3 and getattr(r, col) is not None]
        if len(vals) < MIN_BASELINE_RECORDS:
            continue
        if name in LOG_TIMED:
            vals = [math.log1p(v) for v in vals]
        mean = sum(vals) / len(vals)
        std = (sum((v - mean) ** 2 for v in vals) / len(vals)) ** 0.5
        baseline[name] = (math.expm1(mean) if name in LOG_TIMED else mean, std)
    return baseline


def process_batch(sess, payload, source="browser"):
    """Validate -> score -> update session -> log. Returns a JSON-safe dict.

    Raises FeatureError for malformed payloads (the route turns it into HTTP 400).
    """
    cfg = current_app.config
    clean = validate_batch(payload)
    # Re-read the session row under a lock. Two requests for the same session (two tabs, or a
    # periodic batch racing a page-unload flush) must not overwrite each other's risk state.
    sess = (db.session.query(UserSession).filter_by(id=sess.id)
            .with_for_update().populate_existing().one())
    feats, observed = complete_features(clean)
    events = clean["key_count"] + clean["click_count"]
    engine = get_engine()

    rec = BehavioralRecord(
        session_id=sess.id, average_typing_interval=feats["avg_typing_interval"],
        typing_variation=feats["typing_variation"], typing_speed=feats["typing_speed"],
        average_click_interval=feats["avg_click_interval"], click_variation=feats["click_variation"],
        navigation_frequency=feats["navigation_frequency"], avg_page_time=feats["avg_page_time"],
        idle_time=feats["idle_ratio"], interaction_frequency=feats["interaction_frequency"],
        key_count=clean["key_count"], click_count=clean["click_count"],
        window_seconds=clean["window_seconds"], scored=False, risk_category=sess.risk_level)
    db.session.add(rec)

    if events < cfg["MIN_EVENTS_FOR_SCORING"] and source != "simulator":
        db.session.commit()
        return _state(sess, scored=False, note="Not enough activity in this window to assess.")

    detector = get_detector(cfg["MODEL_PATH"])
    pred = detector.predict(feats)
    baseline = user_baseline(sess.user_id)
    dev_risk, dev_details = engine.deviation_risk(feats, baseline, observed)
    bonus, rule_reasons = engine.rule_flags(feats, clean)
    instant = engine.combine(pred["ml_risk"], dev_risk, bonus)

    prev_score = sess.risk_score or 0.0
    new_score = engine.smooth(prev_score, instant)
    new_cat = engine.categorize(new_score)

    in_grace = bool(sess.verified_at and utcnow() - sess.verified_at < timedelta(seconds=cfg["VERIFIED_GRACE_SECONDS"]))
    # Invariant: the category can never be lower than what the verification flags imply.
    floor = "high" if sess.restricted else "medium" if sess.verification_required else "low"
    old_cat = max(sess.risk_level, floor, key=ORDER.get)
    # Verification-required states are sticky until the user verifies (no silent downgrade).
    effective_cat = old_cat if (sess.verification_required and ORDER[new_cat] < ORDER[old_cat]) else new_cat
    if in_grace and ORDER[effective_cat] > ORDER[old_cat] and effective_cat != "high":
        effective_cat = old_cat    # recently verified: do not immediately re-challenge for "medium"

    rec.scored, rec.ml_raw_score, rec.ml_risk = True, pred["raw_score"], pred["ml_risk"]
    rec.deviation_risk, rec.risk_score, rec.risk_category = dev_risk, new_score, effective_cat

    sess.risk_score = new_score
    escalated = ORDER[effective_cat] > ORDER[old_cat]
    decision = engine.decide(effective_cat)
    sess.risk_level = effective_cat
    if decision["verification_required"]:
        sess.verification_required = True
    sess.restricted = effective_cat == "high" or (sess.restricted and sess.verification_required)

    explanation = None
    if escalated:
        explanation = detector.predict(feats, explain=True).get("explanation", {})
        explanation["baseline_deviation"] = dev_details
        explanation["rules"] = rule_reasons
        reason = ("Behaviour differed from the model's normal range"
                  + ("; " + ", ".join(rule_reasons) if rule_reasons else "") + ".")
        db.session.add(SecurityEvent(
            session_id=sess.id, user_id=sess.user_id, event_type="risk_escalation",
            risk_score=round(new_score, 1), risk_category=effective_cat,
            anomaly_status=decision["anomaly_status"], applied_response=decision["response"],
            details=reason + (" (simulated input)" if source == "simulator" else ""),
            explanation=json.dumps(explanation)))
        notify(sess.user_id, "security",
               "Security alert" if effective_cat == "high" else "Verification requested",
               decision["message"], force=True)
    db.session.commit()
    return _state(sess, scored=True, decision=decision, explanation=explanation,
                  ml_risk=pred["ml_risk"], dev_risk=dev_risk)


def _state(sess, scored, note=None, decision=None, explanation=None, ml_risk=None, dev_risk=None):
    engine = get_engine()
    decision = decision or engine.decide(sess.risk_level)
    out = {
        "scored": scored, "note": note,
        "risk_score": round(sess.risk_score or 0, 1), "risk_category": sess.risk_level,
        "action": decision["response"], "label": decision["label"], "message": decision["message"],
        "verification_required": bool(sess.verification_required), "restricted": bool(sess.restricted),
    }
    if ml_risk is not None:
        out["ml_risk"] = round(ml_risk, 1)
    if dev_risk is not None:
        out["deviation_risk"] = round(dev_risk, 1)
    if explanation:
        out["explanation"] = explanation
    return out


def session_state(sess):
    return _state(sess, scored=False)
