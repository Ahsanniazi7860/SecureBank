"""Development seed data.  Run:  python -m backend.seed   (or: flask --app backend.run seed)

DEMO CREDENTIALS (development only - never use in production):
    admin  /  Admin@12345
    demo   /  Demo@12345      transaction PIN 1234

Everything created here is SYNTHETIC. Behavioural history is generated from the synthetic
distribution and scored by the real trained model so the admin dashboard has data to show.
"""
import json
import os
import random
import sys
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np                                                                # noqa: E402
from backend import create_app                                                    # noqa: E402
from backend.extensions import db                                                 # noqa: E402
from backend.ml.feature_extraction import FEATURE_NAMES                           # noqa: E402
from backend.ml.predict import get_detector                                       # noqa: E402
from backend.ml.synthetic_data import sample_anomalies, sample_normal             # noqa: E402
from backend.models import (Account, Beneficiary, BehavioralRecord, Budget, Card, Notification,  # noqa: E402
                            SavingsGoal, SecurityEvent, User, UserSession, VerificationRecord, Complaint)
from backend.services import banking_service as bs                                # noqa: E402
from backend.services.authentication import create_user                          # noqa: E402
from backend.services.risk_engine import ANOMALY_STATUS, RiskEngine               # noqa: E402
from backend.utils.helpers import new_reference, utcnow             # noqa: E402

USERS = [
    ("demo", "demo@securebank.local", "Ayesha Rahman", "0300 1234567", "Islamabad", "Demo@12345", "1234"),
    ("bilal_ahmed", "bilal@securebank.local", "Bilal Ahmed", "0311 2345678", "Lahore", "Demo@12345", "2345"),
    ("sana_malik", "sana@securebank.local", "Sana Malik", "0333 3456789", "Karachi", "Demo@12345", "3456"),
    ("hamza_iqbal", "hamza@securebank.local", "Hamza Iqbal", "0345 4567890", "Rawalpindi", "Demo@12345", "4567"),
]


def _history(user, rng, months=5):
    """Backdated, chronologically ordered simulated transactions for one user."""
    sav = Account.query.filter_by(user_id=user.id, account_type="savings").first()
    cur = Account.query.filter_by(user_id=user.id, account_type="current").first()
    card = Card.query.filter_by(user_id=user.id).first()
    now = utcnow()
    events = []
    for m in range(months, -1, -1):
        base = (now.replace(day=1, hour=9, minute=0, second=0, microsecond=0) - timedelta(days=30 * m))
        events.append((base + timedelta(days=0), "salary"))
        events.append((base + timedelta(days=2), "transfer_sav"))
        for _ in range(rng.randint(3, 6)):
            events.append((base + timedelta(days=rng.randint(2, 27), hours=rng.randint(0, 10),
                                            minutes=rng.randint(0, 59)),
                           rng.choice(["food", "food", "shopping", "fuel", "pharmacy", "bill", "bill", "topup", "qr"])))
    events = sorted(e for e in events if e[0] <= now - timedelta(hours=2))
    billers = [("electricity", "LESCO"), ("gas", "SNGPL"), ("internet", "StormFiber"), ("water", "WASA Lahore")]
    merchants = {"food": ["Karahi House (demo)", "Bundu Bites (demo)", "Chai Point (demo)"],
                 "shopping": ["Metro Grocers (demo)", "Fashion Hub (demo)", "Electro Mart (demo)"],
                 "fuel": ["Quick Fuel Station (demo)"], "pharmacy": ["City Pharmacy (demo)"]}
    for when, kind in events:
        try:
            if kind == "salary":
                bs._post(user, cur, "credit", Decimal(rng.choice([85000, 92000, 78000, 110000])), "deposit",
                         "Simulated salary credit", "other", "Employer (simulated)", created_at=when)
            elif kind == "transfer_sav":
                amt = Decimal(rng.choice([15000, 20000, 25000]))
                bs._post(user, cur, "debit", amt, "own_transfer", "Transfer to savings account", "transfers",
                         "Own savings account", created_at=when)
                bs._post(user, sav, "credit", amt, "own_transfer", "Transfer from current account", "transfers",
                         "Own current account", created_at=when)
            elif kind in merchants:
                cat = {"food": "food", "shopping": "shopping", "fuel": "transport", "pharmacy": "health"}[kind]
                bs._post(user, cur, "debit", Decimal(rng.randint(600, 9500)), "card_purchase",
                         f"Card purchase - {(mer := rng.choice(merchants[kind]))}", cat, mer, card=card,
                         meta={"online": rng.random() < 0.3}, created_at=when)
            elif kind == "bill":
                c, b = rng.choice(billers)
                cons = f"{rng.randint(10**9, 10**10 - 1)}"
                bs._post(user, cur, "debit", Decimal(rng.randint(1800, 14500)), "bill_payment",
                         f"{b} bill - {cons}", "bills", b, meta={"bill_category": c, "consumer": cons}, created_at=when)
            elif kind == "topup":
                op = rng.choice(list(("Jazz", "Zong", "Ufone", "Telenor")))
                bs._post(user, cur, "debit", Decimal(rng.choice([100, 200, 500, 1000])), "mobile_topup",
                         f"{op} prepaid recharge - 0300***567", "mobile", op, created_at=when)
            elif kind == "qr":
                bs._post(user, cur, "debit", Decimal(rng.randint(300, 3500)), "qr_payment",
                         "QR payment to Chai Point (demo)", "food", "Chai Point (demo)", created_at=when)
        except bs.BankingError:
            # balance too low at that point: top up with a simulated deposit and carry on
            bs._post(user, cur, "credit", Decimal("60000"), "deposit", "Simulated deposit", "other",
                     "SecureBank (simulated)", created_at=when - timedelta(minutes=1))


