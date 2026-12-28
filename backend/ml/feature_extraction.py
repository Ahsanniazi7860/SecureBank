"""Behavioural feature definitions, validation and vector building.

The browser (behavior-monitor.js) sends ONLY aggregated timing numbers - never key
values, typed text or form contents. This module validates those numbers on the
server and turns them into the fixed-length vector the model expects.
"""
import math

import numpy as np

# Order matters: it is the column order the model was trained with.
FEATURE_NAMES = [
    "avg_typing_interval",    # ms between key events
    "typing_variation",       # std-dev of those intervals (ms)
    "typing_speed",           # keys per second
    "avg_click_interval",     # ms between clicks
    "click_variation",        # std-dev of click intervals (ms)
    "navigation_frequency",   # page changes per minute
    "avg_page_time",          # seconds spent on a page
    "idle_ratio",             # share of the window that was idle (0-1)
    "interaction_frequency",  # interaction events per minute
]

FEATURE_LABELS = {
    "avg_typing_interval": "Average typing interval",
    "typing_variation": "Typing rhythm variation",
    "typing_speed": "Typing speed",
    "avg_click_interval": "Average click interval",
    "click_variation": "Click timing variation",
    "navigation_frequency": "Navigation frequency",
    "avg_page_time": "Time on page",
    "idle_ratio": "Idle share",
    "interaction_frequency": "Interaction frequency",
}

# (min, max) physically plausible bounds; also used to reject malformed payloads.
BOUNDS = {
    "avg_typing_interval": (5, 5000),
    "typing_variation": (0, 5000),
    "typing_speed": (0, 40),
    "avg_click_interval": (30, 120000),
    "click_variation": (0, 120000),
    "navigation_frequency": (0, 120),
    "avg_page_time": (0, 3600),
    "idle_ratio": (0, 1),
    "interaction_frequency": (0, 2000),
}

# Population medians used when a signal was not observed in a window
# (for example, no typing happened while the user only read a page).
NEUTRAL = {
    "avg_typing_interval": 230.0, "typing_variation": 130.0, "typing_speed": 3.4,
    "avg_click_interval": 3200.0, "click_variation": 2400.0, "navigation_frequency": 1.6,
    "avg_page_time": 35.0, "idle_ratio": 0.25, "interaction_frequency": 40.0,
}

MIN_TYPING_KEYS = 5
MIN_CLICKS = 3


class FeatureError(ValueError):
    """Raised when an incoming behavioural batch is malformed."""


def _num(payload, key, required=True):
    if key not in payload or payload[key] is None:
        if required:
            raise FeatureError(f"missing field: {key}")
        return None
    val = payload[key]
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise FeatureError(f"{key} must be a number")
    if not math.isfinite(val):
        raise FeatureError(f"{key} must be finite")
    return float(val)


def validate_batch(payload):
    """Validate a raw client payload and return a clean dict (raises FeatureError)."""
    if not isinstance(payload, dict):
        raise FeatureError("payload must be a JSON object")
    allowed = {"avg_typing_interval", "typing_variation", "typing_speed", "avg_click_interval",
               "click_variation", "navigation_frequency", "avg_page_time", "idle_ratio",
               "interaction_frequency", "key_count", "click_count", "window_seconds", "source"}
    unknown = set(payload) - allowed
    if unknown:
        raise FeatureError("unexpected fields: " + ", ".join(sorted(unknown)))

    clean = {
        "key_count": int(_num(payload, "key_count")),
        "click_count": int(_num(payload, "click_count")),
        "window_seconds": _num(payload, "window_seconds"),
    }
    if not 1 <= clean["window_seconds"] <= 300:
        raise FeatureError("window_seconds out of range")
    if not 0 <= clean["key_count"] <= 3000 or not 0 <= clean["click_count"] <= 3000:
        raise FeatureError("event counts out of range")

    for name in FEATURE_NAMES:
        # typing/click features are optional when that signal did not occur
        optional = name in ("avg_typing_interval", "typing_variation", "typing_speed",
                            "avg_click_interval", "click_variation")
        val = _num(payload, name, required=not optional)
        if val is not None:
            lo, hi = BOUNDS[name]
            if not lo <= val <= hi:
                raise FeatureError(f"{name} out of range ({lo}-{hi})")
        clean[name] = val
    return clean


def complete_features(clean):
    """Fill signals that were not observed with neutral values.

    Returns (feature_dict, observed_flags). A window with no typing is not 'odd';
    it simply carries no typing evidence, so we use the population median.
    """
    feats = {n: clean.get(n) for n in FEATURE_NAMES}
    typing_ok = clean["key_count"] >= MIN_TYPING_KEYS
    clicks_ok = clean["click_count"] >= MIN_CLICKS
    for n in ("avg_typing_interval", "typing_variation", "typing_speed"):
        if not typing_ok or feats[n] is None:
            feats[n] = NEUTRAL[n]
    for n in ("avg_click_interval", "click_variation"):
        if not clicks_ok or feats[n] is None:
            feats[n] = NEUTRAL[n]
    return feats, {"typing": typing_ok, "clicks": clicks_ok}


def to_vector(features):
    """dict -> numpy row in training column order."""
    return np.array([[float(features[n]) for n in FEATURE_NAMES]], dtype=float)


# Heavy-tailed, strictly positive features get log1p before scaling.
LOG_FEATURES = [n for n in FEATURE_NAMES if n != "idle_ratio"]
LOG_IDX = [FEATURE_NAMES.index(n) for n in LOG_FEATURES]


def preprocess(matrix):
    """Clip to bounds then log-transform skewed columns. Returns a new array."""
    x = np.array(matrix, dtype=float, copy=True)
    for i, n in enumerate(FEATURE_NAMES):
        lo, hi = BOUNDS[n]
        x[:, i] = np.clip(x[:, i], lo, hi)
    x[:, LOG_IDX] = np.log1p(x[:, LOG_IDX])
    return x
