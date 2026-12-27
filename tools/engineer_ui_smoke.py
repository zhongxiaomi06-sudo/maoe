"""Only the MAOE frontend is real. A browser route serves every file and API."""

from pathlib import Path

from playwright.sync_api import expect, sync_playwright

WEB = Path(__file__).resolve().parents[1] / "web"
BASE = "http://127.0.0.1:39863/maoe/"
APPROVAL = "a" * 64
FEEDBACK = "38ec5506-921d-456d-a738-61db6320a739"
UNTRUSTED = '<img src="/outside" onerror="window.injected=true">'


def smoke(browser):
    files = {key: (WEB / ("engineer." + key)).read_bytes() for key in ("html", "js", "css")}
    mime = {"html": "text/html", "js": "text/javascript", "css": "text/css"}
    service = {
        "lab": "example",
        "linked": True,
        "engineering": True,
        "profiles": [{"id": name, "ready": True} for name in ("kimi", "codex")],
    }
    record, requests, errors = {}, [], []

    def fixture(route):
        req = route.request
        path = req.url.removeprefix(BASE)
        if req.method == "GET" and path in {"engineer.html", "engineer.css", "engineer.js"}:
            suffix = path.split(".")[-1]
            return route.fulfill(
                body=files[suffix],
                content_type=mime[suffix] + "; charset=utf-8",
                headers={"Content-Security-Policy": "default-src 'self'; object-src 'none'"},
            )
        if req.method == "GET" and path == "api/status":
            return route.fulfill(json=service)
        if req.method == "POST" and path == "api/engineer":
            assert req.headers.get("x-maoe-request") == "engineer"
            assert req.headers.get("content-type") == "application/json"
            body = req.post_data_json
            requests.append(body)
            action = body["action"]
            if action == "history":
                assert body == {"action": "history"}
                return route.fulfill(
                    json={
                        "runs": ([record] if record else [])
                        + [
                            {
                                "project": "other",
                                "goal": "跨项目内容",
                                "approval": "b" * 64,
                                "status": "running",
                            }
                        ]
                    }
                )
            if action == "preview":
                assert set(body) == {"action", "input"}
                record.clear()
                record.update(
                    body["input"],
                    approval=APPROVAL,
                    status="preview",
                    steps=[],
                    head="c" * 40,
                    remote="example/demo",
                )
            else:
                assert body == {"action": action, "approval": APPROVAL}
                if action in ("run", "resume"):
                    record.update(status="running")
                elif action == "stop":
                    record.update(status="stopped")
                elif action == "accept":
                    record.update(status="accepted")
                else:
                    assert action == "status"
            return route.fulfill(json=record)
        errors.append("unexpected request")
        return route.abort()

    ctx = browser.new_context(locale="zh-CN", service_workers="block")
    ctx.route("**/*", fixture)
    ctx.route_web_socket("**/*", lambda socket: socket.close())
    ctx.add_init_script("""Object.defineProperty(navigator,'clipboard',{
        value:{writeText:async value=>{window.copied=value}}})""")
    page = ctx.new_page()
    page.set_default_timeout(6000)
    page.on("pageerror", lambda _: errors.append("browser error"))
    page.goto(BASE + "engineer.html")
    page.wait_for_load_state("networkidle")
    assert requests == [{"action": "history"}]
    expect(page.locator("#project")).to_contain_text("example")
    expect(page.locator("#history")).not_to_contain_text("跨项目内容")
    page.fill("#goal", "在计数按钮上显示累计次数")
    page.fill("#files", "src/app.mjs\nsrc/index.html")
    page.click("#preview")
    expect(page.locator("#notice")).to_contain_text("HTML")
    assert len(requests) == 1
    page.fill("#entry", "src/index.html")
    page.locator(".step select").select_option("click")
    page.locator(".step input").first.fill("#inc")
    page.click("#add")
    page.locator(".step select").last.select_option("text")
    page.locator(".step").last.locator("input").first.fill("#value")
    page.locator(".step").last.locator("input").last.fill("1")
    page.click("#limits summary")
    page.fill("#feedback", FEEDBACK)
    page.fill("#kimi", "1")
    page.fill("#codex", "1")
    page.click("#preview")
    expect(page.locator("#notice")).to_contain_text("至少 3 次")
    page.fill("#kimi", "2")
    page.click("#preview")
    expect(page.locator("#status")).to_have_text("待你授权")
    payload = next(req["input"] for req in requests if req["action"] == "preview")
    assert payload == {
        "goal": "在计数按钮上显示累计次数",
        "project": "example",
        "files": ["src/app.mjs", "src/index.html"],
        "context": [],
        "sourceMode": "contract",
        "subscriptions": {"kimi": 2, "codex": 1},
        "maxRepairs": 2,
        "timeoutMs": 1800000,
        "feedbackId": FEEDBACK,
        "ui": {
            "entry": "src/index.html",
            "steps": [
                {"action": "click", "selector": "#inc"},
                {"action": "text", "selector": "#value", "value": "1"},
            ],
        },
    }
    expect(page.locator("#scope")).to_contain_text("example/demo")
    expect(page.locator("#scope")).to_contain_text(APPROVAL)
    assert all(req["action"] in ("history", "preview") for req in requests)

    def press(label):
        page.get_by_role("button", name=label, exact=True).click()

    expect(page.locator("#scope")).not_to_contain_text("本单只验证函数体")
    record.update(coverage={"scope": "BODY", "requires": "FRAMEWORK_HOST"})
    press("查询状态")
    expect(page.locator("#scope")).to_contain_text("还需在原框架页面验证完整模块和实际交互")
    record["coverage"]["requires"] = "WHOLE_MODULE"
    press("查询状态")
    expect(page.locator("#scope")).to_contain_text("还需验证完整模块及其调用方")
    record.pop("coverage")
    press("查询状态")
    expect(page.locator("#scope")).not_to_contain_text("本单只验证函数体")
    assert all(req["action"] in ("history", "preview", "status") for req in requests)

    press("授权本单并执行")
    expect(page.locator("#status")).to_have_text("执行中")
    press("停止本单")
    expect(page.locator("#status")).to_have_text("已停止")
    expect(page.get_by_role("button", name="继续本单")).to_have_count(0)
    record.update(status="interrupted")
    press("查询状态")
    press("继续本单")
    expect(page.locator("#status")).to_have_text("执行中")
    record.update(
        status="needs_review",
        folder="/example/delivery",
        steps=[
            {
                "phase": "IMPLEMENT",
                "id": "kimi",
                "ok": True,
                "ms": 900,
                "input": 120,
                "output": 81,
                "report": UNTRUSTED,
            }
        ],
        bundle={
            "commit": "f" * 40,
            "changed": ["src/app.mjs"],
            "patch": {"path": "changes.patch", "sha256": "d" * 64},
            "zip": {"path": "source.zip", "sha256": "e" * 64},
        },
    )
    expect(page.locator("#status")).to_have_text("待你验收")
    expect(page.locator("#progress")).to_contain_text(UNTRUSTED)
    expect(page.locator("#progress")).to_contain_text("120 Token")
    expect(page.locator("#delivery")).to_contain_text("changes.patch")
    expect(page.locator("#delivery")).to_contain_text("source.zip")
    assert not page.evaluate("window.injected")
    page.set_viewport_size({"width": 360, "height": 740})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    press("复制交付路径")
    assert page.evaluate("window.copied") == record["folder"]
    press("验收此版本")
    expect(page.locator("#status")).to_have_text("已验收")
    record.update(status="check_usage")
    page.locator("#history button").first.click()
    expect(page.locator("#status")).to_have_text("用量待核对")
    expect(page.locator("#actions button")).to_have_count(1)
    press("返回草稿")
    page.check('input[value="scoped"]')
    expect(page.locator("#disclosure")).to_contain_text("发送给外部模型")
    page.fill("#context", "src/app.test.mjs")
    page.check('input[name="acceptance"][value="project"]')
    page.fill("#local", "package.json")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.click("#preview")
    expect(page.locator("#scope")).to_contain_text("src/app.test.mjs")
    assert record["sourceMode"] == "scoped"
    assert record["local"] == ["package.json"]
    assert record["acceptance"] == "project"
    expect(page.locator("#scope")).to_contain_text("仅本机核对")
    record.update(
        status="needs_review",
        folder="/release",
        bundle={"commit": "a" * 40},
        evidence={
            "canAccept": False,
            "levels": [{"id": "L5", "label": "原生平台验收", "status": "unverified"}],
            "reasons": ["未取得同版本证明。"],
        },
    )
    press("查询状态")
    expect(page.locator("#status")).to_have_text("工程证据不全")
    expect(page.locator("#scope")).to_contain_text("原生平台验收")
    expect(page.locator("#scope")).to_contain_text("未验证")
    expect(page.locator("#actions button")).to_have_count(1)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    for action in ("run", "resume", "stop", "accept"):
        assert sum(req["action"] == action for req in requests) == 1
    previous = len(requests)
    service.update(engineering=False)
    page.reload(wait_until="networkidle")
    expect(page.locator("#preview")).to_be_disabled()
    assert previous == len(requests)
    service.update(engineering=True, linked=False)
    page.reload(wait_until="networkidle")
    expect(page.locator("#preview")).to_be_disabled()
    assert previous == len(requests)
    service.pop("lab")
    service.update(linked=True)
    service["profiles"][0]["ready"] = False
    page.reload(wait_until="networkidle")
    expect(page.locator("#project")).to_contain_text("maoe")
    expect(page.locator("#connection")).to_contain_text("登录")
    expect(page.locator("#history")).not_to_contain_text("计数按钮")
    assert not errors
    ctx.close()


if __name__ == "__main__":
    with sync_playwright() as play:
        browser = play.chromium.launch(
            channel="chrome",
            headless=True,
            args=[
                "--disable-background-networking",
                "--disable-component-update",
                "--no-proxy-server",
            ],
        )
        try:
            smoke(browser)
            print("PASS engineer UI · synthetic only")
        finally:
            browser.close()
