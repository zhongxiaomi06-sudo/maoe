"""Bounded registry downloads for one isolated, script-free pnpm v9 assembly."""

import base64
import binascii
import hashlib
import http.client
import json
import os
import re
import socket
import ssl
import stat
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import cache
from pathlib import Path

import yaml

HOST = "registry.npmjs.org"
MB = 1024 * 1024
GROUPS = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
NAME = re.compile(r"(?:@[A-Za-z0-9][A-Za-z0-9._~-]*/)?[A-Za-z0-9][A-Za-z0-9._~-]*")
VERSION = re.compile(
    r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)"
    r"(?:-[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*)?(?:\+[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*)?",
    re.ASCII,
)
LIMIT = 1600
CREDENTIAL = re.compile(
    r"(?:^|[:/_-])(?:_?auth(?:token)?|_?password|token|secret|username|credentials?|"
    r"npm_auth_token|registry|registries|publishConfig|npmrc|certfile|keyfile)$",
    re.I,
)
SOURCE = re.compile(
    r"(?:[a-z]{1,24}(?:\+[a-z]{1,24})?://|(?:^|[\s@])(?:git|link|file|github|workspace|"
    r"patch|https?|ssh|gitlab|bitbucket|catalog):|git@[^\s]+:|npm_[A-Za-z0-9]{30,}|"
    r"gh[pousr]_[a-zA-Z0-9]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY)",
    re.I,
)


class RefusalError(Exception):
    pass


def require(ok, code):
    if not ok:
        raise RefusalError(code)


def fields(pairs):
    result = {}
    for key, value in pairs:
        require(type(key) is str and key not in result, "DUPLICATE")
        require(key not in ("__proto__", "prototype", "constructor"), "KEY")
        result[key] = value
    return result


class LockLoader(yaml.SafeLoader):
    """Keep SafeLoader's data-only constructors. Refuse aliases, merges and duplicate keys."""

    depth = 0
    total = 0

    def compose_node(self, parent, index):
        event = self.peek_event()
        require(not getattr(event, "anchor", None) and not getattr(event, "tag", None), "YAML_TAG")
        self.depth += 1
        self.total += 1
        require(self.depth <= 32 and self.total <= 300_000, "LIMIT")
        node = super().compose_node(parent, index)
        self.depth -= 1
        return node

    def construct_mapping(self, node, deep=False):
        return fields(self.construct_pairs(node, deep=deep))


def mapping(value, code="GRAPH"):
    require(type(value) is dict, code)
    return value


def metadata(obj, depth=0, parent=None):
    require(depth <= 32, "LIMIT")
    if isinstance(obj, dict):
        for key, value in obj.items():
            require(parent in GROUPS or not CREDENTIAL.search(key), "CREDENTIALS")
            require(
                parent in GROUPS
                or key
                not in (
                    "patchedDependencies",
                    "patch_hash",
                    "patchHash",
                    "tarball",
                    "directory",
                    "repositoryUrl",
                    "repo",
                    "commit",
                    "gitHead",
                    "bundledDependencies",
                    "bundleDependencies",
                ),
                "SOURCE",
            )
            require(not SOURCE.search(key), "SOURCE")
            if key == "deprecated" and type(value) is str and parent not in GROUPS:
                require(
                    not re.search(r"://[^/\s]+@|npm_[\w-]{30,}|gh[pousr]_[\w-]{30,}", value),
                    "CREDENTIALS",
                )
                continue
            metadata(value, depth + 1, key)
    elif isinstance(obj, list):
        for item in obj:
            metadata(item, depth + 1)
    elif isinstance(obj, str):
        require(not SOURCE.search(obj), "SOURCE")
    else:
        require(type(obj) in (int, float, bool, type(None)), "YAML")


def name(value):
    require(
        type(value) is str and len(value) <= 214 and NAME.fullmatch(value) and ".." not in value,
        "NAME",
    )
    return value


def package_id(value):
    require(type(value) is str and len(value) <= 448, "VERSION")
    pkg, sep, version = value.rpartition("@")
    require(sep and VERSION.fullmatch(version), "VERSION")
    return name(pkg), version


