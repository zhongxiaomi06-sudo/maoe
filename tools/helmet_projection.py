"""Static bounds for world-XY circles under a standard perspective camera.

Input is a small local numeric description only. No game or renderer is loaded.
Normalized bounds include offscreen portions. A plane crossing does not imply
an opaque pixel, a render order, a pick event, or a measured animated pose.
"""

import json
import math
import sys


def _need(condition):
    if not condition:
        raise ValueError("PROJECTION_INPUT")


def _keys(obj, names):
    _need(type(obj) is dict and set(obj) == set(names.split()))


def _number(value):
    _need(type(value) in (int, float) and abs(value) <= 1_000_000 and math.isfinite(value))
    return value


def _vec(value):
    _need(type(value) is list and len(value) == 3)
    return tuple(map(_number, value))


def _dot(a, b):
    _need(len(a) == len(b))
    return sum(a[i]*b[i] for i in range(len(a)))


def _sub(a, b):
    _need(len(a) == len(b))
    return tuple(a[i]-b[i] for i in range(len(a)))


def _unit(vector):
    norm = math.hypot(*vector)
    _need(norm > 1e-8)
    return tuple(n/norm for n in vector)


def _camera(spec):
    _keys(spec, "position target fov near far")
    eye = _vec(spec["position"])
    forward = _unit(_sub(_vec(spec["target"]), eye))
    x, y, z = forward
    right = _unit((-z, 0, x))
    up = (-right[2]*y, right[2]*x-right[0]*z, right[0]*y)
    fov, near, far = (_number(spec[k]) for k in ("fov", "near", "far"))
    _need(1 <= fov <= 175 and 1e-6 <= near < far)
    return eye, forward, right, up, near, far, 0.5/math.tan(math.radians(fov)*0.5)


def _extrema(center, radius, axis, forward):
    # At a tangent with projected slope q, (axis - q*forward) dot p = 0.
    # Equate the center's signed value squared to the XY support squared.
    x, d = _dot(center, axis), _dot(center, forward)
    r2 = radius*radius
    a = d*d - r2*_dot(forward[:2], forward[:2])
    b = x*d - r2*_dot(axis[:2], forward[:2])
    c = x*x - r2*_dot(axis[:2], axis[:2])
    # Evaluate the discriminant without subtracting squared large offsets.
    uv = tuple(d*axis[i]-x*forward[i] for i in range(2))
    cross = axis[0]*forward[1]-axis[1]*forward[0]
    disc = r2*(_dot(uv, uv)-r2*cross*cross)
    _need(a > 0 and disc > 0)
    large = b + math.copysign(math.sqrt(disc), b)
    return sorted((large/a, c/large))


def _measure(shape, camera, ray, aspect):
    eye, forward, right, up, near, far, focal = camera
    center = _sub(_vec(shape["center"]), eye)
    radius = _number(shape["radius"])
    _need(radius > 0 and abs(center[2]) > 1e-8)
    d = _dot(center, forward)
    span = radius*math.hypot(*forward[:2])
    _need(near < d-span and d+span < far)
    lo, hi = _extrema(center, radius, right, forward)
    bottom, top = _extrema(center, radius, up, forward)
    bounds = [0.5+lo*focal/aspect, 0.5-top*focal, 0.5+hi*focal/aspect, 0.5-bottom*focal]
    _need(all(math.isfinite(v) and abs(v) < 1000 for v in bounds))
    scale = center[2]/ray[2]
    distance = math.hypot(scale*ray[0]-center[0], scale*ray[1]-center[1])
    ratio = distance/radius
    _need(all(math.isfinite(v) for v in (scale, ratio)))
    relation = "BEHIND_CAMERA" if scale <= 0 else "BEYOND" if scale > 1 else (
        "SAME" if scale == 1 else "IN_FRONT"
    )
    return dict(bounds=[round(v, 6) for v in bounds], height=round((top-bottom)*focal, 6),
                overflow=[bounds[0] < 0, bounds[1] < 0, bounds[2] > 1, bounds[3] > 1],
                plane=relation, withinRadius=scale > 0 and distance <= radius,
                radiusRatio=round(ratio, 6))


