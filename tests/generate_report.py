"""Run the pytest suite and write docs/TEST_REPORT.md from the REAL results.

    python -m tests.generate_report

Nothing in the report is hand-written: counts come from pytest's JUnit XML and the model metrics
come from docs/model_metrics.json (produced by backend/ml/train_model.py on the synthetic test set).
"""
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
XML = ROOT / "docs" / "junit.xml"

AREAS = [
    ("test_auth.py", "Registration, login/logout, lockout, session handling"),
    ("test_authorization.py", "Role-based access control (Scenario 4) and object-level access"),
    ("test_behavior_and_risk.py", "Behavioural collection, ML predictions, risk classification (Scenarios 1-3)"),
    ("test_verification_and_banking.py", "Adaptive verification, high-risk restrictions, simulated banking, ledger integrity"),
    ("test_security_controls.py", "Headers, CSRF, rate limits (Scenario 5), malicious input (Scenario 6), admin, database"),
]


def main():
    t0 = datetime.now(timezone.utc)
    proc = subprocess.run([sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider", f"--junitxml={XML}"],
                          cwd=ROOT, capture_output=True, text=True)
    root = ET.parse(XML).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    per = defaultdict(lambda: [0, 0, 0])      # passed, failed, skipped
    for tc in suite.iter("testcase"):
        f = tc.get("classname", "").split(".")[-1] + ".py"
        bad = tc.find("failure") is not None or tc.find("error") is not None
        skip = tc.find("skipped") is not None
        per[f][1 if bad else 2 if skip else 0] += 1
    total = [sum(v[i] for v in per.values()) for i in range(3)]
    m = json.loads((ROOT / "docs" / "model_metrics.json").read_text())
    cm = m["confusion_matrix"]

    L = ["# Test report", "",
         f"Generated {t0:%Y-%m-%d %H:%M} UTC by `python -m tests.generate_report`. Suite duration: {suite.get('time')} s.", "",
         "## 1. Functional tests (pytest)", "", f"**{total[0]} passed, {total[1]} failed, {total[2]} skipped** ({sum(total)} total).", "",
         "| Test module | What it covers | Passed | Failed |", "|---|---|---:|---:|"]
    for f, desc in AREAS:
        L.append(f"| `{f}` | {desc} | {per[f][0]} | {per[f][1]} |")
    L += ["", "### Required scenarios", "",
          "| Scenario | Test(s) |", "|---|---|",
          "| 1. Normal behaviour generally stays low | `test_scenario1_normal_behaviour_generally_stays_low` (20 simulated sessions, >=85% finish LOW, none reach HIGH) |",
          "| 2. Moderately unusual behaviour -> verification | `test_scenario2_moderate_anomaly_triggers_verification_not_lockout` |",
          "| 3. Strongly anomalous behaviour -> high-risk response | `test_scenario3_strong_anomaly_triggers_high_risk_restriction`, `test_high_risk_blocks_sensitive_actions_with_423` |",
          "| 4. Unauthorised users cannot reach admin | `test_authorization.py` (20 admin routes x anonymous/regular user) |",
          "| 5. Repeated logins are rate-limited | `test_scenario5_repeated_login_attempts_are_rate_limited` (5 allowed, then HTTP 429) |",
          "| 6. Invalid / malicious requests handled safely | SQL injection, stored XSS, path traversal, bad JSON/parameters in `test_security_controls.py` |", "",
          "## 2. Model evaluation (separate test set, SYNTHETIC data)", "",
          f"> {m['data_note']}", "",
          f"Test set: {m['test_samples']} samples ({m['normal_samples']} normal, {m['anomalous_samples']} anomalous). A sample is *flagged* when model risk >= {m['threshold_medium']:.0f} (the medium threshold).", "",
          "| Metric | Value |", "|---|---:|",
          f"| Accuracy | {m['accuracy']:.4f} |", f"| Precision | {m['precision']:.4f} |", f"| Recall | {m['recall']:.4f} |",
          f"| F1-score | {m['f1_score']:.4f} |", f"| False-positive rate | {m['false_positive_rate']:.4f} |",
          f"| False-negative rate | {m['false_negative_rate']:.4f} |", f"| ROC AUC | {m['roc_auc']:.4f} |",
          f"| Mean prediction time (single sample) | {m['avg_prediction_latency_ms']} ms |", "",
          "| | Predicted normal | Predicted flagged |", "|---|---:|---:|",
          f"| **Actually normal** | {cm['tn']} (TN) | {cm['fp']} (FP) |", f"| **Actually anomalous** | {cm['fn']} (FN) | {cm['tp']} (TP) |", "",
          "### Detection rate by severity", "", "| Severity | Samples | Flagged (>= medium) | High (>= high) | Mean risk |", "|---|---:|---:|---:|---:|"]
    for k, v in m["per_severity"].items():
        L.append(f"| {k} | {v['samples']} | {v['detection_rate_medium']:.1%} | {v['detection_rate_high']:.1%} | {v['mean_risk']} |")
    L += ["", "### Detection rate by behaviour archetype", "", "| Archetype | Flagged |", "|---|---:|"]
    for k, v in m["per_archetype_detection"].items():
        L.append(f"| {k.replace('_', ' ')} | {v:.1%} |")
    L += ["", "**Reading these numbers honestly:** severe (bot-like) behaviour is detected reliably, but *moderate* deviations overlap the tail of normal "
          "behaviour, so a large share is missed. That is expected for an unsupervised detector and for deliberately subtle synthetic anomalies. "
          "Results on real users would differ; see `docs/ML_LIMITATIONS.md`.", "",
          "## 3. Browser end-to-end checks", "",
          "`tests/e2e/*.py` drive headless Chromium against the running app (banking flows, the real behaviour monitor, the high-risk -> OTP -> recovery loop, "
          "the admin console). They are run manually (see `tests/e2e/README.md`) and are not part of the counts above.", ""]
    (ROOT / "docs" / "TEST_REPORT.md").write_text("\n".join(L))
    print(f"pytest: {total[0]} passed, {total[1]} failed, {total[2]} skipped -> docs/TEST_REPORT.md")
    if total[1]:
        print(proc.stdout[-3000:])
        sys.exit(1)


if __name__ == "__main__":
    main()
