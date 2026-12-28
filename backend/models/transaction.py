"""Simulated accounts and transactions. No real money ever moves."""
from ..extensions import db
from ..utils.helpers import utcnow


class Account(db.Model):
    __tablename__ = "accounts"
    __table_args__ = (
        db.CheckConstraint("balance >= 0", name="ck_accounts_balance_nonneg"),
        db.CheckConstraint("account_type IN ('savings','current')", name="ck_accounts_type"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    account_number = db.Column(db.String(24), unique=True, nullable=False)   # simulated IBAN-style
    account_title = db.Column(db.String(80))
    account_type = db.Column(db.String(10), nullable=False, default="savings")
    balance = db.Column(db.Numeric(14, 2), nullable=False, default=0)
    currency = db.Column(db.String(3), nullable=False, default="PKR")
    status = db.Column(db.String(10), nullable=False, default="active")
    opened_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="accounts")

    @property
    def current_balance(self):
        """'Current' balance includes pending debits; 'available' (balance) excludes them."""
        from decimal import Decimal
        from sqlalchemy import func
        pending = (db.session.query(func.coalesce(func.sum(Transaction.amount + Transaction.fee), 0))
                   .filter(Transaction.account_id == self.id, Transaction.direction == "debit",
                           Transaction.transaction_status == "pending").scalar())
        return self.balance + Decimal(pending)


class Transaction(db.Model):
    __tablename__ = "transactions"
    __table_args__ = (
        db.CheckConstraint("amount > 0", name="ck_tx_amount_positive"),
        db.CheckConstraint("direction IN ('debit','credit')", name="ck_tx_direction"),
        db.Index("ix_tx_user_created", "user_id", "created_at"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    account_id = db.Column(db.Integer, db.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    card_id = db.Column(db.Integer, db.ForeignKey("cards.id", ondelete="SET NULL"), nullable=True, index=True)
    # own_transfer | bank_transfer | interbank_transfer | bill_payment | mobile_topup |
    # qr_payment | card_purchase | deposit | savings_goal | fee
    transaction_type = db.Column(db.String(24), nullable=False, index=True)
    direction = db.Column(db.String(6), nullable=False, default="debit")
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    fee = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    balance_after = db.Column(db.Numeric(14, 2))
    description = db.Column(db.String(200))
    category = db.Column(db.String(24), index=True)     # used for spending analytics
    counterparty = db.Column(db.String(120))
    reference = db.Column(db.String(24), unique=True, nullable=False)
    transaction_status = db.Column(db.String(12), nullable=False, default="completed")
    meta = db.Column(db.Text)                           # JSON (biller, operator, package ...)
    risk_category = db.Column(db.String(8))             # session risk when it was made
    is_simulated = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship("User")
    account = db.relationship("Account", backref=db.backref("transactions", lazy="select"))
    card = db.relationship("Card", back_populates="transactions")
