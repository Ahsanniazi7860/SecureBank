# Machine learning: method and limitations

**Algorithm:** `IsolationForest` (300 trees, max_samples 512) from scikit-learn, with log-transform + `StandardScaler` preprocessing, saved with Joblib and loaded once by Flask.
It is *novelty detection*: it is fitted on normal samples only and scores how easily a new sample is isolated.

**Features (9):** average typing interval, typing variation, typing speed, average click interval, click variation, navigation frequency, time on page, idle ratio, interaction frequency.

**Pipeline** (`python -m backend.ml.train_model`): generate synthetic data → validate → fit on 85 % of normal rows → calibrate the 0-100 mapping on the held-out 15 % of normals and a *validation* set of anomalies →
evaluate on a **separate** test set (`dataset/testing_data.csv`, different random stream, no shared rows - asserted by a test) → write `docs/model_metrics.json`.

**Explainability:** SHAP `TreeExplainer` lists the features pushing a session towards "anomalous" (stored with each alert, shown to the admin). Falls back to standardised deviations if SHAP is unavailable.

## Limitations - please read before presenting results
1. **Synthetic data.** Normal and anomalous behaviour are drawn from distributions I defined (`synthetic_data.py`). The model has learned *my assumptions*, not real people. High scores on the synthetic test set do **not** predict real-world accuracy.
2. **Anomalies are archetypes** (bot-like, rapid navigation, hesitant, different rhythm). Real attackers and real unusual-but-legitimate behaviour (injury, new keyboard, phone vs laptop, tired user) are not represented → both false positives and false negatives are likely.
3. **Moderate anomalies are often missed** (see the test report): they overlap the tail of normal behaviour. This is a property of the data and algorithm, shown honestly rather than tuned away.
4. **No identity claim.** The system detects *unusual patterns*, never "who" is typing. A flagged session is not proof of fraud; the response is a verification request.
5. **Per-user baselines** need ≥ 12 prior low-risk batches; before that only the global model is used.
6. **Browser-only signals** (no touch pressure, accelerometer, mobile gestures); automated test tools (Playwright) type with machine-like regularity and are correctly flagged.
7. **Risk score ≠ probability.** The 0-100 value is a calibrated *scale* (anchors: normal median → 10, normal 98th percentile → 38, severe median → 90), not a fraud probability.
8. Thresholds (40/70), smoothing (α = 0.6) and weights (0.7/0.3) are prototype choices, tunable in `.env`.

To make this a real research result you would need: consented real behavioural data, per-user enrolment, a labelled evaluation protocol, and fairness/accessibility analysis.
