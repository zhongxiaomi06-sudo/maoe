"""Opt-in synthetic browser verification. Never run it automatically with a paid flag."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright
from private_names import contains_private_name

URL = "http://127.0.0.1:4827/"
ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = (
    "文档应用的保存接口会在网络超时后重试。我们计划每次重试都生成一个新的请求编号，"
    "这样就能保证同一笔修改只保存一次。"
)
QUESTION = "核查技术方案是否成立。给一个反例、修订建议和验收办法。"


def exercise(page, paid):
    errors, calls = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: calls.append(r.url) if r.method == "POST" else None)

    def click(action, root=""):
        page.locator(f'{root} [data-do="{action}"]:visible').first.click()

    page.goto(URL + "#sample", wait_until="networkidle")
    assert page.locator("#paper .opinion").count() == 6
    assert "70%" in page.locator("#paper .revision").inner_text()
    assert not calls
    click("meet", "#paper")
    page.locator("#scope").select_option("2")
    assert page.locator("#scopeText").text_content()
    click("close", "#modal")
    assert not calls
    if not page.locator("#nav").is_visible():
        click("side", "#bar")
    click("new", "#nav")
    page.fill("input[name=name]", "文档保存测试")
    page.fill("textarea[name=source]", EXAMPLE)
    page.click("#form [type=submit]")
    if page.viewport_size["width"] <= 800:
        click("studio", "#studio")
    if not page.locator("#nav").is_visible():
        click("side", "#bar")
    if not paid and page.viewport_size["width"] > 800:
        page.fill("#say", "本机未发送的私人草稿")
    click("tab:council", "#nav")
    assert page.locator("#paper .opinion").count() == 0
    assert "选一段" in page.locator("#paper").inner_text()
    click("meet", "#paper")
    assert "私人草稿" not in page.locator("#reviewAsk").input_value()
    page.locator("#reviewAsk").fill(QUESTION)
    assert page.locator("#scopeText").text_content() == EXAMPLE
    assert not calls and not errors
    if not paid:
        print(page.viewport_size, "read-only replay + selection + cancellation: no POST")
        return
    page.click("#councilForm [type=submit]")
    page.wait_for_function(
        """() => document.querySelector('.metaLine b')?.textContent
                     .match(/会审结束|会审未完成|已停止/)""",
        timeout=255000,
    )
    with page.expect_download() as dl:
        click("downloadReview", "#studio")
    record = json.loads(dl.value.path().read_text())
    result = record["complete"]
    assert calls == [URL + "api/council"]
    print("result", result["status"], result["elapsed"], flush=True)
    for r in result["rows"]:
        print(r["sequence"], r["id"], r.get("input"), r.get("output"), r.get("code"), flush=True)
    if result["status"] != "complete":
        raise RuntimeError("Incomplete result. Review failure categories before repeating")
    assert len(result["rows"]) == 6 and result["lead"]["id"] == "codex"
    assert not any(
        contains_private_name(r["text"]) or "称呼已隐去" in r["text"] for r in result["rows"]
    )
    assert page.locator("#paper .opinion").count() == 6
    click("diff", "#paper")
    assert EXAMPLE in page.locator(".comparison .old").inner_text()
    click("accept")
    revised = result["rows"][-1]["text"]
    assert page.locator(".textBlock").first.text_content() == revised
    page.reload(wait_until="networkidle")
    assert page.locator(".textBlock").first.text_content() == revised
    click("tab:council", "#nav")
    assert page.locator("#paper .opinion").count() == 6
    assert not errors and len(calls) == 1
    dest = ROOT / "docs" / "evidence" / "council"
    dest.mkdir(exist_ok=True, parents=True)
    with (dest / (result["run"] + ".json")).open("x") as file:
        json.dump(record, file, ensure_ascii=False, indent=2)
    print("verified one paid submission / review / adoption / reload", result["run"])


def replay_in_browser(page):
    """Intercept a local POST and replay the archived API example without sending it."""
    record = json.loads(
        (ROOT / "docs/evidence/council/bce54430-0478-4a5c-bb3e-9e2559853b42.json").read_text()
    )
    assert record["input"] == {"text": EXAMPLE, "request": QUESTION}
    result = record["complete"]
    seen, errors = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def intercept(route):
        if route.request.method == "GET":
            return route.fallback()
        seen.append(route.request.post_data_json)
        route.fulfill(
            status=200,
            content_type="application/x-ndjson",
            body=json.dumps(result, ensure_ascii=False) + "\n",
        )

    def click(action, root=""):
        page.locator(f'{root} [data-do="{action}"]:visible').first.click()

    page.route(URL + "api/council", intercept)
    page.click("#councilForm [type=submit]")
    page.wait_for_selector("#paper .revision")
    assert not errors and page.locator("#paper .revision").count(), (
        seen,
        errors,
        page.locator("#paper").inner_text()[:500],
    )
    assert seen == [record["input"]]
    assert "私人草稿" not in json.dumps(seen, ensure_ascii=False)
    click("diff", "#paper")
    assert "数字" in page.locator("#modal").inner_text()
    click("reject", "#modal")
    click("tab:doc", "#nav")
    assert page.locator(".textBlock").first.text_content() == EXAMPLE
    assert page.locator("#say").input_value() == "本机未发送的私人草稿"
    page.fill("#say", "三方会审" + "字" * 447)
    click("send", "#compose")
    assert "太长" in page.locator("#modal").inner_text()
    click("close", "#modal")
    click("tab:council", "#nav")
    click("meet", "#paper")
    page.locator("#reviewAsk").fill(QUESTION)
    page.click("#councilForm [type=submit]")
    page.wait_for_selector("#paper [data-do=diff]")
    click("diff", "#paper")
    click("accept", "#modal")
    page.reload(wait_until="networkidle")
    assert page.locator(".textBlock").first.text_content() == result["rows"][-1]["text"]
    assert len(seen) == 2
    for ext in ["md", "html"]:
        click("export", "#bar")
        with page.expect_download() as dl:
            click("download:" + ext, "#modal")
        content = dl.value.path().read_text()
        assert QUESTION not in content and "私人草稿" not in content
    click("tab:council", "#nav")
    assert page.locator("#paper .opinion").count() == 6
    click("meet", "#paper")
    page.wait_for_selector("#councilForm")
    other = page.context.new_page()
    other.goto(URL, wait_until="networkidle")
    other.locator('#nav [data-do="new"]').click()
    other.fill("input[name=name]", "另一窗口")
    other.fill("textarea[name=source]", "此处修改会产生冲突")
    other.click("#form [type=submit]")
    page.click("#councilForm [type=submit]")
    assert "暂未送审" in page.locator("#modal").inner_text()
    assert not errors and len(seen) == 2
    print(
        "offline replay: draft isolation, input length, rejection, adoption, reload, "
        "export privacy and stale-tab guard passed"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-paid", action="store_true")
    opts = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            sizes = [(1440, 920)] if opts.allow_paid else [(1440, 920), (390, 844)]
            for w, h in sizes:
                ctx = browser.new_context(viewport={"width": w, "height": h})
                ctx.route(
                    "**/*",
                    lambda r: (
                        r.continue_()
                        if r.request.url.startswith(URL)
                        and (r.request.method == "GET" or opts.allow_paid)
                        else r.abort()
                    ),
                )
                tab = ctx.new_page()
                tab.set_default_timeout(8000)
                exercise(tab, opts.allow_paid)
                if not opts.allow_paid and w > 800:
                    replay_in_browser(tab)
                ctx.close()
        finally:
            browser.close()
