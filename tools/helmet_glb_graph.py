"""Structural GLB scene checks over decoded JSON only. No buffer reads."""

import sys

_FLOAT = 5126
_UNSIGNED = (5121, 5123)
_SIGNED = (5120, 5122)


def _check(ok, code):
    if not ok:
        raise ValueError(code)


def _index(value, items, code):
    _check(type(value) is int and 0 <= value < len(items), code)
    return value


def _array(items, code, *, required=False):
    _check(type(items) is list and (not required or items), code)
    return items


def _accessor(items, index):
    item = items[_index(index, items, "GLB_ACCESSOR_INDEX")]
    _check(type(item) is dict and type(item.get("count")) is int and item["count"] > 0
           and type(item.get("componentType")) is int and type(item.get("type")) is str
           and type(item.get("normalized", False)) is bool, "GLB_ACCESSOR")
    return item


def _values(item, shape, *, normalized=()):
    if item["type"] != shape:
        return False
    if item.get("normalized", False):
        return item["componentType"] in normalized
    return item["componentType"] == _FLOAT


def _transform(node):
    keys = ("translation", "rotation", "scale")
    _check("matrix" not in node or not any(key in node for key in keys), "GLB_TRANSFORM")
    for name, n in (("matrix", 16), ("translation", 3), ("rotation", 4), ("scale", 3)):
        if name not in node:
            continue
        values = node[name]
        _check(type(values) is list and len(values) == n and all(
            type(x) in (int, float) and -sys.float_info.max <= x <= sys.float_info.max
            for x in values), "GLB_TRANSFORM")


def _tree(doc, nodes):
    scenes = doc.get("scenes")
    _check(type(scenes) is list and len(scenes) == 1 and type(scenes[0]) is dict, "GLB_SCENE")
    _index(doc.get("scene"), scenes, "GLB_SCENE")
    roots = scenes[0].get("nodes")
    _check(type(roots) is list and len(roots) == 1, "GLB_ROOT")
    root = _index(roots[0], nodes, "GLB_ROOT")
    parents = [None] * len(nodes)
    for index, node in enumerate(nodes):
        _check(type(node) is dict, "GLB_NODE")
        _transform(node)
        children = _array(node.get("children", []), "GLB_CHILD")
        for child in children:
            _index(child, nodes, "GLB_CHILD")
            _check(parents[child] is None, "GLB_PARENT")
            parents[child] = index
    _check(parents[root] is None, "GLB_ROOT")
    # A cycle cannot be reached from a parentless node once each child has
    # at most one parent. Include detached trees in this check, not the scene.
    stack = [(i, i == root) for i, parent in enumerate(parents) if parent is None]
    reachable = set()
    visited = 0
    while stack:
        index, active = stack.pop()
        visited += 1
        if active:
            reachable.add(index)
        stack.extend((child, active) for child in nodes[index].get("children", []))
    _check(visited == len(nodes), "GLB_CYCLE")
    return reachable, parents


def _skins(skins, parents, reachable, accessors):
    for skin in skins:
        _check(type(skin) is dict, "GLB_SKIN")
        joints = _array(skin.get("joints"), "GLB_JOINT", required=True)
        seen = set()
        for joint in joints:
            _index(joint, parents, "GLB_JOINT")
            _check(joint in reachable and joint not in seen, "GLB_JOINT")
            seen.add(joint)
        if "skeleton" in skin:
            root = _index(skin["skeleton"], parents, "GLB_SKELETON")
            _check(root in reachable, "GLB_SKELETON")
            for joint in joints:
                while joint is not None and joint != root:
                    joint = parents[joint]
                _check(joint == root, "GLB_SKELETON")
        if "inverseBindMatrices" in skin:
            matrices = _accessor(accessors, skin["inverseBindMatrices"])
            _check(_values(matrices, "MAT4") and matrices["count"] >= len(joints), "GLB_BIND")


