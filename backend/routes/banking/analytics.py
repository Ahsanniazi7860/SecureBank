"""Customer routes: analytics, budgets, goals."""
from decimal import Decimal
from flask import jsonify, render_template, url_for
from flask_login import current_user
from ...extensions import db, limiter
from ...models import Budget, SavingsGoal
from ...services import banking_service as bs
from ...services import catalog
from ...services.authentication import current_user_session
from ...services.banking_service import BankingError
from ...utils.decorators import security_clearance, user_only
from ...utils.helpers import utcnow
from .common import bp, _json, _step_up_ok, _accounts


@bp.route("/analytics")
@user_only
def analytics():
    goals = SavingsGoal.query.filter_by(user_id=current_user.id).order_by(SavingsGoal.id.desc()).all()
    return render_template("user/analytics.html", budgets=bs.budget_status(current_user), goals=goals,
                           categories=catalog.EXPENSE_CATEGORIES, accounts=_accounts())


@bp.get("/api/analytics/summary")
@user_only
def api_analytics():
    s, e = bs.month_bounds(utcnow().year, utcnow().month)
    return jsonify(ok=True, categories=bs.spending_by_category(current_user.id, s, e),
                   series=bs.monthly_series(current_user.id, 6))


@bp.post("/api/budgets")
@user_only
def api_budget():
    d = _json()
    cat = d.get("category")
    if cat not in catalog.EXPENSE_CATEGORIES:
        raise BankingError("Choose a category.", "bad_category")
    limit = bs.parse_amount(d.get("limit"), minimum=500, maximum=Decimal("10000000"))
    b = Budget.query.filter_by(user_id=current_user.id, category=cat).first() or Budget(user_id=current_user.id, category=cat)
    b.monthly_limit = limit
    db.session.add(b)
    db.session.commit()
    return jsonify(ok=True)


@bp.delete("/api/budgets/<int:bid>")
@user_only
def api_budget_delete(bid):
    b = Budget.query.filter_by(id=bid, user_id=current_user.id).first_or_404()
    db.session.delete(b)
    db.session.commit()
    return jsonify(ok=True)


@bp.post("/api/goals")
@user_only
def api_goal():
    from datetime import date
    d = _json()
    name = (d.get("name") or "").strip()
    if not 2 <= len(name) <= 80:
        raise BankingError("Give the goal a name (2-80 characters).", "bad_name")
    target = bs.parse_amount(d.get("target"), minimum=1000, maximum=Decimal("100000000"))
    try:
        tdate = date.fromisoformat(d["target_date"]) if d.get("target_date") else None
    except ValueError:
        raise BankingError("Invalid target date.", "bad_date")
    db.session.add(SavingsGoal(user_id=current_user.id, name=name, target_amount=target, target_date=tdate))
    db.session.commit()
    return jsonify(ok=True)


@bp.post("/api/goals/<int:gid>/contribute")
@limiter.limit("20 per minute")
@security_clearance
def api_goal_contribute(gid):
    d = _json()
    bs.verify_pin(current_user, d.get("pin"))
    tx = bs.contribute_to_goal(current_user, gid, d.get("account_id"), d.get("amount"), sess=current_user_session(),
                               step_up_ok=_step_up_ok(current_user_session()))
    return jsonify(ok=True, receipt_url=url_for("banking.receipt", reference=tx.reference))


@bp.delete("/api/goals/<int:gid>")
@user_only
def api_goal_delete(gid):
    g = SavingsGoal.query.filter_by(id=gid, user_id=current_user.id).first_or_404()
    if g.saved_amount and g.saved_amount > 0 and g.status == "active":
        raise BankingError("Goals with saved funds cannot be deleted in this demo.", "has_funds")
    db.session.delete(g)
    db.session.commit()
    return jsonify(ok=True)
