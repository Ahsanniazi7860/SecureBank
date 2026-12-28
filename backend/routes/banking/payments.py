"""Customer routes: bills, mobile top-up, QR."""
from flask import abort, jsonify, render_template, url_for
from flask_login import current_user
from ...extensions import limiter
from ...models import Transaction
from ...services import banking_service as bs
from ...services import catalog
from ...services.authentication import current_user_session
from ...utils.decorators import security_clearance, user_only
from .common import bp, _json, _step_up_ok, _accounts


@bp.route("/bills")
@user_only
def bills():
    history = (Transaction.query.filter_by(user_id=current_user.id, transaction_type="bill_payment")
               .order_by(Transaction.created_at.desc()).limit(50).all())
    return render_template("user/bills.html", accounts=_accounts(), billers=catalog.BILLERS,
                           labels=catalog.BILL_LABELS, icons=catalog.BILL_ICONS, history=history)


@bp.post("/api/bills/inquiry")
@limiter.limit("30 per minute")
@user_only
def api_bill_inquiry():
    d = _json()
    return jsonify(ok=True, bill=bs.inquire_bill(d.get("category"), d.get("biller"), d.get("consumer_no")))


@bp.post("/api/bills/pay")
@limiter.limit("15 per minute")
@security_clearance
def api_bill_pay():
    d = _json()
    tx = bs.pay_bill(current_user, d.get("account_id"), d.get("category"), d.get("biller"), d.get("consumer_no"),
                     d.get("pin"), sess=current_user_session())
    return jsonify(ok=True, receipt_url=url_for("banking.receipt", reference=tx.reference))


@bp.route("/topup")
@user_only
def topup_page():
    history = (Transaction.query.filter_by(user_id=current_user.id, transaction_type="mobile_topup")
               .order_by(Transaction.created_at.desc()).limit(20).all())
    return render_template("user/topup.html", accounts=_accounts(), operators=catalog.OPERATORS,
                           amounts=catalog.RECHARGE_AMOUNTS, history=history)


@bp.post("/api/topup")
@limiter.limit("15 per minute")
@security_clearance
def api_topup():
    d = _json()
    tx = bs.topup(current_user, d.get("account_id"), d.get("operator"), d.get("phone"), d.get("mode", "prepaid"),
                  d.get("amount"), d.get("package"), d.get("pin"), sess=current_user_session())
    return jsonify(ok=True, receipt_url=url_for("banking.receipt", reference=tx.reference))


@bp.route("/qr")
@user_only
def qr_page():
    history = (Transaction.query.filter_by(user_id=current_user.id, transaction_type="qr_payment")
               .order_by(Transaction.created_at.desc()).limit(20).all())
    merchants = [{**m, "payload": bs.merchant_qr_payload(m)} for m in catalog.DEMO_MERCHANTS]
    acct = _accounts()[0]
    return render_template("user/qr.html", accounts=_accounts(), merchants=merchants, history=history,
                           my_payload=bs.personal_qr_payload(acct, current_user.display_name))


def _qr_svg(payload):
    import io
    import qrcode
    import qrcode.image.svg
    img = qrcode.make(payload, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue(), 200, {"Content-Type": "image/svg+xml", "Cache-Control": "no-store"}


@bp.route("/qr/my.svg")
@user_only
def qr_mine():
    acct = _accounts()[0]
    return _qr_svg(bs.personal_qr_payload(acct, current_user.display_name))


@bp.route("/qr/merchant/<mid>.svg")
@user_only
def qr_merchant(mid):
    m = next((m for m in catalog.DEMO_MERCHANTS if m["id"] == mid), None)
    if not m:
        abort(404)
    return _qr_svg(bs.merchant_qr_payload(m))


@bp.post("/api/qr/resolve")
@limiter.limit("30 per minute")
@user_only
def api_qr_resolve():
    t = bs.parse_qr(_json().get("payload"))
    return jsonify(ok=True, target={"kind": "person" if t["kind"] == "P" else "merchant", "name": t["name"]})


@bp.post("/api/qr/pay")
@limiter.limit("15 per minute")
@security_clearance
def api_qr_pay():
    d = _json()
    tx = bs.qr_pay(current_user, d.get("account_id"), d.get("payload"), d.get("amount"), d.get("pin"),
                   sess=current_user_session(), step_up_ok=_step_up_ok(current_user_session()))
    return jsonify(ok=True, receipt_url=url_for("banking.receipt", reference=tx.reference))
