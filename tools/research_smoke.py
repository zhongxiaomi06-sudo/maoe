"""Exercise the official sidebar, authenticated research API and responsive page offline."""

from urllib.parse import urlsplit

from native_smoke import host
from playwright.sync_api import expect, sync_playwright


def smoke(web, address):
    origin = "http://" + urlsplit(address).netloc
    endpoint = origin + "/maoe/api/research"
    browser = web.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(locale="zh-CN", viewport={"width": 1360, "height": 860})
    errors, sent = [], []
    page.on("pageerror", lambda _: errors.append(True))

    def local_only(route):
        request = route.request
        if not request.url.startswith(origin + "/"):
            return route.abort()
        if request.url == endpoint and request.method == "POST":
            sent.append(request.post_data_json["action"])
            if sent[-1] not in ("list", "preview"):
                return route.abort()
        return route.continue_()

    page.route("**/*", local_only)
    page.set_default_timeout(17000)
    assert page.request.post(endpoint, data={}, max_redirects=0).status in [401, 403]
    page.goto(address, wait_until="domcontentloaded")
    assert page.request.post(endpoint, data={"action": "list"}).status == 403
    print("Blocked missing owner and missing request marker", flush=True)
    page.get_by_role("button", name="继续", exact=True).click()
    page.get_by_role("button", name="MAOE · 研究与讨论", exact=True).click()
    frame = page.frame_locator('iframe[title="MAOE 研究与讨论"]')
    expect(frame.locator("h1")).to_contain_text("想一起想清楚什么")
    box = page.locator('iframe[title="MAOE 研究与讨论"]').bounding_box()
    assert box["width"] > 480 and box["height"] > 400
    print("DSH research panel visible", round(box["width"]), round(box["height"]), flush=True)
    frame.locator("#message").fill("请讨论一张纸的折叠方式。\n/Users/fake/.env")
    frame.locator("#submit").click()
    expect(frame.locator("#drawer")).to_be_visible()
    expect(frame.locator("#drawer")).not_to_contain_text("/Users/")
    expect(frame.locator("#confirm")).to_be_disabled()
    frame.locator("#close").click()
    page.goto(origin + "/maoe/research.html#new")
    page.set_viewport_size({"width": 375, "height": 740})
    expect(page.locator("h1")).to_be_visible()
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    assert not errors and sent.count("preview") == 1 and set(sent) == {"list", "preview"}
    print("Preview masked path, missing channels blocked, mobile layout fits, zero paid calls")
    browser.close()


if __name__ == "__main__":
    try:
        with host() as launch, sync_playwright() as client:
            smoke(client, launch)
    except Exception as exc:
        tb = exc.__traceback__
        while tb.tb_next and tb.tb_next.tb_frame.f_code.co_filename == __file__:
            tb = tb.tb_next
        raise SystemExit(
            f"Research smoke failed at {tb.tb_lineno} ({type(exc).__name__})"
        ) from None
