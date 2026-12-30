"""A lossless alpha swatch for the synthetic garden. The T117 scene is unchanged on disk."""

from io import BytesIO
from pathlib import Path
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_gate_fixture as gate  # noqa: E402
import helmet_room_view_test as fixture  # noqa: E402


def texture():
    """Four flowers and a leaf border, with transparent black in the gaps."""
    image = Image.new("RGBA", (128, 32), (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)
    leaf, petal = (7, 178, 34, 255), (245, 9, 41, 255)
    pen.rectangle((0, 26, 127, 31), fill=leaf)
    for x in (16, 48, 80, 112):
        pen.rectangle((x-1, 13, x+1, 27), fill=leaf)
        pen.ellipse((x-12, 19, x, 24), fill=leaf)
        pen.ellipse((x, 21, x+12, 26), fill=leaf)
        for dx, dy in ((0, -4), (0, 4), (-5, 0), (5, 0)):
            pen.ellipse((x+dx-4, 10+dy-4, x+dx+4, 10+dy+4), fill=petal)
        pen.ellipse((x-2, 8, x+2, 12), fill=(255, 190, 10, 255))
    buffer = BytesIO()
    image.save(buffer, "WEBP", lossless=True, exact=True)
    return buffer.getvalue()


_HEDGE = """
      const material=new scope.MeshStandardMaterial({map:flowers})
      const hedge=new scope.Mesh(new scope.BoxGeometry(5,1.25,.04),material)
      hedge.position.set(0,1.3,-.5)
      garden.add(hedge)
      __DUPLICATE__
"""
_SHARED = """
      const duplicate=new scope.Mesh(hedge.geometry,material)
      duplicate.position.set(0,-1.3,-.5)
      garden.add(duplicate)
"""


SLOT = 4


def module(*, shared=False):
    # The first of two independent same-address loads is only a preload.
    load = f"new scope.TextureLoader().loadAsync(paths[{SLOT}]),\n        "
    source = gate.module()
    edits = (
        ("let visitor", "let visitor\n    const garden=new scope.Group()\n"
         "    garden.visible=false\n    scene.add(garden)"),
        ("const [atlas,one,two]", "const [atlas,,flowers,one,two]"),
        ("...paths.slice(12)", load*2 + "...paths.slice(12)"),
        ("inside.add(plane)", _HEDGE.replace("__DUPLICATE__", _SHARED if shared else "")
         + "      inside.add(plane)"),
        ("visitor.visible=true", "visitor.visible=true\n      garden.visible=true"),
    )
    for before, after in edits:
        if source.count(before) != 1:
            raise ValueError("ROOM_BLOOM_FIXTURE")
        source = source.replace(before, after)
    return source


def inputs(*, shared=False):
    entries, paths, body = fixture.inputs(module(shared=shared))
    root = fixture.view._BASE
    old = paths[SLOT]
    kind, mime, linked = entries[root+"scene.js"]
    data = texture()
    current = "./r/" + fixture.digest(data) + ".webp"
    if linked.count(old.encode()) != 1 or current in paths:
        raise ValueError("ROOM_BLOOM_FIXTURE")
    entries[root+"scene.js"] = kind, mime, linked.replace(old.encode(), current.encode())
    entries.pop(root+old[2:])
    entries[root+current[2:]] = ("image", "image/webp", data)
    paths[SLOT] = current
    return entries, paths, body
