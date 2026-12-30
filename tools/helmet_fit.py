"""Bound desktop reflow for existing button grids. No code, artwork or free-form CSS input."""

import re
from html.parser import HTMLParser

FILE = "maoe-fit.css"
LINK = f'<link rel="stylesheet" href="./{FILE}">'
SELECTOR = re.compile(r"[.#][A-Za-z_][A-Za-z0-9_-]{0,94}")
FIXED = ("shell", "stage", "panel", "grid", "toolbar")
ROLES = (*FIXED, "cell", "caption")
CONTAINER = {"main", "div", "section", "article", "footer", "nav", "aside"}


def require(ok):
    if not ok:
        raise ValueError("FIT")


def valid_accents(spec, names):
    base = {"notice", "mark", "exporting"}
    if type(spec) is not dict or set(spec) not in (base, base | {"trace"}):
        return False
    values = list(spec.values())
    return (all(type(name) is str and SELECTOR.fullmatch(name) for name in values)
            and spec["exporting"].startswith(".") and spec["mark"].startswith(".")
            and ("trace" not in spec or spec["trace"].startswith("#"))
            and len(set(values)) == len(spec) and not set(names).intersection(values))


def validate(options):
    required = {*ROLES, "buttons", "columns", "rows", "labels", "reserve"}
    require(type(options) is dict and required <= options.keys() <= required | {
        "accents", "focusTrace", "roundPrint", "compactStage",
    })
    buttons = options["buttons"]
    require(type(buttons) is list and 1 <= len(buttons) <= 8)
    names = [options[key] for key in ROLES] + buttons
    require(all(type(name) is str and SELECTOR.fullmatch(name) for name in names))
    require(all(name.startswith("#") for name in buttons))
    require(len(set(names)) == len(names))
    if "accents" in options:
        require(valid_accents(options["accents"], names))
    if "focusTrace" in options:
        require(options["focusTrace"] is True and "trace" in options.get("accents", {}))
    if "roundPrint" in options:
        require(options["roundPrint"] is True and "accents" in options)
    if "compactStage" in options:
        require(options["compactStage"] is True and options.get("roundPrint") is True)
    for field, lo, hi in (("columns", 2, 8), ("rows", 2, 8), ("reserve", 24, 320)):
        require(type(options[field]) is int and lo <= options[field] <= hi)
    count = options["rows"] * options["columns"]
    require(type(options["labels"]) is int and 1 <= options["labels"] <= count)
    require(count + options["labels"] + len(buttons) + len(FIXED) <= 128)


def validate_request(req):
    options = req["fit"]
    validate(options)
    require(set(req) <= {
        "source", "plans", "licenses", "relative", "mapping", "hints", "fontSheets",
        "orders", "confirm", "previous", "issues", "fit",
    } and "source" in req and not req.get("orders") and req.get("issues") == ["LAYOUT"])
    expected = [[options[key], 1, "frame"] for key in FIXED]
    expected.append([options["cell"], options["rows"] * options["columns"], "hit"])
    expected.append([options["caption"], options["labels"], "copy"])
    expected.extend([name, 1, "hit"] for name in options["buttons"])
    require(len(req["plans"]) == 2)
    if options.get("compactStage"):
        # Use the same stylesheet in both pairs, with independent control runs.
        a, b = req["plans"]
        require({(p.get("width"), p.get("height")) for p in (a, b)} in (
            {(1366, 768), (1920, 1080)}, {(1280, 720), (1440, 900)},
        ))
        require(a.get("geometry") and a["geometry"] == b.get("geometry"))
        require(all(p.get("subdirectory") is True and any(
            s.get("textTransition") is True for s in p["steps"]
        ) for p in (a, b)))
    for plan in req["plans"]:
        require(plan.get("gridLayout") is True)
        require(plan.get("readability") == expected and "maskedOutput" not in plan)
        require(all("x" not in step and "y" not in step for step in plan["steps"]))
        require(any(step["action"] == "click" or (
            step["action"] == "key" and step.get("key") in ("Space", "Enter") and "focus" in step
        ) for step in plan["steps"]))
        require(any(step["action"] == "assert" for step in plan["steps"]))


class _Entry(HTMLParser):
    """Bind existing static layout anchors; dynamic tiles are counted by the observer."""

    def __init__(self, html, options):
        super().__init__()
        self.targets = {options[key]: key for key in FIXED}
        self.targets.update(dict.fromkeys(options["buttons"], "button"))
        self.trace = options.get("accents", {}).get("trace")
        self.seen = set()
        self.lines = [0] + [i+1 for i, c in enumerate(html) if c == "\n"]
        self.head = None
        self.body = False
        self.feed(html)
        self.close()
        require(self.seen == self.targets.keys() and self.head is not None)

    def handle_starttag(self, tag, attrs):
        require(tag not in ("template", "noscript", "textarea", "plaintext", "iframe", "xmp"))
        if tag == "body":
            require(not self.body and self.head is not None)
            self.body = True
        values = dict(attrs)
        names = {"#" + (values.get("id") or "")}
        names.update("." + name for name in (values.get("class") or "").split())
        require(self.trace not in names)
        matches = names.intersection(self.targets)
        if matches:
            require(len(matches) == 1 and self.body and "data-private" not in values)
            require(len([k for k, _ in attrs if k == "id"]) <= 1)
            require(len([k for k, _ in attrs if k == "class"]) <= 1)
            target = matches.pop()
            require(target not in self.seen)
            require(tag == "button" if self.targets[target] == "button" else tag in CONTAINER)
            self.seen.add(target)

    def handle_endtag(self, tag):
        if tag == "head":
            require(self.head is None and not self.body)
            line, column = self.getpos()
            self.head = self.lines[line - 1] + column


