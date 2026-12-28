"""Browser end-to-end test (Playwright). Start the app first:  python -m backend.run  (seeded DB)."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from _state import state, BASE as _B
from playwright.sync_api import sync_playwright
BASE=_B
def ok(n,c,x=""): print(("PASS " if c else "FAIL ")+n,x)
errs=[]
with sync_playwright() as p:
    b=p.chromium.launch(); ctx=b.new_context(viewport={"width":1440,"height":900}); pg=ctx.new_page()
    pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text[:150]) if m.type=="error" else None)
    pg.goto(BASE+"/login"); pg.fill("#identifier","admin"); pg.fill("#password","Admin@12345"); pg.click("button[type=submit]"); pg.wait_for_url("**/admin/")
    pg.wait_for_timeout(2200); pg.screenshot(path="docs/screenshots/13_admin_dashboard.png")
    ok("KPI users loaded", pg.inner_text('[data-kpi="users"]') not in ("-",""), pg.inner_text('[data-kpi="users"]'))
    ok("5 charts rendered", pg.locator("canvas").count()==5)
    for page in ["alerts","sessions","risk","behavior","verifications","transactions","users","logs"]:
        pg.goto(f"{BASE}/admin/{page}"); pg.wait_for_selector("#admin-table tbody tr", timeout=6000); n=pg.locator("#admin-table tbody tr").count()
        ok(f"admin/{page} table", n>=1 and "No records" not in pg.inner_text("#admin-table tbody"), f"{n} rows")
    pg.goto(BASE+"/admin/alerts"); pg.wait_for_selector("#admin-table tbody tr"); pg.screenshot(path="docs/screenshots/14_admin_alerts.png")
    pg.select_option("#admin-filter", "high"); pg.wait_for_timeout(500); cats=pg.locator("#admin-table tbody tr td:nth-child(5)").all_inner_texts(); ok("filter high only", cats and all("High" in c for c in cats), str(len(cats)))
    pg.fill("div.dt-search input","bilal"); pg.wait_for_timeout(400); ok("search filters rows", pg.locator("#admin-table tbody tr").count()>=1)
    pg.fill("div.dt-search input",""); pg.click("[data-event] >> nth=0"); pg.wait_for_selector("#eventModal.show"); pg.wait_for_timeout(500)
    ok("event detail with explanation", "Top contributing features" in pg.inner_text("#ev-body"))
    pg.screenshot(path="docs/screenshots/15_admin_event_detail.png")
    (pg.click("#ev-ack") if pg.is_visible("#ev-ack") else pg.keyboard.press("Escape")); pg.wait_for_timeout(900)
    pg.goto(BASE+"/admin/model"); pg.wait_for_timeout(1500); pg.screenshot(path="docs/screenshots/16_admin_model.png"); ok("model page metrics", "Confusion matrix" in pg.inner_text("body"))
    pg.goto(BASE+"/admin/users"); pg.wait_for_selector("#admin-table tbody tr"); btn=pg.locator('[data-user][data-to="suspended"]').first; btn.click(); pg.click(".swal2-confirm"); pg.wait_for_timeout(1200)
    ok("suspend user (audited)", "Suspended" in pg.inner_text("#admin-table tbody"))
    pg.locator('[data-user][data-to="active"]').first.click(); pg.click(".swal2-confirm"); pg.wait_for_timeout(1000)
    pg.goto(BASE+"/admin/logs"); pg.wait_for_selector("#admin-table tbody tr"); ok("admin action in activity log", "Set account status to suspended" in pg.inner_text("#admin-table tbody") or pg.locator("text=Admin action").count()>0)
    pg.goto(BASE+"/dashboard"); ok("admin kept out of customer banking", "/admin" in pg.url)
    print("JS errors:",errs[:4]); b.close()
