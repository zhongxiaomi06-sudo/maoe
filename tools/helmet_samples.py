"""Data-only checks for four ordered observations of a single isolated worker."""

import re

_PLAN = {"kind", "request", "refs", "index", "maxExclusive", "boolean", "cell", "payload",
         "response", "base", "slices", "sliceFields", "extras", "messages"}
_RESULT = {"sent", "replies", "controls", "empty", "instances", "groups", "slices",
           "details", "extras", "buffers", "bytes"}
_NAME = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]{0,47}")
_TAG = re.compile(r"[A-Za-z_$][A-Za-z0-9_$-]{0,47}")
_RESERVED = frozenset("""
    __proto__ constructor prototype __definegetter__ __definesetter__
    __lookupgetter__ __lookupsetter__ hasownproperty isprototypeof propertyisenumerable
    tolocalestring tostring valueof tojson then
    arguments eval await break case catch class const continue debugger default delete do
    else enum export extends false finally for function if implements import in instanceof
    interface let new null package private protected public return static super switch this
    throw true try typeof var void while with yield
""".split())


def _require(ok):
    if not ok:
        raise ValueError("WORKER_PROTOCOL")


def _name(s, pattern=_NAME):
    return type(s) is str and pattern.fullmatch(s) is not None and s.lower() not in _RESERVED


def _int(n, hi, lo=0):
    return type(n) is int and lo <= n <= hi


def _list(items, size):
    return type(items) is list and len(items) == size


def _record(item, keys):
    return type(item) is dict and item.keys() == keys and all(type(k) is str for k in item)


def validate(plan):
    """Validate private field names per record and four fixed, bounded query shapes."""
    _require(_record(plan, _PLAN) and _int(plan["maxExclusive"], 65536, 2))
    for key, size in (("refs", 2), ("base", 3), ("slices", 3), ("sliceFields", 3), ("extras", 2)):
        names = plan[key]
        _require(_list(names, size) and all(map(_name, names)) and len(set(names)) == size)
    names = ("kind", "request", "index", "boolean", "cell", "payload")
    _require(all(_name(plan[k]) for k in names))
    kind, request, index, cell = (plan[k] for k in ("kind", "request", "index", "cell"))
    left, right = plan["refs"]
    # Tags, nested keys and outer keys may share spellings.
    _require(len({kind, request, left, right}) == 4 and len({kind, request, cell}) == 3)
    _require(len({kind, request, plan["boolean"], plan["payload"]}) == 4)
    _require(len({*plan["base"], *plan["slices"], *plan["extras"]}) == 8)

    messages = plan["messages"]
    _require(_list(messages, 4) and _name(plan["response"], _TAG))
    for pos, q in enumerate(messages):
        keys = {kind, request, left, right} if pos < 2 else {kind, request, cell}
        _require(_record(q, keys) and _name(q[kind], _TAG) and _int(q[request], 2**53 - 1))
        if pos < 2:
            for side in (left, right):
                _require(_record(q[side], {index})
                         and _int(q[side][index], plan["maxExclusive"] - 1))
            _require((q[left][index] == q[right][index]) == (pos == 0))
        else:
            _require(_list(q[cell], 3) and all(_int(n, 1_000_000, -1_000_000) for n in q[cell]))
    yes, no, empty, full = messages
    # An unresolved reference may short-circuit to true. The negative control
    # must exercise the very same preset to distinguish that from an overlap.
    _require(yes[left][index] in {no[left][index], no[right][index]})
    _require(len({q[request] for q in messages}) == 4)
    _require(yes[kind] == no[kind] and empty[kind] == full[kind] and empty[cell] != full[cell])
    _require(len({yes[kind], empty[kind], plan["response"]}) == 3)


def validate_result(plan, result):
    """Recompute byte and buffer counts without exporting private keys, IDs or sample values."""
    validate(plan)
    _require(_record(result, _RESULT))
    r = result
    _require(_int(r["sent"], 4, 4) and _int(r["replies"], 4, 4) and _int(r["empty"], 1, 1))
    _require(_list(r["controls"], 2) and r["controls"][0] is True and r["controls"][1] is False)
    _require(_int(r["instances"], 500_000) and _int(r["groups"], 500_000))
    sizes = r["slices"]
    _require(_list(sizes, 3) and all(n is None or _int(n, 100_000) for n in sizes))
    _require(type(r["details"]) is bool and (not r["details"] or sizes[0] is not None))
    _require(_list(r["extras"], 2) and all(type(flag) is bool for flag in r["extras"]))
    present = [n for n in sizes if n is not None]
    _require(_int(r["buffers"], 6, 3) and r["buffers"] == 3 + len(present))
    total = 65 * r["instances"] + 32 * r["groups"] + 112 * sum(present)
    _require(_int(r["bytes"], 64_000_000) and r["bytes"] == total)


