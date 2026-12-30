"""A centered, ray-pickable door on the synthetic T116 two-model scene."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_usage_fixture as source  # noqa: E402


_GATE = """
    const inside=new scope.Group()
    const gate=new scope.Mesh(new scope.BoxGeometry(.8,1.4,.12),
        new scope.MeshStandardMaterial({color:0x88512c}))
    gate.userData.badgeKey='gate'
    gate.position.set(0,0,.25)
    inside.add(gate,...spheres)
    scene.add(inside)
    let visitor
"""
_PASSAGE = """
    function openDoor(){
      if(door.open||door.room!=='inside')throw Error('ORDER')
      gate.position.x+=1.1
      door.open=true
    }
    function enter(){
      if(!door.open||door.room!=='inside')throw Error('ORDER')
      door.room='outside'
      inside.visible=false
      visitor.visible=true
    }
"""


def module(*, show_second=True):
    """The negative control changes rooms but leaves the second loaded GLB hidden."""
    body = source.module()
    transition = _PASSAGE if show_second else _PASSAGE.replace("visitor.visible=true", "")
    edits = (
        ("    const picker=", _GATE + "    const picker="),
        ("spheres.filter(o=>o.visible)", "[...spheres,gate].filter(o=>o.visible)"),
        ("key:keys[spheres.indexOf(hit.object)]", "key:hit.object.userData.badgeKey"),
        ("return spheres[keys.indexOf(key)]", "return key==='gate'?gate:spheres[keys.indexOf(key)]"),
        ("function approach(id){", "function approach(id){\n      if(id==='gate')return {x:.15,z:1.75}"),
        ("function openDoor(){door.open=true}\n    function enter(){door.room='outside'}", transition),
        ("two.scene.position.x=width===320?1.4:1000",
         "visitor=two.scene;visitor.position.x=1.4;visitor.visible=false"),
        ("scene.add(plane,one.scene,two.scene,", "inside.add(plane)\n      scene.add(one.scene,two.scene,"),
    )
    for before, after in edits:
        if body.count(before) != 1:
            raise ValueError("ROOM_GATE_FIXTURE")
        body = body.replace(before, after)
    return body
