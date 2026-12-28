"""Customer routes: transfers."""
from flask import current_app, jsonify, render_template, url_for
from flask_login import current_user
from ...extensions import db, limiter
from ...models import Beneficiary
from ...services import banking_service as bs
from ...services import catalog
from ...services.authentication import current_user_session
from ...services.notifications import notify
from ...utils.decorators import security_clearance, user_only
from .common import bp, _json, _step_up_ok, _accounts


@bp.route("/transfers")
@user_only
def transfers():
    bens = Beneficiary.query.filter_by(user_id=current_user.id).order_by(Beneficiary.name).all()
    return render_template("user/transfers.html", accounts=_accounts(), beneficiaries=bens,
                           interbank_fee=current_app.config["INTERBANK_FEE_PKR"],
                           high_value=current_app.config["HIGH_VALUE_TRANSFER_PKR"])


@bp.post("/api/transfers")
@limiter.limit("15 per minute")
@security_clearance
def api_transfer():
    d, sess = _json(), current_user_session()
    tx = bs.transfer(current_user, d.get("kind"), d.get("from_account_id"), d.get("amount"), d.get("pin"),
                     d.get("note"), to_account_id=d.get("to_account_id"), beneficiary_id=d.get("beneficiary_id"),
                     sess=sess, step_up_ok=_step_up_ok(sess))
    return jsonify(ok=True, receipt_url=url_for("banking.receipt", reference=tx.reference), receipt=bs.receipt_dict(tx))


@bp.route("/beneficiaries")
@user_only
def beneficiaries():
    bens = Beneficiary.query.filter_by(user_id=current_user.id).order_by(Beneficiary.name).all()
    return render_template("user/beneficiaries.html", beneficiaries=bens, banks=[current_app.config["BRAND_NAME"]] + catalog.PAKISTAN_BANKS)


@bp.post("/api/beneficiaries")
@limiter.limit("10 per minute")
@security_clearance
def api_add_beneficiary():
    d = _json()
    b = bs.add_beneficiary(current_user, d.get("name"), d.get("account_number"), d.get("bank_name", current_app.config["BRAND_NAME"]),
                           d.get("nickname"))
    notify(current_user.id, "security", "Beneficiary added", f"{b.name} was added as a beneficiary.", force=True)
    db.session.commit()
    return jsonify(ok=True, id=b.id)


@bp.delete("/api/beneficiaries/<int:bid>")
@security_clearance
def api_delete_beneficiary(bid):
    b = Beneficiary.query.filter_by(id=bid, user_id=current_user.id).first_or_404()
    db.session.delete(b)
    db.session.commit()
    return jsonify(ok=True)
