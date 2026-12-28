# Database setup (MySQL 8.0+)

## 1. Create the schema
```bash
mysql -u root -p < database/schema.sql
```
Creates database `securebank_ai` (utf8mb4) with 16 tables: the 8 required (`users`, `sessions`, `behavioral_records`, `security_events`, `verification_records`, `transactions`, `user_profiles`, `admin_activity_logs`)
plus `accounts`, `beneficiaries`, `cards`, `budgets`, `savings_goals`, `notifications`, `complaints`, `login_history`. It has primary keys, foreign keys (cascade/set null), unique constraints, indexes and CHECK constraints (MySQL ≥ 8.0.16).
`schema.sql` is generated from the models: `python database/generate_schema.py`.

## 2. Create a least-privilege user (recommended)
```sql
CREATE USER 'securebank'@'localhost' IDENTIFIED BY 'a-strong-password';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES ON securebank_ai.* TO 'securebank'@'localhost';
FLUSH PRIVILEGES;
```
## 3. Configure `.env`
```
DATABASE_URL=mysql+pymysql://securebank:a-strong-password@localhost:3306/securebank_ai?charset=utf8mb4
```
Special characters in the password must be URL-encoded (`@` → `%40`).

## 4. Tables via the app instead of schema.sql (alternative)
```bash
flask --app backend.run init-db                               # create_all()
flask --app backend.run db init && flask --app backend.run db migrate -m "initial" && flask --app backend.run db upgrade   # Flask-Migrate
```
## 5. Seed and reset
```bash
python -m backend.seed            # only if the demo users do not exist
python -m backend.seed --reset    # DROPS all tables and rebuilds (development only!)
```
Seed data is **synthetic** and labelled: 4 customers (`demo`, `bilal_ahmed`, `sana_malik`, `hamza_iqbal`), 1 admin, ~180 simulated PKR transactions, and past sessions whose behaviour was generated synthetically and **scored by the real model** (so the admin charts have content).

## Troubleshooting
* `Access denied` → check user/password in `DATABASE_URL`. * `cryptography package is required` → `pip install cryptography` (in requirements).
* `Unknown database` → run step 1. * CHECK constraints ignored → MySQL < 8.0.16; upgrade.
