"""Run on the configured Mac. Starts only short-lived DSHs in a private temporary HOME."""

import runpy
import socket
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch


def smoke():
    launch = runpy.run_path(str(Path(__file__).resolve().parents[1] / "native/desktop.py"))
    cli = launch["DAILY_CLI"]
    node = Path.home() / ".local/share/maoe/runtime/bin/node"
    host = launch["HOST"]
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

    with tempfile.TemporaryDirectory(prefix="dsh-startup-") as folder:
        temp = Path(folder)
        home = temp / ".dsh"
        env = launch["daily_environment"](
            {
                "PATH": "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
                "HOME": folder,
                "DSH_HOME": str(home),
                "DSH_TELEMETRY_DISABLED": "1",
                "HTTPS_PROXY": "http://127.0.0.1:1",
                "NO_COLOR": "1",
            },
            node,
        )
        with socket.socket() as other:
            other.bind((host, 0))
            other.listen()
            port = other.getsockname()[1]
            try:
                launch["owner"](cli, port)
            except RuntimeError:
                print("Unrelated listener refused.")
            else:
                raise AssertionError("foreign owner")
        cmd = [node, cli, "web", "--host", host, "--port", str(port), "--no-open"]

        def start():
            return launch["web"](cli, port, home, cmd, env, home / "workspace", True)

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
                    assert launch["owner"](cli, port) == children[-1].pid
                    assert opened == [f"http://{host}:{port}/"] * n
                finally:
                    for child in children:
                        if child.poll() is None:
                            child.terminate()
                            child.wait(timeout=15)
                assert not launch["owner"](cli, port)
        print("Cold start, concurrent reuse, clean exit and restart passed.")


if __name__ == "__main__":
    smoke()
