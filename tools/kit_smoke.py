"""Exercise a generated file with local Playwright Chromium, without a server or an account."""

import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
BLUEPRINT = {
    "title": "MAOEActivityTrackerWithoutSpaces2026",
    "purpose": '记录活动名称、到场人数、日期与备注。保留原始的 "引号" 和反斜杠 \\。',
    "fields": [
        {"label": "活动名称", "type": "text"},
        {"label": "人数", "type": "number"},
        {"label": "日期", "type": "date"},
        {"label": "备注", "type": "text"},
    ],
}
FIRST = ["StudyGroup" + "A" * 120, "12.5", "2026-11-30", "准备物料"]
SECOND = ["分享会", "0", "", '<img src="https://blocked.invalid/tracker">']


def generate(folder, env):
    result = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            """
import {readFileSync} from 'node:fs'
import {buildKit} from './web/kit.mjs'
const kit = buildKit(readFileSync(0, 'utf8'))
process.stdout.write(JSON.stringify(kit))
""",
        ],
        input=json.dumps(BLUEPRINT),
        cwd=BASE,
        env=env,
        text=True,
        capture_output=True,
        check=True,
        timeout=10,
    )
    kit = json.loads(result.stdout)
    assert kit["ok"] and [f["name"] for f in kit["files"]] == ["index.html", "fields.json"]
    assert json.loads(kit["files"][1]["content"]) == BLUEPRINT
    page = folder / "离线记录本.html"
    page.write_text(kit["files"][0]["content"], encoding="utf-8")
    return page.as_uri()


def verify(browser, folder, url, width, height):
    context = browser.new_context(
        viewport={"width": width, "height": height},
        accept_downloads=True,
        offline=True,
        service_workers="block",
    )
    attempts = []
    errors = []

    def restrict(route):
        if route.request.url == url:
            return route.continue_()
        attempts.append(route.request.url)
        return route.abort()

    context.route("**/*", restrict)
    page = context.new_page()
    page.set_default_timeout(4000)
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.on("websocket", lambda socket: attempts.append(socket.url))
    try:
        page.goto(url, wait_until="load")
        assert page.title() == BLUEPRINT["title"]
        assert page.locator("#about").inner_text() == BLUEPRINT["purpose"]
        fields = page.locator("#fields input")
        rows = page.locator("#list article")
        assert fields.count() == len(BLUEPRINT["fields"])
        for i, field in enumerate(BLUEPRINT["fields"]):
            control = fields.nth(i)
            assert control.get_attribute("type") == field["type"]
            assert control.evaluate("n => n.labels[0].textContent") == field["label"]
            assert control.evaluate("n => n.required") == (i == 0)

        def add(values):
            for control, value in zip(fields.all(), values, strict=True):
                control.fill(value)
            page.locator("#add").click()

        page.locator("#add").click()
        assert rows.count() == 0
        add(FIRST)
        add(SECOND)
        assert rows.count() == 2
        assert page.locator("img").count() == 0
        assert SECOND[3] in rows.first.inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        search = page.locator("#search")
        search.fill("studygROUP")
        assert rows.count() == 1 and FIRST[0] in rows.first.inner_text()
        search.fill("物料")
        assert rows.count() == 1
        rows.first.get_by_role("button", name="标记完成").click()
        assert page.locator("#count").inner_text() == "2 条记录 · 1 条已完成"
        page.locator("#open").check()
        assert rows.count() == 0
        search.clear()
        assert rows.count() == 1 and SECOND[0] in rows.first.inner_text()
        page.reload(wait_until="load")
        page.locator("#open").uncheck()
        search.clear()
        assert rows.count() == 2 and rows.locator(".done").count() == 1
        page.locator("#open").check()
        with page.expect_download() as pending:
            page.locator("#backup").click()
        assert pending.value.suggested_filename == "records.json"
        target = folder / f"backup-{width}.json"
        pending.value.save_as(target)
        assert json.loads(target.read_text(encoding="utf-8")) == {
            "blueprint": BLUEPRINT,
            "entries": [{"values": SECOND, "done": False}, {"values": FIRST, "done": True}],
        }
        page.once("dialog", lambda dialog: dialog.accept())
        rows.first.get_by_role("button", name="删除").click()
        page.reload(wait_until="load")
        page.locator("#open").uncheck()
        assert rows.count() == 1 and FIRST[0] in rows.first.inner_text()

        # Damaged records cannot be silently replaced by form submission.
        page.evaluate("localStorage.setItem(localStorage.key(0), '[{}]')")
        page.reload(wait_until="load")
        assert page.locator("#add").is_disabled() and page.locator("#backup").is_disabled()
        assert page.evaluate("localStorage.getItem(localStorage.key(0))") == "[{}]"
        assert not errors and not attempts, (errors, attempts)
        print(f"通过 {width}×{height} 离线增删、搜索、完成、刷新、导出和损坏数据保护")
    finally:
        context.close()


def main():
    with TemporaryDirectory(prefix="maoe-kit-") as temp, sync_playwright() as pw:
        folder = Path(temp)
        env = {"PATH": os.environ["PATH"], "HOME": temp, "TMPDIR": temp}
        url = generate(folder, env)
        browser = pw.chromium.launch(
            headless=True,
            env=env,
            downloads_path=folder,
            args=["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND"],
        )
        try:
            for width, height in [(1280, 900), (320, 720)]:
                verify(browser, folder, url, width, height)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
