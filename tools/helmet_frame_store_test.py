"""No project or historical report inputs. Only newly created synthetic PNGs."""

import ctypes
import errno
import os
import stat
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_frame_store as frames  # noqa: E402


def png(gray):
    def chunk(kind, payload):
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(">I", zlib.crc32(kind+payload)))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", 1, 1, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes((0, gray)))) + chunk(b"IEND", b""))


def save(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


A, B = png(1), png(2)


class Frames(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="maoe-frames-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "run"
        self.folder.mkdir(0o700)
        self.one, self.two = self.folder / "01.png", self.folder / "02.png"
        self.save = Mock(side_effect=save)
        self.store = self.writer()

    def writer(self):
        store = frames.FrameStore(self.folder, self.save)
        self.addCleanup(store.close)
        return store

    def check(self, path, data):
        self.assertEqual(path.read_bytes(), data)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(path.stat().st_nlink, 1)

    def test_default_writer_flushes_restricts_and_syncs_each_independent_copy(self):
        sync = os.fsync
        flushed = []

        def inspect(fd):
            info = os.fstat(fd)
            self.assertEqual(info.st_size, len(A))
            self.assertEqual(stat.S_IMODE(info.st_mode), 0o600)
            flushed.append(info.st_ino)
            sync(fd)

        third = self.folder / "03.png"
        with frames.FrameStore(self.folder) as writer, patch.object(os, "fsync", inspect):
            writer.check_folder()
            previous = os.umask(0o777)
            try:
                writer.write(self.one, A)
                with patch.object(frames, "_clone", return_value=False):
                    writer.write(self.two, A)
            finally:
                os.umask(previous)
            writer.write(third, A)
            writer.check_folder()
        paths = [self.one, self.two, third]
        self.assertEqual(flushed, [path.stat().st_ino for path in paths])
        self.assertEqual(len(set(flushed)), 3)
        for path in paths:
            self.check(path, A)
        with self.assertRaises(ValueError):
            writer.check_folder()
        with self.assertRaises(ValueError):
            writer.write(self.folder / "04.png", B)
        writer.close()

    def test_context_closes_on_sync_failure_without_registering_the_file(self):
        with self.assertRaisesRegex(OSError, "sync"):
            with frames.FrameStore(self.folder) as writer:
                fd = writer._fd
                with patch.object(os, "fsync", side_effect=OSError(errno.EIO, "sync")):
                    writer.write(self.one, A)
        self.assertEqual(writer._sources, {})
        with self.assertRaises(OSError) as error:
            os.fstat(fd)
        self.assertEqual(error.exception.errno, errno.EBADF)
        self.check(self.one, A)

    def test_pinned_creation_cannot_be_redirected_by_a_directory_swap(self):
        original = os.open
        for fallback in (False, True):
            folder = self.root / f"new-{fallback}"
            parked = self.root / f"parked-{fallback}"
            folder.mkdir(0o700)
            dest = folder / "out.png"

            def swap(name, flags, *args, **kwargs):
                if flags & os.O_CREAT:
                    folder.rename(parked)
                    folder.mkdir(0o700)
                    self.assertEqual(name, dest.name)
                    self.assertTrue(os.path.samestat(parked.stat(), os.fstat(kwargs["dir_fd"])))
                return original(name, flags, *args, **kwargs)

            with self.subTest(fallback=fallback), frames.FrameStore(folder) as writer:
                if fallback:
                    writer.write(folder / "first.png", A)
                with patch.object(os, "open", swap), patch.object(frames, "_clone",
                                                                 return_value=False):
                    with self.assertRaisesRegex(ValueError, "FRAME_STORE"):
                        writer.write(dest, A)
                self.assertFalse(dest.exists())
                with self.assertRaisesRegex(ValueError, "FRAME_STORE"):
                    writer.check_folder()

    def test_creation_race_cannot_overwrite_an_occupied_name(self):
        original = os.open

        def occupy(name, flags, *args, **kwargs):
            if flags & os.O_CREAT:
                self.assertTrue(flags & os.O_EXCL and flags & os.O_NOFOLLOW)
                with os.fdopen(original(self.one, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                               "wb") as f:
                    f.write(B)
            return original(name, flags, *args, **kwargs)

        with frames.FrameStore(self.folder) as writer, patch.object(os, "open", occupy):
            with self.assertRaises(FileExistsError):
                writer.write(self.one, A)
        self.check(self.one, B)

    def test_identical_replacement_after_flush_cannot_become_a_source(self):
        sync = os.fsync

        def replace(fd):
            sync(fd)
            self.one.rename(self.root / "parked")
            save(self.one, A)

        with frames.FrameStore(self.folder) as writer, patch.object(os, "fsync", replace):
            with self.assertRaisesRegex(ValueError, "FRAME_STORE"):
                writer.write(self.one, A)
            self.assertEqual(writer._sources, {})
        self.check(self.one, A)
        self.check(self.root / "parked", A)

    def test_native_clone_or_unsupported_fallback_is_independent(self):
        status = []

        def observe(*args):
            status.append(native(*args))
            return status[-1]

        native = frames._clone
        with patch.object(frames, "_clone", observe):
            self.store.write(self.one, A)
            self.store.write(self.two, bytes(bytearray(A)))
        self.assertEqual(len(status), 1)
        self.assertEqual(self.save.call_count, 1 if status[0] else 2)
        self.check(self.one, A)
        self.check(self.two, A)
        self.assertFalse(self.one.samefile(self.two))
        self.two.write_bytes(B)
        self.check(self.one, A)
        self.check(self.two, B)

    def test_only_this_writer_and_exact_content_can_be_sources(self):
        old = self.folder / "old.png"
        save(old, A)
        other = self.writer()
        with patch.object(frames, "_clone", side_effect=AssertionError), \
                patch.object(Path, "iterdir", side_effect=AssertionError):
            self.store.write(self.one, A)
            self.store.write(self.two, B)
            other.write(self.folder / "other.png", A)
        self.assertEqual(self.save.call_count, 3)
        self.check(old, A)

    def test_unsupported_clone_falls_back_but_other_failures_do_not(self):
        self.store.write(self.one, A)
        for i, error in enumerate((errno.ENOTSUP, errno.ENOSYS, errno.EACCES, errno.EEXIST)):
            def fail(*args):
                ctypes.set_errno(error)
                return -1

            target = self.folder / f"next-{i}.png"
            library = SimpleNamespace(fclonefileat=fail)
            with self.subTest(error=error), patch.object(sys, "platform", "darwin"), \
                    patch.object(ctypes, "CDLL", return_value=library):
                self.save.reset_mock()
                if error in (errno.ENOTSUP, errno.ENOSYS):
                    self.store.write(target, A)
                    self.save.assert_called_once_with(target, A)
                    self.check(target, A)
                else:
                    with self.assertRaises(OSError):
                        self.store.write(target, A)
                    self.save.assert_not_called()
                    self.assertFalse(target.exists())

    def test_rejects_wrong_path_type_occupied_name_or_symlink(self):
        save(self.one, A)
        self.two.symlink_to(self.one)
        vacant = self.folder / "empty.png"
        vacant.symlink_to(self.folder / "missing")
        for path, data in ((self.root / "x.png", A), (self.folder / "../x.png", A),
                           (self.folder / "x.json", A), (self.folder / "x.png", b"not PNG"),
                           (self.one, B), (self.two, A), (vacant, A)):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.store.write(path, data)
        self.save.assert_not_called()
        self.check(self.one, A)
        self.assertFalse((self.root / "x.png").exists())
        self.assertFalse((self.folder / "missing").exists())

    def test_rejects_reuse_of_a_name_even_after_removal(self):
        self.store.write(self.one, A)
        self.one.unlink()
        with self.assertRaises(ValueError):
            self.store.write(self.one, B)
        self.assertFalse(self.one.exists())

    def test_rejects_modified_replaced_linked_or_missing_source(self):
        for i, change in enumerate(("content", "inode", "permission", "link", "missing")):
            store = self.writer()
            source = self.folder / f"source-{i}.png"
            store.write(source, A)
            if change == "content":
                source.write_bytes(B)
            elif change == "permission":
                source.chmod(0o640)
            elif change == "missing":
                source.unlink()
            else:
                parked = source.rename(self.root / f"parked-{i}")
                if change == "inode":
                    save(source, A)
                else:
                    source.symlink_to(parked)
            self.save.reset_mock()
            with self.subTest(change=change), patch.object(frames, "_clone",
                                                           side_effect=AssertionError):
                with self.assertRaises((OSError, ValueError)):
                    store.write(self.two, A)
                self.assertFalse(self.two.exists())
                self.save.assert_not_called()

    def test_no_cross_process_or_replaced_folder(self):
        self.store.write(self.one, A)
        with patch.object(os, "getpid", return_value=os.getpid()+1), \
                self.assertRaises(ValueError):
            self.store.write(self.two, A)
        original = self.folder.rename(self.root / "parked")
        self.folder.symlink_to(original)
        with self.assertRaises((OSError, ValueError)):
            self.writer()
        with self.assertRaises(ValueError):
            self.store.write(self.two, B)
        self.folder.unlink()
        self.folder.mkdir(0o700)
        with self.assertRaises(ValueError):
            self.store.write(self.two, B)
        self.assertFalse(self.two.exists())
        self.assertFalse((original / self.two.name).exists())
        self.folder.chmod(0o755)
        with self.assertRaises(ValueError):
            self.writer()

    def test_failed_save_not_registered_and_digest_match_is_not_enough(self):
        def bad(path, data):
            save(path, data)
            path.chmod(0o640)

        self.save.side_effect = bad
        with self.assertRaises(ValueError):
            self.store.write(self.one, A)
        self.save.side_effect = save
        with patch.object(frames, "_clone", side_effect=AssertionError):
            self.store.write(self.two, A)
            digest = frames.hashlib.sha256(A)
            with patch.object(frames.hashlib, "sha256", return_value=digest), \
                    self.assertRaises(ValueError):
                self.store.write(self.folder / "collision.png", B)
        self.assertEqual(self.save.call_count, 2)

    def test_partial_clone_and_wrong_output_never_overwritten(self):
        self.store.write(self.one, A)
        for i, claimed in enumerate((False, True)):
            target = self.folder / f"partial-{i}.png"

            def broken(*args):
                save(target, B)
                return claimed

            with patch.object(frames, "_clone", broken), self.assertRaises(ValueError):
                self.store.write(target, A)
            self.check(target, B)
        self.save.assert_called_once_with(self.one, A)
        self.check(self.one, A)

    def test_source_change_during_clone_and_extra_link_are_rejected(self):
        self.store.write(self.one, A)

        def race(*args):
            save(self.two, A)
            self.one.write_bytes(B)
            return True

        with patch.object(frames, "_clone", race), self.assertRaises(ValueError):
            self.store.write(self.two, A)
        # Simulate a second link without creating one.
        with self.assertRaises(ValueError):
            frames._stamp(SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_uid=os.getuid(),
                                          st_nlink=2))


if __name__ == "__main__":
    unittest.main()
