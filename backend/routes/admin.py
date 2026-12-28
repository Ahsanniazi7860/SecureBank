"""Admin security console. Every route requires role=admin (server-side)."""
import json
import os
from datetime import timedelta

from flask import Blueprint, abort, current_app, jsonify, render_template, request
from flask_login import current_user
from sqlalchemy import func

from ..extensions import db, limiter
from ..models import (AdminActivityLog, BehavioralRecord, LoginHistory, SecurityEvent, Transaction, User,
                      UserSession, VerificationRecord)
from ..ml.predict import get_detector
from ..utils.decorators import admin_required
from ..utils.helpers import fmt_dt, mask_email, utcnow

bp = Blueprint("admin", __name__, url_prefix="/admin")

PAGES = {"users": "Users", "sessions": "Active sessions", "alerts": "Security alerts", "risk": "Risk history",
         "behavior": "Behavioural records", "verifications": "Verification records",
         "transactions": "Transactions", "logs": "System activity"}


def _log(action, target=""):
    db.session.add(AdminActivityLog(admin_id=current_user.id, action=action[:255], target=target[:120]))


@bp.route("/")
@admin_required
def dashboard():
    return render_template("admin/dashboard.html")


@bp.route("/model")
@admin_required
def model_page():
    path = current_app.config["METRICS_PATH"]
    metrics = json.load(open(path)) if os.path.exists(path) else None
    info = get_detector(current_app.config["MODEL_PATH"]).info
    return render_template("admin/model.html", metrics=metrics, info=info,
                           thresholds=(current_app.config["RISK_MEDIUM_THRESHOLD"], current_app.config["RISK_HIGH_THRESHOLD"]))


@bp.route("/<page>")
@admin_required
def table_page(page):
    if page not in PAGES:
        abort(404)
    return render_template("admin/table.html", page=page, title=PAGES[page])


# ------------------------------------------------------------------ JSON for dashboard
@bp.get("/api/overview")
@limiter.limit("60 per minute")
@admin_required
def api_overview():
    now = utcnow()
    idle = timedelta(minutes=current_app.config["SESSION_IDLE_TIMEOUT_MIN"])
    active = UserSession.query.filter(UserSession.session_status == "active", UserSession.last_activity >= now - idle)
    ev = lambda cat: SecurityEvent.query.filter_by(risk_category=cat, event_type="risk_escalation").count()
    cards = {
        "users": User.query.filter_by(role="user").count(),
        "active_sessions": active.count(),
        "events": SecurityEvent.query.count(),
        "high": ev("high"), "medium": ev("medium"),
        "low_sessions": active.filter(UserSession.risk_level == "low").count(),
    }
    dist = dict(db.session.query(BehavioralRecord.risk_category, func.count()).filter(BehavioralRecord.scored.is_(True))
                .group_by(BehavioralRecord.risk_category).all())
    days = [(now - timedelta(days=i)).date() for i in range(13, -1, -1)]
    start = now - timedelta(days=14)

    def per_day(model, col, extra=None, *filters):
        q = db.session.query(func.date(col), *( [extra] if extra is not None else []), func.count()).filter(col >= start, *filters)
        q = q.group_by(func.date(col), *([extra] if extra is not None else []))
        return q.all()

    timeline = {c: {d.isoformat(): 0 for d in days} for c in ("low", "medium", "high")}
    for d, cat, n in per_day(SecurityEvent, SecurityEvent.event_timestamp, SecurityEvent.risk_category):
        if str(d) in timeline[cat]:
            timeline[cat][str(d)] = n
    normal_vs = {"normal": {d.isoformat(): 0 for d in days}, "anomalous": {d.isoformat(): 0 for d in days}}
    for d, cat, n in per_day(BehavioralRecord, BehavioralRecord.recorded_at, BehavioralRecord.risk_category,
                             BehavioralRecord.scored.is_(True)):
        normal_vs["normal" if cat == "low" else "anomalous"][str(d)] = normal_vs["normal" if cat == "low" else "anomalous"].get(str(d), 0) + n
    sess_day = {d.isoformat(): 0 for d in days}
    for d, n in per_day(UserSession, UserSession.login_time):
        sess_day[str(d)] = n
    path = current_app.config["METRICS_PATH"]
    m = json.load(open(path)) if os.path.exists(path) else {}
    model_chart = {k: m.get(k) for k in ("accuracy", "precision", "recall", "f1_score", "roc_auc")}
    model_chart["specificity"] = round(1 - m["false_positive_rate"], 4) if "false_positive_rate" in m else None
    return jsonify(ok=True, cards=cards, distribution={c: dist.get(c, 0) for c in ("low", "medium", "high")},
                   labels=[d.strftime("%d %b") for d in days], timeline=[list(timeline[c].values()) for c in ("low", "medium", "high")],
                   normal_vs=[list(normal_vs["normal"].values()), list(normal_vs["anomalous"].values())],
                   sessions=list(sess_day.values()), model=model_chart,
                   recent=[{"id": e.id, "user": e.user.username if e.user else "-", "score": e.risk_score,
                            "category": e.risk_category, "type": e.event_type, "time": fmt_dt(e.event_timestamp)}
                           for e in SecurityEvent.query.order_by(SecurityEvent.id.desc()).limit(6)])


