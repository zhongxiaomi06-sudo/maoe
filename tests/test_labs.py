"""Local Git-only tests for project labs. Never send changes to GitHub."""

import fcntl
import hashlib
import importlib.util
import json
import os
import select
import subprocess
import sys
from io import StringIO
from pathlib import Path

import pytest

source = Path(__file__).resolve().parents[1] / "tools" / "lab.py"
spec = importlib.util.spec_from_file_location("lab", source)
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)


def commit(root, path, value):
    file = root / path
    file.parent.mkdir(exist_ok=True)
    file.write_text(value + "\n")
    lab.git(root, "add", "--", path)
    lab.git(root, "commit", "-qm", "Test scope")
    return lab.git(root, "rev-parse", "HEAD")


@pytest.fixture
def project(tmp_path, monkeypatch):
    # Everything the CLI can see, including the controller parent and the
    # registration, is synthetic. No Git setup or account lookup is needed.
    tmp_path = tmp_path.resolve()
    owner = tmp_path / "owner"
    owner.mkdir(mode=0o700)
    controller = owner / "controller"
    (controller / "tools").mkdir(parents=True)
    (controller / "tools/lab.py").write_bytes(source.read_bytes())
    monkeypatch.setenv("HOME", str(owner))
    monkeypatch.setattr(lab, "ROOT", controller)
    monkeypatch.setattr(lab, "LABS", owner / ".maoe-labs")
    monkeypatch.setattr(lab, "REGISTRY", owner / ".maoe-independent/intake/projects")
    business = tmp_path / "business"
    business.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    for key, root in (("sample", business), ("alias", business), ("other", other)):
        st = root.stat()
        item = dict(id=key, root=str(root), parked=False, identity=f"{st.st_dev}-{st.st_ino}")
        folder = owner
        for part in (".maoe-independent", "intake", "projects", key):
            folder /= part
            folder.mkdir(mode=0o700, exist_ok=True)
        path = folder / "project.json"
        path.write_text(json.dumps(item))
        path.chmod(0o600)
    return lab.profile("sample")["identity"]


@pytest.fixture
def checkout(tmp_path, monkeypatch, project):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "Fixture")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "fixture@users.noreply.github.com")
    root = tmp_path / "controller"
    root.mkdir()
    lab.git(root, "init", "-qb", "main")
    lab.git(root, "remote", "add", "origin", str(tmp_path / "non-github"))
    base = commit(root, "README.md", "Baseline")
    folder = tmp_path / "lab"
    folder.mkdir(mode=0o700)
    tool = folder / "tool"
    lab.git(root, "clone", "-q", str(root), str(tool))
    branch = "lab/1234567890abcdef"
    lab.git(tool, "switch", "-qc", branch)
    record = {"base": base, "branch": branch, "identity": project}
    monkeypatch.setattr(lab, "ROOT", root)
    monkeypatch.setattr(lab, "binding", lambda key: (folder, tool, None, record))
    return tool, record


def test_approval_checks_exact_commit_before_network(checkout):
    tool, record = checkout
    h = commit(tool, "web/sample.mjs", "export const x=1")
    assert lab.inspect_changes(tool, record)[0] == h
    with pytest.raises(ValueError, match="批准"):
        lab.review("sample", record["base"])
    with pytest.raises(ValueError, match="GitHub"):
        lab.review("sample", h)


@pytest.mark.parametrize(
    "file,value",
    [
        ("business.txt", "unrelated"),
        ("docs/evidence.md", "/" + "Users/" + "fixture"),
        ("web/fake.mjs", "ghp_" + "x" * 19),
    ],
)
def test_review_checks_every_commit_even_after_cleanup(checkout, file, value):
    tool, record = checkout
    commit(tool, file, value)
    lab.git(tool, "rm", "-q", file)
    lab.git(tool, "commit", "-qm", "Remove")
    commit(tool, "docs/sample.md", "approved sample")
    with pytest.raises(ValueError):
        lab.inspect_changes(tool, record)


def test_review_blocks_symlinks(checkout):
    tool, record = checkout
    (tool / "docs").mkdir()
    (tool / "docs/link").symlink_to("../README.md")
    lab.git(tool, "add", "docs")
    lab.git(tool, "commit", "-qm", "Link")
    with pytest.raises(ValueError, match="软链接"):
        lab.inspect_changes(tool, record)


def test_refresh_fast_forward_and_refuse_divergence(checkout):
    tool, record = checkout
    h = commit(lab.ROOT, "web/new.mjs", "new")
    lab.refresh("sample")
    assert lab.git(tool, "rev-parse", "HEAD") == h == record["base"]
    assert lab.git(tool, "branch", "--show-current") == record["branch"]
    x = commit(tool, "docs/sample.md", "local")
    commit(lab.ROOT, "web/other.mjs", "next")
    with pytest.raises(ValueError, match="独立提交"):
        lab.refresh("sample")
    assert lab.git(tool, "rev-parse", "HEAD") == x
    assert record["base"] == h


