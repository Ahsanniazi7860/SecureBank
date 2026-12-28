"""Browser end-to-end test (Playwright). Start the app first:  python -m backend.run  (seeded DB)."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from _state import state, BASE as _B
ST = state()
import json, re
from playwright.sync_api import sync_playwright
BASE=_B
res=[]
def ok(name, cond, extra=""): res.append((name, bool(cond))); print(("PASS " if cond else "FAIL ")+name, extra)
with sync_playwright() as p:
    b=p.chromium.launch(); ctx=b.new_context(viewport={"width":1440,"height":900}, storage_state=ST)
    ctx.add_init_script("sessionStorage.setItem('sb_privacy_ack','1')"); pg=ctx.new_page()
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type=="error" else None)
    pin=lambda: (pg.fill(".swal2-input","1234"), pg.click(".swal2-confirm"))
    # 1 own transfer
    pg.goto(BASE+"/transfers"); pg.fill("#tf-amount","1500"); pg.select_option("#tf-to", index=1); pg.fill("#tf-note","E2E own transfer")
    pg.click("#to-step-2"); pg.wait_for_selector("#step-2:not([hidden])"); pg.click("#send-now"); pin()
    pg.wait_for_url("**/receipt/**", timeout=8000); ok("own-account transfer -> receipt", "PKR 1,500.00" in pg.inner_text("body"))
    # 2 same-bank transfer to beneficiary
    pg.goto(BASE+"/transfers"); pg.click('[data-kind="bank"]'); pg.fill("#tf-amount","2000"); pg.click("#to-step-2"); pg.wait_for_selector("#step-2:not([hidden])"); pg.click("#send-now"); pin()
    pg.wait_for_url("**/receipt/**", timeout=8000); ok("same-bank transfer", "Bank Transfer" in pg.inner_text("body"))
    # 3 interbank transfer (fee)
    pg.goto(BASE+"/transfers"); pg.click('[data-kind="interbank"]'); pg.fill("#tf-amount","3000"); pg.click("#to-step-2"); pg.wait_for_selector("#step-2:not([hidden])"); pg.click("#send-now"); pin()
    pg.wait_for_url("**/receipt/**", timeout=8000); t=pg.inner_text("body"); ok("interbank transfer with PKR 25 fee", "PKR 25.00" in t and "3,025.00" in t)
    # 3b wrong PIN
    pg.goto(BASE+"/transfers"); pg.fill("#tf-amount","10"); pg.select_option("#tf-to", index=1); pg.click("#to-step-2"); pg.click("#send-now"); pg.fill(".swal2-input","9999"); pg.click(".swal2-confirm")
    pg.wait_for_selector(".swal2-icon-error", timeout=5000); ok("wrong PIN rejected", "Incorrect transaction PIN" in pg.inner_text(".swal2-popup")); pg.click(".swal2-confirm")
    # 4 bill
    pg.goto(BASE+"/bills"); pg.click('[data-cat="electricity"]'); pg.fill("#bill-consumer","1234567890"); pg.click("#bill-inquire"); pg.wait_for_selector("#bill-result:not([hidden])")
    amt=pg.inner_text("#bill-amount"); pg.click("#bill-pay"); pin(); pg.wait_for_url("**/receipt/**", timeout=8000); ok("bill payment", amt in pg.inner_text("body"), amt)
    pg.goto(BASE+"/bills"); pg.click('[data-cat="electricity"]'); pg.fill("#bill-consumer","1234567890"); pg.click("#bill-inquire"); pg.wait_for_selector("#bill-result:not([hidden])"); pg.click("#bill-pay"); pin()
    pg.wait_for_selector(".swal2-icon-error"); ok("duplicate bill blocked", "already paid" in pg.inner_text(".swal2-popup")); pg.click(".swal2-confirm")
    # 5 topup
    pg.goto(BASE+"/topup"); pg.click('.bill-tile[data-op="Jazz"]'); pg.fill("#tu-phone","0300 1234567"); pg.click('[data-amt="500"]'); pg.click("#tu-pay"); pin(); pg.wait_for_url("**/receipt/**", timeout=8000); ok("mobile top-up prepaid", "Jazz" in pg.inner_text("body"))
    pg.goto(BASE+"/topup"); pg.click('.bill-tile[data-op="Zong"]'); pg.fill("#tu-phone","0300 1234567"); pg.click('#tu-mode [data-mode="package"]'); pg.click("#pkg-list button >> nth=0"); pg.click("#tu-pay"); pin()
    pg.wait_for_selector(".swal2-icon-error"); ok("operator/number mismatch rejected", "does not look like" in pg.inner_text(".swal2-popup")); pg.click(".swal2-confirm")
    # 6 QR
    pg.goto(BASE+"/qr"); pg.click("[data-scan] >> nth=0"); pg.wait_for_selector("#qr-step-2:not([hidden])"); pg.fill("#qr-amount","750"); pg.click("#qr-pay"); pin(); pg.wait_for_url("**/receipt/**", timeout=8000); ok("QR merchant payment", "Metro Grocers" in pg.inner_text("body"))
    pg.goto(BASE+"/qr"); pg.fill("#qr-paste","SBAI1|P|PK00FAKE|Hacker|deadbeef00"); pg.click("#qr-paste-go"); pg.wait_for_selector(".swal2-icon-error"); ok("tampered QR rejected", "not a valid" in pg.inner_text(".swal2-popup") or "integrity" in pg.inner_text(".swal2-popup")); pg.click(".swal2-confirm")
    # 7 cards
    pg.goto(BASE+"/cards"); pg.check('[data-card-toggle="freeze"]'); pg.wait_for_selector(".vcard.frozen"); ok("card freeze", True)
    pg.fill("[data-purchase-amount]","500"); pg.click("[data-purchase]"); pin(); pg.wait_for_selector(".swal2-icon-error"); ok("frozen card blocks payment", "frozen" in pg.inner_text(".swal2-popup")); pg.click(".swal2-confirm")
    pg.uncheck('[data-card-toggle="freeze"]'); pg.wait_for_selector(".vcard:not(.frozen)")
    pg.uncheck('[data-card-toggle="online"]'); pg.wait_for_timeout(500); pg.click("[data-purchase]"); pin(); pg.wait_for_selector(".swal2-icon-error"); ok("online-disabled blocks online payment", "Online transactions are disabled" in pg.inner_text(".swal2-popup")); pg.click(".swal2-confirm"); pg.check('[data-card-toggle="online"]'); pg.wait_for_timeout(400)
    pg.fill("#limit-1" if pg.query_selector("#limit-1") else "[id^=limit-]","1000"); pg.click("[data-save-limit]"); pg.wait_for_timeout(1500)
    pg.fill("[data-purchase-amount]","5000"); pg.click("[data-purchase]"); pin(); pg.wait_for_selector(".swal2-icon-error"); ok("daily limit enforced", "Daily spending limit" in pg.inner_text(".swal2-popup")); pg.click(".swal2-confirm")
    # 8 budgets/goals
    pg.goto(BASE+"/analytics"); pg.click('[data-bs-target="#goalModal"]'); pg.wait_for_selector("#goal-name", state="visible"); pg.fill("#goal-name","E2E goal"); pg.fill("#goal-target","50000"); pg.click("#goal-save")
    try: pg.wait_for_selector("text=E2E goal", timeout=6000); created=True
    except Exception: created=False
    ok("savings goal created", created)
    # 9 transactions DataTable
    pg.goto(BASE+"/transactions"); pg.wait_for_selector("#tx-table tbody tr"); rows=pg.locator("#tx-table tbody tr").count(); ok("transactions DataTable populated", rows>5, f"{rows} rows")
    pg.select_option('#tx-filters [name=type]',"bill_payment"); pg.click("#tx-filters .btn-primary"); pg.wait_for_timeout(700); ok("filter by type", all("Bill" in r for r in pg.locator("#tx-table tbody tr td:nth-child(3)").all_inner_texts()))
    # 10 notifications HTMX
    pg.goto(BASE+"/notifications"); pg.click("text=Mark all as read"); pg.wait_for_timeout(800); ok("HTMX mark-all-read", pg.locator(".notif-item.unread").count()==0)
    # 11 statement pdf
    r=pg.request.get(BASE+"/accounts/2/statement.pdf?month=2026-10"); ok("PDF statement download", r.headers.get("content-type")=="application/pdf" and r.body()[:4]==b"%PDF", f"{len(r.body())} bytes")
    print("JS errors:", errs[:5]); b.close()
print(sum(1 for _,c in res if c),"/",len(res),"passed")
