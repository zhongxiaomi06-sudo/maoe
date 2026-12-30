"""I04. Official local DSH on an ephemeral port with two disposable sources."""

import json
import os
import signal
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from native_smoke import ROOT, launch_address
from playwright.sync_api import expect, sync_playwright

MODULES = ROOT / "native/runtime/node_modules"
NODE = MODULES / "node-bin-darwin-arm64/bin/node"
DSH = MODULES / "@deepseek-ai/dsh/lib/bin.js"
ENTRY = "MAOE · 项目调度"
NOTE = "甲项目切换后，预期保留内容，实际内容消失"


@contextmanager
def isolated_host(home):
    env = {
        "HOME": str(home),
        "TMPDIR": str(home),
        "PATH": f"{NODE.parent}:/usr/bin:/bin",
        "DSH_HOME": str(home / ".dsh"),
        "DSH_TELEMETRY_DISABLED": "1",
        "MAOE_DSH_BIN": str(DSH),
        "MAOE_TEST_HOME": str(home),
        "MAOE_LOCAL": "0",
        "MAOE_ARK_PROFILE": "0",
        "DEEPSEEK_BASE_URL": "http://127.0.0.1:1",
        "NO_COLOR": "1",
    }
    for key, name in (("demo1", "项目一"), ("demo2", "项目二")):
        source = home / key
        (source / "src").mkdir(parents=True)
        (source / "src/entry.js").write_text(f"// NEVER-EXPOSE-{key}\n")
        subprocess.run(
            [NODE, ROOT / "tools/intake.mjs", "register", key, source, name, "src"],
            cwd=home, env=env, capture_output=True, check=True, timeout=10,
        )
    overlay = [
        {"insert": [
            {"id": "maoe", "name": str(ROOT / "native/index.mjs")},
            {"id": "fixture", "name": str(ROOT / "tools/native_fixture.mjs")},
        ]},
        {"id": "agent-default-model", "config": {"provider": "maoe-probe", "model": "probe"}},
    ]
    patch = home / "test.yml"
    patch.write_text(json.dumps(overlay))
    command = [
        NODE, DSH, "web", "--patch", ROOT / "native/discussion.json", "--patch", patch,
        "--host", "127.0.0.1", "--port", "0", "--no-open",
    ]
    process = subprocess.Popen(
        command, cwd=home, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    try:
        yield launch_address(process)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()


def smoke(web, address):
    base = "http://" + urlsplit(address).netloc
    endpoint = base + "/maoe/api/intake"
    anonymous = web.request.new_context()
    try:
        result = anonymous.post(
            endpoint, data={"action": "catalog"}, max_redirects=0,
            headers={"Origin": base, "X-MAOE-Request": "intake"},
        )
        assert result.status in (401, 403)
        print("Anonymous intake denied", result.status, flush=True)
    finally:
        anonymous.dispose()
    seen, errors = [], []

    def local_only(route):
        request = route.request
        if not request.url.startswith(base + "/"):
            return route.abort()
        if urlsplit(request.url).path.startswith("/maoe/") and request.method != "GET":
            if request.url != endpoint or request.method != "POST":
                errors.append("unexpected-action")
                return route.abort()
            body = request.post_data_json
            if body.get("action") not in ("catalog", "open", "report"):
                errors.append("invalid-action")
                return route.abort()
            seen.append((body["action"], body.get("id")))
        return route.continue_()

    browser = web.chromium.launch(channel="chrome", headless=True, args=[
        "--disable-background-networking", "--no-proxy-server",
        "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
    ])
    try:
        ctx = browser.new_context(locale="zh-CN", service_workers="block")
        ctx.route("**/*", local_only)
        ctx.route_web_socket("**/*", lambda ws: ws.connect_to_server()
                             if ws.url.startswith("ws://" + urlsplit(base).netloc + "/")
                             else ws.close())
        # Avoid touching the real system clipboard.
        ctx.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
          value:{writeText:async value=>{window.intakeCopy=value}}})""")
        page = ctx.new_page()
        page.on("pageerror", lambda _: errors.append("browser-error"))
        page.set_default_timeout(13000)
        page.goto(address, wait_until="domcontentloaded")
        status = page.request.get(base + "/maoe/api/status")
        assert status.ok and status.json()["native"]
        page.get_by_role("button", name="继续", exact=True).click()
        page.get_by_role("button", name=ENTRY, exact=True).click()
        page.wait_for_url(base + "/maoe/projects.html")
        expect(page.locator("#total")).to_contain_text("2 项")
        print("Native DSH sidebar opened intake", flush=True)
        detail = page.locator("#detail")

        def select(key, label):
            with page.expect_response(lambda res: res.url == endpoint and
                                      res.request.post_data_json.get("action") == "open") as event:
                page.locator(f'#groups a[href="#{key}"]').click()
            data = event.value.json()
            assert data["id"] == key and "NEVER-EXPOSE" not in json.dumps(data)
            expect(detail.locator("h2")).to_have_text(label)
            assert detail.evaluate("node=>node.scrollWidth <= node.clientWidth+1")
            return data

        select("demo1", "项目一")
        detail.get_by_role("button", name="复制交接说明").click()
        copied = page.evaluate("window.intakeCopy")
        assert "demo1" in copied and "demo2" not in copied
        detail.locator("summary").click()
        detail.locator("#note").fill(NOTE)
        detail.get_by_role("button", name="保存记录").click()
        expect(detail).to_contain_text(NOTE)
        page.set_viewport_size({"width": 390, "height": 844})
        second = select("demo2", "项目二")
        assert not second["issues"] and NOTE not in json.dumps(second, ensure_ascii=False)
        expect(detail).not_to_contain_text(NOTE)
        expect(detail).not_to_contain_text("demo1")
        first = select("demo1", "项目一")
        assert [issue["note"] for issue in first["issues"]] == [NOTE]
        expect(detail).to_contain_text(NOTE)
        assert not errors
        assert [pair for pair in seen if pair[0] == "report"] == [("report", "demo1")]
        print("Project switch, private report, reload, mock clipboard and narrow layout passed")
    finally:
        browser.close()


if __name__ == "__main__":
    try:
        with TemporaryDirectory(prefix="maoe-intake-") as scratch:
            home = Path(scratch).resolve()
            with isolated_host(home) as launch, sync_playwright() as playwright:
                smoke(playwright, launch)
            for key in ("demo1", "demo2"):
                assert (home / key / "src/entry.js").read_text() == f"// NEVER-EXPOSE-{key}\n"
    except Exception as error:
        # Playwright exceptions may include DSH's temporary signed URL.
        import traceback

        points = [f.lineno for f in traceback.extract_tb(error.__traceback__)
                  if f.filename == __file__]
        raise SystemExit(f"Intake smoke failed {type(error).__name__} at {points}") from None