def _opening(user, when):
    for acct, amt in ((Account.query.filter_by(user_id=user.id, account_type="savings").first(), Decimal("120000")),
                      (Account.query.filter_by(user_id=user.id, account_type="current").first(), Decimal("40000"))):
        bs._post(user, acct, "credit", amt, "deposit", "Simulated opening balance", "other",
                 "SecureBank (simulated)", created_at=when)


def _behaviour_history(user, rng, detector, engine, n_sessions=5):
    """Create past sessions with real-model-scored behaviour (synthetic input)."""
    nrng = np.random.default_rng(rng.randint(0, 10**6))
    t_factor, c_factor = rng.uniform(0.85, 1.25), rng.uniform(0.8, 1.3)
    now = utcnow()
    for s in range(n_sessions):
        start = now - timedelta(days=rng.randint(1, 13), hours=rng.randint(0, 20))
        sess = UserSession(user_id=user.id, token=new_reference("H") + f"{rng.getrandbits(128):032x}",
                           login_time=start, last_activity=start + timedelta(minutes=12),
                           logout_time=start + timedelta(minutes=12), session_status="ended",
                           device=rng.choice(["Chrome on Windows", "Chrome on Android", "Safari on iOS"]),
                           ip_masked="39.45.12.•••")
        db.session.add(sess)
        db.session.flush()
        score, plan = 0.0, ["normal"] * 14
        if s in (1, 3) and user.username != "demo":     # some sessions contain unusual stretches
            idx = rng.randint(5, 9)
            plan[idx:idx + 3] = [rng.choice(["moderate", "severe"])] * 3
        for i, kind in enumerate(plan):
            row = (sample_normal(1, nrng) if kind == "normal" else sample_anomalies(1, kind, nrng)).iloc[0]
            f = {c: float(row[c]) for c in FEATURE_NAMES}
            if kind == "normal":
                f["avg_typing_interval"] *= t_factor
                f["avg_click_interval"] *= c_factor
            when = start + timedelta(seconds=15 * (i + 1))
            pred = detector.predict(f)
            score = engine.smooth(score, pred["ml_risk"])
            cat = engine.categorize(score)
            db.session.add(BehavioralRecord(
                session_id=sess.id, average_typing_interval=f["avg_typing_interval"], typing_variation=f["typing_variation"],
                typing_speed=f["typing_speed"], average_click_interval=f["avg_click_interval"],
                click_variation=f["click_variation"], navigation_frequency=f["navigation_frequency"],
                avg_page_time=f["avg_page_time"], idle_time=f["idle_ratio"], interaction_frequency=f["interaction_frequency"],
                key_count=40, click_count=10, window_seconds=15, scored=True, ml_raw_score=pred["raw_score"],
                ml_risk=pred["ml_risk"], risk_score=score, risk_category=cat, recorded_at=when))
            if cat != "low" and sess.risk_level != cat and (sess.risk_level == "low" or cat == "high"):
                sess.risk_level = cat
                ex = detector.predict(f, explain=True)["explanation"]
                d = engine.decide(cat)
                db.session.add(SecurityEvent(
                    session_id=sess.id, user_id=user.id, event_type="risk_escalation", risk_score=round(score, 1),
                    risk_category=cat, anomaly_status=ANOMALY_STATUS[cat], applied_response=d["response"],
                    details="Seeded demo data: behaviour differed from the model's normal range.",
                    explanation=json.dumps(ex), event_timestamp=when, acknowledged=rng.random() < 0.5))
                vr = VerificationRecord(session_id=sess.id, user_id=user.id, purpose=f"{cat}_risk",
                                        verification_status="verified" if rng.random() < 0.8 else "failed",
                                        attempts=1, timestamp=when + timedelta(seconds=20),
                                        completed_at=when + timedelta(seconds=35))
                db.session.add(vr)
                if vr.verification_status == "verified":
                    db.session.add(SecurityEvent(
                        session_id=sess.id, user_id=user.id, event_type="verification_success", risk_score=10,
                        risk_category="low", anomaly_status="normal", applied_response="access_restored",
                        details="Seeded demo data: step-up verification passed.", event_timestamp=when + timedelta(seconds=35)))
                    score, sess.risk_level = 10.0, "low"


