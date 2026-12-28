"""Risk assessment engine (kept separate from ML and from the web layer).

Inputs : ML risk (0-100), deviation from the user's own baseline, simple rules.
Output : a smoothed 0-100 prototype risk score, a category and a security response.

IMPORTANT: the score is a prototype indicator, NOT a calibrated fraud probability.
"""
import math

from ..ml.feature_extraction import FEATURE_LABELS, FEATURE_NAMES

LOG_TIMED = {"avg_typing_interval", "typing_variation", "avg_click_interval", "click_variation",
             "avg_page_time", "interaction_frequency", "navigation_frequency", "typing_speed"}

RESPONSES = {
    "low":    {"response": "allow", "label": "Normal access",
               "message": "Your session looks normal."},
    "medium": {"response": "warn_and_verify", "label": "Verification requested",
               "message": "Your activity looks different from usual. Please verify to continue with sensitive actions."},
    "high":   {"response": "restrict_and_verify", "label": "Sensitive actions restricted",
               "message": "Unusual activity detected. Sensitive actions are paused until you verify it is you."},
}
ANOMALY_STATUS = {"low": "normal", "medium": "suspicious", "high": "anomalous"}


class RiskEngine:
    def __init__(self, medium=40.0, high=70.0, alpha=0.6):
        if not 0 < medium < high <= 100:
            raise ValueError("thresholds must satisfy 0 < medium < high <= 100")
        self.medium, self.high, self.alpha = medium, high, alpha

    def categorize(self, score):
        return "high" if score >= self.high else "medium" if score >= self.medium else "low"

    # -- deviation from the user's own history -----------------------------------
    @staticmethod
    def _z(feature, value, mean, std):
        if feature in LOG_TIMED:
            value, mean = math.log1p(value), math.log1p(mean)
            std = max(std, 0.15)           # std passed in already on log scale
        else:
            std = max(std, 0.08)
        return abs(value - mean) / std

    def deviation_risk(self, features, baseline, observed):
        """baseline: {feature: (mean_log_or_raw, std)}; returns (risk 0-100, details)."""
        if not baseline:
            return None, []
        scored = []
        for name in FEATURE_NAMES:
            if name not in baseline:
                continue
            if name.startswith(("avg_typing", "typing_")) and not observed["typing"]:
                continue
            if name in ("avg_click_interval", "click_variation") and not observed["clicks"]:
                continue
            mean, std = baseline[name]
            z = self._z(name, features[name], mean, std)
            scored.append((z, name))
        if not scored:
            return None, []
        scored.sort(reverse=True)
        top = scored[:2]

        def z_to_risk(z):        # <=2 sigma: 0, 4 sigma: 60, >=6 sigma: 100
            return 0 if z <= 2 else 30 * (z - 2) if z <= 4 else min(100, 60 + 20 * (z - 4))
        risk = sum(z_to_risk(z) for z, _ in top) / len(top)
        return risk, [{"feature": n, "label": FEATURE_LABELS[n], "z": round(z, 1)} for z, n in top if z > 2]

    @staticmethod
    def rule_flags(features, clean):
        """Hard-coded sanity rules for obviously non-human patterns. Returns (bonus, reasons)."""
        bonus, why = 0, []
        if clean["key_count"] >= 15 and features["typing_variation"] < 12 and features["avg_typing_interval"] < 90:
            bonus += 12
            why.append("machine-like typing regularity")
        if features["typing_speed"] > 14:
            bonus += 8
            why.append("typing speed beyond human range")
        if clean["click_count"] >= 8 and features["avg_click_interval"] < 250:
            bonus += 8
            why.append("extremely rapid clicking")
        return bonus, why

    def combine(self, ml_risk, dev_risk, bonus=0):
        base = ml_risk if dev_risk is None else 0.7 * ml_risk + 0.3 * dev_risk
        return max(0.0, min(100.0, base + bonus))

    def smooth(self, previous, current):
        return self.alpha * current + (1 - self.alpha) * previous

    def decide(self, category):
        r = dict(RESPONSES[category])
        r["category"] = category
        r["anomaly_status"] = ANOMALY_STATUS[category]
        r["verification_required"] = category in ("medium", "high")
        r["restricted"] = category == "high"
        return r
