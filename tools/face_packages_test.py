"""Offline tests. Every archive is an opaque synthetic byte string."""

import base64
import contextlib
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import face_packages as app  # noqa: E402


def contents(key):
    return b"opaque-data:" + key.encode()


def package(key, **extra):
    value = base64.b64encode(hashlib.sha512(contents(key)).digest()).decode()
    return {"resolution": {"integrity": "sha512-" + value}, **extra}


def payload():
    spec = "npm:@demo/tool@^1.0.0"
    deps = {"alias": spec}
    root = "@demo/tool@1.2.3"
    tool = root + "(react@18.3.1)"
    lock = {
        "lockfileVersion": "9.0",
        "settings": {"autoInstallPeers": True, "excludeLinksFromLockfile": False},
        "importers": {".": {"dependencies": {"alias": {"specifier": spec, "version": tool}}}},
        "packages": {
            root: package(root, deprecated="see https://fixture.invalid for migration"),
            "react@18.3.1": package("react@18.3.1"),
            "binary@1.0.0": package("binary@1.0.0", cpu=["arm64"], os=["darwin"]),
            "linux@1.0.0": package("linux@1.0.0", os=["linux"]),
            "intel@1.0.0": package("intel@1.0.0", cpu=["x64"]),
            "sub@1.0.0": package("sub@1.0.0"),
        },
        "snapshots": {
            tool: {
                "dependencies": {"other": "react@18.3.1"},
                "optionalDependencies": {"binary": "1.0.0", "linux": "1.0.0", "intel": "1.0.0"},
            },
            "react@18.3.1": {},
            "binary@1.0.0": {"optional": True},
            "linux@1.0.0": {"dependencies": {"sub": "1.0.0"}},
            "intel@1.0.0": {},
            "sub@1.0.0": {},
        },
    }
    meta = dict(
        name="private-marker",
        private=True,
        packageManager="pnpm@11.0.0",
        scripts={"build": "not executed"},
        dependencies=deps,
    )
    return meta, lock


def encode(meta, lock):
    return {"manifest": json.dumps(meta), "lock": yaml.safe_dump(lock, sort_keys=False)}


