# Security controls and their limits

| Control | Implementation | Limitation |
|---|---|---|
| Password storage | Werkzeug `generate_password_hash` (scrypt); transaction PIN hashed too | No breached-password check |
| Authentication | Flask-Login + server-side `sessions` table; generic login errors; timing equalised for unknown users | No MFA at sign-in (step-up OTP is only for risk events) |
| Brute force | Flask-Limiter on `/login` (5/min, 30/h), registration, OTP, PIN-bearing APIs; per-account lockout after 5 failures (15 min) | In-memory counters by default; use Redis with multiple workers. Behind a proxy set `TRUST_PROXY=true` so the real client IP is used |
| CSRF | Flask-WTF `CSRFProtect` globally; JS sends `X-CSRFToken` on every JSON call; HTMX sends it via `hx-headers` | |
| Sessions & cookies | HttpOnly, SameSite=Lax, `Secure` in production config, 20 min idle timeout (server-checked), session id regenerated at login, admins can terminate sessions | |
| Headers | Flask-Talisman: CSP (no inline scripts, no eval), `X-Frame-Options: DENY`, `frame-ancestors 'none'`, nosniff, Referrer-Policy, Permissions-Policy; HSTS + HTTPS redirect **only** in production config | CSP allows inline *styles* (SweetAlert2/Chart.js). Local HTTPS for dev is not forced |
| Injection | SQLAlchemy parameterised queries only; allow-listed filters; Jinja auto-escaping; JS builds DOM with `textContent`/escaped strings | |
| Authorisation | `admin_required`, `user_only`, `security_clearance`; object ownership checks | |
| Audit | `admin_activity_logs`, `login_history`, `security_events`, `verification_records` | Logs are not tamper-proof |
| Privacy | Only aggregated timings stored; sensitive inputs excluded; IPs stored masked (last octet hidden); no CVV/PAN | |
| OTP | HMAC-SHA256 of the code stored, 3 attempts, 5 min expiry; code **never logged**. In demo mode it is returned once in the API response (simulating an SMS) | Production must set `DEMO_OTP_DISPLAY=false` and use a real channel |

## Web application firewall (separate component)
Flask is **not** a network firewall or WAF. `deployment/` provides Nginx + OWASP ModSecurity v3 + Core Rule Set via the official `owasp/modsecurity-crs:nginx` image,
local rules (scanner user agents, JSON-only behaviour API, secret-file probes) and narrow false-positive exclusions.

```bash
cd deployment && cp ../.env.example ../.env     # set MYSQL_PASSWORD / MYSQL_ROOT_PASSWORD / SECRET_KEY
docker compose up --build                       # app is reachable only via the WAF on http://localhost:8080
./waf-test.sh                                   # expect 200 for the normal page and 403 for each attack
docker compose logs waf | head                  # blocked requests; JSON audit log in deployment/logs/
```
Start with `MODSEC_RULE_ENGINE=DetectionOnly` while tuning, then `On`. Raise `PARANOIA` gradually (each level adds rules and false positives).
For TLS, terminate HTTPS at Nginx (see `deployment/nginx/securebank.conf`), run the app with `APP_ENV=production`, `TRUST_PROXY=true`, and generate a local test certificate with
`openssl req -x509 -newkey rsa:2048 -nodes -keyout privkey.pem -out fullchain.pem -days 30 -subj "/CN=localhost"`.
**Status:** the WAF files were written and syntax-reviewed but could not be executed in the build environment (no Docker); verify with `waf-test.sh` and adjust rule file mount paths if your image version differs.

## Not covered (out of scope for a prototype)
DDoS protection, hardware-backed secrets, real SMS/e-mail, device fingerprinting, formal penetration test, PCI-DSS compliance.