# Run in the trusted blank page of helmet_probe. No payload text or identifiers
# leave the page. A receiver cannot prove transfer vs cloning at the sender.
_DRIVER = r"""p => new Promise(resolve => {
  const w = new Worker('/compute.js');
  let finished=false, sent=0, replies=0, quiet;
  const controls=[];
  const timer=setTimeout(()=>fail("WORKER_TIMEOUT"),20000);
  function finish(answer) {
    if (finished) return;
    finished=true;
    clearTimeout(timer);
    clearTimeout(quiet);
    w.terminate();
    resolve(answer);
  }
  const fail=code=>finish({code});
  w.onerror=e=>{ e.preventDefault(); fail("WORKER_ERROR"); };
  w.onmessageerror=()=>fail("WORKER_CLONE");
  const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
  const exact=(o,keys)=>o!==null && typeof o==="object" &&
    Object.getPrototypeOf(o)===Object.prototype &&
    Object.keys(o).length===keys.length && keys.every(k=>own(o,k));
  const send=()=>w.postMessage(p.messages[sent++]);
  function measure(data) {
    if (!exact(data,[...p.base,...p.slices,...p.extras])) return {code:"PAYLOAD"};
    const buffers=new Set(), lists=new Set();
    let bytes=0;
    function whole(a,T,max) {
      if (!(a instanceof T) || !(a.buffer instanceof ArrayBuffer) || a.buffer.resizable ||
          a.byteOffset!==0 || a.byteLength!==a.buffer.byteLength || a.length>max ||
          buffers.has(a.buffer) || bytes+a.byteLength>64000000) return false;
      buffers.add(a.buffer);
      bytes+=a.byteLength;
      return T===Uint8Array || a.every(Number.isFinite);
    }
    function vector(a,n) {
      if (!Array.isArray(a) || a.length!==n || lists.has(a) || Object.keys(a).length!==n)
        return false;
      lists.add(a);
      for (let i=0;i<n;i++) if (!own(a,i) || !Number.isFinite(a[i])) return false;
      return true;
    }
    const [labels,mats,rows]=p.base.map(k=>data[k]);
    if (!whole(labels,Uint8Array,500000) || !whole(mats,Float32Array,8000000) ||
        !whole(rows,Float32Array,4000000)) return {code:"BUFFER"};
    if (mats.length!==16*labels.length || rows.length%8!==0) return {code:"GEOMETRY"};
    const [scalar,values,detail]=p.sliceFields;
    const slices=[];
    let details=false;
    for (let i=0;i<3;i++) {
      const part=data[p.slices[i]];
      if (part===undefined) { slices.push(null); continue; }
      if (!exact(part,i===0 ? [scalar,values,detail] : [scalar,values]) ||
          !Number.isFinite(part[scalar])) return {code:"PAYLOAD"};
      const a=part[values];
      if (!whole(a,Float32Array,2800000)) return {code:"BUFFER"};
      if (a.length%28!==0) return {code:"GEOMETRY"};
      slices.push(a.length/28);
      if (i===0 && part[detail]!==undefined) {
        const d=part[detail];
        if (!vector(d,13) || (d[12]!==0 && d[12]!==1)) return {code:"PAYLOAD"};
        details=true;
      }
    }
    const extras=[];
    for (let i=0;i<2;i++) {
      const a=data[p.extras[i]];
      if (a!==undefined && !vector(a,i===0?5:3)) return {code:"PAYLOAD"};
      extras.push(a!==undefined);
    }
    return {instances:labels.length, groups:rows.length/8, slices, details, extras,
            buffers:buffers.size, bytes};
  }
  w.onmessage=({data:o,ports})=>{
    try {
      if (replies>=4 || replies>=sent) return fail("EXTRA_REPLY");
      if (ports && ports.length) return fail("WORKER_PROTOCOL");
      const q=p.messages[replies], test=replies<2;
      const key=test ? p.boolean : p.payload;
      if (!exact(o,[p.kind,p.request,key]) || o[p.request]!==q[p.request] ||
          o[p.kind]!== (test?q[p.kind]:p.response)) return fail("CORRELATION");
      let counts;
      if (test) {
        if (o[key]!== (replies===0)) return fail("WORKER_PROTOCOL");
        controls.push(o[key]);
      } else if (replies===2) {
        if (o[key]!==null) return fail("EMPTY_CONTROL");
      } else {
        counts=measure(o[key]);
        if (counts.code) return fail(counts.code);
      }
      replies++;
      if (replies<4) send();
      else quiet=setTimeout(()=>finish({sent,replies,controls,empty:1,...counts}),250);
    } catch { fail("WORKER_PROTOCOL"); }
  };
  send();
})"""
