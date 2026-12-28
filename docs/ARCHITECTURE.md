# Architecture

```
 Browser ──HTTP──▶ [ Nginx + ModSecurity (OWASP CRS) ]  ◀── separate WAF layer (deployment/)
   │                          │
   │ behavior-monitor.js      ▼
   │ (timing numbers only)   Flask app (gunicorn)
   │                          ├─ routes/      main · auth · banking · security · admin
   └── POST /api/behavior ──▶ ├─ services/    behavior_monitor → risk_engine → verification
                              ├─ ml/          predict (Isolation Forest + SHAP)
                              └─ models/      SQLAlchemy ──▶ MySQL
```

## Request flow for continuous authentication
1. **Collect** (`behavior-monitor.js`): key-gap, click-gap, navigation, idle and interaction statistics for a ~15 s window. Password/PIN/OTP fields are ignored; key identities are never read.
2. **Send**: `POST /api/behavior` with CSRF header; authenticated, rate-limited (40/min), validated server-side (`feature_extraction.validate_batch` rejects unknown fields, out-of-range numbers, anything that is not numeric).
3. **Score** (`behavior_monitor.process_batch`): the session row is locked and re-read; missing signals are imputed neutrally; the Isolation Forest gives a raw score mapped to 0-100 by a calibration curve learned from validation data.
4. **Assess** (`risk_engine`): `0.7 × ML risk + 0.3 × deviation from the user's own history` (when ≥12 prior low-risk records exist) + small rule bonuses (machine-like typing) → exponential smoothing (α = 0.6) → category by thresholds 40 / 70.
5. **Respond**: category stored on the session. `security_clearance` (utils/decorators.py) gates every sensitive endpoint: 403 `verification_required` (medium) or 423 `high_risk_restricted` (high) until the one-time code is verified. State is *sticky*: normal behaviour afterwards cannot clear it; only verification can.
6. **Record**: `behavioral_records` (every batch), `security_events` (escalations, verification results), `verification_records`. SHAP top features are stored with each escalation for the admin.

## Where each requirement lives
| Requirement | Location |
|---|---|
| Tables | `backend/models/*`, generated `database/schema.sql` |
| Feature extraction / training / evaluation / prediction | `backend/ml/` |
| Risk assessment engine | `backend/services/risk_engine.py` |
| Adaptive responses | `backend/services/behavior_monitor.py`, `verification.py`, `utils/decorators.py` |
| Banking logic | `backend/services/banking_service.py` |
| Admin | `backend/routes/admin.py`, `frontend/templates/admin/` |
| Design system | `frontend/static/css/securebank.css` (tokens: navy `#04172F`, `#062B52`, blue `#087DAB`, teal `#00D6B5`) |

## Design decisions
* **Session state lives in the database** (not only the cookie) so an administrator can terminate a session and risk survives restarts.
* **Ownership checks on every object** (`get_account`, filtered queries) prevent access to other users' accounts or receipts (404).
* **Money**: `Numeric(14,2)` / `Decimal`, `SELECT … FOR UPDATE` on accounts, CHECK constraint `balance >= 0`, and a ledger test proving `credits − debits = balance`.
* **Alpine.js CSP build** is used so the Content-Security-Policy can forbid `unsafe-eval`; HTMX is configured with `allowEval:false`.

## Additions
- `backend/routes/banking/`: one module per customer area, all on the `banking` blueprint (endpoint names unchanged).
- `services/consent_service.py`: consent, deletion and retention. `/api/behavior` and the simulator check it.
- `services/password_reset.py`: hashed, expiring, single-use codes with an attempt limit.
- New tables: `behavior_consents`, `behavior_deletion_requests`, `password_resets`.
