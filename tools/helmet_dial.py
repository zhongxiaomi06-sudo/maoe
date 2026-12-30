"""Offline display for an existing, sealed daily schedule and feedback module."""

import json
import re

import helmet_package as archive

FIELDS = ["wish", "energy", "minutes", "locks"]
KINDS = {"sleep", "duty", "care", "recovery"}
ARCHIVE = {"maoe-core.js", "maoe-data.js", "maoe-dial.js", "index.html"}


def require(condition):
    if not condition:
        raise ValueError("DIAL")


def validate(req):
    require(type(req) is dict and set(req) - {"confirm"} == {"dial", "data", "modules", "plans"})
    spec = req["dial"]
    require(type(spec) is dict and set(spec) == {"title", "coreSha256"})
    title, digest = spec["title"], spec["coreSha256"]
    require(type(digest) is str and re.fullmatch("[a-f0-9]{64}", digest))
    require(type(title) is str and re.fullmatch(r"[\u3400-\u9fffA-Za-z ·]{2,18}", title)
            and title == title.strip() and not archive.SECRETS.search(title.encode()))
    m, d = req["modules"], req["data"]
    require(type(m) is dict and set(m) == {"source", "entry", "aliases"} and m["aliases"] == {}
            and type(m["entry"]) is str
            and re.fullmatch(r"[A-Za-z0-9_-]{1,80}\.m?js", m["entry"]))
    require(type(d) is dict and d.get("fields") == FIELDS and d.get("images") == {})
    plans = req["plans"]
    require(type(plans) is list and len(plans) == 2)
    if any("dialKeys" in p for p in plans):
        require(all(p.get("dialKeys") is True for p in plans)
                and plans[0]["steps"] == plans[1]["steps"])
    for plan in plans:
        require(set(plan) - {"readability", "geometry", "dialKeys"} ==
                {"width", "height", "subdirectory", "steps"} and plan["subdirectory"] is True)
        require(1 <= len(plan["steps"]) <= 60)
        for s in plan["steps"]:
            require(s["action"] in {"wait", "assert", "click", "key"})
            if s["action"] == "key":
                require(s["key"] in ("Tab", "Space", "Enter") and "focus" in s)
            else:
                require(type(s.get("selector")) is str and
                        re.fullmatch(r"#[a-zA-Z][a-zA-Z0-9_-]{0,63}", s["selector"]))


def check_data(raw):
    """Require local enum values and whole minutes only. No names, identifiers or state."""
    data = json.loads(raw)
    require(type(data) is dict and set(data) == set(FIELDS))
    require(data["wish"] in ("pause", "make") and data["energy"] in ("steady", "low"))
    require(type(data["minutes"]) is int and data["minutes"] in range(15, 121, 15))
    locks = data["locks"]
    require(type(locks) is list and 1 <= len(locks) <= 16)
    for lock in locks:
        require(type(lock) is dict and set(lock) == {"kind", "startMin", "endMin"})
        require(type(lock["kind"]) is str and lock["kind"] in KINDS)
        a, b = lock["startMin"], lock["endMin"]
        require(type(a) is int and type(b) is int and 0 <= a < b <= 1440)
    ordered = sorted(locks, key=lambda item: item["startMin"])
    require(all(a["endMin"] <= b["startMin"] for a, b in zip(ordered, ordered[1:])))


def assets(spec):
    from helmet_dial_driver import SCRIPT
    from helmet_dial_view import DRAW, PAGE

    title = json.dumps(spec["title"], ensure_ascii=True)
    script = (';(()=>{\n"use strict";\nconst $=id=>document.getElementById(id);\n'
              'const TITLE=' + title + ';\n' + DRAW + '\n' + SCRIPT + '\n})();')
    return PAGE.encode(), script.encode()
