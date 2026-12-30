"""Bind one private density query to the verified terrain and triangle observer."""

import hashlib
import json
import math
from pathlib import Path
import re

import helmet as h
import helmet_ground_probe as ground

_CODES = "SPEC INSTANCE FIELD METHOD RESULT DRIFT MESSAGES RUNTIME SNAPSHOT"
CODES = ground.CODES | {"DENSITY_" + key for key in _CODES.split()}
EXTRA = ground.EXTRA | {"density"}
_NAME = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]{0,63}", re.ASCII)
_RESERVED = frozenset("""
Math constructor prototype __proto__ eval Function arguments globalThis process require
module exports this window undefined Infinity NaN apply call bind then valueOf toString
hasOwnProperty __esModule default __defineGetter__ __defineSetter__ __lookupGetter__
__lookupSetter__ isPrototypeOf propertyIsEnumerable toLocaleString
""".split())


class Phase:
    CODES = CODES
    EXTRA = EXTRA

    def __init__(self, spec):
        h.check(type(spec) is dict and set(spec) == {"field", "method", "eye", "threshold", "limit"}
                and all(type(k) is str for k in spec), "DENSITY_SPEC")
        for key in ("field", "method"):
            name = spec[key]
            h.check(type(name) is str and _NAME.fullmatch(name) and name not in _RESERVED
                    and not name.startswith("__maoe"), "DENSITY_SPEC")
        for key in ("eye", "threshold", "limit"):
            n = spec[key]
            h.check((type(n) is int and abs(n) < 2**53) or
                    (type(n) is float and math.isfinite(n)), "DENSITY_SPEC")
        h.check(0 < spec["eye"] < spec["threshold"] < spec["limit"], "DENSITY_SPEC")
        self._literal = json.dumps(spec, sort_keys=True, separators=(",", ":"), allow_nan=False)

    def _observer(self):
        helper = Path(__file__).with_name("helmet-density-contact.js").read_text(encoding="utf-8")
        body = ground._observer().decode("utf-8")
        init = """
  const densitySpec=Object.freeze(""" + self._literal + """)
  const queryDensity=(\n""" + helper + """\n)
  let densityBusy=false
"""
        marker = "  function report(c)"
        body = ground._inject(body, marker, init + marker)
        marker = "      ensure(this===w&&!closed&&++entry.sent<=2048,"
        body = ground._inject(body, marker, "      ensure(!densityBusy,'DENSITY_MESSAGES')\n" + marker)
        marker = "const sample=inspect(world,Class,arg)"
        body = ground._inject(body, marker, marker + """
      let densitySample
      densityBusy=true
      try{densitySample=queryDensity(world,Class,arg,p,densitySpec,active)}
      catch(e){fail(e.message)}
      finally{densityBusy=false}
""")
        marker = "bytes:volume,...sample,contact:contactSample"
        body = ground._inject(body, marker, marker + ",density:densitySample")
        return body.encode("utf-8")

    def observer_digest(self):
        return hashlib.sha256(self._observer()).hexdigest()

    @staticmethod
    def validate(sample):
        h.check(type(sample) is dict and "density" in sample, "DENSITY_SNAPSHOT")
        d = sample["density"]
        h.check(type(d) is dict and set(d) == {"hit", "inside", "within"} and
                all(type(x) is bool for x in d.values()) and
                (not d["inside"] or d["within"]) and
                (not d["within"] or d["hit"]), "DENSITY_SNAPSHOT")
        ground.validate({k: v for k, v in sample.items() if k != "density"})