# ------------------------------------------------------------------ JSON tables
def _rows(page):
    lim = 1500
    if page == "users":
        qs = db.session.query(User).order_by(User.id.desc()).limit(lim)
        return [{"id": u.id, "username": u.username, "email": mask_email(u.email), "role": u.role,
                 "status": u.account_status, "last_login": fmt_dt(u.last_login_at),
                 "created": fmt_dt(u.created_at)} for u in qs]
    if page == "sessions":
        qs = UserSession.query.filter_by(session_status="active").order_by(UserSession.last_activity.desc()).limit(lim)
        return [{"id": s.id, "user": s.user.username, "device": s.device, "ip": s.ip_masked,
                 "login": fmt_dt(s.login_time), "last": fmt_dt(s.last_activity),
                 "risk_score": round(s.risk_score or 0, 1), "risk": s.risk_level,
                 "restricted": s.restricted, "verification": s.verification_required} for s in qs]
    if page in ("alerts", "risk"):
        q = SecurityEvent.query
        if page == "alerts":
            q = q.filter(SecurityEvent.risk_category != "low")
        else:
            q = q.filter(SecurityEvent.event_type.in_(["risk_escalation", "verification_success"]))
        return [{"id": e.id, "user": e.user.username if e.user else "-", "session": e.session_id,
                 "score": round(e.risk_score, 1), "category": e.risk_category, "type": e.event_type,
                 "response": e.applied_response, "status": e.anomaly_status, "ack": e.acknowledged,
                 "time": fmt_dt(e.event_timestamp)} for e in q.order_by(SecurityEvent.id.desc()).limit(lim)]
    if page == "behavior":
        qs = (db.session.query(BehavioralRecord, User.username).join(UserSession, UserSession.id == BehavioralRecord.session_id)
              .join(User, User.id == UserSession.user_id).order_by(BehavioralRecord.id.desc()).limit(lim))
        return [{"id": r.id, "user": u, "session": r.session_id, "typing": round(r.average_typing_interval or 0, 0),
                 "variation": round(r.typing_variation or 0, 0), "click": round(r.average_click_interval or 0, 0),
                 "nav": round(r.navigation_frequency or 0, 1), "idle": round((r.idle_time or 0) * 100, 0),
                 "freq": round(r.interaction_frequency or 0, 0), "score": round(r.risk_score, 1) if r.risk_score is not None else None,
                 "category": r.risk_category, "scored": r.scored, "time": fmt_dt(r.recorded_at)} for r, u in qs]
    if page == "verifications":
        qs = VerificationRecord.query.order_by(VerificationRecord.id.desc()).limit(lim)
        return [{"id": v.id, "user": v.user.username if v.user else "-", "session": v.session_id,
                 "status": v.verification_status, "method": v.verification_method, "purpose": v.purpose,
                 "attempts": v.attempts, "time": fmt_dt(v.timestamp)} for v in qs]
    if page == "transactions":
        qs = (db.session.query(Transaction, User.username).join(User, User.id == Transaction.user_id)
              .order_by(Transaction.id.desc()).limit(lim))
        return [{"id": t.id, "ref": t.reference, "user": u, "type": t.transaction_type, "direction": t.direction,
                 "amount": float(t.amount), "status": t.transaction_status, "risk": t.risk_category or "-",
                 "time": fmt_dt(t.created_at)} for t, u in qs]
    if page == "logs":
        a = [{"id": f"A{l.id}", "source": "Admin action", "actor": l.admin.username if l.admin else "-",
              "detail": f"{l.action} {l.target or ''}".strip(), "time": fmt_dt(l.timestamp), "_t": l.timestamp}
             for l in AdminActivityLog.query.order_by(AdminActivityLog.id.desc()).limit(500)]
        b = [{"id": f"L{l.id}", "source": "Sign-in " + ("success" if l.success else "failure"),
              "actor": l.username_attempted, "detail": f"{l.reason} - {l.device or ''} ({l.ip_masked})",
              "time": fmt_dt(l.created_at), "_t": l.created_at}
             for l in LoginHistory.query.order_by(LoginHistory.id.desc()).limit(500)]
        merged = sorted(a + b, key=lambda r: r["_t"], reverse=True)[:lim]
        for r in merged:
            r.pop("_t")
        return merged
    abort(404)


