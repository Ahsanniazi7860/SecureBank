"""Registration, login, logout, forgot-password (simulated)."""
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm
from wtforms import BooleanField, PasswordField, StringField
from wtforms.validators import DataRequired, Email, EqualTo, Length, Regexp

from ..extensions import db, limiter
from ..services import password_reset
from ..services.authentication import AuthError, attempt_login, create_user, end_session, start_session

bp = Blueprint("auth", __name__)


class LoginForm(FlaskForm):
    identifier = StringField("Username or email", validators=[DataRequired(), Length(max=120)])
    password = PasswordField("Password", validators=[DataRequired(), Length(max=128)])


class RegisterForm(FlaskForm):
    full_name = StringField("Full name", validators=[DataRequired(), Length(2, 80)])
    username = StringField("Username", validators=[DataRequired(), Regexp(r"^[A-Za-z0-9_]{3,32}$",
                           message="3-32 letters, numbers or underscore.")])
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=120)])
    phone = StringField("Mobile number", validators=[DataRequired(), Regexp(r"^03\d{2}[ -]?\d{7}$",
                        message="Use a format like 0300 1234567.")])
    password = PasswordField("Password", validators=[DataRequired(), Length(8, 128)])
    confirm = PasswordField("Confirm password", validators=[DataRequired(), EqualTo("password", "Passwords do not match.")])
    pin = PasswordField("Demo transaction PIN", validators=[DataRequired(), Regexp(r"^\d{4}$", message="Exactly 4 digits.")])
    accept = BooleanField("Turn on session protection: allow timing-only behavioural monitoring (optional).")


class ForgotForm(FlaskForm):
    # no strict Email() check here: the demo accounts use the reserved .local domain
    email = StringField("Email", validators=[DataRequired(), Length(max=120)], render_kw={"type": "email"})


def _safe_next(target):
    return target if target and target.startswith("/") and not target.startswith("//") else None


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit(lambda: current_app.config["LOGIN_RATE_LIMIT"], methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))
    form = LoginForm()
    if form.validate_on_submit():
        try:
            user = attempt_login(form.identifier.data, form.password.data)
        except AuthError as e:
            flash(str(e), "danger")
            return render_template("login.html", form=form), 401
        start_session(user)
        nxt = _safe_next(request.args.get("next"))
        return redirect(nxt or url_for("admin.dashboard" if user.is_admin else "banking.dashboard"))
    return render_template("login.html", form=form)


@bp.route("/register", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))
    form = RegisterForm()
    if form.validate_on_submit():
        try:
            create_user(form.username.data.strip(), form.email.data.strip(), form.password.data,
                        full_name=form.full_name.data.strip(), phone=form.phone.data.strip(), pin=form.pin.data,
                        monitoring_consent=bool(form.accept.data))
        except AuthError as e:
            db.session.rollback()
            flash(str(e), "danger")
            return render_template("register.html", form=form), 400
        flash("Account created. Sign in to open your dashboard.", "success")
        return redirect(url_for("auth.login"))
    return render_template("register.html", form=form), (400 if form.errors else 200)


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    end_session()
    flash("You have been signed out.", "success")
    return redirect(url_for("auth.login"))


@bp.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def forgot_password():
    form = ForgotForm()
    enabled = current_app.config["DEMO_OTP_DISPLAY"]      # no email provider is configured
    if enabled and form.validate_on_submit():
        email = form.email.data.strip().lower()
        session["reset_email"], session["reset_demo_code"] = email, password_reset.request_reset(email)
        return redirect(url_for("auth.reset_password"))
    return render_template("forgot_password.html", form=form, enabled=enabled)


@bp.route("/reset-password", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def reset_password():
    if not current_app.config["DEMO_OTP_DISPLAY"]:
        abort(404)
    status = 200
    if request.method == "POST":
        new = request.form.get("password", "")
        try:
            if new != request.form.get("confirm", ""):
                raise AuthError("Passwords do not match.")
            password_reset.reset_password(request.form.get("email", ""), request.form.get("code", ""), new)
        except AuthError as e:
            flash(str(e), "danger")
            status = 400
        else:
            session.pop("reset_email", None)
            session.pop("reset_demo_code", None)
            flash("Password changed. Sign in with your new password.", "success")
            return redirect(url_for("auth.login"))
    return render_template("reset_password.html", email=session.get("reset_email", ""),
                           demo_code=session.get("reset_demo_code")), status
