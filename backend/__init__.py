"""SecureBank AI - application factory."""
import click
from flask import Flask, jsonify, render_template, request, redirect, url_for, flash
from flask_login import current_user, logout_user
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import ProductionConfig, get_config, validate_production
from .extensions import csrf, db, limiter, login_manager, migrate, talisman
from .utils import helpers
from .utils.helpers import utcnow

# Endpoints that are background polling and must NOT count as user activity.
BACKGROUND_ENDPOINTS = {"security.behavior", "banking.notification_badge", "security.status", "static"}

CSP = {
    "default-src": "'self'",
    "script-src": "'self'",                 # no inline scripts; Alpine runs in CSP-safe build
    "style-src": ["'self'", "'unsafe-inline'"],   # SweetAlert2/Chart.js inject inline styles
    "img-src": ["'self'", "data:"],
    "font-src": "'self'",
    "connect-src": "'self'",
    "object-src": "'none'",
    "base-uri": "'self'",
    "form-action": "'self'",
    "frame-ancestors": "'none'",
}


def create_app(config_name=None, overrides=None):
    app = Flask(__name__, template_folder="../frontend/templates", static_folder="../frontend/static")
    config = get_config(config_name)
    app.config.from_object(config)
    if overrides:                      # used by the test-suite (e.g. enable rate limits / CSRF)
        app.config.update(overrides)
    if config is ProductionConfig:
        validate_production(app.config)
    if app.config["TRUST_PROXY"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)
    prod = app.config["FORCE_HTTPS"]
    talisman.init_app(
        app, content_security_policy=CSP, force_https=prod, strict_transport_security=prod,
        strict_transport_security_max_age=31536000, session_cookie_secure=app.config["SESSION_COOKIE_SECURE"],
        frame_options="DENY", referrer_policy="strict-origin-when-cross-origin",
        permissions_policy={"camera": "()", "microphone": "()", "geolocation": "()"})

    from . import models  # noqa: F401  (register tables)
    from .routes import admin, auth, banking, main, security
    for bp in (main.bp, auth.bp, banking.bp, security.bp, admin.bp):
        app.register_blueprint(bp)

    @login_manager.user_loader
    def load_user(uid):
        return db.session.get(models.User, int(uid))

    @login_manager.unauthorized_handler
    def unauthorized():
        if request.path.startswith("/api/") or request.is_json:
            return jsonify(ok=False, error="Authentication required."), 401
        return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))

    # ---- server-side session validation + idle timeout ------------------------
    @app.before_request
    def validate_session():
        if not current_user.is_authenticated or request.endpoint in (None, "static"):
            return
        from datetime import timedelta
        from .services.authentication import current_user_session
        sess = current_user_session()
        idle = timedelta(minutes=app.config["SESSION_IDLE_TIMEOUT_MIN"])
        now = utcnow()
        if sess is None or sess.last_activity < now - idle or not current_user.is_active:
            if sess is not None and sess.session_status == "active":
                sess.session_status, sess.logout_time = "expired", now
                db.session.commit()
            logout_user()
            from flask import session as fs
            fs.clear()
            if request.path.startswith("/api/"):
                return jsonify(ok=False, error="Session expired. Please sign in again.", code="session_expired"), 401
            flash("Your session ended. Please sign in again.", "warning")
            return redirect(url_for("auth.login"))
        if request.endpoint not in BACKGROUND_ENDPOINTS and (now - sess.last_activity).total_seconds() > 20:
            sess.last_activity = now
            db.session.commit()

    @app.context_processor
    def inject_globals():
        ctx = {"brand": app.config["BRAND_NAME"], "tagline": app.config["BRAND_TAGLINE"], "demo_mode": app.config["DEBUG"] or app.config["TESTING"]}
        if current_user.is_authenticated and not current_user.is_admin:
            from .models import Notification
            from .services.authentication import current_user_session
            from .services.consent_service import current_consent, has_consent
            s = current_user_session()
            ctx["risk_session"] = s
            consent = current_consent(current_user.id)
            ctx["consent_decided"] = consent is not None
            ctx["monitoring_on"] = has_consent(current_user.id)
            ctx["unread_count"] = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
            ctx["behavior_batch_seconds"] = app.config["BEHAVIOR_BATCH_SECONDS"]
        return ctx

    app.jinja_env.filters.update(
        money=helpers.money, dt=helpers.fmt_dt, mask_account=helpers.mask_account,
        mask_email=helpers.mask_email, pretty=lambda s: (s or "").replace("_", " ").title())

    # ---- errors ----------------------------------------------------------------
    def _err(code, title, msg):
        if request.path.startswith("/api/") or request.is_json:
            return jsonify(ok=False, error=msg, code=code), code
        return render_template("error.html", code=code, title=title, message=msg), code

    @app.errorhandler(400)
    def e400(e): return _err(400, "Request not accepted", "The request was invalid or its security token expired. Refresh and try again.")
    @app.errorhandler(401)
    def e401(e): return _err(401, "Sign in required", "Please sign in to continue.")
    @app.errorhandler(403)
    def e403(e): return _err(403, "Access denied", "You do not have permission to view this page.")
    @app.errorhandler(404)
    def e404(e): return _err(404, "Page not found", "We could not find what you were looking for.")
    @app.errorhandler(429)
    def e429(e): return _err(429, "Too many requests", "You are going too fast. Wait a moment and try again.")
    @app.errorhandler(500)
    def e500(e):
        db.session.rollback()
        return _err(500, "Something went wrong", "An unexpected error occurred. It has been logged.")

    from flask_wtf.csrf import CSRFError

    @app.errorhandler(CSRFError)
    def csrf_error(e):
        return _err(400, "Security token expired", "Your form security token is missing or expired. Refresh the page and try again.")

    # ---- CLI ------------------------------------------------------------------------
    @app.cli.command("init-db")
    def init_db():
        """Create all tables (use `flask db upgrade` when using migrations)."""
        db.create_all()
        click.echo("Database tables created.")

    @app.cli.command("seed")
    def seed_cmd():
        """Load demo accounts + synthetic demo data (development only)."""
        from .seed import seed
        seed()

    @app.cli.command("purge-behavior")
    def purge_cmd():
        """Delete behavioural records older than the retention period."""
        from .services.consent_service import purge_expired
        click.echo(f"Deleted {purge_expired()} old behavioural records.")

    @app.cli.command("train-model")
    def train_cmd():
        from .ml.train_model import train
        train()

    return app
