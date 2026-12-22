"""Local Git-only tests for project labs. Never send changes to GitHub."""

import importlib.util
import os
import subprocess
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
def checkout(tmp_path, monkeypatch):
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
    tool = tmp_path / "tool"
    lab.git(root, "clone", "-q", str(root), str(tool))
    branch = "lab/1234567890abcdef"
    lab.git(tool, "switch", "-qc", branch)
    record = {"base": base, "branch": branch}
    monkeypatch.setattr(lab, "ROOT", root)
    monkeypatch.setattr(lab, "binding", lambda key: (tmp_path, tool, None, record))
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


def test_launcher_calls_controller_and_forwards_flags(checkout):
    tool, _ = checkout
    text = lab.launcher("sample")
    assert str(lab.ROOT / "tools/lab.py") in text and str(tool) not in text
    assert 'run sample "$@"' in text
    subprocess.run(["sh", "-n"], input=text, text=True, check=True)
