"""Synthetic collection fixture for offline integration tests only."""

import base64
import hashlib
import json
import struct
import subprocess
import zlib
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_NODE = _ROOT / "native/runtime/node_modules/node-bin-darwin-arm64/bin/node"

# Original 16x16 solid test swatches, encoded losslessly once with cwebp.
_WEBP = {
    5: "UklGRh4AAABXRUJQVlA4TBEAAAAvD8ADAAdQruJ2qP+BiOh/AAA=",
    9: "UklGRh4AAABXRUJQVlA4TBEAAAAvD8ADAAdQ9f6XuP+BiOh/AAA=",
}
_RGB = {
    0: "e1d1b2", 1: "a43626", 2: "267b5a", 3: "23528a", 4: "7b4c26",
    6: "365941", 7: "637240", 8: "40735d",
}


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _png(rgb):
    def chunk(name, payload):
        raw = name + payload
        return struct.pack(">I", len(payload)) + raw + struct.pack(">I", zlib.crc32(raw))

    header = struct.pack(">2I5B", 16, 16, 8, 2, 0, 0, 0)
    pixels = (b"\0" + bytes.fromhex(rgb) * 16) * 16
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def _plan(width, height):
    def count(n):
        step = dict(action="assert", selector="#count", textSha256=_sha(f"{n} / 3".encode()))
        if n:
            step["textTransition"] = True
        return step

    # Match the folio CSS and the synthetic scene's own percentage anchors.
    h = height - max(64, min(.08 * height, 88))
    w = h * 768 / 1376
    steps = [dict(action="wait", selector="#ready"), count(0)]
    for n, dx in enumerate((-.3, 0, .3), 1):
        steps.extend([
            dict(action="drag", x=round(width / 2 + dx * w), y=round(height / 2 - .15 * h),
                 toX=width // 2, toY=round(height / 2 + .18 * h), ms=360),
            count(n),
        ])
    steps.extend([
        dict(action="wait", selector="#finished"),
        dict(action="click", selector="#restart"),
        dict(action="wait", selector="#ready"),
        count(0),
    ])
    return dict(width=width, height=height, subdirectory=True, steps=steps)


def fixture(projected=False):
    """Load only the pinned engine fixture and attach ten in-memory test swatches."""
    js = ('import {fixture,example} from "./tools/helmet-folio-fixture.mjs";'
          'const data=' + ('example()' if projected else 'fixture()') + ';'
          'delete data.short;process.stdout.write(JSON.stringify(data));')
    result = subprocess.run(
        [_NODE, "--input-type=module", "--max-old-space-size=256", "-"],
        cwd=_ROOT, input=js.encode("ascii"), timeout=20, check=True, capture_output=True,
        env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
    )
    data = json.loads(result.stdout)
    assets, images = [], []
    for i in range(10):
        if i in _WEBP:
            key, blob = f"a{i}.webp", base64.b64decode(_WEBP[i], validate=True)
        else:
            key, blob = f"a{i}.png", _png(_RGB[i])
        assets.append(dict(key=key, sha256=_sha(blob), origin=_sha(key.encode()), bytes=len(blob)))
        images.append(base64.b64encode(blob).decode("ascii"))
    return dict(data, assets=assets, images=images,
                words=["林间练习", "三枚色块在等你。", "将三枚色块拖入下方方框。", "已收齐三枚"],
                plans=[_plan(1366, 768), _plan(1920, 1080)])
