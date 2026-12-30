"""Exercise bundled DSH on an ephemeral loopback port without opening a browser."""

import json
import runpy
import socket
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch


def smoke():
    root = Path(__file__).resolve().parents[1]
    launch = runpy.run_path(str(root / "native/desktop.py"))
    cli, node, host = launch["CLI"], launch["NODE"], launch["HOST"]
    run, popen = subprocess.run, subprocess.Popen
    children, opened = [], []

    def guarded_run(args, **kwargs):
        if args[0] == "/usr/bin/open":
            opened.append(args[1])
            return subprocess.CompletedProcess(args, 0)
        return run(args, **kwargs)

    def tracked(args, **kwargs):
        child = popen(args, **kwargs)
        if args[0] == node:
            children.append(child)
        return child

    with tempfile.TemporaryDirectory(prefix="maoe-desktop-") as folder:
        temp = Path(folder).resolve()
        home = temp / ".maoe-independent"
        workspace = home / "workspace"
        env = {
            "HOME": str(temp),
            "TMPDIR": str(temp),
            "PATH": f"{node.parent}:/usr/bin:/bin:/usr/sbin:/sbin",
            "DSH_HOME": str(home / "profile"),
            "DSH_TELEMETRY_DISABLED": "1",
            "MAOE_TEST_HOME": str(temp),
            "MAOE_DELIVERY_DIR": str(home / "records"),
            "MAOE_LOCAL": "0",
            "MAOE_ARK_PROFILE": "0",
            "MAOE_DSH_BIN": str(cli),
            "NO_COLOR": "1",
        }
        # The Finder wrapper must not use any of the caller's profile overrides.
        checked = run(
            [root / "启动 MAOE.command", "--check"], cwd=temp, env=env,
            timeout=80, capture_output=True,
        )
        if checked.returncode or b"127.0.0.1:" in checked.stdout + checked.stderr:
            raise RuntimeError("Isolated self-check failed or exposed a launch address")
        if home.exists():
            raise RuntimeError("Self-check touched the caller's profile")
        print("Isolated signed check and empty caller profile passed.", flush=True)
        overlay = temp / "maoe.yml"
        overlay.write_text(json.dumps([
            {"insert": [{"id": "maoe-dsh", "name": str(root / "native/index.mjs")}]},
        ]))
        with socket.socket() as other:
            other.bind((host, 0))
            other.listen()
            port = other.getsockname()[1]
            try:
                launch["owner"](cli, port, workspace)
            except RuntimeError:
                print("Unrelated listener refused.", flush=True)
            else:
                raise AssertionError("foreign owner")
        cmd = [
            node, cli, "web", "--patch", root / "native/discussion.json", "--patch", overlay,
            "--host", host, "--port", str(port), "--no-open",
        ]

        def start():
            return launch["web"](home, port, cmd, env, background=True)

        with (
            patch.object(subprocess, "run", guarded_run),
            patch.object(subprocess, "Popen", tracked),
        ):
            for n in (1, 2):
                try:
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        results = [pool.submit(start) for _ in range(2)]
                        assert [f.result() for f in results] == [0, 0]
                    assert len(children) == n
                    assert launch["owner"](cli, port, workspace) == children[-1].pid
                    assert launch["status"](home, port) == 0
                    assert launch["web"](home, port, cmd, env, background=True, no_open=True) == 0
                    assert opened == [f"http://{host}:{port}/"] * n
                finally:
                    for child in children:
                        if child.poll() is None:
                            child.terminate()
                            try:
                                child.wait(timeout=15)
                            except subprocess.TimeoutExpired:
                                child.kill()
                                child.wait()
                assert not launch["owner"](cli, port, workspace)
                assert launch["status"](home, port) == 1
        print("Cold start, concurrent reuse, status, no-open, clean exit and restart passed.")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("请勿用 Python -O 关闭验收断言")
    smoke()
