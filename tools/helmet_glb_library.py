"""Bind the four embedded Three.js sources to the reviewed local package. No resolver or fetch."""

from contextlib import ExitStack
import json
import os
from pathlib import Path
import stat

import helmet as h

_TOOLS = Path(__file__).absolute().parent
_VERSION = "0.180.0"
_INTEGRITY = "sha512-o+qycAMZrh+TsE01GqWUxUIKR1AL0S8pq7zDkYOQw8GqfX8b8VoCKYUoHbhiX5j+7hr8XsuHDVU6+gkQJQKg9w=="
# File identities were checked against the archive identified by the lock SRI.
# The lock is a separate input. It is not a seventh member of the proof.
_PINS = {
    "build/three.module.js": (603113, "c8211c69345d2e9949dc7a8ac969380497aa0600a5a8ac6a459c8cd02dd9cb8a"),
    "build/three.core.js": (1403455, "eb077d2417f61d3e6d9264c317cabc4ea35769ed6b0ab533067292a550784c20"),
    "examples/jsm/loaders/GLTFLoader.js": (
        114739, "67ac5551fdafa6e349bd80c8f8e5e39c136d6b2fb1ad647db9abb21dc86f9e4a"),
    "examples/jsm/utils/BufferGeometryUtils.js": (
        35539, "fda7e946b8e0b5ab39b779206589e7a1079a22eb24efb89d7223e03fdfb1f751"),
    "package.json": (4635, "aa42494664dba4cf76d89c6975ee38321a402f09a048672e190bad6f13beec93"),
    "LICENSE": (1081, "bfe119ea4fd413f5f7ca3fcd63adb0c4a073ed39daa2fe7d3e6b769e21272601"),
}
_JS = tuple(_PINS)[:4]
_LOCK_LIMIT = 65536


def _check(ok, key):
    if not ok:
        raise ValueError("GLB_LIBRARY_" + key)


def _metadata(raw, manifest, notice):
    try:
        lock = json.loads(raw.decode("utf-8"), object_pairs_hook=h.unique)
        package = json.loads(manifest.decode("utf-8"), object_pairs_hook=h.unique)
        packages = lock["packages"]
        entry = packages["node_modules/three"]
        valid = (type(lock["lockfileVersion"]) is int and lock["lockfileVersion"] == 3
                 and packages[""]["dependencies"]["three"] == entry["version"] == _VERSION
                 and entry["integrity"] == _INTEGRITY and entry["license"] == "MIT"
                 and entry["resolved"] == f"https://registry.npmjs.org/three/-/three-{_VERSION}.tgz")
        identity = (package["name"] == "three" and package["version"] == _VERSION
                    and package["license"] == "MIT" and package["type"] == "module")
    except (ValueError, TypeError, KeyError, RecursionError):
        raise ValueError("GLB_LIBRARY_METADATA") from None
    _check(valid, "LOCK")
    _check(identity, "PACKAGE")
    _check(notice.startswith("The MIT License\n\nCopyright © 2010-2025 three.js authors\n".encode())
           and b"Permission is hereby granted" in notice and b'PROVIDED "AS IS"' in notice,
           "LICENSE")


def _stamp(s):
    # Ignore atime, including changes due to this read. Do not tie the snapshot
    # to unrelated concurrent file creation in the tools directory.
    key = (s.st_dev, s.st_ino, s.st_mode, s.st_uid, s.st_gid)
    if stat.S_ISREG(s.st_mode):
        key += (s.st_nlink, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    return key


def _load(stack):
    opened = []

    def acquire(parent, name, directory):
        before = os.stat(name, dir_fd=parent, follow_symlinks=False)
        _check(stat.S_ISDIR(before.st_mode) if directory else
               stat.S_ISREG(before.st_mode) and before.st_nlink == 1, "TYPE")
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        fd = os.open(name, flags | (os.O_DIRECTORY if directory else 0), dir_fd=parent)
        stack.callback(os.close, fd)
        stamp = _stamp(before)
        _check(_stamp(os.fstat(fd)) == stamp, "CHANGED")
        opened.append((parent, name, fd, stamp))
        return fd

    def read(parent, name, limit):
        fd = acquire(parent, name, False)
        size = os.fstat(fd).st_size
        _check(0 < size <= limit, "SIZE")
        with os.fdopen(fd, "rb", closefd=False) as f:
            data = f.read(size + 1)
        _check(len(data) == size, "CHANGED")
        return data

    # Anchor every component separately. A renamed parent must not redirect
    # a later lookup, even if its replacement contains byte-identical files.
    _check(_TOOLS.is_absolute(), "ROOT")
    root = acquire(None, _TOOLS.anchor, True)
    for component in _TOOLS.parts[1:]:
        root = acquire(root, component, True)
    spatial = acquire(root, "spatial", True)
    lock = read(spatial, "package-lock.json", _LOCK_LIMIT)
    modules = acquire(spatial, "node_modules", True)
    package = acquire(modules, "three", True)
    folders = {(): package}
    contents, rows = {}, []
    for path, (length, digest) in _PINS.items():
        *parts, name = path.split("/")
        key = ()
        for part in parts:
            child = key + (part,)
            if child not in folders:
                folders[child] = acquire(folders[key], part, True)
            key = child
        data = read(folders[key], name, length)
        actual = h.sha(data)
        _check(len(data) == length and actual == digest, "DIGEST")
        contents[path] = data
        rows.append([path, actual])
    _metadata(lock, contents["package.json"], contents["LICENSE"])
    proof = h.sha(h.canonical(["scene-glb-library", 1, sorted(rows)]))
    for parent, name, fd, stamp in reversed(opened):
        current = os.stat(name, dir_fd=parent, follow_symlinks=False)
        _check(_stamp(current) == stamp == _stamp(os.fstat(fd)), "CHANGED")
    return {key: contents[key] for key in _JS}, proof


def read_library():
    """Return just the four original JS files and the proof over all six package files."""
    try:
        with ExitStack() as stack:
            return _load(stack)
    except OSError:
        raise ValueError("GLB_LIBRARY_IO") from None
