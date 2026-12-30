"""Add a single ray target to the garden of the synthetic T118 scene."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_bloom_fixture as bloom  # noqa: E402


_PERSON = """
    const person=new scope.Mesh(new scope.SphereGeometry(.34,20,16),
        new scope.MeshStandardMaterial({color:0x2355ec}))
    // At z=0, NDC (.5,0) projects to (.75*width,.5*height) in both views.
    person.position.x=.5*camera.position.z*camera.aspect*Math.tan(camera.fov*Math.PI/360)
    person.userData.badgeKey='person'
    garden.add(person)
"""


def extend(source, *, wrong=False):
    # Keep the original ray, the indoor candidates, and the animation intact.
    # The negative control swaps only the key returned after a real person hit.
    indoor = "[...spheres,gate].filter(o=>o.visible)"
    edits = [
        ("scene.add(garden)", "scene.add(garden)" + _PERSON),
        (indoor, "garden.visible?[person]:" + indoor),
        ("function selected(key){", "function selected(key){if(key==='person')return person;"),
        ("function approach(id){", "function approach(id){\n"
         "      if(id==='person')return {x:person.position.x+.45,z:.72}"),
    ]
    if wrong:
        edits.append(("key:hit.object.userData.badgeKey",
                      "key:hit.object===person?'gate':hit.object.userData.badgeKey"))
    for anchor, replacement in edits:
        if source.count(anchor) != 1:
            raise ValueError("ROOM_MEET_FIXTURE")
        source = source.replace(anchor, replacement)
    return source


def inputs(*, wrong=False):
    entries, paths, body = bloom.inputs()
    key = bloom.fixture.view._BASE + "scene.js"
    kind, mime, scene = entries[key]
    entries[key] = kind, mime, extend(scene.decode("ascii"), wrong=wrong).encode("ascii")
    return entries, paths, body
