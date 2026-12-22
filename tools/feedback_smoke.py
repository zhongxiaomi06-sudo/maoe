"""Offline Chrome handoff through real intake, engineering, repair and acceptance."""

import json
import os
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
NODE = ROOT / "native/runtime/node_modules/node-bin-darwin-arm64/bin/node"
BASE = "http://127.0.0.1:39866/maoe/"
OTHER = "http://127.0.0.1:39867/maoe/"
TYPES = {"html": "text/html", "css": "text/css", "js": "text/javascript"}


def smoke(browser, process):
    key = json.loads(process.stdout.readline())["key"]
    files = {
        name: (ROOT / "web" / name).read_bytes()
        for stem in ["engineer", "projects"]
        for suffix in TYPES
        for name in [f"{stem}.{suffix}"]
    }
    requests, errors, phases = [], [], []
    service = {
        "linked": True,
        "engineering": True,
        "profiles": [{"id": name, "ready": True} for name in ["kimi", "codex"]],
    }

    def route_request(route):
        req = route.request
        wrong = req.url.startswith(OTHER)
        path = req.url.removeprefix(OTHER if wrong else BASE)
        if req.method == "GET" and path in files:
            return route.fulfill(
                body=files[path],
                content_type=TYPES[path.split(".")[-1]] + "; charset=utf-8",
                headers={"Content-Security-Policy": "default-src 'self'; object-src 'none'"},
            )
        if req.method == "GET" and path == "api/status":
            return route.fulfill(json={**service, "lab": "other"} if wrong else service)
        if req.method == "POST" and path in ["api/intake", "api/engineer"]:
            api = path.split("/")[-1]
            assert req.headers.get("x-maoe-request") == api
            assert req.headers.get("content-type") == "application/json"
            body = req.post_data_json
            requests.append((wrong, api, body))
            payload = {"otherWindow": wrong, "api": api, "body": body}
            process.stdin.write(json.dumps(payload) + "\n")
            process.stdin.flush()
            data = json.loads(process.stdout.readline())
            phases[:] = data["calls"]
            if "error" in data:
                errors.append(data["error"])
                return route.fulfill(status=400, json={"error": data["error"]})
            return route.fulfill(json=data["result"])
        errors.append("unexpected request")
        return route.abort()

    ctx = browser.new_context(locale="zh-CN", service_workers="block")
    ctx.route("**/*", route_request)
    ctx.route_web_socket("**/*", lambda socket: socket.close())
    page = ctx.new_page()
    page.set_default_timeout(8000)
    page.on("pageerror", lambda _: errors.append("page error"))
    page.goto(BASE + "projects.html#maoe")
    draft = page.get_by_role("link", name="起草工程单", exact=True)
    expect(draft).to_have_count(1)
    expect(page.locator("#detail")).not_to_contain_text("PRIVATE_FIXTURE_BODY")
    draft.click()
    expect(page.locator("#feedback")).to_have_value(key)
    assert page.url.startswith(BASE + "engineer.html#")
    link = urlsplit(page.url).fragment
    assert parse_qs(link) == {"project": ["maoe"], "feedback": [key]}
    expect(page.locator("#goal")).to_have_value("")
    expect(page.locator("#files")).to_have_value("")
    expect(page.locator("#notice")).to_contain_text("未带入正文")
    assert all(body["action"] == "history" for _, api, body in requests if api == "engineer")
    assert not phases

    def check_wrong_window(fragment):
        wrong = ctx.new_page()
        wrong.on("pageerror", lambda _: errors.append("other window error"))
        wrong.goto(OTHER + "engineer.html#" + fragment)
        expect(wrong.locator("#notice")).to_contain_text("属于其他窗口")
        expect(wrong.locator("#feedback")).to_have_value("")
        expect(wrong.locator("#receipt")).to_be_hidden()
        expect(wrong.locator("#history")).to_contain_text("尚无记录")
        assert all(body == {"action": "history"} for other, _, body in requests if other)
        wrong.close()

    check_wrong_window(link)
    page.fill("#goal", "对整数加一。必须导出 increment 并测试负数。")
    page.fill("#files", "src/counter.mjs")
    page.click("#preview")
    expect(page.locator("#status")).to_have_text("待你授权")
    expect(page.locator("#scope")).to_contain_text(key)
    preview = [body["input"] for _, _, body in requests if body["action"] == "preview"]
    assert len(preview) == 1 and preview[0]["feedbackId"] == key
    assert "PRIVATE_FIXTURE_BODY" not in json.dumps(requests)
    assert not phases and not any(body["action"] == "run" for _, _, body in requests)
    page.get_by_role("button", name="授权本单并执行", exact=True).click()
    expect(page.locator("#status")).to_have_text("待你验收", timeout=30000)
    expect(page.locator("#progress")).to_contain_text("功能测试 · 本机 · 未通过")
    expect(page.locator("#progress")).to_contain_text("功能测试 · 本机 · 通过")
    expect(page.locator("#delivery")).to_contain_text("source.zip")
    assert phases == ["TEST", "IMPLEMENT", "IMPLEMENT", "REVIEW"]
    assert not any(body["action"] == "accept" for _, _, body in requests)
    page.get_by_role("button", name="验收此版本", exact=True).click()
    expect(page.locator("#status")).to_have_text("已验收", timeout=20000)
    expect(page.locator("#progress")).to_contain_text("验收复检 · 本机 · 通过")
    page.goto(BASE + "projects.html#maoe")
    expect(page.locator("#detail")).to_contain_text("复检通过 · 已关闭")
    expect(page.locator("#detail")).to_contain_text("返工 1 次")
    expect(page.get_by_role("link", name="起草工程单", exact=True)).to_have_count(0)
    page.get_by_role("link", name="查看工单与复检记录", exact=True).click()
    expect(page.locator("#status")).to_have_text("已验收")
    expect(page.locator("#progress")).to_contain_text("验收复检 · 本机 · 通过")
    check_wrong_window(urlsplit(page.url).fragment)
    for action in ["run", "accept"]:
        assert sum(body["action"] == action for _, _, body in requests) == 1
    assert phases == ["TEST", "IMPLEMENT", "IMPLEMENT", "REVIEW"]
    assert not errors, errors
    ctx.close()


def main():
    with tempfile.TemporaryDirectory(prefix="maoe-feedback-browser-") as tmp:
        home = str(Path(tmp).resolve())
        os.environ.clear()
        os.environ.update(HOME=home, TMPDIR=home, PATH="/usr/bin:/bin", LANG="en_US.UTF-8")
        with subprocess.Popen(
            [str(NODE), str(ROOT / "tools/feedback_fixture.mjs")],
            cwd=home,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as process:
            try:
                with sync_playwright() as play:
                    browser = play.chromium.launch(
                        channel="chrome",
                        headless=True,
                        args=[
                            "--disable-background-networking",
                            "--disable-component-update",
                            "--no-proxy-server",
                            "--host-resolver-rules=MAP * ~NOTFOUND",
                            "--disable-sync",
                        ],
                    )
                    try:
                        smoke(browser, process)
                    finally:
                        browser.close()
            finally:
                process.stdin.close()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            assert process.returncode == 0
    print("PASS feedback browser: anonymous draft, approval, red test, repair, acceptance, recall")


if __name__ == "__main__":
    main()
