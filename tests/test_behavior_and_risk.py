"""Behavioural collection API, ML predictions, risk classification and the three risk scenarios."""
import json

import numpy as np
import pytest

from backend.extensions import db
from backend.ml.feature_extraction import FEATURE_NAMES, FeatureError, complete_features, validate_batch
from backend.ml.predict import get_detector
from backend.ml.synthetic_data import sample_anomalies, sample_for_simulator, sample_normal
from backend.models import BehavioralRecord, SecurityEvent
from backend.services.risk_engine import RiskEngine
from .conftest import anomaly_payloads, normal_payloads, payload_from, session_of


# ------------------------------------------------------------------ feature collection API
def test_valid_batch_is_stored_and_scored(alice, app):
    r = alice.post("/api/behavior", json=normal_payloads(1)[0])
    assert r.status_code == 200 and r.get_json()["scored"] is True
    with app.app_context():
        rec = BehavioralRecord.query.one()
        assert rec.scored and rec.ml_risk is not None and rec.risk_category in ("low", "medium", "high")


def test_low_activity_batch_is_stored_but_not_scored(alice, app):
    p = normal_payloads(1)[0]; p.update(key_count=1, click_count=1)
    body = alice.post("/api/behavior", json=p).get_json()
    assert body["scored"] is False and body["risk_category"] == "low"
    with app.app_context():
        assert BehavioralRecord.query.one().scored is False


@pytest.mark.parametrize("mutate", [
    lambda p: p.update(avg_typing_interval="fast"),
    lambda p: p.update(avg_typing_interval=-5),
    lambda p: p.update(idle_ratio=3),
    lambda p: p.update(window_seconds=0),
    lambda p: p.update(key_count=10**7),
    lambda p: p.update(typed_text="hunter2"),             # raw content must be rejected, not stored
    lambda p: p.update(keys=["a", "b"]),
    lambda p: p.pop("navigation_frequency"),
    lambda p: p.update(typing_speed=True),
])
def test_malformed_or_content_bearing_batches_rejected(alice, mutate):
    p = normal_payloads(1)[0]; mutate(p)
    assert alice.post("/api/behavior", json=p).status_code == 400


def test_non_json_and_non_object_rejected(alice):
    assert alice.post("/api/behavior", data="not json", content_type="text/plain").status_code == 400
    assert alice.post("/api/behavior", json=[1, 2, 3]).status_code == 400


def test_validate_batch_unit():
    good = normal_payloads(1)[0]
    assert validate_batch(good)["key_count"] == 40
    with pytest.raises(FeatureError):
        validate_batch({**good, "avg_typing_interval": float("nan")})


def test_unobserved_signals_use_neutral_values():
    p = normal_payloads(1)[0]; p.update(key_count=0, click_count=0)
    feats, observed = complete_features(validate_batch(p))
    assert observed == {"typing": False, "clicks": False} and feats["avg_typing_interval"] == 230.0


def test_stored_record_contains_only_numbers(alice, app):
    alice.post("/api/behavior", json=normal_payloads(1)[0])
    with app.app_context():
        cols = BehavioralRecord.__table__.columns
        row = BehavioralRecord.query.one()
        for c in cols:
            v = getattr(row, c.name)
            assert not isinstance(v, str) or c.name == "risk_category"


# ------------------------------------------------------------------ ML
def test_model_loads_and_scores_in_range(app):
    det = get_detector(app.config["MODEL_PATH"])
    for kind in ("normal", "moderate", "severe"):
        r = det.predict(sample_for_simulator(kind, np.random.default_rng(1)))
        assert 0 <= r["ml_risk"] <= 100 and isinstance(r["raw_score"], float)


def test_model_separates_normal_from_severe(app):
    det = get_detector(app.config["MODEL_PATH"])
    rng = np.random.default_rng(11)
    n = [det.predict(sample_for_simulator("normal", rng))["ml_risk"] for _ in range(150)]
    s = [det.predict(sample_for_simulator("severe", rng))["ml_risk"] for _ in range(150)]
    assert np.mean(n) < 25 and np.mean(s) > 75
    assert np.mean(np.array(n) >= 40) < 0.06          # false-positive rate stays small
    assert np.mean(np.array(s) >= 40) > 0.97


def test_shap_explanation_lists_features(app):
    det = get_detector(app.config["MODEL_PATH"])
    f = sample_for_simulator("severe", np.random.default_rng(5))
    ex = det.predict(f, explain=True)["explanation"]
    assert ex["method"] in ("shap", "z-score") and ex["top_features"] and ex["top_features"][0]["feature"] in FEATURE_NAMES


def test_reported_metrics_match_a_fresh_evaluation(app):
    """The numbers on the admin page must be reproducible, not hand-written."""
    import pandas as pd
    from pathlib import Path
    from backend.ml.model_evaluation import evaluate
    root = Path(__file__).resolve().parent.parent
    saved = json.loads((root / "docs" / "model_metrics.json").read_text())
    fresh = evaluate(get_detector(app.config["MODEL_PATH"]), pd.read_csv(root / "dataset" / "testing_data.csv"), 40, 70)
    for k in ("accuracy", "precision", "recall", "f1_score", "false_positive_rate", "false_negative_rate", "confusion_matrix"):
        assert fresh[k] == saved[k], k
    assert fresh["avg_prediction_latency_ms"] < 100


