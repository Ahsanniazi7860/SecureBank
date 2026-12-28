"""Customer routes: profile & settings."""
import json
from datetime import timedelta
from flask import current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func
from werkzeug.security import generate_password_hash
from ...extensions import db, limiter
from ...models import LoginHistory, UserSession
from ...services.authentication import AuthError, current_user_session, validate_password
from ...services.notifications import notify
from ...utils.decorators import security_clearance, user_only
from ...utils.helpers import utcnow
from .common import bp


@bp.route("/profile")
@user_only
def profile():
    sessions = (UserSession.query.filter_by(user_id=current_user.id, session_status="active")
                .order_by(UserSession.login_time.desc()).all())
    history = LoginHistory.query.filter_by(user_id=current_user.id).order_by(LoginHistory.created_at.desc()).limit(15).all()
    prefs = json.loads(current_user.profile.notification_prefs or "{}")
    return render_template("user/profile.html", sessions=sessions, history=history, prefs=prefs,
                           current_token=current_user_session().token, pending=current_user.profile.pending_email)


@bp.post("/profile/update")
@user_only
def profile_update():
    import re
    name, phone, city = (request.form.get(k, "").strip() for k in ("full_name", "phone", "city"))
    if not 2 <= len(name) <= 80 or not re.match(r"^03\d{2}[ -]?\d{7}$", phone) or len(city) > 60:
        flash("Check your name and mobile number (e.g. 0300 1234567).", "danger")
        return redirect(url_for("banking.profile") + "#tab-profile")
    p = current_user.profile
    p.full_name, p.phone, p.city = name, phone, city or None
    db.session.commit()
    flash("Profile updated.", "success")
    return redirect(url_for("banking.profile") + "#tab-profile")


@bp.post("/profile/password")
@limiter.limit("5 per hour")
@security_clearance
def profile_password():
    cur, new, conf = (request.form.get(k, "") for k in ("current", "new", "confirm"))
    try:
        if not current_user.check_password(cur):
            raise AuthError("Current password is incorrect.")
        if new != conf:
            raise AuthError("New passwords do not match.")
        validate_password(new)
        if current_user.check_password(new):
            raise AuthError("Choose a password different from the current one.")
    except AuthError as e:
        flash(str(e), "danger")
        return redirect(url_for("banking.profile") + "#tab-security")
    current_user.set_password(new)
    keep = current_user_session().token
    for s in UserSession.query.filter(UserSession.user_id == current_user.id, UserSession.session_status == "active",
                                      UserSession.token != keep):
        s.session_status, s.logout_time = "terminated", utcnow()
    notify(current_user.id, "security", "Password changed", "Your password was changed.", force=True)
    db.session.commit()
    flash("Password changed.", "success")
    return redirect(url_for("banking.profile") + "#tab-security")


@bp.post("/profile/pin")
@limiter.limit("5 per hour")
@security_clearance
def profile_pin():
    import re
    cur, new = request.form.get("current_password", ""), request.form.get("new_pin", "")
    if not current_user.check_password(cur) or not re.match(r"^\d{4}$", new):
        flash("Enter your password and a new 4-digit demo PIN.", "danger")
    else:
        current_user.profile.pin_hash = generate_password_hash(new)
        notify(current_user.id, "security", "Transaction PIN changed", "Your demo PIN was updated.", force=True)
        db.session.commit()
        flash("Demo transaction PIN updated.", "success")
    return redirect(url_for("banking.profile") + "#tab-security")


@bp.post("/profile/email/request")
@limiter.limit("5 per hour")
@security_clearance
def profile_email_request():
    import secrets
    from email_validator import EmailNotValidError, validate_email
    from ..models import User
    from ..services.verification import _hash
    try:
        new = validate_email(request.form.get("email", ""), check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        flash("Enter a valid email address.", "danger")
        return redirect(url_for("banking.profile") + "#tab-profile")
    if User.query.filter(func.lower(User.email) == new).first():
        flash("That email is already in use.", "danger")
        return redirect(url_for("banking.profile") + "#tab-profile")
    code = f"{secrets.randbelow(10**6):06d}"
    p = current_user.profile
    p.pending_email, p.pending_email_expires = new, utcnow() + timedelta(minutes=10)
    p.pending_email_code_hash = _hash(f"email{current_user.id}", code)
    db.session.commit()
    msg = "Verification code sent to the new address (simulated)."
    if current_app.config["DEMO_OTP_DISPLAY"]:
        msg += f" Demo code: {code}"
    flash(msg, "info")
    return redirect(url_for("banking.profile") + "#tab-profile")


@bp.post("/profile/email/confirm")
@limiter.limit("10 per hour")
@security_clearance
def profile_email_confirm():
    import hmac
    from ..services.verification import _hash
    p = current_user.profile
    code = request.form.get("code", "").strip()
    if not p.pending_email or not p.pending_email_expires or p.pending_email_expires < utcnow():
        flash("No pending email change, or the code expired.", "danger")
    elif not hmac.compare_digest(_hash(f"email{current_user.id}", code), p.pending_email_code_hash or ""):
        flash("Incorrect code.", "danger")
    else:
        current_user.email = p.pending_email
        p.pending_email = p.pending_email_code_hash = p.pending_email_expires = None
        notify(current_user.id, "security", "Email changed", "Your email address was updated.", force=True)
        db.session.commit()
        flash("Email address updated.", "success")
    return redirect(url_for("banking.profile") + "#tab-profile")


@bp.post("/profile/notifications")
@user_only
def profile_notifications():
    prefs = {k: (request.form.get(k) == "on") for k in ("transactions", "receipts", "login", "security")}
    prefs["security"] = True     # security alerts cannot be switched off
    current_user.profile.notification_prefs = json.dumps(prefs)
    db.session.commit()
    flash("Notification preferences saved. Security alerts always stay on.", "success")
    return redirect(url_for("banking.profile") + "#tab-notifications")


@bp.post("/profile/sessions/<int:sid>/terminate")
@user_only
def profile_terminate(sid):
    s = UserSession.query.filter_by(id=sid, user_id=current_user.id, session_status="active").first_or_404()
    if s.token == current_user_session().token:
        flash("Use Sign out to end this session.", "warning")
    else:
        s.session_status, s.logout_time = "terminated", utcnow()
        db.session.commit()
        flash("Session ended.", "success")
    return redirect(url_for("banking.profile") + "#tab-sessions")


@bp.post("/profile/sessions/logout-all")
@security_clearance
def profile_logout_all():
    from ..services.authentication import end_session
    for s in UserSession.query.filter_by(user_id=current_user.id, session_status="active"):
        s.session_status, s.logout_time = "terminated", utcnow()
    db.session.commit()
    end_session()
    flash("Signed out from all sessions.", "success")
    return redirect(url_for("auth.login"))
