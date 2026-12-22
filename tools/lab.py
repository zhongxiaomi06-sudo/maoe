"""One private runtime and independent Git clone per registered project (macOS/Linux)."""

import argparse
import contextlib
import fcntl
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import socket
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


def read(path):
    check(path.resolve() == path and path.is_file(), "文件路径异常")
    st = path.stat()
    check(
        st.st_uid == os.getuid()
        and st.st_nlink == 1
        and not st.st_mode & 0o077
        and st.st_size < 65536,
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


def git(repo, *args):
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


def profile(key):
    check(bool(ID.fullmatch(key)) and key != "maoe", "请选择登记过的业务项目")
    info = read(private(private(REGISTRY) / key) / "project.json")
    check(info["id"] == key and not info["parked"], "项目已停用")
    root = Path(info["root"])
    st = root.lstat()
    check(
        root.resolve() == root
        and root.is_dir()
        and root != Path.home()
        and info["identity"] == f"{st.st_dev}-{st.st_ino}",
        "项目目录已变更",
    )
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


def create(key):
    master = profile(key)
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
            remote = git(ROOT, "remote", "get-url", "origin")
            check(
                bool(re.fullmatch(r"(https://github.com/|git@github.com:)[\w.-]+/[\w.-]+", remote)),
                "仅支持无凭据的 GitHub 远端",
            )
            git(tool, "remote", "set-url", "origin", remote)
            git(tool, "switch", "-qc", branch)
            clone_dependencies(tool)
            port = port_for_lab()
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
            (folder / "启动.command").write_text(launcher(key))
            (folder / "启动.command").chmod(0o700)
            folder.rename(dest)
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
        and all(info[k] == master[k] for k in ("id", "root", "identity", "include"))
        and info["references"] == [],
        "副本和主登记不一致",
    )
    return folder, tool, home, record


def run(key, no_open, models):
    folder, tool, home, record = binding(key)
    with lock(folder):
        args = [node(tool), "native/launch.mjs", "--no-open" if no_open else "--open"]
        entry = home / ".maoe-independent/lab-entry.url"
        if entry.exists():
            check(entry.resolve() == entry and entry.is_file(), "入口文件异常")
            entry.unlink()
        child = subprocess.Popen(args, cwd=tool, env=environment(home, key, record["port"], models))
        for sig in [signal.SIGINT, signal.SIGTERM]:
            signal.signal(
                sig, lambda _sig, _frame: child.terminate() if child.poll() is None else None
            )
        try:
            while True:
                try:
                    return child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    check(binding(key)[3] == record, "项目绑定已改变，副本已停止")
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait()


def refresh(key):
    """Only advance to a local, clean main. Never overwrite a project experiment."""
    folder, tool, _, record = binding(key)
    with lock(folder):
        check(
            git(ROOT, "branch", "--show-current") == "main"
            and not git(ROOT, "status", "--porcelain"),
            "请先切换到已核对且干净的主线",
        )
        check(
            git(tool, "branch", "--show-current") == record["branch"]
            and not git(tool, "status", "--porcelain"),
            "副本有未提交的改动或分支不符",
        )
        target = git(ROOT, "rev-parse", "HEAD")
        if target == record["base"]:
            print(target)
            return
        git(tool, "fetch", "--no-tags", str(ROOT), "refs/heads/main")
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
        head = git(tool, "rev-parse", "HEAD")
        ancestor = git(tool, "merge-base", target, head)
        check(ancestor in (target, head), "有独立提交，请先在副本整理并复测，未覆盖")
        if ancestor == head and head != target:
            git(tool, "merge", "--ff-only", target)
        record["base"] = target
        if git(tool, "rev-parse", "HEAD") == target:
            record["branch"] = "lab/" + secrets.token_hex(8)
            git(tool, "switch", "-qc", record["branch"])
        with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as tmp:
            json.dump(record, tmp, indent=2)
        os.replace(tmp.name, folder / "binding.json")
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
    with lock(folder):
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=("create", "run", "status", "review", "pr", "refresh", "check", "save", "handoff"),
    )
    parser.add_argument("id")
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument("--models", action="store_true")
    parser.add_argument("--approved", help="人工核对过的完整提交 SHA，只有 pr 会发布")
    args = parser.parse_args()
    check((args.action == "pr") == bool(args.approved), "发布必须给出 --approved 和完整提交")
    if args.action == "create":
        create(args.id)
    elif args.action in ("check", "save", "handoff"):
        folder, tool, home, record = binding(args.id)
        with lock(folder):
            subprocess.run(
                [node(tool), "tools/intake.mjs", args.action, args.id],
                cwd=tool,
                env=environment(home, args.id, record["port"]),
                check=True,
            )
    elif args.action == "refresh":
        refresh(args.id)
    elif args.action == "run":
        return run(args.id, args.no_open, args.models)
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
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc) if type(exc) is ValueError else "操作未完成，请检查登记、依赖和本机权限")