class OfflinePackages(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.enterContext(contextlib.chdir(work.name))
        self.meta, self.lock = payload()
        self.inputs = encode(self.meta, self.lock)

    def test_check_cli_uses_stdin_only(self):
        child = subprocess.run(
            [sys.executable, "-IB", app.__file__, "--check"],
            input=json.dumps(self.inputs),
            text=True,
            capture_output=True,
            timeout=12,
            env={"HOME": os.getcwd(), "PATH": "/usr/bin:/bin"},
        )
        self.assertEqual(child.returncode, 0, child.stdout)
        self.assertEqual(child.stderr, "")
        self.assertEqual(
            json.loads(child.stdout),
            dict(ok=True, code="CHECKED", packages=6, count=3, skipped=3, verified=0, bytes=0),
        )
        self.assertEqual(os.listdir("."), [])

    def test_offline_assembly_uses_verified_bytes_only(self):
        seen = []

        def get(key):
            seen.append(key)
            body = contents(key)
            return [body[:3], body[3:]]

        result = app.run(self.inputs, False, get)
        self.assertEqual(result["code"], "DOWNLOADED", result)
        self.assertEqual(result["verified"], 3)
        self.assertEqual(sorted(seen), ["@demo/tool@1.2.3", "binary@1.0.0", "react@18.3.1"])
        self.assertEqual(set(os.listdir(".")), {"assembly", "tarballs"})
        for name in ("assembly", "tarballs"):
            self.assertEqual(stat.S_IMODE(os.stat(name).st_mode), 0o700)
        self.assertEqual(
            json.loads(Path("assembly/package.json").read_text()),
            {"dependencies": self.meta["dependencies"]},
        )
        local = yaml.safe_load(Path("assembly/pnpm-lock.yaml").read_text())
        for key, entry in self.lock["packages"].items():
            file = hashlib.sha512(contents(key)).hexdigest() + ".tgz"
            pkg, version = app.package_id(key)
            if key not in seen:
                self.assertNotIn(pkg + "@file:../tarballs/" + file, local["packages"])
                self.assertFalse(Path("tarballs", file).exists())
                continue
            node = local["packages"][pkg + "@file:../tarballs/" + file]
            self.assertEqual(node["resolution"]["integrity"], entry["resolution"]["integrity"])
            self.assertEqual(node["resolution"]["tarball"], "file:../tarballs/" + file)
            self.assertEqual(node["version"], version)
            self.assertEqual(Path("tarballs", file).read_bytes(), contents(key))
        dep = local["importers"]["."]["dependencies"]["alias"]
        self.assertEqual(dep["specifier"], "npm:@demo/tool@^1.0.0")
        self.assertTrue(dep["version"].startswith("@demo/tool@file:../tarballs/"))
        self.assertTrue(dep["version"].endswith(".tgz(react@18.3.1)"))
        origin = local["snapshots"][dep["version"]]
        self.assertIn(origin["dependencies"]["other"], local["snapshots"])
        self.assertEqual(set(origin["optionalDependencies"]), {"binary"})
        for pkg, ref in origin["optionalDependencies"].items():
            self.assertIn(pkg + "@" + ref, local["snapshots"])
        self.assertEqual(len(os.listdir("tarballs")), 3)
        self.assertEqual(app.run(self.inputs, False, get)["code"], "WORKSPACE")

    def test_peer_variants_and_multiple_versions_keep_distinct_edges(self):
        root = "@demo/tool@1.2.3"
        peer = "(react@17.0.0)"
        for key in ("react@17.0.0", "registry-auth-token@3.0.0"):
            self.lock["packages"][key] = package(key)
            self.lock["snapshots"][key] = {}
        self.lock["snapshots"][root + peer] = {
            "dependencies": {"react": "17.0.0", "registry-auth-token": "3.0.0"}
        }
        self.meta["dependencies"]["second"] = "npm:@demo/tool@1.2.3"
        self.lock["importers"]["."]["dependencies"]["second"] = dict(
            specifier="npm:@demo/tool@1.2.3", version=root + peer
        )
        result = app.run(encode(self.meta, self.lock), False, lambda key: [contents(key)])
        self.assertEqual(result["verified"], 5, result)
        local = yaml.safe_load(Path("assembly/pnpm-lock.yaml").read_text())
        first, second = (
            local["importers"]["."]["dependencies"][k]["version"] for k in ("alias", "second")
        )
        self.assertNotEqual(first, second)
        self.assertEqual(first.partition("(")[0], second.partition("(")[0])
        self.assertEqual(len(local["snapshots"]), len(self.lock["snapshots"]) - 3)
        self.assertEqual(len([k for k in local["packages"] if k.startswith("react@file:")]), 2)

    def test_only_incompatible_optional_edges_are_removed_from_local_projection(self):
        self.meta["optionalDependencies"] = {"intel": "1.0.0"}
        self.lock["importers"]["."]["optionalDependencies"] = {
            "intel": {"specifier": "1.0.0", "version": "1.0.0"}
        }
        self.lock["snapshots"]["react@18.3.1"]["dependencies"] = {"sub": "1.0.0"}
        result = app.run(encode(self.meta, self.lock), False, lambda key: [contents(key)])
        self.assertEqual(result["verified"], 4, result)
        self.assertEqual((result["skipped"], result["packages"]), (2, 6))
        local = yaml.safe_load(Path("assembly/pnpm-lock.yaml").read_text())
        manifest = json.loads(Path("assembly/package.json").read_text())
        self.assertEqual(local["importers"]["."]["optionalDependencies"], {})
        self.assertEqual(manifest["optionalDependencies"], {})
        self.assertEqual(len(local["packages"]), 4)
        self.assertTrue(any(k.startswith("sub@file:") for k in local["packages"]))
        self.assertFalse(any(k.startswith("intel@file:") for k in local["packages"]))

    def test_bad_digests_never_assemble(self):
        result = app.run(self.inputs, False, lambda key: [b"wrong"])
        self.assertEqual(result["code"], "DIGEST")
        self.assertEqual(os.listdir("tarballs"), [])
        self.assertFalse(Path("assembly").exists())

    def test_malformed_lock_never_calls_fetch(self):
        for bad in (
            lambda m, graph: m["scripts"].update(postinstall="echo BAD"),
            lambda m, graph: m.update(publishConfig={"registry": "secret"}),
            lambda m, graph: m["dependencies"].update(alias="link:../x"),
            lambda m, graph: graph.update(lockfileVersion="8.0"),
            lambda m, graph: graph["importers"].update(second={}),
            lambda m, graph: graph.update(patchedDependencies={}),
            lambda m, graph: graph["packages"]["linux@1.0.0"].update(resolution={}),
            lambda m, graph: graph["packages"]["react@18.3.1"]["resolution"].update(
                integrity="sha1-BAD"
            ),
            lambda m, graph: graph["packages"]["react@18.3.1"]["resolution"].update(
                tarball="https://bad"
            ),
            lambda m, graph: graph["packages"]["react@18.3.1"].update(cpu=["!arm64"]),
            lambda m, graph: graph["packages"].update({"../../evil@1.2.3": package("x")}),
            lambda m, graph: graph["snapshots"].pop("binary@1.0.0"),
            lambda m, graph: graph["settings"].update(_authToken="credentials"),
            lambda m, graph: graph["snapshots"]["react@18.3.1"].update(
                dependencies={"bad": "git+ssh://x"}
            ),
            lambda m, graph: graph["packages"]["react@18.3.1"].update(scripts={"install": "oops"}),
            lambda m, graph: graph["packages"]["react@18.3.1"].update(
                resolution={"directory": "../x"}
            ),
        ):
            m, lock = payload()
            bad(m, lock)
            get = MagicMock()
            result = app.run(encode(m, lock), False, get)
            self.assertFalse(result["ok"], result)
            get.assert_not_called()
            self.assertNotIn("bad", json.dumps(result))
            self.assertEqual(os.listdir("."), [])
        for suffix in ("settings: {}\n", "a: &x []\nb: *x\n", "a: !!python/object/foo {}\n"):
            result = app.run({**self.inputs, "lock": self.inputs["lock"] + suffix}, True)
            self.assertFalse(result["ok"])

    def test_redirects_and_auth_challenges_are_not_followed(self):
        for status, code in [
            (302, "REDIRECT"),
            (403, "NON_PUBLIC"),
            (404, "NOT_FOUND"),
            (429, "RATE_LIMIT"),
            (503, "TEMPORARY"),
        ]:
            with patch.object(app.http.client, "HTTPSConnection") as connection:
                client = connection.return_value
                client.getresponse.return_value.status = status
                with self.assertRaisesRegex(app.RefusalError, code):
                    list(app.registry_stream("@demo/pkg@1.2.3-beta.2"))
                self.assertEqual(connection.call_args.args, (app.HOST,))
                client.request.assert_called_once_with(
                    "GET",
                    "/@demo/pkg/-/pkg-1.2.3-beta.2.tgz",
                    headers={"Accept-Encoding": "identity"},
                )
                client.close.assert_called_once()

    def test_reuse_requires_complete_responses_and_discards_broken_connections(self):
        session = []
        with patch.object(app.http.client, "HTTPSConnection") as factory:
            client = factory.return_value
            response = client.getresponse.return_value
            response.status = 200
            response.length = 3
            response.will_close = False
            response.isclosed.return_value = True
            response.getheader.return_value = "identity"
            response.read.side_effect = [b"abc", b"", b"def", b"", b"g", b""]
            for n in range(2):
                self.assertEqual(len(list(app.registry_stream(f"example@1.0.{n}", session))), 1)
                self.assertEqual(session, [client])
            with self.assertRaisesRegex(app.RefusalError, "INCOMPLETE_READ"):
                list(app.registry_stream("example@1.0.3", session))
            factory.assert_called_once()
            self.assertTrue(factory.call_args.kwargs["context"].check_hostname)
            self.assertEqual(factory.call_args.kwargs["context"].verify_mode, app.ssl.CERT_REQUIRED)
            self.assertEqual(session, [])
            client.close.assert_called_once()

    def test_no_certificate_downgrade_on_transport_error(self):
        for problem, expected in (
            (app.ssl.SSLCertVerificationError(), "TLS_CERTIFICATE"),
            (app.ssl.SSLEOFError(), "TLS_EOF"),
            (app.ssl.SSLError(), "TLS"),
        ):
            with patch.object(app.http.client, "HTTPSConnection") as factory:
                factory.return_value.request.side_effect = problem
                with self.assertRaisesRegex(app.RefusalError, expected):
                    list(app.registry_stream("example@1.0.0", []))
                factory.return_value.close.assert_called_once()

    def test_transient_does_not_repeat_verified_fetches_or_reuse_partial_bytes(self):
        seen = {}

        def unreliable(key):
            seen[key] = seen.get(key, 0) + 1
            if key.startswith("react@") and seen[key] == 1:
                yield b"prefix"
                raise app.RefusalError("NETWORK")
            yield contents(key)

        result = app.run(self.inputs, False, unreliable)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["retried"], 1)
        self.assertEqual(sorted(seen.values()), [1, 1, 2])
        self.assertFalse(list(Path("tarballs").glob("*.part")))

    def test_retry_ceiling_and_nonretryable_failures(self):
        for reason in (
            "TLS",
            "TLS_CERTIFICATE",
            "DIGEST",
            "REDIRECT",
            "NON_PUBLIC",
            "RATE_LIMIT",
            "NETWORK",
            "TLS_EOF",
        ):
            with tempfile.TemporaryDirectory() as folder, contextlib.chdir(folder):
                calls = MagicMock(side_effect=app.RefusalError(reason))
                with self.assertRaisesRegex(app.RefusalError, reason):
                    app.download({"test@1.0.0": "b" * 128}, calls, {"bytes": 0, "verified": 0})
                self.assertEqual(calls.call_count, 4 if reason in ("NETWORK", "TLS_EOF") else 1)

    def test_large_graph_with_cycles(self):
        meta, lock = payload()
        group = lock["snapshots"]["react@18.3.1"]["dependencies"] = {}
        for n in range(1094):
            pkg = "pkg-" + str(n)
            tag = pkg + "@1.0.0"
            group[pkg] = "1.0.0"
            lock["packages"][tag] = package(tag)
            lock["snapshots"][tag] = {"dependencies": {"react": "18.3.1"}}
        reply = app.run(encode(meta, lock), False, lambda key: [contents(key)])
        self.assertEqual((reply["packages"], reply["verified"]), (1100, 1097), reply)


if __name__ == "__main__":
    unittest.main()
