"""Project intake UI in a disposable browser. All HTTP responses are synthetic."""

from pathlib import Path

from playwright.sync_api import expect, sync_playwright

WEB = Path(__file__).resolve().parents[1] / "web"
BASE = "http://127.0.0.1:39861/maoe/"
PROJECTS = ["demo_1", "other", "unbound", "maoe", "bad;id"]
STATUS = {
    "linked": False,
    "research": True,
    "council": True,
    "speech": True,
    "speechConfigured": True,
    "media": True,
    "profiles": [
        {"id": key, "name": label, "ready": True, "model": key + "-sample", "via": "测试"}
        for key, label in [("deepseek", "DeepSeek"), ("kimi", "Kimi"), ("codex", "Codex")]
    ],
}


def project(key, local):
    mode = "local" if local else "none" if key == "unbound" else "bound"
    return {
        "id": key,
        "name": "样例 " + key,
        "group": "合成项目",
        "origin": "测试",
        "tool": {"mode": mode, "linked": key != "other", "aligned": True, "base": "a" * 40},
        "ready": True,
        "areas": ["src"],
        "version": "b" * 64,
        "checked": "2026-01-01T00:00:00Z",
        "skipped": {},
        "count": 2,
        "prompt": "演示交接 " + key,
        "rules": "演示",
        "focus": "测试",
        "inbox": [],
        "issues": [],
        "tests": [],
        "questions": {},
        "channel": {},
    }


def smoke(browser):
    errors = []
    status = STATUS.copy()
    files = {
        name: (WEB / name).read_bytes() for name in ("projects.html", "projects.js", "projects.css")
    }

    def fixture(route):
        request = route.request
        path = request.url.removeprefix(BASE)
        if request.method == "GET" and path in files:
            mime = {"html": "text/html", "js": "text/javascript", "css": "text/css"}
            return route.fulfill(
                body=files[path], content_type=mime[path.split(".")[-1]] + "; charset=utf-8"
            )
        if request.method == "GET" and path == "api/status":
            return route.fulfill(json=status, status=200 if status else 503)
        if request.method == "POST" and path == "api/intake":
            data = request.post_data_json
            local = status.get("lab")
            keys = [local] if local else PROJECTS
            if data == {"action": "catalog"}:
                return route.fulfill(json={"projects": [project(k, local) for k in keys]})
            if data.get("action") == "open" and data.get("id") in keys:
                return route.fulfill(json=project(data["id"], local))
        errors.append("Unexpected request")
        route.abort()

    ctx = browser.new_context(locale="zh-CN", service_workers="block")
    ctx.route("**/*", fixture)
    ctx.route_web_socket("**/*", lambda ws: ws.close())
    ctx.add_init_script("""Object.defineProperty(navigator,'clipboard',{
        value:{writeText:async value=>{window.copied=value}}})""")
    page = ctx.new_page()
    page.set_default_timeout(5000)
    page.on("pageerror", lambda _: errors.append("Browser error"))
    page.goto(BASE + "projects.html#demo_1")
    launch = page.get_by_role("button", name="复制启动命令")
    detail = page.locator("#detail")
    bar = page.locator("#models")
    expect(bar).to_contain_text("主控窗口")
    expect(bar).to_contain_text("deepseek-sample")
    expect(bar).to_contain_text("未验证余额")
    for name, url in [
        ("配音台", "./speech.html"),
        ("三方会审", "./#council"),
        ("研究与讨论", "./research.html#new"),
    ]:
        expect(bar.get_by_role("link", name=name)).to_have_attribute("href", url)
    launch.click()
    assert page.evaluate("window.copied") == 'python3 -IB "$HOME/MAOE/tools/lab.py" run demo_1'
    expect(detail).to_contain_text("~/.maoe-labs/demo_1/启动.command")
    page.get_by_role("button", name="复制交接说明").click()
    assert page.evaluate("window.copied") == "演示交接 demo_1"
    for key in PROJECTS[1:]:
        page.locator('#groups a[href="#' + key + '"]').click()
        expect(detail.locator("h2")).to_have_text("样例 " + key)
        expect(detail.locator(".startup")).not_to_be_empty()
        expect(detail.locator("code")).to_have_count(0)
    page.set_viewport_size({"width": 360, "height": 740})
    page.locator('#groups a[href="#demo_1"]').click()
    expect(launch).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    status.update(lab="demo_1", models=True, linked=True)
    page.reload()
    expect(bar).to_contain_text("已关联主控账号")
    expect(detail).to_contain_text("你已在此项目的独立窗口")
    expect(launch).to_have_count(0)
    status.update(linked=False, models=True, speech=False, media=False)
    status["profiles"] = [dict(p, ready=False) for p in STATUS["profiles"]]
    page.reload()
    expect(bar).to_contain_text("独立账号")
    expect(bar).to_contain_text("未就绪")
    expect(bar.get_by_role("link", name="配音台")).to_have_count(0)
    expect(bar.get_by_role("link", name="三方会审")).to_have_count(0)
    status.update(models=False)
    page.reload()
    expect(bar).to_contain_text("离线模式")
    expect(bar.get_by_role("link")).to_have_count(0)
    status.clear()
    page.reload()
    expect(bar).to_contain_text("无法核对")
    expect(detail).to_contain_text("请从主控窗口核对")
    expect(launch).to_have_count(0)
    assert not errors
    ctx.close()


if __name__ == "__main__":
    with sync_playwright() as play:
        browser = play.chromium.launch(
            channel="chrome",
            headless=True,
            args=["--disable-background-networking", "--no-proxy-server"],
        )
        try:
            smoke(browser)
            print("Model bar, offline state, safe launch clipboard and mobile layout passed.")
        finally:
            browser.close()
