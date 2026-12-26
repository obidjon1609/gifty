"""Optional local Chromium smoke using installed Python Playwright; no external traffic.
Start tests/studio.py first, then run with the system Python that has Playwright.
"""
import argparse
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument("--port", type=int, default=8791)
parser.add_argument("--screenshots", type=Path)
parser.add_argument("--chromium", default="/usr/bin/chromium")
args = parser.parse_args()
base = f"http://127.0.0.1:{args.port}"
if args.screenshots:
    args.screenshots.mkdir(parents=True, exist_ok=True)


def screenshot(page, name):
    if args.screenshots:
        page.screenshot(path=str(args.screenshots / (name + ".png")), animations="disabled")


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=args.chromium, headless=True,
                                 args=["--no-sandbox", "--disable-dev-shm-usage"])
    def open_page(width, height, reduced=False):
        ctx = browser.new_context(viewport={"width": width, "height": height},
                                  reduced_motion="reduce" if reduced else "no-preference")
        ctx.route("**/*", lambda route: route.continue_()
                  if urlsplit(route.request.url).netloc == f"127.0.0.1:{args.port}" else route.abort())
        page = ctx.new_page()
        page.add_init_script("""
        const originalFetch=window.fetch.bind(window);
        window.fetch=async(path,opts)=>{
            if(String(path).startsWith('/v1/ton/nfts?'))
                await new Promise(r=>setTimeout(r,1300));
            return originalFetch(path,opts);
        };
        """)
        errors, requests = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: requests.append(request.url))
        page.goto(base, wait_until="domcontentloaded")
        return ctx, page, errors, requests

    ctx, page, errors, requests = open_page(390, 844)
    page.wait_for_function("document.querySelector('#loadingVideo').getAttribute('src')?.includes('loading.mp4')")
    page.wait_for_function("document.querySelector('#loadingVideo').readyState>=2 && document.querySelector('#loadingVideo').currentTime>0", timeout=5000)
    screenshot(page, "loader-mobile")
    page.wait_for_selector("#grid .card")
    page.wait_for_function("document.querySelector('#loading').hidden && document.querySelector('#grid').getAttribute('aria-busy')==='false'")
    assert page.locator("#loadingVideo").get_attribute("src") is None
    assert page.locator("#grid .card").count() == 24
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator("#grid .card").first.evaluate("(el)=>getComputedStyle(el).backdropFilter") == "none"
    for month, expected in [(0,"winter"),(3,"spring"),(6,"summer"),(9,"autumn")]:
        page.evaluate("(m)=>window.GiftyExperience.applyTheme(new Date(2026,m,15,12))", month)
        assert page.locator("html").get_attribute("data-season") == expected
        screenshot(page, expected+"-mobile")
    assert page.evaluate("new Set([0,3,6,9].map(m=>{ GiftyExperience.applyTheme(new Date(2026,m,1,12)); return getComputedStyle(document.documentElement).getPropertyValue('--season-base') })).size") == 4
    print("PASS mobile 390 px, real video playback/stop, 24 cards, four theme palettes, no overflow")
    def catalogue_requests():
        return len([r for r in requests if "/v1/ton/nfts?" in r])
    before = catalogue_requests()
    page.locator('[data-tab="fav"]').click()
    page.locator('[data-tab="all"]').last.click()
    page.wait_for_selector("#grid .card")
    assert catalogue_requests() == before, (before, catalogue_requests())
    page.locator("#rentMode").click()
    page.wait_for_function("document.querySelector('#rentMode').getAttribute('aria-pressed')==='true'")
    page.wait_for_function("document.querySelector('#grid').getAttribute('aria-busy')==='false'")
    assert any("/v1/gifts" in r for r in requests)
    page.locator("#chainMode").click()
    page.wait_for_selector("#grid .card")
    page.locator("#grid .card [data-action=inspect]").first.click()
    page.wait_for_selector("dialog[open]")
    screenshot(page,"detail-mobile")
    assert not errors, errors
    print("PASS real navigation, catalogue cache hit, fresh rent fetch, animated detail dialog")
    ctx.close()

    ctx, page, errors, requests = open_page(1366, 900, reduced=True)
    page.wait_for_selector("#loading")
    page.wait_for_selector("#grid .card")
    assert not any("/assets/loading.mp4" in r for r in requests)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator("#grid .card").first.evaluate("(el)=>getComputedStyle(el).animationName") == "none"
    assert not errors, errors
    screenshot(page,"desktop-reduced")
    ctx.close()
    print("PASS desktop 1366 px, reduced-motion disables video and card animation, no overflow")
    browser.close()
