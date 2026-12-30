"""Tiny self-contained animated tetrahedra for offline renderer tests."""

import json
import struct
import zlib


def _texture():
    """An 8x8 RGB PNG with four opaque color patches and unfiltered rows."""
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    colors = (b"\xff\x6a\x29", b"\x25\xd3\xff", b"\xff\xe0\x40", b"\x73\xf6\x80")
    rows = b"".join(b"\0" + b"".join(colors[2*(y//4) + x//4] for x in range(8))
                    for y in range(8))
    header = struct.pack(">IIBBBBB", 8, 8, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(rows, level=0)) + chunk(b"IEND", b""))


def sample(*, skinned=True) -> bytes:
    """One primitive, one one-second translation clip and an optional one-joint skin."""
    data = bytearray()
    views, accessors = [], []

    def view(blob):
        data.extend(b"\0" * (-len(data) % 4))
        views.append(dict(buffer=0, byteOffset=len(data), byteLength=len(blob)))
        data.extend(blob)
        return len(views) - 1

    def accessor(kind, rows, *, byte=False, **bounds):
        values = [x for row in rows for x in row]
        blob = struct.pack(f"<{len(values)}{'B' if byte else 'f'}", *values)
        accessors.append(dict(bufferView=view(blob), componentType=5121 if byte else 5126,
                              type=kind, count=len(rows), **bounds))
        return len(accessors) - 1

    # Duplicate corners per face for outward flat normals and independent UVs.
    corners = ((1, 1, 1), (-1, -1, 1), (-1, 1, -1), (1, -1, -1))
    faces = ((0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3))
    positions = [[v * .375 for v in corners[i]] for face in faces for i in face]
    normals = [[-v / 3**.5 for v in corners[i]] for i in (3, 2, 1, 0) for _ in range(3)]
    attrs = dict(POSITION=accessor("VEC3", positions, min=[-.375]*3, max=[.375]*3),
                 NORMAL=accessor("VEC3", normals))
    # The clip closes at its start. All four quarter-second samples differ.
    times = accessor("SCALAR", [(0,), (.25,), (.5,), (.75,), (1,)], min=[0], max=[1])
    offsets = accessor("VEC3", [(0, 0, 0), (.25, .125, 0), (.0625, -.1875, 0),
                                (-.25, .09375, 0), (0, 0, 0)])
    mesh = dict(name="Solid", mesh=0)
    pbr = dict(metallicFactor=0, roughnessFactor=.8, baseColorFactor=[1, .75, .3, 1])
    doc = dict(
        asset=dict(version="2.0"), scene=0, scenes=[dict(nodes=[0])], nodes=[mesh],
        meshes=[dict(primitives=[dict(attributes=attrs, material=0, mode=4)])],
        materials=[dict(doubleSided=True, pbrMetallicRoughness=pbr, emissiveFactor=[.15, .08, .03])],
        bufferViews=views, accessors=accessors,
        animations=[dict(name="Shift", samplers=[dict(input=times, output=offsets,
                                                       interpolation="LINEAR")],
                         channels=[dict(sampler=0, target=dict(node=1 if skinned else 0,
                                                               path="translation"))])],
    )
    if skinned:
        doc["nodes"].append(dict(name="Joint"))
        doc["scenes"][0]["nodes"].append(1)
        mesh["skin"] = 0
        attrs["JOINTS_0"] = accessor("VEC4", [(0, 0, 0, 0)] * 12, byte=True)
        attrs["WEIGHTS_0"] = accessor("VEC4", [(1, 0, 0, 0)] * 12)
        attrs["TEXCOORD_0"] = accessor("VEC2", [(.0625, .0625), (.9375, .0625), (.5, .9375)] * 4)
        identity = [1 if i % 5 == 0 else 0 for i in range(16)]
        doc["skins"] = [dict(joints=[1], skeleton=1, inverseBindMatrices=accessor("MAT4", [identity]))]
        doc["images"] = [dict(bufferView=view(_texture()), mimeType="image/png")]
        doc["textures"] = [dict(source=0)]
        pbr.update(baseColorFactor=[1, 1, 1, 1], baseColorTexture=dict(index=0))

    doc["buffers"] = [dict(byteLength=len(data))]
    header = json.dumps(doc, separators=(",", ":"), allow_nan=False).encode()
    header += b" " * (-len(header) % 4)
    data.extend(b"\0" * (-len(data) % 4))
    return (struct.pack("<4sIII4s", b"glTF", 2, 28 + len(header) + len(data), len(header), b"JSON")
            + header + struct.pack("<I4s", len(data), b"BIN\0") + data)
