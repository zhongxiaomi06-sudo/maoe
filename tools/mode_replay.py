"""Read a native collaboration record on a disposable Web host, without paid calls."""

import sys
import traceback
from urllib.parse import urlsplit

from native_smoke import host
from playwright.sync_api import expect, sync_playwright
from research_replay import load_record


def check(web, address, room):
    origin = "http://" + urlsplit(address).netloc
    browser = web.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(locale="zh-CN", viewport={"width": 1376, "height": 940})
    errors = []
    page.on("pageerror", lambda e: errors.append(type(e).__name__))

    def restrict(route):
        req = route.request
        if not req.url.startswith(origin + "/"):
            return route.abort()
        if req.url.startswith(origin + "/maoe/api/") and req.method == "POST":
            if req.post_data_json.get("action") not in {"get", "list"}:
                errors.append("unexpected dispatch")
                return route.abort()
        return route.continue_()

    page.route("**/*", restrict)
    page.set_default_timeout(18000)
    page.goto(address, wait_until="domcontentloaded")
    page.get_by_role("button", name="继续", exact=True).click()
    page.goto(origin + "/#maoe-" + room["id"])
    page.reload(wait_until="domcontentloaded")
    card = page.get_by_label("MAOE 协作", exact=True)
    expect(card).to_be_visible(timeout=20000)
    latest = room["rounds"][-1]
    assert latest["status"] in {"complete", "review"}
    rows = latest["rows"]
    expect(card.get_by_label("发言全文", exact=True)).to_be_visible()
    final = rows[-1]
    assert final["text"]
    artifact = any(t["name"] == "save_draft" for t in final.get("tools", []))
    if artifact:
        label = "另存脱敏副本" if final.get("redacted") else "另存 artifact.md"
    else:
        label = "下载全文"
    with page.expect_download() as download:
        card.get_by_role("button", name=label, exact=True).click()
    assert download.value.path().read_bytes() == final["text"].encode()
    seen = 0
    for item in rows:
        if not item.get("tools"):
            continue
        card.locator("button[aria-pressed]").filter(has_text="#" + str(item["seq"]) + " ").click()
        card.get_by_text("查看工具、上下文和用量", exact=False).first.click()
        for tool in item["tools"]:
            expect(
                card.get_by_text(tool["name"] + " · " + tool["file"], exact=False)
            ).to_be_visible()
            seen += 1
    page.set_viewport_size({"width": 375, "height": 790})
    expect(card).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    assert not errors
    print("Native deep link and download matched.", len(rows), "posts,", seen, "tool receipts.")
    browser.close()


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        raise SystemExit("python3 -B tools/mode_replay.py ROOM_ID")
    try:
        rid = sys.argv[1]
        data = load_record(rid)
        with host(research_snapshot=data) as url, sync_playwright() as p:
            check(p, url, data["tables"]["records"][rid])
    except Exception as exc:
        lines = [
            t.lineno for t in traceback.extract_tb(exc.__traceback__) if t.filename == __file__
        ]
        raise SystemExit(f"Native replay failed at {lines} ({type(exc).__name__})") from None
