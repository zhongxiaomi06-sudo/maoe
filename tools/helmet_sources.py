"""Anonymous provenance of sealed Helmet data hosts and grid archives, never a rights grant.

The controller supplies a private store under its normal locks and binding checks.
Only already observed runs are eligible. No access to the working copy, incoming
directory, live modules, external license files or services is needed.
"""

import json
import re
from collections import Counter

if __package__:
    from . import helmet as h
else:
    import helmet as h


_KINDS = ("UNCHANGED", "GENERATED", "PROJECTED", "REWRITTEN", "UNRESOLVED")
_SURVEY = {
    "index.html": ("GENERATED", "SURVEY_HOST"),
    "maoe-deck.js": ("GENERATED", "SURVEY_SCRIPT"),
    "maoe-data.js": ("PROJECTED", "SURVEY_DATA"),
    "maoe-core.js": ("PROJECTED", "SURVEY_CORE"),
}


def _record(folder, key, seal):
    raw = h.regular(folder / "manifest.json", 16_000_000)
    doc = json.loads(raw.decode(), object_pairs_hook=h.unique)
    h.check(h.sha(raw) == seal and h.canonical(doc) == raw and type(doc) is dict)
    h.check(set(doc) == {
        "schema", "project", "release", "request", "zip", "binding", "originals",
        "modules", "patches", "files",
    })
    h.check(type(doc["schema"]) is int and doc["schema"] == 1 and doc["project"] == key
            and re.fullmatch("[0-9a-f]{40}", doc["release"]) and doc["patches"] == [])
    h.require_hash(doc["zip"])
    h.require_hash(doc["binding"])
    for field in ("originals", "modules", "files"):
        h.check(type(doc[field]) is dict)
        for digest in doc[field].values():
            h.require_hash(digest)
    req = doc["request"]
    h.check(type(req) is dict and "confirm" not in req and req.get("orders", []) == [])
    h.validate(req)
    return doc


def _grid(doc):
    """Use the original and final pins. The fit audit checks the exact control delta."""
    req, before, after = doc["request"], doc["originals"], doc["files"]
    h.check(not doc["modules"] and "index.html" in before and h.fit.FILE not in before
            and set(after) == set(before) | {h.fit.FILE})
    sheets = req.get("fontSheets", {})
    mapped = set()
    h.check(set(sheets) <= {p["path"] for p in req.get("mapping", {}).values()})
    for mapping in (req.get("mapping", {}), *(s["mapping"] for s in sheets.values())):
        for address, pin in mapping.items():
            h.require_hash(address)
            h.check(type(pin) is dict and set(pin) == {"path", "sha256"})
            name = pin["path"]
            h.check(name in before and name != "index.html" and pin["sha256"] == after[name])
            mapped.add(name)
    for name, sheet in sheets.items():
        h.check(name in mapped and sheet["sha256"] == before[name] != after[name])
    rows = {h.fit.FILE: ("GENERATED", "FIT_STYLE", None)}
    for name, digest in before.items():
        if name == "index.html":
            h.check(digest != after[name])
            kind, role = "REWRITTEN", "GRID_ENTRY"
        elif name in sheets:
            kind, role = "REWRITTEN", "FONT_SHEET"
        else:
            kind = "UNCHANGED" if digest == after[name] else "UNRESOLVED"
            role = "MAPPED_RESOURCE" if name in mapped else "LOCAL_INPUT"
        rows[name] = (kind, role, digest)
    return rows


def _projection(doc, scope):
    """Derive roles from a closed contract, never from a prefix or live template."""
    req = doc["request"]
    core, data = req[scope]["coreSha256"], req["data"]["sha256"]
    roles = _SURVEY
    if scope == "dial":
        roles = {name.replace("deck", "dial"): (kind, role.replace("SURVEY_", "DIAL_"))
                 for name, (kind, role) in _SURVEY.items()}
    h.check(not doc["originals"] and doc["modules"] == {req["modules"]["entry"]: core}
            and doc["files"].keys() == roles.keys())
    sources = {"maoe-core.js": core, "maoe-data.js": data}
    return {name: (*spec, sources.get(name)) for name, spec in roles.items()}


