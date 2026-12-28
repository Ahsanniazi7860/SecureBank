# SecureBank
**Enhancing Mobile Banking Security through Behavior-Based Continuous Authentication**
BS Computer Science, Semester 5 project · Flask · MySQL · scikit-learn · Tabler/Bootstrap 5

> ⚠️ **Academic simulation.** SecureBank is *not* a real bank. Every balance, transfer, bill, card and QR payment is simulated in PKR.
> It never connects to banks, payment gateways, mobile operators or utilities, and never collects real passwords, PINs or card data.

![Dashboard](docs/screenshots/03_dashboard.png)

## What it does
A signed-in customer is watched, *only by timing patterns*, while they use the app. A browser module measures typing intervals, click timing,
navigation and idle time, and sends small aggregated batches to Flask. An **Isolation Forest** scores each batch, a **risk engine** turns that
into a 0-100 prototype score, and the app responds:

| Risk | Score | Response |
|---|---|---|
| Low | < 40 | Normal access |
| Medium | 40-69 | Warning; one-time code required before sensitive actions |
| High | ≥ 70 | Sensitive actions locked (HTTP 423) until verified; alert recorded; recovery by one-time code |

Thresholds are configurable (`.env`). An unusual pattern is **not proof of fraud**, and the score is **not a calibrated probability**.

## Features
**Customer app (all simulated):** accounts, balances, monthly + mini statements, **PDF statement download** · transfers between own accounts, same-bank
and simulated interbank (fee), beneficiaries, PIN confirmation, receipts · bill payments (electricity, gas, water, internet, education, postpaid) ·
virtual debit card (freeze, deactivate, daily limit, online on/off, enforced) · personal QR + simulated scanner · mobile top-up (Jazz, Zong, Ufone, Telenor) ·
spending analytics, budgets, savings goals · profile, password, e-mail change with simulated verification, sessions, login history, log out everywhere ·
notifications (HTMX), complaints and help.
**Admin SOC console:** KPIs, 5 Chart.js charts, user management, active sessions (terminate), security alerts with SHAP explanations, risk history,
behavioural records, verification records, transactions, model performance, system activity log. Admin actions are audited.
**Security:** Werkzeug password hashing, Flask-Login, role-based access, CSRF (Flask-WTF), rate limits (Flask-Limiter), secure headers + CSP (Flask-Talisman),
parameterised queries, input validation, account lockout, idle session timeout, Nginx + OWASP ModSecurity/CRS configuration (Docker).

## Quick start (Visual Studio Code)
Requirements: **Python 3.11+**, **MySQL 8.0+** (or MariaDB 10.5+). Open the `SecureBank_AI` folder in VS Code, then open a terminal (`Ctrl+\``).

```powershell
# 1. virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1            # macOS/Linux:  source .venv/bin/activate

# 2. dependencies
pip install -r requirements.txt

# 3. configuration
copy .env.example .env                # macOS/Linux:  cp .env.example .env
#    edit .env: set SECRET_KEY and DATABASE_URL (see docs/DATABASE_SETUP.md)

# 4. database (creates the securebank_ai schema)
mysql -u root -p < database/schema.sql

# 5. demo data (users, history, scored behaviour) - DEVELOPMENT ONLY
#    first set APP_ENV=development and SEED_DEMO=1 in .env
python -m backend.seed

# 6. run
python -m backend.run                 # open http://127.0.0.1:5000
```
The trained model ships in `backend/ml/artifacts/`. To retrain and regenerate datasets + metrics: `python -m backend.ml.train_model`.
In VS Code you can also press **F5** after adding a launch config running module `backend.run`.

**Demo logins (development only, created by the seed script):**

| Role | Username | Password | Transaction PIN |
|---|---|---|---|
| Customer | `demo` | `Demo@12345` | `1234` |
| Admin | `admin` | `Admin@12345` | - |

Never use these outside local development. You can also register your own account (you get two simulated accounts and a virtual card).

