"""Local desktop handoff. Consume accepted deliveries or stage a clearly labelled baseline."""

import argparse
import contextlib
import gc
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fleet_check as fc  # noqa: E402
import helmet_browser as browser  # noqa: E402
import helmet_fit as fit  # noqa: E402
import helmet_markup as markup  # noqa: E402
import helmet_package as archive  # noqa: E402
import helmet_paint as paint  # noqa: E402
import helmet_resources as resources  # noqa: E402
import lab  # noqa: E402
import registry_migrate as registry  # noqa: E402

HEX = re.compile(r"[0-9a-f]{64}")
SLUG = re.compile(r"[a-z][a-z0-9_-]{0,39}")
ISSUES = {
    "START",
    "INPUT",
    "REPLAY",
    "FEEDBACK",
    "LAYOUT",
    "ART",
    "PERFORMANCE",
    "LICENSE",
    "DEPENDENCY",
    "PROGRESSION",
    "SOUND",
    "STATE",
}


def check(value, code="INPUT"):
    if not value:
        raise ValueError(code)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def unique(pairs):
    check(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def fingerprint(files):
    return {k: sha(data) for k, data in sorted(files.items())}


def require_hash(value):
    check(type(value) is str and HEX.fullmatch(value))


def reason(exc):
    value = str(exc)
    return value if isinstance(exc, ValueError) and re.fullmatch("[A-Z_]{2,48}", value) else "SCOPE"


def regular(path, limit):
    st = path.lstat()
    check(
        stat.S_ISREG(st.st_mode)
        and st.st_uid == os.getuid()
        and st.st_nlink == 1
        and not st.st_mode & 0o077
        and path.resolve() == path
        and 0 < st.st_size <= limit,
        "PRIVATE_FILE",
    )
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as f:
        check(os.path.samestat(st, os.fstat(f.fileno())), "CHANGED")
        data = f.read(st.st_size + 1)
        check(
            len(data) == st.st_size and st.st_ctime_ns == os.fstat(f.fileno()).st_ctime_ns,
            "CHANGED",
        )
    return data


def inputs(store, source):
    """Only a private, project-specific export. No lookup in the checkout, HOME or other labs."""
    if source is None:
        return {}
    check(type(source) is str and SLUG.fullmatch(source))
    root = lab.private(lab.private(lab.private(store / "helmet") / "incoming") / source)
    files, total, visited = {}, 0, 0

    def scan(directory, depth):
        nonlocal total, visited
        check(depth <= 24, "LIMIT")
        lab.private(directory)
        for child in directory.iterdir():
            visited += 1
            check(
                visited <= 8192
                and not child.name.startswith(".")
                and child.name.lower() not in {"node_modules", "__macosx"},
                "INPUT_TREE",
            )
            check(not archive.SENSITIVE.search(child.name), "CREDENTIALS")
            mode = child.lstat().st_mode
            if stat.S_ISDIR(mode):
                scan(child, depth + 1)
                continue
            check(child.suffix[1:].lower() in archive.EXTENSIONS and len(files) < 4096, "FILE_TYPE")
            data = regular(child, min(archive.MAX_FILE, archive.MAX_TOTAL - total))
            total += len(data)
            files[child.relative_to(root).as_posix()] = data

    scan(root, 1)
    check(files, "EMPTY")
    return files


def extra_grid(plans):
    return any((p["width"], p["height"]) in browser.GRID_VIEWS for p in plans)


def validate(req):
    check(
        type(req) is dict
        and set(req)
        <= {
            "source",
            "modules",
            "orders",
            "plans",
            "confirm",
            "previous",
            "issues",
            "relative",
            "preload",
            "hooks",
            "licenses",
            "mapping",
            "hints",
            "fontSheets",
            "fit",
            "surface",
            "touch",
            "workshop",
            "workshopProof",
            "runner",
            "survey",
            "dial",
            "paint",
            "factory",
            "data",
            "early",
        }
    )
    orders = req.get("orders", [])
    check("workshopProof" not in req or "workshop" in req)
    check(type(orders) is list and len(orders) <= 6)
    for order in orders:
        require_hash(order)
    check(len(orders) == len(set(orders)))
    check(orders or "source" in req or "survey" in req or "dial" in req)
    if "source" in req:
        check(type(req["source"]) is str and SLUG.fullmatch(req["source"]))
    if "modules" in req:
        m = req["modules"]
        check(
            type(m) is dict
            and set(m) - {"scene", "bindFactory", "json", "plane"} == {"source", "entry", "aliases"}
            and ("plane" not in m or "surface" in req and "touch" not in req)
            and type(m["source"]) is str
            and SLUG.fullmatch(m["source"])
            and type(m["entry"]) is str
            and ("scene" not in m or type(m["scene"]) is str and m["scene"] != m["entry"])
            and ("bindFactory" not in m or m["bindFactory"] is True and "factory" in req)
            and type(m["aliases"]) is dict,
            "MODULE_INPUT",
        )
        if "json" in m:
            validate_json_pins(m["json"])
    if "confirm" in req:
        require_hash(req["confirm"])
    if "previous" in req:
        require_hash(req["previous"])
    issues = req.get("issues", [])
    check(
        type(issues) is list
        and len(issues) <= len(ISSUES)
        and all(type(i) is str and i in ISSUES for i in issues)
        and bool(issues) == ("previous" in req)
    )
    plans = req.get("plans")
    check(type(plans) is list and 1 <= len(plans) <= 2)
    for plan in plans:
        browser.validate_plan(plan, numeric_surface="surface" in req and "touch" not in req,
                              thermal=type(req.get("surface")) is dict and
                              "thermal" in req["surface"],
                              survey="survey" in req, touch=req.get("touch"), dial="dial" in req)
        if any("focus" in step for step in plan["steps"]):
            check("surface" not in req and "touch" not in req, "INPUT")
    check(len({plan.get("subdirectory", False) for plan in plans}) == 1, "SUBDIRECTORY")
    if any("sceneMs" in step for p in plans for step in p["steps"]):
        check("touch" in req and len(plans) == 2 and all(
            any("sceneMs" in step for step in p["steps"]) for p in plans
        ), "INPUT")
        check(len({any("sceneFrames" in step for step in p["steps"]) for p in plans}) == 1,
              "INPUT")
    if any("observeMs" in step for p in plans for step in p["steps"]):
        check("touch" in req and len(plans) == 2 and all(
            len(p["steps"]) == 71 and [i for i, s in enumerate(p["steps"]) if "observeMs" in s]
            == [30, 66] for p in plans
        ), "INPUT")
    if any("bootstrapReplace" in plan for plan in plans):
        check(
            all(plan.get("bootstrapReplace") is True for plan in plans)
            and len({plan.get("bootstrapFragment") for plan in plans}) == 1
            and not orders and "source" in req
            and set(req) <= {"plans", "source", "relative", "licenses", "orders", "confirm",
                             "preload"},
            "BOOTSTRAP",
        )
    check(len({plan["width"] for plan in plans}) == len(plans))
    if extra_grid(plans) and "surface" in req:
        # The original thermal package has only the factory notices and pinned
        # modules. Stage validation additionally binds both logical input paths.
        check(set(req) - {"confirm"} == {"source", "factory", "modules", "surface", "plans"}
              and type(req["surface"]) is dict and "thermal" in req["surface"], "THERMAL_PAIR")
    elif extra_grid(plans) and ("survey" in req or "dial" in req):
        check({(p["width"], p["height"]) for p in plans} == browser.GRID_VIEWS
              and not orders, "HOST_PAIR")
        if not any(s["action"] == "wheel" for p in plans for s in p["steps"]):
            check(plans[0]["steps"] == plans[1]["steps"], "HOST_PAIR")
    elif extra_grid(plans):
        check({(p["width"], p["height"]) for p in plans} == browser.GRID_VIEWS
              and "source" in req and not orders and set(req) <= {
                  "source", "plans", "licenses", "relative", "mapping", "hints", "fontSheets",
                  "orders", "confirm", "previous", "issues", "fit",
              } and all(plans[0][k] == plans[1][k] for k in ("readability", "geometry")),
              "GRID_PAIR")
    if "survey" in req:
        import helmet_survey

        helmet_survey.validate(req)
    if "dial" in req:
        import helmet_dial

        helmet_dial.validate(req)
    if "runner" in req:
        import helmet_track

        helmet_track.validate(req)
    if "preload" in req:
        import helmet_preload

        helmet_preload.validate(req)
    if "fit" in req:
        fit.validate_request(req)
    plane = None
    if "surface" in req or "touch" in req or "workshop" in req:
        import helmet_stage

        plane = helmet_stage.validate(req)
    if "paint" in req:
        paint.validate(req["paint"])
        check(
            len(orders) == 1 and req.get("issues") == ["ART"] and "source" in req
            and not {"modules", "data", "hooks", "factory", "early"}.intersection(req)
            and len(plans) == 2 and all(
                all(plan.get("geometry", {}).get(s) == 1 for s in req["paint"].values())
                for plan in plans
            ),
            "PAINT_BASE",
        )
    check(type(req.get("relative", False)) is bool)
    check(type(req.get("early", False)) is bool)
    check(not req.get("early") or "data" in req or "modules" in req or "factory" in req)
    if "factory" in req:
        f = req["factory"]
        check(
            "source" in req
            and type(f) is dict
            and set(f) == {"package", "version", "sha256", "export", "notices"}
            and type(f["package"]) is str
            and re.fullmatch(
                r"(?:@[a-z0-9][a-z0-9_-]{0,60}/)?[a-z0-9][a-z0-9_.-]{0,100}", f["package"]
            )
            and type(f["version"]) is str
            and re.fullmatch(r"\d{1,8}\.\d{1,8}\.\d{1,8}", f["version"])
            and type(f["export"]) is str
            and re.fullmatch(r"[a-zA-Z_$][\w$]{0,79}", f["export"], re.ASCII)
            and type(f["notices"]) is dict
            and 0 < len(f["notices"]) <= 32,
            "FACTORY_INPUT",
        )
        require_hash(f["sha256"])
        for path, digest in f["notices"].items():
            check(
                type(path) is str and re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,98}\.txt", path),
                "FACTORY_NOTICE",
            )
            require_hash(digest)
    check(type(req.get("mapping", {})) is dict and type(req.get("hints", [])) is list)
    if "fontSheets" in req:
        sheets = req["fontSheets"]
        check(type(sheets) is dict and 0 < len(sheets) <= 8 and req.get("mapping"), "FONT_INPUT")
        for leaf, spec in sheets.items():
            check(
                type(leaf) is str
                and re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,119}\.css", leaf)
                and type(spec) is dict
                and set(spec) == {"sha256", "mapping"}
                and type(spec["mapping"]) is dict
                and 0 < len(spec["mapping"]) <= 512,
                "FONT_INPUT",
            )
            require_hash(spec["sha256"])
    if "data" in req:
        data = req["data"]
        check(
            type(data) is dict
            and set(data) == {"source", "sha256", "fields", "images"}
            and type(data["source"]) is str
            and SLUG.fullmatch(data["source"])
            and type(data["fields"]) is list
            and type(data["images"]) is dict,
            "DATA_INPUT",
        )
        require_hash(data["sha256"])
    hooks = req.get("hooks", {})
    check(type(hooks) is dict and len(hooks) <= 32)
    for key, selector in hooks.items():
        check(
            SLUG.fullmatch(key)
            and type(selector) is str
            and len(selector) <= 96
            and re.fullmatch(r"[.#][A-Za-z_][A-Za-z0-9_-]*", selector),
            "HOOK",
        )
    licenses = req.get("licenses", {})
    check(type(licenses) is dict and len(licenses) <= 4096)
    for evidence in licenses.values():
        require_hash(evidence)
    return plane


