"""Verify a single existing research record offline on a disposable DSH profile.

The record is copied by id, never written back. No live agents or search calls.
"""

import json
import sys
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from native_smoke import host
from playwright.sync_api import expect, sync_playwright


def load_record(rid):
    assert str(UUID(rid)) == rid
    file = Path.home() / ".maoe-independent/records/research/maoe_research.json"
    data = json.loads(file.read_text())
    room = data["tables"]["records"][rid]
    assert room["id"] == rid
    data["tables"]["records"] = {rid: room}
    return data


def check(web, url, rid, screenshot=None):
    origin = "http://" + urlsplit(url).netloc
    errors = []
    browser = web.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(locale="zh-CN", viewport={"width": 1440, "height": 946})
    page.set_default_timeout(12000)

    def local_only(route):
        req = route.request
        if not req.url.startswith(origin + "/"):
            return route.abort()
        if req.url.startswith(origin + "/maoe/api/") and req.method == "POST":
            data = req.post_data_json
            if data.get("action") not in ("list", "get", "preview") or (
                data.get("action") == "preview" and data.get("id") != rid
            ):
                errors.append("unexpected request")
                return route.abort()
        return route.continue_()

    page.route("**/*", local_only)
    page.on("pageerror", lambda _: errors.append("error"))
    page.goto(url, wait_until="domcontentloaded")
    page.get_by_role("button", name="继续", exact=True).click()
    page.get_by_role("button", name="MAOE · 研究与讨论", exact=True).click()
    frame = page.frame_locator('iframe[title="MAOE 研究与讨论"]')
    expect(frame.locator("article").first).to_be_visible()
    frame.locator('button[data-tab="all"]').click()
    if screenshot:
        screenshot(page)
    print("rows", frame.locator("article").count())
    frame.locator(".prose button[data-source]").first.click()
    expect(frame.locator("#drawer aside")).to_be_visible()
    frame.locator("#close").click()
    frame.locator("#jump").click()
    frame.locator('#panel button[data-jump="1"]').click()
    frame.locator("#post-1 [data-ask]").first.click()
    frame.locator("#message").fill("这是不外发的本机预览，请核对发言依据。")
    frame.locator("#submit").click()
    expect(frame.locator("#panel")).to_contain_text("本次特别追问 #1")
    expect(frame.locator("#confirm")).to_be_disabled()
    frame.locator("#close").click()
    frame.locator("#post-1 [data-transfer]").click()
    frame.locator("#goal").fill("")
    frame.locator("#part").select_option(index=1)
    selected = frame.locator("#goal").input_value().strip()
    assert selected
    frame.locator("#handoff").click()
    page.wait_for_url(origin + "/maoe/#delivery")
    expect(page.locator("#deliveryGoal")).to_have_value(selected)
    assert page.evaluate("sessionStorage.getItem('maoe.handoff.v1') === null")
    print("User-chosen paragraph reached the editable delivery draft")
    page.goto(origin + "/maoe/research.html#" + rid)
    expect(page.locator("article").first).to_be_visible()
    page.reload()
    expect(page.locator("article").first).to_be_visible()
    page.set_viewport_size({"width": 375, "height": 740})
    for tab in ("all", "debate", "sources"):
        page.locator('nav [data-tab="' + tab + '"]').click()
        assert page.evaluate(
            "document.body.scrollWidth <= innerWidth && "
            "document.querySelector('main').scrollWidth <= innerWidth"
        )
    assert not errors
    print(
        "Owner panel, references, navigation, targeted preview, reload, 375px fit. No model calls."
    )
    browser.close()


def main(rid, screenshot=None):
    with host(research_snapshot=load_record(rid)) as link, sync_playwright() as p:
        check(p, link, rid, screenshot)


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except Exception as exc:
        tb = exc.__traceback__
        while tb.tb_next and tb.tb_next.tb_frame.f_code.co_filename == __file__:
            tb = tb.tb_next
        raise SystemExit(
            f"Offline replay failed at {tb.tb_lineno} ({type(exc).__name__})"
        ) from None
