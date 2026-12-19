"""Opt-in synthetic trial in a clean DSH Web profile. Never log the launch URL."""

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from uuid import uuid4

from native_smoke import ROOT, launch_address
from playwright.sync_api import sync_playwright

EXAMPLE = {
    "text": (
        "甲方案测试了 40 次，成功 32 次。乙方案测试了 20 次，成功 18 次。"
        "甲的成功次数更多，因此甲的成功率更高，应立刻淘汰乙。"
    ),
    "request": "核对原始数据和结论，说明证据局限，给出下一步。请保留原始次数。",
}
GOAL = "做一个读书记录工具，记录书名、日期和阅读分钟数。"


def trial(session, url, mode):
    origin = "http://" + urlsplit(url).netloc
    session.get(url)
    base = origin + "/maoe/api/"
    status = session.get(base + "status").json()
    assert status.get("native") and status.get("delivery")
    headers = {"Origin": origin, "X-MAOE-Request": "council"}
    preview = session.get(base + "council", headers=headers).json()
    ready = [p["id"] for p in preview["profiles"] if p["ready"]]
    print("Official DSH Web", status["version"], "configured", ready, flush=True)
    if mode == "--probe":
        return
    assert set(ready) == {"deepseek", "codex", "kimi"}
    folder = ROOT / "docs/evidence/native"
    folder.mkdir(parents=True, exist_ok=True)
    if mode == "--allow-paid-council":
        headers["X-MAOE-Ticket"] = preview["ticket"]
        result = session.post(base + "council", headers=headers, data=EXAMPLE, timeout=260000)
        assert result.ok
        events = [json.loads(line) for line in result.text().splitlines()]
        run = events[-1]
        assert run.get("event") == "complete"
        data = {"mode": "live", "host": status, "request": EXAMPLE, "run": run}
        for row in run["rows"]:
            print(row["id"], row["phase"], row["code"], row["input"], row["output"])
        assert run["sent"] <= 6
    else:
        headers["X-MAOE-Request"] = "delivery"
        scope = {"space": str(uuid4()), "project": str(uuid4())}

        def dispatch(action, **args):
            res = session.post(
                base + "delivery", headers=headers, data={**scope, "action": action, **args}
            )
            assert res.ok, res.status
            return res.json()

        item = dispatch(
            "preview",
            input={"kind": "auto", "goal": GOAL, "review": False, "repair": False, "context": ""},
        )
        assert item["plan"]["limit"] == 1 and item["input"]["kind"] == "app"
        task = dispatch("start", ticket=item["ticket"])
        deadline = time.monotonic() + 120
        while True:
            run = dispatch("get", id=task["id"])
            if run["status"] != "running":
                break
            assert time.monotonic() < deadline
            time.sleep(0.3)
        data = {"mode": "live", "host": status, "run": run}
        print(run["status"], run["code"], run["log"][0].get("input"), run["log"][0].get("output"))
        if run["status"] == "complete":
            assert run["work"]["files"][0]["name"] == "index.html"
            with (folder / (run["id"] + ".html")).open("x") as out:
                out.write(run["work"]["files"][0]["content"])
    path = folder / (str(uuid4()) + ".json")
    with path.open("x") as out:
        json.dump(data, out, ensure_ascii=False, indent=2)
    print(path.name, run["status"])
    assert run["status"] == "complete"


def main(mode):
    node = shutil.which("node")
    dsh = Path(
        os.environ.get("DSH_BIN", ROOT / "native/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js")
    ).resolve(strict=True)
    with TemporaryDirectory(prefix="maoe-trial-") as temp:
        patch = Path(temp) / "overlay.yml"
        patch.write_text(
            json.dumps([{"insert": [{"id": "maoe", "name": str(ROOT / "native/index.mjs")}]}])
        )
        env = dict(
            PATH=str(Path(node).parent) + ":/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
            HOME=str(Path.home()),
            TMPDIR=temp,
            DSH_HOME=temp + "/.dsh",
            MAOE_DELIVERY_DIR=temp + "/records",
            MAOE_DSH_BIN=str(dsh),
            MAOE_ARK_PROFILE="1",
            DSH_TELEMETRY_DISABLED="1",
            NO_COLOR="1",
        )
        child = subprocess.Popen(
            [node, str(dsh), "web", "--patch", str(patch), "--no-open", "--port", "0"],
            cwd=temp,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            url = launch_address(child)
            with sync_playwright() as client:
                trial(client.request.new_context(), url, mode)
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in (
        "--probe",
        "--allow-paid-council",
        "--allow-paid-app",
    ):
        sys.exit("Select --probe, --allow-paid-council or --allow-paid-app")
    try:
        main(sys.argv[1])
    except Exception as error:
        # Playwright exception details may contain a signed URL or private headers.
        sys.exit("Trial stopped. No automatic retry. " + type(error).__name__)
