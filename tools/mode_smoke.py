"""Verify the native DSH composer, command stream and deep link without paid calls."""

import traceback
from urllib.parse import urlsplit

from native_smoke import host
from playwright.sync_api import expect, sync_playwright

RID = "00000000-0000-4000-8000-000000000008"
SAMPLE = "合成的第一行\n/Users/example/sample-fixture\n合成的最后一行"
SUMMARY = (
    "## 合成结论\n\n**保留这句** [S1]\n\n- 第一项\n- 第二项\n\n"
    "| 材料 | 版本 |\n|---|---|\n| 合成 | 1 |\n\n"
    "<img src=x onerror=alert(1)>\n\n![S1](https://maoe.invalid/test)\n\n"
    "[假链接](javascript:alert(1)) [参考](https://maoe.invalid/test)\n\n"
    "www.maoe.invalid test@maoe.invalid\n\n"
    "[S2]: https://maoe.invalid/track\n\n![S2]\n\n" + ("这段合成材料只用于验证长文阅读。\n" * 650)
)


def snapshot():
    """Only synthetic data. The DSH host still persists and serves the record."""
    rows = []
    for seq, name, phase, text in (
        (1, "codex", "blind", "合成的第一份草稿"),
        (2, "kimi", "challenge", "合成的质疑"),
        (3, "deepseek", "challenge", "合成的复核"),
        (4, "codex", "synthesis", SUMMARY),
    ):
        rows.append(
            {
                "round": 1,
                "redacted": seq == 1,
                "id": name,
                "phase": phase,
                "seq": seq,
                "model": "fixture",
                "state": "returned",
                "text": text,
                "reads": list(range(1, seq)),
                "evidence": [],
                "target": {"seq": 1, "id": "codex"} if phase == "challenge" else None,
                "tools": [{"name": "save_draft", "file": "artifact.md", "ok": True}]
                if seq in (1, 4)
                else [],
            }
        )
    record = {
        "id": RID,
        "schema": 1,
        "mode": "build",
        "title": "合成回放",
        "query": "合成回放",
        "notices": [],
        "sources": [],
        "updated": 1,
        "started": 1,
        "rounds": [{"index": 1, "mode": "build", "status": "complete", "rows": rows}],
    }
    return {
        "unit": {"name": "maoe_research", "version": 1},
        "global": None,
        "tables": {"records": {RID: record}},
    }


