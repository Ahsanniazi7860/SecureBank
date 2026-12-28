"""Users, profiles, login history and admin activity logs."""
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..utils.helpers import utcnow


class User(UserMixin, db.Model):
    __tablename__ = "users"
    __table_args__ = (
        db.CheckConstraint("role IN ('user','admin')", name="ck_users_role"),
        db.CheckConstraint("account_status IN ('active','suspended','locked')", name="ck_users_status"),
    )

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(32), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(10), nullable=False, default="user", index=True)
    account_status = db.Column(db.String(12), nullable=False, default="active")
    failed_logins = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime, nullable=True)
    last_login_at = db.Column(db.DateTime, nullable=True)
    previous_login_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    profile = db.relationship("UserProfile", back_populates="user", uselist=False,
                              cascade="all, delete-orphan")
    accounts = db.relationship("Account", back_populates="user", cascade="all, delete-orphan")
    sessions = db.relationship("UserSession", back_populates="user", cascade="all, delete-orphan")

    # --- passwords: always hashed with Werkzeug (scrypt/pbkdf2), never plaintext
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    # --- Flask-Login
    @property
    def is_active(self):
        return self.account_status == "active"

    @property
    def is_admin(self):
        return self.role == "admin"

    @property
    def display_name(self):
        return (self.profile.full_name if self.profile and self.profile.full_name else self.username)

    def __repr__(self):
        return f"<User {self.username} ({self.role})>"


class UserProfile(db.Model):
    __tablename__ = "user_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"),
                        unique=True, nullable=False)
    full_name = db.Column(db.String(80))
    phone = db.Column(db.String(20))
    city = db.Column(db.String(60))
    # Simulated 4-digit transaction PIN, stored only as a hash.
    pin_hash = db.Column(db.String(255))
    # JSON text: notification preferences
    notification_prefs = db.Column(db.Text, default='{"transactions":true,"login":true,"security":true,"receipts":true}')
    # Simulated e-mail change flow
    pending_email = db.Column(db.String(120))
    pending_email_code_hash = db.Column(db.String(128))
    pending_email_expires = db.Column(db.DateTime)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    user = db.relationship("User", back_populates="profile")


class LoginHistory(db.Model):
    __tablename__ = "login_history"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), index=True)
    username_attempted = db.Column(db.String(64))
    success = db.Column(db.Boolean, nullable=False, default=False)
    reason = db.Column(db.String(60))
    ip_masked = db.Column(db.String(45))
    device = db.Column(db.String(80))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)


class AdminActivityLog(db.Model):
    __tablename__ = "admin_activity_logs"

    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action = db.Column(db.String(255), nullable=False)
    target = db.Column(db.String(120))
    timestamp = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    admin = db.relationship("User")
