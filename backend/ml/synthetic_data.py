"""Synthetic behavioural data generator (CLEARLY SYNTHETIC - see docs/ML_LIMITATIONS.md).

Normal samples come from broad, human-plausible distributions. Anomalies are created
by pulling a normal sample towards one of four unusual behaviour archetypes:

* bot_like      - extremely fast, extremely regular typing/clicking, rapid navigation
* rapid_nav     - scanning through many pages quickly
* hesitant      - very slow, very idle, erratic interaction
* different_rhythm - a typing/click rhythm far from typical users

``severity`` controls how far the sample is pulled (t): moderate 0.30-0.55, severe 0.85-1.0.
The real world is messier; these numbers are only for a prototype demonstration.
"""
import numpy as np
import pandas as pd

from .feature_extraction import BOUNDS, FEATURE_NAMES

ARCHETYPES = ["bot_like", "rapid_nav", "hesitant", "different_rhythm"]


def sample_normal(n, rng):
    typ = rng.lognormal(np.log(230), 0.30, n).clip(90, 800)
    clk = rng.lognormal(np.log(3200), 0.45, n).clip(600, 25000)
    nav = rng.lognormal(np.log(1.6), 0.5, n).clip(0.1, 7)
    idle = rng.beta(2, 6, n)
    data = {
        "avg_typing_interval": typ,
        "typing_variation": typ * rng.uniform(0.35, 0.85, n),
        "typing_speed": 1000 / typ * rng.uniform(0.55, 0.95, n),
        "avg_click_interval": clk,
        "click_variation": clk * rng.uniform(0.4, 1.1, n),
        "navigation_frequency": nav,
        "avg_page_time": (60 / nav * rng.uniform(0.5, 1.1, n)).clip(5, 300),
        "idle_ratio": idle,
        "interaction_frequency": rng.lognormal(np.log(42), 0.45, n).clip(6, 140) * (1 - idle) / 0.75,
    }
    return pd.DataFrame(data)[FEATURE_NAMES]


def _extreme(archetype, n, rng):
    """The 'fully unusual' target for an archetype."""
    u = rng.uniform
    base = sample_normal(n, rng)  # start from normal so unrelated features stay plausible
    if archetype == "bot_like":
        ti = u(25, 75, n)
        base["avg_typing_interval"] = ti
        base["typing_variation"] = ti * u(0.02, 0.1, n)
        base["typing_speed"] = 1000 / ti * u(0.9, 1.0, n)
        ci = u(120, 500, n)
        base["avg_click_interval"] = ci
        base["click_variation"] = ci * u(0.02, 0.15, n)
        base["navigation_frequency"] = u(8, 25, n)
        base["avg_page_time"] = u(1, 5, n)
        base["idle_ratio"] = u(0, 0.05, n)
        base["interaction_frequency"] = u(200, 600, n)
    elif archetype == "rapid_nav":
        base["navigation_frequency"] = u(6, 18, n)
        base["avg_page_time"] = u(2, 8, n)
        base["avg_click_interval"] = u(300, 900, n)
        base["click_variation"] = base["avg_click_interval"] * u(0.1, 0.4, n)
        base["interaction_frequency"] = u(120, 300, n)
        base["idle_ratio"] = u(0, 0.1, n)
    elif archetype == "hesitant":
        ti = u(550, 1400, n)
        base["avg_typing_interval"] = ti
        base["typing_variation"] = ti * u(1.2, 2.2, n)
        base["typing_speed"] = 1000 / ti * u(0.4, 0.7, n)
        base["avg_click_interval"] = u(9000, 30000, n)
        base["click_variation"] = base["avg_click_interval"] * u(1.0, 1.6, n)
        base["idle_ratio"] = u(0.65, 0.95, n)
        base["navigation_frequency"] = u(0.1, 0.3, n)
        base["avg_page_time"] = u(150, 600, n)
        base["interaction_frequency"] = u(2, 10, n)
    else:  # different_rhythm
        fast = rng.random(n) < 0.5
        ti = np.where(fast, u(60, 100, n), u(400, 650, n))
        base["avg_typing_interval"] = ti
        base["typing_variation"] = ti * np.where(fast, u(0.08, 0.2, n), u(1.0, 1.6, n))
        base["typing_speed"] = 1000 / ti * u(0.7, 1.0, n)
        base["avg_click_interval"] = np.where(fast, u(500, 1000, n), u(8000, 16000, n))
        base["click_variation"] = base["avg_click_interval"] * np.where(fast, u(0.1, 0.3, n), u(1.0, 1.6, n))
        base["navigation_frequency"] = np.where(fast, u(5, 10, n), u(0.1, 0.4, n))
    return base[FEATURE_NAMES]