def smoke(web, address):
    origin = "http://" + urlsplit(address).netloc
    browser = web.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(locale="zh-CN", viewport={"width": 1340, "height": 910})
    page.set_default_timeout(12000)
    errors, seen = [], []

    def route(req):
        request = req.request
        if "maoe.invalid" in request.url:
            errors.append("unexpected remote markdown content")
        if not request.url.startswith(origin + "/"):
            return req.abort()
        if request.method == "POST" and request.url.startswith(origin + "/maoe/"):
            data = request.post_data_json
            discard = (
                data["action"] == "delete" and data.get("draftOnly") is True and data["id"] != RID
            )
            if not discard and data["action"] not in {"preview", "get", "list"}:
                errors.append("unexpected write")
                return req.abort()
            seen.append(data)
        return req.continue_()

    def click(label):
        page.get_by_role("button", name=label, exact=True).click()

    def paste(text):
        # Use editor semantics rather than mutating the user's system clipboard.
        editor.evaluate(
            """(el,text) => {
            const clipboardData = new DataTransfer()
            clipboardData.setData("text/plain", text)
            const init = {clipboardData, bubbles:true, cancelable:true}
            el.dispatchEvent(new ClipboardEvent("paste", init))
        }""",
            text,
        )

    page.route("**/*", route)
    page.on("pageerror", lambda e: errors.append(type(e).__name__))
    page.goto(address, wait_until="domcontentloaded")
    click("继续")
    editor = page.locator("[data-composer-input][contenteditable=true]").first
    expect(page.locator("body")).to_contain_text("MAOE Probe")
    click("协作")
    click("原生查证")
    expect(editor).to_contain_text("inspect")
    expect(editor).to_be_focused()
    paste(SAMPLE)
    expect(editor).to_contain_text("合成的最后一行")
    page.keyboard.press("Enter")
    cards = page.get_by_label("MAOE 协作", exact=True)
    expect(cards).to_have_count(1)
    expect(cards.first).to_contain_text("原生查证")
    expect(cards.first).to_contain_text("合成的最后一行")
    expect(cards.first).not_to_contain_text("/Users/")
    click("核对本轮")
    expect(cards.first).to_contain_text("7 次任务派发")
    expect(page.get_by_role("button", name="有通道未就绪")).to_be_disabled()
    click("返回")
    page.once("dialog", lambda dialog: dialog.dismiss())
    click("删除草稿")
    assert not any(x["action"] == "delete" for x in seen)
    page.once("dialog", lambda dialog: dialog.accept())
    click("删除草稿")
    expect(cards.first).to_contain_text("协作草稿已删除")
    assert sum(x["action"] == "delete" for x in seen) == 1
    expect(editor).to_have_text("")
    assert not page.get_by_role("button", name="带入 MAOE 自动交付").count()
    print("First-turn multiline command, redaction and confirmation passed.", flush=True)

    editor.click()
    page.keyboard.insert_text("保留输入")
    click("协作")
    click("创意探索")
    expect(editor).to_contain_text("/maoe explore 保留输入")
    click("协作")
    click("协作创作")
    expect(editor).to_contain_text("/maoe build 保留输入")
    click("切回普通对话")
    expect(editor).to_have_text("保留输入")
    page.keyboard.press("Enter")
    page.get_by_role("button", name="带入 MAOE 自动交付", exact=True).wait_for()
    editor.click()
    paste("/maoe explore 合成样本")
    page.keyboard.press("Enter")
    expect(cards).to_have_count(2)
    expect(cards.last).to_contain_text("创意探索")
    print("Mode switching and ordinary synthetic DSH chat passed.", flush=True)

    click("协作")
    click("打开最近讨论")
    expect(cards).to_have_count(3)
    record = cards.last
    prose = record.get_by_label("发言全文")
    expect(prose.locator("h2")).to_have_text("合成结论")
    expect(prose.locator("li")).to_have_count(2)
    expect(prose.locator("table")).to_contain_text("材料")
    expect(prose).to_contain_text("<img src=x onerror=alert(1)>")
    expect(prose).to_contain_text("![S1](https://maoe.invalid/test)")
    assert prose.locator("img,a,script,iframe").count() == 0
    prose.locator("strong").first.evaluate(
        """el=>{const s=window.getSelection(); const r=new Range();
        r.selectNodeContents(el); s.removeAllRanges(); s.addRange(r)}"""
    )
    click("带回普通聊天")
    expect(record.get_by_label("带回普通聊天的内容")).to_have_value("保留这句")
    click("取消")
    click("显示原文")
    assert prose.text_content() == SUMMARY
    click("阅读排版")
    with page.expect_download() as result:
        click("另存 artifact.md")
    assert result.value.path().read_text() == SUMMARY
    click("#2 Kimi · 审稿")
    expect(record).to_contain_text("合成的质疑")
    click("对照 #1 Codex")
    expect(record).to_contain_text("本机隐私过滤已修改正文")
    with page.expect_download() as copy:
        click("另存脱敏副本")
    assert copy.value.suggested_filename == "artifact.redacted.md"
    assert copy.value.path().read_text() == "合成的第一份草稿"
    click("查看 #2 Kimi 的质疑")
    click("追问此条")
    record.get_by_label("继续讨论").fill("用表格")
    click("核对追问")
    expect(record).to_contain_text("1 次任务派发")
    assert seen[-1]["focus"] == 2 and seen[-1]["person"] == "kimi"
    click("返回")
    record.get_by_label("选择回应者").select_option("create")
    click("核对创作要求")
    expect(record).to_contain_text("4 次任务派发")
    assert seen[-1]["focus"] == 2 and seen[-1]["transfer"] is True
    click("返回")
    click("收起")
    click("带回普通聊天")
    record.get_by_label("带回普通聊天的内容").fill("本机原生草稿")
    click("放入聊天草稿")
    expect(editor).to_contain_text("本机原生草稿")
    print(
        "Recent, download, references, follow-up and editable handoff passed.",
        flush=True,
    )
    # Same-page deep links must preserve the ordinary draft and leave no command.
    before = len(seen)
    page.evaluate("id=>{location.hash='maoe-'+id}", RID)
    expect(page.get_by_role("button", name="关闭记录")).to_be_visible()
    expect(cards).to_have_count(4)
    expect(editor).to_contain_text("本机原生草稿")
    click("关闭记录")
    expect(cards).to_have_count(3)
    expect(editor).to_contain_text("本机原生草稿")
    page.goto(origin + "/#maoe-" + RID)
    page.reload(wait_until="domcontentloaded")
    expect(page.get_by_role("button", name="关闭记录")).to_be_visible()
    expect(cards.last).to_contain_text("合成结论")
    page.set_viewport_size({"width": 375, "height": 780})
    expect(page.get_by_role("button", name="协作", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="关闭记录")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert cards.last.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
    assert seen[before:] and all(x["action"] == "get" for x in seen[before:])
    assert not page.locator('iframe[title="MAOE 研究与讨论"]').count()
    assert not errors
    print("Read-only deep link, reopen and 375px layout passed. No paid calls.")
    browser.close()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("请勿用 Python -O 跳过测试断言")
    try:
        with host(research_snapshot=snapshot()) as url, sync_playwright() as p:
            smoke(p, url)
    except Exception as error:
        # Exceptions may contain a signed URL. Report only the failing line.
        rows = [
            x.lineno for x in traceback.extract_tb(error.__traceback__) if x.filename == __file__
        ]
        raise SystemExit(f"mode smoke failed at {rows}: {type(error).__name__}") from None
