"""Customer routes: dashboard, accounts."""
from decimal import Decimal
from flask import abort, render_template, request, send_file
from flask_login import current_user
from sqlalchemy import func
from ...extensions import db, limiter
from ...models import Card, Transaction
from ...services import banking_service as bs
from ...utils.decorators import user_only
from ...utils.helpers import utcnow
from .common import bp, _accounts


@bp.route("/dashboard")
@user_only
def dashboard():
    accts = _accounts()
    total = sum((a.balance for a in accts), Decimal("0"))
    start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    tx_count = Transaction.query.filter(Transaction.user_id == current_user.id, Transaction.created_at >= start).count()
    recent = (Transaction.query.filter_by(user_id=current_user.id)
              .order_by(Transaction.created_at.desc(), Transaction.id.desc()).limit(6).all())
    card = Card.query.filter_by(user_id=current_user.id).first()
    s, e = bs.month_bounds(utcnow().year, utcnow().month)
    spend = sum(bs.spending_by_category(current_user.id, s, e).values())
    income = float(db.session.query(func.coalesce(func.sum(Transaction.amount), 0)).filter(
        Transaction.user_id == current_user.id, Transaction.direction == "credit",
        Transaction.transaction_type != "own_transfer", Transaction.created_at >= s).scalar())
    return render_template("user/dashboard.html", accounts=accts, total=total, tx_count=tx_count, recent=recent,
                           card=card, month_spend=spend, month_income=income)


@bp.route("/accounts")
@user_only
def accounts():
    return render_template("user/accounts.html", accounts=_accounts())


@bp.route("/accounts/<int:account_id>")
@user_only
def account_detail(account_id):
    acct = bs.get_account(current_user, account_id)
    today = utcnow()
    month = request.args.get("month", f"{today.year}-{today.month:02d}")
    try:
        y, m = (int(x) for x in month.split("-"))
        bs.month_bounds(y, m)
    except (ValueError, TypeError):
        abort(400)
    data = bs.statement_data(acct, y, m)
    mini = (Transaction.query.filter_by(account_id=acct.id)
            .order_by(Transaction.created_at.desc(), Transaction.id.desc()).limit(10).all())
    months = []
    yy, mm = today.year, today.month
    for _ in range(12):
        months.append((f"{yy}-{mm:02d}", f"{yy}-{mm:02d}"))
        mm -= 1
        if mm == 0:
            mm, yy = 12, yy - 1
    return render_template("user/account_detail.html", acct=acct, data=data, mini=mini, month=month, months=months)


@bp.route("/accounts/<int:account_id>/statement.pdf")
@limiter.limit("20 per hour")
@user_only
def statement_pdf(account_id):
    acct = bs.get_account(current_user, account_id)
    try:
        y, m = (int(x) for x in request.args.get("month", "").split("-"))
        bs.month_bounds(y, m)
    except ValueError:
        abort(400)
    buf = bs.statement_pdf(current_user, acct, y, m)
    return send_file(buf, mimetype="application/pdf", as_attachment=True,
                     download_name=f"SecureBankAI_statement_{acct.account_number[-4:]}_{y}-{m:02d}.pdf")
