"""Read only numeric motion data from a geometry-verified GLB in memory."""

import math

from helmet_glb_mesh import _bounds, _check, _expect, _layouts


# Count float components actually scanned, including reused sampler inputs.
MAX_FLOATS = 2_000_000
_MODES = {"LINEAR": "linearSamplers", "STEP": "stepSamplers", "CUBICSPLINE": "cubicSamplers"}


def _rotation(values):
    _check(abs(math.hypot(*values) - 1) <= 1e-4, "GLB_QUATERNION")


def _rows(layout, binary, width):
    a = layout.accessor
    bounded = "min" in a or "max" in a
    if bounded:
        low, high = [math.inf] * width, [-math.inf] * width
    for row in layout.rows(binary, f"{width}f"):
        _check(all(map(math.isfinite, row)), "GLB_MOTION_NUMBER")
        if bounded:
            for i, v in enumerate(row):
                low[i] = min(low[i], v)
                high[i] = max(high[i], v)
        yield row
    if bounded:
        _bounds(a, "min", low)
        _bounds(a, "max", high)


def _sampler(sampler, layouts, binary, remaining, counts):
    times, values = layouts[sampler["input"]], layouts[sampler["output"]]
    mode = sampler.get("interpolation", "LINEAR")
    cubic = mode == "CUBICSPLINE"
    rotation = values.accessor["type"] == "VEC4"
    width = 4 if rotation else 3
    _expect(times, "SCALAR", (5126,))
    _expect(values, f"VEC{width}", (5126,))
    keys = times.accessor["count"]
    rows = values.accessor["count"]
    _check(rows == keys * (3 if cubic else 1) and (not cubic or keys >= 2),
           "GLB_ANIMATION_COUNT")
    remaining -= keys + width * rows
    _check(remaining >= 0, "GLB_MOTION_LIMIT")
    previous = -1
    for t, in _rows(times, binary, 1):
        _check(t >= 0 and t > previous, "GLB_TIME")
        previous = t
    for i, row in enumerate(_rows(values, binary, width)):
        # CUBICSPLINE triples are incoming derivative, value, outgoing derivative.
        if rotation and (not cubic or i % 3 == 1):
            _rotation(row)
    counts[_MODES[mode]] += 1
    counts["samplers"] += 1
    counts["keyframes"] += keys
    counts["tangentVectors"] += rows - keys
    if rotation:
        counts["rotationKeys"] += keys
    return remaining


def motion(doc, binary):
    """Requires verified graph, resources and inventory. Count keys once per sampler."""
    layouts = list(_layouts(doc, len(binary)))
    remaining = MAX_FLOATS
    animations = doc.get("animations", [])
    counts = dict(animations=len(animations), samplers=0, translationChannels=0,
                  rotationChannels=0, scaleChannels=0, linearSamplers=0, stepSamplers=0,
                  cubicSamplers=0, keyframes=0, rotationKeys=0, tangentVectors=0,
                  initialRotations=0, inverseBindMatrices=0)
    for node in doc["nodes"]:
        if "rotation" in node:
            _rotation(node["rotation"])
            counts["initialRotations"] += 1
    for skin in doc.get("skins", []):
        if "inverseBindMatrices" not in skin:
            continue
        matrices = layouts[skin["inverseBindMatrices"]]
        _expect(matrices, "MAT4", (5126,))
        size = matrices.accessor["count"]
        remaining -= 16 * size
        _check(remaining >= 0, "GLB_MOTION_LIMIT")
        for matrix in _rows(matrices, binary, 16):
            # GLB matrices are stored column-major. Check the affine last row.
            _check(matrix[3::4] == (0, 0, 0, 1), "GLB_BIND_ROW")
        counts["inverseBindMatrices"] += size
    for animation in animations:
        used = set()
        for channel in animation["channels"]:
            counts[channel["target"]["path"] + "Channels"] += 1
            used.add(channel["sampler"])
        samplers = animation["samplers"]
        _check(len(used) == len(samplers), "GLB_UNUSED_SAMPLER")
        for sampler in samplers:
            remaining = _sampler(sampler, layouts, binary, remaining, counts)
    return counts
