"""Access-control decorators: admin-only and behavioural security clearance."""
from functools import wraps

from flask import abort, flash, jsonify, redirect, request, url_for
from flask_login import current_user, login_required

from ..services.authentication import current_user_session


def wants_json():
    return (request.is_json or request.path.startswith("/api/")
            or request.headers.get("X-Requested-With") == "XMLHttpRequest"
            or request.accept_mimetypes.best == "application/json")


def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*a, **kw):
        if not current_user.is_admin:
            abort(403)
        return fn(*a, **kw)
    return wrapper


def user_only(fn):
    """Banking pages belong to customers; admins use the admin console."""
    @wraps(fn)
    @login_required
    def wrapper(*a, **kw):
        if current_user.is_admin:
            return redirect(url_for("admin.dashboard"))
        return fn(*a, **kw)
    return wrapper


def security_clearance(fn):
    """Gate for SENSITIVE banking operations.

    * low risk    -> allowed
    * medium risk -> 403 until the user completes one-time-code verification
    * high risk   -> 423 (locked) until verification; sensitive actions are restricted
    """
    @wraps(fn)
    @user_only
    def wrapper(*a, **kw):
        sess = current_user_session()
        if sess is None:
            abort(401)
        if sess.restricted or sess.verification_required:
            code = "high_risk_restricted" if sess.restricted else "verification_required"
            msg = ("Sensitive actions are paused because of unusual activity. Verify to continue."
                   if sess.restricted else "Please verify your identity to continue.")
            if wants_json():
                return jsonify(ok=False, code=code, error=msg,
                               verify_url=url_for("security.verify_page")), (423 if sess.restricted else 403)
            flash(msg, "warning")
            return redirect(url_for("security.verify_page", next=request.path))
        return fn(*a, **kw)
    return wrapper
