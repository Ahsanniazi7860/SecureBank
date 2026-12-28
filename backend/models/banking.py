"""Beneficiaries, cards, budgets, savings goals, notifications and complaints."""
from ..extensions import db
from ..utils.helpers import utcnow


class Beneficiary(db.Model):
    __tablename__ = "beneficiaries"
    __table_args__ = (db.UniqueConstraint("user_id", "account_number", name="uq_beneficiary_user_acct"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(db.String(80), nullable=False)
    nickname = db.Column(db.String(40))
    bank_name = db.Column(db.String(60), nullable=False, default="SecureBank")
    account_number = db.Column(db.String(24), nullable=False)
    is_same_bank = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class Card(db.Model):
    """Virtual debit card. Only the last 4 digits are stored; no full PAN, no CVV."""
    __tablename__ = "cards"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id = db.Column(db.Integer, db.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False)
    last4 = db.Column(db.String(4), nullable=False)
    holder_name = db.Column(db.String(60), nullable=False)
    expiry = db.Column(db.String(5), nullable=False)       # MM/YY
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    is_frozen = db.Column(db.Boolean, nullable=False, default=False)
    online_enabled = db.Column(db.Boolean, nullable=False, default=True)
    daily_limit = db.Column(db.Numeric(12, 2), nullable=False, default=50000)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    account = db.relationship("Account")
    transactions = db.relationship("Transaction", back_populates="card")

    @property
    def masked(self):
        return f"•••• •••• •••• {self.last4}"

    @property
    def state(self):
        if not self.is_active:
            return "deactivated"
        return "frozen" if self.is_frozen else "active"


class Budget(db.Model):
    __tablename__ = "budgets"
    __table_args__ = (db.UniqueConstraint("user_id", "category", name="uq_budget_user_cat"),
                      db.CheckConstraint("monthly_limit > 0", name="ck_budget_limit"))

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    category = db.Column(db.String(24), nullable=False)
    monthly_limit = db.Column(db.Numeric(12, 2), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class SavingsGoal(db.Model):
    __tablename__ = "savings_goals"
    __table_args__ = (db.CheckConstraint("target_amount > 0", name="ck_goal_target"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(db.String(80), nullable=False)
    target_amount = db.Column(db.Numeric(14, 2), nullable=False)
    saved_amount = db.Column(db.Numeric(14, 2), nullable=False, default=0)
    target_date = db.Column(db.Date)
    status = db.Column(db.String(10), nullable=False, default="active")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = db.Column(db.String(16), nullable=False)   # transaction | login | security | receipt | system
    title = db.Column(db.String(120), nullable=False)
    message = db.Column(db.String(400), nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)


class Complaint(db.Model):
    __tablename__ = "complaints"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    reference = db.Column(db.String(20), unique=True, nullable=False)
    category = db.Column(db.String(30), nullable=False)
    subject = db.Column(db.String(120), nullable=False)
    message = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(12), nullable=False, default="open")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
