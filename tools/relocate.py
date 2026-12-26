"""Owner-only, reviewed relocation of a registered lab. Never checkout a worktree."""

import argparse
import contextlib
import ctypes
import fcntl
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lab
from lab import LABS, REGISTRY, ROOT, check, private, read

STORE = REGISTRY.parent.parent
LOCKS = {"pnpm-lock.yaml", "package-lock.json", "yarn.lock", "bun.lock", "Cargo.lock"}


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def identity(p):
    s = p.lstat()
    check(p.resolve() == p and stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid(), "DIRECTORY")
    return f"{s.st_dev}-{s.st_ino}"


def digest(path):
    check(path.resolve() == path, "LINK")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        s = os.fstat(f.fileno())
        check(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_uid == os.getuid(), "FILE")
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
        after = path.lstat()
        check(os.path.samestat(s, after) and after.st_ctime_ns == s.st_ctime_ns, "CHANGED")
        return [h.hexdigest(), stat.S_IMODE(s.st_mode)]


@contextlib.contextmanager
def hold(path):
    private(path.parent)
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CREAT
    with os.fdopen(os.open(path, flags, 0o600), "r+") as f:
        st = os.fstat(f.fileno())
        check(
            stat.S_ISREG(st.st_mode)
            and st.st_uid == os.getuid()
            and st.st_nlink == 1
            and stat.S_IMODE(st.st_mode) == 0o600,
            "LOCK",
        )
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as e:
            raise ValueError("BUSY") from e
        check(os.path.samestat(st, path.lstat()), "LOCK")
        yield


def node(js, data):
    proc = subprocess.run(
        [lab.node(ROOT), "--input-type=module", "-e", js],
        cwd=ROOT,
        env=lab.controller_env(),
        capture_output=True,
        input=encode(data),
        timeout=90,
    )
    if proc.returncode:
        error = proc.stderr.decode(errors="replace").strip()
        raise ValueError(
            error if error.isupper() and error.replace("_", "").isalpha() else "VERIFY"
        )
    return json.loads(proc.stdout)


def cloud(project):
    # initialize stays false: validate the existing pin, never create a repo or add a remote.
    node(
        """
        import {cloudProject} from './web/cloud-git.mjs'
        import {gitBaseline} from './web/git-policy.mjs'
        import {readFileSync} from 'node:fs'
        try {
          const p=JSON.parse(readFileSync(0))
          const result=await cloudProject({...p,parked:false},await gitBaseline(p.root))
          if (!result.verified) throw Error()
          console.log(true)
        } catch(e){console.error(e.code || 'CLOUD');process.exitCode=1}
    """,
        project,
    )


def version(p):
    return node(
        """
        import {scan} from './web/intake.mjs'
        import {validInclude} from './web/project-proof.mjs'
        import {readFileSync} from 'node:fs'
        const profile=JSON.parse(readFileSync(0))
        if(!validInclude(profile.include,profile)){console.error('SCOPE');process.exit(1)}
        const v=await scan(profile)
        if(v.skipped.linked || v.skipped.large)process.exit(1)
        console.log(JSON.stringify(v.version))
    """,
        p,
    )


def inventory(root):
    # No external helpers, alternate object databases, hooks or linked worktrees.
    table = {}

    def walk(p):
        for f in p.iterdir():
            s = f.lstat()
            rel = str(f.relative_to(root))
            check(
                not f.name.endswith(".lock")
                and rel
                not in {
                    "worktrees",
                    "modules",
                    "gitdir",
                    "commondir",
                    "objects/info/alternates",
                    "objects/info/http-alternates",
                    "info/grafts",
                    "rebase-apply",
                    "rebase-merge",
                    "MERGE_HEAD",
                    "CHERRY_PICK_HEAD",
                    "REVERT_HEAD",
                    "BISECT_LOG",
                },
                "GIT_BUSY",
            )
            if stat.S_ISDIR(s.st_mode):
                identity(f)
                walk(f)
            else:
                check(not rel.startswith("hooks/") or rel.endswith(".sample"), "GIT_HOOK")
                table[rel] = digest(f)

    identity(root)
    walk(root)
    return sha(encode(table))


def git(root, *args):
    return subprocess.check_output(
        [
            "/usr/bin/git",
            "--no-optional-locks",
            "--no-replace-objects",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "core.fsmonitor=false",
            "--git-dir=.git",
            *args,
        ],
        cwd=root,
        stderr=subprocess.PIPE,
        env=dict(
            PATH="/usr/bin:/bin",
            HOME="/dev/null",
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL="/dev/null",
            GIT_ALLOW_PROTOCOL="",
            GIT_NO_LAZY_FETCH="1",
        ),
        timeout=30,
    )


