# Project audit

Status of each major feature after this round. "Tested" means covered by the automated tests or clicked through in a browser on SQLite.

| Feature | Status | Notes |
|---|---|---|
| Registration, login, lockout, sessions | Working | Tested |
| Password recovery | Working, demo only | Code shown on screen. Disabled when demo codes are off, because no email provider is configured |
| Behaviour consent, revocation, deletion | Working | New. Tested |
| Behaviour scoring, risk levels, one-time code | Working | Model trained on synthetic data only |
| Transfers, bills, top-up, cards, QR, goals | Working | Step-up for single payments of PKR 100,000 or more |
| Statements, receipts, analytics, budgets, support | Working | Existing tests; not all clicked through |
| Admin console | Working | Overview, model, users, alerts, logs opened |
| MySQL | Untested | No MySQL server was available |
| Docker, Nginx, ModSecurity | Untested | Not run |
| Browser scripts in tests/e2e | Untested | Written for the earlier screens; may need updates |
| Email and SMS delivery | Not configured | Simulated |

## Known limitations
- Behaviour data comes from the browser, so an attacker can forge it or send none.
- Users who turn monitoring off get no behaviour-based protection. Large-payment verification still applies.
- The large-payment check is per payment. Several smaller payments are not added together.
- After one successful verification, large payments are allowed for 5 minutes.
- Old records are removed only when `flask --app backend.run purge-behavior` is run.
