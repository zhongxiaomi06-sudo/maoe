"""Exercise the real owner route in a temporary DSH profile without a voice key."""

import base64
import io
import wave
from urllib.parse import urlsplit

from native_smoke import host
from playwright.sync_api import expect, sync_playwright


def smoke():
    with host() as entry, sync_playwright() as web:
        origin = "http://" + urlsplit(entry).netloc
        anon = web.request.new_context()
        try:
            assert anon.get(origin + "/maoe/speech.html", max_redirects=0).status in (401, 403)
        finally:
            anon.dispose()
        browser = web.chromium.launch()
        page = browser.new_page(locale="zh-CN")
        page.context.route(
            "**/*",
            lambda route: (
                route.continue_() if route.request.url.startswith(origin + "/") else route.abort()
            ),
        )
        page.goto(entry, wait_until="domcontentloaded")
        page.get_by_role("button", name="继续", exact=True).click(timeout=12000)
        page.get_by_role("button", name="协作", exact=True).click(timeout=12000)
        with page.context.expect_page(timeout=8000) as new_page:
            page.get_by_role("link", name="独立配音").click()
        opened = new_page.value
        expect(opened.locator("#model option")).to_have_count(8)
        opened.close()
        page.goto(origin + "/maoe/")
        page.get_by_role("link", name="独立配音").click()
        expect(page.locator("#model option")).to_have_count(8)
        expect(page.locator("#account")).to_have_text("填写临时签名")
        page.locator("#account").click()
        expect(page.locator("#connect")).to_be_visible()
        page.locator("#speaker").fill("demo-voice")
        page.locator("#content").fill("独立试听")
        for style in range(1, 9):
            page.locator("#model").select_option(str(style))
            page.locator("#action").click()
            expect(page.locator("#estimate")).to_contain_text("4 个字符")
            expect(page.locator("#action")).to_be_disabled()
            page.locator("#limit").fill("4")
            expect(page.locator("#action")).to_be_disabled()
            page.locator("#limit").fill("12")
            expect(page.locator("#action")).to_be_enabled()
        stream = io.BytesIO()
        with wave.open(stream, "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", ""))
            wav.writeframes(bytes(4096))
        audio = base64.b64encode(stream.getvalue()).decode()
        seen = []

        def review(route):
            assert "x-maoe-voice-sign" not in route.request.headers
            assert route.request.headers["x-maoe-request"] == "media"
            assert route.request.post_data_json == dict(action="listen", confirm=True, media=audio)
            seen.append("review")
            route.fulfill(json={"text": "试听 <b>原样</b>", "usage": 12, "model": "fixture"})

        page.route("**/maoe/api/media", review)
        page.route(
            "**/maoe/api/speech",
            lambda r: r.fulfill(json=dict(characters=4, audio=audio, format="wav", source="new")),
        )
        page.locator("#sign").fill("temporary-test-only")
        page.locator("#action").click()
        expect(page.locator("#listen")).to_be_enabled()
        assert not seen
        page.locator("#sign").fill("do-not-forward")
        page.locator("#listen").click()
        expect(page.locator("#listenResult")).to_have_text("试听 <b>原样</b>")
        assert seen == ["review"]
        expect(page.locator("#listen")).to_be_disabled()
        for width in (320, 390, 768, 1440):
            page.set_viewport_size({"width": width, "height": 840})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        browser.close()
        print("Owner only, 8 quotes, mock review, no credential or synthesis, 4 widths passed")


if __name__ == "__main__":
    smoke()
