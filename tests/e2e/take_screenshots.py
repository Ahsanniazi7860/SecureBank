"""Regenerates docs/screenshots/*.png from the running app (seeded demo data)."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from _state import state, BASE
from playwright.sync_api import sync_playwright

OUT = "docs/screenshots"; os.makedirs(OUT, exist_ok=True)
ST = state()
SHOTS = [("04_transfers", "/transfers"), ("05_cards", "/cards"), ("06_security_centre", "/security"), ("07_bill_payments", "/bills"),
         ("08_spending_goals", "/analytics"), ("09_qr_payments", "/qr"), ("17_transactions", "/transactions"),
         ("18_account_statement", "/accounts/2"), ("19_profile", "/profile"), ("20_notifications", "/notifications"), ("21_mobile_topup", "/topup")]
with sync_playwright() as p:
    b = p.chromium.launch()
    anon = b.new_context(viewport={"width": 1440, "height": 900}); pg = anon.new_page()
    for name, path in [("01_landing", "/"), ("02_login", "/login"), ("22_register", "/register")]:
        pg.goto(BASE + path); pg.wait_for_timeout(700); pg.screenshot(path=f"{OUT}/{name}.png")
    pg.goto(BASE + "/"); pg.evaluate("window.scrollTo(0, document.body.scrollHeight*0.45)"); pg.wait_for_timeout(400); pg.screenshot(path=f"{OUT}/23_landing_security_section.png")
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, storage_state=ST)
    ctx.add_init_script("sessionStorage.setItem('sb_privacy_ack','1')"); pg = ctx.new_page()
    pg.goto(BASE + "/dashboard"); pg.wait_for_timeout(1500); pg.screenshot(path=f"{OUT}/03_dashboard.png")
    for name, path in SHOTS:
        pg.goto(BASE + path); pg.wait_for_timeout(1400); pg.screenshot(path=f"{OUT}/{name}.png")
    m = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, storage_state=ST); m.add_init_script("sessionStorage.setItem('sb_privacy_ack','1')"); pg = m.new_page()
    pg.goto(BASE + "/dashboard"); pg.wait_for_timeout(1500); pg.screenshot(path=f"{OUT}/24_mobile_dashboard.png")
    b.close()
print("screenshots written to", OUT)