@bp.get("/api/table/<page>")
@limiter.limit("60 per minute")
@admin_required
def api_table(page):
    return jsonify(ok=True, data=_rows(page))


@bp.get("/api/events/<int:eid>")
@admin_required
def api_event(eid):
    e = db.session.get(SecurityEvent, eid) or abort(404)
    return jsonify(ok=True, event={
        "id": e.id, "user": e.user.username if e.user else "-", "session": e.session_id, "type": e.event_type,
        "score": round(e.risk_score, 1), "category": e.risk_category, "status": e.anomaly_status,
        "response": e.applied_response, "details": e.details, "time": fmt_dt(e.event_timestamp),
        "acknowledged": e.acknowledged, "explanation": json.loads(e.explanation) if e.explanation else None})


# ------------------------------------------------------------------ admin actions (audited)
@bp.post("/api/users/<int:uid>/status")
@limiter.limit("30 per minute")
@admin_required
def api_user_status(uid):
    u = db.session.get(User, uid) or abort(404)
    status = (request.get_json(silent=True) or {}).get("status")
    if status not in ("active", "suspended"):
        return jsonify(ok=False, error="Invalid status."), 400
    if u.id == current_user.id:
        return jsonify(ok=False, error="You cannot change your own status."), 400
    u.account_status, u.failed_logins, u.locked_until = status, 0, None
    if status == "suspended":
        for s in UserSession.query.filter_by(user_id=u.id, session_status="active"):
            s.session_status, s.logout_time = "terminated", utcnow()
    _log(f"Set account status to {status}", f"user:{u.username}")
    db.session.commit()
    return jsonify(ok=True)


@bp.post("/api/sessions/<int:sid>/terminate")
@limiter.limit("30 per minute")
@admin_required
def api_session_terminate(sid):
    s = db.session.get(UserSession, sid) or abort(404)
    s.session_status, s.logout_time = "terminated", utcnow()
    _log("Terminated session", f"session:{s.id} user:{s.user.username}")
    db.session.commit()
    return jsonify(ok=True)


@bp.post("/api/events/<int:eid>/ack")
@admin_required
def api_event_ack(eid):
    e = db.session.get(SecurityEvent, eid) or abort(404)
    e.acknowledged = True
    _log("Acknowledged security alert", f"event:{e.id}")
    db.session.commit()
    return jsonify(ok=True)