def validate_json_pins(pins):
    """Declare data edges separately. Pins must never cause a filesystem lookup."""
    check(type(pins) is dict and 1 <= len(pins) <= 32, "JSON_PINS")
    for name, pin in pins.items():
        check(
            type(name) is str and len(name) <= 240 and name.endswith(".json")
            and unicodedata.normalize("NFKC", name) == name
            and all(re.fullmatch(r"[\w-][\w.-]*", item) and item.casefold() != "node_modules"
                    for item in name.split("/"))
            and all(not archive.SENSITIVE.search(item) for item in name.split("/"))
            and type(pin) is dict
            and set(pin) - {"images", "omitDemo", "kind", "constant"} == {"sha256"}
            and type(pin.get("images", {})) is dict,
            "JSON_PINS",
        )
        parts = name.split("/")
        if "kind" in pin:
            # Only an explicit content declaration can cover one literal
            # directory segment. It grants no access to config files or trees.
            check(
                pin["kind"] == "content" and parts[:-1].count("config") == 1
                and not re.search(
                    r"(?i)(?:^|[./_-])(?:env|dev|prod|production|staging|local|service|"
                    r"server|endpoints?|deploy|registry|keys?|tokens?|oauth|users?|private|"
                    r"personal|payment|npm|secrets?|database|cloud|runtime)(?:[./_-]|$)",
                    name,
                ),
                "JSON_PINS",
            )
            parts.remove("config")
        check(
            not re.search(
                r"(?i)(?:^|[./_-])(?:package|tsconfig|jsconfig|lock|config|settings|"
                r"manifest|auth|credentials?|profile|account|cookies?|session)(?:[./_-]|$)",
                "/".join(parts),
            ),
            "JSON_PINS",
        )
        require_hash(pin["sha256"])
        if "omitDemo" in pin:
            require_hash(pin["omitDemo"])
        if "constant" in pin:
            rule = pin["constant"]
            check(
                type(rule) is dict and set(rule) == {"owner", "name"}
                and type(rule["owner"]) is str and 0 < len(rule["owner"]) <= 240
                and rule["owner"].endswith((".js", ".ts", ".mjs", ".mts"))
                and type(rule["name"]) is str
                and re.fullmatch(r"[a-zA-Z_$][\w$]{0,79}", rule["name"], re.ASCII)
                and rule["name"] not in {"__proto__", "constructor", "prototype",
                                         "__esModule", "default"},
                "JSON_BINDING",
            )