def bare(reference):
    # The peer suffix is an opaque local graph key, never part of a registry request.
    require(type(reference) is str and 0 < len(reference) <= 8192, "REFERENCE")
    core, sep, peers = reference.partition("(")
    if sep:
        require(
            peers.endswith(")")
            and re.fullmatch(r"[\w@./+~()=-]+", peers, re.ASCII)
            and "patch_hash=" not in peers
            and ".." not in peers
            and peers.count(")") == peers.count("(") + 1,
            "PEERS",
        )
    return core


def specifier(alias, spec):
    require(type(spec) is str and 0 < len(spec) <= 1024, "SPECIFIER")
    target = alias
    if spec.startswith("npm:"):
        target, sep, spec = spec[4:].rpartition("@")
        require(sep, "ALIAS")
        name(target)
    require(re.fullmatch(r"[A-Za-z0-9_.~*^<>=|+ -]+", spec) and ".." not in spec, "SPECIFIER")
    return target


def target_id(alias, reference):
    name(alias)
    require(type(reference) is str, "REFERENCE")
    ref = reference.removeprefix("npm:")
    if VERSION.fullmatch(bare(ref)):
        ref = alias + "@" + ref
    package_id(bare(ref))
    return ref


def supported(row):
    for key, target in (("os", "darwin"), ("cpu", "arm64"), ("libc", None)):
        if key not in row:
            continue
        tags = row[key]
        if type(tags) is str:
            tags = [tags]
        require(
            type(tags) is list
            and tags
            and all(type(v) is str and re.fullmatch(r"!?[A-Za-z0-9._-]+", v) for v in tags),
            "PLATFORM",
        )
        positives = {v for v in tags if not v.startswith("!")}
        if (target and "!" + target in tags) or (
            positives and not positives.intersection({target, "any"})
        ):
            return False
    return True


def integrity(row):
    resolution = mapping(row.get("resolution"), "INTEGRITY")
    require(set(resolution) == {"integrity"}, "RESOLUTION")
    value = resolution["integrity"]
    require(type(value) is str and value.startswith("sha512-") and len(value) == 95, "INTEGRITY")
    try:
        raw = base64.b64decode(value[7:], validate=True)
    except (ValueError, binascii.Error):
        raise RefusalError("INTEGRITY") from None
    require(len(raw) == 64 and base64.b64encode(raw).decode() == value[7:], "INTEGRITY")
    return raw.hex()


