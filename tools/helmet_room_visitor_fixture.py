"""T118 with its second GLB as the only possible garden pick."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_bloom_fixture as bloom  # noqa: E402


_PICK = """
      if(garden.visible){
        const candidates=[]
        visitor.traverseVisible(mesh=>{
          if(mesh.isMesh&&Object.hasOwn(mesh.userData,'badgeKey'))candidates.push(mesh)
        })
        const [hit]=picker.intersectObjects(candidates,false)
        return hit?{type:'hit',key:hit.object.userData.badgeKey}:null
      }
"""


def extend(source, *, conflict=False):
    # The second GLB's local origin projects to (.75*width, .5*height).
    position = "visitor.position.x=.5*camera.position.z*camera.aspect*Math.tan(camera.fov*Math.PI/360)"
    occupied = "visitor.traverse(o=>{if(o.isMesh)o.userData.badgeKey='occupied'})"
    clean = "o.userData.badgeKey==='occupied'" if conflict else "!Object.hasOwn(o.userData,'badgeKey')"
    ray = "const [hit]=picker.intersectObjects("
    edits = (
        ("visitor.position.x=1.4", position + (";" + occupied if conflict else "")),
        (ray, _PICK + "      " + ray),
        ("function approach(id){", "function approach(id){\n"
         "      if(id==='person')return {x:visitor.position.x+.45,z:.72}"),
        ("function highlight(key){", "function highlight(key){if(key==='person')return;"),
        ("function restore(key){", "function restore(key){if(key==='person')return;"),
        ("scene.clear()", "visitor.traverse(o=>{if(o.isMesh&&!(" + clean + "))throw Error('KEY')})\n"
         "      scene.clear()"),
    )
    for before, after in edits:
        if source.count(before) != 1:
            raise ValueError("ROOM_VISITOR_FIXTURE")
        source = source.replace(before, after)
    return source


def inputs(*, conflict=False):
    entries, paths, body = bloom.inputs()
    key = bloom.fixture.view._BASE + "scene.js"
    kind, mime, scene = entries[key]
    entries[key] = kind, mime, extend(scene.decode("ascii"), conflict=conflict).encode("ascii")
    return entries, paths, body