def compile_modules(store, req, original=None, *, drawing_probe=None, drawing_digest=None):
    if drawing_digest is not None:
        require_hash(drawing_digest)
        check(drawing_probe is not None and "modules" in req, "ATLAS_INPUT")
    if "modules" not in req:
        return {}, None
    spec = req["modules"]
    # Recompute for every compile, including the final pre-confirmation check.
    # The serialized request always contains the original numeric description.
    plane = validate(req) if "plane" in spec else None
    pins = spec.get("json", {})
    if "json" in spec:
        validate_json_pins(pins)
        if original is None:
            original = inputs(store, req.get("source"))
    root = lab.private(lab.private(lab.private(store / "helmet") / "modules") / spec["source"])
    sources, data_modules = {}, {}
    count = 0
    total = 0

    def add(folder, depth):
        nonlocal total, count
        check(depth <= 16, "LIMIT")
        for path in lab.private(folder).iterdir():
            count += 1
            check(
                count <= 512 and not path.name.startswith(".") and path.name != "node_modules",
                "MODULE_INPUT",
            )
            check(not archive.SENSITIVE.search(path.name), "CREDENTIALS")
            if stat.S_ISDIR(path.lstat().st_mode):
                add(path, depth + 1)
            else:
                name = path.relative_to(root).as_posix()
                check(
                    len(sources) < 128 and (
                        path.suffix in {".ts", ".mts", ".js", ".mjs"} or name in pins
                    ),
                    "MODULE_INPUT",
                )
                data = regular(path, 8_000_000 - total)
                total += len(data)
                sources[name] = data
                if name in pins:
                    import helmet_data

                    pin = pins[name]
                    check(sha(data) == pin["sha256"], "DATA_CHANGED")
                    payload = {k: v for k, v in pin.items() if k != "constant"}
                    data_modules[name] = helmet_data.module(data, payload, original).decode("utf-8")

    add(root, 1)
    if plane is not None:
        scene = spec["scene"]
        check(scene in sources and sha(sources[scene]) == plane["sceneSha256"], "PLANE_PIN")
    if "survey" in req:
        check(fingerprint(sources) == {spec["entry"]: req["survey"]["coreSha256"]}, "CORE_CHANGED")
    if "dial" in req:
        check(fingerprint(sources) == {spec["entry"]: req["dial"]["coreSha256"]}, "CORE_CHANGED")
    check(pins.keys() == data_modules.keys(), "JSON_MISSING")
    bindings = {name: pin["constant"] for name, pin in pins.items() if "constant" in pin}
    check(all(v["owner"] in sources and v["owner"] not in pins for v in bindings.values()),
          "JSON_BINDING")
    req_bytes = json.dumps(
        {
            "files": {k: sources[k].decode("utf-8") for k in sorted(sources) if k not in pins},
            **({"json": dict(sorted(data_modules.items()))} if pins else {}),
            **({"constants": bindings} if bindings else {}),
            "entry": spec["entry"],
            "aliases": spec["aliases"],
            **({"scene": spec["scene"]} if "scene" in spec else {}),
            **({"plane": plane} if plane is not None else {}),
            **({"drawing": drawing_probe} if drawing_probe is not None else {}),
            **({"factory": {k: req["factory"][k] for k in ("package", "export")}}
               if spec.get("bindFactory") else {}),
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()
    check(len(req_bytes) <= 8_000_000, "MODULE_LIMIT")
    params = [] if drawing_probe is None else [
        "--atlas-pipe" if drawing_digest is not None else "--atlas-proof",
    ]
    proc = subprocess.run(
        [lab.node(lab.ROOT), "--max-old-space-size=512", "tools/helmet-modules.mjs", *params],
        cwd=lab.ROOT,
        env={"PATH": "/opt/homebrew/bin:/usr/bin:/bin", "HOME": "/dev/null"},
        input=req_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=50,
    )
    check(0 < len(proc.stdout) <= 32_000_000, "MODULE_OUTPUT")
    obj = json.loads(proc.stdout)
    if drawing_probe is not None:
        if drawing_digest is not None:
            script = obj.pop("script", None)
            check(type(script) is str
                  and sha(script.encode()) == obj.get("linked") == drawing_digest
                  and obj.get("bytes") == len(script.encode()), obj.get("code", "ATLAS_OUTPUT"))
        check(proc.returncode == 0 and set(obj) == {"original", "atlas", "linked", "bytes"},
              obj.get("code", "ATLAS_OUTPUT"))
        for k in ("original", "atlas", "linked"):
            require_hash(obj[k])
        check(type(obj["bytes"]) is int and 0 < obj["bytes"] <= 16_000_000, "ATLAS_OUTPUT")
        if drawing_digest is not None:
            return fingerprint(sources), obj, script.encode()
        return fingerprint(sources), obj
    check(proc.returncode == 0 and type(obj.get("script")) is str, obj.get("code", "MODULE_OUTPUT"))
    return fingerprint(sources), obj["script"].encode("utf-8")


def project_data(store, req, original):
    if "data" not in req:
        return None
    import helmet_data

    spec = req["data"]
    folder = lab.private(lab.private(store / "helmet") / "data")
    data = regular(folder / (spec["source"] + ".json"), 4_000_000)
    check(sha(data) == spec["sha256"], "DATA_CHANGED")
    projected = helmet_data.project(data, spec["fields"], spec["images"], original)
    if "survey" in req:
        import helmet_survey

        helmet_survey.check_data(projected, req["plans"][0]["steps"])
    if "dial" in req:
        import helmet_dial

        helmet_dial.check_data(projected)
    if "survey" in req or "dial" in req:
        check(canonical(json.loads(data, object_pairs_hook=unique)) ==
              canonical(json.loads(projected, object_pairs_hook=unique)), "DATA_CHANGED")
    # Pass inert text to the JSON parser. Never evaluate external expressions.
    literal = json.dumps(projected.decode("utf-8"), ensure_ascii=True).replace("<", "\\u003c")
    return (
        'Object.defineProperty(globalThis,"MAOEData",{value:JSON.parse(' + literal + ")});"
    ).encode()


def wrap_factory(original, spec):
    """Package a preverified entry. Its original bytes stay intact inside the closure."""
    source = original.get("maoe-factory.js")
    check(source and len(source) <= 4_000_000 and sha(source) == spec["sha256"], "FACTORY_HASH")
    for name, digest in spec["notices"].items():
        check(name in original and sha(original[name]) == digest, "FACTORY_NOTICE")
        note = original[name].decode("utf-8")
        check(
            len(note.strip()) >= 64 and re.search(r"copyright|licen[cs]e|©", note, re.I),
            "FACTORY_NOTICE",
        )
    check(not archive.SECRETS.search(source), "CREDENTIALS")
    source.decode("utf-8")
    proc = subprocess.run(
        [
            lab.node(lab.ROOT),
            "--max-old-space-size=384",
            "tools/helmet-factory.mjs",
            spec["export"],
        ],
        cwd=lab.ROOT,
        env={"PATH": "/usr/bin:/bin", "HOME": "/dev/null"},
        input=source,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=20,
    )
    info = proc.stdout.decode("ascii")
    check(
        proc.returncode == 0 and info == "OK",
        info if re.fullmatch(r"FACTORY_[A-Z_]+", info) else "FACTORY_INPUT",
    )
    return (
        b";(function(exports){\n(function(exports){\n" + source + b"\n}).call(undefined,exports);\n"
        b"if(typeof exports."
        + spec["export"].encode("ascii")
        + b" !== 'function') throw Error('FACTORY_EXPORT');\n"
        b"Object.defineProperty(globalThis,'MAOEFactory',{value:exports."
        + spec["export"].encode("ascii")
        + b"});\n"
        b"}).call(undefined,Object.create(null));\n"
    )


def combine(original, patches, req, core=None, projected=None, *, relocation=None):
    """One complete entry and zero or more exact script additions. Never execute a build hook."""
    files = original.copy()
    scripts = []
    if "runner" in req:
        import helmet_physics_inputs
        import helmet_track

        validate(req)
        spec = helmet_track.spec(req)
        check(not patches and projected is None and core and sha(core) == spec["expected"]
              and fingerprint(original) == helmet_physics_inputs._bindings(spec), "PHYSICS_HASH")
        # The renderer is deliberately absent. The images are pins, never bundled assets.
        page, script = helmet_track.assets(req)
        files = {"index.html": page, "maoe-track.js": script}
    if "preload" in req:
        import helmet_preload

        validate(req)
        check(not patches and core is None and projected is None, "PRELOAD_INPUT")
        check(set(req.get("licenses", {})) <= set(files), "LICENSE_SCOPE")
        check(fingerprint(files) == req["preload"]["hashes"], "PRELOAD_CHANGED")
        html, _ = markup.adapt(files["index.html"].decode(), set(files), [], True, {})
        files, proof = helmet_preload.relocate(original, req["preload"], html.encode())
        if relocation is not None:
            relocation.update(proof)
        return files

    def put(name, data):
        check(name not in files, "COLLISION")
        files[name] = data

    if projected is not None:
        put("maoe-data.js", projected)
        scripts.append("maoe-data.js")
    if "factory" in req:
        files["maoe-factory.js"] = wrap_factory(original, req["factory"])
        scripts.append("maoe-factory.js")
    if core is not None:
        put("maoe-core.js", core)
        scripts.append("maoe-core.js")
        if "runner" in req:
            scripts.append("maoe-track.js")
    for i, patch in enumerate(patches):
        parts = patch["files"]
        if "paint" in req:
            check(i == 0 and set(parts) == {"game.js"}, "PAINT")
            put(paint.FILE, paint.sheet(parts["game.js"], req["paint"]))
            continue
        if "index.html" in parts:
            check(
                i == 0
                and set(parts)
                in ({"index.html", "game.js"}, {"index.html", "game.js", "style.css"}),
                "SHAPE",
            )
            for name, text in parts.items():
                put(name, text.encode())
        else:
            check(set(parts) == {"game.js"}, "SHAPE")
            name = f"maoe-step-{i + 1}.js"
            put(name, parts["game.js"].encode())
            scripts.append(name)
    if "surface" in req or "touch" in req or "workshop" in req:
        import helmet_stage

        helmet_stage.validate(req)
        check(not patches and not projected and core
              and set(original) == {"maoe-factory.js", *req["factory"]["notices"]}, "SURFACE")
        if "workshop" in req:
            import helmet_workbench
            import helmet_workshop_page

            put("index.html", helmet_workshop_page.page(req["workshop"]))
            put("maoe-workshop.js", helmet_workbench.adapter(req["workshop"]))
            scripts.append("maoe-workshop.js")
        elif "touch" in req:
            import helmet_touch

            put("index.html", helmet_stage.touch_markup())
            put("maoe-touch.js", helmet_touch.script(req["touch"]))
            scripts.append("maoe-touch.js")
        else:
            put("index.html", helmet_stage.markup(req["surface"]))
            put("maoe-surface.js", helmet_stage.surface_script(req))
            scripts.append("maoe-surface.js")
    if "survey" in req:
        import helmet_survey

        validate(req)
        check(not patches and not original and core and projected, "DECK")
        page, script = helmet_survey.assets(req["survey"])
        put("index.html", page)
        put("maoe-deck.js", script)
        scripts.append("maoe-deck.js")
    if "dial" in req:
        import helmet_dial

        validate(req)
        check(not patches and not original and core and projected, "DIAL")
        page, script = helmet_dial.assets(req["dial"])
        put("index.html", page)
        put("maoe-dial.js", script)
        scripts.append("maoe-dial.js")
    check("index.html" in files, "ENTRY")
    html = files["index.html"].decode("utf-8")
    if "mapping" in req or "hints" in req:
        targets = original.copy()
        for name, source in req.get("fontSheets", {}).items():
            import helmet_fonts

            check(name in original and sha(original[name]) == source["sha256"], "FONT_CHANGED")
            adapted = helmet_fonts.localize(original[name], original, source["mapping"])
            # Bind both original CSS and final bytes. Do not strip SRI, change
            # the HTML mapping implicitly or project a model-supplied file.
            check(
                adapted != original[name]
                and {"path": name, "sha256": sha(adapted)} in req["mapping"].values(),
                "FONT_UNBOUND",
            )
            targets[name] = files[name] = adapted
        html = resources.localize(html, targets, req.get("mapping", {}), req.get("hints", []))
    html, hook = markup.adapt(
        html,
        set(files),
        scripts,
        req.get("relative", False),
        req.get("hooks", {}),
        early=req.get("early", False),
    )
    if hook is not None:
        put("maoe-hooks.js", hook)
    if "paint" in req:
        check(paint.FILE in files and not scripts and hook is None, "PAINT")
        html = paint.link(html, req["paint"])
    if "fit" in req:
        check(not patches and not scripts and hook is None, "FIT")
        put(fit.FILE, fit.sheet(req["fit"]))
        html = fit.attach(html, req["fit"])
    files["index.html"] = html.encode()
    check(set(req.get("licenses", {})) <= set(files), "LICENSE_SCOPE")
    return files


def controller_pipe(key, home, record, orders, online):
    env = lab.environment(home, key, record["port"], False)
    env["PATH"] = "/opt/homebrew/bin:/usr/bin:/bin"
    proc = subprocess.run(
        [
            lab.node(lab.ROOT),
            "tools/helmet-binding.mjs",
            "confirm" if online else "preview",
            *orders,
        ],
        cwd=lab.ROOT,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=150,
    )
    check(0 < len(proc.stdout) < 1_000_000, "BINDING")
    result = json.loads(proc.stdout)
    check(proc.returncode == 0, result.get("code", "BINDING"))
    require_hash(result["binding"])
    check(len(result["patches"]) == len(orders), "BINDING")
    return result


def save(path, data):
    with os.fdopen(
        os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb"
    ) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def evidence_length(view, plan, *, surface=False, transition=False, workshop=False):
    """A diagnostic prefix proves only the completed steps before the first failure."""
    steps = plan["steps"]
    if view["ok"] is True:
        check("partial" not in view and "failedStep" not in view, "CHANGED")
        return len(steps)
    index = view.get("failedStep")
    phase = view.get("failedPhase")
    if view.get("code") in browser.WORKSHOP_CAPTURE_FAILURES:
        check(workshop is True and view["ok"] is False and view.get("partial") is True
              and phase == "CAPTURE" and type(index) is int and 1 <= index <= len(steps)
              and view.get("failedAction") == steps[index-1]["action"], "CHANGED")
        return index - 1
    inline_text = phase in ("INLINE_BEFORE", "INLINE_AFTER")
    if inline_text or (not surface and view.get("code") == "READOUT_CHANGED"):
        check(not surface and type(transition) is dict and "cook" in transition, "CHANGED")
        try:
            inline, _ = browser.scene_route(plan, transition)
        except (ValueError, TypeError, KeyError):
            raise ValueError("CHANGED") from None
        check(
            view["ok"] is False and view.get("partial") is True
            and type(index) is int and index-1 in inline
            and view.get("failedAction") == steps[index-1]["action"]
            and (view.get("code") in ("TEXT_MISMATCH", "TEXT_UNCHANGED", "AMBIGUOUS", "ASSERTION")
                 if inline_text else phase == "CAPTURE"),
            "CHANGED",
        )
        return index - 1
    if view.get("code") == "FOCUS":
        check(view["ok"] is False and view.get("partial") is True
              and type(index) is int and 1 <= index <= len(steps)
              and view.get("failedAction") == steps[index-1]["action"] == "key"
              and "focus" in steps[index-1] and phase in ("CHECK", "FOCUS_CHECK"), "CHANGED")
        return index - 1
    if view.get("code") == "READOUT_TIMEOUT":
        check(
            surface is True and view["ok"] is False and view.get("partial") is True
            and type(index) is int and 1 <= index <= len(steps)
            and (phase == "SETTLE_READOUT" or (
                (steps[index-1]["action"] == "up" or steps[index-1].get("atLimit") is True)
                and "thermalTarget" in steps[index-1]
                and type(phase) is str and phase in browser.READOUT_PHASES))
            and view.get("failedAction") == steps[index-1]["action"]
            and steps[index-1].get("settleReadout") is True
            and ((steps[index-1]["action"] == "up" and set(steps[index-1]) in (
                {"action", "settleReadout"},
                {"action", "settleReadout", "thermalTarget", "stateSha256"}
            )) or (steps[index-1]["action"] == "key" and set(steps[index-1]) in (
                {"action", "key", "settleReadout", "thermalTarget", "stateSha256"},
                {"action", "key", "settleReadout", "thermalTarget", "stateSha256", "atLimit"},
            ) and steps[index-1]["key"] in ("ArrowLeft", "ArrowRight"))),
            "CHANGED",
        )
        return index - 1
    if view.get("code") == "READOUT_CHANGED":
        check(
            surface is True and view["ok"] is False and view.get("partial") is True
            and phase == "CAPTURE" and type(index) is int and 1 <= index <= len(steps)
            and view.get("failedAction") == steps[index-1]["action"],
            "CHANGED",
        )
        return index - 1
    check(
        view["ok"] is False and view.get("partial") is True
        and view.get("code") in browser.EXPECTATION_FAILURES
        and type(index) is int and 1 <= index <= len(steps)
        and view.get("failedAction") == steps[index-1]["action"]
        and phase in ("CHECK", "POST_CAPTURE", "TRANSITION")
        and (phase == "CHECK" or view["failedAction"] == "assert")
        and (phase == "TRANSITION") == (view["code"] == "TRANSITION"),
        "CHANGED",
    )
    step = steps[index - 1]
    allowed = set()
    if ((index == 4 and step["action"] == "up") or
            (index == 3 and step.get("holdSecond") is True)):
        from helmet_heating import plans as heating_plans

        mode = "resume" if index == 4 else "pause"
        if any(canonical(plan) == canonical(p) for p in heating_plans(mode)):
            allowed.update(("WAIT_TIMEOUT", "AMBIGUOUS", "TEXT_MISMATCH", "ASSERTION"))
    if index == 3 and step.get("airStart") is True:
        from helmet_airpress import ordinary

        ordinary(plan)
        allowed.update(("AIR_LAUNCH", "AIR_PRESS"))
    if "selector" in step:
        allowed.add("AMBIGUOUS")
        if step["action"] == "wait":
            allowed.add("WAIT_TIMEOUT")
        elif step["action"] in ("click", "hover"):
            allowed.add("TARGET")
        elif step["action"] == "assert":
            allowed.add("ASSERTION")
            if "textSha256" in step:
                allowed.add("TEXT_MISMATCH")
            if "replacedFromSha256" in step or step.get("textTransition"):
                allowed.add("TEXT_UNCHANGED")
            if step.get("transition"):
                allowed.add("TRANSITION")
    check(view["code"] in allowed, "CHANGED")
    return index - 1


def check_view(view, plan, accents=False, surface=False, touch=False, *,
               transition=False, survey=False, dial=False, timed_laps=None, thermal=False,
               workshop=False):
    """Reconcile a receipt with the sealed plan. No game is executed by this check."""
    check(type(view) is dict, "CHANGED")
    if any("holdSecond" in step for step in plan.get("steps", [])):
        from helmet_heating import pause_pointer

        check(not (surface or touch or survey or dial or accents or thermal or timed_laps
                   or transition or workshop), "CHANGED")
        try:
            pause_pointer(plan)
        except ValueError:
            raise ValueError("CHANGED") from None
    if any("airStart" in step for step in plan.get("steps", [])):
        from helmet_airpress import ordinary

        check(not (surface or touch or survey or dial or accents or thermal or timed_laps
                   or transition or workshop), "CHANGED")
        try:
            ordinary(plan)
        except ValueError:
            raise ValueError("CHANGED") from None
    if workshop:
        import helmet_workshop_route

        check(workshop is True and not (surface or touch or survey or dial or accents
              or thermal or timed_laps or transition), "CHANGED")
        helmet_workshop_route.modes(plan)
    inline = {}
    if (any("sceneMs" in step or "sceneFrames" in step for step in plan.get("steps", []))
            or (type(transition) is dict and "wash" in transition)):
        check(touch is True and not (surface or survey or accents or dial), "CHANGED")
        try:
            inline, _ = browser.scene_route(plan, transition)
        except (ValueError, KeyError, TypeError):
            raise ValueError("CHANGED") from None
    elif len(plan.get("steps", [])) > 60 and not survey:
        check(touch is True and not surface and not accents, "CHANGED")
        try:
            browser.check_return_plan(plan, transition)
        except (ValueError, KeyError, TypeError):
            raise ValueError("CHANGED") from None
    if any("question" in s for s in plan.get("steps", [])):
        check(survey is True and not (surface or touch or accents), "CHANGED")
        try:
            browser.validate_plan(plan, survey=True)
        except ValueError:
            raise ValueError("CHANGED") from None
    stories = survey is True and any(s.get("action") == "wheel" for s in plan.get("steps", []))
    if stories:
        check(not (surface or touch or accents or dial), "CHANGED")
        try:
            browser.validate_plan(plan, survey=True)
        except (ValueError, TypeError, KeyError):
            raise ValueError("CHANGED") from None
    if type(view.get("code")) is str and view["code"].startswith("STORY_"):
        index = view.get("failedStep")
        check(
            stories and view.get("ok") is False
            and set(view) == {"ok", "code", "failedStep", "failedAction", "failedPhase"}
            and type(index) is int and 55 <= index <= len(plan["steps"]) - 3
            and view["failedAction"] == plan["steps"][index-1]["action"] == "wheel"
            and (view["code"], view["failedPhase"]) in (
                ("STORY_TARGET", "CHECK"), ("STORY_POSITION", "CHECK"),
                ("STORY_POSITION", "CAPTURE"),
            ), "CHANGED",
        )
        return
    transfers = {}
    if any("observeMs" in step for step in plan.get("steps", [])):
        check(touch and not (surface or survey or dial) and len(plan["steps"]) == 71, "CHANGED")
    if "dialKeys" in plan or any("focus" in step for step in plan.get("steps", [])):
        check(not surface and not touch, "CHANGED")
        try:
            browser.validate_plan(plan, dial=dial, survey=survey)
            if "dialKeys" in plan:
                from helmet_dial_keys import route

                check(dial is True and not (survey or accents), "CHANGED")
                transfers = route(plan["steps"])
        except ValueError:
            raise ValueError("CHANGED") from None
    if "bootstrapReplace" in plan:
        check(plan["bootstrapReplace"] is True and plan.get("subdirectory") is True
              and not (surface or touch or accents), "CHANGED")
    if "bootstrapFragment" in plan:
        from helmet_bootstrap import valid_fragment

        check(plan.get("bootstrapReplace") is True and valid_fragment(plan["bootstrapFragment"]),
              "CHANGED")
    cooling = any(step.get("action") == "cool" or step.get("takeover") is True
                  for step in plan.get("steps", []))
    if cooling:
        check(thermal is True and surface is True and not touch, "CHANGED")
    if cooling or any("settleReadout" in step for step in plan.get("steps", [])):
        check(surface and not touch, "CHANGED")
        try:
            browser.validate_plan(plan, numeric_surface=True, thermal=thermal)
        except ValueError:
            raise ValueError("CHANGED") from None
    if timed_laps is True:
        check(len(inline) == 18, "CHANGED")
    if view.get("code") == "CANVAS_SCENE_TIMEOUT" and set(view) != {"ok", "code"}:
        index = view.get("failedStep")
        check(touch is True and not (surface or accents or survey or dial)
              and type(transition) is dict and transition and view.get("ok") is False
              and set(view) == {"ok", "code", "failedStep", "failedAction", "failedPhase",
                                "timeoutSource"}
              and type(index) is int and 1 <= index <= len(plan["steps"])
              and view["failedAction"] == plan["steps"][index-1]["action"] == "assert"
              and "sceneFrames" in plan["steps"][index-1] and view["failedPhase"] == "SCENE"
              and view["timeoutSource"] in ("SCENE", "VIEW"), "CHANGED")
        return
    if view.get("code") == "CANVAS_INPUT_TIMEOUT" and (
            timed_laps is True or set(view) != {"ok", "code"}):
        index = view.get("failedStep")
        action = view.get("failedAction")
        phase = view.get("failedPhase")
        check(
            touch is True and not (surface or accents or survey or dial)
            and type(transition) is dict and transition and view.get("ok") is False
            and set(view) == {"ok", "code", "failedStep", "failedAction", "failedPhase",
                              "timeoutSource"}
            and type(index) is int and 1 <= index <= len(plan["steps"])
            and action in ("click", "drag") and action == plan["steps"][index-1]["action"]
            and (phase in ("ARM", "CHECK", "DISPATCH", "SETTLE")
                 or (phase == "INLINE_BEFORE" and index-1 in inline))
            and view["timeoutSource"] in ("INPUT", "VIEW"), "CHANGED",
        )
        return
    if view.get("code") == "CANVAS_CAPTURE_TIMEOUT" and set(view) != {"ok", "code"}:
        index = view.get("failedStep")
        action = view.get("failedAction")
        check(
            touch is True and not (surface or accents or survey or dial)
            and type(transition) is dict and transition and view.get("ok") is False
            and set(view) == {"ok", "code", "failedStep", "failedAction", "failedPhase",
                              "timeoutSource"}
            and type(index) is int and 0 <= index <= len(plan["steps"])
            and (action == "initial" if index == 0 else
                 action in ("click", "drag", "assert", "wait")
                 and action == plan["steps"][index-1]["action"])
            and view["failedPhase"] == "CAPTURE" and view["timeoutSource"] in ("FRAME", "VIEW"),
            "CHANGED",
        )
        return
    if view.get("code") == "SCENE_TRANSITION" and set(view) != {"ok", "code"}:
        # This is only the point at which the host detected the refusal. It
        # carries no gameplay evidence, even for earlier steps in the plan.
        index = view.get("failedStep")
        action = view.get("failedAction")
        phase = view.get("failedPhase")
        check(
            touch is True and not surface and transition and view.get("ok") is False
            and set(view) == {"ok", "code", "failedStep", "failedAction", "failedPhase"}
            and type(index) is int and 1 <= index <= len(plan["steps"])
            and action in ("click", "drag", "assert", "wait")
            and action == plan["steps"][index-1]["action"]
            and (phase in ("CHECK", "CAPTURE") or
                 (action == "assert" and phase in ("POST_CAPTURE", "TRANSITION"))),
            "CHANGED",
        )
        return
    if view.get("ok") is False and set(view) == {"ok", "code"}:
        check(type(view["code"]) is str and re.fullmatch("[A-Z_]{2,48}", view["code"]), "CHANGED")
        if view["code"].startswith("WORKSHOP_"):
            check(workshop and view["code"] in {
                "WORKSHOP_LAYOUT", "WORKSHOP_UNSTABLE", "WORKSHOP_STATE", "WORKSHOP_TIMEOUT",
                "WORKSHOP_ROUTE"
            }, "CHANGED")
        if view["code"].startswith("COOLING_"):
            check(cooling and view["code"] in {
                "COOLING_START", "COOLING_READOUT", "COOLING_UNSTABLE", "COOLING_TIMEOUT"
            }, "CHANGED")
        check(view["code"] != "READOUT_CHANGED" or (surface and not touch), "CHANGED")
        check(view["code"] != "READOUT_TIMEOUT", "CHANGED")
        check(view["code"] != "FOCUS", "CHANGED")
        check(view["code"] != "BOOTSTRAP_MISSING" or plan.get("bootstrapReplace"), "CHANGED")
        check(view["code"] != "SUBDIRECTORY_ESCAPE" or plan.get("subdirectory") is True, "CHANGED")
        if view["code"].startswith("POLICY_"):
            from helmet_policy import BOOT_CODES, CODES

            check(view["code"] not in BOOT_CODES or plan.get("bootstrapReplace") is True, "CHANGED")

            check(plan.get("subdirectory") is True and view["code"] in CODES | {
                "POLICY_ENTRY", "POLICY_GUARD", "POLICY_REQUEST", "POLICY_RESOURCE",
                "POLICY_EXTERNAL", "POLICY_DIALOG", "POLICY_SOCKET", "POLICY_WINDOW",
                "POLICY_POPUP", "POLICY_DOWNLOAD", "POLICY_FILECHOOSER", "POLICY_FRAMEATTACHED",
                "POLICY_WORKER",
            }, "CHANGED")
        return
    count = evidence_length(view, plan, surface=surface and not touch,
                            transition=transition if touch else False, workshop=workshop)
    steps, frames = view.get("steps"), view.get("sha256")
    check(
        type(steps) is list and len(steps) == count
        and type(frames) is list and len(frames) == count + 1
        and all(type(d) is str and HEX.fullmatch(d) for d in frames),
        "CHANGED",
    )
    actions = assertions = transitions = 0
    resuming = False
    for i, result in enumerate(steps):
        check(type(result) is dict, "CHANGED")
        spec = plan["steps"][i]
        kind = spec["action"]
        expected = dict(action=kind, changed=frames[i] != frames[i + 1])
        if kind == "assert":
            if "observeMs" in spec or "sceneMs" in spec:
                elapsed = result.get("observedMs")
                hold = spec.get("sceneMs", spec.get("observeMs"))
                if "sceneFrames" in spec:
                    sample = dict(elapsedMs=elapsed, frames=result.get("observedFrames"))
                    check(browser.valid_scene_wait(sample, spec), "CHANGED")
                    expected["observedFrames"] = sample["frames"]
                else:
                    check(type(elapsed) is int and hold <= elapsed <= hold + 3000, "CHANGED")
                expected["observedMs"] = elapsed
            assertions += 1
            observed = result.get("transition")
            check(type(observed) is bool and (observed or not spec.get("transition"))
                  and (not observed or actions > 0), "CHANGED")
            if spec.get("textTransition") or "replacedFromSha256" in spec:
                check(not observed, "CHANGED")
            expected["transition"] = observed
            transitions += observed
            if "textSha256" in spec:
                expected["textMatched"] = True
            if spec.get("textTransition"):
                expected["textTransition"] = True
            if "replacedFromSha256" in spec:
                expected["textReplaced"] = True
        elif kind == "cool":
            import helmet_cooling

            sample = result.get("coolingWait")
            resuming = spec.get("resume", False)
            check(cooling and helmet_cooling.valid(
                sample, floor=spec.get("floor", False), resume=resuming,
            ) is True, "CHANGED")
            expected["coolingWait"] = sample
        elif kind != "wait":
            actions += 1
            if spec.get("airStart") is True:
                expected.update(shortKey=True, airStart=True)
            if spec.get("holdSecond") is True:
                expected["holdSecond"] = True
            if spec.get("takeover") is True:
                import helmet_cooling

                sample = result.get("takeoverWait")
                check(cooling and helmet_cooling.valid_takeover(
                    sample, ceiling=spec.get("ceiling", False)), "CHANGED")
                expected["takeoverWait"] = sample
                resuming = True
            if i in inline:
                expected.update(inlineReading=True, textMatched=True, textTransition=True)
            if survey and kind == "wheel":
                from helmet_survey import story_mark

                expected["storyScroll"] = story_mark(plan["steps"], i)
            if "question" in spec:
                expected.update(trusted=True, deckMatched=True)
            if "focus" in spec:
                expected["focusMatched"] = True
                if i in transfers:
                    expected["focusTransferred"] = True
                if spec["key"] != "Tab":
                    expected["activated"] = True
            if spec.get("settleReadout"):
                if kind == "key":
                    expected.update(trusted=True, knobMatched=True)
                    if spec.get("atLimit") is True:
                        expected["atLimit"] = True
                wait = result.get("readoutWait")
                check(browser.valid_readout_wait(wait, thermal=thermal,
                                                 cold=browser.cold_limit(spec),
                                                 matched="thermalTarget" in spec), "CHANGED")
                expected["readoutWait"] = wait
                if resuming and kind == "up":
                    expected["resumed"] = True
            if kind in ("keydown", "keyup"):
                expected["trusted"] = True
            if kind == "keyup":
                held = result.get("heldMs")
                check(type(held) is int and 0 < held <= browser._SPLIT_MS, "CHANGED")
                expected["heldMs"] = held
        check(canonical(expected) == canonical(result), "CHANGED")

    summary = dict(
        ok=view["ok"], accepted=False, origin="offline-https",
        viewport={k: plan[k] for k in ("width", "height")},
        actions=actions, assertions=assertions, transitions=transitions,
        frames=count + 1, steps=steps, sha256=frames,
    )
    if count >= 3 and ("airStart" in plan["steps"][2] or "holdSecond" in plan["steps"][2]):
        summary["inputActions"] = actions + 1
    if view["ok"] is False:
        for key in ("partial", "failedAction", "failedStep", "failedPhase", "code"):
            summary[key] = view[key]
    if "maskedOutput" in plan:
        summary["outputMasked"] = True
    if plan.get("subdirectory") is True:
        summary["subdirectory"] = True
        summary["mountSha256"] = browser.mount_digest(
            summary["viewport"], plan["steps"], frames, bootstrap=plan.get("bootstrapReplace"),
            fragment=plan.get("bootstrapFragment"),
        )
        if plan.get("bootstrapReplace"):
            summary["bootstrapReplace"] = True
        if "bootstrapFragment" in plan:
            summary["bootstrapFragment"] = True
    if surface or touch:
        import helmet_stage

        protocol = "touch" if touch else "surface"
        rows = view.get(protocol+"Frames")
        helmet_stage.check_rows(rows, plan["steps"][:count], touch,
                                transition=transition, complete=view["ok"])
        if inline:
            # A partial receipt must never include the failing input's screenshot.
            claimed = [i for i in inline if i < count]
            check(all(rows[i+1]["hits"] == inline[i] and rows[i+1]["changed"] is True
                      for i in claimed), "CHANGED")
            summary["inlineAssertions"] = len(claimed)
            # Pre-T66 seals have neither the budget marker nor elapsed values.
            if view["ok"] and (timed_laps is True or (timed_laps is None and "lapMs" in view)):
                elapsed = view.get("lapMs")
                check(type(elapsed) is list and len(elapsed) == 2, "CHANGED")
                size = browser.timed_lap_steps(transition)
                for offset, ms in zip((0, size + 1), elapsed, strict=True):
                    end = rows[offset + size]
                    minimum = browser.lap_floor(steps[offset:offset + size], end,
                                                plan["steps"][offset:offset + size])
                    check(type(ms) is int and minimum <= ms <= browser.lap_budget(plan), "CHANGED")
                check(sum(elapsed) <= 2*browser.lap_budget(plan), "CHANGED")
                summary["lapMs"] = elapsed
        summary[protocol+"Frames"] = rows
        summary[protocol] = helmet_stage.summary(rows, touch)
    if workshop:
        rows = view.get("workshopFrames")
        check(type(rows) is list and len(rows) == len(frames), "CHANGED")
        try:
            valid = helmet_workshop_route.verify(plan, rows, complete=view["ok"])
        except (ValueError, TypeError, KeyError):
            raise ValueError("CHANGED") from None
        check(valid is view["ok"], "CHANGED")
        summary["workshopFrames"] = rows
    if "readability" in plan:
        groups = plan["readability"]
        browser.validate_groups(groups)
        check(browser.valid_readability(view.get("readability"), groups), "CHANGED")
        summary["readability"] = view["readability"]
        if accents:
            rows = view.get("accentFrames")
            check(type(rows) is list and len(rows) == len(frames), "CHANGED")
            traces = type(accents) is dict and "trace" in accents
            totals = browser.accent_summary(rows, groups[5][1], traces)
            check(totals is not None, "CHANGED")
            summary.update(accents=totals, accentFrames=rows)
    if "geometry" in plan:
        digest = view.get("geometrySha256")
        check(type(digest) is str and HEX.fullmatch(digest), "CHANGED")
        summary["geometrySha256"] = digest
    if inline or any(s.get("textTransition") for s in plan["steps"]):
        summary["textTransitions"] = sum("textTransition" in r for r in steps)
    if any("replacedFromSha256" in s for s in plan["steps"]):
        summary["textReplacements"] = sum("textReplaced" in r for r in steps)
    check(canonical(summary) == canonical(view), "CHANGED")


def package_summary(info, seal, size):
    req = info["request"]
    orders = req.get("orders", [])
    check(len(info["patches"]) == len(orders), "CHANGED")
    return dict(
        seal=seal, release=info["release"], sha256=info["zip"], bytes=size,
        files=len(info["files"]), orders=len(orders), localFiles=len(info["originals"]),
        sourceModules=len(info["modules"]), rightsVerified=False,
        unreviewedRights=len(info["files"]) - len(req.get("licenses", {})),
        scope="dial" if "dial" in req else "survey" if "survey" in req else
        "track" if "runner" in req else
        "workshop" if "workshop" in req else
        "touch" if "touch" in req else
        "surface" if "surface" in req else
        "adaptation" if "fit" in req else "desktop" if orders else "baseline",
        accepted=False, submitted=False,
        modelCalls=0, device=False,
    )


def observation_report(common, views, geometry, control_views=None):
    common = common.copy()
    ok = all(row["ok"] for row in views)
    if ok and common.get("scope") in {"surface", "touch"}:
        import helmet_stage

        field = common["scope"]+"Frames"
        ends = [end for row in views for end in helmet_stage.round_ends(row[field])]
        if any(not end["pixels"]["nonUniform"] for end in ends):
            common.update(code="SURFACE_FLAT")
            ok = False
        elif any(not end["ready"] for end in ends):
            common.update(code="SURFACE_NOT_READY")
            ok = False
    if geometry is not None:
        common["geometryMatch"] = ok and [v.get("geometrySha256") for v in views] == geometry
        if ok and not common["geometryMatch"]:
            common["code"] = "LAYOUT_CHANGED"
            ok = False
    if ok and any(
        value for v in views for row in v.get("readability", [])
        for name, value in row.items() if name != "count"
    ):
        common["code"] = "READABILITY"
        ok = False
    if ok and any(
        not row["marks"] or not row["notices"] or row["oval"] or row["clipped"] or row["overlap"]
        or row.get("traces") == 0
        for v in views if (row := v.get("accents")) is not None
    ):
        common["code"] = "ACCENTS"
        ok = False
    if ok and control_views is not None:
        # Explicit claims already fail during the run. Preserve any additional
        # observed change that the original established at a specific step.
        if any(
            old.get(field) and new.get(field) is not True
            for base, fitted in zip(control_views, views, strict=True)
            for old, new in zip(base["steps"], fitted["steps"], strict=True)
            for field in ("transition", "textTransition", "textReplaced")
        ):
            common["code"] = "INPUT_CHANGED"
            ok = False
    infrastructure = any(
        row.get("code")
        in {"RUNNER", "BROWSER", "CLOSE_TIMEOUT", "TIMEOUT", "DEPENDENCY", "SCREENSHOT", "MONITOR",
            "READABILITY_TIMEOUT", "READABILITY_INCOMPLETE"}
        or row.get("code") in {"CONTEXT_CLOSE_TIMEOUT", "READOUT_CHANGED", "READOUT_TIMEOUT",
                               "COOLING_TIMEOUT"}
        or re.fullmatch(r"CANVAS_[A-Z_]+_TIMEOUT", row.get("code", ""))
        for row in views
    )
    complete = len(views) == 2 and all(
        v.get("actions") and (
            v.get("transitions") or v.get("textTransitions") or v.get("textReplacements")
        ) for v in views
    )
    return {
        **common,
        "status": "observed" if ok else "blocked",
        "views": views,
        "next": "CHECK_HOST"
        if infrastructure
        else "REWORK"
        if not ok
        else "REVIEW_PHYSICS"
        if common.get("scope") == "track"
        else "REVIEW_SCENE"
        if common.get("scope") in {"surface", "touch"}
        else "VERIFY_DESKTOP"
        if not complete
        else "REVIEW_GAMEPLAY_ART_RIGHTS",
        "executed": True,
    }


def audit(store, key, seal, *, current_release=None):
    require_hash(seal)
    folder = lab.private(lab.private(lab.private(store / "helmet") / "runs") / seal)
    info = lab.read(folder / "manifest.json", 16_000_000)
    check(sha(canonical(info)) == seal and info["project"] == key, "CHANGED")
    if "plane" in info["request"].get("modules", {}):
        req = info["request"]
        validate(req)
        spec, factory = req["modules"], req["factory"]
        check("confirm" not in req and info["patches"] == []
              and info["modules"].get(spec["scene"]) == spec["plane"]["sceneSha256"]
              and info["originals"] == {"maoe-factory.js": factory["sha256"], **factory["notices"]}
              and set(info["files"]) == {*info["originals"], "maoe-core.js", "maoe-surface.js",
                                         "index.html"}
              and all(info["files"][k] == v for k, v in factory["notices"].items()), "CHANGED")
    if "dial" in info["request"]:
        import helmet_dial

        dial_req = info["request"]
        validate(dial_req)
        check("confirm" not in dial_req and info["originals"] == {} and info["patches"] == []
              and info["modules"] == {dial_req["modules"]["entry"]: dial_req["dial"]["coreSha256"]}
              and set(info["files"]) == helmet_dial.ARCHIVE, "CHANGED")
    supplemental = extra_grid(info["request"]["plans"])
    if supplemental and "dial" not in info["request"] and "surface" not in info["request"]:
        req = info["request"]
        validate(req)
        if "survey" in req:
            check("confirm" not in req and info["originals"] == {} and info["patches"] == []
                  and info["modules"] == {req["modules"]["entry"]: req["survey"]["coreSha256"]}
                  and set(info["files"]) == {
                      "index.html", "maoe-core.js", "maoe-data.js", "maoe-deck.js"
                  }, "CHANGED")
        else:
            check(info["patches"] == [] and info["modules"] == {}, "CHANGED")
    if "transition" in info["request"].get("touch", {}) or "survey" in info["request"]:
        validate(info["request"])
    if any("bootstrapReplace" in plan or "bootstrapFragment" in plan
           for plan in info["request"]["plans"]):
        # Preserve the source-only scope and route agreement across both viewports.
        validate(info["request"])
    session = observation_key(key, info["release"], info["zip"], info["request"]["plans"],
                              survey="survey" in info["request"])
    reserved = lab.private(store / "helmet" / "observations") / session
    check(regular(reserved, 64) == seal.encode(), "CHANGED")
    report = lab.read(folder / "report.json", 262144)
    blob = regular(folder / "game.zip", archive.MAX_ZIP)
    check(sha(blob) == info["zip"], "CHANGED")
    files = archive.verify_package(blob)
    check(fingerprint(files) == info["files"], "CHANGED")
    req = info["request"]
    if "runner" in req:
        import helmet_physics_inputs
        import helmet_track

        validate(req)
        spec = helmet_track.spec(req)
        check("confirm" not in req and info["patches"] == [] and info["modules"] == spec["sha256"]
              and info["originals"] == helmet_physics_inputs._bindings(spec)
              and set(files) == {"index.html", "maoe-track.js", "maoe-core.js"}
              and info["files"]["maoe-core.js"] == spec["expected"], "CHANGED")
        if info["release"] == current_release:
            page, code = helmet_track.assets(req)
            body, _ = markup.adapt(page.decode(), set(files),
                                   ["maoe-core.js", "maoe-track.js"], False, {})
            check(files["maoe-track.js"] == code and files["index.html"] == body.encode(),
                  "CHANGED")
    if ("workshop" in req or "decor" in req.get("modules", {}).get("plane", {})
            or (supplemental and "surface" in req)):
        validate(req)
        spec, factory = req["modules"], req["factory"]
        notices = factory["notices"]
        workshop = "workshop" in req
        adapter = "maoe-workshop.js" if workshop else "maoe-surface.js"
        check("confirm" not in req and info["patches"] == []
              and info["originals"] == {"maoe-factory.js": factory["sha256"], **notices}
              and {spec["entry"], spec["scene"]} <= set(info["modules"])
              and set(files) == {*info["originals"], "maoe-core.js", adapter, "index.html"}
              and all(info["files"][k] == v for k, v in notices.items()), "CHANGED")
        # Only the owning release can recreate the exact generated files.
        if info["release"] == current_release:
            if workshop:
                import helmet_workbench
                import helmet_workshop_page

                page = helmet_workshop_page.page(req["workshop"])
                script = helmet_workbench.adapter(req["workshop"])
            else:
                import helmet_stage

                page = helmet_stage.markup(req["surface"])
                script = helmet_stage.surface_script(req)
            rendered, _ = markup.adapt(page.decode(), set(files),
                                       ["maoe-factory.js", "maoe-core.js", adapter], False, {})
            check(files[adapter] == script and files["index.html"] == rendered.encode(), "CHANGED")
    check(("relocation" in info) == ("preload" in info["request"]), "CHANGED")
    if "relocation" in info:
        import helmet_preload

        req = info["request"]
        validate(req)
        check(not info["patches"] and not info["modules"], "CHANGED")
        restored = helmet_preload.reverse(files, req["preload"], info["relocation"])
        check(fingerprint(restored) == info["originals"], "CHANGED")
        rebuilt = {}
        check(combine(restored, [], req, relocation=rebuilt) == files
              and rebuilt == info["relocation"] and archive.package(files) == blob, "CHANGED")
    fitted = fit_base(store, info, files) if "fit" in info["request"] else None
    views = report.get("views")
    plans = info["request"]["plans"]
    check(type(views) is list and len(views) == len(plans), "CHANGED")
    timed_laps = "lapLimitMs" in info
    if "drain" in info["request"].get("touch", {}).get("transition", {}):
        check(timed_laps, "CHANGED")
    if timed_laps:
        check(len(plans) == 2 and all(browser.compact_laps(p, info["request"].get("touch"))
                                      for p in plans)
              and canonical(info["lapLimitMs"]) == canonical(browser.lap_marker(plans)), "CHANGED")
    expected_frames = set()
    for n, (view, plan) in enumerate(zip(views, plans)):
        req = info["request"]
        protocol = "touch" if "touch" in req else "surface"
        scene = req.get(protocol)
        check_view(view, plan, req.get("fit", {}).get("accents"), "surface" in req, "touch" in req,
                   transition=req.get("touch", {}).get("transition", False), survey="survey" in req,
                   dial="dial" in req, timed_laps=timed_laps,
                   thermal="thermal" in req.get("surface", {}), workshop="workshopProof" in req)
        for i, expected in enumerate(view.get("sha256", [])):
            name = f"view-{n}-{i:02}.png"
            expected_frames.add(name)
            data = regular(folder / name, 10_000_000)
            if scene is not None:
                import helmet_pixels

                measured = helmet_pixels.sample(data, plan["width"], plan["height"], scene)
                check(measured == view[protocol+"Frames"][i]["pixels"], "CHANGED")
            check(
                sha(data) == expected and data.startswith(b"\x89PNG\r\n\x1a\n")
                and int.from_bytes(data[16:20], "big") == plan["width"]
                and int.from_bytes(data[20:24], "big") == plan["height"],
                "CHANGED",
            )
    check({p.name for p in folder.glob("view-*.png")} == expected_frames, "CHANGED")
    check(regular(folder / "receipt.sha256", 64) == sha(canonical(report)).encode(), "CHANGED")
    control = None
    if "paint" in info["request"]:
        prior = info["request"]["previous"]
        require_hash(prior)
        # Exactly one hop. An overlay cannot become its own control sample.
        parent = lab.read(lab.private(folder.parent / prior) / "manifest.json", 16_000_000)
        check(prior != seal and sha(canonical(parent)) == prior
              and "paint" not in parent["request"], "CHANGED")
        control = paint_base(store, info["request"], key, info["release"],
                             info["originals"], info["binding"])
    expected = observation_report(package_summary(info, seal, len(blob)), views, control, fitted)
    check(canonical(report) == canonical(expected), "CHANGED")
    return {**report, "readOnly": True, "verified": True, "accepted": False}


def fit_base(store, info, files):
    """An adaptation must be precisely one stylesheet away from its measured original."""
    req = info["request"]
    fit.validate_request(req)
    seal = req["previous"]
    require_hash(seal)
    root = lab.private(lab.private(store / "helmet") / "runs")
    base = lab.read(lab.private(root / seal) / "manifest.json", 16_000_000)
    omit = {"previous", "issues", "orders"}
    check(
        sha(canonical(base)) == seal and not base["patches"] and not info["patches"]
        and not base["request"].get("orders")
        and all(base[k] == info[k] for k in ("project", "binding", "release", "originals"))
        and canonical({k: v for k, v in base["request"].items() if k not in omit})
        == canonical({k: v for k, v in req.items() if k not in omit and k != "fit"}),
        "FIT_BASE",
    )
    original = files.copy()
    check(original.pop(fit.FILE, None) == fit.sheet(req["fit"]), "FIT_BASE")
    html = original["index.html"].decode()
    clean = html.replace(fit.LINK, "", 1)
    original["index.html"] = clean.encode()
    check(fit.attach(clean, req["fit"]) == html and fingerprint(original) == base["files"],
          "FIT_BASE")
    baseline = audit(store, info["project"], seal)
    check(
        baseline["scope"] == "baseline" and baseline.get("code") == "READABILITY"
        and baseline["status"] == "blocked"
        and all(v["ok"] and v["actions"] and v["assertions"] and (
            v["transitions"] or v.get("textTransitions") or v.get("textReplacements")
        ) for v in baseline["views"]),
        "FIT_BASE",
    )
    return baseline["views"]


def paint_base(store, req, key, release, originals, binding):
    """Compare like for like. The source, plans and local adaptation must not change."""
    seal = req["previous"]
    require_hash(seal)
    root = lab.private(lab.private(store / "helmet") / "runs")
    info = lab.read(lab.private(root / seal) / "manifest.json", 16_000_000)
    check(sha(canonical(info)) == seal and "paint" not in info["request"], "PAINT_BASE")
    baseline = audit(store, key, seal)
    common = {k: v for k, v in req.items() if k not in {"paint", "previous", "issues", "orders"}}
    check(
        sha(canonical(info)) == seal and info["release"] == release
        and info["binding"] == binding and info["originals"] == originals
        and not info["patches"] and not info["request"].get("orders")
        and canonical({k: v for k, v in info["request"].items()
                       if k not in {"orders", "previous", "issues"}})
        == canonical(common)
        and baseline["status"] == "observed" and baseline["scope"] == "baseline"
        and all(v["ok"] and v["actions"] and v["assertions"] for v in baseline["views"]),
        "PAINT_BASE",
    )
    return [v["geometrySha256"] for v in baseline["views"]]


def handoff(store, key, release, request, bind, guard, observe=None):
    validate(request)
    req = request.copy()
    confirm = req.pop("confirm", None)
    if "previous" in req and "paint" not in req and "fit" not in req:
        check(audit(store, key, req["previous"])["scope"] not in {"survey", "dial"}, "SCOPE")
    guard()
    snapshot = bind(False)
    if "survey" in req or "dial" in req or extra_grid(req["plans"]):
        check(snapshot["patches"] == [], "SCOPE")
    original = inputs(store, req.get("source"))
    patches = snapshot["patches"]
    geometry = None
    if "paint" in req:
        geometry = paint_base(store, req, key, release, fingerprint(original), snapshot["binding"])
    if "runner" in req:
        import helmet_physics_inputs
        import helmet_track

        pins = helmet_track.spec(req)
        modules, core = pins["sha256"], helmet_physics_inputs.compile_pinned(store, pins)
    else:
        modules, core = compile_modules(store, req, original)
    projected = project_data(store, req, original)
    relocation = {}
    files = combine(original, patches, req, core, projected, relocation=relocation)
    blob = archive.package(files)
    manifest = dict(
        schema=1,
        project=key,
        release=release,
        request=req,
        zip=sha(blob),
        binding=snapshot["binding"],
        originals=fingerprint(original),
        modules=modules,
        patches=[p["frame"] for p in patches],
        files=fingerprint(files),
    )
    if "preload" in req:
        check(len(relocation) == 2, "PRELOAD_PROOF")
        manifest["relocation"] = relocation
    if "touch" in req and all(browser.compact_laps(p, req["touch"]) for p in req["plans"]):
        manifest["lapLimitMs"] = browser.lap_marker(req["plans"])
    check(len(canonical(manifest)) <= 16_000_000, "LIMIT")
    fitted = fit_base(store, manifest, files) if "fit" in req else None
    seal = sha(canonical(manifest))
    common = package_summary(manifest, seal, len(blob))
    guard()
    if not confirm:
        return {**common, "status": "preview", "executed": False}
    check(seal == confirm, "APPROVAL")
    root = store / "helmet"
    path = root / "runs" / seal
    session = observation_key(key, release, manifest["zip"], req["plans"], survey="survey" in req)
    claim = root / "observations" / session
    check(not os.path.lexists(path) and not os.path.lexists(claim), "ALREADY_STARTED")
    check(bind(True) == snapshot, "CHANGED")

    def recheck():
        guard()
        if fitted is not None:
            check(fit_base(store, manifest, files) == fitted, "CHANGED")
        if geometry is not None:
            comparison = paint_base(
                store, req, key, release, manifest["originals"], snapshot["binding"]
            )
            check(comparison == geometry, "CHANGED")
        check(
            fingerprint(inputs(store, req.get("source"))) == manifest["originals"]
            and project_data(store, req, original) == projected
            and ((helmet_physics_inputs.compile_pinned(store, pins) == core)
                 if "runner" in req else compile_modules(store, req, original) == (modules, core))
            and bind(False) == snapshot,
            "CHANGED",
        )

    recheck()
    lab.private(lab.private(root, True) / "runs", True)
    lab.private(root / "observations", True)
    save(claim, seal.encode())
    path.mkdir(mode=0o700)
    identity = path.stat()
    save(path / "manifest.json", canonical(manifest))
    save(path / "game.zip", blob)
    verified = archive.verify_package(blob)
    check(verified == files, "CHANGED")
    views = []
    from helmet_frame_store import FrameStore

    with FrameStore(path) as writer:
        for n, plan in enumerate(req["plans"]):
            if n:
                # Closed browser callbacks can keep the observation stack
                # alive through reference cycles even after dropping frames.
                gc.collect()
                recheck()
            try:
                report, frames = (
                    browser.observe_desktop(
                        verified, plan, evidence=True,
                        accents=req.get("fit", {}).get("accents"),
                        surface=req.get("surface", req.get("touch")),
                        bootstrap_replace=plan.get("bootstrapReplace", False),
                        survey="survey" in req, dial="dial" in req,
                        **({"workshop": True} if "workshopProof" in req else {}),
                    )
                    if observe is None else observe(verified, plan)
                )
                if "surface" in req or "touch" in req or plan.get("subdirectory"):
                    check_view(
                        report, plan, accents=req.get("fit", {}).get("accents"),
                        surface="surface" in req, touch="touch" in req,
                        thermal="thermal" in req.get("surface", {}),
                        transition=req.get("touch", {}).get("transition", False),
                        survey="survey" in req, dial="dial" in req,
                        timed_laps="lapLimitMs" in manifest,
                        workshop="workshopProof" in req,
                    )
            except ValueError as exc:
                # Validation may fail after the observer returned a full view.
                frames = None
                views.append(dict(ok=False, code=reason(exc)))
                continue
            if (
                ("touch" in req and report.get("code") in (
                    "SCENE_TRANSITION", "CANVAS_CAPTURE_TIMEOUT", "CANVAS_INPUT_TIMEOUT",
                    "CANVAS_SCENE_TIMEOUT",
                ))
                or ("thermal" in req.get("surface", {}) and
                    report.get("code", "").startswith("COOLING_"))
                or ("survey" in req and report.get("code") in ("STORY_POSITION", "STORY_TARGET"))
            ):
                check(report["ok"] is False and frames == [], "EVIDENCE")
                views.append(report)
                continue
            count = evidence_length(report, plan, surface="surface" in req,
                                    transition=req.get("touch", {}).get("transition", False),
                                    workshop="workshopProof" in req)
            check(
                report["accepted"] is False
                and len(frames) == count + 1
                and [sha(data) for data in frames] == report["sha256"],
                "EVIDENCE",
            )
            views.append(report)
            for i in range(len(frames)):
                writer.write(path / f"view-{n}-{i:02}.png", frames[i])
            # The disk-backed writer retains only file identities. Drop the
            # previous PNGs before creating the next browser or auditing.
            del frames
        writer.check_folder()
    gc.collect()
    recheck()
    check(os.path.samestat(path.stat(), identity), "CHANGED")
    reply = observation_report(common, views, geometry, fitted)
    save(path / "report.json", canonical(reply))
    if "survey" in req:
        guard()
    save(path / "receipt.sha256", sha(canonical(reply)).encode())
    return {**audit(store, key, seal, current_release=release), "readOnly": False, "current": True}


def observation_key(key, release, artifact, plans, *, survey=False):
    """Changing notes, local paths or provenance must not duplicate an identical input run."""
    normalized = []
    for row in sorted(plans, key=lambda x: x["width"]):
        steps = []
        for step in row["steps"]:
            clean = dict(step)
            kind = clean["action"]
            if kind == "wait":
                clean.setdefault("ms", 3000)
            if kind == "assert":
                clean.setdefault("visible", True)
            if kind == "key":
                clean.setdefault("ms", 50)
            if kind == "wheel":
                clean.setdefault("deltaX", 0)
            steps.append(clean)
        if survey:
            steps = [s for s in steps if s["action"] not in {"wait", "assert"}]
            normalized.append(dict(width=row["width"], height=row["height"], steps=steps))
        else:
            normalized.append(dict(row, steps=steps))
    return sha(canonical([key, release, artifact, normalized]))


@contextlib.contextmanager
def controller_session(key, release, *, survey=False, folio=False):
    """Keep the same release, identity and exclusion checks for offline tools."""
    check(not (survey and folio), "SCOPE")
    with fc.local_git(), contextlib.ExitStack() as stack:
        folder, tool, home, record = lab.binding(key)
        store = lab.private(home / ".maoe-independent")
        stack.enter_context(lab.lock(folder))
        stack.enter_context(lab.project_lock(record["identity"]))
        held = None

        def guard():
            nonlocal held
            lab.installed_release(release)
            lab.verified_tool(tool, record, release)
            check(lab.binding(key)[3] == record and lab.linked(key, record), "CHANGED")
            if not (survey or folio):
                registry.idle(store, False, preserve=True)
                return
            if folio:
                snapshot = registry.idle(store, False, preserve=True, folio_only=True)
                check(len(snapshot) <= 1, "OPEN_ORDER")
            else:
                snapshot = registry.idle(store, False, preserve=True, survey_only=True)
            if held is None:
                held = snapshot
            check(snapshot == held, "CHANGED")

        guard()
        def pipe(orders, online):
            if not (survey or folio):
                return controller_pipe(key, home, record, orders, online)
            check(orders == [], "SCOPE")
            guard()
            proof = controller_pipe(key, home, record, [], online)
            guard()
            check(proof["patches"] == [], "SCOPE")
            domain = "folio-v1" if folio else "survey-v1"
            return dict(binding=sha(canonical([domain, proof["binding"], held])), patches=[])

        yield store, guard, pipe


def execute(key, release, req):
    survey = type(req) is dict and any(k in req for k in ("survey", "surveyAudit", "surveySources"))
    sources = type(req) is dict and set(req) in ({"surveySources"}, {"sources"})
    if sources:
        action = "surveySources" if survey else "sources"
    else:
        action = "surveyAudit" if survey else "audit"
    auditing = type(req) is dict and set(req) == {action}
    if survey and not auditing:
        validate(req)
    with controller_session(key, release, survey=survey) as (store, guard, pipe):
        if auditing:
            seal = req[action]
            require_hash(seal)
            folder = lab.private(lab.private(lab.private(store / "helmet") / "runs") / seal)
            raw = regular(folder / "manifest.json", 16_000_000)
            history = json.loads(raw, object_pairs_hook=unique)
            check(sha(raw) == seal and canonical(history) == raw and history["project"] == key,
                  "CHANGED")
            check(("survey" in history["request"]) == survey, "SCOPE")
            if sources:
                import helmet_sources
                reply = helmet_sources.inventory(store, key, seal)
                # Inventory describes a sealed run, never a fresh build or a new rights grant.
                # For projected hosts, verify the current source pins and controller binding too.
                if (survey or "dial" in history["request"]) and history["release"] == release:
                    live = handoff(store, key, release, history["request"],
                                   lambda _: pipe([], False), guard)
                    check(live["seal"] == seal, "CHANGED")
                guard()
                return {**reply, "historicalRelease": history["release"] != release}
            reply = audit(store, key, seal, current_release=release)
            old = history["request"]

            def local(_):
                return pipe(old.get("orders", []), False)

            current = False
            if history["release"] == release:
                try:
                    live = handoff(store, key, release, old, local, guard)
                    current = live["seal"] == seal
                except (ValueError, OSError, subprocess.SubprocessError):
                    pass
            guard()
            if survey and history["release"] == release:
                check(current, "CHANGED")
            if not current:
                reply.update(status="historical", next="PREVIEW_DESKTOP")
            return {**reply, "current": current, "historicalRelease": history["release"] != release}

        def bind(online):
            return pipe(req.get("orders", []), online)

        return handoff(store, key, release, req, bind, guard)


def main(executor=execute):
    parser = argparse.ArgumentParser()
    parser.add_argument("project")
    parser.add_argument("--release", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        raw = sys.stdin.buffer.read(131073)
        check(len(raw) <= 131072)
        req = json.loads(raw.decode(), object_pairs_hook=unique)
        reply = executor(args.project, args.release, req)
        print(canonical(reply).decode())
        return 2 if reply["status"] == "blocked" else 0
    except Exception as exc:
        print(json.dumps(dict(status="blocked", accepted=False, code=reason(exc), submitted=False)))
        return 2


if __name__ == "__main__":
    sys.exit(main())
