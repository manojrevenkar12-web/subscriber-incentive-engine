"""Screenshots of the console for the README: `npm run build && npm run preview` in web/, then run this."""

import sys

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:4344/"
OUT = sys.argv[2] if len(sys.argv) > 2 else "docs/screenshots"

with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 1280, "height": 900}, device_scale_factor=1)
    page.emulate_media(reduced_motion="reduce")
    page.goto(URL)
    page.wait_for_selector("text=Every design on the same customers")
    page.wait_for_timeout(800)
    page.screenshot(path=f"{OUT}/overview.png")
    page.get_by_text("One customer's decision").scroll_into_view_if_needed()
    page.get_by_role("group", name="Customer").locator("button").nth(6).click()
    page.wait_for_timeout(600)
    page.locator("section").nth(2).screenshot(path=f"{OUT}/decision.png")
    b.close()
