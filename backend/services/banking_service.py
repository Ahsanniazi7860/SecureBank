"""Simulated banking operations. Nothing here talks to any real bank, operator or utility.

Every money movement is a database transaction that updates balances and writes
Transaction rows. Row locks (SELECT ... FOR UPDATE) protect balances on MySQL.
"""
import hashlib
import hmac
import io
import json
import os
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import current_app
from sqlalchemy import func
from werkzeug.security import check_password_hash

from ..extensions import db
from ..models import Account, Beneficiary, Budget, Card, SavingsGoal, Transaction
from ..utils.helpers import D, fmt_dt, money, new_reference, utcnow
from . import catalog
from .notifications import notify

MAX_SINGLE_PKR = Decimal("500000")


class BankingError(Exception):
    def __init__(self, message, code="banking_error"):
        super().__init__(message)
        self.message, self.code = message, code


# ---------------------------------------------------------------- helpers
def parse_amount(value, minimum=1, maximum=MAX_SINGLE_PKR):
    try:
        amt = D(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        raise BankingError("Enter a valid amount.", "invalid_amount")
    if not amt.is_finite():
        raise BankingError("Enter a valid amount.", "invalid_amount")
    if amt < minimum:
        raise BankingError(f"Minimum amount is PKR {minimum:,}.", "invalid_amount")
    if amt > maximum:
        raise BankingError(f"Maximum per transaction is PKR {maximum:,.0f}.", "limit_exceeded")
    return amt


def require_step_up(amount, step_up_ok):
    """Large payments need a fresh one-time-code verification, whichever feature makes them."""
    if amount >= Decimal(current_app.config["HIGH_VALUE_TRANSFER_PKR"]) and not step_up_ok:
        raise BankingError("High-value payments need fresh verification.", "step_up_required")


def verify_pin(user, pin):
    h = user.profile.pin_hash if user.profile else None
    if not h:
        raise BankingError("Set a transaction PIN in Settings before making payments.", "pin_not_set")
    if not (pin or "").isdigit() or len(pin) != 4 or not check_password_hash(h, pin):
        raise BankingError("Incorrect transaction PIN.", "bad_pin")


def get_account(user, account_id, lock=False):
    q = Account.query.filter_by(id=account_id, user_id=user.id)    # ownership check (IDOR-safe)
    if lock:
        q = q.with_for_update()
    acct = q.first()
    if not acct or acct.status != "active":
        raise BankingError("Account not found or inactive.", "bad_account")
    return acct


def _post(user, acct, direction, amount, ttype, description, category, counterparty,
          fee=Decimal("0"), meta=None, card=None, sess=None, created_at=None, status="completed"):
    amount, fee = D(amount), D(fee)
    if direction == "debit":
        if acct.balance < amount + fee:
            raise BankingError("Insufficient available balance.", "insufficient_funds")
        acct.balance -= amount + fee
    else:
        acct.balance += amount
    tx = Transaction(
        user_id=acct.user_id, account_id=acct.id, card_id=card.id if card else None,
        transaction_type=ttype, direction=direction, amount=amount, fee=fee, balance_after=acct.balance,
        description=description[:200], category=category, counterparty=(counterparty or "")[:120],
        reference=new_reference("TX"), transaction_status=status, meta=json.dumps(meta) if meta else None,
        risk_category=sess.risk_level if sess else None, created_at=created_at or utcnow())
    db.session.add(tx)
    return tx


def _receipt_notify(user, tx, title):
    notify(user.id, "receipt", title,
           f"{money(tx.amount)} - {tx.description}. Ref {tx.reference}. (simulated)")


# ---------------------------------------------------------------- transfers
def transfer(user, kind, from_id, amount, pin, note="", to_account_id=None, beneficiary_id=None,
             sess=None, step_up_ok=False):
    """kind: own | bank | interbank. Returns the debit Transaction (the receipt)."""
    amount = parse_amount(amount)
    verify_pin(user, pin)
    require_step_up(amount, step_up_ok)
    src = get_account(user, from_id, lock=True)
    note = (note or "").strip()[:120]

    if kind == "own":
        dst = get_account(user, to_account_id, lock=True)
        if dst.id == src.id:
            raise BankingError("Choose two different accounts.", "same_account")
        tx = _post(user, src, "debit", amount, "own_transfer", note or f"Transfer to {dst.account_type} account",
                   "transfers", f"Own {dst.account_type} account", sess=sess)
        _post(user, dst, "credit", amount, "own_transfer", note or f"Transfer from {src.account_type} account",
              "transfers", f"Own {src.account_type} account", sess=sess)
    else:
        ben = Beneficiary.query.filter_by(id=beneficiary_id, user_id=user.id).first()
        if not ben:
            raise BankingError("Select a saved beneficiary.", "bad_beneficiary")
        if kind == "bank":
            if not ben.is_same_bank:
                raise BankingError("This beneficiary is at another bank. Use interbank transfer.", "wrong_kind")
            dst = Account.query.filter_by(account_number=ben.account_number).with_for_update().first()
            if not dst:
                raise BankingError("Beneficiary account was not found at this bank.", "bad_beneficiary")
            if dst.id == src.id:
                raise BankingError("You cannot transfer to the same account.", "same_account")
            tx = _post(user, src, "debit", amount, "bank_transfer", note or f"Transfer to {ben.name}",
                       "transfers", ben.name, sess=sess)
            _post(user, dst, "credit", amount, "bank_transfer", note or f"Received from {user.display_name}",
                  "transfers", user.display_name)
            notify(dst.user_id, "transaction", "Money received",
                   f"{money(amount)} received from {user.display_name} (simulated).")
        else:
            if ben.is_same_bank:
                raise BankingError("This beneficiary is at this bank. Use same-bank transfer.", "wrong_kind")
            fee = Decimal(current_app.config["INTERBANK_FEE_PKR"])
            tx = _post(user, src, "debit", amount, "interbank_transfer",
                       note or f"Interbank transfer to {ben.name} ({ben.bank_name})", "transfers",
                       ben.name, fee=fee, meta={"bank": ben.bank_name, "simulated_network": True}, sess=sess)
    db.session.flush()
    notify(user.id, "transaction", "Transfer completed", f"{money(amount)} sent. Ref {tx.reference} (simulated).")
    db.session.commit()
    return tx


# ---------------------------------------------------------------- beneficiaries
def add_beneficiary(user, name, account_number, bank_name, nickname=None):
    name, account_number = (name or "").strip(), re.sub(r"\s+", "", account_number or "").upper()
    if not re.match(r"^[A-Za-z .'-]{2,80}$", name):
        raise BankingError("Enter the account holder's name (letters only).", "invalid_name")
    if not re.match(r"^[A-Z0-9]{8,24}$", account_number):
        raise BankingError("Account number must be 8-24 letters/digits.", "invalid_account")
    own_bank = current_app.config["BRAND_NAME"]
    if bank_name != own_bank and bank_name not in catalog.PAKISTAN_BANKS:
        raise BankingError("Choose a bank from the list.", "bad_bank")
    same = bank_name == own_bank
    if same:
        target = Account.query.filter_by(account_number=account_number).first()
        if not target:
            raise BankingError("No account at this bank matches that number.", "not_found")
        if target.user_id == user.id:
            raise BankingError("That is your own account. Use 'Between my accounts'.", "own_account")
    if Beneficiary.query.filter_by(user_id=user.id, account_number=account_number).first():
        raise BankingError("This beneficiary is already saved.", "duplicate")
    b = Beneficiary(user_id=user.id, name=name, nickname=(nickname or "").strip()[:40] or None,
                    bank_name=bank_name, account_number=account_number, is_same_bank=same)
    db.session.add(b)
    db.session.commit()
    return b


# ---------------------------------------------------------------- bills
def inquire_bill(category, biller, consumer_no):
    if category not in catalog.BILLERS or biller not in catalog.BILLERS[category]:
        raise BankingError("Choose a valid biller.", "bad_biller")
    consumer_no = (consumer_no or "").strip()
    if not re.match(r"^\d{6,14}$", consumer_no):
        raise BankingError("Consumer / reference number must be 6-14 digits.", "bad_consumer")
    seed = int(hashlib.sha256(f"{biller}:{consumer_no}".encode()).hexdigest()[:8], 16)
    amount = 800 + seed % 17000
    if category == "education":
        amount += 15000
    return {"biller": biller, "category": category, "consumer_no": consumer_no,
            "amount": float(amount), "due_date": (date.today() + timedelta(days=7)).isoformat(),
            "customer_name": f"Consumer ****{consumer_no[-4:]}", "simulated": True}


def pay_bill(user, account_id, category, biller, consumer_no, pin, sess=None):
    inq = inquire_bill(category, biller, consumer_no)
    verify_pin(user, pin)
    acct = get_account(user, account_id, lock=True)
    month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    desc = f"{biller} bill - {inq['consumer_no']}"
    if Transaction.query.filter(Transaction.user_id == user.id, Transaction.transaction_type == "bill_payment",
                                Transaction.description == desc, Transaction.created_at >= month_start).first():
        raise BankingError("This bill was already paid this month.", "already_paid")
    cat = catalog.BILL_ANALYTICS_CATEGORY.get(category, "bills")
    tx = _post(user, acct, "debit", inq["amount"], "bill_payment", desc, cat, biller,
               meta={"bill_category": category, "consumer": inq["consumer_no"]}, sess=sess)
    db.session.flush()
    _receipt_notify(user, tx, "Bill paid")
    db.session.commit()
    return tx


# ---------------------------------------------------------------- mobile top-up
def topup(user, account_id, operator, phone, mode, amount, package, pin, sess=None):
    if operator not in catalog.OPERATORS:
        raise BankingError("Choose a mobile operator.", "bad_operator")
    phone = re.sub(r"[\s-]", "", phone or "")
    if not re.match(r"^03\d{9}$", phone):
        raise BankingError("Enter a mobile number like 0300 1234567.", "bad_phone")
    if phone[:4] not in catalog.OPERATORS[operator]["prefixes"]:
        raise BankingError(f"That number does not look like a {operator} number.", "operator_mismatch")
    if mode == "package":
        match = [p for p in catalog.OPERATORS[operator]["packages"] if p[0] == package]
        if not match:
            raise BankingError("Choose a package.", "bad_package")
        amt, label = Decimal(match[0][1]), f"{operator} {package}"
    else:
        amt, label = parse_amount(amount, minimum=50, maximum=Decimal("5000")), f"{operator} prepaid recharge"
    verify_pin(user, pin)
    acct = get_account(user, account_id, lock=True)
    tx = _post(user, acct, "debit", amt, "mobile_topup", f"{label} - {phone[:4]}***{phone[-3:]}", "mobile",
               operator, meta={"operator": operator, "mode": mode, "package": package if mode == "package" else None},
               sess=sess)
    db.session.flush()
    _receipt_notify(user, tx, "Mobile top-up successful")
    db.session.commit()
    return tx


# ---------------------------------------------------------------- QR payments
def _sig(*parts):
    key = current_app.config["SECRET_KEY"].encode()
    return hmac.new(key, "|".join(parts).encode(), hashlib.sha256).hexdigest()[:10]


def personal_qr_payload(account, name):
    return f"SBAI1|P|{account.account_number}|{name}|{_sig('P', account.account_number, name)}"


def merchant_qr_payload(m):
    return f"SBAI1|M|{m['id']}|{m['name']}|{_sig('M', m['id'], m['name'])}"


def parse_qr(payload):
    parts = (payload or "").strip().split("|")
    if len(parts) != 5 or parts[0] != "SBAI1" or parts[1] not in ("P", "M"):
        raise BankingError("This is not a valid payment QR code.", "bad_qr")
    _, kind, ident, name, sig = parts
    if not hmac.compare_digest(sig, _sig(kind, ident, name)):
        raise BankingError("QR code failed integrity check.", "bad_qr")
    return {"kind": kind, "id": ident, "name": name}


def qr_pay(user, account_id, payload, amount, pin, sess=None, step_up_ok=False):
    target = parse_qr(payload)
    amount = parse_amount(amount, maximum=Decimal("100000"))
    verify_pin(user, pin)
    require_step_up(amount, step_up_ok)
    src = get_account(user, account_id, lock=True)
    if target["kind"] == "P":
        dst = Account.query.filter_by(account_number=target["id"]).with_for_update().first()
        if not dst:
            raise BankingError("Recipient account not found.", "not_found")
        if dst.user_id == user.id:
            raise BankingError("You cannot pay your own QR code.", "own_account")
        tx = _post(user, src, "debit", amount, "qr_payment", f"QR payment to {target['name']}", "transfers",
                   target["name"], meta={"qr": "person"}, sess=sess)
        _post(user, dst, "credit", amount, "qr_payment", f"QR payment from {user.display_name}", "transfers",
              user.display_name)
        notify(dst.user_id, "transaction", "QR payment received",
               f"{money(amount)} from {user.display_name} (simulated).")
    else:
        merchant = next((m for m in catalog.DEMO_MERCHANTS if m["id"] == target["id"]), None)
        cat = merchant["category"] if merchant else "shopping"
        tx = _post(user, src, "debit", amount, "qr_payment", f"QR payment to {target['name']}", cat,
                   target["name"], meta={"qr": "merchant"}, sess=sess)
    db.session.flush()
    _receipt_notify(user, tx, "QR payment successful")
    db.session.commit()
    return tx


# ---------------------------------------------------------------- cards
def get_card(user, card_id):
    card = Card.query.filter_by(id=card_id, user_id=user.id).first()
    if not card:
        raise BankingError("Card not found.", "bad_card")
    return card


def card_spent_today(card):
    start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    total = (db.session.query(func.coalesce(func.sum(Transaction.amount), 0))
             .filter(Transaction.card_id == card.id, Transaction.direction == "debit",
                     Transaction.transaction_status == "completed", Transaction.created_at >= start).scalar())
    return Decimal(total)


def simulate_card_purchase(user, card, merchant, amount, online, category="shopping", sess=None, created_at=None,
                           step_up_ok=False):
    """Demonstrates card controls: inactive/frozen/online-disabled/daily-limit."""
    amount = parse_amount(amount, maximum=Decimal("200000"))
    if not card.is_active:
        raise BankingError("Card is deactivated. Activate it first.", "card_inactive")
    if card.is_frozen:
        raise BankingError("Card is frozen. Unfreeze it to make payments.", "card_frozen")
    if online and not card.online_enabled:
        raise BankingError("Online transactions are disabled for this card.", "online_disabled")
    if card_spent_today(card) + amount > card.daily_limit:
        raise BankingError(f"Daily spending limit of {money(card.daily_limit)} would be exceeded.", "limit_exceeded")
    require_step_up(amount, step_up_ok)
    acct = get_account(user, card.account_id, lock=True)
    tx = _post(user, acct, "debit", amount, "card_purchase", f"Card purchase - {merchant}", category, merchant,
               card=card, meta={"online": bool(online)}, sess=sess, created_at=created_at)
    db.session.flush()
    notify(user.id, "transaction", "Card payment", f"{money(amount)} at {merchant} (simulated).")
    db.session.commit()
    return tx


# ---------------------------------------------------------------- savings goals / budgets
def contribute_to_goal(user, goal_id, account_id, amount, sess=None, step_up_ok=False):
    goal = SavingsGoal.query.filter_by(id=goal_id, user_id=user.id).with_for_update().first()
    if not goal or goal.status != "active":
        raise BankingError("Goal not found or already completed.", "bad_goal")
    amount = parse_amount(amount)
    require_step_up(amount, step_up_ok)
    acct = get_account(user, account_id, lock=True)
    tx = _post(user, acct, "debit", amount, "savings_goal", f"Savings goal: {goal.name}", "savings", goal.name,
               sess=sess)
    goal.saved_amount = D(goal.saved_amount) + amount
    if goal.saved_amount >= goal.target_amount:
        goal.status = "completed"
        notify(user.id, "system", "Goal reached", f"You reached your goal '{goal.name}'.")
    db.session.commit()
    return tx


def month_bounds(year, month):
    start = datetime(year, month, 1)
    end = datetime(year + (month == 12), (month % 12) + 1, 1)
    return start, end


def spending_by_category(user_id, start, end):
    rows = (db.session.query(Transaction.category, func.sum(Transaction.amount + Transaction.fee))
            .filter(Transaction.user_id == user_id, Transaction.direction == "debit",
                    Transaction.transaction_type != "own_transfer", Transaction.created_at >= start,
                    Transaction.created_at < end, Transaction.transaction_status == "completed")
            .group_by(Transaction.category).all())
    return {(c or "other"): float(v) for c, v in rows}


def monthly_series(user_id, months=6):
    today = utcnow()
    out = []
    y, m = today.year, today.month
    for i in range(months - 1, -1, -1):
        yy, mm = y, m - i
        while mm <= 0:
            mm += 12
            yy -= 1
        s, e = month_bounds(yy, mm)
        base = db.session.query(func.coalesce(func.sum(Transaction.amount), 0)).filter(
            Transaction.user_id == user_id, Transaction.created_at >= s, Transaction.created_at < e,
            Transaction.transaction_type != "own_transfer", Transaction.transaction_status == "completed")
        out.append({"label": s.strftime("%b %Y"),
                    "income": float(base.filter(Transaction.direction == "credit").scalar()),
                    "spending": float(base.filter(Transaction.direction == "debit").scalar())})
    return out


def budget_status(user):
    s, e = month_bounds(utcnow().year, utcnow().month)
    spent = spending_by_category(user.id, s, e)
    rows = []
    for b in Budget.query.filter_by(user_id=user.id).order_by(Budget.category):
        used = spent.get(b.category, 0.0)
        pct = used / float(b.monthly_limit) * 100
        rows.append({"id": b.id, "category": b.category, "limit": float(b.monthly_limit), "spent": used,
                     "pct": round(pct, 1), "state": "danger" if pct >= 100 else "warning" if pct >= 80 else "success"})
    return rows


# ---------------------------------------------------------------- statements
def statement_data(account, year, month):
    s, e = month_bounds(year, month)
    prior = (Transaction.query.filter(Transaction.account_id == account.id, Transaction.created_at < s)
             .order_by(Transaction.created_at.desc(), Transaction.id.desc()).first())
    rows = (Transaction.query.filter(Transaction.account_id == account.id, Transaction.created_at >= s,
                                     Transaction.created_at < e)
            .order_by(Transaction.created_at, Transaction.id).all())
    opening = prior.balance_after if prior else Decimal("0")
    closing = rows[-1].balance_after if rows else opening
    debits = sum((t.amount + t.fee for t in rows if t.direction == "debit"), Decimal("0"))
    credits = sum((t.amount for t in rows if t.direction == "credit"), Decimal("0"))
    return {"rows": rows, "opening": opening, "closing": closing, "debits": debits, "credits": credits,
            "period": s.strftime("%B %Y")}


def statement_pdf(user, account, year, month):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    d = statement_data(account, year, month)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
                            bottomMargin=15 * mm, title=f"Statement {d['period']}")
    st = getSampleStyleSheet()
    logo = Image(os.path.join(current_app.static_folder, "images", "branding", "symbol.png"), 12 * mm, 12 * mm)
    navy, teal = colors.HexColor("#04172F"), colors.HexColor("#00D6B5")
    story = [logo, Paragraph(f"<font color='#04172F'><b>{current_app.config['BRAND_NAME']}</b></font> - Account Statement", st["Title"]),
             Paragraph("<font color='#E74C3C'><b>SIMULATED DOCUMENT - not a real bank statement.</b></font>", st["Normal"]),
             Spacer(1, 6),
             Paragraph(f"<b>Account holder:</b> {user.display_name}<br/><b>Account:</b> {account.account_number} "
                       f"({account.account_type.title()})<br/><b>Period:</b> {d['period']}<br/>"
                       f"<b>Generated:</b> {fmt_dt(utcnow())}", st["Normal"]), Spacer(1, 8)]
    summary = Table([["Opening balance", "Total debits", "Total credits", "Closing balance"],
                     [money(d["opening"]), money(d["debits"]), money(d["credits"]), money(d["closing"])]],
                    colWidths=[45 * mm] * 4)
    summary.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), navy), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                                 ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                                 ("BOX", (0, 0), (-1, -1), 0.5, colors.grey)]))
    story += [summary, Spacer(1, 10)]
    data = [["Date", "Reference", "Description", "Debit", "Credit", "Balance"]]
    for t in d["rows"]:
        deb = money(t.amount + t.fee, "") if t.direction == "debit" else ""
        cre = money(t.amount, "") if t.direction == "credit" else ""
        data.append([fmt_dt(t.created_at, "%d %b"), t.reference, Paragraph(t.description or "", st["BodyText"]),
                     deb, cre, money(t.balance_after, "")])
    if len(data) == 1:
        data.append(["", "", "No transactions in this period", "", "", ""])
    tbl = Table(data, repeatRows=1, colWidths=[17 * mm, 32 * mm, 62 * mm, 24 * mm, 24 * mm, 26 * mm])
    tbl.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), teal), ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                             ("ALIGN", (3, 0), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                             ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F7FB")]),
                             ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.lightgrey)]))
    story.append(tbl)
    doc.build(story)
    buf.seek(0)
    return buf


def receipt_dict(tx):
    return {"reference": tx.reference, "type": tx.transaction_type.replace("_", " ").title(),
            "amount": float(tx.amount), "fee": float(tx.fee), "total": float(tx.amount + tx.fee),
            "description": tx.description, "counterparty": tx.counterparty, "status": tx.transaction_status,
            "date": fmt_dt(tx.created_at), "balance_after": float(tx.balance_after or 0), "simulated": True}
