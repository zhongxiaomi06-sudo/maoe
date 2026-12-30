"""Bind the two room sources to previously observed image and actor identities."""

import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet as h  # noqa: E402
import helmet_glb as glb  # noqa: E402
import helmet_glb_texture as embedded  # noqa: E402
import helmet_room as room  # noqa: E402

LIMIT = 9_100_000
_COUNTS = [1, 2, 2, 3, 2, 3, 1, 3, 3, 2, 2, 0, 1, 1]
_FIELDS = {"scene", "table", "sha256", "images", "imageProof", "actors",
           "modelOrigins", "poseProbe", "poseProof"}
_PIPE = """
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {projectTable} from './tools/helmet-room-table.mjs';
import {inspectRoom} from './tools/helmet-room-scene.mjs';
try {
 const {scene,table,origins,digests}=JSON.parse(readFileSync(0,'utf8'));
 const r=projectTable(table,origins,digests);
 const projection=createHash('sha256').update(JSON.stringify([r.names,r.keys,r.data])).digest('hex');
 const binding=inspectRoom(scene,r);
 process.stdout.write(JSON.stringify({projection,binding}));
} catch(e) {
 const code=/^ROOM_(TABLE|SCENE)_[A-Z_]{1,30}$/.test(e?.message)?e.message:'ROOM_LINK_SYNTAX';
 process.stdout.write(JSON.stringify({code}));
 process.exitCode=2;
}
"""


def _match(prior, actual, key):
    h.check(type(prior) is str and h.HEX.fullmatch(prior) and prior == actual, key)


def _inputs(req):
    h.check(type(req) is dict and set(req) == _FIELDS, "ROOM_LINK_INPUT")
    hashes = req["sha256"]
    h.check(type(hashes) is list and len(hashes) == 2, "ROOM_LINK_PINS")
    for name, pin, length in zip(("scene", "table"), hashes, (32126, 4441), strict=True):
        text = req[name]
        h.check(type(text) is str and len(text.encode()) == length and "\x00" not in text,
                "ROOM_LINK_LENGTH")
        _match(pin, h.sha(text.encode()), "ROOM_LINK_SOURCE")
    actor = req["actors"]
    h.check(type(actor) is dict and set(actor) == {"sha256", "models", "geometryProof", "motionProof"},
            "ROOM_LINK_ACTORS")
    origins = req["modelOrigins"]
    h.check(type(origins) is list and len(origins) == 2, "ROOM_LINK_ORIGINS")
    for v in origins:
        h.require_hash(v)


def _pose(report, sample, library):
    h.check(type(sample) is dict and set(sample) == {"bitmapsClosed", "blobsRevoked", "disposed",
            "requests", "workers", "closed", "modelsLoaded", "sceneLoaded", "models"},
            "ROOM_LINK_POSE")
    textures = h.sha(h.canonical(["scene-glb-texture", 1, report["surfaceProof"], embedded.receipt()]))
    expected = [dict(meshes=row["instances"], skinnedMeshes=row["skins"], joints=row["joints"],
                     tracks=row["channels"], clips=curve["animations"])
                for row, curve in zip(report["models"], report["motion"], strict=True)]
    fields = {k: sample[k] for k in ("models", "bitmapsClosed", "blobsRevoked", "disposed")}
    checked = room.render._checked(fields, expected, sum(map(len, report["images"])))
    h.check(h.canonical(checked) == h.canonical(sample) and all(
        m["visibleClips"] == m["movingClips"] == m["clips"] for m in checked["models"]),
        "ROOM_LINK_POSE")
    return h.sha(h.canonical(["scene-glb-pose", 1, textures, library, checked]))


def _project(source):
    engine = h.lab.node(h.lab.ROOT)
    h.check(Path(engine).is_absolute(), "ROOM_LINK_RUNTIME")
    result = subprocess.run(
        [engine, "--max-old-space-size=256", "--input-type=module", "-e", _PIPE],
        cwd=h.lab.ROOT, env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        input=h.canonical(source), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)
    h.check(0 < len(result.stdout) <= 1024, "ROOM_LINK_PIPE")
    out = json.loads(result.stdout, object_pairs_hook=h.unique)
    h.check(type(out) is dict, "ROOM_LINK_PIPE")
    if result.returncode:
        code = out.get("code")
        raise ValueError(code if type(code) is str and
                         re.fullmatch(r"ROOM_(?:TABLE|SCENE)_[A-Z_]{1,30}", code) else "ROOM_LINK_PIPE")
    h.check(set(out) == {"projection", "binding"}, "ROOM_LINK_PIPE")
    h.require_hash(out["projection"])
    expected = dict(imports=6, resources=_COUNTS, methods=15, exports=2, scopes=1, decoders=2)
    h.check(h.canonical(out["binding"]) == h.canonical(expected), "ROOM_LINK_COUNTS")
    return out


def verify(req):
    _inputs(req)
    image = req["images"]
    room.check_images(image)
    _, library = room.library.read_library()
    receipt = ["room-images", 1, image["origins"], image["sha256"], image["roles"], library, room._SAMPLE]
    _match(req["imageProof"], h.sha(h.canonical(receipt)), "ROOM_LINK_IMAGES")
    report = glb.verify(req["actors"])
    _match(req["poseProof"], _pose(report, req["poseProbe"], library), "ROOM_LINK_ACTORS")
    origins = image["origins"] + req["modelOrigins"]
    digests = image["sha256"] + req["actors"]["sha256"]
    h.check(len(set(origins + digests)) == 28, "ROOM_LINK_PINS")
    out = _project(dict(scene=req["scene"], table=req["table"], origins=origins, digests=digests))
    token = ["room-binding", 1, req["sha256"], origins, digests, req["imageProof"],
             req["poseProof"], library, out["projection"], out["binding"]]
    return dict(status="static", sources=2, images=12, models=2, excluded=2, libraryProof=library,
                imageProof=req["imageProof"], poseProof=req["poseProof"], **out,
                roomProof=h.sha(h.canonical(token)), executed=False, accepted=False,
                submitted=False, modelCalls=0)


def main():
    try:
        h.check(len(sys.argv) == 1, "ROOM_LINK_INPUT")
        raw = sys.stdin.buffer.read(LIMIT+1)
        h.check(len(raw) <= LIMIT, "ROOM_LINK_LIMIT")
        result = verify(json.loads(raw.decode(), object_pairs_hook=h.unique))
        print(h.canonical(result).decode())
        return 0
    except Exception as exc:
        code = h.reason(exc)
        print(json.dumps(dict(status="blocked", code=code, executed=False, accepted=False)))
        return 2


if __name__ == "__main__":
    sys.exit(main())
