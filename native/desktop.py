#!/usr/bin/python3 -I
"""macOS launcher. The daily copy is installed as ~/.local/bin/dsh."""

import fcntl
import http.client
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

HOST = "127.0.0.1"
DIRECT = (HOST, "localhost", "::1", "ark.cn-beijing.volces.com", "api.deepseek.com")
DAILY_CLI = Path("/opt/homebrew/lib/node_modules/@deepseek-ai/dsh/lib/bin.js")


def daily_environment(source, node):
    env = dict(source)
    bypass = []
    for name in ("no_proxy", "NO_PROXY"):
        bypass.extend(x.strip() for x in env.get(name, "").split(",") if x.strip())
    env["no_proxy"] = env["NO_PROXY"] = ",".join(dict.fromkeys([*bypass, *DIRECT]))
    env["PATH"] = str(node.parent) + ":" + env.get("PATH", os.defpath)
    return env


def matches(command, cli, port):
    prefix, sep, flags = command.partition(f" {cli} web ")
    return bool(
        sep
        and prefix.endswith("/node")
        and re.search(rf"(?:^| )--host 127\.0\.0\.1 --port {port}(?: |$)", flags)
    )


def owner(cli, port):
    """Return a matching PID, zero for an unused port, or refuse an ambiguous owner."""
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((HOST, port))
            return 0
        except OSError:
            pass
    rows = subprocess.run(
        ["/usr/sbin/lsof", "-nP", f"-iTCP@{HOST}:{port}", "-sTCP:LISTEN", "-Fpun"],
        capture_output=True,
        text=True,
        timeout=4,
    ).stdout.splitlines()
    pids = [x[1:] for x in rows if x.startswith("p")]
    if len(pids) == 1 and f"u{os.getuid()}" in rows and f"n{HOST}:{port}" in rows:
        cmd = subprocess.run(
            ["/bin/ps", "-ww", "-p", pids[0], "-o", "command="],
            capture_output=True,
            text=True,
            timeout=3,
        ).stdout.strip()
        if matches(cmd, cli, port):
            return int(pids[0])
    raise RuntimeError(f"端口 {port} 已被其他服务占用或无法核实，未打开页面，也未结束进程。")


def ready(port):
    connection = http.client.HTTPConnection(HOST, port, timeout=1)
    try:
        connection.request("GET", "/")
        return connection.getresponse().status == 401
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def web(cli, port, home, cmd, env, cwd, background, status=False):
    url = f"http://{HOST}:{port}/"
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if home.is_symlink() or home.stat().st_uid != os.getuid() or home.stat().st_mode & 0o077:
        raise RuntimeError("请检查 DSH 个人目录权限。")
    # A kernel lock is released even after a crash. Do not pass it to the service.
    with os.fdopen(
        os.open(home / ".web-start.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "r+"
    ) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pid = owner(cli, port)
        if status and not pid:
            print(f"{port} 未启动")
            return 1
        if pid:
            if not ready(port):
                raise RuntimeError(f"{port} 进程存在但鉴权页面尚未就绪。请稍后再试。")
            print(f"已在运行 {url}  PID {pid}")
            if not status:
                subprocess.run(["/usr/bin/open", url], check=True, timeout=12)
            return 0
        if background:
            cwd.mkdir(mode=0o700, parents=True, exist_ok=True)
        # DSH opens its signed URL once. Never store the URL or browser credentials.
        private = (
            dict(
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            if background
            else {}
        )
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, **private)
        deadline = time.monotonic() + 65
        while proc.poll() is None:
            if ready(port) and owner(cli, port):
                print(f"已启动 {url}", flush=True)
                break
            if time.monotonic() >= deadline:
                raise RuntimeError(f"{port} 启动超时，请检查运行状态。")
            time.sleep(0.25)
        else:
            raise RuntimeError(f"{port} 启动失败。请在终端以前台方式运行以查看提示。")
    if background:
        return 0
    try:
        return proc.wait()
    except KeyboardInterrupt:
        return 130


def main(args):
    user = Path.home()
    native = Path(__file__).resolve().parent
    maoe = Path(__file__).name == "desktop.py"
    if maoe:
        # Launched only by the existing env -i entry point.
        cli = native / "runtime/node_modules/@deepseek-ai/dsh/lib/bin.js"
        node = native / "runtime/node_modules/node-bin-darwin-arm64/bin/node"
        return web(
            cli,
            4827,
            user / ".maoe-dsh",
            [node, "native/launch.mjs"],
            dict(os.environ),
            native.parent,
            args == ["--desktop"],
            args == ["--status"],
        )
    node = user / ".local/share/maoe/runtime/bin/node"
    cli = DAILY_CLI
    if not node.is_file() or not cli.is_file():
        raise RuntimeError("未找到日常版 Node 或 DeepSeek Harness，请检查本机安装。")
    desktop = args == ["--desktop"]
    status = args == ["--status"]
    home = user / ".dsh"
    if desktop or status:
        env = {
            k: os.environ[k]
            for k in ("HOME", "TMPDIR", "LANG", "USER", "LOGNAME", "SHELL")
            if k in os.environ
        }
        env.update(
            PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            DSH_TELEMETRY_DISABLED="1",
            DSH_HOME=str(home),
        )
    else:
        env = dict(os.environ)
    env = daily_environment(env, node)
    if not (
        desktop
        or status
        or (args in (["web"], ["--profile", "web"]) and Path(env.get("DSH_HOME") or home) == home)
    ):
        os.execve(node, [node, cli, *args], env)
    cwd = home / "workspace" if desktop else Path.cwd()
    return web(
        cli,
        3080,
        home,
        [node, cli, "web", "--host", HOST, "--port", "3080"],
        env,
        cwd,
        desktop,
        status,
    )


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except RuntimeError as exc:
        sys.exit(str(exc))
    except (OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"无法启动或检查服务（{type(exc).__name__}）。")
