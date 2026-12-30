"""Static input pins for the two-module physics probe. Never execute the linked script."""

import re
import subprocess
import unicodedata

import helmet as h


def _bindings(spec):
    # The caller validates the independent probe plan. Never forward it to the compiler.
    h.check(type(spec) is dict and set(spec) == {
        "source", "modules", "sha256", "expected", "plan"
    }, "PHYSICS_INPUT")
    modules = spec["modules"]
    h.check(type(modules) is dict and set(modules) == {
        "source", "entry", "scene", "aliases", "json"
    } and type(modules["aliases"]) is dict and not modules["aliases"], "PHYSICS_INPUT")
    for slug in (spec["source"], modules["source"]):
        h.check(type(slug) is str and h.SLUG.fullmatch(slug), "PHYSICS_INPUT")
    entry, scene = modules["entry"], modules["scene"]
    for path in (entry, scene):
        h.check(type(path) is str and len(path) <= 240 and path.endswith(".ts")
                and not path.endswith(".d.ts") and unicodedata.normalize("NFKC", path) == path
                and all(re.fullmatch(r"[\w@$-][\w@$. -]*", part) and part == part.strip()
                        and not h.archive.SENSITIVE.search(part) for part in path.split("/")),
                "PHYSICS_INPUT")
    pins, files = modules["json"], spec["sha256"]
    h.validate_json_pins(pins)
    h.check(len(pins) == 7 and type(files) is dict and len(files) == 9
            and files.keys() == pins.keys() | {entry, scene}
            and len({name.casefold() for name in files}) == 9, "PHYSICS_INPUT")
    h.require_hash(spec["expected"])
    for digest in files.values():
        h.require_hash(digest)

    exports, references, images = set(), {}, {}
    for name, pin in pins.items():
        h.check(pin["sha256"] == files[name], "PHYSICS_HASH")
        if "constant" in pin:
            rule = pin["constant"]
            h.check(rule["owner"] == scene and rule["name"] not in exports, "JSON_BINDING")
            exports.add(rule["name"])
        for ref, target in pin.get("images", {}).items():
            h.require_hash(ref)
            h.check(type(target) is dict and set(target) == {"path", "sha256"}, "DATA_MAP")
            path, digest = target["path"], target["sha256"]
            h.require_hash(digest)
            h.check(type(path) is str and path.rsplit(".", 1)[-1].lower() in {
                "png", "jpg", "jpeg", "webp", "gif", "avif",
            } and references.setdefault(ref, path) == path
                and images.setdefault(path, digest) == digest, "DATA_MAP")
    h.check(len(exports) == 6, "JSON_BINDING")
    h.check(len(images) == 16, "DATA_MAP")
    try:
        h.archive._names([("index.html", 1), *((path, 1) for path in images)])
    except (h.archive._RefusalError, UnicodeError):
        raise ValueError("DATA_PATH") from None
    return images


def validate(spec):
    _bindings(spec)


def _tree(store, branch, slug, pins):
    """Reject undeclared siblings before either generic directory reader runs."""
    root = h.lab.private(h.lab.private(h.lab.private(store / "helmet") / branch) / slug)
    children = {"": set()}
    for path in pins:
        parts = path.split("/")
        for i, part in enumerate(parts):
            children.setdefault("/".join(parts[:i]), set()).add(part)
    for name, allowed in children.items():
        folder = h.lab.private(root / name)
        found = set()
        for item in folder.iterdir():
            h.check(item.name in allowed, "PHYSICS_INPUT")
            found.add(item.name)
        h.check(found == allowed, "PHYSICS_INPUT")
    return root


def compile_pinned(store, spec) -> bytes:
    images = _bindings(spec)
    modules, pins = spec["modules"], spec["sha256"]
    try:
        root = _tree(store, "modules", modules["source"], pins)
        _tree(store, "incoming", spec["source"], images)
        remaining = 8_000_000
        for name, digest in pins.items():
            raw = h.regular(root / name, remaining)
            remaining -= len(raw)
            h.check(h.sha(raw) == digest, "PHYSICS_HASH")
            h.check(not h.archive.SECRETS.search(raw), "CREDENTIALS")
        originals = h.inputs(store, spec["source"])
        h.check(h.fingerprint(originals) == images, "DATA_HASH")
        # Reuse the JSON projection, per-reference raster checks and static ESM linker.
        actual, script = h.compile_modules(store, {"modules": modules}, originals)
        h.check(actual == pins, "PHYSICS_HASH")
        h.check(type(script) is bytes and script and h.sha(script) == spec["expected"],
                "PHYSICS_BUNDLE")
        h.check(not h.archive.SECRETS.search(script), "CREDENTIALS")
        return script
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise ValueError(h.reason(exc)) from None
