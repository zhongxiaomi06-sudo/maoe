"""Optional live check. Start the local MAOE workspace and Qwen before running this script.

Requires Playwright for Python and installed Chrome. Uses a disposable browser context,
a synthetic reading-club project, and the existing local server only. No screenshots.
"""

import json
import re

from playwright.sync_api import sync_playwright

ORIGIN = "http://127.0.0.1:4858"
NAME = "迎新读书会参加指南"
IDEA = (
    "想给第一次参加校园读书会的新同学做一页纸的参加指南，"
    "告诉他们去哪集合、带什么书。时间和地点尚未确定。"
)
EDIT = "请把验收条件改写为邀请 3 位新同学试读指南，让他们各自说出集合点和要带的书，记录答错的地方。"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify(page):
    responses, errors = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", lambda r: responses.append(r) if r.url == ORIGIN + "/api/chat" else None)

    def click(action):
        page.locator(f'[data-do="{action}"]:visible').first.click()

    def infer(action, *roles):
        start = len(responses)
        click(action)
        page.locator("#thread .processing").wait_for(state="detached", timeout=135_000 * len(roles))
        calls = responses[start:]
        seen = [r.request.post_data_json["task"] for r in calls]
        require(
            seen == list(roles),
            f"Expected {roles}, saw {seen}. {page.locator('#thread').inner_text()}",
        )
        outputs = []
        for role, response in zip(roles, calls, strict=True):
            data = response.json()
            print(role, response.status, json.dumps(data, ensure_ascii=False), flush=True)
            require(response.ok and data["tokens"] > 0 and data["ms"] > 0, f"{role} failed")
            outputs.append(data["text"])
        return outputs

    def document(version):
        page.locator("#paper .version").wait_for()
        require(
            page.locator("#paper .version").text_content().strip() == f"v{version}",
            f"Expected version {version}",
        )
        require(page.locator("#paper h1").inner_text() == NAME, "Unexpected project")
        return page.locator("#paper .textBlock").all_text_contents()

    def checklist():
        page.locator("#paper .task").first.wait_for()
        require("基于 v3" in page.locator("#paper .notice").inner_text(), "Wrong checklist version")
        return page.locator('#paper .task [data-do^="tick:"]').all_text_contents()

    page.goto(ORIGIN, wait_until="networkidle")
    require(
        page.locator("#chatbar .live").inner_text() == "本机模型", "Local inference not enabled"
    )
    click("new")
    page.locator('#form [name="name"]').fill(NAME)
    page.locator('#form [name="source"]').fill(IDEA)
    page.locator('#form [type="submit"]').click()
    initial = document(1)
    require(initial[0] == IDEA, "Original idea not recorded")
    draft = json.loads(infer("next", "draft")[0])
    require(document(1) == initial, "Draft overwrote the original before approval")
    click("accept")
    v2 = document(2)
    require(v2 == [draft[k] for k in ("goal", "plan", "check")], "Wrong draft accepted")
    page.locator('#paper .textBlock[data-do="select:2"]').click()
    page.locator("#say").fill(EDIT)
    review, edit = infer("send", "review", "edit")
    require(
        review in responses[-1].request.post_data_json["messages"][-1]["content"],
        "Review missing from editor prompt",
    )
    require(document(2) == v2, "Edit adopted before approval")
    click("accept")
    edit = re.sub(r"^验收条件[：:]\s*", "", edit)
    v3 = document(3)
    require(v3 == [*v2[:2], edit] and v3 != v2, "Edit changed the wrong section")
    items = json.loads(infer("next", "plan")[0])["items"]
    require(checklist() == items and 3 <= len(items) <= 6, "Checklist mismatch")
    page.reload(wait_until="networkidle")
    require(document(3) == v3, "Document changed on reload")
    click("tab:tasks")
    require(checklist() == items, "Checklist changed on reload")
    click("tab:doc")
    page.locator("#say").fill("地点还没确定，怎样避免新同学走错？请用一句话回答。")
    discussion = infer("send", "discuss")[0]
    require(
        page.locator("#thread .answer").inner_text().strip() == discussion,
        "Discussion missing from the page",
    )
    require(document(3) == v3, "Discussion changed the adopted text")
    click("deliver")
    page.locator('#form [name="text"]').fill(
        "写一份给读书会新成员的邀请，100 字以内。时间与地点均标待定，不虚构联系人。"
    )
    start = len(responses)
    page.locator('#form [type="submit"]').click()
    page.locator("#thread .processing").wait_for(state="detached", timeout=270_000)
    calls = responses[start:]
    require(
        [r.request.post_data_json["task"] for r in calls] == ["discuss", "review"],
        "Expected independent review after writing",
    )
    for r in calls:
        print(r.request.post_data_json["task"], r.status, json.dumps(r.json(), ensure_ascii=False))
        require(r.ok, "Failed to write or review")
    require(document(3) == v3, "Unapproved delivery overwrote the brief")
    click("accept")
    v4 = document(4)
    require(v4[:3] == v3 and v4[-1] == calls[0].json()["text"], "Wrong approved text")
    page.reload(wait_until="networkidle")
    require(document(4) == v4, "Lost delivery")
    with page.expect_download() as download:
        click("next")
    require(download.value.path().read_text() == v4[-1], "Incorrect delivery export")
    require(not errors, f"Page errors: {errors}")
    print(f"Verified v4 after reload, {len(items)} tasks and {len(responses)} local calls.")


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            channel="chrome",
            headless=True,
            args=["--no-proxy-server", "--disable-background-networking"],
        )
        try:
            context = browser.new_context(
                viewport={"width": 1440, "height": 920}, service_workers="block"
            )
            context.route(
                "**/*",
                lambda r: r.continue_() if r.request.url.startswith(ORIGIN + "/") else r.abort(),
            )
            page = context.new_page()
            page.set_default_timeout(10_000)
            verify(page)
        finally:
            browser.close()