def test_training_and_testing_data_are_separate(app):
    import pandas as pd
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    tr, te = pd.read_csv(root / "dataset" / "training_data.csv"), pd.read_csv(root / "dataset" / "testing_data.csv")
    key = lambda d: set(map(tuple, d[FEATURE_NAMES].round(6).to_numpy()))
    assert not (key(tr) & key(te)) and set(te["label"]) == {0, 1}


# ------------------------------------------------------------------ risk engine unit tests
def test_risk_engine_categories_and_threshold_validation():
    e = RiskEngine(40, 70, 0.6)
    assert [e.categorize(x) for x in (0, 39.9, 40, 69.9, 70, 100)] == ["low", "low", "medium", "medium", "high", "high"]
    with pytest.raises(ValueError):
        RiskEngine(70, 40)


def test_risk_engine_decisions():
    e = RiskEngine()
    assert e.decide("low")["response"] == "allow" and not e.decide("low")["verification_required"]
    assert e.decide("medium")["verification_required"] and not e.decide("medium")["restricted"]
    assert e.decide("high")["restricted"] and e.decide("high")["verification_required"]


def test_smoothing_blends_previous_and_current():
    assert RiskEngine(alpha=0.5).smooth(10, 90) == 50


def test_rules_flag_machine_like_typing():
    bonus, why = RiskEngine.rule_flags({"typing_variation": 3, "avg_typing_interval": 40, "typing_speed": 20, "avg_click_interval": 100},
                                       {"key_count": 50, "click_count": 12})
    assert bonus >= 20 and "machine-like typing regularity" in why


# ------------------------------------------------------------------ SCENARIOS 1-3
def test_scenario1_normal_behaviour_generally_stays_low(app):
    """Normal behaviour: the large majority of sessions finish LOW and never reach HIGH."""
    low = high = 0
    runs = 20
    for i in range(runs):
        c = app.test_client()
        from .conftest import login
        login(c, "alice")
        for p in normal_payloads(8, seed=100 + i):
            body = c.post("/api/behavior", json=p).get_json()
        low += body["risk_category"] == "low"
        high += body["risk_category"] == "high"
        c.post("/logout")
    assert low / runs >= 0.85 and high == 0


def _moderate_payload(app):
    det = get_detector(app.config["MODEL_PATH"])
    df = sample_anomalies(400, "moderate", np.random.default_rng(3))
    for _, r in df.iterrows():
        f = {c: float(r[c]) for c in FEATURE_NAMES}
        if 50 <= det.predict(f)["ml_risk"] <= 62:
            return payload_from(r)
    pytest.fail("no mid-band moderate sample found")


def test_scenario2_moderate_anomaly_triggers_verification_not_lockout(alice, app):
    p = _moderate_payload(app)
    for _ in range(6):
        body = alice.post("/api/behavior", json=p).get_json()
    assert body["risk_category"] == "medium" and body["verification_required"] is True and body["restricted"] is False
    assert body["action"] == "warn_and_verify"
    with app.app_context():
        ev = SecurityEvent.query.filter_by(event_type="risk_escalation").one()
        assert ev.risk_category == "medium" and ev.applied_response == "warn_and_verify" and ev.explanation


def test_scenario3_strong_anomaly_triggers_high_risk_restriction(alice, app):
    for p in anomaly_payloads(4, "severe", seed=9):
        body = alice.post("/api/behavior", json=p).get_json()
    assert body["risk_category"] == "high" and body["restricted"] is True and body["verification_required"] is True
    assert body["action"] == "restrict_and_verify"
    with app.app_context():
        assert SecurityEvent.query.filter_by(risk_category="high").count() >= 1
        assert session_of(app).restricted is True


def test_verification_state_is_sticky_until_verified(alice, app):
    for p in anomaly_payloads(4, "severe", seed=9):
        alice.post("/api/behavior", json=p)
    for p in normal_payloads(10, seed=1):                      # behaving normally afterwards
        body = alice.post("/api/behavior", json=p).get_json()
    assert body["verification_required"] is True and body["risk_category"] == "high"   # cannot self-clear


def test_concurrent_update_cannot_downgrade_risk_state(alice, app):
    """Regression: a batch holding a stale session object must not overwrite a newer HIGH state."""
    from sqlalchemy import text
    from backend.models import UserSession
    from backend.services import behavior_monitor
    with app.app_context():
        stale = UserSession.query.order_by(UserSession.id.desc()).first()
        assert stale.risk_level == "low"
        with db.engine.begin() as conn:      # another request commits HIGH after `stale` was loaded
            conn.execute(text("UPDATE sessions SET risk_level='high', restricted=1, verification_required=1, risk_score=92"))
        out = behavior_monitor.process_batch(stale, normal_payloads(1, seed=4)[0])
        assert out["risk_category"] == "high" and out["restricted"] and out["verification_required"]
        fresh = db.session.get(UserSession, stale.id)
        assert fresh.risk_level == "high" and fresh.restricted
