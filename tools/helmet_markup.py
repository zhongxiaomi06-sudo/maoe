"""Location-preserving adaptation of an explicitly selected desktop HTML entry."""

from __future__ import annotations

import json
import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import unquote

HOOK_FILE = "maoe-hooks.js"
RAW = {"script", "style", "textarea", "title", "xmp", "noscript", "iframe", "noembed", "noframes"}
ATTR = re.compile(
    r"""[\t\n\r\f ]+(?P<name>[^\t\n\r\f />=]+)"""
    r"""(?:[\t\n\r\f ]*=[\t\n\r\f ]*(?:"(?P<dq>[^"]*)"|'(?P<sq>[^']*)'|(?P<uq>[^\t\n\r\f >]+)))?"""
)
TAG = re.compile(r"<[a-zA-Z][^\t\n\r\f />]*")
END = re.compile(r"[\t\n\r\f ]*/?>")
SCRIPT = re.compile(r"(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-][a-zA-Z0-9_.-]*\.m?js")
SOURCE = {"audio", "embed", "iframe", "img", "input", "script", "source", "track", "video"}
LINK = {"a", "area", "image", "link", "script", "use"}

# Reconcile the reserved hook names on every relevant DOM change. A non-unique
# selector or two selectors targeting one node must never keep a stale binding.
HOOK = """(()=>{
const selectors=SELECTORS;
const key="data-maoe";
const labels=new Set(Object.keys(selectors));
function refresh(){
  const targets=new Map();
  for(const [label,selector] of Object.entries(selectors)){
    const nodes=document.querySelectorAll(selector);
    if(nodes.length===1){
      const el=nodes[0];
      targets.set(el,targets.has(el)?null:label);
    }
  }
  for(const el of document.querySelectorAll("[data-maoe]")){
    const old=el.getAttribute(key);
    if(labels.has(old)&&targets.get(el)!==old)el.removeAttribute(key);
  }
  for(const [el,label] of targets){
    if(label!==null&&!el.hasAttribute(key))el.setAttribute(key,label);
  }
}
refresh();
new MutationObserver(refresh).observe(document,{
  subtree:true,childList:true,attributes:true,attributeFilter:["class","id","data-maoe"]
});
})();
"""


def _check(ok, code="MARKUP"):
    if not ok:
        raise ValueError(code)