def sample_anomalies(n, severity, rng):
    """Anomalous samples. severity: 'moderate' or 'severe'."""
    lo, hi = (0.30, 0.55) if severity == "moderate" else (0.85, 1.0)
    kinds = rng.choice(ARCHETYPES, n)
    out = []
    for kind in ARCHETYPES:
        k = int((kinds == kind).sum())
        if not k:
            continue
        normal = sample_normal(k, rng)
        extreme = _extreme(kind, k, rng)
        t = rng.uniform(lo, hi, (k, 1))
        mixed = normal.copy()
        for c in FEATURE_NAMES:
            a, b = normal[c].to_numpy(), extreme[c].to_numpy()
            if c == "idle_ratio":
                mixed[c] = a + t[:, 0] * (b - a)
            else:  # interpolate in log space so ratios shift smoothly
                mixed[c] = np.exp(np.log(a + 1e-6) + t[:, 0] * (np.log(b + 1e-6) - np.log(a + 1e-6)))
        mixed["scenario"] = kind
        out.append(mixed)
    df = pd.concat(out, ignore_index=True).sample(frac=1, random_state=int(rng.integers(1e6)))
    return _clip(df.reset_index(drop=True))


def _clip(df):
    for c in FEATURE_NAMES:
        lo, hi = BOUNDS[c]
        df[c] = df[c].clip(lo, hi)
    return df


def build_datasets(seed=42, n_train_normal=6000, n_val_anom=400, n_test_normal=2500, n_test_each=600):
    """Return (training_df, testing_df).

    training_df: split='train' normal rows (used to fit) + split='validation' anomalies
                 (used ONLY to calibrate the 0-100 mapping, never to fit the model).
    testing_df : completely separate normal + moderate + severe samples.
    """
    rng = np.random.default_rng(seed)
    tr = sample_normal(n_train_normal, rng)
    tr["label"], tr["scenario"], tr["split"] = 0, "normal", "train"
    va_mod = sample_anomalies(n_val_anom // 2, "moderate", rng)
    va_sev = sample_anomalies(n_val_anom // 2, "severe", rng)
    va_mod["severity"], va_sev["severity"] = "moderate", "severe"
    va = pd.concat([va_mod, va_sev], ignore_index=True)
    va["label"], va["split"] = 1, "validation"
    tr["severity"] = "none"
    training = pd.concat([tr, va], ignore_index=True)

    rng_t = np.random.default_rng(seed + 1000)  # different stream => separate test data
    te = sample_normal(n_test_normal, rng_t)
    te["label"], te["scenario"], te["severity"] = 0, "normal", "none"
    t_mod = sample_anomalies(n_test_each, "moderate", rng_t)
    t_sev = sample_anomalies(n_test_each, "severe", rng_t)
    t_mod["severity"], t_sev["severity"] = "moderate", "severe"
    ta = pd.concat([t_mod, t_sev], ignore_index=True)
    ta["label"] = 1
    testing = pd.concat([te, ta], ignore_index=True)
    return training, testing


def sample_for_simulator(kind, rng=None):
    """One feature dict for the in-app behaviour simulator (demo tool)."""
    rng = rng or np.random.default_rng()
    if kind == "normal":
        row = sample_normal(1, rng).iloc[0]
    elif kind == "moderate":
        row = sample_anomalies(1, "moderate", rng).iloc[0]
    else:
        row = sample_anomalies(1, "severe", rng).iloc[0]
    return {c: float(row[c]) for c in FEATURE_NAMES}
