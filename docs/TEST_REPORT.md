# Test report

Generated 2026-11-28 09:47 UTC by `python -m tests.generate_report`. Suite duration: 90.701 s.

## 1. Functional tests (pytest)

**149 passed, 0 failed, 0 skipped** (149 total).

| Test module | What it covers | Passed | Failed |
|---|---|---:|---:|
| `test_auth.py` | Registration, login/logout, lockout, session handling | 16 | 0 |
| `test_authorization.py` | Role-based access control (Scenario 4) and object-level access | 35 | 0 |
| `test_behavior_and_risk.py` | Behavioural collection, ML predictions, risk classification (Scenarios 1-3) | 29 | 0 |
| `test_verification_and_banking.py` | Adaptive verification, high-risk restrictions, simulated banking, ledger integrity | 33 | 0 |
| `test_security_controls.py` | Headers, CSRF, rate limits (Scenario 5), malicious input (Scenario 6), admin, database | 36 | 0 |

### Required scenarios

| Scenario | Test(s) |
|---|---|
| 1. Normal behaviour generally stays low | `test_scenario1_normal_behaviour_generally_stays_low` (20 simulated sessions, >=85% finish LOW, none reach HIGH) |
| 2. Moderately unusual behaviour -> verification | `test_scenario2_moderate_anomaly_triggers_verification_not_lockout` |
| 3. Strongly anomalous behaviour -> high-risk response | `test_scenario3_strong_anomaly_triggers_high_risk_restriction`, `test_high_risk_blocks_sensitive_actions_with_423` |
| 4. Unauthorised users cannot reach admin | `test_authorization.py` (20 admin routes x anonymous/regular user) |
| 5. Repeated logins are rate-limited | `test_scenario5_repeated_login_attempts_are_rate_limited` (5 allowed, then HTTP 429) |
| 6. Invalid / malicious requests handled safely | SQL injection, stored XSS, path traversal, bad JSON/parameters in `test_security_controls.py` |

## 2. Model evaluation (separate test set, SYNTHETIC data)

> All metrics are computed on SYNTHETIC test data produced by backend/ml/synthetic_data.py. They do not predict real-world accuracy.

Test set: 3700 samples (2500 normal, 1200 anomalous). A sample is *flagged* when model risk >= 40 (the medium threshold).

| Metric | Value |
|---|---:|
| Accuracy | 0.9176 |
| Precision | 0.9409 |
| Recall | 0.7958 |
| F1-score | 0.8623 |
| False-positive rate | 0.0240 |
| False-negative rate | 0.2042 |
| ROC AUC | 0.9604 |
| Mean prediction time (single sample) | 21.12 ms |

| | Predicted normal | Predicted flagged |
|---|---:|---:|
| **Actually normal** | 2440 (TN) | 60 (FP) |
| **Actually anomalous** | 245 (FN) | 955 (TP) |

### Detection rate by severity

| Severity | Samples | Flagged (>= medium) | High (>= high) | Mean risk |
|---|---:|---:|---:|---:|
| moderate | 600 | 59.2% | 26.0% | 49.8 |
| severe | 600 | 100.0% | 93.5% | 87.6 |

### Detection rate by behaviour archetype

| Archetype | Flagged |
|---|---:|
| bot like | 98.6% |
| different rhythm | 67.2% |
| hesitant | 91.8% |
| rapid nav | 63.4% |

**Reading these numbers honestly:** severe (bot-like) behaviour is detected reliably, but *moderate* deviations overlap the tail of normal behaviour, so a large share is missed. That is expected for an unsupervised detector and for deliberately subtle synthetic anomalies. Results on real users would differ; see `docs/ML_LIMITATIONS.md`.

## 3. Browser end-to-end checks

`tests/e2e/*.py` drive headless Chromium against the running app (banking flows, the real behaviour monitor, the high-risk -> OTP -> recovery loop, the admin console). They are run manually (see `tests/e2e/README.md`) and are not part of the counts above.
