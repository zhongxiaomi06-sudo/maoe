"""Synthetic protocol regressions. No browser, project input or network required."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_samples as samples


def plan():
    # Exercise independent tag, packet, reference and nested value namespaces.
    return {
        "kind": "tag", "request": "id", "refs": ["a", "b"], "index": "id",
        "maxExclusive": 8, "boolean": "ok", "cell": "xyz", "payload": "data",
        "response": "data", "base": ["labels", "matrices", "rows"],
        "slices": ["s0", "s1", "s2"], "sliceFields": ["id", "rows", "detail"],
        "extras": ["five", "three"], "messages": [
            {"tag": "cmp", "id": 1, "a": {"id": 0}, "b": {"id": 0}},
            {"tag": "cmp", "id": 2, "a": {"id": 0}, "b": {"id": 1}},
            {"tag": "query", "id": 3, "xyz": [0, 0, 0]},
            {"tag": "query", "id": 4, "xyz": [0, 1, 0]},
        ],
    }


def result():
    return {"sent": 4, "replies": 4, "controls": [True, False], "empty": 1,
            "instances": 2, "groups": 3, "slices": [1, None, 0], "details": True,
            "extras": [True, True], "buffers": 5, "bytes": 338}


class SamplesTest(unittest.TestCase):
    def reject(self, *args):
        with self.assertRaisesRegex(ValueError, "^WORKER_PROTOCOL$"):
            (samples.validate if len(args) == 1 else samples.validate_result)(*args)

    def test_exact_shapes_and_bounds(self):
        p = plan()
        samples.validate_result(p, result())
        p["maxExclusive"] = 65536
        p["messages"][0]["id"] = 0
        p["messages"][1]["b"]["id"] = 65535
        p["messages"][2]["xyz"] = [-1000000, 1000000, 0]
        p["messages"][3]["id"] = 2**53 - 1
        samples.validate(p)
        for key in p:
            with self.subTest(missing=key):
                self.reject({k: v for k, v in p.items() if k != key})

    def test_positive_reference_requires_a_negative_control(self):
        p = plan()
        both = p["messages"][0]
        both["a"]["id"] = both["b"]["id"] = 2
        self.reject(p)
        self.reject(p, result())
        p["messages"][1]["b"]["id"] = 2
        samples.validate_result(p, result())

    def test_invalid_fields(self):
        for k, v in [
            ("script", ""), ("kind", "constructor"), ("index", "__proto__"),
            ("cell", "tag"), ("payload", "ok"), ("boolean", "id"),
            ("response", "query"), ("response", "cmp"), ("response", ["data"]),
            ("refs", ["a", "a"]), ("refs", ["a", "id"]), ("slices", ["a", "b"]),
            ("sliceFields", ["id", "id", "detail"]), ("extras", ["s0", "three"]),
            ("base", ["five", "rows", "labels"]), ("extras", [True, "three"]),
            ("maxExclusive", 1), ("maxExclusive", True), ("maxExclusive", 65537),
            ("maxExclusive", 8.0), ("messages", plan()["messages"][1:]),
        ]:
            with self.subTest(key=k, value=v):
                self.reject({**plan(), k: v})
        self.reject(None)

    def test_wrong_messages(self):
        for pos, k, v in [
            (0, "id", -1), (0, "id", True), (0, "id", 1.0), (1, "id", 2**53),
            (2, "id", 4), (0, "tag", "other"), (2, "tag", "cmp"),
            (0, "b", {"id": 1}), (1, "b", {"id": 0}), (1, "b", {"id": 8}),
            (1, "b", {"id": -1}), (1, "b", {"id": True}), (1, "b", {"id": 1, "x": 0}),
            (1, "b", None), (0, "extra", 2), (2, "xyz", [0, 1, 0]),
            (3, "xyz", [1, 2, -1000001]), (3, "xyz", [1, 2]), (2, "xyz", [1, 2, True]),
            (2, "xyz", [0, 1.5, 2]), (2, "xyz", [0, float("inf"), 1]),
        ]:
            with self.subTest(pos=pos, key=k, value=v):
                p = plan()
                p["messages"][pos][k] = v
                self.reject(p)
        p = plan()
        for q in p["messages"][2:]:
            q["tag"] = "cmp"
        self.reject(p)

    def test_receipt_accounting(self):
        for k, v in [
            ("code", "OK"), ("sent", 5), ("replies", 3), ("controls", [1, 0]),
            ("controls", [False, True]), ("empty", True), ("details", 1),
            ("extras", [True, 0]), ("extras", [True]), ("buffers", 4),
            ("bytes", 338.0), ("bytes", 337), ("instances", -1), ("groups", True),
            ("slices", [1, False, 0]), ("slices", [1, None]), ("slices", [1, None, -1]),
        ]:
            with self.subTest(key=k, value=v):
                self.reject(plan(), {**result(), k: v})
        self.reject(plan(), {**result(), "slices": [None, 1, 0]})  # details without s0
        self.reject(plan(), {**result(), "instances": 500001, "bytes": 65 * 499999 + 338})
        self.reject(plan(), {**result(), "groups": 500001, "bytes": 32 * 499998 + 338})
        self.reject(plan(), {**result(), "slices": [100001, None, 0], "bytes": 11200000 + 338})
        self.reject(plan(), {**result(), "instances": 500000, "groups": 500000,
                             "slices": [100000, 100000, 100000], "buffers": 6, "bytes": 82100000})
        self.reject({**plan(), "messages": []}, result())


# The only executable input is the fixed trusted driver and this synthetic
# Worker double. structuredClone preserves typed-array backing-store aliases.
_HARNESS = r"""
const p=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
const F=n=>new Float32Array(n);
function payload() {
  return {labels:Uint8Array.of(255,0),matrices:F(32),rows:F(24),
          s0:{id:-1.5,rows:F(28),detail:[...Array(12).fill(0),1]},
          s1:undefined,s2:{id:1,rows:F(0)},five:[1,2,3,4,5],three:[-1,0,1]};
}
let mode;
class Worker {
  constructor(url) {
    if (url!=='/compute.js') throw Error();
    this.n=0;
  }
  terminate() { this.done=true; }
  postMessage(query) {
    const n=this.n++, q=structuredClone(query);
    const d=payload();
    const o=n<2 ? {tag:q.tag,id:q.id,ok:q.a.id===q.b.id} :
                  {tag:'data',id:q.id,data:n===2?null:d};
    if (mode==='correlation' && n===1) o.id=1;
    if (mode==='tag' && n===3) o.tag='query';
    if (mode==='control' && n===0) o.ok=1;
    if (mode==='negative' && n===1) o.ok=true;
    if (mode==='nonempty' && n===2) o.data=undefined;
    if (n===3) switch(mode) {
      case 'top': o.extra=0; break;
      case 'missing': delete d.s1; break;
      case 'nullable': d.s1=null; break;
      case 'type': d.labels=new Uint8ClampedArray(2); break;
      case 'alias': d.s1={id:3,rows:d.s0.rows}; break;
      case 'offset': d.rows=F(25).subarray(1); break;
      case 'partial': d.rows=F(25).subarray(0,24); break;
      case 'nan': d.rows[0]=NaN; break;
      case 'infinite': d.s0.rows[0]=Infinity; break;
      case 'shared': d.rows=new Float32Array(new SharedArrayBuffer(96)); break;
      case 'large': d.labels=new Uint8Array(500001); break;
      case 'n': d.matrices=F(16); break;
      case 'm': d.rows=F(7); break;
      case 'stride': d.s0.rows=F(27); break;
      case 'mark': d.s0.detail[12]=true; break;
      case 'short': d.s0.detail.pop(); break;
      case 'wrongSlice': d.s2.detail=undefined; break;
      case 'number': d.s0.id=Infinity; break;
      case 'hole': delete d.three[0]; break;
      case 'list': d.five=F(5); break;
      case 'extra': d.five[1]=Infinity; break;
      case 'minimal':
        d.labels=new Uint8Array(0); d.matrices=F(0); d.rows=F(0);
        d.s0=d.s2=d.five=d.three=undefined; break;
      case 'zeroN':
        d.labels=new Uint8Array(0); d.matrices=F(0); d.s0.detail=undefined; break;
      case 'zeroM':
        d.rows=F(0); d.s0.detail[12]=0; break;
    }
    queueMicrotask(()=>{
      if (this.done) return;
      this.onmessage({data:structuredClone(o),ports:[]});
      if (mode==='duplicate' && n===3) this.onmessage({data:o,ports:[]});
    });
  }
}
async function exercise(run) {
  const out={};
  for (mode of ['standard','minimal','zeroN','zeroM','correlation','tag','control','negative',
                'nonempty','duplicate','top','missing','nullable','type','alias','offset','partial',
                'nan','infinite','shared','large','n','m','stride','mark','short','wrongSlice',
                'number','hole','list','extra']) out[mode]=await run(p);
  process.stdout.write(JSON.stringify(out));
}
"""


class DriverTest(unittest.TestCase):
    def test_synthetic_worker(self):
        script = _HARNESS + "\nexercise(" + samples._DRIVER + ").catch(()=>process.exit(1));"
        with tempfile.TemporaryDirectory() as tmp:
            run = subprocess.run(
                [shutil.which("node") or "node", "-e", script],
                cwd=tmp, env={"HOME": tmp}, input=json.dumps(plan()), text=True,
                capture_output=True, timeout=15, check=True,
            )
        out = json.loads(run.stdout)
        for mode, expected in {
            "standard": result(),
            "minimal": {**result(), "instances": 0, "groups": 0, "slices": [None] * 3,
                        "details": False, "extras": [False, False], "buffers": 3, "bytes": 0},
            "zeroN": {**result(), "instances": 0, "bytes": 208, "details": False},
            "zeroM": {**result(), "groups": 0, "bytes": 242},
        }.items():
            with self.subTest(mode=mode):
                item = out.pop(mode)
                samples.validate_result(plan(), item)
                self.assertEqual(item, expected)
        for code, cases in {
            "CORRELATION": "correlation tag top",
            "WORKER_PROTOCOL": "control negative",
            "EMPTY_CONTROL": "nonempty",
            "EXTRA_REPLY": "duplicate",
            "PAYLOAD": "missing nullable mark short wrongSlice number hole list extra",
            "BUFFER": "type alias offset partial nan infinite shared large",
            "GEOMETRY": "n m stride",
        }.items():
            for mode in cases.split():
                with self.subTest(mode=mode):
                    self.assertEqual(out.pop(mode), {"code": code})
        self.assertEqual(out, {})


if __name__ == "__main__":
    unittest.main()