def compare(old, new):
    keys = git(old, "config", "--file", ".git/config", "--no-includes", "--name-only", "--list")
    for k in keys.decode().lower().splitlines():
        check(
            k
            in {
                "core.bare",
                "core.filemode",
                "core.repositoryformatversion",
                "core.logallrefupdates",
                "core.ignorecase",
                "core.precomposeunicode",
                "remote.origin.url",
                "remote.origin.fetch",
            }
            or (k.startswith("branch.") and k.endswith((".remote", ".merge"))),
            "GIT_CONFIG",
        )
    try:
        git(old, "diff-index", "--cached", "--quiet", "HEAD", "--")
    except subprocess.CalledProcessError as error:
        raise ValueError("GIT_STAGED") from error
    table = {}
    changes = []
    for name in git(old, "ls-files", "-z").decode().split("\0"):
        if not name:
            continue
        rel = Path(name)
        check(not rel.is_absolute() and ".." not in rel.parts and ".git" not in rel.parts, "SCOPE")
        before, after = digest(old / rel), digest(new / rel)
        # Preserve stricter read permissions without treating them as content edits.
        check((before[1] ^ after[1]) & 0o7111 == 0 and after[1] & ~before[1] == 0, "MODE")
        if before[0] != after[0]:
            check(rel.name in LOCKS, "TRACKED_DIFFERENCE")
            changes.append(name)
        table[name] = [before, after]
    return {"tracked": len(table), "keptLocks": changes, "tree": sha(encode(table))}


def exclusive_move(src, dst):
    # Atomic, same-volume, no-clobber. A concurrently created .git always wins.
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        result = libc.renamex_np(os.fsencode(src), os.fsencode(dst), 4)
    else:
        result = libc.renameat2(-100, os.fsencode(src), -100, os.fsencode(dst), 1)
    if result:
        raise ValueError("DESTINATION_BUSY")


