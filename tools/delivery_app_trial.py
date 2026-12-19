"""One opt-in live, synthetic browser submission. Do not use real project data."""

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from delivery_browser import START, download, preview, receipt
from playwright.sync_api import expect, sync_playwright
from private_names import contains_private_name

ROOT = Path(__file__).resolve().parents[1]
HOST = """
import {startServer} from './web/server.mjs'
const s=await startServer({port:0,paid:true,deliveryDir:process.argv[1]})
if(!s.status.delivery)throw Error('Missing DSH service')
console.log(s.url.origin)
process.stdin.resume()
process.stdin.on('end',()=>s.close())
"""
TASK = (
    "做一个实习投递记录工具。只需要公司、岗位、投递日期和进展四个字段。"
    "前两个字段是文本，第三个是日期，最后一个是文本。"
)


def run(pw, origin, folder):
    browser = pw.chromium.launch(channel="chrome", headless=True)
    try:
        ctx = browser.new_context(service_workers="block")
        errors, calls = [], []

        def route(r):
            req = r.request
            if req.url.startswith(origin + "/"):
                if req.method == "GET":
                    return r.continue_()
                if req.url == origin + "/api/delivery":
                    data = req.post_data_json
                    if data["action"] in ("list", "get", "preview"):
                        return r.continue_()
                    if data["action"] == "start" and not calls:
                        calls.append("start")
                        return r.continue_()
            if req.url.startswith(folder.as_uri() + "/"):
                return r.continue_()
            errors.append("Unexpected request")
            return r.abort()

        ctx.route("**/*", route)
        page = ctx.new_page()
        page.on("pageerror", lambda _: errors.append("Page error"))
        page.goto(origin + "/#delivery", wait_until="networkidle")
        preview(page, TASK, 1)
        expect(page.locator("#modal")).to_contain_text("离线记录工具")
        expect(page.locator("#modal")).to_contain_text("DeepSeek")
        page.locator(START).click()
        page.wait_for_selector('[data-do="ship:record"]', timeout=120000)
        result = receipt(page)
        assert result["request"]["goal"] == TASK and not result["request"]["context"]
        assert [r["route"]["id"] for r in result["log"] if r["route"]] == ["deepseek"]
        data = json.dumps(result, ensure_ascii=False, indent=2)
        if contains_private_name(data) or re.search(
            r"/Users/|[\w-]+@[\w.-]+|Bearer |sk-[\w-]{15,}", data
        ):
            raise RuntimeError("Private material detected")
        html = download(page, "ship:file-0", "index.html")
        assert html == result["work"]["files"][0]["content"]
        path = folder / "index.html"
        path.write_text(html)
        ctx.set_offline(True)
        page.goto(path.as_uri())
        fields = page.locator("#fields input")
        assert fields.count() == 4
        for i, value in enumerate(["示例公司", "测试岗位", "2026-12-19", "已投递"]):
            fields.nth(i).fill(value)
        page.click("#add")
        page.reload()
        expect(page.locator("article")).to_contain_text("测试岗位")
        page.locator("article button").first.click()
        page.reload()
        expect(page.locator("#count")).to_contain_text("1 条已完成")
        assert not errors and len(calls) == 1
        dest = ROOT / "docs/evidence/delivery" / result["id"]
        dest.mkdir(parents=True, exist_ok=False)
        (dest / "run.json").write_text(data + "\n")
        (dest / "index.html").write_text(html)
        first = result["log"][0]
        print(result["id"], result["status"], first["input"], first["output"])
        print("Browser submit once, offline tracker added, refreshed and completed a record")
    finally:
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-paid", action="store_true", required=True)
    parser.parse_args()
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node is required")
    with TemporaryDirectory(prefix="maoe-browser-") as temp, sync_playwright() as engine:
        with subprocess.Popen(
            [node, "--input-type=module", "-e", HOST, temp],
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            cwd=ROOT,
        ) as server:
            try:
                url = server.stdout.readline().strip()
                assert re.fullmatch(r"http://127\.0\.0\.1:\d+", url)
                run(engine, url, Path(temp))
            finally:
                server.stdin.close()
                server.wait(timeout=20)
