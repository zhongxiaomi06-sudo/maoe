"""Recheck the prior room receipt and bind only its three-dimensional API usage."""

import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_bind as bind  # noqa: E402

h = bind.h
_LIMIT = bind.LIMIT + 128
_FIELDS = bind._FIELDS | {"roomProof"}
_SCOPE = dict(accesses=71, constructors=23, constants=1, host=2, returned=1)
_PLATFORM = Path(__file__).with_name("helmet-room-platform.js")
_PIPE = """
import {readFileSync} from 'node:fs';
import {inspectScope} from './tools/helmet-room-scope.mjs';
try {
 const counts=inspectScope(readFileSync(0,'utf8'));
 process.stdout.write(JSON.stringify(counts));
} catch(e) {
 const code=/^ROOM_SCOPE_[A-Z_]{1,26}$/.test(e?.message)?e.message:'ROOM_SCOPE_SYNTAX';
 process.stdout.write(JSON.stringify({code}));
 process.exitCode=2;
}
"""


def inspect(source):
    engine = h.lab.node(h.lab.ROOT)
    h.check(Path(engine).is_absolute(), "ROOM_SCOPE_RUNTIME")
    result = subprocess.run(
        [engine, "--max-old-space-size=256", "--input-type=module", "-e", _PIPE],
        cwd=h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        input=source.encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)
    h.check(0 < len(result.stdout) <= 256, "ROOM_SCOPE_PIPE")
    obj = json.loads(result.stdout, object_pairs_hook=h.unique)
    h.check(type(obj) is dict, "ROOM_SCOPE_PIPE")
    if result.returncode:
        code = obj.get("code")
        raise ValueError(code if type(code) is str and
                         re.fullmatch(r"ROOM_SCOPE_[A-Z_]{1,26}", code) else "ROOM_SCOPE_PIPE")
    h.check(h.canonical(obj) == h.canonical(_SCOPE), "ROOM_SCOPE_COUNTS")
    return obj


def verify(req):
    h.check(type(req) is dict and set(req) == _FIELDS, "ROOM_SCOPE_INPUT")
    h.require_hash(req["roomProof"])
    old = bind.verify({k: req[k] for k in bind._FIELDS})
    bind._match(req["roomProof"], old["roomProof"], "ROOM_SCOPE_HISTORY")
    counts = inspect(req["scene"])
    # The JS factory is committed to the same trusted release. Bind the exact
    # bytes without invoking it, the scene, or the project's original decoder.
    h.check(_PLATFORM.resolve() == _PLATFORM and _PLATFORM.stat().st_nlink == 1,
            "ROOM_SCOPE_PLATFORM")
    platform = _PLATFORM.read_bytes()
    h.check(0 < len(platform) <= 16384, "ROOM_SCOPE_PLATFORM")
    token = ["room-scope", 1, old["roomProof"], old["libraryProof"], h.sha(platform), counts]
    return dict(status="static", roomProof=old["roomProof"], libraryProof=old["libraryProof"],
                platform=token[4], counts=counts, scopeProof=h.sha(h.canonical(token)),
                executed=False, accepted=False, submitted=False, modelCalls=0)


def main():
    try:
        h.check(len(sys.argv) == 1, "ROOM_SCOPE_INPUT")
        raw = sys.stdin.buffer.read(_LIMIT + 1)
        h.check(len(raw) <= _LIMIT, "ROOM_SCOPE_LIMIT")
        result = verify(json.loads(raw.decode(), object_pairs_hook=h.unique))
        print(h.canonical(result).decode())
        return 0
    except Exception as exc:
        print(json.dumps(dict(status="blocked", code=h.reason(exc), executed=False, accepted=False)))
        return 2


if __name__ == "__main__":
    sys.exit(main())