def analyze(spec):
    _keys(spec, "camera reference face ring press deadRadius sizes")
    camera = _camera(spec["camera"])
    eye, forward, right, up, near, far, focal = camera
    ray = _sub(_vec(spec["reference"]), eye)
    depth = _dot(ray, forward)
    _need(near < depth < far and abs(ray[2]) > 1e-8)
    for key in ("face", "ring", "press"):
        _keys(spec[key], "center radius")
    dead = _number(spec["deadRadius"])
    _need(0 < dead < _number(spec["press"]["radius"]))
    sizes = spec["sizes"]
    _need(type(sizes) is list and len(sizes) == 2 and sizes[0] != sizes[1])
    views = []
    for size in sizes:
        _need(type(size) is list and len(size) == 2 and
              all(type(n) is int and 1 <= n <= 8192 for n in size))
        aspect = size[0]/size[1]
        ref = [0.5+focal*_dot(ray, right)/(depth*aspect), 0.5-focal*_dot(ray, up)/depth]
        _need(all(abs(v) < 1000 for v in ref))
        shapes = {k: _measure(spec[k], camera, ray, aspect) for k in ("face", "ring", "press")}
        shapes["dead"] = _measure(dict(spec["press"], radius=dead), camera, ray, aspect)
        views.append(dict(reference=[round(v, 6) for v in ref],
                          referenceVisible=all(0 <= v <= 1 for v in ref), **shapes))
    return dict(status="static", executed=False, accepted=False, views=views)


def _unique(items):
    _need(len(dict(items)) == len(items))
    return dict(items)


# Fixed desktop layout. The same world-space transform must pass both views.
_CENTER_Y = 0.78
_TOP, _BOTTOM, _MARGIN = 0.57, 0.96, 0.02
_FIT_ERRORS = ("FIT_GEOMETRY", "FIT_TARGET", "FIT_INVERSE")
_FRONT_ERRORS = ("FRONT_CLEARANCE", "FRONT_CLIP", "FRONT_PROJECTION")
_RAY_SCALE = 0.75


def _fit_need(condition, reason="FIT_GEOMETRY"):
    if not condition:
        raise ValueError(reason)


def _fit_geometry(spec, camera):
    eye, forward, right, up, near, far, focal = camera
    press, ring, face = (spec[k] for k in ("press", "ring", "face"))
    center = press["center"]
    _fit_need(ring["center"] == center and face["center"][:2] == center[:2])
    # Solve the projected ordinate on the original press plane, moving down only.
    q = _sub(center, eye)
    offset = _CENTER_Y - 0.5
    gain = focal*up[1] + offset*forward[1]
    _fit_need(gain > 1e-8)
    error = offset + focal*_dot(q, up)/_dot(q, forward)
    down = 0.0 if abs(error) < 1e-12 else error*_dot(q, forward)/gain
    _fit_need(math.isfinite(down) and down >= 0)
    pivot = [center[0], center[1]-down, center[2]]
    _fit_need(abs(pivot[1]) <= 1_000_000)
    q = _sub(pivot, eye)
    depth = _dot(q, forward)
    _fit_need(near < depth < far and abs(0.5-focal*_dot(q, up)/depth-_CENTER_Y) < 1e-9)

    # Projective viewport and depth limits become linear half-spaces. For each
    # inward normal n, the worst point on a scaled XY rim has signed distance
    # n.q + bias + scale*(n.z*dz - radius*|n.xy|). The narrower aspect binds.
    aspect = min(w/h for w, h in spec["sizes"])
    radius = max(press["radius"], ring["radius"])
    dz = face["center"][2]-center[2]
    limits = [(forward, -near), (tuple(-v for v in forward), far)]
    for margin, factor, axis in (
        (0.5-_MARGIN, focal/aspect, right), (0.5-_MARGIN, -focal/aspect, right),
        (0.5-_TOP, -focal, up), (_BOTTOM-0.5, focal, up),
    ):
        limits.append((tuple(margin*forward[i] + factor*axis[i] for i in range(3)), 0))
    scale = 1.0
    for normal, bias in limits:
        room = _dot(normal, q)+bias
        if bias:  # Near and far are strict, even at an otherwise unscaled fit.
            room -= depth*1e-12
        _fit_need(room > 0)
        for r, delta in ((radius, 0), (face["radius"], dz)):
            loss = r*math.hypot(*normal[:2])-normal[2]*delta
            if loss > 0:
                scale = min(scale, room/loss)

    # The reference ray must miss every disk, including the press dead zone.
    # Only the face changes depth. Its forbidden scales form one interval
    # (norm of an affine vector <= a linear function). Bisect only if inside.
    ray = _sub(spec["reference"], eye)

    def clearance(s, r, delta):
        p = (q[2]+s*delta)/ray[2]
        return math.hypot(p*ray[0]-q[0], p*ray[1]-q[1])-s*r*1.000002

    scale = min(scale, clearance(0, 0, 0)/(radius*1.000002))
    if clearance(scale, face["radius"], dz) <= 0:
        lo, hi = 0.0, scale
        for _ in range(54):
            mid = (lo+hi)/2
            if clearance(mid, face["radius"], dz) > 0:
                lo = mid
            else:
                hi = mid
        scale = lo
    _fit_need(math.isfinite(scale) and scale > 0)
    # Keep the limiting rim just inside the boundary on repeated projection.
    if scale < 1:
        scale *= 1-1e-10
    altered = dict(spec, deadRadius=spec["deadRadius"]*scale)
    for key in ("press", "ring", "face"):
        xyz = [*pivot[:2], pivot[2] + (dz*scale if key == "face" else 0)]
        altered[key] = dict(center=xyz, radius=spec[key]["radius"]*scale)
    return altered, scale, down


