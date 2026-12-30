"""Synthetic usage slots on the existing three-sphere mouse fixture."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_mouse_test as route  # noqa: E402


_USAGE = """
    function approach(id){
      const index=keys.indexOf(id)
      const sphere=selected(id)
      return {x:sphere.position.x/2,z:.5+index*.25}
    }
    function resize(size){
      if(size!=='tall'&&size!=='tiny')throw Error('SIZE')
      actor.scale.setScalar(size==='tall'?1.6:.55)
    }
    function removeKey(){
      // Keep the node for restore and teardown, but stop drawing and picking it.
      spheres[1].visible=false
    }
    const door={open:false,room:'inside'}
    function openDoor(){door.open=true}
    function enter(){door.room='outside'}
    function room(){return door.room}
"""
_SLOTS = """return {scope,pick,walk,approach,resize,removeKey,openDoor,enter,
                   position,room,height,left,highlight,restore,teardown}"""


def module():
    """Return JS only. View sizes, media, camera and the click plan stay unchanged."""
    body = route.module()
    edits = (
        ("scene.add(object)", "object.userData.badgeKey=key\n      scene.add(object)"),
        ("picker.intersectObjects(spheres,false)",
         "picker.intersectObjects(spheres.filter(o=>o.visible),false)"),
        ("task.callback()", "if(task.callback!==undefined)task.callback()"),
        (route._SLOTS, _USAGE+_SLOTS),
    )
    for before, after in edits:
        if body.count(before) != 1:
            raise ValueError("ROOM_USAGE_FIXTURE")
        body = body.replace(before, after)
    return body
