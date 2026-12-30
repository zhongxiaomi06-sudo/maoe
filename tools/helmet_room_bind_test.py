"""Synthetic TS to real Node link. Only the GLB and package readers are replaced."""

import copy
import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_bind as link  # noqa: E402
from helmet_room_images_test import _request as pictures  # noqa: E402

_NAMES = ["tiles", "panels", "meshes"]
_KEYS = [["k"+str(i) for i in reversed(range(n))] for n in (10, 2, 2)]
_COUNTS = [1, 2, 2, 3, 2, 3, 1, 3, 3, 2, 2, 0, 1, 1]
_BINDING = dict(imports=6, resources=_COUNTS, methods=15, exports=2, scopes=1, decoders=2)
_URLS = [f"https://synthetic.invalid/room/{i}/same?图" for i in range(16)]


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def token(value, *, sorted_keys=True):
    return sha(json.dumps(value, sort_keys=sorted_keys, separators=(",", ":")))


_LIBRARY = sha("synthetic-library")
_REPORT = dict(surfaceProof=sha("synthetic-surfaces"), images=[[1, 2, 3], []],
               models=[dict(instances=1, skins=1, joints=41, channels=246),
                       dict(instances=17, skins=0, joints=0, channels=9)],
               motion=[dict(animations=3), dict(animations=1)])
_IMAGE_SAMPLE = dict(textures=10, foregrounds=2, textureDisposals=10, bitmapsClosed=2,
                     glDraws=10, requests=15, closed=True, workers=0, sceneLoaded=False)


def _image_proof(images):
    return token(["room-images", 1, images["origins"], images["sha256"], images["roles"],
                  _LIBRARY, _IMAGE_SAMPLE])


def _pose_proof(pose):
    sample = dict(decoded=3, drawn=3, bitmapsClosed=3, requests=4, workers=0,
                  closed=True, sceneLoaded=False)
    prior = token(["scene-glb-texture", 1, _REPORT["surfaceProof"], sample])
    return token(["scene-glb-pose", 1, prior, _LIBRARY, pose])


def _source(text, size):
    text = text.rstrip()+"\n"
    assert len(text.encode()) <= size
    return text + " "*(size-len(text.encode()))


def _table():
    def fields(row, offset):
        return ",".join(f'{key}:"{_URLS[offset+i]}"' for i, key in enumerate(_KEYS[row]))

    return _source(f"""
export const tiles={{{fields(0, 0)}}} as const
export const panels={{{fields(1, 10)}}} as const
export const omitted={{art:"{_URLS[12]}"}} as const
export const meshes={{{fields(2, 13)}}} as const
export const excluded={{id:"four",art:"{_URLS[15]}"}} as const
export const inventory=[
  {{name:"A",id:"a",files:Object.values(tiles)}},
  {{name:"B",id:"b",files:Object.values(panels)}},
  {{name:"C",id:"c",files:Object.values(meshes)}}
] as const
""", 4441)


def _scene():
    names = [f"{name}.{k}" for name, row in zip(_NAMES, _KEYS, strict=True) for k in row]
    reads = ",".join(name for name, n in zip(names, _COUNTS, strict=True) for _ in range(n))
    return _source("""
import {type View, openScope, type Root} from '@example/runtime'
import {tiles, panels, meshes} from '../artgroup/garden-picks/colour'
import {ready, decode} from './decode'
interface A {} interface B {} interface C {} interface D {} export interface E {}
type Info=string
type Size=number
type Callback=(arg:View)=>void
export const state:A={first:0,next:1,last:2}
const defaults:B={q:0,w:1,e:2,r:3,t:4}
function common(){return ready()}
export function create(canvas:View,api:Root){
  const left=0,top=0,width=2,height=3
  const base=openScope(canvas,{api,rect:{left,top,width,height}})
  const row=[READS]
  const buffer=decode()
  const label={tiles:0,ready:1,decode:2}
  const z=label.tiles+label.decode
  throw Error("PRIVATE_不会执行")
  return {base,row,buffer,label,z,canvas,api,common,
    w:()=>0,x:()=>1,y:()=>2,v:()=>3,p:common,q:common,t:()=>4}
}
""".replace("READS", reads), 32126)


