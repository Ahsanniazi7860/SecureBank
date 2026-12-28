"""Customer routes: cards."""
from decimal import Decimal
from flask import abort, jsonify, render_template, url_for
from flask_login import current_user
from ...extensions import db, limiter
from ...models import Card, Transaction
from ...services import banking_service as bs
from ...services import catalog
from ...services.authentication import current_user_session
from ...services.notifications import notify
from ...services.banking_service import BankingError
from ...utils.decorators import security_clearance, user_only
from .common import bp, _json, _step_up_ok


@bp.route("/cards")
@user_only
def cards():
    cs = Card.query.filter_by(user_id=current_user.id).all()
    spent = {c.id: float(bs.card_spent_today(c)) for c in cs}
    history = (Transaction.query.filter(Transaction.user_id == current_user.id, Transaction.card_id.isnot(None))
               .order_by(Transaction.created_at.desc()).limit(30).all())
    return render_template("user/cards.html", cards=cs, spent=spent, history=history)


@bp.post("/api/cards/<int:cid>/<action>")
@limiter.limit("30 per minute")
@security_clearance
def api_card_action(cid, action):
    card, d = bs.get_card(current_user, cid), _json()
    if action == "active":
        card.is_active = bool(d.get("value"))
        if not card.is_active:
            card.is_frozen = False
    elif action == "freeze":
        if not card.is_active:
            raise BankingError("Activate the card first.", "card_inactive")
        card.is_frozen = bool(d.get("value"))
    elif action == "online":
        card.online_enabled = bool(d.get("value"))
    elif action == "limit":
        card.daily_limit = bs.parse_amount(d.get("value"), minimum=1000, maximum=Decimal("500000"))
    elif action == "purchase":
        merchant = (d.get("merchant") or "Demo Merchant").strip()[:60]
        tx = bs.simulate_card_purchase(current_user, card, merchant, d.get("amount"), bool(d.get("online")),
                                       d.get("category") if d.get("category") in catalog.EXPENSE_CATEGORIES else "shopping",
                                       sess=current_user_session(),
                                       step_up_ok=_step_up_ok(current_user_session()))
        return jsonify(ok=True, receipt_url=url_for("banking.receipt", reference=tx.reference))
    else:
        abort(404)
    notify(current_user.id, "security", "Card setting changed", f"Card {card.masked[-4:]}: {action} updated.", force=True)
    db.session.commit()
    return jsonify(ok=True, state=card.state, online=card.online_enabled, limit=float(card.daily_limit))