def _inventory(store, key, seal):
    h.require_hash(seal)
    runs = h.lab.private(h.lab.private(store / "helmet") / "runs")
    folder = h.lab.private(runs / seal)
    doc = _record(folder, key, seal)
    req = doc["request"]
    h.check(len({"survey", "fit", "dial"} & req.keys()) == 1)
    scope = "dial" if "dial" in req else "survey" if "survey" in req else "adaptation"
    if scope == "adaptation":
        # Strictly check the parent envelope too, before the recursive fit audit.
        parent = req["previous"]
        base = _record(h.lab.private(runs / parent), key, parent)
        h.check(not base["modules"] and "fit" not in base["request"])
    origins = _grid(doc) if scope == "adaptation" else _projection(doc, scope)
    licenses = req.get("licenses", {})
    h.check(licenses.keys() <= doc["originals"].keys())
    # Never substitute freshly emitted bytes. If the original audit cannot check
    # a historic fit against its control, it fails closed just like a live audit.
    report = h.audit(store, key, seal)
    h.check(report["verified"] is True and report["readOnly"] is True
            and report["status"] == "observed" and report["executed"] is True
            and report["scope"] == scope and report["release"] == doc["release"]
            and report["seal"] == seal and report["sha256"] == doc["zip"]
            and report["orders"] == report["modelCalls"] == 0
            and report["accepted"] is False and report["submitted"] is False
            and report["rightsVerified"] is False)
    saved = h.canonical({k: v for k, v in report.items() if k not in {"verified", "readOnly"}})
    h.check(h.regular(folder / "report.json", 262144) == saved
            and h.regular(folder / "receipt.sha256", 64) == h.sha(saved).encode())
    blob = h.regular(folder / "game.zip", h.archive.MAX_ZIP)
    h.check(h.sha(blob) == doc["zip"] and report["bytes"] == len(blob))
    files = h.archive.verify_package(blob)
    h.check(h.fingerprint(files) == doc["files"] and len(files) == report["files"])
    # A matching packaged text is evidence of inclusion only. Its contents,
    # applicability, attribution and any distribution terms still need review.
    texts = {d for n, d in doc["files"].items() if n.lower().endswith(".txt")}
    items = []
    for index, name in enumerate(sorted(files), 1):
        kind, role, source = origins[name]
        digest = licenses.get(name)
        evidence = "NONE" if digest is None else "PACKAGED_TEXT" if digest in texts else "HASH_ONLY"
        items.append(dict(
            index=index, type=name.rsplit(".", 1)[-1].upper(),
            kind=kind, role=role, bytes=len(files[name]), sha256=doc["files"][name],
            sourceSha256=source, licenseSha256=digest, licenseEvidence=evidence,
        ))
    counts = Counter(row["kind"] for row in items)
    return dict(
        status="checked", verified=True, readOnly=True, executed=False, modelCalls=0,
        scope=scope, seal=seal, release=doc["release"], sha256=doc["zip"],
        bytes=len(blob), files=len(files), items=items,
        counts={kind: counts[kind] for kind in _KINDS},
        mapped=len(licenses), unmapped=len(files) - len(licenses),
        packagedTextMatches=sum(d in texts for d in licenses.values()),
        rightsVerified=False, accepted=False, submitted=False,
        next="REVIEW_SOURCES" if counts["UNRESOLVED"] else "REVIEW_RIGHTS",
    )


def inventory(store, key, seal):
    """Verify sealed evidence only. Caller independently checks release and binding currency."""
    try:
        return _inventory(store, key, seal)
    except Exception:
        # Avoid disclosing private paths, keys, malformed values or raw reader errors.
        raise ValueError("SOURCE_RECORD") from None
