"""One private runtime and independent Git clone per registered project (macOS/Linux)."""

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LABS = Path.home() / ".maoe-labs"
REGISTRY = Path.home() / ".maoe-independent/intake/projects"
NODE = Path("native/runtime/node_modules/node-bin-darwin-arm64/bin/node")
ID = re.compile(r"[a-z][a-z0-9_-]{1,60}")
BRANCH = re.compile(r"lab/[0-9a-f]{16}")
SHA = re.compile(r"[a-f0-9]{64}")


def check(ok, error):
    if not ok:
        raise ValueError(error)


def private(path, create=False):
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    st = path.lstat()
    check(
        path.resolve() == path
        and path.is_dir()
        and not st.st_mode & 0o077
        and st.st_uid == os.getuid(),
        "需要本人所有的独立私有目录",
    )
    return path


def read(path, limit=65536):
    check(path.resolve() == path and path.is_file(), "文件路径异常")
    st = path.stat()
    check(
        st.st_uid == os.getuid()
        and st.st_nlink == 1
        and not st.st_mode & 0o077
        and st.st_size <= limit,
        "文件权限或大小异常",
    )
    return json.loads(path.read_text(encoding="utf-8"))


@contextlib.contextmanager
def lock(folder):
    with os.fdopen(
        os.open(folder / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "r+"
    ) as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as err:
            raise ValueError("该副本已在运行") from err
        yield


@contextlib.contextmanager
def project_lock(identity):
    """Share a stable inode with the JS controller, independently of the lab PID lock."""
    check(isinstance(identity, str) and re.fullmatch(r"[0-9]+-[0-9]+", identity), "项目身份异常")
    owner = Path.home()
    check(
        owner.is_absolute()
        and ".." not in owner.parts
        and REGISTRY == owner / ".maoe-independent/intake/projects"
        and LABS not in ROOT.parents
        and not (ROOT.parent / "binding.json").exists(),
        "请使用主仓控制器",
    )
    with contextlib.ExitStack() as stack:

        def opened(name, flags, parent=None):
            fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=parent)
            stack.callback(os.close, fd)
            return fd

        # Resolve every component relative to an open directory. O_NOFOLLOW
        # on just the final lock file cannot protect a redirected parent.
        directory = os.O_RDONLY | os.O_DIRECTORY
        current = opened(owner.anchor, directory)
        for part in owner.parts[1:]:
            current = opened(part, directory, current)
        check(os.fstat(current).st_uid == os.getuid(), "主控目录异常")
        for part in (".maoe-independent", "project-locks"):
            if part == "project-locks":
                with contextlib.suppress(FileExistsError):
                    os.mkdir(part, 0o700, dir_fd=current)
            current = opened(part, directory, current)
            st = os.fstat(current)
            check(st.st_uid == os.getuid() and not st.st_mode & 0o077, "项目锁目录不私有")

        name = identity + ".lock"
        fd = opened(name, os.O_CREAT | os.O_RDWR, current)
        st = os.fstat(fd)
        check(
            stat.S_ISREG(st.st_mode)
            and st.st_uid == os.getuid()
            and st.st_nlink == 1
            and stat.S_IMODE(st.st_mode) == 0o600,
            "项目锁文件异常",
        )
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as err:
            raise ValueError("本项目正在执行或复检，请稍后重试") from err
        check(
            os.path.samestat(st, os.stat(name, dir_fd=current, follow_symlinks=False)),
            "项目锁已变更",
        )
        # Never unlink. Closing the descriptor releases the lock even on exit.
        yield


def protect(key):
    """Hold an existing registration for a manual test, without executing commands."""
    info = profile(key, allow_main=True)
    with project_lock(info["identity"]):
        check(profile(key, allow_main=True) == info, "项目登记已变更")
        print(f"{key} 已进入测试保护，按回车或关闭输入结束保护。", flush=True)
        sys.stdin.readline()


def git(repo, *args):
    if args and args[0] == "status":
        args = ("--no-optional-locks", *args)  # Do not refresh the index during inspection.
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(repo), *args], text=True, stderr=subprocess.PIPE
    ).strip()


def launcher(key):
    # Load the controller before any code (including Python or Node) from a checkout.
    return (
        "#!/bin/zsh -f\numask 077\n"
        "exec /usr/bin/env -i PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin "
        'HOME="$HOME" /usr/bin/python3 -IB '
        + shlex.quote(str(ROOT / "tools/lab.py"))
        + " run "
        + shlex.quote(key)
        + ' "$@"\n'
    )


def profile(key, *, allow_main=False):
    check(bool(ID.fullmatch(key)) and (allow_main or key != "maoe"), "请选择登记过的业务项目")
    info = read(private(private(REGISTRY) / key) / "project.json")
    check("activationRequired" not in info, "换根后需要单独确认启用")
    check(
        not os.path.lexists(REGISTRY.parent.parent / "registry-migrations" / key / "pending"),
        "登记迁移尚未收尾，请先核对恢复记录",
    )
    check(info["id"] == key and info["parked"] is False, "项目已停用或标识不符")
    root = Path(info["root"])
    st = root.lstat()
    check(
        root.resolve() == root
        and root.is_dir()
        and root != Path.home()
        and info["identity"] == f"{st.st_dev}-{st.st_ino}",
        "项目目录已变更",
    )
    if key == "maoe":
        check(root == ROOT, "主仓登记仍指向其他目录，拒绝关联")
        return info
    for target in (LABS, ROOT):
        check(
            not (root == target or root in target.parents or target in root.parents),
            "业务目录与工具目录重叠",
        )
    return info


def port_for_lab():
    used = {read(file)["port"] for file in LABS.glob("*/binding.json")}
    for _ in range(100):
        port = 20000 + secrets.randbelow(10000)
        if port in used:
            continue
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise ValueError("未找到空闲端口")


def environment(home, key, port, models=False):
    return dict(
        HOME=str(home),
        TMPDIR=str(home / "tmp"),
        PATH=os.environ["PATH"],
        LANG="en_US.UTF-8",
        MAOE_LAB_ID=key,
        MAOE_LAB_PORT=str(port),
        MAOE_LAB_MODELS="1" if models else "0",
        DSH_TELEMETRY_DISABLED="1",
    )


