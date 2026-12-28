"""Shared blueprint, error handler and helpers for the customer banking pages."""
from datetime import timedelta
from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from ...models import Account
from ...services.banking_service import BankingError
from ...utils.decorators import wants_json
from ...utils.helpers import utcnow


bp = Blueprint("banking", __name__)


@bp.errorhandler(BankingError)
def banking_error(e):
    status = 403 if e.code == "step_up_required" else 400
    if wants_json():
        return jsonify(ok=False, error=e.message, code=e.code), status
    if e.code == "bad_account":          # someone else's / unknown account on an HTML page
        return render_template("error.html", code=404, title="Page not found",
                               message="We could not find what you were looking for."), 404
    flash(e.message, "danger")
    return redirect(request.referrer or url_for("banking.dashboard"))


def _json():
    return request.get_json(silent=True) or {}


def _step_up_ok(sess):
    return bool(sess.verified_at and utcnow() - sess.verified_at < timedelta(minutes=5))


def _accounts():
    return Account.query.filter_by(user_id=current_user.id, status="active").order_by(Account.id).all()


def _tx_json(t):
    return {"id": t.id, "reference": t.reference, "date": t.created_at.isoformat(), "type": t.transaction_type,
            "direction": t.direction, "amount": float(t.amount), "fee": float(t.fee),
            "description": t.description, "counterparty": t.counterparty, "category": t.category,
            "status": t.transaction_status, "balance_after": float(t.balance_after or 0),
            "account": t.account.account_type if t.account else ""}
