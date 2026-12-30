"""No accounts required. Start the official DSH Web host with a synthetic reply."""

import json
import os
import re
import select
import shutil
import signal
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ENTRY = "MAOE · 自动交付"
ANSWER = "SYNTHETIC-HANDOFF"
EMPTY = "sessionStorage.getItem('maoe.handoff.v1') === null"


def launch_address(process):
    # DSH emits a local, signed entry URL. Never write it to logs or artifacts.
    log = b""
    deadline = time.monotonic() + 45
    while process.poll() is None and time.monotonic() < deadline:
        if not select.select([process.stdout], [], [], 0.5)[0]:
            continue
        block = os.read(process.stdout.fileno(), 8192)
        if not block:
            break
        log = (log + block)[-32768:]
        match = re.search(rb"http://127\.0\.0\.1:\d+/\?[^\s\x1b]+(?=\s|\x1b)", log)
        if match:
            return match[0].decode("ascii")
    raise RuntimeError("DSH 启动失败，检查 Node 和 DSH 版本")


@contextmanager
def host(local=False, *, research_snapshot=None):
    node = shutil.which("node")
    binary = Path(
        os.environ.get("DSH_BIN", ROOT / "native/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js")
    )
    if not node or not binary.is_absolute() or not binary.is_file():
        raise RuntimeError("需要 PATH 中的 node，DSH_BIN 请使用 dsh 的绝对路径")
    dsh = str(binary.resolve())
    overlay = [
        {
            "insert": [
                {"id": "maoe", "name": str(ROOT / "native/index.mjs")},
                {"id": "fixture", "name": str(ROOT / "tools/native_fixture.mjs")},
            ]
        },
        {"id": "agent-default-model", "config": {"provider": "maoe-probe", "model": "probe"}},
    ]
    preset_path = ROOT / "native/discussion.json"
    overlay.extend(json.loads(preset_path.read_text()))
    if local:
        overlay[1]["config"] = {"provider": "maoe-local", "model": "qwen2.5:7b"}
    with TemporaryDirectory(prefix="maoe-native-") as folder:
        home = Path(folder).resolve()
        if research_snapshot is not None:
            # Seed the same default store that the unified DSH plugin reopens.
            # Do not override MAOE_DELIVERY_DIR or bypass the real storage backend.
            base = home / ".maoe-independent"
            records = base / "records"
            research = records / "research"
            for directory in (base, records, research):
                directory.mkdir(mode=0o700)
            with (research / "maoe_research.json").open("x", encoding="utf-8") as target:
                os.fchmod(target.fileno(), 0o600)
                json.dump(research_snapshot, target, ensure_ascii=False)
        patch = home / "test.yml"
        patch.write_text(json.dumps(overlay, ensure_ascii=False))
        env = {
            "PATH": f"{Path(node).parent}:/usr/bin:/bin",
            "HOME": str(home),
            "TMPDIR": str(home),
            "DSH_HOME": str(home / ".dsh"),
            "MAOE_TEST_HOME": str(home),
            "MAOE_LOCAL": "1" if local else "0",
            "MAOE_DSH_BIN": dsh,
            "DSH_TELEMETRY_DISABLED": "1",
            "DEEPSEEK_BASE_URL": "http://127.0.0.1:1",
            "NO_COLOR": "1",
        }
        cmd = [node, dsh, "web", "--patch", str(patch), "--no-open", "--port", "0"]
        process = subprocess.Popen(
            cmd,
            cwd=home,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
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


def smoke(web, launch, local=False):
    base = "http://" + urlsplit(launch).netloc
    endpoint = base + "/maoe/api/status"
    anonymous = web.request.new_context()
    try:
        denied = anonymous.get(endpoint, max_redirects=0)
        assert denied.status in (401, 403)
    finally:
        anonymous.dispose()
    print("No-cookie request refused", denied.status)

    blocked = []
    errors = []

    def local_only(route):
        request = route.request
        if not request.url.startswith(base + "/"):
            return route.abort()
        path = urlsplit(request.url).path
        if path.startswith("/maoe/") and request.method != "GET":
            if path != "/maoe/api/delivery" or request.post_data_json.get("action") != "list":
                blocked.append(True)
                return route.abort()
        return route.continue_()

    browser = web.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(locale="zh-CN", viewport={"width": 1400, "height": 930})
    page.set_default_timeout(12000)
    page.route("**/*", local_only)
    page.on("pageerror", lambda _: errors.append(True))
    page.goto(launch, wait_until="domcontentloaded")
    status = page.request.get(endpoint)
    assert status.ok
    info = status.json()
    assert info["host"] == "dsh" and info["native"] and info["delivery"] and info["council"]
    assert page.evaluate("window.__DSH_BOOT__.entries.some(e => e.id === 'maoe-dsh')")
    print("Authenticated DSH Web host and plugin client loaded", info["version"])

    welcome = page.get_by_role("button", name="继续", exact=True)
    welcome.click()
    welcome.wait_for(state="hidden")
    side = page.get_by_role("button", name=ENTRY, exact=True)
    side.wait_for()
    editor = page.locator("[data-composer-input][contenteditable=true]").first
    editor.wait_for()
    label = "本机 Qwen" if local else "MAOE Probe"
    expect(page.locator("body")).to_contain_text(label, timeout=10000)
    print(label, "ready after non-owner guard check")
    editor.click()
    page.keyboard.insert_text(
        "不使用工具。仅回复一个数字，11 加 12 是多少？"
        if local
        else "请给我一条用于本机检查的回复。"
    )
    page.keyboard.press("Enter")
    action = page.get_by_role("button", name="带入 MAOE 自动交付", exact=True)
    action.wait_for(timeout=110000 if local else 12000)
    assert page.evaluate(EMPTY)
    action.click()
    page.wait_for_url(base + "/maoe/#delivery")
    goal = page.locator("#deliveryGoal")
    expect(goal).to_have_value(re.compile(r"^23[。.]?$") if local else ANSWER, timeout=10000)
    transferred = goal.input_value()
    assert page.evaluate(EMPTY)
    print("Explicit reply transfer reached editable goal, transfer cleared")

    back = page.get_by_role("link", name="← 返回 DeepSeek Harness")
    back.click()
    side.click()
    page.wait_for_url(base + "/maoe/#delivery")
    goal.wait_for()
    assert page.evaluate(EMPTY) and goal.input_value() != transferred
    back.click()
    page.wait_for_url(base + "/")
    side.wait_for()
    assert not blocked and not errors
    print("Sidebar round-trip OK, no repeated reply or MAOE dispatch, no page errors")
    browser.close()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("请勿使用 Python -O 关闭验收断言")
    try:
        local = os.environ.get("MAOE_TEST_LOCAL") == "1"
        if local:
            subprocess.run(
                [
                    "node",
                    "--input-type=module",
                    "-e",
                    "import {preflight} from './web/local.mjs'; "
                    "await preflight(AbortSignal.timeout(1500))",
                ],
                cwd=ROOT,
                check=True,
                capture_output=True,
            )
        with host(local) as address, sync_playwright() as playwright:
            smoke(playwright, address, local)
    except Exception as error:
        # Library exceptions can echo the private, temporary launch link.
        raise SystemExit(f"Native smoke failed ({type(error).__name__})") from None