def node(tool):
    return str(tool / NODE) if (tool / NODE).is_file() else "node"


def controller_env():
    return dict(
        HOME=str(Path.home()),
        PATH=os.environ["PATH"],
        LANG="en_US.UTF-8",
        DSH_TELEMETRY_DISABLED="1",
    )


def ensure_git(key):
    """Only the trusted controller may establish the registered project's Git boundary."""
    profile(key, allow_main=True)
    result = subprocess.run(
        [node(ROOT), "tools/intake.mjs", "git-init", key],
        cwd=ROOT,
        env=controller_env(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=90,
    )
    if result.returncode:
        reasons = {
            "GIT_NESTED": "项目位于父仓内，不能自动建立嵌套仓库",
            "GIT_INVALID": "项目 Git 目录异常，请先复核",
            "GIT_UNAVAILABLE": "未找到本机 Git",
            "CLOUD_AUTH": "GitHub 账号不可用或与项目绑定不符",
            "CLOUD_CREATE": "GitHub 私有仓库创建未确认，请复核同名仓库与权限",
            "CLOUD_BUSY": "GitHub 绑定正在写入，请稍后重试",
            "CLOUD_DUPLICATE": "该 GitHub 仓库已关联其他项目",
            "CLOUD_ORIGIN": "Git 远端异常或有其他配置，未覆盖",
            "CLOUD_MISMATCH": "GitHub 绑定或写权限不符",
            "CLOUD_UNAVAILABLE": "GitHub 仓库暂时无法验证",
            "CLOUD_UNREACHABLE": "无法读取 GitHub 仓库的远端引用",
        }
        message = next((v for k, v in reasons.items() if k in result.stderr), "项目 Git 检查未通过")
        raise ValueError(message)
    info = json.loads(result.stdout)
    check(
        isinstance(info, dict)
        and type(info.get("created")) is bool
        and re.fullmatch(r"[0-9]+-[0-9]+", info["identity"])
        and (info["head"] is None or re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", info["head"])),
        "Git 元数据异常",
    )
    check(
        isinstance(info.get("cloud"), dict) and info["cloud"].get("verified") is True,
        "GitHub 远端未验证",
    )
    return info


def existing_git_pin(key, record):
    """Bind the physical .git to the existing owner pin. Never discover a parent repo."""
    project = profile(key)
    directory = Path(project["root"]) / ".git"
    info = directory.lstat()
    check(
        stat.S_ISDIR(info.st_mode)
        and info.st_uid == os.getuid()
        and directory.resolve() == directory,
        "需要已登记的普通 Git 目录",
    )
    pin = read(private(REGISTRY.parent.parent / "git-remotes") / (key + ".json"))
    check(
        pin["id"] == key and pin["identity"] == project["identity"] == record["identity"]
        and pin["git"] == f"{info.st_dev}-{info.st_ino}",
        "Git 目录与原登记不一致",
    )
    return pin


def inspect_existing_git(key, home, record, pin):
    # Reuse the normal layout and HEAD checks with initialize=false in the
    # linked lab's no-model intake. Never consume the engineering contract stdin.
    env = environment(home, key, record["port"], models=False)
    env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
    result = subprocess.run(
        [node(ROOT), "tools/intake.mjs", "git-status", key],
        cwd=ROOT,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
    )
    check(result.returncode == 0, "原有 Git 目录未通过本机检查")
    info = json.loads(result.stdout)
    check(
        info.get("created") is False and info.get("identity") == pin["git"] and "cloud" not in info,
        "Git 检查与原登记不一致",
    )


def clone_dependencies(tool):
    # Copy-on-write on APFS. Never symlink editable dependencies back into main.
    for folder in ["native/runtime", "web", "tools/spatial"]:
        rel = Path(folder) / "node_modules"
        src = ROOT / rel
        check(src.is_dir() and src.resolve() == src, "先安装主仓的 Node 依赖")
        check(
            (ROOT / folder / "package-lock.json").read_bytes()
            == (tool / folder / "package-lock.json").read_bytes(),
            "请先提交依赖锁文件",
        )
        if sys.platform == "darwin":
            subprocess.run(["/bin/cp", "-cR", src, tool / rel], check=True)
        else:
            shutil.copytree(src, tool / rel, symlinks=True)


def seed_registration(home, master):
    """Copy only the selected registration and its current path/hash index, never source."""
    key, version = master["id"], master["version"]
    check(SHA.fullmatch(version), "登记版本异常")
    versions = private(REGISTRY / key / "versions")
    snapshot = read(versions / (version + ".json"), 8 * 1024 * 1024)
    files = snapshot["files"]
    index = {"id": key, "include": master["include"]}
    if "documentIndex" in master:
        policy = master["documentIndex"]
        check(
            isinstance(policy, dict)
            and set(policy) == {"version", "references"}
            and type(policy["version"]) is int
            and policy["version"] == 1
            and isinstance(policy["references"], list)
            and snapshot.get("documentIndex") == policy,
            "文档索引策略异常",
        )
        index["documentIndex"] = {"version": 1, "references": policy["references"]}
    index["files"] = files
    canonical = json.dumps(index, ensure_ascii=False, separators=(",", ":")).encode()
    check(
        snapshot["version"] == version
        and hashlib.sha256(canonical).hexdigest() == version
        and isinstance(files, list)
        and all(set(entry) == {"path", "hash"} for entry in files),
        "登记清单与版本不符",
    )
    entry = home
    for part in (".maoe-independent", "intake", "projects", key):
        entry = private(entry / part, True)
    for part in ("versions", "issues", "runs", "evidence"):
        private(entry / part, True)
    fields = (
        "id",
        "root",
        "group",
        "name",
        "include",
        "documentIndex",
        "focus",
        "rules",
        "origin",
        "identity",
        "version",
        "parked",
        "checked",
    )
    local = {k: master[k] for k in fields if k in master}
    local.update(references=[], previous=None)
    skipped = {k: snapshot.get("skipped", {}).get(k, 0) for k in ("linked", "large")}
    local_index = dict(version=version, files=files, skipped=skipped)
    if "documentIndex" in index:
        local_index["documentIndex"] = index["documentIndex"]
    for path, value in (
        (entry / "project.json", local),
        (
            entry / "versions" / (version + ".json"),
            local_index,
        ),
    ):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        path.chmod(0o600)


def check_index(master):
    """Check the live document policy with the controller before mirroring a full lab."""
    result = subprocess.run(
        [node(ROOT), "tools/intake.mjs", "check", master["id"]],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=True,
        env=controller_env(),
    )
    evidence = json.loads(result.stdout)
    check(
        evidence["id"] == master["id"]
        and evidence["version"] == master["version"]
        and evidence["changed"] is False
        and not evidence.get("skipped"),
        "主登记版本已变更或存在漏扫，先复核",
    )


def verify_existing(key):
    """Probe the exact recorded origin without provisioning any Git metadata."""
    result = subprocess.run(
        [node(ROOT), "tools/visibility.mjs", key, "--preview"],
        cwd=ROOT,
        env=controller_env(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=90,
    )
    check(result.returncode == 0, "无法复核已绑定的 GitHub 仓库")
    data = json.loads(result.stdout)
    check(
        data.get("readOnly") is True
        and data["id"] == key
        and data["pinned"] == data["observed"]
        and data["observed"] in ("public", "private"),
        "仓库绑定有变化",
    )


def create(key, linked=False, release=None):
    master = profile(key)
    if release:
        check("documentIndex" in master and not linked, "请先核对文档索引并从独立副本开始")
        ref = installed_release(release)
        verify_existing(key)
    with lock(private(LABS, True)):
        dest = LABS / key
        check((ROOT.parent / "binding.json").exists() is False, "请从主窗口创建副本")
        check(not dest.exists() and not dest.is_symlink(), "已有副本，保留现有改动")
        with tempfile.TemporaryDirectory(prefix=".new-", dir=LABS) as temp:
            staging = Path(temp)
            folder = private(staging / key, True)
            home = private(folder / "home", True)
            private(home / "tmp", True)
            tool = folder / "tool"
            branch = "lab/" + secrets.token_hex(8)
            git(
                ROOT,
                "clone",
                "--no-local",
                "--no-tags",
                "--single-branch",
                "--quiet",
                str(ROOT),
                str(tool),
            )
            head = git(tool, "rev-parse", "HEAD")
            check(head == git(ROOT, "rev-parse", "HEAD"), "主仓版本变更，请重试")
            if release:
                git(tool, "fetch", "--no-tags", "--no-recurse-submodules", str(ROOT), ref)
                check(git(tool, "rev-parse", "FETCH_HEAD") == release, "版本已变化")
                git(
                    tool,
                    "-c",
                    "core.hooksPath=/dev/null",
                    "merge",
                    "--ff-only",
                    "--no-overwrite-ignore",
                    release,
                )
                head = git(tool, "rev-parse", "HEAD")
                check(head == release and installed_release(release) == ref, "版本已变化")
            remote = git(ROOT, "remote", "get-url", "origin")
            check(
                bool(re.fullmatch(r"(https://github.com/|git@github.com:)[\w.-]+/[\w.-]+", remote)),
                "仅支持无凭据的 GitHub 远端",
            )
            git(tool, "remote", "set-url", "origin", remote)
            git(tool, "switch", "-qc", branch)
            port = port_for_lab()
            if linked or "documentIndex" in master:
                if not linked:
                    check_index(master)
                    clone_dependencies(tool)
                seed_registration(home, master)
                check(profile(key) == master, "主登记已变化，请重新关联")
                if release:
                    verify_existing(key)
                else:
                    ensure_git(key)
            else:
                ensure_git(key)
                clone_dependencies(tool)
                fields = ("id", "root", "group", "name", "include", "focus", "rules", "origin")
                local = {k: master[k] for k in fields}
                local["references"] = []
                result = subprocess.run(
                    [node(tool), "tools/intake.mjs", "import"],
                    cwd=tool,
                    text=True,
                    input=json.dumps([local]),
                    capture_output=True,
                    check=True,
                    env=environment(home, key, port),
                )
                check(
                    json.loads(result.stdout)[0]["version"] == master["version"],
                    "主登记版本已变更，先复核",
                )
            record = dict(
                id=key,
                port=port,
                branch=branch,
                base=head,
                identity=master["identity"],
                version=master["version"],
                controller=str(ROOT),
            )
            (folder / "binding.json").write_text(json.dumps(record, indent=2) + "\n")
            (folder / "binding.json").chmod(0o600)
            (folder / "启动.command").write_text(launcher(key))
            (folder / "启动.command").chmod(0o700)
            # The intake subprocess has already released its own project lock.
            # Only publish this checkout if its registration is still current.
            with project_lock(master["identity"]):
                check(profile(key) == master, "主登记已变化，请重新关联")
                folder.rename(dest)
    if not linked:
        print(dest / "启动.command")


def binding(key):
    master = profile(key)
    folder = private(private(LABS) / key)
    record = read(folder / "binding.json")
    check(
        record["id"] == key
        and ROOT == Path(record["controller"])
        and BRANCH.fullmatch(record["branch"])
        and 20000 <= record["port"] < 30000
        and master["identity"] == record["identity"],
        "绑定已变化",
    )
    tool = folder / "tool"
    check(
        tool.resolve() == tool and (tool / ".git").is_dir() and not (tool / ".git").is_symlink(),
        "工具副本不可用",
    )
    home = private(folder / "home")
    projects = private(home / ".maoe-independent/intake/projects")
    check([p.name for p in projects.iterdir()] == [key], "只允许一个项目")
    info = read(private(projects / key) / "project.json")
    check(
        not info["parked"]
        and "activationRequired" not in info
        and all(info[k] == master[k] for k in ("id", "root", "identity", "include"))
        and info.get("documentIndex") == master.get("documentIndex")
        and info["references"] == [],
        "副本和主登记不一致",
    )
    return folder, tool, home, record


def account_path(key, create=False):
    check(ID.fullmatch(key), "项目标识无效")
    check(
        LABS not in ROOT.parents and not (ROOT.parent / "binding.json").exists(), "请使用主仓控制器"
    )
    folder = private(REGISTRY.parent.parent) / "accounts"
    if create or folder.exists() or folder.is_symlink():
        check(private(folder, create).stat().st_mode & 0o777 == 0o700, "关联目录权限异常")
    return folder / (key + ".json")


def account_record(key, record=None):
    if key == "maoe":
        record = profile(key, allow_main=True)
        port = 0
    else:
        record = record or binding(key)[3]
        port = record["port"]
        check(type(port) is int, "绑定端口无效")
    return dict(id=key, controller=str(ROOT), identity=record["identity"], port=port)


def linked(key, record=None):
    path = account_path(key)
    if not path.exists() and not path.is_symlink():
        return False
    marker = read(path)
    check(
        path.stat().st_mode & 0o777 == 0o600
        and marker == account_record(key, record)
        and type(marker["port"]) is int,
        "关联与当前绑定不符，请先解除旧关联",
    )
    return True


def connect(key):
    path = account_path(key)
    if key != "maoe" and not (LABS / key).exists():
        create(key, linked=True)
    else:
        account_record(key)
        linked(key)
        ensure_git(key)
    data = account_record(key)
    if not linked(key):
        path = account_path(key, create=True)
        # Exclusive creation prevents replacing another registration or following a link.
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
            json.dump(data, stream)
    check(linked(key), "关联未完成")


def disconnect(key):
    # Revocation must work even if a project has since been parked or moved.
    path = account_path(key)
    if path.exists() or path.is_symlink():
        check(read(path)["id"] == key, "关联标识不符")
        path.unlink()


def connections(key=None, *, enable=False):
    if key is not None:
        check(ID.fullmatch(key), "项目标识无效")
    ids = (
        [key]
        if key
        else sorted(p.name for p in private(REGISTRY).iterdir() if ID.fullmatch(p.name))
    )
    results = []
    for project in ids:
        try:
            if enable:
                connect(project)
            else:
                profile(project, allow_main=True)
            results.append({"id": project, "connected": linked(project)})
        except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as exc:
            message = str(exc) if type(exc) is ValueError else "请核对登记、绑定和私有目录"
            results.append({"id": project, "connected": False, "error": message})
    print(json.dumps(results, ensure_ascii=False))
    return int(any("error" in row for row in results))


def supervise(args, cwd, env, verify):
    verify()
    child = subprocess.Popen(args, cwd=cwd, env=env)
    previous = {}
    try:
        for sig in (signal.SIGINT, signal.SIGTERM):
            previous[sig] = signal.signal(
                sig, lambda _sig, _frame: child.terminate() if child.poll() is None else None
            )
        while True:
            try:
                return child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                verify()
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def order(
    key, action, sha=None, *, media=False, engineer=False, release=None, public_packages=False,
    existing_git=False,
):
    check(not (media and engineer), "订单入口异常")
    check(type(existing_git) is bool, "Git 选项无效")
    if existing_git:
        check(
            engineer and key != "maoe" and action in (
                "preview", "run", "accept", "status", "history", "auditRoute",
                "auditReceipts", "auditBaseline", "auditTest", "auditDrift",
            ),
            "--existing-git 仅限已关联项目的工程预览、执行、接受和只读核对",
        )
    allowed = ("preview", "run") if media else ("preview", "run", "stop", "status")
    audits = (
        "auditReceipts", "auditBaseline", "auditFailures", "auditDrift", "auditRoute", "auditTest",
        "auditNative", "auditEngineering",
    )
    if engineer:
        allowed += (
            "resume",
            "accept",
            "acceptNative",
            "history",
            "replay",
            "platform",
            "withdraw",
            "compose",
            "verifyHost",
            "verifyFace",
            "probeTest",
            "probeDesktop",
            "composeNative",
        )
        allowed += ("retryReserved", "retryAfterWait", "retryFailedRepair", "retryReviewedRepair")
        allowed += audits
        allowed += ("retryTruncated", "retryTruncatedAfterWait", "planContinuation", "continueOnce")
    check(action in allowed, "订单操作异常")
    if action == "probeDesktop":
        check(key != "maoe", "桌面诊断仅允许已关联的隔离项目")
    face = action == "verifyFace"
    engineering_audit = action == "auditEngineering"
    pinned = face or engineering_audit
    if face:
        check(key != "maoe", "卡面复检只允许已关联的业务项目")
        check(
            isinstance(release, str) and re.fullmatch(r"[0-9a-f]{40}", release),
            "卡面复检需要指定完整的受信版本",
        )
        check(type(public_packages) is bool, "公共包选项无效")
    elif engineering_audit:
        check(key != "maoe" and public_packages is False, "工程复检仅允许本机已关联项目")
        check(release is None or re.fullmatch(r"[0-9a-f]{40}", release), "工具版本无效")
    else:
        check(release is None and public_packages is False, "该订单操作不允许指定构建参数")
    check(
        sha is None if action in ("preview", "history") else SHA.fullmatch(sha or ""),
        "订单摘要无效",
    )
    if key == "maoe":
        record = None
        env = controller_env()
    else:
        _, tool, home, record = binding(key)
        env = environment(home, key, record["port"], True)
        if engineering_audit and release is None:
            release = record["base"]
    env["MAOE_LINKED"] = "1"
    pin = None

    def verify():
        if record is not None:
            check(binding(key)[3] == record, "项目绑定已改变")
        check(linked(key, record), "请先关联本项目")
        if pin is not None:
            check(existing_git_pin(key, record) == pin, "Git 绑定已变更")
            check(git(tool, "rev-parse", "HEAD") == record["base"], "工具副本版本已变更")
        if pinned:
            check(record.get("base") == release and git(tool, "rev-parse", "HEAD") == release,
                  "工具副本与登记版本不一致")

    # Inherit stdin without copying the order or storing the request in argv.
    # Continuation verifies the existing cloud contract. Never initialize or repair Git here.
    exempt = (
        "status",
        "stop",
        "history",
        "withdraw",
        "compose",
        "verifyHost",
        "probeTest",
        "probeDesktop",
        "composeNative",
        "acceptNative",
        "planContinuation",
        "continueOnce",
    )
    if existing_git:
        verify()
        pin = existing_git_pin(key, record)
        installed_release(record["base"])
        verified_tool(tool, record, record["base"])
        inspect_existing_git(key, home, record, pin)
        # The original engineer action still performs its contract and cloud
        # checks. Do not pass a bypass flag or additional authority to Node.
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
    elif pinned:
        # Check the linked project before reading the local release tree.
        # supervise repeats the binding and tool HEAD checks before spawn.
        verify()
        installed_release(release)
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
    elif action not in (*exempt, *audits):
        verify()
        ensure_git(key)
    if media:
        args = [node(ROOT), "tools/ark_generate.mjs"] + (["--approve", sha] if sha else [])
    else:
        script = "tools/engineer.mjs" if engineer else "tools/order.mjs"
        args = [node(ROOT), script, action] + ([sha] if sha else [])
        if pinned:
            args.append(release)
            if public_packages:
                args.append("--public-packages")
    return supervise(args, ROOT, env, verify)


def build_baseline(key, release, public_packages=False, audit_pair=False, *, preview_pair=False):
    """Preview and seal the selected project without creating a model order."""
    check(not (audit_pair and preview_pair), "双端核验与双端预览不可同时指定")
    check(not ((audit_pair or preview_pair) and public_packages), "只读双端检查不能取包")
    check(release and re.fullmatch(r"[0-9a-f]{40}", release), "需要指定受信构建版本")
    folder, tool, home, record = binding(key)
    with lock(folder):
        check(record.get("base") == release, "工具副本与登记版本不一致")
        installed_release(release)
        check(git(tool, "rev-parse", "HEAD") == release, "工具副本尚未适配该版本")
        check(linked(key, record), "项目尚未关联")

        def verify():
            check(binding(key)[3] == record and linked(key, record), "绑定已变更")
            check(git(tool, "rev-parse", "HEAD") == release, "请重新确认工具版本")

        env = environment(home, key, record["port"], False)
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
        arguments = [node(ROOT), "tools/build-baseline.mjs", release]
        if audit_pair:
            arguments.append("--audit-pair")
        elif preview_pair:
            arguments.append("--preview-pair")
        elif public_packages:
            arguments.append("--public-packages")
        return supervise(arguments, ROOT, env, verify)


def run(key, no_open, models, offline=False):
    check(not (models and offline), "离线模式和副本模型模式不可同时选择")
    folder, tool, home, record = binding(key)
    with lock(folder):
        shared = not offline and not models and linked(key, record)
        installed = (
            not shared
            and (tool / "native/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js").is_file()
        )
        if installed and "documentIndex" in profile(key):
            # Legacy checkouts cannot enforce the new document boundary.
            # Keep the private HOME and any local tool edits untouched.
            compatible = (tool / "web/doc-index.mjs").is_file()
            check(compatible or not models, "独立模型模式需要支持文档索引的工具副本")
            installed = compatible
        check(not models or installed, "轻量副本没有独立依赖，不能使用 --models")
        ensure_git(key)
        if shared or not installed:
            tool = ROOT
        env = environment(home, key, record["port"], shared or models)
        if shared:
            env["MAOE_LINKED"] = "1"

        def verify():
            check(binding(key)[3] == record, "项目绑定已改变，副本已停止")
            if shared:
                check(linked(key, record), "关联已撤销，副本已停止")

        args = [node(tool), "native/launch.mjs", "--no-open" if no_open else "--open"]
        entry = home / ".maoe-independent/lab-entry.url"
        if entry.exists():
            check(entry.resolve() == entry and entry.is_file(), "入口文件异常")
            entry.unlink()
        return supervise(args, tool, env, verify)


def verified_tool(tool, record, release):
    """Confirm the linked checkout as well as the controller. Never refresh the index."""
    check(
        record.get("base") == release
        and git(tool, "rev-parse", "--verify", "HEAD") == release
        and git(tool, "branch", "--show-current") == record["branch"]
        and not git(tool, "status", "--porcelain", "-uall", "--ignore-submodules=none")
        and all(
            row.startswith("H ")
            for row in git(tool, "ls-files", "-vz").rstrip("\0").split("\0")
        ),
        "副本分支、版本、工作树或索引不符",
    )


def installed_release(commit):
    """A named local RC must exactly match the controller, even uncommitted 025 files.

    No git add, index writes, checkouts, cache refresh or expansion of .gitignore.
    Only regular files already in the explicitly selected release may be read.
    """
    check(isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit), "版本编号无效")
    ref = "refs/maoe/releases/" + commit
    check(git(ROOT, "rev-parse", "--verify", ref + "^{commit}") == commit, "未登记该工具版本")
    git(ROOT, "merge-base", "--is-ancestor", "HEAD", commit)
    entries = {}
    for item in git(ROOT, "ls-tree", "-rz", commit).rstrip("\0").split("\0"):
        header, name = item.split("\t", 1)
        mode, kind, blob = header.split(" ")
        check(kind == "blob" and mode in ("100644", "100755"), "不允许链接或嵌套仓库")
        entries[name] = (mode, blob)
    actual = git(ROOT, "ls-files", "-z", "-c", "-o", "--exclude-standard").rstrip("\0").split("\0")
    check(set(actual) == set(entries) and len(actual) == len(entries), "主控存在未复核的文件")
    for name, (mode, blob) in entries.items():
        path = ROOT / name
        st = path.lstat()
        check(
            path.resolve() == path
            and path.is_file()
            and st.st_nlink == 1
            and st.st_uid == os.getuid()
            and st.st_size <= 32 * 1024 * 1024
            and bool(st.st_mode & 0o111) == (mode == "100755"),
            "工具文件身份异常",
        )
        content = path.read_bytes()
        # Git object identity, not an authentication signature.
        actual_hash = hashlib.sha1(b"blob %d\0" % len(content) + content, usedforsecurity=False)
        check(actual_hash.hexdigest() == blob, "主控内容与已复核版本不一致")
    return ref


def refresh(key, release=None):
    """Advance to clean main or an exact host snapshot. Never overwrite a lab."""
    folder, tool, _, record = binding(key)
    with lock(folder), project_lock(record["identity"]):
        check(binding(key)[3] == record, "绑定已变化，请重新复核")
        if release is None:
            check(
                git(ROOT, "branch", "--show-current") == "main"
                and not git(ROOT, "status", "--porcelain"),
                "请先切换到已核对且干净的主线",
            )
            ref = "refs/heads/main"
        else:
            ref = installed_release(release)
        head = git(tool, "rev-parse", "HEAD")
        original = dict(record)

        def unchanged(expected, branch):
            check(
                not git(
                    tool,
                    "status",
                    "--porcelain",
                    "--untracked-files=all",
                    "--ignore-submodules=none",
                )
                and all(
                    row.startswith("H ")
                    for row in git(tool, "ls-files", "-vz").rstrip("\0").split("\0")
                )
                and binding(key)[3] == original
                and git(tool, "branch", "--show-current") == branch
                and git(tool, "rev-parse", "HEAD") == expected,
                "副本有未提交的改动、绑定变更或分支不符",
            )

        unchanged(head, record["branch"])
        target = release or git(ROOT, "rev-parse", "HEAD")
        if target == record["base"]:
            git(tool, "merge-base", "--is-ancestor", target, "HEAD")
            print(target)
            return
        git(
            tool,
            "-c",
            "core.hooksPath=/dev/null",
            "fetch",
            "--no-tags",
            "--no-recurse-submodules",
            str(ROOT),
            ref,
        )
        check(git(tool, "rev-parse", "FETCH_HEAD") == target, "主线已变动")
        git(tool, "merge-base", "--is-ancestor", record["base"], target)
        check(
            not git(
                tool,
                "diff",
                "--name-only",
                record["base"],
                target,
                "--",
                ":(glob)**/package-lock.json",
                "uv.lock",
                ":(glob)**/Cargo.lock",
            ),
            "依赖版本变化，请先独立安装并复核",
        )
        ancestor = git(tool, "merge-base", target, head)
        check(ancestor in (target, head), "有独立提交，请先在副本整理并复测，未覆盖")
        if ancestor == head and head != target:
            if release:
                check(installed_release(release) == ref, "主控已变化")
            unchanged(head, record["branch"])
            git(
                tool,
                "-c",
                "core.hooksPath=/dev/null",
                "merge",
                "--ff-only",
                "--no-overwrite-ignore",
                target,
            )
        expected = target if ancestor == head else head
        unchanged(expected, record["branch"])
        new = dict(record, base=target)
        if expected == target:
            new["branch"] = "lab/" + secrets.token_hex(8)
            git(tool, "-c", "core.hooksPath=/dev/null", "switch", "-qc", new["branch"])
        unchanged(expected, new["branch"])
        with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as tmp:
            json.dump(new, tmp, indent=2)
        os.replace(tmp.name, folder / "binding.json")
        record.update(new)
        print(target)


def inspect_changes(tool, record):
    check(git(tool, "branch", "--show-current") == record["branch"], "分支与登记不符")
    head = git(tool, "rev-parse", "HEAD")
    check(re.fullmatch(r"[a-f0-9]{40}", record["base"]), "副本基线异常")
    git(tool, "merge-base", "--is-ancestor", record["base"], head)
    check(not git(tool, "status", "--porcelain"), "有未提交或未跟踪的文件")
    commits = record["base"] + ".." + head
    check(not git(tool, "rev-list", "--merges", commits), "请先线性整理工具提交")
    check(git(tool, "rev-list", "--count", commits) != "0", "没有工具改动")
    git(tool, "diff", "--check", commits)
    # Review every commit of a prospective PR, not just the final tree.
    for commit in git(tool, "rev-list", commits).splitlines():
        email = git(tool, "show", "-s", "--format=%ae%n%ce", commit).splitlines()
        check(
            len(email) == 2
            and all(
                re.fullmatch(r"[\w.+-]+@users\.noreply\.github\.com", address) for address in email
            ),
            "请为作者和提交者使用 GitHub 隐私邮箱",
        )
        names = git(
            tool, "diff-tree", "--no-renames", "--no-commit-id", "-r", "--name-only", "-z", commit
        )
        for name in names.rstrip("\0").split("\0"):
            check(
                re.fullmatch(
                    r"(?:web|native|src|tools|tests|docs|adapters|specs)/[^\x00-\x1f]+|README\.md",
                    name,
                )
                and not any(
                    x.startswith(".") or x in ("node_modules", "evidence", "target")
                    for x in Path(name).parts
                ),
                "含范围外的文件",
            )
            item = git(tool, "ls-tree", commit, "--", ":(literal)" + name)
            check(
                not item or item.startswith(("100644 blob ", "100755 blob ")),
                "拒绝软链接或嵌套仓库",
            )
        patch = git(tool, "show", "--format=%B", "--no-ext-diff", "--no-textconv", commit)
        check(
            not re.search(
                r"(?i)binary files|/(users|home)/|card_\d+_ext|BEGIN .*PRIVATE KEY|"
                r"\b(?:sk-|ark-|ghp_|github_pat_)[\w-]{15,}|"
                r"(?:password|api[_-]?key|secret|token|sign)\s*[:=]\s*['\"][^'\"]{10,}",
                patch,
            ),
            "差异包含敏感内容、项目编号或二进制",
        )
    return head, git(tool, "diff", "--stat", commits)


def review(key, approved=None):
    folder, tool, _, record = binding(key)
    guard = project_lock(record["identity"]) if approved else contextlib.nullcontext()
    with lock(folder), guard:
        check(binding(key)[3] == record, "绑定已变化，请重新复核")
        head, summary = inspect_changes(tool, record)
        print(summary)
        if not approved:
            print(f"待人工复核 · {record['branch']} · {head}")
            return
        check(approved == head, "批准的提交与当前提交不同")
        remote = git(ROOT, "remote", "get-url", "origin")
        match = re.fullmatch(r"(?:https://github.com/|git@github.com:)([\w.-]+/[\w.-]+)", remote)
        check(
            match
            and git(tool, "remote", "get-url", "--push", "--all", "origin") == remote
            and git(ROOT, "remote", "get-url", "--push", "--all", "origin") == remote,
            "请核对主仓和副本的唯一 GitHub 地址",
        )
        repo = match[1].removesuffix(".git")
        gh = [
            "gh",
            "pr",
            "create",
            "--repo",
            "github.com/" + repo,
            "--base",
            "main",
            "--head",
            record["branch"],
            "--draft",
            "--title",
            "MAOE 工具改进 " + head[:10],
            "--body",
            "已检查变更范围。合入前请复核最小复现、独立回归和适用边界。",
        ]
        check(shutil.which("gh"), "需要已登录的 GitHub CLI")
        git(tool, "fetch", "--no-tags", remote, "refs/heads/main")
        check(
            git(tool, "rev-parse", "FETCH_HEAD") == record["base"],
            "主线与副本基线不同，请先在最新副本复测",
        )
        git(
            tool,
            "-c",
            "push.followTags=false",
            "push",
            "--no-follow-tags",
            remote,
            head + ":refs/heads/" + record["branch"],
        )
        subprocess.run(gh, cwd=ROOT, check=True)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "action",
        choices=(
            "create",
            "run",
            "status",
            "review",
            "pr",
            "refresh",
            "protect",
            "check",
            "save",
            "handoff",
            "connect",
            "connect-all",
            "disconnect",
            "connections",
            "order",
            "media",
            "engineer",
            "build",
        ),
    )
    parser.add_argument("id", nargs="?")
    parser.add_argument(
        "--release",
        metavar="COMMIT",
        help="create、refresh、build、工程复检或卡面复检使用，核对本机已复核版本",
    )
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument(
        "--existing-git", action="store_true", help="工程单仅用已登记 Git，不建仓、不新增关联"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--models", action="store_true")
    mode.add_argument("--offline", action="store_true")
    command = parser.add_mutually_exclusive_group()
    command.add_argument(
        "--audit-pair", action="store_true", help="只读核验双端基线封印和实际产物，不重新编译或发布"
    )
    command.add_argument(
        "--preview-pair", action="store_true", help="只读预览双端基线，不取包、不编译、不发布"
    )
    command.add_argument("--approve", metavar="SHA")
    command.add_argument("--stop", metavar="SHA")
    command.add_argument("--status", metavar="SHA")
    command.add_argument(
        "--audit-receipts", metavar="SHA", help="分别只读核验 Kimi 和 Codex 回执，不派单或核销占用"
    )
    command.add_argument("--resume", metavar="SHA")
    command.add_argument(
        "--audit-test", metavar="SHA", help="只读核对匿名出题失败回执，不复放或执行测试"
    )
    command.add_argument(
        "--audit-route", metavar="SHA", help="只对新预览试排订阅路由，不预约、不授权、不请求推理"
    )
    command.add_argument(
        "--audit-baseline", metavar="SHA", help="仅对照本机审批范围和执行位，不核验远端或授予执行权"
    )
    command.add_argument(
        "--audit-failures", metavar="SHA", help="仅在临时沙箱复放两次验证失败的匿名单模块合同"
    )
    command.add_argument(
        "--audit-drift", metavar="SHA", help="只读核对差异类别，可从标准输入提供一个旧文档摘要"
    )
    command.add_argument(
        "--plan-continuation", metavar="SHA", help="只读检查旧工单的文档漂移和可用续作范围"
    )
    command.add_argument(
        "--continue-once", metavar="SHA", help="仅读取标准输入中的本次确认，使用原工单剩余额度"
    )
    command.add_argument("--accept", metavar="SHA")
    command.add_argument(
        "--audit-engineering", metavar="SHA", help="只读核对工程材料，不查询平台或设备验收器"
    )
    command.add_argument(
        "--audit-native", metavar="SHA", help="只读核对终验范围与前置条件，不访问平台"
    )
    command.add_argument(
        "--accept-native",
        metavar="SHA",
        help="单独授权同版原生复检及验收，可能唤醒平台服务，不上传或发布",
    )
    command.add_argument(
        "--replay", metavar="SHA", help="按标准输入映射，在本机复放已交付工单的冻结测试"
    )
    command.add_argument(
        "--platform", metavar="SHA", help="单独授权原生全量校验，可能唤醒远端开发服务"
    )
    command.add_argument("--withdraw", metavar="SHA", help="关闭未验收工单并保留历史")
    command.add_argument("--compose", metavar="SHA", help="按已验收工程单预览、组装和复检私有候选")
    command.add_argument(
        "--verify-host", metavar="SHA", help="按已确认封印和受限断言复检离线宿主，不发布"
    )
    command.add_argument(
        "--verify-face", metavar="SHA", help="指定 --release 复检同版卡面，默认只用已安装的依赖"
    )
    command.add_argument(
        "--probe-test", metavar="SHA", help="额外授权后一次性隔离复放超限出题，仅诊断"
    )
    command.add_argument(
        "--probe-desktop", metavar="SHA", help="按标准输入确认本机桌面子单隔离诊断，不派单或验收"
    )
    command.add_argument(
        "--compose-native",
        metavar="SHA",
        help="单独授权组合候选原生校验，可能唤醒平台服务，不上传或发布",
    )
    command.add_argument(
        "--retry-reserved", metavar="SHA", help="仅在逐单明确同意后，保留未知占用并重试首次实现一次"
    )
    command.add_argument(
        "--retry-after-wait", metavar="SHA", help="仅经额外授权，给尚未重试的过期单补回至多 15 分钟"
    )
    command.add_argument(
        "--retry-failed-repair",
        metavar="SHA",
        help="须另行逐单授权，仅补一次未回执的返工，限 15 分钟",
    )
    command.add_argument(
        "--retry-reviewed-repair",
        metavar="SHA",
        help="仅经独立授权，补一次首版通过测试、复核否决后失联的返工，限 15 分钟",
    )
    command.add_argument("--history", action="store_true")
    command.add_argument(
        "--retry-truncated", metavar="SHA", help="仅经逐单批准，首次实现明确截断后短实现一次"
    )
    command.add_argument(
        "--retry-truncated-after-wait",
        metavar="SHA",
        help="仅经逐单批准补时且原单已过期，短实现一次，最多补回 15 分钟",
    )
    parser.add_argument("--approved", help="人工核对过的完整提交 SHA，只有 pr 会发布")
    parser.add_argument(
        "--public-packages",
        action="store_true",
        help="仅经授权，在临时目录核验和获取卡面锁定的公共包",
    )
    args = parser.parse_args()
    if args.probe_desktop is not None:
        check(
            args.action == "engineer"
            and sum(arg.partition("=")[0] == "--probe-desktop" for arg in sys.argv[1:]) == 1,
            "桌面诊断仅用于工程单，参数不可重复",
        )
    if args.existing_git:
        options = [arg.partition("=")[0] for arg in sys.argv[1:] if arg.startswith("--")]
        check(
            args.action == "engineer" and args.verify_face is None
            and len(options) == len(set(options)) <= 2,
            "--existing-git 仅用于单项工程操作，参数不可重复",
        )
    if args.audit_pair or args.preview_pair:
        check(args.action == "build" and not args.public_packages, "只读双端检查仅用于本机 build")
        pair = "--audit-pair" if args.audit_pair else "--preview-pair"
        for option in (pair, "--release"):
            check(
                sum(arg.partition("=")[0] == option for arg in sys.argv[1:]) == 1,
                "双端检查必须恰好指定一个引擎版本和一次操作",
            )
    face = args.verify_face is not None
    pinned = face or args.audit_engineering is not None
    if args.audit_engineering is not None:
        check(args.action == "engineer", "工程复检仅用于工程单")
        for option in ("--audit-engineering", "--release"):
            check(
                sum(arg.partition("=")[0] == option for arg in sys.argv[1:]) <= 1,
                "工程复检参数不可重复",
            )
    if face:
        check(args.action == "engineer", "--verify-face 仅用于工程单")
        for option in ("--verify-face", "--release", "--public-packages"):
            check(
                sum(arg.partition("=")[0] == option for arg in sys.argv[1:]) <= 1,
                "卡面复检参数不可重复",
            )
    check(
        not args.public_packages or args.action == "build" or face,
        "公共包选项仅用于构建或卡面复检",
    )
    check(args.id or args.action in ("connections", "connect-all"), "需要项目标识")
    check(
        args.release is None
        or (args.action in ("refresh", "create", "build") or pinned)
        and re.fullmatch(r"[0-9a-f]{40}", args.release),
        "--release 仅用于 refresh、create、build、工程复检或卡面复检的完整提交号",
    )
    check(
        (args.action == "pr") == (args.approved is not None), "发布必须给出 --approved 和完整提交"
    )
    check(
        args.action == "run" or not (args.models or args.offline or args.no_open),
        "启动参数只能用于 run",
    )
    if face:
        return order(
            args.id, "verifyFace", args.verify_face, engineer=True,
            release=args.release, public_packages=args.public_packages,
        )
    action, sha = next(
        (
            (cmd, val)
            for cmd, val in (
                ("run", args.approve),
                ("stop", args.stop),
                ("status", args.status),
                ("auditReceipts", args.audit_receipts),
                ("auditBaseline", args.audit_baseline),
                ("auditRoute", args.audit_route),
                ("auditTest", args.audit_test),
                ("auditNative", args.audit_native),
                ("auditEngineering", args.audit_engineering),
                ("auditFailures", args.audit_failures),
                ("auditDrift", args.audit_drift),
                ("planContinuation", args.plan_continuation),
                ("continueOnce", args.continue_once),
                ("resume", args.resume),
                ("accept", args.accept),
                ("acceptNative", args.accept_native),
                ("replay", args.replay),
                ("platform", args.platform),
                ("withdraw", args.withdraw),
                ("compose", args.compose),
                ("verifyHost", args.verify_host),
                ("probeTest", args.probe_test),
                ("probeDesktop", args.probe_desktop),
                ("composeNative", args.compose_native),
                ("retryReserved", args.retry_reserved),
                ("retryAfterWait", args.retry_after_wait),
                ("retryFailedRepair", args.retry_failed_repair),
                ("retryReviewedRepair", args.retry_reviewed_repair),
                ("retryTruncated", args.retry_truncated),
                ("retryTruncatedAfterWait", args.retry_truncated_after_wait),
            )
            if val is not None
        ),
        ("history" if args.history else "preview", None),
    )
    if args.action in ("order", "media", "engineer"):
        return order(
            args.id, action, sha, media=args.action == "media", engineer=args.action == "engineer",
            release=args.release, existing_git=args.existing_git,
        )
    check(action == "preview", "订单参数只能用于 order、media 或 engineer")
    if args.action == "build":
        return build_baseline(
            args.id, args.release, args.public_packages, args.audit_pair,
            preview_pair=args.preview_pair,
        )
    if args.action in ("connect", "connect-all", "connections"):
        return connections(args.id, enable=args.action != "connections")
    if args.action == "disconnect":
        disconnect(args.id)
        print(json.dumps({"id": args.id, "connected": False}))
        return 0
    if args.action == "create":
        create(args.id, release=args.release)
    elif args.action in ("check", "save", "handoff"):
        folder, _, home, record = binding(args.id)
        with lock(folder):
            check(binding(args.id)[3] == record, "绑定已变化，请重新复核")
            # Older checkouts do not arbitrate writes with the shared project lock.
            # The current controller owns that lock. Keep only the lab's store
            # and disable all account/model access, including for linked labs.
            subprocess.run(
                [node(ROOT), "tools/intake.mjs", args.action, args.id],
                cwd=ROOT,
                env=environment(home, args.id, record["port"], models=False),
                check=True,
            )
    elif args.action == "refresh":
        refresh(args.id, args.release)
    elif args.action == "protect":
        protect(args.id)
    elif args.action == "run":
        return run(args.id, args.no_open, args.models, args.offline)
    elif args.action in ("review", "pr"):
        review(args.id, args.approved)
    else:
        _, tool, _, record = binding(args.id)
        print(
            json.dumps(
                {k: record[k] for k in ("base", "branch", "port")}
                | {
                    "changed": bool(git(tool, "status", "--porcelain")),
                    "head": git(tool, "rev-parse", "HEAD"),
                }
            )
        )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc) if type(exc) is ValueError else "操作未完成，请检查登记、依赖和本机权限")
