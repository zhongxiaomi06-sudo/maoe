"""Project an accepted literal palette into a static stylesheet. Never execute JS."""

import json
import re
from html.parser import HTMLParser

FILE = "maoe-paint.css"
_NAME = re.compile(r"[a-z][a-z0-9_-]{0,31}")
_ID = re.compile(r"#[A-Za-z_][A-Za-z0-9_-]{0,79}")
# Only a zero-argument constant function is allowed. In particular a valid JS
# file is not enough. No evaluation, arbitrary expressions, comments or keys.
_LITERAL = re.compile(
    r"""\s*(?:(?:"use strict"|'use strict');\s*)?function\s+paint\s*\(\s*\)\s*\{\s*return[ \t]*"""
    r"""(\{.*\})\s*;?\s*\}\s*;?\s*"""
    r"""(?:if\s*\(\s*typeof\s+module\s*!==\s*(?:"undefined"|'undefined')\s*\)\s*)?"""
    r"""module\s*\.\s*exports\s*=\s*\{\s*paint\s*\}\s*;?\s*""",
    re.ASCII | re.DOTALL,
)


def require(valid):
    if not valid:
        raise ValueError("PAINT")


def validate(zones):
    require(type(zones) is dict and 1 <= len(zones) <= 4)
    for name, target in zones.items():
        require(
            type(name) is str and _NAME.fullmatch(name) and name not in ("prototype", "constructor")
        )
        require(type(target) is str and (target == "body" or _ID.fullmatch(target)))
    require(len(set(zones.values())) == len(zones))


def unique(pairs):
    require(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def number(value, maximum=100):
    require(type(value) is int and 0 <= value <= maximum)
    return str(value)


def color(value):
    require(type(value) is str and re.fullmatch(r"#[a-fA-F0-9]{8}", value))
    require(int(value[-2:], 16) <= 64)
    return value


def gradient(row):
    require(type(row) is list and len(row) in (3, 4))
    if row[0] == "linear":
        require(len(row) == 3)
        prefix = "linear-gradient(" + number(row[1], 360) + "deg"
    else:
        require(row[0] == "radial" and len(row) == 4)
        prefix = "radial-gradient(ellipse at " + number(row[1]) + "% " + number(row[2]) + "%"
    stops = row[-1]
    require(type(stops) is list and 2 <= len(stops) <= 6)
    last = -1
    parts = []
    for pair in stops:
        require(type(pair) is list and len(pair) == 2)
        pos = number(pair[0])
        require(pair[0] > last)
        last = pair[0]
        parts.append(color(pair[1]) + " " + pos + "%")
    require(any(int(pair[1][-2:], 16) for pair in stops))
    return prefix + "," + ",".join(parts) + ")"


def sheet(script, zones):
    validate(zones)
    require(type(script) is str and len(script.encode()) <= 8192)
    match = _LITERAL.fullmatch(script)
    require(match and "\\" not in match[1] and match[1].isascii())
    try:
        palette = json.loads(match[1], object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise ValueError("PAINT") from None
    require(type(palette) is dict and palette.keys() == zones.keys())
    css = []
    for name, target in sorted(zones.items()):
        desc = palette[name]
        require(type(desc) is dict and set(desc) in ({"layers"}, {"layers", "inset"}))
        layers = desc["layers"]
        require(type(layers) is list and 1 <= len(layers) <= 4)
        rule = "background-image:" + ",".join(gradient(g) for g in layers)
        if "inset" in desc:
            shadow = desc["inset"]
            require(type(shadow) is list and len(shadow) == 2)
            rule += ";box-shadow:inset 0 0 " + number(shadow[0], 96) + "px " + color(shadow[1])
        css.append(target + "{" + rule + "}")
    return ("\n".join(css) + "\n").encode("ascii")


class _Entry(HTMLParser):
    def __init__(self, html, zones):
        super().__init__()
        self.head = None
        self.targets = dict.fromkeys(zones.values(), 0)
        self.lines = [0] + [i + 1 for i, ch in enumerate(html) if ch == "\n"]
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag in ("template", "noscript", "textarea", "plaintext", "iframe", "xmp"):
            raise ValueError("PAINT")
        target = "#" + (dict(attrs).get("id") or "")
        if tag == "body" and "body" in self.targets:
            self.targets["body"] += 1
        if target in self.targets:
            require(tag in ("main", "div", "section", "article", "aside"))
            self.targets[target] += 1

    def handle_endtag(self, tag):
        if tag == "head":
            require(self.head is None)
            line, column = self.getpos()
            self.head = self.lines[line - 1] + column


def link(html, zones):
    validate(zones)
    parsed = _Entry(html, zones)
    at = parsed.head
    require(at is not None and re.match(r"(?i)</head\s*>", html[at:]))
    require(all(n == 1 for n in parsed.targets.values()) and FILE not in html)
    return html[:at] + '<link rel="stylesheet" href="./' + FILE + '">' + html[at:]
