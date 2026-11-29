"""Browser check of the HTMX/Alpine behaviour Django tests cannot reach.

usage: python ui_check.py BASE_URL USERNAME PASSWORD   (needs: pip install playwright && playwright install chromium)
The site must hold imported data with at least three levels.
Set UI_CHECK_BROWSER_CHANNEL=chrome to use an installed Google Chrome instead of Playwright's Chromium.
"""
import os
import sys
from playwright.sync_api import sync_playwright

BASE, USER, PASSWORD = sys.argv[1:4]
with sync_playwright() as p:
    b = p.chromium.launch(channel=os.environ.get("UI_CHECK_BROWSER_CHANNEL") or None)
    pg = b.new_page(viewport={"width": 1400, "height": 900})
    pg.goto(f"{BASE}/login/")
    pg.fill("input[name=username]", USER); pg.fill("input[name=password]", PASSWORD); pg.click("text=Log in")
    pg.goto(f"{BASE}/tree/"); pg.wait_for_load_state("networkidle")
    li = pg.locator("section.tree > ul > li").first
    for depth in (1, 2, 3):
        li.locator("> button").click()
        pg.wait_for_timeout(800)
        kids = li.locator("> div > ul > li")
        assert kids.count() > 0, f"level {depth} loaded no children"
        assert li.locator("> div").is_visible(), f"level {depth} collapsed after expanding"
        li = kids.first
    top = pg.locator("section.tree > ul > li").first
    assert top.locator("> div").is_visible(), "root collapsed after expanding deeper levels"
    panel = pg.locator("#gradatim-assistant .ga-panel")
    assert not panel.is_visible(), "assistant panel visible before the toggle is pressed"
    pg.locator("#gradatim-assistant button[aria-expanded]").first.click()
    pg.wait_for_timeout(300)
    assert panel.is_visible(), "assistant panel did not open on toggle"
    print("ui ok: tree expands 3 levels and stays open; assistant panel hidden until toggled")
    b.close()