def plan(data):
    require(
        type(data) is dict
        and set(data) == {"manifest", "lock"}
        and all(type(s) is str for s in data.values()),
        "INPUT",
    )
    require(len(data["manifest"]) <= MB and len(data["lock"]) <= 8 * MB, "LIMIT")
    try:
        manifest = mapping(json.loads(data["manifest"], object_pairs_hook=fields), "MANIFEST")
        lock = mapping(yaml.load(data["lock"], Loader=LockLoader), "LOCK")
    except (ValueError, yaml.YAMLError, RecursionError):
        raise RefusalError("PARSE") from None
    scripts = mapping(manifest.get("scripts", {}), "MANIFEST")
    require(
        not set(scripts).intersection(
            {
                "preinstall",
                "install",
                "postinstall",
                "prepare",
                "preprepare",
                "postprepare",
                "prepublish",
                "pnpm:devPreinstall",
            }
        ),
        "LIFECYCLE",
    )
    require(
        not any(k in manifest for k in ("workspaces", "pnpm", "bundledDependencies", "overrides")),
        "MANIFEST_POLICY",
    )
    slim = {group: mapping(manifest[group], "MANIFEST") for group in GROUPS if group in manifest}
    # Ignore unrelated project metadata, including private:true. None of it
    # enters the child project. Only registry dependency specs may cross.
    metadata(
        {
            k: v
            for k, v in manifest.items()
            if k
            not in (
                "scripts",
                "description",
                "homepage",
                "repository",
                "bugs",
                "author",
                "contributors",
                "funding",
            )
        }
    )
    require(str(lock.get("lockfileVersion")) == "9.0", "LOCK_VERSION")
    require(
        set(lock) <= {"lockfileVersion", "settings", "importers", "packages", "snapshots"},
        "LOCK_POLICY",
    )
    metadata(lock)
    require(set(mapping(lock.get("importers"), "IMPORTER")) == {"."}, "IMPORTER")
    importer = mapping(lock["importers"]["."], "IMPORTER")
    require(set(importer) <= set(GROUPS), "IMPORTER")
    packages = mapping(lock.get("packages"), "PACKAGES")
    snapshots = mapping(lock.get("snapshots"), "SNAPSHOTS")
    require(0 < len(packages) <= LIMIT and 0 < len(snapshots) <= LIMIT * 3, "LIMIT")
    digests = {}
    platform = {}
    for key, item in packages.items():
        package_id(key)
        row = mapping(item)
        require(
            not set(row).intersection({"scripts", "hasInstallScript", "requiresBuild"}), "LIFECYCLE"
        )
        digests[key] = integrity(row)
        platform[key] = supported(row)
    roots = []
    for group in GROUPS:
        declared = slim.get(group, {})
        resolved = mapping(importer.get(group, {}))
        require(set(declared) <= set(resolved) or group == "peerDependencies", "MANIFEST_DRIFT")
        for alias, spec in declared.items():
            specifier(name(alias), spec)
        for alias, dep in resolved.items():
            require(set(mapping(dep)) == {"specifier", "version"}, "IMPORTER")
            spec = declared.get(alias, slim.get("peerDependencies", {}).get(alias))
            require(spec == dep["specifier"], "MANIFEST_DRIFT")
            ref = target_id(alias, dep["version"])
            require(package_id(bare(ref))[0] == specifier(alias, spec), "ALIAS")
            roots.append((ref, group == "optionalDependencies"))
    edges = {}
    for key, item in snapshots.items():
        require(bare(key) in packages, "GRAPH")
        row = mapping(item)
        require(
            set(row)
            <= {"dependencies", "optionalDependencies", "optional", "transitivePeerDependencies"},
            "SNAPSHOT_POLICY",
        )
        links = []
        for group in ("dependencies", "optionalDependencies"):
            for alias, ref in mapping(row.get(group, {})).items():
                target = target_id(alias, ref)
                require(target in snapshots, "GRAPH")
                links.append((target, group == "optionalDependencies"))
        edges[key] = links
    require(roots, "IMPORTER")
    seen = set()
    wanted = {}
    while roots:
        ref, optional = roots.pop()
        require(ref in edges, "GRAPH")
        key = bare(ref)
        if not platform[key]:
            require(optional, "PLATFORM_REQUIRED")
            continue
        if ref in seen:
            continue
        seen.add(ref)
        wanted[key] = digests[key]
        roots.extend(edges[ref])
    require(wanted, "EMPTY")
    return slim, lock, wanted, seen


@cache
def tls():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    return context


def registry_stream(key, session=None):
    pkg, version = package_id(key)
    path = f"/{pkg}/-/{pkg.split('/')[-1]}-{version}.tgz"
    # No URL parser, redirects, proxies, cookie jar, netrc, custom headers,
    # inherited credentials or application-controlled endpoints.
    conn = (
        session.pop() if session else http.client.HTTPSConnection(HOST, timeout=20, context=tls())
    )
    keep = False
    try:
        conn.request("GET", path, headers={"Accept-Encoding": "identity"})
        response = conn.getresponse()
        require(response.status not in (502, 503, 504), "TEMPORARY")
        require(not 300 <= response.status < 400, "REDIRECT")
        require(response.status not in (401, 403), "NON_PUBLIC")
        require(response.status != 404, "NOT_FOUND")
        require(response.status != 429, "RATE_LIMIT")
        require(response.status == 200, "HTTP")
        require(
            response.getheader("Content-Encoding", "identity").lower() == "identity", "ENCODING"
        )
        require(response.length is None or 0 < response.length <= 128 * MB, "LIMIT")
        expected = response.length
        received = 0
        while block := response.read(128 * 1024):
            received += len(block)
            yield block
        require(expected is None or received == expected, "INCOMPLETE_READ")
        keep = session is not None and not response.will_close and response.isclosed()
    except ssl.SSLCertVerificationError:
        raise RefusalError("TLS_CERTIFICATE") from None
    except ssl.SSLEOFError:
        raise RefusalError("TLS_EOF") from None
    except ssl.SSLError:
        raise RefusalError("TLS") from None
    except TimeoutError:
        raise RefusalError("TIMEOUT") from None
    except socket.gaierror:
        raise RefusalError("DNS") from None
    except (OSError, http.client.HTTPException):
        raise RefusalError("NETWORK") from None
    finally:
        if keep:
            session.append(conn)
        else:
            conn.close()