def exchange(src, dst):
    # Both names must still exist at the atomic operation. In particular,
    # a concurrent disconnect must never recreate a removed account marker.
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        result = libc.renamex_np(os.fsencode(src), os.fsencode(dst), 2)  # RENAME_SWAP
    else:
        result = libc.renameat2(-100, os.fsencode(src), -100, os.fsencode(dst), 2)
    if result:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def replace(path, previous, new):
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(new)
            f.flush()
            os.fsync(f.fileno())
        check(digest(path)[0] == sha(previous), "STALE")
        exchange(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def durable(path, data):
    with path.open("xb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())


def idle(home):
    data = private(home / ".maoe-independent")
    for name in ("orders", "engineering"):
        path = data / name
        if not path.exists():
            continue
        for folder in private(path).iterdir():
            check(folder.name != "active.json", "BUSY")
            if lab.SHA.fullmatch(folder.name):
                private(folder)
                state = folder / ("state.json" if name == "engineering" else "result.json")
                terminal = {"accepted", "stopped", "failed"}
                if name == "orders":
                    # Synthetic functions have no second accept operation.
                    terminal.update({"needs_review", "timeout"})
                check(state.is_file(), "OPEN_ORDER")
                row = read(state, 2**22)
                check(row.get("status") in terminal and not row.get("pending"), "OPEN_ORDER")
    for path in (
        "records/project-roots.json",
        "research-roots.json",
        "records/research-roots.json",
    ):
        check(not os.path.lexists(data / path), "LEGACY_SCOPE")


def paths(key):
    labdir = private(private(LABS) / key)
    home = private(labdir / "home")
    local = private(private(home / ".maoe-independent") / "intake")
    private(private(local / "projects") / key)
    private(private(REGISTRY) / key)
    return [
        REGISTRY / key / "project.json",
        local / "projects" / key / "project.json",
        labdir / "binding.json",
        lab.account_path(key),
        private(STORE / "git-remotes") / (key + ".json"),
    ]


@contextlib.contextmanager
def guard(key, identities):
    check(
        lab.ID.fullmatch(key)
        and key != "maoe"
        and LABS not in ROOT.parents
        and not (ROOT.parent / "binding.json").exists(),
        "SCOPE",
    )
    private(STORE)
    private(REGISTRY.parent)
    labdir = private(private(LABS) / key)
    with contextlib.ExitStack() as stack:
        stack.enter_context(hold(labdir / ".lock"))
        local = private(private(labdir / "home") / ".maoe-independent") / "intake"
        for base in (REGISTRY.parent, local):
            for tag in ("registry", key):
                stack.enter_context(hold(base / (".lock-" + tag)))
        for uid in sorted(set(identities)):
            stack.enter_context(lab.project_lock(uid))
        # Existing pins retain the same repository ID throughout. Avoid borrowing
        # the global claim lock from independent projects creating new repos.
        yield


def separate(a, b):
    return a != b and a not in b.parents and b not in a.parents


def inspect(key, target):
    folder, _, home, binding = lab.binding(key)
    idle(home)
    files = paths(key)
    records = [read(p) for p in files]
    master, local, _, link, pin = records
    old = Path(master["root"])
    check(lab.linked(key, binding) and link == lab.account_record(key, binding), "NOT_LINKED")
    check(
        pin["id"] == key
        and pin["identity"] == identity(old)
        and pin["git"] == identity(old / ".git"),
        "CLOUD_MISMATCH",
    )
    check(
        target.is_absolute()
        and not os.path.lexists(target / ".git")
        and not any(os.path.lexists(p / ".git") for p in target.parents)
        and not all((target / name).exists() for name in ("HEAD", "objects", "refs")),
        "GIT_EXISTS",
    )
    uid = identity(target)
    check(target.stat().st_dev == STORE.stat().st_dev and uid != master["identity"], "VOLUME")
    for other in [old, STORE, ROOT, LABS]:
        check(separate(target, other), "OVERLAP")
    for path in REGISTRY.iterdir():
        if lab.ID.fullmatch(path.name):
            other = read(private(path) / "project.json")
            check(separate(target, Path(other["root"])) and uid != other["identity"], "OVERLAP")
    for path in files[-1].parent.glob("*.json"):
        if lab.ID.fullmatch(path.stem) and path != files[-1]:
            check(read(path)["repository"] != pin["repository"], "CLOUD_DUPLICATE")
    check(
        not any(Path(r) == old or old in Path(r).parents for r in master["references"]), "REFERENCE"
    )
    # Both roots must pass the host's registration policy before comparing
    # their proofs, including any already approved, exact adapter image paths.
    new = dict(master, root=str(target), identity=uid)
    check(
        version(master) == master["version"] == local["version"] == version(new),
        "SOURCE_DIFFERENCE",
    )
    proof = dict(
        id=key,
        target=str(target),
        identity=uid,
        old=master["identity"],
        meta=[digest(p)[0] for p in files],
        git=inventory(old / ".git"),
        **compare(old, target),
    )
    return files, records, proof


def revert(journal):
    plan = read(journal / "plan.json", 2**22)
    key, target = plan["id"], Path(plan["target"])
    check(target.is_absolute() and identity(target) == plan["identity"], "RECOVERY_TARGET")
    files = paths(key)
    old = [(journal / f"{i}.before").read_bytes() for i in range(len(files))]
    check([sha(x) for x in old] == plan["meta"], "RECOVERY_RECORD")
    old_root = Path(json.loads(old[0])["root"])
    check(
        identity(old_root) == plan["old"]
        and identity(old_root / ".git") == json.loads(old[4])["git"],
        "RECOVERY_SOURCE",
    )
    new = [(journal / f"{i}.after").read_bytes() for i in range(len(files))]
    staged = (journal / "paused").read_bytes()
    current = []
    for i, path in enumerate(files):
        # A concurrent disconnect wins. Never recreate a revoked account link.
        try:
            now = digest(path)[0]
        except FileNotFoundError:
            if i != 3:
                raise
            current.append(None)
            continue
        candidates = [old[i], new[i]] + ([staged] if i == 0 else [])
        check(any(sha(x) == now for x in candidates), "RECOVERY_CONFLICT")
        current.append(next(x for x in candidates if sha(x) == now))
    dest = target / ".git"
    installed = (
        os.path.lexists(dest)
        and not dest.is_symlink()
        and dest.is_dir()
        and identity(dest) == plan["gitId"]
    )
    if installed:
        check(inventory(dest) == plan["git"], "RECOVERY_GIT")
    if current[0] != staged:
        replace(files[0], current[0], staged)
    if installed:
        exclusive_move(dest, journal / "returned")
    for i in range(1, len(files)):
        if current[i] is not None and current[i] != old[i]:
            try:
                replace(files[i], current[i], old[i])
            except FileNotFoundError:
                if i != 3:
                    raise
    replace(files[0], staged, old[0])
    (journal / "rolled-back").touch(mode=0o600, exist_ok=False)


def recover(key, receipt):
    check(lab.ID.fullmatch(key) and lab.SHA.fullmatch(receipt), "INPUT")
    journal = private(private(STORE / "relocations") / receipt)
    plan = read(journal / "plan.json", 2**22)
    check(
        key == plan["id"]
        and sha(encode({k: v for k, v in plan.items() if k != "gitId"})) == receipt,
        "RECOVERY_RECORD",
    )
    with guard(key, [plan["old"], plan["identity"]]):
        check(
            not (journal / "complete").exists() and not (journal / "rolled-back").exists(), "CLOSED"
        )
        idle(LABS / key / "home")
        revert(journal)
    return {"rolledBack": True}


def migrate(key, target, approval=None):
    check(lab.ID.fullmatch(key) and key != "maoe" and target.is_absolute(), "INPUT")
    first = lab.profile(key)
    ids = [first["identity"], identity(target)]
    with guard(key, ids):
        files, records, proof = inspect(key, target)
        check([proof["old"], proof["identity"]] == ids, "STALE")
        ticket = sha(encode(proof))
        result = dict(
            approval=ticket, changed=False, tracked=proof["tracked"], keptLocks=proof["keptLocks"]
        )
        if approval is None:
            return result
        check(approval == ticket, "STALE")
        cloud(records[0])
        old = Path(records[0]["root"])
        with tempfile.TemporaryDirectory(dir=STORE) as staging:
            stage = Path(staging) / "git"
            shutil.copytree(old / ".git", stage, symlinks=True)
            check(inventory(stage) == proof["git"], "COPY")
            check(inspect(key, target)[2] == proof, "STALE")
            backup = private(STORE / "relocations", create=True)
            journal = backup / ticket
            if journal.exists():
                private(journal)
                check((journal / "rolled-back").is_file(), "RECOVERY_REQUIRED")
                archive = Path(tempfile.mkdtemp(dir=backup, prefix="previous-"))
                exclusive_move(journal, archive / ticket)
            draft = Path(staging) / "journal"
            draft.mkdir(mode=0o700)
            after = [dict(r, identity=ids[1]) for r in records]
            for i in (0, 1):
                after[i]["root"] = str(target)
            after[4]["git"] = identity(stage)
            paused = encode(dict(records[0], parked=True))
            before = [p.read_bytes() for p in files]
            check([sha(x) for x in before] == proof["meta"], "STALE")
            after = [encode(r) for r in after]
            for i, data in enumerate(before):
                durable(draft / f"{i}.before", data)
                durable(draft / f"{i}.after", after[i])
            durable(draft / "paused", paused)
            durable(draft / "plan.json", encode(dict(proof, gitId=identity(stage))))
            exclusive_move(draft, journal)
            try:
                replace(files[0], before[0], paused)
                check(identity(target) == ids[1] and identity(old) == ids[0], "CHANGED")
                exclusive_move(stage, target / ".git")
                for i in (1, 2, 4, 3):
                    replace(files[i], before[i], after[i])
                # Publication is the last step. A dead process must not release
                # its locks with an unverified target visible to live clients.
                candidate = json.loads(after[0])
                cloud(candidate)
                check(lab.linked(key, read(files[2])), "NOT_LINKED")
                check(
                    identity(old) == ids[0]
                    and identity(old / ".git") == records[4]["git"]
                    and identity(target) == ids[1]
                    and identity(target / ".git") == json.loads(after[4])["git"]
                    and inventory(target / ".git") == inventory(old / ".git") == proof["git"]
                    and compare(old, target)["tree"] == proof["tree"]
                    and version(candidate) == records[0]["version"]
                    and all(digest(files[i])[0] == sha(after[i]) for i in range(1, len(files))),
                    "CHANGED",
                )
                replace(files[0], paused, after[0])
                (journal / "complete").touch(mode=0o600, exist_ok=False)
            except BaseException:
                revert(journal)
                raise
    return dict(result, changed=True)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("id")
    parser.add_argument("destination", type=Path, nargs="?")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--apply")
    group.add_argument("--recover")
    args = parser.parse_args()
    try:
        check(bool(args.destination) != bool(args.recover), "INPUT")
        result = (
            recover(args.id, args.recover)
            if args.recover
            else migrate(args.id, args.destination, args.apply)
        )
        print(json.dumps(result))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as e:
        msg = str(e) if type(e) is ValueError else type(e).__name__
        print(json.dumps({"error": msg}, ensure_ascii=False))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