def _request():
    images, _ = pictures()
    images["origins"] = list(map(sha, _URLS[:12]))
    actors = dict(sha256=[sha("first"), sha("second")], models=["first", "second"],
                  geometryProof=sha("geometry"), motionProof=sha("motion"))
    models = [
        dict(meshes=1, skinnedMeshes=1, joints=41, tracks=246, clips=3, samples=12,
             movingClips=3, visibleClips=3, minPixels=500, maxPixels=800),
        dict(meshes=17, skinnedMeshes=0, joints=0, tracks=9, clips=1, samples=4,
             movingClips=1, visibleClips=1, minPixels=300, maxPixels=400),
    ]
    pose = dict(bitmapsClosed=3, blobsRevoked=3, disposed=True, requests=7, workers=0,
                closed=True, modelsLoaded=2, sceneLoaded=False, models=models)
    scene, table = _scene(), _table()
    return dict(scene=scene, table=table, sha256=[sha(scene), sha(table)], images=images,
                imageProof=_image_proof(images), actors=actors, poseProbe=pose,
                poseProof=_pose_proof(pose), modelOrigins=list(map(sha, _URLS[13:15])))


class RoomBindTest(unittest.TestCase):
    def setUp(self):
        self.req = _request()
        self.lib = self.enterContext(patch.object(link.room.library, "read_library",
                                                 return_value=({}, _LIBRARY)))
        self.models = self.enterContext(patch.object(link.glb, "verify", return_value=_REPORT))
        self.enterContext(patch.object(link.room.render, "_run", side_effect=AssertionError))

    def reject(self, req, code):
        with self.assertRaisesRegex(ValueError, "^"+code+"$"):
            link.verify(req)

    def test_complete_link_and_independent_receipt(self):
        req = self.req
        self.assertTrue(Path(link.h.lab.node(link.h.lab.ROOT)).is_absolute())
        before = copy.deepcopy(req)
        result = link.verify(req)
        self.lib.assert_called_once_with()
        self.models.assert_called_once_with(before["actors"])
        self.assertEqual(req, before)
        origins = list(map(sha, _URLS[:12]+_URLS[13:15]))
        digests = req["images"]["sha256"] + req["actors"]["sha256"]
        paths = ["./r/"+d+ext for d, ext in zip(
            digests, [".webp"]*11+[".png", ".glb", ".glb"], strict=True)]
        data = [dict(zip(keys, row, strict=True)) for keys, row in zip(
            _KEYS, [paths[:10], paths[10:12], paths[12:]], strict=True)]
        # Preserve JS declaration order, which differs from lexicographic key order.
        projection = token([_NAMES, _KEYS, data], sorted_keys=False)
        proof = token(["room-binding", 1, req["sha256"], origins, digests, req["imageProof"],
                       req["poseProof"], _LIBRARY, projection, _BINDING])
        self.assertEqual(result, dict(
            status="static", sources=2, images=12, models=2, excluded=2, libraryProof=_LIBRARY,
            imageProof=req["imageProof"], poseProof=req["poseProof"], projection=projection,
            binding=_BINDING, roomProof=proof, executed=False, accepted=False, submitted=False,
            modelCalls=0))

    def test_inputs_rejected_before_readers(self):
        r = self.req
        for changed, code in (
                (dict(extra="PRIVATE"), "INPUT"),
                (dict(sha256=r["sha256"][:1]), "PINS"),
                (dict(sha256=r["sha256"][::-1]), "SOURCE"),
                (dict(scene=" " + r["scene"]), "LENGTH"),
                (dict(table=r["table"][:-1]+"\0"), "LENGTH"),
                (dict(actors=dict(r["actors"], extra=True)), "ACTORS"),
                (dict(modelOrigins=r["modelOrigins"][:1]), "ORIGINS")):
            with self.subTest(code=code):
                self.reject(dict(r, **changed), "ROOM_LINK_"+code)
        self.lib.assert_not_called()
        self.models.assert_not_called()

    def test_rehashed_wrong_image_roles(self):
        images = copy.deepcopy(self.req["images"])
        images["roles"][9:11] = ["foreground", "texture"]
        self.reject(dict(self.req, images=images, imageProof=_image_proof(images)),
                    "ROOM_IMAGE_ROLES")
        self.lib.assert_not_called()
        self.models.assert_not_called()

    def test_bound_evidence(self):
        self.reject(dict(self.req, imageProof=sha("stale")), "ROOM_LINK_IMAGES")
        self.models.assert_not_called()
        self.reject(dict(self.req, poseProof=sha("stale")), "ROOM_LINK_ACTORS")
        self.models.return_value = dict(_REPORT, surfaceProof=sha("other"))
        self.reject(self.req, "ROOM_LINK_ACTORS")
        self.lib.return_value = ({}, sha("other-library"))
        self.reject(self.req, "ROOM_LINK_IMAGES")

    def test_rehashed_pose_envelope(self):
        for changed in (dict(closed=False), dict(sceneLoaded=True), dict(workers=False),
                        dict(requests=8), dict(modelsLoaded=1), dict(extra=True),
                        dict(disposed=False), dict(bitmapsClosed=2), dict(blobsRevoked=2)):
            key = next(iter(changed))
            with self.subTest(field=key):
                pose = dict(self.req["poseProbe"], **changed)
                code = ("GLB_POSE_RESULT" if key in {"disposed", "bitmapsClosed", "blobsRevoked"}
                        else "ROOM_LINK_POSE")
                self.reject(dict(self.req, poseProbe=pose, poseProof=_pose_proof(pose)), code)

    def test_rehashed_pose_per_model(self):
        for key, value in (("visibleClips", 2), ("movingClips", 2), ("joints", 40),
                           ("samples", 11), ("minPixels", 0), ("tracks", 245)):
            with self.subTest(field=key):
                pose = copy.deepcopy(self.req["poseProbe"])
                pose["models"][0][key] = value
                code = ("ROOM_LINK_POSE" if key in {"visibleClips", "movingClips"}
                        else "GLB_POSE_RESULT")
                self.reject(dict(self.req, poseProbe=pose, poseProof=_pose_proof(pose)), code)

    def test_order_and_overlap(self):
        first, second = self.req["modelOrigins"]
        for pin in (first, self.req["images"]["origins"][2], self.req["images"]["sha256"][5]):
            self.reject(dict(self.req, modelOrigins=[first, pin]), "ROOM_LINK_PINS")
        self.reject(dict(self.req, modelOrigins=[second, first]), "ROOM_TABLE_ORIGIN")
        r = self.req["images"]
        swapped = dict(r, origins=r["origins"][::-1])
        self.reject(dict(self.req, images=swapped, imageProof=_image_proof(swapped)),
                    "ROOM_TABLE_ORIGIN")

    def test_rehashed_source_constraints_in_node(self):
        for which, old, new, code in (
                ("table", _URLS[13], _URLS[12], "ROOM_TABLE_ORIGIN"),
                ("table", _URLS[15], _URLS[12], "ROOM_TABLE_DUPLICATE"),
                ("table", "values(meshes)", "values(omitted)", "ROOM_TABLE_SUMMARY"),
                ("scene", "tiles.k9,", "", "ROOM_SCENE_COUNTS"),
                ("scene", "../artgroup/garden-picks/colour", "../grp/table", "ROOM_SCENE_IMPORT"),
                ("scene", "../artgroup/garden-picks/colour", "./table", "ROOM_SCENE_IMPORT"),
                ("scene", "panels.k1", "panels.unknown", "ROOM_SCENE_KEY"),
                ("scene", "rect:{left,", "rect:{left:0,", "ROOM_SCENE_ARGUMENTS")):
            with self.subTest(code=code):
                req = copy.deepcopy(self.req)
                index = 0 if which == "scene" else 1
                self.assertIn(old, req[which])
                req[which] = _source(req[which].replace(old, new, 1), (32126, 4441)[index])
                req["sha256"][index] = sha(req[which])
                self.reject(req, code)

    def test_worker_boundary(self):
        with patch.object(link.h.lab, "node", return_value="node"):
            self.reject(self.req, "ROOM_LINK_RUNTIME")
        bad_binding = dict(_BINDING, scopes=True)
        for rc, result, code in (
                (0, dict(projection=sha("x"), binding=bad_binding), "ROOM_LINK_COUNTS"),
                (0, dict(projection=sha("x"), binding=_BINDING, extra=True), "ROOM_LINK_PIPE"),
                (2, dict(code="PRIVATE"), "ROOM_LINK_PIPE"),
                (2, dict(code="ROOM_TABLE_PRIVATE: detail"), "ROOM_LINK_PIPE")):
            with self.subTest(code=code):
                process = subprocess.CompletedProcess([], rc, stdout=json.dumps(result).encode())
                with patch.object(link.subprocess, "run", return_value=process):
                    self.reject(self.req, code)

    def test_duplicate_keys_do_not_escape_cli(self):
        result = subprocess.run([sys.executable, "-IB", link.__file__], timeout=20,
                                input=b'{"scene":"PRIVATE","scene":"PRIVATE2"}',
                                capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(json.loads(result.stdout),
                         dict(status="blocked", code="INPUT", executed=False, accepted=False))

if __name__ == "__main__":
    unittest.main()