def _motion(spec, camera):
    eye, forward, right, up, _, _, focal = camera
    p = _sub(spec["press"]["center"], eye)
    radius, dead = spec["press"]["radius"], spec["deadRadius"]
    d = _dot(p, forward)
    px = focal*min(size[1] for size in spec["sizes"])
    # In pixels both axes use focal * viewport height. The radial displacement
    # from dead to press along unit vector u is proportional to |M u|. Bound
    # every direction by the smaller singular value and both largest depths.
    a, b, c, e = (d*axis[i]-_dot(p, axis)*forward[i]
                  for axis in (right, up) for i in range(2))
    largest = (math.hypot(a+e, b-c)+math.hypot(a-e, b+c))/2
    _fit_need(largest > 0)
    smallest = d*abs(p[2])/largest
    slope = math.hypot(*forward[:2])
    travel = px*(radius-dead)*smallest/((d+radius*slope)*(d+dead*slope))
    width, height = (px*(hi-lo) for lo, hi in (
        _extrema(p, radius, right, forward), _extrema(p, radius, up, forward)))
    _fit_need(min(width, height) >= 64 and travel >= 12, "FIT_TARGET")
    return dict(minWidthPx=width, minHeightPx=height, minTravelPx=travel)


def _inverse(spec, fitted, camera, scale):
    eye, forward, right, up, _, _, focal = camera
    dead, press = spec["deadRadius"], spec["press"]["radius"]
    eps = min(dead, press-dead)*0.01
    point = threshold = angle = 0.0
    for name in ("face", "ring", "press"):
        center = _sub(fitted[name]["center"], eye)
        radii = (spec[name]["radius"],)
        if name == "press":
            radii = (dead-eps, dead, dead+eps, (dead+press)/2, press-eps, press, press+eps)
        for radius in radii:
            for index in range(16):
                theta = math.tau*index/16
                x, y = radius*math.cos(theta), radius*math.sin(theta)
                p = center[0]+x*scale, center[1]+y*scale, center[2]
                d = _dot(p, forward)
                _fit_need(d > 0, "FIT_INVERSE")
                for width, height in spec["sizes"]:
                    # Round-trip through CSS pixel coordinates and the original
                    # camera. Undo translation and scale only after the ray hit.
                    px = width/2 + height*focal*_dot(p, right)/d
                    py = height/2 - height*focal*_dot(p, up)/d
                    u, v = (px-width/2)/(height*focal), (height/2-py)/(height*focal)
                    ray = tuple(forward[i]+u*right[i]+v*up[i] for i in range(3))
                    _fit_need(abs(ray[2]) > 1e-12, "FIT_INVERSE")
                    t = center[2]/ray[2]
                    a, b = ((t*ray[i]-center[i])/scale for i in (0, 1))
                    r = math.hypot(a, b)
                    _fit_need(math.isfinite(r) and r > 0, "FIT_INVERSE")
                    point = max(point, math.hypot(a-x, b-y)/radius)
                    if name == "press":
                        threshold = max(threshold, abs(r-radius)/radius)
                        angle = max(angle, abs(math.remainder(math.atan2(b, a)-theta, math.tau)))
                        if radius not in (dead, press):
                            _fit_need((radius <= press) == (r <= press)
                                      and (radius <= dead) == (r <= dead), "FIT_INVERSE")
    _fit_need(max(point, threshold, angle) < 1e-7, "FIT_INVERSE")
    return dict(point=point, threshold=threshold, angle=angle)


def fit(spec):
    """Return one shared, static transform. Never rewrite the input or camera."""
    before = analyze(spec)
    _fit_need(all(view["referenceVisible"] and
                  all(view[k]["plane"] == "IN_FRONT" for k in ("face", "ring", "press"))
                  for view in before["views"]))
    camera = _camera(spec["camera"])
    altered, scale, down = _fit_geometry(spec, camera)
    return _fit_report(spec, altered, camera, scale, down)


