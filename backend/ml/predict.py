"""Load the saved Isolation Forest and score incoming behavioural feature batches.

The model is loaded ONCE (lazily) and reused - it is never retrained on a user request.
"""
import os
import threading

import joblib
import numpy as np

from .feature_extraction import FEATURE_LABELS, FEATURE_NAMES, preprocess, to_vector


class ModelNotFound(RuntimeError):
    pass


class AnomalyDetector:
    def __init__(self, path):
        if not os.path.exists(path):
            raise ModelNotFound(
                f"Model file not found at {path}. Train it with: python -m backend.ml.train_model")
        bundle = joblib.load(path)
        self.model = bundle["model"]
        self.scaler = bundle["scaler"]
        self.anchors = bundle["calibration"]["anchors"]   # [[raw, risk], ...]
        self.info = bundle["info"]
        self._explainer = None
        self._lock = threading.Lock()
        # Importing SHAP and building the explainer takes ~2 s. Do it in the background so the
        # first real alert is not slow.
        threading.Thread(target=self._warm_explainer, daemon=True).start()

    def _warm_explainer(self):
        try:
            with self._lock:
                if self._explainer is None:
                    import shap
                    self._explainer = shap.TreeExplainer(self.model)
        except Exception:
            pass        # explain() falls back to z-score contributions

    # -- scoring ---------------------------------------------------------------
    def _scaled(self, features):
        return self.scaler.transform(preprocess(to_vector(features)))

    def raw_score(self, features):
        """Higher = more unusual (negated sklearn decision_function)."""
        return float(-self.model.decision_function(self._scaled(features))[0])

    def raw_to_risk(self, raw):
        xs, ys = zip(*self.anchors)
        return float(np.clip(np.interp(raw, xs, ys), 0, 100))

    def predict(self, features, explain=False):
        """Return dict(raw_score, ml_risk, is_anomaly[, explanation])."""
        scaled = self._scaled(features)
        raw = float(-self.model.decision_function(scaled)[0])
        result = {"raw_score": raw, "ml_risk": self.raw_to_risk(raw),
                  "is_anomaly": bool(self.model.predict(scaled)[0] == -1)}
        if explain:
            result["explanation"] = self.explain(scaled, features)
        return result

    # -- explainability (SHAP) --------------------------------------------------
    def explain(self, scaled, features, top=3):
        """Top features pushing this sample towards 'anomalous'.

        Uses SHAP TreeExplainer on the Isolation Forest. If SHAP is unavailable or fails,
        falls back to the absolute standardised deviation of each feature.
        """
        method, contrib = "shap", None
        try:
            with self._lock:
                if self._explainer is None:
                    import shap
                    self._explainer = shap.TreeExplainer(self.model)
            vals = np.asarray(self._explainer.shap_values(scaled)).reshape(-1)
            # IsolationForest decision_function: lower => more anomalous, so negative SHAP
            # values push towards anomaly. Flip the sign so positive = "more unusual".
            contrib = -vals
        except Exception:
            method = "z-score"
            contrib = np.abs(scaled.reshape(-1))
        order = np.argsort(contrib)[::-1][:top]
        return {
            "method": method,
            "top_features": [
                {"feature": FEATURE_NAMES[i], "label": FEATURE_LABELS[FEATURE_NAMES[i]],
                 "value": round(float(features[FEATURE_NAMES[i]]), 2),
                 "impact": round(float(contrib[i]), 4)}
                for i in order if contrib[i] > 0
            ],
        }


_detector = None
_load_lock = threading.Lock()


def get_detector(path, auto_train=True):
    """Singleton accessor. If the artefact is missing (first run) it trains once."""
    global _detector
    if _detector is None:
        with _load_lock:
            if _detector is None:
                if not os.path.exists(path) and auto_train:
                    from .train_model import train
                    train(verbose=False)
                _detector = AnomalyDetector(path)
    return _detector


def reset_detector():
    global _detector
    _detector = None
