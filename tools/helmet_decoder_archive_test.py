"""Synthetic npm archives only. No dependency downloads, extraction or script execution."""

import gzip
import hashlib
import io
import json
import subprocess
import sys
import tarfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_decoder_ready as d  # noqa: E402


SCRIPT = "package/meshopt_decoder.js"
LICENSE = "package/LICENSE.md"
MARKER = b"SYNTHETIC_INPUT_MUST_STAY_PRIVATE"
CODE = (b"// " + MARKER).ljust(25487, b" ")[:-1] + b"\n"
NOTICE = b"Synthetic notice, not a license.\n".ljust(1079, b" ")


def members():
    return [(SCRIPT, CODE), (LICENSE, NOTICE)] + [
        (f"package/f{i}.js", b"// inert\n") for i in range(1, 19)
    ]


def archive(rows, *, level=6):
    """Keep order and duplicate names. Optional trailing fields denote non-files."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, data, *extra in rows:
            info = tarfile.TarInfo(name)
            if extra:
                info.type, info.linkname = extra
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return gzip.compress(buf.getvalue(), compresslevel=level, mtime=0)


def unpack(blob, *, pinned=None, code=CODE, notice=NOTICE):
    # Re-pin only synthetic data. A bad member must reach the member checks
    # even when its contents have changed the enclosing archive's digest.
    expected = pinned if pinned is not None else blob
    with (
        patch.object(d, "ARCHIVE_SHA512", hashlib.sha512(expected).hexdigest()),
        patch.object(d, "SCRIPT_SHA256", hashlib.sha256(code).hexdigest()),
        patch.object(d, "LICENSE_SHA256", hashlib.sha256(notice).hexdigest()),
        patch.object(tarfile.TarFile, "extract", side_effect=AssertionError("disk extraction")),
        patch.object(tarfile.TarFile, "extractall", side_effect=AssertionError("disk extraction")),
    ):
        return d.unpack(blob)


class DecoderArchiveTest(unittest.TestCase):
    def reject(self, blob, **pins):
        with self.assertRaises(d.Refusal) as rejected:
            unpack(blob, **pins)
        self.assertIsInstance(rejected.exception, ValueError)
        self.assertNotIn(MARKER.decode(), str(rejected.exception))

    def test_only_the_pinned_script_is_returned(self):
        self.assertEqual((d.SCRIPT_SIZE, d.LICENSE_SIZE, d.MAX_ARCHIVE), (25487, 1079, 1048576))
        rows = members()
        self.assertEqual(len(rows), 20)
        for ordered in (rows, rows[::-1]):
            result = unpack(archive(ordered))
            self.assertIs(type(result), bytes)
            self.assertEqual(result, CODE)

    def test_archive_pin_covers_even_unselected_members(self):
        rows = members()
        original = archive(rows)
        rows[9] = (rows[9][0], b"// other bytes\n")
        changed = archive(rows)
        self.assertNotEqual(changed, original)
        self.reject(changed, pinned=original)

    def test_member_count_and_required_names_are_independent(self):
        rows = members()
        extra = ("package/f19.js", b"// inert\n")
        self.reject(archive(rows[:-1]))
        self.reject(archive(rows + [extra]))
        for i in (0, 1):
            with self.subTest(missing=rows[i][0]):
                altered = rows.copy()
                altered[i] = (extra[0], rows[i][1])
                self.reject(archive(altered))

    def test_duplicate_names_even_for_identical_payloads(self):
        rows = members()
        for row in rows[:3]:
            with self.subTest(duplicate=row[0]):
                self.reject(archive(rows[:-1] + [row]))

    def test_paths_are_checked_for_every_member(self):
        for name in (
            "../outside.js", "/package/absolute.js", "package/../escape.js",
            "package/a/../../escape.js", "package/..\\escape.js", "packagex/name.js",
            "package/./alias.js", "package//empty.js",
        ):
            with self.subTest(name=name):
                self.reject(archive(members()[:-1] + [(name, b"// inert\n")]))

    def test_all_members_must_be_regular_files(self):
        for kind, target in (
            (tarfile.LNKTYPE, SCRIPT), (tarfile.SYMTYPE, "meshopt_decoder.js"),
            (tarfile.SYMTYPE, "../outside.js"), (tarfile.DIRTYPE, ""),
            (tarfile.FIFOTYPE, ""), (tarfile.CHRTYPE, ""), (tarfile.BLKTYPE, ""),
        ):
            with self.subTest(kind=kind, target=target):
                row = ("package/f18.js", b"", kind, target)
                self.reject(archive(members()[:-1] + [row]))

    def test_payload_sizes_and_digests_are_independent(self):
        for i, (name, raw) in enumerate(members()[:2]):
            with self.subTest(tampered=name):
                rows = members()
                rows[i] = (name, raw[:-1] + b"!")
                self.reject(archive(rows))
            for altered in (raw[:-1], raw + b"\n"):
                with self.subTest(name=name, size=len(altered)):
                    rows = members()
                    rows[i] = (name, altered)
                    pins = {"code": altered} if i == 0 else {"notice": altered}
                    self.reject(archive(rows), **pins)

    def test_oversized_and_unreadable_archives(self):
        rows = members()
        rows[-1] = (rows[-1][0], b" " * d.MAX_ARCHIVE)
        huge = archive(rows, level=0)
        self.assertGreater(len(huge), d.MAX_ARCHIVE)
        self.reject(huge)
        for blob in (b"", MARKER, gzip.compress(MARKER, mtime=0), archive(members())[:14]):
            with self.subTest(size=len(blob)):
                self.reject(blob)

    def test_real_cli_never_echoes_foreign_input(self):
        # No mocks in the child. A stored gzip block puts the canary in the
        # wire bytes as well as in the decoded payload.
        blob = archive(members(), level=0)
        self.assertIn(MARKER, blob)
        run = subprocess.run(
            [sys.executable, "-IB", str(Path(d.__file__).resolve())],
            cwd="/", env={"PATH": "/usr/bin:/bin", "HOME": "/dev/null"},
            input=blob, capture_output=True, timeout=15, check=False,
        )
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stderr, b"")
        self.assertNotIn(MARKER, run.stdout)
        reply = json.loads(run.stdout)
        self.assertEqual(set(reply), {"status", "code"})
        self.assertEqual(reply["status"], "blocked")
        self.assertRegex(reply["code"], r"^[A-Z][A-Z0-9_]{1,63}$")


if __name__ == "__main__":
    unittest.main()
