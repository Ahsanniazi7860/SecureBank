# Implementation plan

## Done in this round
1. Server-side consent with version, timestamps, revocation and data deletion.
2. Production refuses unsafe settings; demo seeding needs explicit permission.
3. Demonstration password recovery.
4. One large-payment rule for all payment types; bad amounts and unknown banks rejected.
5. SecureBank brand, logo set, public page copy and FAQ.
6. Customer banking routes split into modules.

## Next, in order
1. Run on MySQL 8 and fix any differences.
2. Run the Docker stack and `deployment/waf-test.sh`.
3. Finish the end-to-end audit of every banking feature.
4. Split `banking_service.py` and `pages.js` into domain modules.
5. Split the CSS into tokens, components, public, customer and admin files.
6. Accessibility pass: keyboard use, contrast, loading states.