def exclusive(path):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    return os.fdopen(os.open(path, flags, 0o600), "wb")


def download(wanted, fetch, stats):
    targets = {}
    for key, digest in wanted.items():
        targets.setdefault(digest, key)
    stats["count"] = len(targets)
    directory = Path("tarballs")
    directory.mkdir(mode=0o700)
    mutex = threading.Lock()
    cancelled = threading.Event()
    deadline = time.monotonic() + 480
    # Only transport reuse, per worker for this one confirmation. No cookie
    # handling, cross-order sockets, persistent cache or alternate registry.
    clients = {}

    def stream_for(key):
        if fetch is not registry_stream:
            return fetch(key)
        with mutex:
            session = clients.setdefault(threading.get_ident(), [])
        return registry_stream(key, session)

    def attempt(digest, key):
        partial = directory / (digest + ".part")
        created = False
        try:
            hasher = hashlib.sha512()
            size = 0
            with exclusive(partial) as stream:
                created = True
                for block in stream_for(key):
                    if cancelled.is_set():
                        return
                    require(time.monotonic() < deadline, "TIMEOUT")
                    size += len(block)
                    with mutex:
                        stats["bytes"] += len(block)
                        require(size <= 128 * MB and stats["bytes"] <= 2048 * MB, "LIMIT")
                    stream.write(block)
                    hasher.update(block)
            require(size and hasher.hexdigest() == digest, "DIGEST")
            os.link(partial, directory / (digest + ".tgz"), follow_symlinks=False)
            with mutex:
                stats["verified"] += 1
        finally:
            if created:
                partial.unlink(missing_ok=True)

    # Retry only a public, immutable GET interrupted in transit. Always
    # restart the individual byte stream. Completed packages stay put.
    def one(digest, key):
        try:
            for index in range(4):
                if cancelled.is_set():
                    return
                require(time.monotonic() < deadline, "TIMEOUT")
                try:
                    return attempt(digest, key)
                except RefusalError as exc:
                    if index == 3 or str(exc) not in {
                        "TIMEOUT",
                        "DNS",
                        "NETWORK",
                        "TEMPORARY",
                        "INCOMPLETE_READ",
                        "TLS_EOF",
                    }:
                        raise
                    with mutex:
                        stats["retried"] = stats.get("retried", 0) + 1
                    if cancelled.wait(0.25 * (2**index)):
                        return
        except Exception:
            cancelled.set()
            raise

    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            jobs = [pool.submit(one, digest, key) for digest, key in targets.items()]
            for job in as_completed(jobs):
                job.result()
    finally:
        for session in clients.values():
            for conn in session:
                conn.close()
    require(stats["verified"] == len(targets), "INCOMPLETE")


