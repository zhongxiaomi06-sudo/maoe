"""Exclusive local handoff of a reproducible ZIP, separate from observation evidence."""

import os
import stat
from contextlib import ExitStack
from pathlib import Path

import helmet as h


def _receipt(token, metadata, blob):
    h.check(type(token) is str and h.HEX.fullmatch(token), "TRIAL_TOKEN")
    h.check(type(metadata) is dict and type(blob) is bytes, "TRIAL_INPUT")
    try:
        receipt = h.canonical(metadata)
    except (TypeError, ValueError, RecursionError, OverflowError):
        raise ValueError("TRIAL_METADATA") from None
    h.check(h.sha(receipt) == token, "TRIAL_TOKEN")
    h.check(type(metadata.get("bytes")) is int and metadata["bytes"] == len(blob)
            and metadata.get("zip") == h.sha(blob), "TRIAL_METADATA")
    try:
        files = h.archive.verify_package(blob)
    except ValueError:
        raise ValueError("TRIAL_PACKAGE") from None
    h.check(type(metadata.get("files")) is dict
            and metadata["files"] == h.fingerprint(files), "TRIAL_FILES")
    return receipt


def _private(info, mode):
    h.check(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == mode,
            "TRIAL_PRIVATE")


def _pin(stack, chain, parent, name):
    before = os.stat(name, dir_fd=parent, follow_symlinks=False)
    h.check(stat.S_ISDIR(before.st_mode), "TRIAL_DIRECTORY")
    _private(before, 0o700)
    fd = os.open(name, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent)
    stack.callback(os.close, fd)
    h.check(os.path.samestat(before, os.fstat(fd)), "TRIAL_CHANGED")
    chain.append((parent, name, fd))
    return fd


def _guard(store, chain):
    h.check(store.resolve(strict=True) == store, "TRIAL_SCOPE")
    for parent, name, fd in chain:
        current = os.stat(name, dir_fd=parent, follow_symlinks=False)
        h.check(os.path.samestat(current, os.fstat(fd)), "TRIAL_CHANGED")
        _private(current, 0o700)


def _stamp(info, mode=0o600):
    h.check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "TRIAL_FILE")
    _private(info, mode)
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _entries(folder, verified):
    h.check(set(os.listdir(folder)) == set(verified), "TRIAL_CONTENTS")
    for name, stamp in verified.items():
        info = os.stat(name, dir_fd=folder, follow_symlinks=False)
        h.check(_stamp(info) == stamp, "TRIAL_CHANGED")


def _write(folder, name, data):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    # An interruption before fsync leaves an invalid mode, even after a full write.
    with os.fdopen(os.open(name, flags, 0o400, dir_fd=folder), "wb") as stream:
        _stamp(os.fstat(stream.fileno()), 0o400)
        h.check(stream.write(data) == len(data), "TRIAL_WRITE")
        stream.flush()
        os.fsync(stream.fileno())
        os.fchmod(stream.fileno(), 0o600)
        return _stamp(os.fstat(stream.fileno()))


def _read(folder, name, data, stamp):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=folder), "rb") as stream:
        h.check(_stamp(os.fstat(stream.fileno())) == stamp, "TRIAL_CHANGED")
        h.check(stamp[2] == len(data), "TRIAL_SIZE")
        expected = memoryview(data)
        chunk = 1024 * 1024
        for start in range(0, len(data), chunk):
            h.check(stream.read(chunk) == expected[start:start + chunk], "TRIAL_CONTENTS")
        h.check(not stream.read(1) and _stamp(os.fstat(stream.fileno())) == stamp,
                "TRIAL_CHANGED")


def persist(store, token, metadata, blob, *, create) -> None:
    """Create once or inspect only. A failed creation never permits a second writer."""
    h.check(type(create) is bool, "TRIAL_INPUT")
    h.check(isinstance(store, Path) and store.is_absolute() and ".." not in store.parts
            and store.name == ".maoe-independent" and "\0" not in str(store), "TRIAL_SCOPE")
    files = {"game.zip": blob, "receipt.json": _receipt(token, metadata, blob)}
    try:
        with ExitStack() as stack:
            chain = []
            _guard(store, chain)
            folder = _pin(stack, chain, None, store)
            for name in ("helmet", "trials", token):
                if create:
                    _guard(store, chain)
                    try:
                        os.mkdir(name, 0o700, dir_fd=folder)
                    except FileExistsError:
                        h.check(name != token, "TRIAL_EXISTS")
                folder = _pin(stack, chain, folder, name)
            _guard(store, chain)
            h.check(token in os.listdir(chain[-2][2]), "TRIAL_SCOPE")
            stamps = {} if create else {
                name: _stamp(os.stat(name, dir_fd=folder, follow_symlinks=False))
                for name in files
            }
            _entries(folder, stamps)
            for name, data in files.items():
                if create:
                    # Only start the receipt after verifying every byte of the ZIP.
                    _guard(store, chain)
                    stamps[name] = _write(folder, name, data)
                _read(folder, name, data, stamps[name])
                _entries(folder, stamps)
                _guard(store, chain)
    except (OSError, RuntimeError):
        raise ValueError("TRIAL_IO") from None
