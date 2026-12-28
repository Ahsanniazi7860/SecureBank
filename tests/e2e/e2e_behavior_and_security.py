"""Browser end-to-end test (Playwright). Start the app first:  python -m backend.run  (seeded DB)."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from _state import state, BASE as _B
ST = state()
import json, re
from playwright.sync_api import sync_playwright
BASE=_B
def ok(name, cond, extra=""): print(("PASS " if cond else "FAIL ")+name, extra)
with sync_playwright() as p:
    b=p.chromium.launch(); ctx=b.new_context(viewport={"width":1440,"height":900}, storage_state=ST)
    ctx.add_init_script("sessionStorage.setItem('sb_privacy_ack','1')"); pg=ctx.new_page()
    batches=[]
    pg.on("request", lambda r: batches.append(json.loads(r.post_data)) if r.url.endswith("/api/behavior") and r.method=="POST" else None)
    # ---- A: real monitor ----
    pg.goto(BASE+"/profile"); pg.wait_for_timeout(500)
    SECRET="supersecrettext"
    pg.click('input[name=city]')
    for ch in SECRET+"abcd":                       # 19 keystrokes in an ordinary field
        pg.keyboard.type(ch); pg.wait_for_timeout(140)
    pg.click('a[href="#tab-security"]'); pg.click('input[name=current]')
    pg.keyboard.type("PasswordShouldNeverBeSeen1", delay=60)   # password field: must be excluded entirely
    for i in range(3): pg.click('a[href="#tab-profile"]'); pg.wait_for_timeout(250); pg.click('a[href="#tab-notifications"]'); pg.wait_for_timeout(250)
    pg.wait_for_timeout(16000)
    ok("monitor sent a batch", len(batches)>=1, f"{len(batches)} batch(es)")
    if batches:
        bt=batches[0]; print("   payload:", json.dumps(bt))
        flat=json.dumps(batches)
        ok("no typed text in payload", SECRET not in flat and "PasswordShouldNeverBeSeen" not in flat)
        ok("only numeric aggregate fields", all(isinstance(v,(int,float)) for v in bt.values()))
        ok("keys counted but not password field", 17<=bt["key_count"]<=22, f"key_count={bt['key_count']}")
        ok("typing features present", "avg_typing_interval" in bt and 100<bt["avg_typing_interval"]<400, str(bt.get("avg_typing_interval")))
    # ---- B: adaptive security ----
    pg.goto(BASE+"/security"); pg.wait_for_timeout(800)
    pg.click('[data-sim="severe"]')
    try: pg.wait_for_function("document.querySelector('[data-risk-chip]').textContent.includes('High')", timeout=10000)
    except Exception: pass
    pg.wait_for_timeout(300)
    pg.screenshot(path="docs/screenshots/10_high_risk.png")
    chip=pg.inner_text("[data-risk-chip]"); ok("high risk after bot-like behaviour", "High" in chip, chip+" score="+pg.inner_text("[data-risk-score]"))
    ok("risk banner shown", pg.is_visible("#risk-banner.show"))
    pg.goto(BASE+"/transfers"); pg.wait_for_timeout(600); ok("banner persists on other pages", pg.is_visible("#risk-banner.show"))
    pg.fill("#tf-amount","100"); pg.select_option("#tf-to", index=1); pg.click("#to-step-2"); pg.click("#send-now"); pg.fill(".swal2-input","1234"); pg.click(".swal2-confirm")
    pg.wait_for_selector("#verifyModal.show", timeout=6000); ok("transfer blocked -> verification modal", True)
    pg.wait_for_selector("#verifyModal .code", timeout=5000); code=pg.inner_text("#verifyModal .code"); ok("simulated SMS code shown (demo mode)", re.fullmatch(r"\d{6}",code), code)
    pg.screenshot(path="docs/screenshots/11_verify_modal.png")
    pg.fill("[data-verify-code]","000000"); pg.click("[data-verify-submit]"); pg.wait_for_timeout(800); ok("wrong code rejected", "Incorrect code" in pg.inner_text("[data-verify-error]"), pg.inner_text("[data-verify-error]"))
    pg.fill("[data-verify-code]",code); pg.click("[data-verify-submit]")
    pg.wait_for_url("**/receipt/**", timeout=8000); ok("recovery: after OTP the blocked transfer completes", True)
    pg.goto(BASE+"/dashboard"); pg.wait_for_timeout(600); ok("risk reset to low after verification", "Low" in pg.inner_text("[data-risk-chip]") and not pg.is_visible("#risk-banner.show"))
    pg.goto(BASE+"/security"); pg.wait_for_timeout(500); ok("events recorded in DB & shown", pg.locator("text=Risk Escalation").count()>=1 and pg.locator("text=Verification Success").count()>=1)
    pg.screenshot(path="docs/screenshots/12_security_after.png")
    b.close()
