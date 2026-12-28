"""Logs in once as the demo customer and returns a Playwright storage state (cookies)."""
import os
from playwright.sync_api import sync_playwright

BASE = os.environ.get("SB_BASE", "http://127.0.0.1:5000")


def state(user="demo", password="Demo@12345"):
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context(); pg = ctx.new_page()
        pg.goto(BASE + "/login"); pg.fill("#identifier", user); pg.fill("#password", password)
        pg.click("button[type=submit]"); pg.wait_for_url("**/dashboard")
        st = ctx.storage_state(); b.close()
        return st
