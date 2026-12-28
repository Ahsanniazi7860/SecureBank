"""Evaluate the anomaly detector on the SEPARATE test set and report real metrics."""
import time

import numpy as np
from sklearn.metrics import roc_auc_score

from .feature_extraction import FEATURE_NAMES


def evaluate(detector, test_df, medium=40.0, high=70.0):
    """Compute metrics from actual predictions. Nothing here is hard-coded.

    A sample counts as 'flagged' (predicted anomalous) when its 0-100 model risk
    reaches the MEDIUM threshold, i.e. the point where the app asks for verification.
    """
    X = test_df[FEATURE_NAMES]
    y = test_df["label"].to_numpy()
    scaled = detector.scaler.transform(
        __import__("backend.ml.feature_extraction", fromlist=["preprocess"]).preprocess(X.to_numpy()))
    raw = -detector.model.decision_function(scaled)
    risk = np.array([detector.raw_to_risk(r) for r in raw])
    flagged = risk >= medium

    tp = int(((flagged) & (y == 1)).sum()); fp = int(((flagged) & (y == 0)).sum())
    tn = int(((~flagged) & (y == 0)).sum()); fn = int(((~flagged) & (y == 1)).sum())
    div = lambda a, b: round(a / b, 4) if b else 0.0
    precision, recall = div(tp, tp + fp), div(tp, tp + fn)

    per_scenario = {}
    for sev in ("moderate", "severe"):
        m = (test_df["severity"] == sev).to_numpy()
        per_scenario[sev] = {
            "samples": int(m.sum()),
            "detection_rate_medium": div(int((flagged & m).sum()), int(m.sum())),
            "detection_rate_high": div(int(((risk >= high) & m).sum()), int(m.sum())),
            "mean_risk": round(float(risk[m].mean()), 1),
        }
    per_archetype = {}
    for kind in sorted(test_df.loc[test_df.label == 1, "scenario"].unique()):
        m = (test_df["scenario"] == kind).to_numpy()
        per_archetype[kind] = div(int((flagged & m).sum()), int(m.sum()))
    nm = (y == 0)

    # single-sample latency (what the Flask API actually pays per batch)
    sample = {c: float(X.iloc[0][c]) for c in FEATURE_NAMES}
    detector.predict(sample)  # warm-up
    t0 = time.perf_counter()
    for _ in range(200):
        detector.predict(sample)
    latency_ms = (time.perf_counter() - t0) / 200 * 1000

    return {
        "threshold_medium": medium, "threshold_high": high,
        "test_samples": int(len(y)), "normal_samples": int(nm.sum()), "anomalous_samples": int((y == 1).sum()),
        "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
        "accuracy": div(tp + tn, len(y)), "precision": precision, "recall": recall,
        "f1_score": round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0,
        "false_positive_rate": div(fp, fp + tn), "false_negative_rate": div(fn, fn + tp),
        "roc_auc": round(float(roc_auc_score(y, raw)), 4),
        "per_severity": per_scenario, "per_archetype_detection": per_archetype,
        "risk_percentiles_normal": {p: round(float(np.percentile(risk[nm], p)), 1) for p in (50, 90, 95, 99)},
        "avg_prediction_latency_ms": round(latency_ms, 2),
    }