def _fit_report(spec, altered, camera, scale, down):
    output = analyze(altered)
    motion = _motion(altered, camera)
    inverse = _inverse(spec, altered, camera, scale)
    for view in output["views"]:
        for key in ("face", "ring", "press", "dead"):
            circle = view[key]
            x0, y0, x1, y1 = circle["bounds"]
            _fit_need(_MARGIN <= x0 < x1 <= 1-_MARGIN and _TOP <= y0 < y1 <= _BOTTOM
                      and circle["plane"] == "IN_FRONT" and not circle["withinRadius"])
    return dict(output, scale=scale, down=down, **motion, inverse=inverse)


def front(spec, clearance):
    """Bring the fitted disks forward along eye rays, keeping the camera fixed.

    The caller supplies the original local half-depth and a conservative world
    Z bound for obstacles. This checks those bounds, not scene visibility.
    """
    _keys(clearance, "frontZ halfDepth")
    front_z, half = (_number(clearance[k]) for k in ("frontZ", "halfDepth"))
    _need(half > 0)
    base = fit(spec)
    camera = _camera(spec["camera"])
    eye, axis, _, _, near, far, focal = camera
    x, y, z = spec["press"]["center"]
    _fit_need(eye[0] == x == spec["camera"]["target"][0] and axis[2] < 0 and eye[2] > z)
    dz = spec["face"]["center"][2]-z
    _fit_need(abs(dz) <= half, "FRONT_CLEARANCE")
    # C + k(P-C). Reconstruct each point from the public scalars so the
    # verification includes the rounding in the adapter's actual transform.
    k = _RAY_SCALE
    scale = k*base["scale"]
    down = y-(eye[1]+k*((y-base["down"])-eye[1]))
    forward = (1-k)*(eye[2]-z)
    pivot = [x, y-down, z+forward]
    thickness = half*scale
    gap = (pivot[2]-thickness)-front_z
    guard = 32*math.ulp(max(1.0, abs(pivot[2]), thickness, abs(front_z)))
    _fit_need(gap > guard, "FRONT_CLEARANCE")

    # Cover the entire enclosing cylinder, including its near and far caps
    # when the camera is pitched. Clipping a rim cannot be fixed by rounding.
    keys = ("face", "ring", "press")
    radius = max(spec[name]["radius"] for name in keys)*scale
    depth = _dot(_sub(pivot, eye), axis)
    span = radius*math.hypot(*axis[:2]) + thickness*abs(axis[2])
    _fit_need(pivot[2]+thickness < eye[2] and
              near < depth-span and depth+span < far, "FRONT_CLIP")
    altered = dict(spec, deadRadius=spec["deadRadius"]*scale)
    # The ideal points project exactly as in fit(). Bound the normalized
    # perspective error of every disk point by the worst 3D residual times
    # (max focal factor + 1) / minimum depth. All fitted ordinates lie in [0,1].
    gain = 1+focal*max(1, max(h/w for w, h in spec["sizes"]))
    for key in (*keys, "dead"):
        delta = dz if key == "face" else 0
        old = (x, y-base["down"], z+delta*base["scale"])
        center = [x, pivot[1], pivot[2]+delta*scale]
        r = spec["deadRadius"] if key == "dead" else spec[key]["radius"]
        ideal = tuple(v*k for v in _sub(old, eye))
        error = math.dist(_sub(center, eye), ideal) + abs(r*scale-(r*base["scale"])*k)
        _fit_need(error*gain < (depth-span)*1e-8, "FRONT_PROJECTION")
        if key != "dead":
            altered[key] = dict(center=center, radius=r*scale)
    report = _fit_report(spec, altered, camera, scale, down)
    for name in ("minWidthPx", "minHeightPx", "minTravelPx"):
        _fit_need(math.isclose(report[name], base[name], rel_tol=1e-8), "FRONT_PROJECTION")
    return dict(report, forward=forward, clearance=gap)


def _front_request(request):
    _keys(request, "projection clearance")
    return front(request["projection"], request["clearance"])


if __name__ == "__main__":
    fitting = sys.argv[1:] == ["--fit"]
    advancing = sys.argv[1:] == ["--front"]
    try:
        _need(fitting or advancing or len(sys.argv) == 1)
        text = sys.stdin.buffer.read(4097)
        _need(len(text) <= 4096)
        mode = _front_request if advancing else fit if fitting else analyze
        print(json.dumps(mode(json.loads(text.decode("utf8"), object_pairs_hook=_unique)),
                         allow_nan=False, separators=(",", ":")))
    except (ValueError, ArithmeticError, RecursionError) as error:
        allowed = _FIT_ERRORS + _FRONT_ERRORS if advancing else _FIT_ERRORS if fitting else ()
        code = str(error) if str(error) in allowed else "PROJECTION_INPUT"
        print(json.dumps({"code": code}, separators=(",", ":")))
        sys.exit(2)