def project(slim, lock, wanted, seen):
    # The immutable input has already been validated in full. A pnpm file:
    # reference to an absent optional archive can materialize a broken
    # symlink even when the target architecture is excluded. Omit just
    # those edges in the disposable graph, not compatible optional nodes.
    def omit(alias, ref):
        dest = target_id(alias, ref)
        if dest in seen:
            return False
        require(not supported(lock["packages"][bare(dest)]), "GRAPH")
        return True

    importer = lock["importers"]["."]
    optional = importer.get("optionalDependencies", {})
    for alias, entry in list(optional.items()):
        if omit(alias, entry["version"]):
            require(alias in slim.get("optionalDependencies", {}), "MANIFEST_DRIFT")
            del slim["optionalDependencies"][alias]
            del optional[alias]
    lock["snapshots"] = {k: v for k, v in lock["snapshots"].items() if k in seen}
    for node in lock["snapshots"].values():
        optional = node.get("optionalDependencies", {})
        for alias, ref in list(optional.items()):
            if omit(alias, ref):
                del optional[alias]
    lock["packages"] = {k: v for k, v in lock["packages"].items() if k in wanted}
    # pnpm v11 resolves by depPath, not just the tarball field. Relabel
    # reachable nodes and every incoming edge together. Keep peers verbatim.
    files = {}
    packages = {}
    for key, row in lock["packages"].items():
        pkg, version = package_id(key)
        digest = integrity(row)
        local = "file:../tarballs/" + digest + ".tgz"
        target = pkg + "@" + local
        require(target not in packages, "LOCAL_COLLISION")
        require(
            row.get("version", version) == version and row.get("name", pkg) == pkg, "PACKAGE_ID"
        )
        files[key] = (target, local)
        packages[target] = {
            **row,
            "version": version,
            "resolution": {**row["resolution"], "tarball": local},
        }

    def rewrite(alias, ref):
        key = bare(target_id(alias, ref))
        target, local = files[key]
        old = bare(ref)
        return (local if VERSION.fullmatch(old) else target) + ref[len(old) :]

    for group in GROUPS:
        for alias, entry in lock["importers"]["."].get(group, {}).items():
            entry["version"] = rewrite(alias, entry["version"])
    snapshots = {}
    for ref, row in lock["snapshots"].items():
        key = bare(ref)
        target = files[key][0] + ref[len(key) :]
        require(target not in snapshots, "LOCAL_COLLISION")
        for group in ("dependencies", "optionalDependencies"):
            for alias, edge in row.get(group, {}).items():
                row[group][alias] = rewrite(alias, edge)
        snapshots[target] = row
    lock.update(packages=packages, snapshots=snapshots)


def run(data, check_only, fetch=registry_stream):
    stats = dict(count=0, packages=0, skipped=0, verified=0, bytes=0)
    try:
        before = os.stat(".")
        require(
            before.st_uid == os.getuid()
            and stat.S_IMODE(before.st_mode) == 0o700
            and not os.listdir("."),
            "WORKSPACE",
        )
        slim, lock, wanted, seen = plan(data)
        stats.update(
            count=len(set(wanted.values())),
            packages=len(lock["packages"]),
            skipped=len(lock["packages"]) - len(wanted),
        )
        project(slim, lock, wanted, seen)
        if check_only:
            return dict(ok=True, code="CHECKED", **stats)
        download(wanted, fetch, stats)
        manifest = json.dumps(slim, ensure_ascii=False, separators=(",", ":")).encode()
        encoded = yaml.safe_dump(lock, sort_keys=False, allow_unicode=True, width=4096).encode()
        assembly = Path("assembly")
        assembly.mkdir(mode=0o700)
        for filename, body in (("package.json", manifest), ("pnpm-lock.yaml", encoded)):
            with exclusive(assembly / filename) as out:
                out.write(body)
        return dict(ok=True, code="DOWNLOADED", **stats)
    except RefusalError as exc:
        code = str(exc)
    except OSError:
        code = "STORAGE"
    except Exception:
        code = "INVALID"
    return dict(ok=False, code=code, **stats)


# Only the @tarojs/* subset is routed by the pinned browser resolver.
# The compiler-only entries (including Babel) are deliberately excluded.
FACE_ALIASES = frozenset(
    "@tarojs/" + module
    for module in (
        "helper",
        "shared",
        "api",
        "runtime",
        "components",
        "taro",
        "react",
        "plugin-framework-react",
        "vite-runner",
        "runner-utils",
        "plugin-platform-tt",
        "taro-h5",
        "plugin-platform-h5",
        "components-react",
        "service",
        "cli",
        "plugin-inject",
    )
)


def _matches_version(spec, version):
    # Accept only provable stable exact, caret and tilde constraints.
    triple = r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}"
    if not re.fullmatch(triple, version):
        return False
    if spec == version:
        return True
    if not re.fullmatch("[~^]" + triple, spec):
        return False
    minimum = tuple(map(int, spec[1:].split(".")))
    actual = tuple(map(int, version.split(".")))
    if spec[0] == "~":
        fixed = 2
    else:
        fixed = next((i + 1 for i, part in enumerate(minimum) if part), 3)
    return actual >= minimum and actual[:fixed] == minimum[:fixed]


