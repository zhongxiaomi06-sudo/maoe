"""Browser checks in a disposable context. No external model, profile or network access."""

from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

URL = (Path(__file__).resolve().parents[1] / "web" / "index.html").as_uri()


def verify(browser, width, height, folder):
    context = browser.new_context(
        viewport={"width": width, "height": height}, service_workers="block"
    )
    context.route("https://**/*", lambda r: r.abort())
    context.route("http://**/*", lambda r: r.abort())
    page = context.new_page()
    page.set_default_timeout(4000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def click(a, root=""):
        page.locator(f'{root} [data-do="{a}"]:visible').first.click()

    def sidebar(a):
        if not page.locator("#nav").is_visible():
            click("side", "#bar")
        click(a, "#nav")

    def reply():
        if not page.locator("#studio").is_visible():
            click("studio", "#bar")
        click("next", "#studio")

    def form(**values):
        for name, value in values.items():
            page.locator(f'#form [name="{name}"]').fill(value)
        page.locator('#form [type="submit"]').click()

    def read():
        return page.locator("#paper .textBlock").all_text_contents()

    page.goto(URL, wait_until="load")
    assert page.locator("#paper").evaluate("(p)=>p.scrollWidth<=p.clientWidth+1")
    original = read()
    assert len(original) == 3
    reply()
    assert read() == original
    click("reject")
    assert read() == original
    click("write:1")
    form(text="第二段的试写")
    click("close", "#modal")
    page.reload()
    assert read() == original
    click("diff", "#paper")
    click("adjust:1")
    form(text="采纳这一段")
    click("accept")
    assert read()[1] == "采纳这一段"
    sidebar("tab:versions")
    click("version:0")
    click("restore:0")
    assert read() == original and "v3" in page.locator("#paper .version").inner_text()
    reply()
    assert page.locator("#paper .task").count() == 3
    click("tick:0")
    click("item")
    form(text="检查导出")
    sidebar("tab:notes")
    click("note")
    form(name="资料标题", body="参考资料秘密文本")
    sidebar("search")
    page.locator("#query").fill("秘密文本")
    click("note:0", "#results")
    assert page.locator('[name="body"]').input_value() == "参考资料秘密文本"
    click("close", "#modal")
    if width <= 800:
        click("side", "#nav")
    sidebar("deliver")
    form(text="仅给读者看的正文 <img onerror='alert(1)'>")
    click("accept")
    assert len(read()) == 4
    for kind in ["txt", "html", "md"]:
        click("export")
        with page.expect_download() as d:
            click("download:" + kind)
        local = folder / ("out." + kind)
        d.value.save_as(local)
        content = local.read_text()
        assert "参考资料秘密文本" not in content
        assert "仅给读者看的正文" in content
        if kind == "txt":
            assert read()[3] == content
        else:
            assert "检查导出" in content
        if kind == "html":
            preview = context.new_page()
            preview.goto(local.as_uri())
            assert preview.locator("img").count() == 0
            assert preview.locator("input[type=checkbox]").count() == 4
            assert preview.locator("input[type=checkbox]").first.is_checked()
            preview.locator("input[type=checkbox]").last.check()
            assert preview.pdf(format="A4").startswith(b"%PDF")
            preview.close()
    sidebar("new")
    form(name="第二个项目", source="一次独立的尝试")
    assert read()[0] == "一次独立的尝试"
    if width <= 800:
        click("studio", "#studio")
    sidebar("projects")
    click("switch:0")
    assert len(read()) == 4
    sidebar("tab:tasks")
    assert page.locator("#paper .task").count() == 4
    assert page.locator("#paper .done").count() == 1
    assert "正文已有变化" in page.locator("#paper .notice").inner_text()
    assert "交付稿" in page.locator(".targetTag").text_content()
    sidebar("tab:versions")
    click("version:0")
    assert "恢复后当前正文将移除这段" in page.locator("#modal").inner_text()
    click("restore:0")
    assert read() == original
    assert not errors, errors
    print(
        width,
        height,
        "passed: decisions, reload, history, search, files, checklist, exports, isolation",
    )
    context.close()


if __name__ == "__main__":
    with sync_playwright() as pw, TemporaryDirectory() as tmp:
        b = pw.chromium.launch(channel="chrome", headless=True)
        try:
            for size in [(1440, 900), (390, 844)]:
                verify(b, *size, Path(tmp))
        finally:
            b.close()