def test_exact_release_without_changing_controller_index(checkout, tmp_path):
    tool, record = checkout
    work = tmp_path / "release"
    lab.git(lab.ROOT, "clone", "-q", str(lab.ROOT), str(work))
    release = commit(work, "web/new.js", "reviewed")
    ref = "refs/maoe/releases/" + release
    lab.git(lab.ROOT, "fetch", str(work), "HEAD:" + ref)
    old = record["base"]
    with pytest.raises(ValueError, match="未复核"):
        lab.refresh("sample", release)
    (lab.ROOT / "web").mkdir()
    file = lab.ROOT / "web/new.js"
    file.write_text("different\n")
    with pytest.raises(ValueError, match="内容"):
        lab.refresh("sample", release)
    file.write_text("reviewed\n")
    before = lab.git(lab.ROOT, "status", "--porcelain")
    lab.refresh("sample", release)
    assert record["base"] == lab.git(tool, "rev-parse", "HEAD") == release
    assert lab.git(lab.ROOT, "rev-parse", "HEAD") == old
    assert lab.git(lab.ROOT, "status", "--porcelain") == before


def test_keep_ignored_lab_customizations(checkout):
    tool, record = checkout
    (tool / ".git/info/exclude").write_text("custom.txt\n")
    (tool / "custom.txt").write_text("preserve me")
    commit(lab.ROOT, "custom.txt", "new")
    with pytest.raises(subprocess.CalledProcessError):
        lab.refresh("sample")
    assert (tool / "custom.txt").read_text() == "preserve me"
    assert record["base"] == lab.git(tool, "rev-parse", "HEAD")


def test_refresh_refuses_branch_change_during_fetch(checkout, monkeypatch):
    tool, record = checkout
    commit(lab.ROOT, "README.md", "verified")
    real = lab.git

    def changed(path, *args):
        out = real(path, *args)
        if "fetch" in args:
            real(tool, "switch", "-qc", "unrelated")
        return out

    monkeypatch.setattr(lab, "git", changed)
    with pytest.raises(ValueError, match="分支"):
        lab.refresh("sample")
    assert real(tool, "rev-parse", "HEAD") == record["base"]
    assert real(tool, "branch", "--show-current") == "unrelated"


def test_launcher_calls_controller_and_forwards_flags(checkout):
    tool, _ = checkout
    text = lab.launcher("sample")
    assert str(lab.ROOT / "tools/lab.py") in text and str(tool) not in text
    assert 'run sample "$@"' in text
    subprocess.run(["sh", "-n"], input=text, text=True, check=True)