def _compiler_route(slim, lock, seen):
    """A matching SDK edge predicts a route. It cannot attest installed bytes."""
    sdk = "@open-dy/vibecoding-sdk-opencard"
    cli = "@open-dy/opencard-taro"
    importer = lock["importers"]["."]

    def root(pkg):
        groups = [g for g in GROUPS if pkg in slim.get(g, {}) or pkg in importer.get(g, {})]
        if not groups:
            return None
        if len(groups) != 1 or groups[0] not in ("dependencies", "devDependencies"):
            return False
        dep = importer[groups[0]][pkg]
        ref = target_id(pkg, dep["version"])
        actual, version = package_id(bare(ref))
        if actual != pkg or ref not in seen or dep["specifier"].startswith("npm:"):
            return False
        if not _matches_version(dep["specifier"], version):
            return False
        return ref

    parent = root(sdk)
    if parent is None:
        ref = root(cli)
        source = "ROOT_EDGE"
    elif parent:
        row = lock["snapshots"][parent]
        value = row.get("dependencies", {}).get(cli)
        if not value or cli in row.get("optionalDependencies", {}):
            return "UNPROVEN"
        ref = target_id(cli, value)
        source = "SDK_EDGE"
    else:
        return "UNPROVEN"
    if not ref or ref not in seen:
        return "UNPROVEN"
    actual, version = package_id(bare(ref))
    if actual != cli or version not in {"0.1.25", "0.1.26", "0.1.27"}:
        return "UNPROVEN"
    return source


def inspect_imports(data):
    """In-memory classification only. No installation, resolution or registry I/O."""
    require(type(data) is dict and set(data) == {"lock", "manifest", "imports"}, "INPUT")
    rows = data["imports"]
    require(type(rows) is list and 0 < len(rows) <= 256, "INPUT")
    slim, lock, wanted, seen = plan({"manifest": data["manifest"], "lock": data["lock"]})
    compiler = _compiler_route(slim, lock, seen)
    importer = lock["importers"]["."]
    reachable = {package_id(key)[0] for key in wanted}
    result = dict(
        direct=0,
        npmAlias=0,
        compilerCandidate=0,
        transitiveOnly=0,
        unknown=0,
        typeOnly=0,
        subpaths=0,
    )
    names = set()
    for row in rows:
        require(set(mapping(row)) == {"name", "typeOnly", "subpath"}, "INPUT")
        require(type(row["typeOnly"]) is bool and type(row["subpath"]) is bool, "INPUT")
        pkg = name(row["name"])
        require(pkg not in names, "INPUT")
        names.add(pkg)
        result["typeOnly"] += int(row["typeOnly"])
        result["subpaths"] += int(row["subpath"])
        groups = [g for g in GROUPS if pkg in importer.get(g, {}) or pkg in slim.get(g, {})]
        kind = "unknown"
        if len(groups) == 1 and groups[0] != "peerDependencies":
            dep = importer[groups[0]][pkg]
            ref = target_id(pkg, dep["version"])
            if ref in seen:
                kind = "npmAlias" if dep["specifier"].startswith("npm:") else "direct"
        elif not groups:
            if compiler != "UNPROVEN" and pkg in FACE_ALIASES and not row["typeOnly"]:
                kind = "compilerCandidate"
            elif pkg in reachable:
                kind = "transitiveOnly"
        result[kind] += 1
    # Apply the same identity and projection checks as a dry-run install.
    # This rewrites only the parsed, private in-memory copy of the lock.
    project(slim, lock, wanted, seen)
    return dict(ok=True, code="INSPECTED", compiler=compiler, total=len(names), **result)


def main(argv):
    os.umask(0o077)
    try:
        require(argv in ([], ["--check"], ["--inspect-imports"]), "INPUT")
        raw = sys.stdin.buffer.read(12 * MB + 1)
        require(len(raw) <= 12 * MB, "LIMIT")
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=fields)
        report = inspect_imports(data) if argv == ["--inspect-imports"] else run(data, bool(argv))
    except RefusalError as exc:
        report = dict(ok=False, code=str(exc), count=0)
    except (Exception, KeyboardInterrupt):
        report = dict(ok=False, code="INPUT", count=0)
    print(json.dumps(report, separators=(",", ":")))
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
