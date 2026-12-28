"""Train, calibrate, evaluate and save the Isolation Forest.

Run from the project root:

    python -m backend.ml.train_model

Steps: generate synthetic datasets -> preprocess -> fit on NORMAL rows only (novelty
detection) -> calibrate a 0-100 risk mapping on held-out normals + validation anomalies ->
evaluate on the separate test set -> save model (Joblib) + metrics JSON.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.ml.feature_extraction import FEATURE_NAMES, preprocess          # noqa: E402
from backend.ml.model_evaluation import evaluate                              # noqa: E402
from backend.ml.predict import AnomalyDetector, reset_detector                # noqa: E402
from backend.ml.synthetic_data import build_datasets                          # noqa: E402

MODEL_PATH = ROOT / "backend" / "ml" / "artifacts" / "isolation_forest.joblib"
METRICS_PATH = ROOT / "docs" / "model_metrics.json"
DATASET_DIR = ROOT / "dataset"


def train(seed=42, verbose=True, medium=40.0, high=70.0):
    log = print if verbose else (lambda *a, **k: None)
    log("1/6 Generating synthetic datasets ...")
    training, testing = build_datasets(seed)
    DATASET_DIR.mkdir(exist_ok=True)
    training.to_csv(DATASET_DIR / "training_data.csv", index=False)
    testing.to_csv(DATASET_DIR / "testing_data.csv", index=False)

    log("2/6 Validating dataset ...")
    assert not training[FEATURE_NAMES].isna().any().any(), "NaN in training features"
    assert not testing[FEATURE_NAMES].isna().any().any(), "NaN in testing features"

    normals = training[training["split"] == "train"]
    fit_df = normals.sample(frac=0.85, random_state=seed)
    calib_df = normals.drop(fit_df.index)                       # held-out normals
    val_sev = training[(training["split"] == "validation") & (training["severity"] == "severe")]

    log("3/6 Preprocessing and training Isolation Forest ...")
    scaler = StandardScaler().fit(preprocess(fit_df[FEATURE_NAMES].to_numpy()))
    model = IsolationForest(n_estimators=300, max_samples=512, contamination="auto",
                            random_state=seed, n_jobs=-1)
    model.fit(scaler.transform(preprocess(fit_df[FEATURE_NAMES].to_numpy())))

    def raw(df):
        return -model.decision_function(scaler.transform(preprocess(df[FEATURE_NAMES].to_numpy())))

    log("4/6 Calibrating the 0-100 risk mapping ...")
    rn, rs = raw(calib_df), raw(val_sev)
    p01, p50, p98 = np.percentile(rn, [1, 50, 98])
    sev_med = float(np.median(rs))
    top = sev_med + 0.35 * (sev_med - p98)
    pts = [(p01 - 0.02, 0), (p01, 2), (p50, 10), (p98, 38), (sev_med, 90), (top, 100)]
    anchors = []
    for x, y in pts:                          # enforce strictly increasing x
        if not anchors or x > anchors[-1][0]:
            anchors.append([float(x), float(y)])

    info = {
        "algorithm": "IsolationForest", "n_estimators": 300, "max_samples": 512, "seed": seed,
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "train_samples": int(len(fit_df)), "features": FEATURE_NAMES,
        "data_source": "SYNTHETIC (see docs/ML_LIMITATIONS.md)",
    }
    bundle = {"model": model, "scaler": scaler, "calibration": {"anchors": anchors}, "info": info}
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, MODEL_PATH)
    log(f"5/6 Saved model -> {MODEL_PATH}")

    log("6/6 Evaluating on the separate test set ...")
    reset_detector()
    metrics = evaluate(AnomalyDetector(str(MODEL_PATH)), testing, medium, high)
    metrics["generated_at"] = info["trained_at"]
    metrics["data_note"] = ("All metrics are computed on SYNTHETIC test data produced by "
                            "backend/ml/synthetic_data.py. They do not predict real-world accuracy.")
    METRICS_PATH.parent.mkdir(exist_ok=True)
    METRICS_PATH.write_text(json.dumps(metrics, indent=2))
    if verbose:
        cm = metrics["confusion_matrix"]
        print(f"   accuracy={metrics['accuracy']}  precision={metrics['precision']}  "
              f"recall={metrics['recall']}  f1={metrics['f1_score']}  auc={metrics['roc_auc']}")
        print(f"   FPR={metrics['false_positive_rate']}  FNR={metrics['false_negative_rate']}  "
              f"latency={metrics['avg_prediction_latency_ms']} ms  confusion={cm}")
        print(f"   per severity: {metrics['per_severity']}")
        print(f"   per archetype: {metrics['per_archetype_detection']}")
    return metrics


if __name__ == "__main__":
    train()