def _attributes(mesh, accessors):
    for primitive in _array(mesh.get("primitives"), "GLB_PRIMITIVE", required=True):
        _check(type(primitive) is dict and type(primitive.get("attributes")) is dict,
               "GLB_PRIMITIVE")
        attrs = primitive["attributes"]
        _check(all(type(k) is str for k in attrs), "GLB_ATTRIBUTES")
        joints = {k[7:] for k in attrs if k.startswith("JOINTS_")}
        weights = {k[8:] for k in attrs if k.startswith("WEIGHTS_")}
        _check(joints == weights and "0" in joints, "GLB_ATTRIBUTES")
        position = _accessor(accessors, attrs.get("POSITION"))
        _check(_values(position, "VEC3"), "GLB_POSITION")
        for suffix in joints:
            _check(suffix.isascii() and suffix.isdecimal(), "GLB_ATTRIBUTES")
            joint = _accessor(accessors, attrs["JOINTS_" + suffix])
            weight = _accessor(accessors, attrs["WEIGHTS_" + suffix])
            _check(joint["type"] == "VEC4" and joint["componentType"] in _UNSIGNED
                   and not joint.get("normalized", False)
                   and _values(weight, "VEC4", normalized=_UNSIGNED)
                   and joint["count"] == weight["count"] == position["count"],
                   "GLB_ATTRIBUTES")


def _instances(nodes, meshes, skins, reachable, accessors):
    used, skinned, skin_ids = set(), set(), set()
    instances = 0
    for i, node in enumerate(nodes):
        if "mesh" not in node:
            _check("skin" not in node, "GLB_SKIN_NODE")
            continue
        index = _index(node["mesh"], meshes, "GLB_MESH")
        _check(type(meshes[index]) is dict and i in reachable, "GLB_MESH")
        instances += 1
        used.add(index)
        if "skin" in node:
            skin_ids.add(_index(node["skin"], skins, "GLB_SKIN_NODE"))
            if index not in skinned:
                _attributes(meshes[index], accessors)
                skinned.add(index)
    _check(len(used) == len(meshes), "GLB_UNUSED_MESH")
    _check(len(skin_ids) == len(skins), "GLB_UNUSED_SKIN")
    return instances


def _sampler(sampler, accessors):
    _check(type(sampler) is dict, "GLB_SAMPLER")
    mode = sampler.get("interpolation", "LINEAR")
    _check(mode in ("LINEAR", "STEP", "CUBICSPLINE"), "GLB_INTERPOLATION")
    times = _accessor(accessors, sampler.get("input"))
    values = _accessor(accessors, sampler.get("output"))
    factor = 3 if mode == "CUBICSPLINE" else 1
    _check(_values(times, "SCALAR") and values["count"] == factor * times["count"],
           "GLB_ANIMATION_COUNT")
    return values


def _channels(animations, nodes, reachable, accessors):
    total = 0
    for animation in animations:
        _check(type(animation) is dict, "GLB_ANIMATION")
        samplers = _array(animation.get("samplers"), "GLB_SAMPLER", required=True)
        outputs = [_sampler(item, accessors) for item in samplers]
        channels = _array(animation.get("channels"), "GLB_CHANNEL", required=True)
        targets = set()
        for channel in channels:
            _check(type(channel) is dict and type(channel.get("target")) is dict, "GLB_CHANNEL")
            values = outputs[_index(channel.get("sampler"), outputs, "GLB_SAMPLER")]
            target = channel["target"]
            index = _index(target.get("node"), nodes, "GLB_TARGET")
            path = target.get("path")
            _check(index in reachable and "matrix" not in nodes[index]
                   and path in ("translation", "rotation", "scale")
                   and (index, path) not in targets, "GLB_TARGET")
            targets.add((index, path))
            if path == "rotation":
                _check(_values(values, "VEC4", normalized=_SIGNED + _UNSIGNED), "GLB_ROTATION")
            else:
                _check(_values(values, "VEC3"), "GLB_VECTOR")
        total += len(channels)
    return total


def graph(doc):
    """Return scene counts after validating the single-root skeleton and animation graph."""
    _check(type(doc) is dict, "GLB_DOCUMENT")
    nodes = _array(doc.get("nodes"), "GLB_NODES", required=True)
    _check(len(nodes) <= 512, "GLB_NODES")
    meshes = _array(doc.get("meshes"), "GLB_MESH", required=True)
    accessors = _array(doc.get("accessors", []), "GLB_ACCESSOR")
    skins = _array(doc.get("skins", []), "GLB_SKIN")
    animations = _array(doc.get("animations", []), "GLB_ANIMATION")
    reachable, parents = _tree(doc, nodes)
    _skins(skins, parents, reachable, accessors)
    instances = _instances(nodes, meshes, skins, reachable, accessors)
    channels = _channels(animations, nodes, reachable, accessors)
    return dict(nodes=len(nodes), roots=1, reachable=len(reachable), instances=instances,
                skins=len(skins), channels=channels)
