"""Offline synthetic checks for entry adaptation and live hook reconciliation."""

import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from helmet_markup import adapt  # noqa: E402


class MarkupTests(unittest.TestCase):
    def test_no_op_keeps_exact_input(self):
        html = '<img src="/missing" src=other>\r\n<!-- </body> -->'
        result, hook = adapt(html, set(), [], False, {})
        self.assertIs(result, html)
        self.assertIsNone(hook)

    def test_only_literal_resource_attributes_change(self):
        untouched = (
            '<!-- <img src="/wrong.png"> -->\r\n'
            '<script>const src="/wrong", text=\'<img src="/wrong">\';</script>\n'
            "<style>body::after { content: 'href=\"/fake\"'; }</style>\n"
            '<div href="/unrelated" src="/unrelated"></div>\n'
            '<img data-src="/lazy" alt=\'src="/other"\' src="./ok.png">\n'
            '<img src="//outside.invalid/img.png">\n'
            '<script src="https://outside.invalid/main.js"></script>\n'
            '<textarea><img src="/not-an-image"></textarea>'
        )
        html = untouched + (
            '\r\n中文<IMG hidden SRC \n = "/a%20b.png?rev=1&amp;x=2#here" alt=x />\r\n'
            "<LINK href='/style.css'><script src=/app.js></script>\n"
            '<a HREF="/page.html#id">go</a>'
        )
        expected = untouched + (
            '\r\n中文<IMG hidden SRC \n = "./a%20b.png?rev=1&amp;x=2#here" alt=x />\r\n'
            "<LINK href='./style.css'><script src=./app.js></script>\n"
            '<a HREF="./page.html#id">go</a>'
        )
        names = {"a b.png", "style.css", "app.js", "page.html"}
        self.assertEqual(adapt(html, names, [], True, {}), (expected, None))

    def test_missing_and_ambiguous_reference(self):
        for html, code in (
            ('<img src="/missing.png">', "MISSING_RESOURCE"),
            ('<img src="/a.png" src="/b.png">', "MARKUP"),
            ('<script src="/%ff"></script>', "MARKUP"),
        ):
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, "^" + code + "$"):
                adapt(html, {"a.png", "b.png"}, [], True, {})

    def test_inject_at_visible_body_end_in_order(self):
        prefix = (
            "<html><body>\n<!-- </body> -->"
            '<script>const end="</body>"</script>'
            '<style>body::after { content: "</body>"; }</style>'
            "<textarea></body></textarea><noscript></body></noscript>"
            "<template></body></template>"
        )
        suffix = "</BoDy  >\r\n</html><!-- </body> -->"
        scripts = ["maoe-step-2.js", "maoe-step-1.js"]
        result, hook = adapt(prefix + suffix, set(scripts), scripts, False, {"ui": ".button"})
        tags = (
            '<script src="./maoe-hooks.js"></script>'
            '<script src="./maoe-step-2.js"></script>'
            '<script src="./maoe-step-1.js"></script>'
        )
        self.assertEqual(result, prefix + tags + suffix)
        self.assertEqual(scripts, ["maoe-step-2.js", "maoe-step-1.js"])
        self.assertIsInstance(hook, bytes)

    def test_omitted_body_end_only_when_every_binding_has_a_real_early_anchor(self):
        names = {"maoe-data.js", "maoe-core.js", "maoe-step-1.js", "game.js"}
        early = ["maoe-data.js", "maoe-core.js"]
        decoy = '<template><script src="local.js"></script></template><!-- <script> -->'
        page = decoy + '<button>Start</button><script src="./game.js"></script>'
        html, _ = adapt(page, names, early, False, {}, early=True)
        self.assertEqual(
            html,
            page.replace(
                '<script src="./game.js">',
                '<script src="./maoe-data.js"></script><script src="./maoe-core.js"></script>'
                '<script src="./game.js">',
            ),
        )
        for source, order, hooks in [
            (decoy, early, {}),
            (page, early + ["maoe-step-1.js"], {}),
            (page, early, {"go": "#go"}),
        ]:
            with self.assertRaisesRegex(ValueError, "BODY"):
                adapt(source, names, order, False, hooks, early=True)

    def test_fake_missing_or_duplicate_body_cannot_accept_scripts(self):
        for html in (
            "<body><!-- </body> -->",
            '<script>const end="</body>"</script>',
            "<textarea></body></textarea>",
            "<body><template></body></template>",
            "<body></body></body>",
        ):
            with self.subTest(html=html), self.assertRaisesRegex(ValueError, "^BODY$"):
                adapt(html, {"a.js"}, ["a.js"], False, {})

    def test_no_unbound_or_duplicate_scripts(self):
        for existing, names, scripts, hooks, code in (
            ("", set(), ["absent.js"], {}, "SCRIPT"),
            ("", {"a.js"}, ["a.js", "a.js"], {}, "SCRIPT"),
            ("", {"../a.js"}, ["../a.js"], {}, "SCRIPT"),
            ("", {"maoe-hooks.js"}, [], {"ui": ".button"}, "COLLISION"),
            ('<script src="./a.js?v"></script>', {"a.js"}, ["a.js"], {}, "COLLISION"),
            ('<script src="/maoe-hooks.js"></script>', set(), [], {"ui": ".btn"}, "COLLISION"),
            ("", set(), [], {"ui": ".foo", "alias": ".foo"}, "HOOK"),
            ("", set(), [], {"ui": "[data-name]"}, "HOOK"),
        ):
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, "^" + code + "$"):
                adapt("<body>" + existing + "</body>", names, scripts, False, hooks)
        self.assertEqual(
            adapt("<body></body>", {"a.js"}, ["a.js"], False, {}),
            ('<body><script src="./a.js"></script></body>', None),
        )

    def test_live_hooks_follow_only_unique_targets(self):
        _, hook = adapt("<body></body>", set(), [], False, {"go": ".go", "stop": "#stop"})
        # Only the generated hook and synthetic DOM below are executed. No HTML,
        # page scripts, browser, user environment, or package dependencies.
        dom = b"""
const assert=require('node:assert/strict');
let update,options,mutations=0;
class MutationObserver{
  constructor(callback){update=callback;}
  observe(target,opts){assert.equal(target,document);options=opts;}
}
class Element{
  constructor(...selectors){this.selectors=selectors;this.attrs=new Map();}
  getAttribute(k){return this.attrs.get(k)??null;}
  hasAttribute(k){return this.attrs.has(k);}
  setAttribute(k,v){mutations++;this.attrs.set(k,v);}
  removeAttribute(k){mutations++;this.attrs.delete(k);}
  get label(){return this.getAttribute('data-maoe');}
}
const a=new Element('.go'), b=new Element('#stop'), c=new Element();
const live=[a,b,c];
const document={querySelectorAll:s=>live.filter(
  el=>s==='[data-maoe]'?el.hasAttribute('data-maoe'):el.selectors.includes(s)
)};
"""
        check = b"""
assert.ok(options.subtree && options.childList && options.attributes);
for(const name of ['class','id','data-maoe'])assert.ok(options.attributeFilter.includes(name));
const labels=()=>live.map(el=>el.label);
assert.deepEqual(labels(),['go','stop',null]);
const initial=mutations;
update();assert.equal(mutations,initial);
a.selectors=['#stop']; b.selectors=['.go']; update();
assert.deepEqual(labels(),['stop','go',null]);
c.selectors=['.go']; update();
assert.deepEqual(labels(),['stop',null,null]);
live.pop(); update();
assert.deepEqual(labels(),['stop','go']);
a.selectors=['.go','#stop']; b.selectors=[]; update();
assert.deepEqual(labels(),[null,null]);
a.selectors=[]; b.selectors=['.go']; b.setAttribute('data-maoe','page-owned'); update();
assert.deepEqual(labels(),[null,'page-owned']);
b.removeAttribute('data-maoe'); update(); assert.equal(b.label,'go');
b.selectors=[]; update(); assert.equal(b.label,null);
const end=mutations; update(); assert.equal(mutations,end);
"""
        result = subprocess.run(
            ["node", "--input-type=commonjs", "-"],
            input=dom + hook + check,
            cwd=HERE,
            env={"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin", "HOME": "/dev/null"},
            timeout=10,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode())


if __name__ == "__main__":
    unittest.main()
