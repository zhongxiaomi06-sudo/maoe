"""Offline integration with a pinned public library and synthetic, non-project inputs."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_thread as thread  # noqa: E402
from helmet_samples_test import plan  # noqa: E402

PUBLIC = os.environ.get("MAOE_PINNED_LIBRARY")
SOURCE = """import * as M from 'three/webgpu';
self.onmessage=e=>{
  const q=e.data,id=q.id;
  if(q.tag==='cmp'){
    const a=new M.Vector3(q.a.id,0,0),b=new M.Vector3(q.b.id,0,0);
    self.postMessage({tag:q.tag,id,ok:a.distanceTo(b)===0});return
  }
  if(!q.xyz[1]){self.postMessage({tag:'data',id,data:null});return}
  const matrices=new Float32Array(16),labels=new Uint8Array(1);
  new M.Matrix4().toArray(matrices);
  const rows=new Float32Array(8);
  const data={labels,matrices,rows,s0:undefined,s1:undefined,s2:undefined,
    five:undefined,three:undefined};
  self.postMessage({tag:'data',id,data},{transfer:[labels.buffer,matrices.buffer,rows.buffer]})
}
"""


class LibraryThread(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()
        base = self.root / "helmet" / "modules"
        self.modules = base / "math"
        self.library = base / "vendor"
        for p in (base.parent, base, self.modules, self.library, self.library / "build"):
            p.mkdir(mode=0o700)
        h.save(self.modules / "entry.ts", SOURCE.encode())
        self.spec = dict(source="math", sha256={"entry.ts": h.sha(SOURCE.encode())},
                         entry="entry.ts", expected="a" * 64, plan=plan(),
                         library=dict(source="vendor", sha256=thread._LIBRARY))
        self.bind = Mock(return_value={"patches": [], "binding": "d"*64})
        self.guard = Mock()

    def handoff(self, req, release="a"*40):
        return thread.handoff(self.root, "synthetic", release, req, self.bind, self.guard)

    def test_probe_type_and_library_directory_are_bound(self):
        thread.validate(self.spec)
        lib = self.spec["library"]
        for change in (dict(source="MATH"), dict(source="../elsewhere"), dict(sha256="0"*64),
                       dict(extra="no"), dict(source="math")):
            with self.assertRaises(ValueError):
                thread.validate(dict(self.spec, library=dict(lib, **change)))
        with self.assertRaises(ValueError):
            thread.validate({k: v for k, v in self.spec.items() if k != "library"})
        for p in ["package.json", "LICENSE", *("build/"+k for k in thread._BUILD)]:
            h.save(self.library / p, b"impostor")
        with self.assertRaisesRegex(ValueError, "LIBRARY_PIN"):
            thread.sources(self.root, self.spec)
        self.bind.assert_not_called()
        self.assertFalse((self.root / "helmet" / "computations").exists())

    @unittest.skipUnless(PUBLIC, "requires the five pinned public files")
    def test_live_isolated_worker_and_replay_guard(self):
        root = Path(PUBLIC)
        self.assertEqual(root, root.resolve())
        for p in ["package.json", "LICENSE", *("build/"+k for k in thread._BUILD)]:
            f = root / p
            self.assertTrue(f.resolve() == f and f.is_file() and f.stat().st_size < 8_000_000)
            h.save(self.library / p, f.read_bytes())
        files, lib = thread.sources(self.root, self.spec)
        request = dict(entry="entry.ts", files=files, library=lib, workerProof=True,
                       sha256=self.spec["sha256"])
        proc = subprocess.run(
            [h.lab.node(h.lab.ROOT), "--max-old-space-size=512", "tools/helmet-modules.mjs",
             "--worker-library-proof"], cwd=h.lab.ROOT, input=h.canonical(request),
            env={"HOME": "/dev/null", "PATH": "/opt/homebrew/bin:/usr/bin:/bin"},
            stdout=subprocess.PIPE, timeout=50,
        )
        proof = json.loads(proc.stdout)
        self.assertEqual(proc.returncode, 0, proof.get("code"))
        self.assertFalse(proof["executed"])
        self.assertEqual(proof["librarySha256"], thread._LIBRARY)
        self.spec["expected"] = proof["sha256"]
        req = {"worker": self.spec}
        preview = self.handoff(req)
        self.assertEqual(preview["scope"], "samples")
        self.assertFalse(preview["consumed"] or preview["executed"])
        seal = preview["seal"]
        confirmed = dict(req, confirm=seal)
        response = self.handoff(confirmed)
        self.assertEqual(response["status"], "observed", response.get("code"))
        self.assertFalse(response["accepted"] or response["submitted"] or response["modelCalls"])
        self.assertTrue(response["verified"] and response["current"])
        self.assertEqual(response["result"], dict(
            sent=4, replies=4, controls=[True, False], empty=1, instances=1, groups=1,
            slices=[None]*3, extras=[False, False], details=False, buffers=3, bytes=97))
        self.assertEqual(self.handoff({"audit": seal}), dict(response, readOnly=True))
        self.assertEqual(self.handoff({"audit": seal}, "b"*40)["status"], "historical")
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.handoff(confirmed)
        self.assertEqual(sum(a.args[0] for a in self.bind.call_args_list), 1)
        h.save(self.library / "unexpected", b"x")
        with self.assertRaisesRegex(ValueError, "LIBRARY_PIN"):
            self.handoff({"audit": seal})


if __name__ == "__main__":
    unittest.main()
