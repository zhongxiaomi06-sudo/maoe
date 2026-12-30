"""Rebuild the T120 endpoint program and synthetic scene entirely in memory."""

from io import BytesIO
from pathlib import Path
import sys

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_actions_test as route  # noqa: E402
import helmet_room_endpoint as endpoint  # noqa: E402
import helmet_room_images as images  # noqa: E402
import helmet_room_visitor_fixture as visitor  # noqa: E402

actions, view = route.actions, route.actions.view
garden = endpoint.ending.garden
SIZES = route.fixture._SIZES
IDS, POINTS = route.source.route._IDS, route.source.route._POINTS
NOTICE = route.fixture.decoder_sample.fixtures.NOTICE


def _complete(entries, paths):
    # T120 never requests these ten slots. Replace its 32-byte sentinels
    # with distinct, decodable WebPs before assembling a standalone package.
    scene = view._BASE + "scene.js"
    kind, mime, module = entries[scene]
    for index, size in enumerate(images.DIMS[:11]):
        if index == visitor.bloom.SLOT:
            continue
        old = paths[index]
        role, media, sentinel = entries.pop(view._BASE + old[2:])
        if sentinel != bytes.fromhex(view.h.sha(bytes([index]))) or module.count(old.encode()) != 1:
            raise ValueError("ROOM_STORY_ASSET")
        output = BytesIO()
        color = (40 + 12*index, 120, 86, 157 if index in images._ALPHA else 255)
        with Image.new("RGBA", size, color) as image:
            image.save(output, "WEBP", lossless=True, exact=True)
        data = output.getvalue()
        new = "./r/" + view.h.sha(data) + ".webp"
        if new in paths:
            raise ValueError("ROOM_STORY_ASSET")
        paths[index] = new
        entries[view._BASE + new[2:]] = role, media, data
        module = module.replace(old.encode(), new.encode())
    entries[scene] = kind, mime, module


def inputs(*, conflict=False):
    entries, paths, body = visitor.inputs(conflict=conflict)
    _complete(entries, paths)
    usage = route.example()
    _, proof = route.link(usage)
    handler = actions.script(route.scene, IDS, usage, proof["usageProof"])
    assets = entries, paths, body
    previous = view.fingerprints(*assets)
    for program in (actions.mouse.program, actions.badges.program,
                    lambda code: actions.program(code, handler),
                    garden.gate.passage.program, garden.bloom.program, endpoint.visitor.program):
        assets, previous = endpoint.controls._observer(assets, previous, program)
    return assets
