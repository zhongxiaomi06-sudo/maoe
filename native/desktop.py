"""macOS entry point for this installation of MAOE and its bundled DSH only."""

import fcntl
import http.client
import os
import re
import signal
import socket
import stat
import subprocess
import sys
import time
from pathlib import Path

HOST, PORT = "127.0.0.1", 4857
NATIVE = Path(__file__).resolve().parent
RUNTIME = NATIVE / "runtime/node_modules"
CLI = RUNTIME / "@deepseek-ai/dsh/lib/bin.js"
NODE = RUNTIME / "node-bin-darwin-arm64/bin/node"
OPTIONS = {"--desktop", "--status", "--local", "--ark-profile", "--no-open"}


def matches(command, cli, port):
    prefix = f"{NODE} {cli} web --patch {NATIVE / 'discussion.json'} --patch "
    if not command.startswith(prefix):
        return False
    return bool(re.fullmatch(
        rf"/(?:(?! --).)+/maoe\.yml --host 127\.0\.0\.1 --port {port}(?: --no-open)?",
        command[len(prefix):],
    ))


def owner(cli, port, workspace):
    """Refuse a wrong user, listener, working directory, runtime or plugin graph."""
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((HOST, port))
            return 0
        except OSError:
            pass
    failed = RuntimeError(f"端口 {port} 被占用或无法核实，未打开页面，也未结束进程。")
    lines = subprocess.run(
        ["/usr/sbin/lsof", "-nP", f"-iTCP@{HOST}:{port}", "-sTCP:LISTEN", "-Fpun"],
        capture_output=True, text=True, timeout=4,
    ).stdout.splitlines()
    pids = [x[1:] for x in lines if x.startswith("p")]
    if (len(pids) != 1 or not pids[0].isdigit() or f"u{os.getuid()}" not in lines
            or f"n{HOST}:{port}" not in lines):
        raise failed
    cwd = subprocess.run(
        ["/usr/sbin/lsof", "-a", "-p", pids[0], "-d", "cwd", "-Fn"],
        capture_output=True, text=True, timeout=4,
    ).stdout.splitlines()
    if "n" + str(workspace) not in cwd:
        raise failed
    command = subprocess.run(
        ["/bin/ps", "-ww", "-p", pids[0], "-o", "command="],
        capture_output=True, text=True, timeout=3,
    ).stdout.strip()
    if not matches(command, cli, port):
        raise failed
    return int(pids[0])


def ready(port):
    connection = http.client.HTTPConnection(HOST, port, timeout=1)
    try:
        connection.request("GET", "/maoe/api/status")
        return connection.getresponse().status in (401, 403)
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def check_home(home):
    info = home.lstat()
    if (home.resolve() != home or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise RuntimeError("请检查 MAOE 独立目录权限。")


def status(home, port):
    if home.exists() or home.is_symlink():
        check_home(home)
    pid = owner(CLI, port, home / "workspace")
    if not pid:
        print(f"{port} 未启动")
        return 1
    if not ready(port):
        raise RuntimeError(f"{port} 已有进程，鉴权尚未就绪。")
    print(f"已在运行 http://{HOST}:{port}/  PID {pid}")
    return 0


def web(home, port, command, env, *, background, no_open=False, specific=False):
    url = f"http://{HOST}:{port}/"
    home.mkdir(mode=0o700, exist_ok=True)
    check_home(home)
    # Release the startup lock after readiness, never pass it to the child.
    with os.fdopen(
        os.open(home / ".web-start.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "r+"
    ) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pid = owner(CLI, port, home / "workspace")
        if pid:
            if specific:
                raise RuntimeError("服务已运行。更改模型选项前，请先确认任务结束并停止原服务。")
            if not ready(port):
                raise RuntimeError(f"{port} 鉴权尚未就绪。")
            print(f"已在运行 {url}  PID {pid}")
            if not no_open:
                subprocess.run(["/usr/bin/open", url], check=True, timeout=12)
            return 0
        private = (
            dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                 start_new_session=True)
            if background else {}
        )
        workspace = home / "workspace"
        workspace.mkdir(mode=0o700, exist_ok=True)
        check_home(workspace)
        proc = subprocess.Popen(command, cwd=workspace, env=env, **private)
        try:
            deadline = time.monotonic() + 65
            while proc.poll() is None:
                if ready(port) and owner(CLI, port, home / "workspace"):
                    if background:
                        print(f"已在后台启动 {url}", flush=True)
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"{port} 启动超时。")
                time.sleep(0.25)
            else:
                raise RuntimeError(f"{port} 启动失败。请在终端以前台方式运行以查看提示。")
        except BaseException:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=20)
            raise
    if background:
        return 0
    try:
        return proc.wait()
    except KeyboardInterrupt:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=20)
        return 130


def main(args):
    checkout = NATIVE.parent
    if (checkout.parent / "binding.json").exists() or (
        checkout.name == "tool" and checkout.parent.parent.name == ".maoe-labs"
    ):
        raise RuntimeError("请使用已绑定的项目启动器")
    if set(args) - OPTIONS or ("--status" in args and args != ["--status"]):
        raise RuntimeError("请单独使用 --status 或 --check，其他选项见 docs/desktop-startup.md。")
    home = Path.home() / ".maoe-independent"
    if args == ["--status"]:
        return status(home, PORT)
    env = {key: os.environ[key] for key in ("HOME", "PATH", "TMPDIR") if key in os.environ}
    command = [NODE, NATIVE / "launch.mjs", *(arg for arg in args if arg != "--desktop")]
    return web(home, PORT, command, env, background="--desktop" in args,
               no_open="--no-open" in args, specific=bool(set(args) & {"--local", "--ark-profile"}))


if __name__ == "__main__":
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
    except RuntimeError as exc:
        sys.exit(str(exc))
    except (OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"无法启动或检查服务（{type(exc).__name__}）。")