def protect_cli(*args):
    return subprocess.Popen(
        [sys.executable, "-IB", "tools/lab.py", "protect", *args],
        cwd=lab.ROOT,
        env={"HOME": str(Path.home()), "PATH": "/usr/bin:/bin"},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


@pytest.mark.parametrize("end", ["enter", "eof", "exit"])
def test_protect_blocks_only_conflicting_writes(project, monkeypatch, end):
    path = Path.home() / ".maoe-independent/project-locks" / (project + ".lock")
    record = {"branch": "lab/" + "a" * 16, "identity": project}
    monkeypatch.setattr(lab, "binding", lambda key: (lab.ROOT, lab.ROOT, None, record))
    monkeypatch.setattr(lab, "git", lambda *args: pytest.fail("unexpected Git operation"))
    monkeypatch.setattr(lab, "inspect_changes", lambda *_: ("a" * 40, "synthetic"))
    with protect_cli("sample") as child:
        try:
            assert select.select([child.stdout], [], [], 10)[0]
            assert "已进入测试保护" in child.stdout.readline()
            st = path.stat()
            assert st.st_mode & 0o777 == 0o600
            assert path.parent.stat().st_mode & 0o777 == 0o700
            with path.open("rb+") as stream, pytest.raises(BlockingIOError):
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with pytest.raises(ValueError, match="正在执行"):
                lab.refresh("sample")
            with pytest.raises(ValueError, match="正在执行"):
                lab.review("sample", "a" * 40)
            lab.review("sample")  # inspection alone remains available
            with pytest.raises(ValueError, match="正在执行"):
                lab.protect("alias")
            with lab.project_lock(lab.profile("other")["identity"]):
                assert child.poll() is None
            if end == "exit":
                child.kill()
            elif end == "enter":
                child.stdin.write("\n")
                child.stdin.flush()
            else:
                child.stdin.close()
            assert (child.wait(timeout=5) == 0) == (end != "exit")
        finally:
            if child.poll() is None:
                child.kill()
    with lab.project_lock(project):
        assert os.path.samestat(st, path.stat())


def test_protect_rejects_commands_and_stale_registration(project):
    with protect_cli("sample", "--", "unexpected-command") as child:
        child.communicate(timeout=5)
        assert child.returncode == 2
    original = Path(lab.profile("sample")["root"])
    original.rename(original.with_name("old"))
    original.mkdir()
    with pytest.raises(ValueError, match="目录已变更"):
        lab.protect("sample")


def test_project_lock_interoperates_with_node(project):
    node = source.parents[1] / lab.NODE
    if sys.platform != "darwin" or not node.is_file():
        pytest.skip("the controlled Node runtime is not installed")
    module = (source.parents[1] / "web/project-lock.mjs").as_uri()
    probe = (
        f"import {{projectLock}} from {json.dumps(module)};"
        "const release=await projectLock(process.env.HOME+'/.maoe-independent',process.argv[1])"
        ".catch(e=>process.exit(e.code==='BUSY'?73:70));await release()"
    )

    def acquire():
        return subprocess.run(
            [node, "--input-type=module", "-e", probe, project],
            env={"HOME": str(Path.home()), "PATH": "/usr/bin:/bin"},
            cwd=lab.ROOT,
            timeout=10,
            check=False,
        ).returncode

    with lab.project_lock(project):
        assert acquire() == 73
    assert acquire() == 0


@pytest.mark.parametrize("linked", [True, False])
def test_document_policy_survives_full_and_linked_lab_creation(project, monkeypatch, linked):
    policy = {"version": 1, "references": []}
    rows = [{"path": "docs/HANDOFF.md", "hash": "d" * 64}]
    data = dict(id="sample", include=["docs"], documentIndex=policy, files=rows)
    version = hashlib.sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()
    master = lab.profile("sample")
    master.update(documentIndex=policy, include=["docs"], version=version)
    folder = lab.REGISTRY / "sample"
    (folder / "project.json").write_text(json.dumps(master))
    (folder / "versions").mkdir(mode=0o700)
    path = folder / "versions" / (version + ".json")
    path.write_text(json.dumps(dict(version=version, files=rows, documentIndex=policy)))
    path.chmod(0o600)
    calls = []

    def local_git(_repo, *args):
        if args[0] == "clone":
            (Path(args[-1]) / ".git").mkdir(parents=True)
        if args[:2] == ("remote", "get-url"):
            return "https://github.com/example/fixture"
        return "1" * 40

    def check_only(args, **kwargs):
        assert args[1:] == ["tools/intake.mjs", "check", "sample"]
        calls.append("check")
        result = dict(id="sample", version=version, changed=False)
        return subprocess.CompletedProcess(args, 0, json.dumps(result))

    monkeypatch.setattr(lab, "git", local_git)
    monkeypatch.setattr(lab, "ensure_git", lambda key: calls.append(key))
    monkeypatch.setattr(lab, "clone_dependencies", lambda _: calls.append("deps"))
    monkeypatch.setattr(lab, "port_for_lab", lambda: 21234)
    monkeypatch.setattr(subprocess, "run", check_only)
    lab.create("sample", linked)
    _, tool, home, _ = lab.binding("sample")
    registry = home / ".maoe-independent/intake/projects/sample"
    assert lab.read(registry / "project.json")["documentIndex"] == policy
    assert lab.read(registry / "versions" / path.name)["files"] == rows
    assert calls == (["sample"] if linked else ["check", "deps", "sample"])
    installed = tool / "native/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js"
    installed.parent.mkdir(parents=True)
    installed.touch()
    with pytest.raises(ValueError, match="文档索引"):
        lab.run("sample", True, True)
    marker = lab.REGISTRY.parent.parent / "registry-migrations/sample/pending"
    marker.mkdir(parents=True)
    with pytest.raises(ValueError, match="尚未收尾"):
        lab.binding("sample")


def test_release_lab_never_provisions_or_links(project, monkeypatch):
    profile = lab.profile("sample")
    rows = [{"path": "src/demo.mjs", "hash": "1" * 64}]
    policy = {"version": 1, "references": []}
    data = dict(id="sample", include=["src"], documentIndex=policy, files=rows)
    version = hashlib.sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()
    profile.update(version=version, documentIndex=policy, include=data["include"])
    entry = lab.REGISTRY / "sample"
    (entry / "project.json").write_text(json.dumps(profile))
    (entry / "versions").mkdir(mode=0o700)
    snap = entry / "versions" / (version + ".json")
    snap.write_text(json.dumps(dict(version=version, files=rows, documentIndex=policy)))
    snap.chmod(0o600)
    seen = []

    def synthetic(_repo, *args):
        if args[0] == "clone":
            (Path(args[-1]) / ".git").mkdir(parents=True)
        if args[:2] == ("remote", "get-url"):
            return "https://github.com/example/fixture"
        return "1" * 40

    monkeypatch.setattr(lab, "git", synthetic)
    monkeypatch.setattr(lab, "installed_release", lambda sha: "refs/maoe/releases/" + sha)
    monkeypatch.setattr(lab, "ensure_git", lambda *_: pytest.fail("unexpected provisioning"))
    monkeypatch.setattr(lab, "verify_existing", lambda key: seen.append(key))
    monkeypatch.setattr(lab, "clone_dependencies", lambda *_: None)
    monkeypatch.setattr(lab, "check_index", lambda *_: None)
    lab.create("sample", release="1" * 40)
    assert seen == ["sample", "sample"]
    assert not lab.linked("sample")
    assert lab.binding("sample")[3]["version"] == version


def test_verify_face_linked_release_only(monkeypatch, tmp_path):
    """Exercise argv and supervision without a project, account, Git or Node process."""
    sha, release = "b" * 64, "a" * 40
    tool, home = tmp_path / "tool", tmp_path / "home"
    record = {"id": "sample", "port": 24000, "base": release}
    launches, checked = [], []
    state = dict(link=True, head=release, installed=True)
    monkeypatch.setattr(lab, "ROOT", tmp_path)
    monkeypatch.setattr(lab.os, "umask", lambda _: None)
    payload = StringIO('{"synthetic":true}')
    monkeypatch.setattr(sys, "stdin", payload)
    monkeypatch.setattr(lab, "ensure_git", lambda *_: pytest.fail("unexpected provisioning"))
    monkeypatch.setattr(lab, "controller_env", lambda: pytest.fail("controller account"))
    monkeypatch.setattr(lab, "node", lambda root: str(root / "local-node"))
    monkeypatch.setattr(lab, "binding", lambda key: (tmp_path, tool, home, record))
    monkeypatch.setattr(
        lab, "linked", lambda key, item: key == "sample" and item == record and state["link"]
    )

    def head(repo, *args):
        assert repo == tool and args == ("rev-parse", "HEAD")
        return state["head"]

    def installed(commit):
        assert commit == release
        lab.check(state["installed"], "untrusted release")
        checked.append(commit)
        return "refs/maoe/releases/" + commit

    def launch(args, cwd, env, verify):
        verify()
        assert sys.stdin is payload and payload.tell() == 0
        assert cwd == tmp_path and env["HOME"] == str(home)
        assert env["MAOE_LAB_ID"] == "sample"
        if args[-1] in ("--audit-pair", "--preview-pair"):
            assert env["MAOE_LAB_MODELS"] == "0" and "MAOE_LINKED" not in env
        else:
            assert env["MAOE_LAB_MODELS"] == env["MAOE_LINKED"] == "1"
        launches.append(args)
        return 7

    monkeypatch.setattr(lab, "git", head)
    monkeypatch.setattr(lab, "installed_release", installed)
    monkeypatch.setattr(lab, "supervise", launch)

    def invoke(*args):
        monkeypatch.setattr(sys, "argv", ["lab.py", *args])
        return lab.main()

    assert invoke("engineer", "sample", "--audit-native", sha) == 7
    assert launches.pop()[-3:] == ["tools/engineer.mjs", "auditNative", sha]
    for suffix in ([], ["--release", release]):
        assert invoke("engineer", "sample", "--audit-engineering", sha, *suffix) == 7
        assert launches.pop()[-4:] == ["tools/engineer.mjs", "auditEngineering", sha, release]
        assert checked.pop() == release
    with pytest.raises(ValueError):
        invoke("engineer", "sample", "--audit-engineering", sha, "--release", "0" * 40)
    with pytest.raises(ValueError):
        invoke(
            "engineer", "sample", "--audit-engineering", sha, "--release", release,
            "--release", release,
        )
    record["base"] = "0" * 40
    for args in (
        ("engineer", "sample", "--audit-engineering", sha),
        ("engineer", "sample", "--verify-face", sha, "--release", release),
        ("build", "sample", "--audit-pair", "--release", release),
        ("build", "sample", "--preview-pair", "--release", release),
    ):
        with pytest.raises(ValueError):
            invoke(*args)
    record["base"] = release
    assert not checked and not launches
    for option in ("--audit-pair", "--preview-pair"):
        pair = [option, "--release", release]
        assert invoke("build", "sample", *pair) == 7
        assert launches.pop() == [
            str(tmp_path / "local-node"), "tools/build-baseline.mjs", release, option,
        ]
        assert checked.pop() == release
        for command, flags in (
            ("engineer", pair),
            ("build", [option]),
            ("build", [option, "--release", release[:-1]]),
            ("build", [*pair, "--public-packages"]),
            ("build", [*pair, option]),
            ("build", [*pair, "--release=" + release]),
            ("build", [*pair, "--models"]),
            ("build", [*pair, "--approved", sha]),
        ):
            with pytest.raises(ValueError):
                invoke(command, "sample", *flags)
        assert not checked and not launches
        state["link"] = False
        with pytest.raises(ValueError):
            invoke("build", "sample", *pair)
        state["link"] = True
        assert checked.pop() == release
        assert not launches
    for extra in (["--audit-pair"], ["--approve", sha], ["--history"]):
        with pytest.raises(SystemExit) as rejected:
            invoke("build", "sample", "--preview-pair", "--release", release, *extra)
        assert rejected.value.code == 2
    for flags in ({"audit_pair": True}, {"public_packages": True}):
        with pytest.raises(ValueError):
            lab.build_baseline("sample", release, preview_pair=True, **flags)
    with lab.lock(tmp_path), pytest.raises(ValueError):
        invoke("build", "sample", "--preview-pair", "--release", release)
    assert not checked and not launches
    with pytest.raises(ValueError):
        invoke("engineer", "sample", "--audit-engineering", sha, "--public-packages")
    assert not checked
    with pytest.raises(ValueError):
        invoke("engineer", "sample", "--audit-native", sha, "--public-packages")
    verify = ["--verify-face", sha, "--release", release]
    for extra in ([], ["--public-packages"]):
        assert invoke("engineer", "sample", *verify, *extra) == 7
        assert checked.pop() == release
        assert launches.pop() == [
            str(tmp_path / "local-node"), "tools/engineer.mjs", "verifyFace", sha, release, *extra,
        ]
    for args in (
        ("engineer", "maoe", *verify),
        ("order", "sample", *verify),
        ("engineer", "sample", "--verify-face", sha),
        ("engineer", "sample", "--verify-face", sha[:-1], "--release", release),
        ("engineer", "sample", "--verify-face", sha, "--release", release[:-1]),
        ("engineer", "sample", *verify, "--release", release),
        ("engineer", "sample", "--verify-host", sha, "--public-packages"),
        ("engineer", "sample", "--verify-host", sha, "--release", release),
    ):
        with pytest.raises(ValueError):
            invoke(*args)
    for key, bad in (("head", "0" * 40), ("link", False), ("installed", False)):
        previous = state[key]
        state[key] = bad
        with pytest.raises(ValueError):
            invoke("engineer", "sample", *verify, "--public-packages")
        state[key] = previous
    assert not checked and not launches


def test_probe_desktop_only_for_linked_lab_without_provisioning(monkeypatch, tmp_path):
    sha, flag = "a" * 64, "--probe-desktop"
    record = {"port": 23456, "id": "sample"}
    stdin = StringIO('{"synthetic":true}')
    launches = []
    monkeypatch.setattr(lab.os, "umask", lambda _: None)
    monkeypatch.setattr(sys, "stdin", stdin)
    monkeypatch.setattr(lab, "ROOT", tmp_path)
    monkeypatch.setattr(lab, "binding", lambda _: (tmp_path, None, tmp_path / "home", record))
    monkeypatch.setattr(lab, "linked", lambda key, item: key == "sample" and item == record)
    monkeypatch.setattr(lab, "node", lambda _: "node")
    for name in ("ensure_git", "verify_existing", "git", "controller_env"):
        monkeypatch.setattr(lab, name, lambda *_: pytest.fail("unexpected provisioning or lookup"))

    def launch(args, cwd, env, verify):
        verify()
        assert cwd == tmp_path and env["MAOE_LAB_ID"] == "sample" and env["MAOE_LINKED"] == "1"
        assert sys.stdin is stdin and stdin.tell() == 0
        launches.append(args)
        return 2

    def invoke(*args):
        monkeypatch.setattr(sys, "argv", ["lab.py", *args])
        return lab.main()

    monkeypatch.setattr(lab, "supervise", launch)
    assert invoke("engineer", "sample", flag, sha) == 2
    assert launches.pop() == ["node", "tools/engineer.mjs", "probeDesktop", sha]
    for args in (
        ("order", "sample", flag, sha), ("media", "sample", flag, sha),
        ("engineer", "maoe", flag, sha), ("engineer", "unlinked", flag, sha),
        ("engineer", "sample", flag, sha[:-1]), ("engineer", "sample", flag, sha, flag + "=" + sha),
        ("engineer", "sample", flag, sha, "--release", "f" * 40),
        ("engineer", "sample", flag, sha, "--public-packages"),
        ("engineer", "sample", flag, sha, "--existing-git"),
    ):
        with pytest.raises(ValueError):
            invoke(*args)
    for other in ("--probe-test", "--approve", "--resume", "--accept", "--platform"):
        with pytest.raises(SystemExit) as denied:
            invoke("engineer", "sample", flag, sha, other, sha)
        assert denied.value.code == 2
    assert not launches


def test_probe_desktop_stdin_and_exit_status(tmp_path):
    """Run the Node entry against a synthetic lab and observer, without a real order."""
    node = source.parents[1] / lab.NODE
    if sys.platform != "darwin" or not node.is_file():
        pytest.skip("the controlled Node runtime is not installed")
    web = tmp_path / "web"
    web.mkdir()
    (tmp_path / "tools").mkdir()
    script = tmp_path / "tools/engineer.mjs"
    script.write_bytes(source.with_name("engineer.mjs").read_bytes())
    (web / "lab-entry.mjs").write_text(
        "export const labEntry=async()=>process.env.MAOE_LAB_ID?{id:'sample'}:null"
    )
    (web / "engineering-loop.mjs").write_text(
        "export async function engineer({action,input,approval}){"
        "if(action!=='probeDesktop'||approval!=='a'.repeat(64)||!input?.synthetic)throw Error();"
        "return {status:input.synthetic}}"
    )
    sha = "a" * 64

    def run(payload, *extra, linked=True):
        env = dict(HOME=str(tmp_path), MAOE_LINKED="1")
        if linked:
            env["MAOE_LAB_ID"] = "sample"
        result = subprocess.run(
            [str(node), str(script), "probeDesktop", sha, *extra], cwd=tmp_path, env=env,
            input=payload, text=True, capture_output=True, timeout=10,
        )
        return result.returncode, json.loads(result.stdout)["status"]

    valid = '{"synthetic":"observed"}'
    assert run(valid) == (0, "observed")
    for status in ("blocked", "reproduced", "accepted"):
        assert run(json.dumps({"synthetic": status})) == (2, status)
    assert run(valid, "extra") == (2, "error")
    assert run(valid, linked=False) == (2, "error")
    boundary = json.dumps({"synthetic": "observed", "data": "字" * 10650}, ensure_ascii=False)
    boundary += " " * (32000 - len(boundary.encode()))
    assert run(boundary) == (0, "observed")
    for invalid in ("", valid + valid, boundary + " "):
        assert run(invalid) == (2, "error")


def install_intake():
    (lab.ROOT / "web").mkdir()
    (lab.ROOT / "adapters/douyin").mkdir(parents=True)
    for module in (
        "tools/intake.mjs",
        "web/intake.mjs",
        "web/project-proof.mjs",
        "web/project-css.mjs",
        "web/doc-index.mjs",
        "web/adapter-registry.mjs",
        "adapters/douyin/acceptance.mjs",
        "adapters/douyin/local-imports.mjs",
        "adapters/douyin/offline-face.mjs",
        "adapters/douyin/offline-source.mjs",
        "adapters/douyin/cli.mjs",
        "web/lab-entry.mjs",
        "web/git-policy.mjs",
        "web/cloud-git.mjs",
        "web/project-lock.mjs",
        "web/feedback-receipt.mjs",
    ):
        (lab.ROOT / module).write_bytes((source.parents[1] / module).read_bytes())


def test_existing_git_scope_denies_provisioning_or_unauthorized_actions(project, monkeypatch):
    monkeypatch.setattr(lab.os, "umask", lambda _: None)
    monkeypatch.setattr(lab, "ensure_git", lambda *_: pytest.fail("unexpected provisioning"))
    monkeypatch.setattr(lab, "supervise", lambda *_: pytest.fail("unexpected launch"))
    monkeypatch.setattr(lab, "binding", lambda *_: pytest.fail("unexpected registration access"))
    flag, sha = "--existing-git", "b" * 64
    for command in (
        ("order", "sample"), ("connect", "sample"), ("media", "sample"),
        ("engineer", "maoe"), ("engineer", "sample", flag),
        ("engineer", "sample", "--resume", sha),
        ("engineer", "sample", "--approve", sha, "--approve", sha),
        ("engineer", "sample", "--platform", sha),
        ("engineer", "sample", "--accept-native", sha),
        ("engineer", "sample", "--retry-reserved", sha),
        ("engineer", "sample", "--verify-face", sha, "--release", "f" * 40),
        ("engineer", "sample", "--public-packages"),
    ):
        monkeypatch.setattr(sys, "argv", ["lab.py", *command, flag])
        with pytest.raises(ValueError):
            lab.main()


def test_existing_git_uses_only_registered_controller_and_read_only_git(project, monkeypatch):
    node = source.parents[1] / lab.NODE
    if sys.platform != "darwin" or not node.is_file():
        pytest.skip("the controlled Node runtime is not installed")
    install_intake()
    monkeypatch.setattr(lab.os, "umask", lambda _: None)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "Fixture")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "test@example.invalid")
    key, sha = "sample", "b" * 64
    folder = lab.private(lab.private(lab.LABS, True) / key, True)
    tool = folder / "tool"
    home = lab.private(folder / "home", True)
    lab.private(home / "tmp", True)
    lab.git(lab.ROOT, "init", "-qb", "main")
    lab.git(lab.ROOT, "add", "tools", "web", "adapters")
    lab.git(lab.ROOT, "commit", "-qm", "Synthetic intake")
    release = lab.git(lab.ROOT, "rev-parse", "HEAD")
    lab.git(lab.ROOT, "update-ref", "refs/maoe/releases/" + release, release)
    lab.git(lab.ROOT, "clone", "-q", str(lab.ROOT), str(tool))
    branch = "lab/" + "a" * 16
    lab.git(tool, "switch", "-qc", branch)
    master = lab.REGISTRY / key / "project.json"
    entry = dict(lab.read(master), include=["src"], version="a" * 64, references=[])
    master.write_text(json.dumps(entry))
    root = Path(entry["root"])
    local = home
    for part in (".maoe-independent", "intake", "projects", key):
        local = lab.private(local / part, True)

    def save(path, obj):
        path.write_text(json.dumps(obj))
        path.chmod(0o600)

    save(local / "project.json", entry)
    record = dict(
        id=key, identity=project, controller=str(lab.ROOT), port=23456, branch=branch, base=release,
    )
    save(folder / "binding.json", record)
    account = lab.account_path(key, create=True)
    save(account, lab.account_record(key, record))
    pin = lab.private(lab.REGISTRY.parent.parent / "git-remotes", True) / (key + ".json")
    expected = StringIO('{"synthetic":true}')
    monkeypatch.setattr(sys, "stdin", expected)
    monkeypatch.setattr(lab, "node", lambda _: str(node))
    monkeypatch.setattr(lab, "ensure_git", lambda *_: pytest.fail("unexpected provisioning"))
    monkeypatch.setattr(lab, "verify_existing", lambda *_: pytest.fail("unexpected cloud probe"))
    launched = []

    def supervise(args, cwd, env, verify):
        verify()
        assert cwd == lab.ROOT and env["HOME"] == str(home)
        assert env["MAOE_LINKED"] == env["MAOE_LAB_MODELS"] == "1"
        assert sys.stdin is expected and expected.tell() == 0
        launched.append(args)
        return 7

    monkeypatch.setattr(lab, "supervise", supervise)

    def invoke(*args):
        monkeypatch.setattr(sys, "argv", ["lab.py", "engineer", key, "--existing-git", *args])
        return lab.main()

    with pytest.raises((ValueError, OSError)):
        invoke()
    assert not (root / ".git").exists() and not pin.exists()
    lab.git(root, "init", "-qb", "main")
    info = (root / ".git").stat()
    with pytest.raises((ValueError, OSError)):
        invoke("--status", sha)
    save(pin, dict(id=key, identity=project, git=f"{info.st_dev}-{info.st_ino}"))
    before = {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    for flag, action in (
        (None, "preview"), ("--approve", "run"), ("--accept", "accept"),
        ("--audit-route", "auditRoute"), ("--audit-receipts", "auditReceipts"),
        ("--audit-baseline", "auditBaseline"), ("--status", "status"), ("--history", "history"),
        ("--audit-test", "auditTest"), ("--audit-drift", "auditDrift"),
    ):
        tail = [] if action in ("preview", "history") else [sha]
        assert invoke(*([flag] if flag else []), *tail) == 7
        assert launched.pop() == [str(node), "tools/engineer.mjs", action, *tail]
    assert before == {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    # Ordinary preview still takes its original provisioning path. Never
    # invoke the actual provisioner, even inside this temporary fixture.
    with monkeypatch.context() as context:
        provisions = []
        context.setattr(lab, "ensure_git", provisions.append)
        context.setattr(sys, "argv", ["lab.py", "engineer", key])
        assert lab.main() == 7 and provisions == [key]
        assert launched.pop() == [str(node), "tools/engineer.mjs", "preview"]
    git = root / ".git"
    backup = root / "unbound"
    git.rename(backup)
    git.symlink_to(backup)
    with pytest.raises(ValueError):
        invoke("--audit-receipts", sha)
    git.unlink()
    git.write_text("gitdir: ./unbound\n")
    with pytest.raises(ValueError):
        invoke("--status", sha)
    git.unlink()
    backup.rename(git)
    pinned = lab.read(pin)
    save(pin, dict(pinned, git="0-0"))
    with pytest.raises(ValueError):
        invoke("--approve", sha)
    save(pin, pinned)
    head = root / ".git/HEAD"
    original = head.read_bytes()
    head.write_text("broken\n")
    with pytest.raises(ValueError):
        invoke("--approve", sha)
    head.write_bytes(original)
    for file in (tool / "tools/lab.py", lab.ROOT / "tools/lab.py"):
        content = file.read_bytes()
        file.write_bytes(content + b"# unverified\n")
        with pytest.raises(ValueError):
            invoke("--accept", sha)
        file.write_bytes(content)
    account.unlink()
    with pytest.raises(ValueError):
        invoke("--audit-route", sha)
    assert not launched


def test_legacy_checkout_cannot_bypass_controller_lock(project):
    node = source.parents[1] / lab.NODE
    if sys.platform != "darwin" or not node.is_file():
        pytest.skip("the controlled Node runtime is not installed")
    # Test the actual controller and labEntry on a disposable HOME. The local
    # clone contains a stand-in for a pre-lock intake that must never execute.
    install_intake()
    key = "sample"
    master = lab.REGISTRY / key / "project.json"
    original = {**lab.read(master), "include": ["src"]}
    master.write_text(json.dumps(original))
    root = Path(original["root"])
    (root / "src").mkdir()
    entry = root / "src/example.mjs"
    entry.write_text("export const n=1")
    folder = lab.private(lab.private(lab.LABS, True) / key, True)
    home = lab.private(folder / "home", True)
    lab.private(home / "tmp", True)
    lab.private(home / ".maoe-independent", True)
    tool = folder / "tool"
    (tool / ".git").mkdir(parents=True)
    (tool / "tools").mkdir()
    (tool / "tools/intake.mjs").write_text("throw Error('legacy intake reached')")
    metadata = dict(
        id=key, identity=project, controller=str(lab.ROOT), port=27001, branch="lab/" + "a" * 16
    )
    (folder / "binding.json").write_text(json.dumps(metadata))
    (folder / "binding.json").chmod(0o600)
    # Direct createIntake, without any cloud callback or account lookup.
    script = (
        "import {createIntake} from './web/intake.mjs';"
        "await createIntake().register({id:'sample',root:process.argv[1],name:'fixture',"
        "group:'test',origin:'offline',focus:'check',rules:'local',references:[],include:['src']})"
    )
    subprocess.run(
        [node, "--input-type=module", "-e", script, root],
        cwd=lab.ROOT,
        env={"HOME": str(home), "PATH": "/usr/bin:/bin", "MAOE_LAB_ID": key},
        check=True,
        timeout=15,
    )
    local = home / ".maoe-independent/intake/projects" / key
    handoff = local / "接手.md"
    handoff.write_text("unchanged")
    before = lab.read(local / "project.json")["version"]
    entry.write_text("export const n=2")

    def invoke(action):
        return subprocess.run(
            [sys.executable, "-IB", "tools/lab.py", action, key],
            cwd=lab.ROOT,
            env={
                "HOME": str(Path.home()),
                "PATH": f"{node.parent}:/usr/bin:/bin",
                "MAOE_LINKED": "1",
                "MAOE_LAB_MODELS": "1",
            },
            capture_output=True,
            text=True,
            timeout=15,
        )

    with lab.project_lock(project):
        assert json.loads(invoke("check").stdout)["changed"]
        for action in ("save", "handoff"):
            result = invoke(action)
            assert result.returncode and "BUSY" in result.stderr
        assert lab.read(local / "project.json")["version"] == before
        assert handoff.read_text() == "unchanged"
    assert json.loads(invoke("save").stdout)["changed"]
    assert lab.read(local / "project.json")["version"] != before
    assert invoke("handoff").returncode == 0
    assert handoff.read_text() != "unchanged"
    assert lab.read(master) == original


@pytest.mark.parametrize("unsafe", ["directory", "link", "hardlink", "mode", "fifo", "parent"])
def test_project_lock_denies_unsafe_storage(project, unsafe):
    folder = Path.home() / ".maoe-independent/project-locks"
    sentinel = Path.home() / "sentinel"
    sentinel.write_text("untouched")
    sentinel.chmod(0o600)
    path = folder / (project + ".lock")
    if unsafe == "parent":
        alternate = Path.home() / "alternate"
        alternate.mkdir(mode=0o700)
        folder.symlink_to(alternate)
    else:
        folder.mkdir(mode=0o700)
        if unsafe == "directory":
            folder.chmod(0o755)
        elif unsafe == "link":
            path.symlink_to(sentinel)
        elif unsafe == "hardlink":
            os.link(sentinel, path)
        elif unsafe == "mode":
            path.touch()
            path.chmod(0o644)
        elif unsafe == "fifo":
            os.mkfifo(path, 0o600)
    with pytest.raises((OSError, ValueError)), lab.project_lock(project):
        pytest.fail("unsafe lock accepted")
    if unsafe == "parent":
        assert not list(alternate.iterdir())
    assert sentinel.read_text() == "untouched"