def attach(html, options):
    validate(options)
    index = _Entry(html, options).head
    require(FILE not in html and re.match(r"(?i)</head\s*>", html[index:]))
    return html[:index] + LINK + html[index:]


def sheet(options):
    """A screen-only layout preset. Keep the source's colors, textures, icons and controls."""
    validate(options)
    shell, stage, panel, grid, toolbar, cell, caption = (options[key] for key in ROLES)
    rows, cols = options["rows"], options["columns"]
    # Reserve the original non-grid content plus panel insets, control strip and air.
    available = options["reserve"] + 24 + 76 + 20
    board = f"{panel} {grid}"
    tiles = f"{board} {cell}"
    css = f"""@media screen and (min-width: 1000px) and (min-height: 700px) {{
{shell} {{width:100%!important;max-width:none!important;}}
{shell} {stage} {{box-sizing:border-box!important;min-height:100svh!important;
  padding:10px 16px 86px!important;display:flex!important;
  flex-direction:column!important;align-items:center!important;justify-content:center!important;}}
{stage} {panel} {{box-sizing:border-box!important;max-width:100%!important;
  width:clamp({cols * 134}px,{cols * 16}svh,{cols * 170}px)!important;
  flex-shrink:0!important;padding-block:12px!important;}}
{board} {{grid-template-columns:repeat({cols},minmax(0,1fr))!important;}}
{tiles} {{box-sizing:border-box!important;aspect-ratio:auto!important;
  height:clamp(80px,calc((100svh - {available}px) / {rows}),144px)!important;
  min-height:0!important;min-width:0!important;}}
{tiles} {caption} {{display:block!important;max-width:100%!important;
  line-height:1.17!important;font-size:clamp(12px,1.48svh,16px)!important;
  white-space:normal!important;text-wrap:balance!important;overflow-wrap:anywhere!important;
  -webkit-line-clamp:unset!important;max-height:none!important;text-overflow:clip!important;}}
{toolbar} {{box-sizing:border-box!important;position:fixed!important;
  inset:auto auto 0 50%!important;transform:translateX(-50%)!important;
  height:76px!important;min-height:0!important;padding-block:10px!important;}}
{board} button:focus-visible,{toolbar} button:focus-visible {{
  outline:3px solid currentColor!important;outline-offset:-4px!important;}}
}}
"""
    if "accents" in options:
        roles = options["accents"]
        normal = f"body:not({roles['exporting']})"
        # Leave the existing animation, center anchor, transforms, paint order
        # and screenshot state in the original stylesheet.
        css += f"""@media screen and (min-width: 1200px) and (min-height: 700px) {{
{normal} {tiles} > {roles['mark']} {{
  height:64%!important;width:auto!important;aspect-ratio:1 / 1!important;
  min-width:0!important;box-sizing:border-box!important;}}
{normal} {toolbar} > {roles['notice']} {{
  left:calc(100% + 144px)!important;top:27px!important;
  width:max-content!important;max-width:260px!important;box-sizing:border-box!important;}}
}}
"""
        if "trace" in roles:
            # A constant alpha mask leaves the original fade animation and shadow intact.
            # Multiply preserves dark strokes underneath translucent color.
            css += f"""@media screen and (min-width: 1200px) and (min-height: 700px) {{
{normal} {board} ~ svg{roles['trace']}:has(> line):not(:has(> :not(line))) {{
  mix-blend-mode:multiply!important;
  mask-image:linear-gradient(#0007,#0007)!important;}}
}}
"""
            if options.get("focusTrace"):
                # A focused tile can form its own opaque stacking context at level 5.
                # Lift only the non-interactive transient stroke overlay, never the grid.
                css += f"""@media screen and (min-width: 1200px) and (min-height: 700px) {{
{normal} {board}:has(button{cell}:focus)~svg{roles['trace']}:has(> line):not(:has(> :not(line))) {{
  z-index:6!important;}}
}}
"""
        if options.get("roundPrint"):
            # Use the normal stamp's dimensions while the page captures the panel.
            css += f"""@media screen and (min-width: 1200px) and (min-height: 700px) {{
body{roles['exporting']} {tiles} > {roles['mark']} {{
  height:64%!important;width:auto!important;aspect-ratio:1 / 1!important;
  min-width:0!important;box-sizing:border-box!important;}}
}}
"""
        if options.get("compactStage"):
            # Reclaim 7px above and below the panel, keeping the full 76px toolbar.
            css += (
                "@media screen and (min-width: 1200px) and (min-height: 700px) "
                "and (max-height: 767px) {\n"
                f"{normal} {shell} {stage} {{padding-block:3px 79px!important;}}\n"
                "}\n"
            )
    return css.encode("ascii")