class _Markup(HTMLParser):
    def __init__(self, html, names, scripts, relative, early):
        super().__init__(convert_charrefs=False)
        self.source = html
        self.line, self.line_start = 1, 0
        self.names = names
        self.scripts = scripts
        self.early = early
        self.first_script = None
        self.relative = relative
        self.raw = None
        self.inert = []
        self.edits = []
        self.body = None

    def _offset(self):
        line, col = self.getpos()
        while self.line < line:
            self.line_start = self.source.index("\n", self.line_start) + 1
            self.line += 1
        return self.line_start + col

    def handle_starttag(self, tag, attrs):
        if self.raw:
            return
        if tag in {"template", "math", "svg"}:
            self.inert.append(tag)
        if tag in RAW or tag == "plaintext":
            self.raw = tag
        if self.inert:
            return
        if tag == "script" and self.early and self.first_script is None:
            self.first_script = self._offset()
        if tag == "body" and self.scripts:
            _check(self.body is None, "BODY")
        if not (tag in SOURCE or tag in LINK):
            return
        if not any(k in ("src", "href") for k, _ in attrs):
            return
        # HTMLParser gives decoded values, not the byte spans. Validate a
        # second, narrow lexical pass against every attribute in this tag.
        raw = self.get_starttag_text()
        first = TAG.match(raw)
        _check(first)
        pos, seen = first.end(), set()
        for key, value in attrs:
            m = ATTR.match(raw, pos)
            _check(m and m["name"].lower() == key)
            pos = m.end()
            if not (key == "src" and tag in SOURCE or key == "href" and tag in LINK):
                continue
            _check(key not in seen and value is not None)
            seen.add(key)
            group = next((g for g in ("dq", "sq", "uq") if m[g] is not None), None)
            _check(group and unescape(m[group]) == value)
            path = unquote(re.split(r"[?#]", value, maxsplit=1)[0], errors="strict")
            if tag == "script" and key == "src":
                _check(path.lstrip("./") not in self.scripts, "COLLISION")
            if not self.relative or not value.startswith("/") or value.startswith("//"):
                continue
            _check(m[group].startswith("/") and path[1:] in self.names, "MISSING_RESOURCE")
            self.edits.append((self._offset() + m.start(group), "."))
        _check(END.fullmatch(raw, pos))

    def handle_endtag(self, tag):
        if self.raw:
            if self.raw == tag and tag != "plaintext":
                self.raw = None
            return
        if self.inert:
            if tag == self.inert[-1]:
                self.inert.pop()
            return
        if tag == "body" and self.scripts:
            start = self._offset()
            _check(self.body is None and re.match(r"(?i)</body\s*>", self.source[start:]), "BODY")
            self.body = start

    def handle_startendtag(self, tag, attrs):
        if self.raw:
            return
        _check(tag not in {"body", "script", "template", "noscript"}, "MARKUP")
        super().handle_startendtag(tag, attrs)

    def result(self):
        self.feed(self.source)
        self.close()
        if self.scripts:
            # An HTML document may omit its end tag. Only a fully early
            # injection has an independent anchor in that case.
            _check(
                self.body is not None
                or self.first_script is not None and set(self.scripts) <= self.early,
                "BODY",
            )
            for s in self.scripts:
                pos = self.first_script if s in self.early else None
                self.edits.append(
                    (self.body if pos is None else pos, f'<script src="./{s}"></script>')
                )
        out, last = [], 0
        for start, inserted in sorted(self.edits, key=lambda pair: pair[0]):
            out.extend((self.source[last:start], inserted))
            last = start
        out.append(self.source[last:])
        return "".join(out)


def adapt(
    html: str, names: set[str], scripts: list[str], relative: bool, hooks: dict, *, early=False
) -> tuple[str, bytes | None]:
    """Return adapted entry bytes as text and the optional generated hook module."""
    if not relative and not scripts and not hooks:
        return html, None
    try:
        _check(type(html) is str and len(html.encode()) <= 16_000_000, "TEXT_SIZE")
        # Six accepted orders plus the local core, factory and projected data.
        _check(
            type(early) is bool
            and type(relative) is bool
            and type(scripts) is list
            and len(scripts) <= 9
        )
        _check(
            all(type(s) is str and SCRIPT.fullmatch(s) and s in names for s in scripts)
            and len(set(scripts)) == len(scripts),
            "SCRIPT",
        )
        _check(type(hooks) is dict and len(hooks) <= 32, "HOOK")
        ordered = scripts.copy()
        code = None
        if hooks:
            _check(HOOK_FILE not in names, "COLLISION")
            _check(
                all(
                    type(key) is str
                    and re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", key)
                    and type(selector) is str
                    and re.fullmatch(r"[.#][A-Za-z_][A-Za-z0-9_-]{0,94}", selector)
                    for key, selector in hooks.items()
                )
                and len(set(hooks.values())) == len(hooks),
                "HOOK",
            )
            binding = json.dumps(hooks, sort_keys=True, separators=(",", ":"))
            code = HOOK.replace("SELECTORS", binding).encode()
            ordered.insert(0, HOOK_FILE)
        before = {"maoe-data.js", "maoe-core.js", "maoe-factory.js"} if early else set()
        return _Markup(html, names, ordered, relative, before).result(), code
    except Exception as exc:
        if type(exc) is ValueError and re.fullmatch(r"[A-Z_]{2,40}", str(exc)):
            raise
        raise ValueError("MARKUP") from None