def _check_seeding_allowed():
    """Demo accounts have public passwords, so seeding needs explicit development permission."""
    if os.environ.get("APP_ENV", "").strip().lower() != "development" or os.environ.get("SEED_DEMO") != "1":
        raise SystemExit("Refusing to seed. Set APP_ENV=development and SEED_DEMO=1 (never in production).")


def seed(reset=False, app=None):
    if app is None:
        _check_seeding_allowed()
        app = create_app("development")
    with app.app_context():
        if reset:
            db.drop_all()
        db.create_all()
        if User.query.filter_by(username="admin").first():
            print("Seed data already present. Use --reset to rebuild.")
            return
        rng = random.Random(7)
        admin = create_user("admin", "admin@securebank.local", "Admin@12345", full_name="Security Administrator",
                            role="admin")
        users = []
        for u, e, n, p, c, pw, pin in USERS:
            user = create_user(u, e, pw, full_name=n, phone=p, pin=pin, city=c, opening=False,
                               monitoring_consent=True)
            _opening(user, utcnow() - timedelta(days=170))
            _history(user, rng, months=5)
            users.append(user)
        db.session.commit()

        demo = users[0]
        dacct = Account.query.filter_by(user_id=demo.id, account_type="current").first()
        for other, bank in ((users[1], "SecureBank"), (users[2], "SecureBank")):
            acct = Account.query.filter_by(user_id=other.id, account_type="current").first()
            db.session.add(Beneficiary(user_id=demo.id, name=other.display_name, nickname=other.username,
                                       bank_name=bank, account_number=acct.account_number, is_same_bank=True))
        db.session.add(Beneficiary(user_id=demo.id, name="Usman Tariq", nickname="Landlord", bank_name="HBL (simulated)",
                                   account_number="PK36HBLB0000123456789012", is_same_bank=False))
        for cat, lim in (("food", 20000), ("shopping", 25000), ("bills", 30000), ("transport", 12000), ("mobile", 3000)):
            db.session.add(Budget(user_id=demo.id, category=cat, monthly_limit=lim))
        db.session.add_all([
            SavingsGoal(user_id=demo.id, name="Umrah fund", target_amount=400000, saved_amount=120000,
                        target_date=(utcnow() + timedelta(days=300)).date()),
            SavingsGoal(user_id=demo.id, name="New laptop", target_amount=150000, saved_amount=45000,
                        target_date=(utcnow() + timedelta(days=120)).date())])
        db.session.add(Complaint(user_id=demo.id, reference=new_reference("CMP"), category="Card issue",
                                 subject="Card limit question", message="How do I raise my simulated daily card limit?",
                                 status="resolved"))
        for k, t, m in (("login", "New sign-in", "Signed in from Chrome on Windows."),
                        ("transaction", "Card payment", "PKR 2,450.00 at Metro Grocers (demo) (simulated)."),
                        ("security", "Welcome to behavioural protection", "Your session is monitored for unusual patterns."),
                        ("receipt", "Bill paid", "LESCO bill paid. Ref shown on receipt (simulated).")):
            db.session.add(Notification(user_id=demo.id, kind=k, title=t, message=m, is_read=False))

        detector = get_detector(app.config["MODEL_PATH"])
        engine = RiskEngine(app.config["RISK_MEDIUM_THRESHOLD"], app.config["RISK_HIGH_THRESHOLD"], app.config["RISK_EMA_ALPHA"])
        for u in users:
            _behaviour_history(u, rng, detector, engine, n_sessions=5)
        db.session.commit()
        print(f"Seeded {len(users) + 1} users, {db.session.query(db.func.count()).select_from(__import__('backend.models', fromlist=['Transaction']).Transaction).scalar()} transactions.")
        print("Demo logins (DEVELOPMENT ONLY):  admin / Admin@12345   |   demo / Demo@12345 (PIN 1234)")


if __name__ == "__main__":
    seed(reset="--reset" in sys.argv)
