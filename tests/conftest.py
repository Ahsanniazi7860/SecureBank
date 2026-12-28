"""Shared fixtures. Every test gets a fresh in-memory database."""
import os
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.pop("DATABASE_URL", None)
os.environ.pop("TEST_DATABASE_URL", None)

from backend import create_app                                            # noqa: E402
from backend.extensions import db                                         # noqa: E402
from backend.ml.feature_extraction import FEATURE_NAMES                   # noqa: E402
from backend.ml.synthetic_data import sample_anomalies, sample_normal     # noqa: E402
from backend.models import Account, Card, User, UserSession               # noqa: E402
from backend.services.authentication import create_user                   # noqa: E402

PW = "Test@12345"


def make_app(**overrides):
    app = create_app("testing", overrides=overrides or None)
    with app.app_context():
        db.create_all()
        create_user("alice", "alice@example.com", PW, full_name="Alice Test", phone="0300 1111111", pin="1234",
                    monitoring_consent=True)
        create_user("bob", "bob@example.com", PW, full_name="Bob Test", phone="0311 2222222", pin="4321",
                    monitoring_consent=True)
        create_user("root", "root@example.com", PW, full_name="Root Admin", role="admin")
    return app


@pytest.fixture()
def app():
    app = make_app()
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def login(client, username="alice", password=PW):
    return client.post("/login", data={"identifier": username, "password": password})


@pytest.fixture()
def alice(client):
    assert login(client, "alice").status_code == 302
    return client


@pytest.fixture()
def admin(app):
    c = app.test_client()
    assert login(c, "root").status_code == 302
    return c


def payload_from(row, keys=40, clicks=10):
    p = {c: float(row[c]) for c in FEATURE_NAMES}
    p.update(key_count=keys, click_count=clicks, window_seconds=15)
    return p


def normal_payloads(n, seed=0):
    df = sample_normal(n, np.random.default_rng(seed))
    return [payload_from(r) for _, r in df.iterrows()]


def anomaly_payloads(n, severity, seed=0):
    df = sample_anomalies(n, severity, np.random.default_rng(seed))
    return [payload_from(r) for _, r in df.iterrows()]


def session_of(app, username="alice"):
    with app.app_context():
        u = User.query.filter_by(username=username).first()
        return UserSession.query.filter_by(user_id=u.id, session_status="active").order_by(UserSession.id.desc()).first()


def account_id(app, username="alice", kind="savings"):
    with app.app_context():
        u = User.query.filter_by(username=username).first()
        return Account.query.filter_by(user_id=u.id, account_type=kind).first().id


def account_number(app, username="bob", kind="current"):
    with app.app_context():
        u = User.query.filter_by(username=username).first()
        return Account.query.filter_by(user_id=u.id, account_type=kind).first().account_number


def card_id(app, username="alice"):
    with app.app_context():
        u = User.query.filter_by(username=username).first()
        return Card.query.filter_by(user_id=u.id).first().id
