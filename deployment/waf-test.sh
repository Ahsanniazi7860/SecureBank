#!/bin/sh
# Sends harmless-but-malicious-looking requests through the WAF. Expect 403 for each attack.
# Usage: ./deployment/waf-test.sh [http://localhost:8080]
BASE=${1:-http://localhost:8080}
check() { code=$(curl -s -o /dev/null -w "%{http_code}" "$@"); echo "$code  $DESC"; }
DESC="normal page (expect 200)";               check "$BASE/login"
DESC="SQL injection in query (expect 403)";     check "$BASE/api/transactions?type=1%27%20OR%20%271%27%3D%271"
DESC="XSS in query (expect 403)";               check "$BASE/login?next=%3Cscript%3Ealert(1)%3C/script%3E"
DESC="path traversal (expect 403)";             check "$BASE/static/..%2f..%2fetc/passwd"
DESC="scanner user agent (expect 403)";         check -A "sqlmap/1.7" "$BASE/login"
DESC=".env probe (expect 403/404)";             check "$BASE/.env"
