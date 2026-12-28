"""Behavioural monitoring API, risk status and step-up verification."""
import numpy as np
from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from ..extensions import db, limiter
from ..ml.feature_extraction import FeatureError
from ..ml.synthetic_data import sample_for_simulator
from ..models import SecurityEvent
from ..services import behavior_monitor, consent_service, verification
from ..services.authentication import current_user_session
from ..utils.decorators import user_only
from ..utils.helpers import utcnow

bp = Blueprint("security", __name__)


def _sess_or_401():
    s = current_user_session()
    if s is None:
        abort(401)
    return s


def _no_consent():
    return jsonify(ok=False, code="consent_required",
                   error="Session protection is off. Turn it on in the Security centre."), 403


@bp.post("/security/consent")
@limiter.limit("20 per hour")
@user_only
def consent_update():
    action = request.form.get("action")
    if action == "grant":
        consent_service.record_decision(current_user.id, True)
        flash("Session protection is on.", "success")
    elif action == "revoke":
        consent_service.revoke(current_user.id)
        flash("Session protection is off. No more behaviour data is collected.", "success")
    elif action == "delete":
        n = consent_service.delete_behavior_data(current_user.id)
        flash(f"Deleted {n} behaviour records.", "success")
    else:
        abort(400)
    return redirect(url_for("security.security_center"))


@bp.route("/security")
@user_only
def security_center():
    sess = _sess_or_401()
    events = (SecurityEvent.query.filter_by(user_id=current_user.id)
              .order_by(SecurityEvent.event_timestamp.desc()).limit(15).all())
    return render_template("user/security.html", sess=sess, events=events,
                           consent=consent_service.current_consent(current_user.id),
                           retention_days=current_app.config["BEHAVIOR_RETENTION_DAYS"],
                           thresholds=(current_app.config["RISK_MEDIUM_THRESHOLD"], current_app.config["RISK_HIGH_THRESHOLD"]),
                           simulator=current_app.config["DEBUG"] or current_app.config["TESTING"])


@bp.route("/security/verify")
@user_only
def verify_page():
    sess = _sess_or_401()
    nxt = request.args.get("next", "")
    nxt = nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("banking.dashboard")
    return render_template("user/verify.html", sess=sess, next_url=nxt)


@bp.post("/api/behavior")
@limiter.limit(lambda: current_app.config["API_RATE_LIMIT"])
@user_only
def behavior():
    """Receive one aggregated feature batch (no raw keystrokes, no text)."""
    sess = _sess_or_401()
    if not consent_service.has_consent(current_user.id):
        return _no_consent()
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify(ok=False, error="JSON body required."), 400
    try:
        result = behavior_monitor.process_batch(sess, payload)
    except FeatureError as e:
        return jsonify(ok=False, error=f"Invalid behavioural batch: {e}"), 400
    if payload.get("key_count", 0) + payload.get("click_count", 0) > 0:
        sess.last_activity = utcnow()       # real interaction counts as activity
        db.session.commit()
    return jsonify(ok=True, **result)


@bp.get("/api/security/status")
@limiter.limit("60 per minute")
@user_only
def status():
    return jsonify(ok=True, **behavior_monitor.session_state(_sess_or_401()))


@bp.post("/api/security/challenge")
@limiter.limit("6 per minute")
@user_only
def challenge():
    sess = _sess_or_401()
    purpose = f"{sess.risk_level}_risk" if sess.verification_required else "step_up"
    out = verification.create_challenge(sess, purpose)
    return jsonify(ok=True, **out)


@bp.post("/api/security/verify")
@limiter.limit("10 per minute")
@user_only
def verify():
    sess = _sess_or_401()
    data = request.get_json(silent=True) or {}
    ok, msg, status_code = verification.check_challenge(sess, str(data.get("code", "")))
    state = behavior_monitor.session_state(sess)
    state["message"] = msg          # the verification result replaces the generic risk message
    return jsonify(ok=ok, **state), status_code


@bp.post("/api/security/simulate")
@limiter.limit("20 per minute")
@user_only
def simulate():
    """DEMO TOOL: feed synthetic behaviour through the REAL scoring pipeline.

    Only available in development/testing so a presenter can show each risk level on demand.
    """
    if not (current_app.config["DEBUG"] or current_app.config["TESTING"]):
        abort(404)
    sess = _sess_or_401()
    if not consent_service.has_consent(current_user.id):
        return _no_consent()
    data = request.get_json(silent=True) or {}
    kind = data.get("kind", "normal")
    if kind not in ("normal", "moderate", "severe"):
        return jsonify(ok=False, error="kind must be normal, moderate or severe"), 400
    batches = max(1, min(int(data.get("batches", 3)), 6))
    rng = np.random.default_rng()
    result = None
    for _ in range(batches):
        f = sample_for_simulator(kind, rng)
        payload = {**f, "key_count": 60, "click_count": 15, "window_seconds": 15}
        payload["typing_speed"] = min(payload["typing_speed"], 40)
        result = behavior_monitor.process_batch(sess, payload, source="simulator")
    return jsonify(ok=True, simulated=True, kind=kind, **result)
