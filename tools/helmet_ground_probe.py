"""Offline geometry at the original spawn. Reuse only a previously observed terrain."""

import hashlib
from pathlib import Path

import helmet as h
import helmet_terrain_probe as start

_CODES = "INPUT MESH MATRIX INDEX HIT NORMAL POINT RUNTIME DRIFT API SNAPSHOT"
CODES = start.CODES | {"GROUND_"+key for key in _CODES.split()}
EXTRA = frozenset({"contact"})
_FIELDS = frozenset({"hit", "above", "upward", "consistent"})
_MEMBERS = ("Matrix3", "Raycaster")


def link(scripts):
    # Insert one capability handoff inside the vendor-only closure. Do not
    # expand the exports available to the original TypeScript modules.
    body = scripts["host"]
    anchor = b"return Object.freeze({Group:__maoeLinkTable[2].Group,"
    h.check(body.count(anchor) == 1 and b"__maoeGroundApi" not in body, "GROUND_API")
    members = ",".join(k + ":__maoeLinkTable[2]." + k for k in _MEMBERS)
    handoff = ("globalThis.__maoeGroundApi(Object.freeze({" + members + "}));\n").encode()
    bound = body.replace(anchor, handoff + anchor)
    h.check(bound.count(handoff) == 1 and bound.replace(handoff, b"") == body, "GROUND_API")
    return dict(scripts, host=bound)


def _inject(text, key, replacement):
    h.check(text.count(key) == 1, "GROUND_API")
    return text.replace(key, replacement)


def _observer():
    contact = Path(__file__).with_name("helmet-ground-contact.js").read_text(encoding="utf-8")
    body = start._observer().decode("utf-8")
    init = """
  let extra,contactSample
  pin(window,'__maoeGroundApi',value=>{
    ensure(!extra&&!started&&Object.isFrozen(value)&&
      Object.keys(value).every(k=>typeof value[k]==='function'),'GROUND_API')
    extra=value
  })
  const contact=(\n""" + contact + """\n)
"""
    marker = "  function report(c)"
    body = _inject(body, marker, init+marker)
    body = _inject(body, "function inspect(world,Class){", "function inspect(world,Class,arg){")
    body = _inject(body, "const sample=inspect(world,Class)", """
      ensure(extra&&[arg.x,arg.y,arg.z].every((v,i)=>Object.is(v,p[i])),'GROUND_DRIFT')
      const sample=inspect(world,Class,arg)
""")
    marker = "    return {visible,hidden,vertices,triangles}"
    body = _inject(body, marker, """
    try{contactSample=contact({...lib,...extra},group,arg)}
    catch(e){fail(e.message)}
""" + marker)
    body = _inject(body, "bytes:volume,...sample", "bytes:volume,...sample,contact:contactSample")
    return body.encode("utf-8")


def observer_digest():
    return hashlib.sha256(_observer()).hexdigest()


def validate(sample):
    h.check(type(sample) is dict and "contact" in sample, "GROUND_SNAPSHOT")
    c = sample["contact"]
    h.check(type(c) is dict and set(c) == _FIELDS and all(type(x) is bool for x in c.values())
            and c["hit"] == c["consistent"] and (c["hit"] or not any(c.values())), "GROUND_SNAPSHOT")
    start.validate({k: v for k, v in sample.items() if k != "contact"})
