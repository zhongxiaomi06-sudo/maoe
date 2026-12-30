"""Measure one edit on the same offline instance as the original support query."""

import hashlib
import json
from pathlib import Path

import helmet_density_probe as density

h, ground = density.h, density.ground
_CODES = "SPEC SUPPORT OWNER METHOD RADIUS RESULT DENSITY RAY DRIFT GEOMETRY WAIT REBUILD MESSAGES SNAPSHOT RUNTIME"
_METRICS = {"meshSent": "sent", "meshReceived": "received",
            "detailSent": "detailSent", "detailReceived": "detailReceived"}
_FLAGS = {"densityDeeper", "geometryDeeper", "replaced"}


class Phase:
    EXTRA = density.EXTRA | {"edit"}
    CODES = density.CODES | {"EDIT_"+name for name in _CODES.split()}

    def __init__(self, previous, spec):
        h.check(type(previous) is density.Phase and type(spec) is dict and
                set(spec) == {"edit", "wait"} and all(type(n) is str and density._NAME.fullmatch(n)
                and n not in density._RESERVED and not n.startswith("__maoe") for n in spec.values())
                and len(set(spec.values())) == 2, "EDIT_SPEC")
        self.prior = previous
        self._literal = h.canonical(spec).decode()

    def _observer(self):
        helper = Path(__file__).with_name("helmet-excavate.js").read_text(encoding="utf-8")
        body = self.prior._observer().decode("utf-8")
        # The earlier receipt, including contact and all worker counters, remains unmodified.
        # Keep the two measurements inside the observer, with no handles exported to the page.
        marker = "  function report(c)"
        body = ground._inject(body, marker, """
  const receipts=new Map()
  let contactHit=null
  const editWorld=(\n""" + helper + """\n)
""" + marker)
        marker = "      receive(e.data,mesh?++pack:0,0,{count:0,buffers:new Set()})"
        body = ground._inject(body, marker, marker+"\n      if(mesh)receipts.set(pack,{entry,sent:entry.sent,received:entry.received})")
        marker = "    return {hit:true,above:distance>0,upward:n.y>0,consistent:true}"
        body = ground._inject(body, marker, """
    contactHit={distance,geometry:object.geometry,stamp:packets.get(object.geometry.index.array)}
""" + marker)
        marker = "      finally{densityBusy=false}\n"
        body = ground._inject(body, marker, marker + """
      const originalContact=contactSample
      let edit
      try{
        ensure(densitySample.hit&&!densitySample.inside&&densitySample.within,'EDIT_SUPPORT')
        edit=await editWorld(world,Class,arg,p,Object.freeze(""" + self._literal + """),error,timeout)
      }catch{fail(fault||'EDIT_RUNTIME')}
      contactSample=originalContact
""")
        marker = "contact:contactSample,density:densitySample"
        body = ground._inject(body, marker, marker + ",edit")
        return body.encode("utf-8")

    def observer_digest(self):
        return hashlib.sha256(self._observer()).hexdigest()

    @staticmethod
    def validate(sample):
        h.check(type(sample) is dict and "edit" in sample, "EDIT_SNAPSHOT")
        density.Phase.validate({k: v for k, v in sample.items() if k != "edit"})
        e = sample["edit"]
        h.check(type(e) is dict and set(e) == set(_METRICS) | _FLAGS | {"calls"} and
                type(e["calls"]) is int and e["calls"] == 1 and all(e[k] is True for k in _FLAGS) and
                all(type(e[k]) is int and 0 <= e[k] <= sample[v] for k, v in _METRICS.items()) and
                e["meshSent"] > sample["pool"] and min(e["meshReceived"], e["detailSent"]) > 0 and
                sample["sent"]-sample["received"] >= sample["pool"] and
                sample["detailSent"] > sample["detailReceived"] and
                sample["visible"] <= sample["received"]-e["meshReceived"] <= sample["sent"]-e["meshSent"] and
                sample["detailReceived"]-e["detailReceived"] <= sample["detailSent"]-e["detailSent"] and
                sample["density"] == dict(hit=True, inside=False, within=True) and
                all(sample["contact"].values()), "EDIT_SNAPSHOT")
