"""Exercise only synthetic workers in fresh, sandboxed offline Chrome processes."""
import hashlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_probe as probe  # noqa: E402
from helmet_mesh_test import plan, receipt  # noqa: E402

SCRIPT = """let count=0;
self.onmessage=({data:q})=>{
  if(q.type==='edit'){count++;return;}
  const msg={type:'tile-result',id:q.id,rev:q.rev,data:null};
  if(!count){self.postMessage(msg);return;}
  const n=16+count*8;
  const a=new Float32Array(n*3),b=new Float32Array(n*3),c=new Float32Array(n*3);
  const idx=new Uint32Array(24+36*count);
  msg.data={a,b,c,idx,id:99};
  self.postMessage(msg,{transfer:[a.buffer,b.buffer,c.buffer,idx.buffer]});
  if(idx.buffer.byteLength!==0)throw new Error('should transfer');
};"""


def run(source, cfg=None):
    data = source.encode()
    return probe.observe(data, hashlib.sha256(data).hexdigest(), cfg or plan())


class Probe(unittest.TestCase):
    def test_non_empty_mesh_after_two_edits(self):
        self.assertEqual(run(SCRIPT), receipt())

    def test_reject_hash(self):
        with self.assertRaisesRegex(ValueError, "WORKER_HASH"):
            probe.observe(SCRIPT.encode(), "0" * 64, plan())

    def test_fails_closed(self):
        for source, code in (
            (SCRIPT.replace("id:q.id", "id:q.id+1"), "CORRELATION"),
            (SCRIPT.replace("id:q.id", "extra:1,id:q.id"), "CORRELATION"),
            (SCRIPT.replace("idx,id:99", "idx,id:count"), "CORRELATION"),
            (SCRIPT.replace("b,c,idx,id", "b,c:b,idx,id"), "BUFFER"),
            (SCRIPT.replace("msg.data=", "idx[0]=n;msg.data="), "GEOMETRY"),
            (SCRIPT.replace("msg.data=", "a[0]=NaN;msg.data="), "GEOMETRY"),
            (SCRIPT.replace("16+count*8", "16+count*4"), "MESH_RESULT"),
            (SCRIPT.replace("if(idx.buffer", "if(count===2)postMessage(null);if(idx.buffer"),
             "EXTRA_REPLY"),
        ):
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, code):
                run(source)

    def test_worker_cannot_load_dependencies(self):
        # Direct probe fixture to check the browser's own isolation. The
        # compiler will already block this API on the regular controller path.
        with self.assertRaisesRegex(ValueError, "WORKER_POLICY|WORKER_ERROR"):
            run("importScripts('/other.js');" + SCRIPT)


if __name__ == "__main__":
    unittest.main()
