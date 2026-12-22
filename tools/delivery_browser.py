"""Exercise 005 in a clean desktop and mobile Chromium context, without model access.

Run python3 tools/delivery_browser.py with Playwright, Chrome and the web dependencies
installed. A private Node child owns all DSH state and an ephemeral loopback port.
"""

import json
import re
import select
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

DOC = "为读书会写一份活动介绍文档。"
CODE = "写一个 JavaScript 纯函数 solve(input)，统计数组中的正整数个数。"
APP = "做一个阅读记录工具，填写书名和分钟。"
RULE = "只统计整数，排除布尔值和字符串。"
START = '[data-do="ship:start"]'


@contextmanager
def fixture(env):
    node = shutil.which("node", path=env["PATH"])
    if not node:
        raise RuntimeError("Node required")
    with subprocess.Popen(
        [node, str(Path(__file__).with_name("delivery_fixture.mjs"))],
        env=env,
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as child:

        def message(command=None):
            if command:
                print(command, file=child.stdin, flush=True)
            if not select.select([child.stdout], [], [], 15)[0]:
                raise TimeoutError("No fixture response")
            return json.loads(child.stdout.readline())

        try:
            url = message()["url"]
            assert re.fullmatch(r"http://127\.0\.0\.1:\d+", url) and not url.endswith(
                ":4858"
            )
            yield url, message
        finally:
            child.stdin.close()
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            if child.returncode:
                raise RuntimeError("Fixture process did not close cleanly")


def action(page, cmd):
    return page.locator(f'[data-do="{cmd}"]:visible').first


def preview(page, goal, limit):
    page.locator("#deliveryGoal").fill(goal)
    action(page, "ship:preview").click()
    expect(page.locator(START)).to_be_visible()
    expect(page.locator("#modal")).to_contain_text(f"最多派发 {limit} 次")
    expect(page.locator("#modal .subject")).to_contain_text(goal)


def download(page, cmd, filename):
    with page.expect_download() as event:
        action(page, cmd).click()
    file = event.value
    assert not file.failure()
    assert file.suggested_filename == filename
    return file.path().read_text(encoding="utf-8")


def receipt(page):
    with page.expect_download() as event:
        action(page, "ship:record").click()
    result = json.loads(event.value.path().read_text(encoding="utf-8"))
    assert result["status"] == "complete" and result["jobId"]
    assert event.value.suggested_filename == f"delivery-{result['id']}.json"
    assert "space" not in result and "project" not in result
    return result


def fit(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    assert page.locator("#paper").evaluate("e => e.scrollWidth <= e.clientWidth + 1")


def desktop(page, message, requests):
    preview(page, DOC, 1)
    action(page, "close").click()
    expect(page.locator("#modal")).not_to_be_visible()
    assert not any(r["action"] == "start" for r in requests)
    assert message("hold")["calls"] == []
    preview(page, DOC, 1)
    page.locator(START).click()
    expect(action(page, "ship:stop")).to_be_visible()
    page.reload(wait_until="networkidle")
    expect(action(page, "ship:stop")).to_be_visible()
    assert message("release")["calls"] == ["deepseek"]
    expect(page.locator(".fileView")).to_contain_text("每周共读一本书")
    fit(page)
    action(page, "ship:up").click()
    expect(action(page, "ship:up")).to_have_class(re.compile(r"primary"))
    doc = receipt(page)
    assert doc["feedback"] == "up" and doc["request"]["context"] == ""
    assert (
        download(page, "ship:file-0", "delivery.md")
        == doc["work"]["files"][0]["content"]
    )
    assert message("stats")["calls"] == ["deepseek"]
    assert sum(r["action"] == "start" for r in requests) == 1
    print(
        "Desktop: preview cancelled, reload while running, one dispatch, file and feedback OK"
    )

    action(page, "ship:adopt").click()
    expect(page.locator(".comparison .fresh")).to_contain_text("活动介绍")
    action(page, "accept").click()
    expect(page.locator("#paper")).to_contain_text("每周共读一本书")
    action(page, "tab:delivery").click()
    action(page, "ship:new").click()
    preview(page, DOC, 1)
    page.locator('[data-do^="ship:reuse-"]').click()
    expect(page.locator(".fileView")).to_contain_text("活动介绍")
    assert message("stats")["calls"] == ["deepseek"]
    print("Adoption and reuse: previous document recovered with zero new calls")
    # Closing a preview must leave no global knowledge record.
    action(page, "ship:remember").click()
    page.locator('#form [name="body"]').fill("未经批准的内容")
    page.locator('#form [type="submit"]').click()
    expect(page.locator("#modal")).to_contain_text("确认新增个人知识")
    action(page, "close").click()
    action(page, "tab:notes").click()
    expect(page.locator("#paper")).not_to_contain_text("未经批准的内容")
    expect(action(page, "knowledge:history")).to_have_count(0)
    action(page, "knowledge:add").click()
    page.locator('#form [name="name"]').fill("计数规则")
    page.locator('#form [name="body"]').fill("过时的描述")
    page.locator('#form [type="submit"]').click()
    page.locator('[data-do^="knowledge:approve-"]').click()
    action(page, "knowledge:edit-0").click()
    page.locator('#form [name="body"]').fill(RULE)
    page.locator('#form [type="submit"]').click()
    expect(page.locator("#modal")).to_contain_text("过时的描述")
    expect(page.locator("#modal")).to_contain_text(RULE)
    page.locator('[data-do^="knowledge:approve-"]').click()
    action(page, "knowledge:history").click()
    expect(page.locator("#modal details")).to_have_count(2)
    action(page, "close").click()

    action(page, "new").click()
    page.locator('#form [name="name"]').fill("第二个合成项目")
    page.locator('#form [name="source"]').fill("练习统计数组")
    page.locator('#form [type="submit"]').click()
    action(page, "tab:delivery").click()
    expect(page.locator("#deliveryGoal")).to_be_visible()
    expect(page.locator("#thread")).not_to_contain_text(DOC)
    page.locator(".contextList summary").click()
    box = page.locator("#materials label").filter(has_text=RULE).locator("input")
    expect(box).not_to_be_checked()
    preview(page, CODE, 3)
    expect(page.locator("#modal .subject")).not_to_contain_text(RULE)
    assert requests[-1]["input"]["context"] == ""
    action(page, "close").click()
    box.check()
    preview(page, CODE, 3)
    expect(page.locator("#modal .subject")).to_contain_text(RULE)
    assert message("stats")["calls"] == ["deepseek"]
    page.locator(START).click()
    expect(page.locator(".fileView")).to_contain_text("function solve")
    expect(page.locator("#paper")).to_contain_text("3/3")
    code = receipt(page)
    assert code["request"]["context"] == "经验 · 计数规则\n" + RULE
    assert code["id"] != doc["id"] and code["request"]["kind"] == "code"
    assert "export function solve" in download(page, "ship:file-0", "solve.mjs")
    assert len(json.loads(download(page, "ship:file-1", "cases.json"))) == 3
    assert message("stats")["calls"] == ["deepseek", "deepseek", "codex"]
    assert [r["route"]["id"] for r in code["log"] if r["route"]] == [
        "deepseek",
        "codex",
    ]
    action(page, "ship:check").click()
    page.locator('#form [name="tests"]').fill(
        '[{"input":[true,5,2,4.7],"expected":2},{"input":[2,"8",0],"expected":1}]'
    )
    page.locator('#form [type="submit"]').click()
    expect(page.locator("#modal")).to_contain_text("2/2")
    assert message("stats")["calls"] == ["deepseek", "deepseek", "codex"]
    action(page, "close").click()
    print("Two additional local cases passed without model use")
    action(page, "ship:delete").click()
    action(page, "ship:confirm-delete").click()
    expect(page.locator("#deliveryGoal")).to_be_visible()
    page.reload(wait_until="networkidle")
    expect(page.locator("#deliveryGoal")).to_be_visible()
    expect(page.locator('[data-do^="ship:view-"]')).to_have_count(0)
    print(
        "Desktop: knowledge approval and history, opt-in handoff, QuickJS, deletion OK"
    )


def mobile(page, message, folder):
    expect(page.locator("#materials")).not_to_contain_text(RULE)
    fit(page)
    preview(page, APP, 1)
    page.locator(START).click()
    expect(page.locator(".fileView")).to_contain_text("阅读记录")
    fit(page)
    assert receipt(page)["request"]["kind"] == "app"
    assert (
        json.loads(download(page, "ship:file-1", "fields.json"))["title"] == "阅读记录"
    )
    tracker = folder / "index.html"
    tracker.write_text(download(page, "ship:file-0", "index.html"), encoding="utf-8")
    assert message("stats")["calls"] == ["deepseek", "deepseek", "codex", "deepseek"]
    # Run only the downloaded, local tracker template. The JS function above
    # never runs in this host or browser; it was checked by the QuickJS worker.
    page.context.set_offline(True)
    page.goto(tracker.as_uri())
    page.locator("#fields input").nth(0).fill("示例图书")
    page.locator("#fields input").nth(1).fill("15")
    page.locator("#add").click()
    page.reload()
    expect(page.locator("article")).to_contain_text("示例图书")
    expect(page.locator("article")).to_contain_text("15")
    print(
        "Mobile emulation: separate workspace, tracker download and offline persistence OK"
    )


def main():
    with TemporaryDirectory(prefix="maoe-web-qa-") as temp:
        folder = Path(temp)
        env = {
            "HOME": temp,
            "TMPDIR": temp,
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
        }
        with fixture(env) as (url, message), sync_playwright() as pw:
            browser = pw.chromium.launch(
                channel="chrome",
                headless=True,
                env=env,
                args=[
                    "--disable-background-networking",
                    "--no-proxy-server",
                    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                ],
            )
            try:
                for small in [False, True]:
                    context = browser.new_context(
                        viewport={"width": 390, "height": 844}
                        if small
                        else {"width": 1440, "height": 950},
                        is_mobile=small,
                        has_touch=small,
                        accept_downloads=True,
                        service_workers="block",
                    )
                    errors, requests = [], []

                    def route(req):
                        target = req.request.url
                        if (
                            target.startswith(url + "/")
                            or target == (folder / "index.html").as_uri()
                        ):
                            if target == url + "/api/delivery":
                                requests.append(req.request.post_data_json)
                            req.continue_()
                        else:
                            errors.append("Blocked unexpected request")
                            req.abort()

                    context.route("**/*", route)
                    page = context.new_page()
                    page.on("pageerror", lambda exc: errors.append(str(exc)))
                    page.set_default_timeout(8000)
                    try:
                        page.goto(url + "/#delivery", wait_until="networkidle")
                        expect(page.locator("#deliveryGoal")).to_be_visible()
                        if small:
                            mobile(page, message, folder)
                        else:
                            desktop(page, message, requests)
                        assert not errors, errors
                    finally:
                        context.close()
            finally:
                browser.close()


if __name__ == "__main__":
    main()
