# Demonstration guide (≈ 10 minutes)

Start: `python -m backend.seed --reset` then `python -m backend.run`. Use two browser windows: customer (`demo` / `Demo@12345`, PIN `1234`) and admin (`admin` / `Admin@12345`, private window).

1. **Landing page** (`/`): hero, how it works, risk tiers, protection layers, privacy. Click *Get Started* to show registration (two simulated accounts created instantly).
2. **Sign in as `demo`.** Accept the privacy notice. Walk the dashboard: balance toggle, risk chip, quick actions, spending doughnut.
3. **Banking features** (2 min): Transfers (own → same-bank → interbank with PKR 25 fee; confirm step; PIN; receipt), Bills (pick *Electricity*, consumer no. `1234567890`, fetch, pay), Mobile top-up, QR (scan a demo merchant), Cards (freeze, then try *Pay* in the card simulator → blocked), PDF statement under *My accounts → Statements*.
4. **Real behaviour monitoring** (*Security centre*): type in a field and click around; the "What this browser is measuring" panel updates live. Explain: only timing numbers, no keys, password/PIN fields excluded; batches every 15 s.
5. **Adaptive security**: in *Security centre* press **Simulate bot-like** (demo tool; real model + risk engine). Risk jumps to **High**, the red banner appears on every page. Go to *Transfers* and try to send money → blocked, verification dialog appears with the simulated SMS code → enter a wrong code (rejected) → the right code → the transfer completes and risk returns to Low.
   *Medium path:* **Simulate unusual** may land in Medium (verification requested, nothing locked). Press it up to a few times; results vary because moderate anomalies overlap normal behaviour - say so.
6. **Admin console** (other window): Overview charts (risk distribution, timeline, normal vs anomalous, sessions, model evaluation) → *Security alerts* → open the event you just caused → SHAP top features → *Acknowledge*. Show *Active sessions* (terminate), *Verification records*, *Model performance* (confusion matrix; synthetic-data banner), *System activity* (audited admin actions), *User management* (suspend/activate).
7. **Security extras**: `curl -I http://127.0.0.1:5000/login` to show CSP/headers; 6 wrong logins → HTTP 429; `deployment/waf-test.sh` if Docker is available; `python -m pytest tests -q`.

**Say clearly:** the data is synthetic, the model is a prototype, the score is not a fraud probability, and a flag means "please verify".
