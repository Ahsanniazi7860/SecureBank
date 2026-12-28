# Browser end-to-end tests (optional)

These drive a real headless Chromium against the running app. They complement the pytest suite (`tests/test_*.py`).

```bash
pip install -r requirements-dev.txt && python -m playwright install chromium
python -m backend.seed --reset          # fresh demo data
python -m backend.run                   # terminal 1
python tests/e2e/e2e_banking_flows.py   # terminal 2: transfers, bills, top-up, QR, cards, goals, PDF
python tests/e2e/e2e_behavior_and_security.py   # real behaviour monitor + high-risk -> OTP -> recovery
python tests/e2e/e2e_admin_console.py   # admin dashboard, tables, filters, event details, audited actions
```
Each prints `PASS`/`FAIL` per check. The tests change demo data, so re-seed between runs.
