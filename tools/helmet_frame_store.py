"""Reuse only this writer's verified PNGs, never snapshots from earlier reports."""

import ctypes
import errno
import hashlib
import os
import stat
import sys
import weakref
from contextlib import contextmanager
from pathlib import Path

_PNG = b"\x89PNG\r\n\x1a\n"
_UNSUPPORTED = {errno.ENOSYS, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EXDEV}


def _require(ok):
    if not ok:
        raise ValueError("FRAME_STORE")


def _clone(src, folder, name):
    """Darwin descriptor variant of clonefile. A clone is never a hard link."""
    if sys.platform != "darwin":
        return False
    try:
        clone = ctypes.CDLL(None, use_errno=True).fclonefileat
    except AttributeError:
        return False
    clone.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
    clone.restype = ctypes.c_int
    if clone(src, folder, os.fsencode(name), 0) == 0:
        return True
    error = ctypes.get_errno()
    if error in _UNSUPPORTED:
        return False
    raise OSError(error, os.strerror(error))


def _stamp(info):
    _require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
             and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1)
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


class FrameStore:
    """One private output directory. A test may inject an exclusive save(path, bytes)."""

    def __init__(self, folder, save=None):
        self._folder = Path(folder).absolute()
        _require((save is None or callable(save)) and ".." not in self._folder.parts)
        self._save = save
        self._pid = os.getpid()
        self._sources = {}
        self._written = set()
        self._fd = os.open(self._folder, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
        self.close = weakref.finalize(self, os.close, self._fd)
        try:
            self.check_folder()
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        try:
            self.check_folder()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()

    def check_folder(self):
        _require(os.getpid() == self._pid and self.close.alive)
        info = self._folder.lstat()
        _require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
                 and stat.S_IMODE(info.st_mode) == 0o700
                 and os.path.samestat(info, os.fstat(self._fd)))

    def _vacant(self, name):
        self.check_folder()
        try:
            os.stat(name, dir_fd=self._fd, follow_symlinks=False)
        except FileNotFoundError:
            return
        raise ValueError("FRAME_STORE")

    def _create(self, path, name, data):
        if self._save is not None:
            self._save(path, data)
            return None
        # Resolve only a leaf beneath the pinned folder, even after a rename.
        self.check_folder()
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW
        with os.fdopen(os.open(name, flags, 0o600, dir_fd=self._fd), "wb") as file:
            fd = file.fileno()
            self.check_folder()
            os.fchmod(fd, 0o600)
            _require(_stamp(os.fstat(fd)) == _stamp(
                os.stat(name, dir_fd=self._fd, follow_symlinks=False)))
            _require(file.write(data) == len(data))
            file.flush()
            os.fsync(fd)
            return _stamp(os.fstat(fd))

    @contextmanager
    def _verified(self, name, data, digest, expected=None):
        self.check_folder()

        def current():
            return _stamp(os.stat(name, dir_fd=self._fd, follow_symlinks=False))

        stamp = current()
        _require(stamp[2] == len(data) and (expected is None or stamp == expected))
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(name, flags, dir_fd=self._fd), "rb") as file:
            _require(_stamp(os.fstat(file.fileno())) == stamp == current())
            content = file.read(len(data)+1)
            _require(content == data and hashlib.sha256(content).digest() == digest)
            del content
            file.seek(0)
            _require(_stamp(os.fstat(file.fileno())) == stamp == current())
            yield file.fileno(), stamp
            self.check_folder()
            _require(_stamp(os.fstat(file.fileno())) == stamp == current())

    def write(self, path, data):
        target = Path(path).absolute()
        name = target.name
        _require(target.parent == self._folder and target.suffix.lower() == ".png"
                 and name not in self._written and type(data) is bytes and data.startswith(_PNG))
        self._vacant(name)
        digest = hashlib.sha256(data).digest()
        source = self._sources.get(digest)
        if source is None:
            expected = self._create(path, name, data)
            with self._verified(name, data, digest, expected) as (_, stamp):
                pass
            self._sources[digest] = (name, stamp)
        else:
            original, stamp = source
            with self._verified(original, data, digest, stamp) as (src, _):
                cloned = _clone(src, self._fd, name)
                expected = None
                if not cloned:
                    # An unsupported volume may fall back only on a vacant name.
                    self._vacant(name)
                    expected = self._create(path, name, data)
                with self._verified(name, data, digest, expected) as (fd, copied):
                    _require(copied[:2] != stamp[:2])
                    if cloned:
                        os.fsync(fd)
        self._written.add(name)