> No MySQL handy? For a quick look only: `set DATABASE_URL=sqlite:///securebank.db` (PowerShell: `$env:DATABASE_URL="sqlite:///securebank.db"`), then `python -m backend.seed`.
> The project targets MySQL; SQLite is used by the automated tests.

## Upgrading an existing database
Do **not** import `database/schema.sql` over existing data: it drops tables first.
Back up, then run `flask --app backend.run init-db`, which only creates the missing tables.
Existing users have monitoring **off** until they turn it on in the Security centre.

For production, start from `.env.production.example`. Status: [audit](docs/PROJECT_AUDIT.md), [plan](docs/IMPLEMENTATION_PLAN.md), [build status](docs/BUILD_STATUS.md).

## Run the tests
```powershell
pip install -r requirements-dev.txt
python -m pytest tests -q                 # 170 tests, ~90 s (in-memory SQLite, no MySQL needed)
python -m tests.generate_report           # writes docs/TEST_REPORT.md from the real results
```
Browser end-to-end checks (Playwright) are in `tests/e2e/` (see its README).

## Project layout
```
backend/   run.py config.py extensions.py seed.py
  routes/    main auth banking security admin          (Flask blueprints)
  models/    user session behavioral_record security_event verification transaction banking
  services/  authentication behavior_monitor risk_engine verification banking_service notifications catalog
  ml/        feature_extraction synthetic_data train_model model_evaluation predict   (+ artifacts/)
  utils/     helpers decorators
frontend/  templates/ (Jinja)  static/ (css, js, vendor libraries served locally)
database/  schema.sql (generated)  generate_schema.py
dataset/   training_data.csv testing_data.csv   (SYNTHETIC)
deployment/ docker-compose.yml nginx/ modsecurity/ waf-test.sh entrypoint.sh
tests/     pytest suite + e2e/ browser tests      docs/  documentation + screenshots
```

## Documentation
[Architecture](docs/ARCHITECTURE.md) · [Security controls & limits](docs/SECURITY.md) · [ML & limitations](docs/ML_LIMITATIONS.md) ·
[Database setup](docs/DATABASE_SETUP.md) · [Demo guide](docs/DEMO_GUIDE.md) · [Test report](docs/TEST_REPORT.md) · [Screenshots](docs/screenshots/)

## Libraries and licences
Tabler 1.0 (MIT) · Bootstrap 5 (MIT, bundled in Tabler) · Bootstrap Icons (MIT) · Chart.js 4 (MIT) · DataTables 2 (MIT) · jQuery 3 (MIT, DataTables dependency) ·
SweetAlert2 (MIT) · HTMX 2 (0BSD) · Alpine.js 3 CSP build (MIT) · Plus Jakarta Sans & JetBrains Mono (SIL OFL 1.1). All are vendored under `frontend/static/vendor`, so
the app works offline. Python dependencies and their licences are annotated in `requirements.txt`.

## Honest notes and known limitations
* **The ML model is trained on synthetic data.** Its metrics describe synthetic test data only; see `docs/ML_LIMITATIONS.md`.
* **MySQL:** developed and tested against SQLite in the build sandbox (no MySQL server available there). `database/schema.sql` was syntax-checked and is generated from the same models; run it on your MySQL and report any difference.
* **WAF:** the Nginx + ModSecurity + CRS configuration is provided and documented but was **not executed** in the build sandbox (no Docker). Verify it with `deployment/waf-test.sh`.
* Flask itself is not a firewall; the WAF is a separate component (`deployment/`).
* Rate limiting uses in-memory storage by default (per process). Use Redis (`RATELIMIT_STORAGE_URI`) with multiple workers.
* The CSP allows inline *styles* (SweetAlert2/Chart.js need them) but no inline scripts.
* Migrations: Flask-Migrate is wired in (`flask --app backend.run db init|migrate|upgrade`); the supplied `schema.sql` / `flask init-db` are the quickest setup.
* E-mail and SMS are simulated: codes appear on screen only when `DEMO_OTP_DISPLAY=true`.
