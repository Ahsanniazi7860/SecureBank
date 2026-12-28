"""Customer routes: transactions."""
from datetime import timedelta
from flask import jsonify, render_template, request
from flask_login import current_user
from ...models import Transaction
from ...services import banking_service as bs
from ...utils.decorators import user_only
from .common import bp, _accounts, _tx_json


@bp.route("/transactions")
@user_only
def transactions():
    return render_template("user/transactions.html", accounts=_accounts())


@bp.get("/api/transactions")
@user_only
def api_transactions():
    q = Transaction.query.filter_by(user_id=current_user.id)
    a = request.args
    if a.get("account_id", type=int):
        q = q.filter_by(account_id=a.get("account_id", type=int))
    if a.get("type"):
        q = q.filter_by(transaction_type=a["type"])
    if a.get("direction") in ("debit", "credit"):
        q = q.filter_by(direction=a["direction"])
    if a.get("status"):
        q = q.filter_by(transaction_status=a["status"])
    from datetime import datetime
    try:
        if a.get("from"):
            q = q.filter(Transaction.created_at >= datetime.fromisoformat(a["from"]))
        if a.get("to"):
            q = q.filter(Transaction.created_at < datetime.fromisoformat(a["to"]) + timedelta(days=1))
    except ValueError:
        return jsonify(ok=False, error="Invalid date filter."), 400
    rows = q.order_by(Transaction.created_at.desc(), Transaction.id.desc()).limit(1000).all()
    return jsonify(ok=True, data=[_tx_json(t) for t in rows])


@bp.route("/receipt/<reference>")
@user_only
def receipt(reference):
    tx = Transaction.query.filter_by(reference=reference, user_id=current_user.id).first_or_404()
    return render_template("user/receipt.html", tx=tx, r=bs.receipt_dict(tx))
