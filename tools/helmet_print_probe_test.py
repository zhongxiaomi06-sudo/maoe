"""Synthetic print probe. Supply the independently pinned public library explicitly."""

import hashlib
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_fit as fit_rules  # noqa: E402
import helmet_print_probe as probe  # noqa: E402

FIT = dict(panel="#paper", grid="#grid", cell=".item", toolbar="#bar", rows=2, columns=2,
           accents=dict(mark=".mark", exporting=".exporting"))
LIB = os.environ.get("MAOE_PRINT_LIBRARY")


def sha(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


SPEC = dict(save="#save", cell=1, count="#count", lines="#lines",
            before=[sha("0"), sha("0")], after=[sha("1"), sha("0")])
PAGE = b"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
#paper{background:#234789;width:500px;height:380px;color:white}
.item{width:70px;height:70px;background:#fff;border:1px solid black}
.mark{opacity:0;color:#ae4713} .chosen .mark{opacity:1} .exporting #bar{display:none}
</style><script src="./print.js"></script></head><body>
<section id="paper"><p><span id="count">0</span> <span id="lines">0</span></p>
<div id="grid"></div></section>
<footer id="bar"><button id="save">Save</button></footer>
<script>
const paper=document.querySelector("#paper"),grid=document.querySelector("#grid");
const save=document.querySelector("#save");
for(let i=0;i<4;i++){
 const btn=document.createElement("button");
 btn.className="item";btn.innerHTML='Card <span class="mark">X</span>';
 btn.onclick=()=>{btn.classList.add('chosen');document.getElementById("count").textContent="1"};
 grid.append(btn)
}
save.onclick=async()=>{
 save.disabled=true;document.body.classList.add("exporting");
 try{
   await new Promise(done=>setTimeout(done,100));
   const canvas=await html2canvas(paper,{scale:2,logging:false});
   const link=document.createElement('a');
   link.download="proof.png";link.href=canvas.toDataURL('image/png');link.click();
 } finally {
   document.body.classList.remove("exporting");save.disabled=false
 }
};
</script></body></html>"""


class PrintObservation(unittest.TestCase):
    def verify(self, page, spec=SPEC, viewport=(1366, 768), fit=FIT):
        path = Path(LIB)
        self.assertEqual(path.resolve(), path)
        self.assertTrue(path.is_file() and path.stat().st_size <= 300000)
        script = path.read_bytes()
        self.assertEqual(hashlib.sha256(script).hexdigest(), probe._DIGEST)
        return probe.observe({"index.html": page, "print.js": script}, fit, spec, *viewport)

    def test_print_shape_opt_in_is_bound_to_existing_accents(self):
        base = dict(FIT, shell="#shell", stage="#stage", caption=".caption", buttons=["#save"],
                    labels=4, reserve=230, accents=dict(FIT["accents"], notice="#notice"))
        for bad in (dict(base, roundPrint=False), dict(base, roundPrint=1),
                    {k: v for k, v in dict(base, roundPrint=True).items() if k != "accents"}):
            with self.assertRaises(ValueError):
                fit_rules.sheet(bad)
        old = fit_rules.sheet(base)
        added = fit_rules.sheet(dict(base, roundPrint=True)).removeprefix(old)
        self.assertIn(b"body.exporting #paper #grid .item > .mark", added)
        self.assertNotIn(b"#bar", added)

    @unittest.skipUnless(LIB, "requires the exact public script")
    def test_bound_clone_uses_the_same_round_stamp_as_the_board(self):
        base = dict(FIT, shell="#shell", stage="#stage", caption=".caption", buttons=["#save"],
                    labels=4, reserve=230, accents=dict(FIT["accents"], notice="#notice"))
        changed = dict(base, roundPrint=True)
        css = (b".item{width:150px;position:relative}.mark{position:absolute;left:50%;"
               b"top:50%;transform:translate(-50%,-50%);width:64%;height:64%;"
               b"border-radius:50%;background:#EF4500}.item{height:80px}")
        old = PAGE.replace(b"</style>", css + fit_rules.sheet(base) + b"</style>")
        with self.assertRaisesRegex(ValueError, "^PRINT_RESTORE$"):
            self.verify(old, fit=changed)
        new = old.replace(fit_rules.sheet(base), fit_rules.sheet(changed))
        for viewport in ((1366, 768), (1920, 1080)):
            with self.subTest(viewport=viewport):
                data, w, h = self.verify(new, viewport=viewport, fit=changed)
                self.assertTrue(data and (w, h) == (1000, 760))

    def test_selection_failure_labels_are_closed_and_phase_specific(self):
        labels = {
            "STATE", "INPUT_COUNT", "INPUT_TARGET", "TREE", "BUTTON", "TRACE",
            "MARK_COUNT", "MARK_OWNER", "MARK_MISSING", "MARK_DUPLICATE", "MARK_HIDDEN",
            "MARK_MULTIPLE", "MARK_ACTIVE", "COUNT", "LINES", "TILE_HIT", "SAVE_HIT",
        }
        self.assertEqual(labels, probe._SELECT_FAILURES)
        for label in labels:
            with self.subTest(label=label), self.assertRaisesRegex(
                    ValueError, "^PRINT_SELECT_" + label + "$"):
                probe._snapshot_result(1, label)
        for index, phase in enumerate(("INITIAL", "SELECT", "RESTORE")):
            for bad in (False, None, [], 0, "FOREIGN", "<unknown>", "COUNT_MORE", "COUNT\n"):
                with self.subTest(index=index), self.assertRaisesRegex(
                        ValueError, "^PRINT_" + phase + "$"):
                    probe._snapshot_result(index, bad)
            if index != 1:
                with self.assertRaisesRegex(ValueError, "^PRINT_" + phase + "$"):
                    probe._snapshot_result(index, "COUNT")
            sample = dict(tile=[1, 2], save=[3, 4], layout=[], box=None)
            self.assertIs(probe._snapshot_result(index, sample), sample)

    @unittest.skipUnless(LIB, "requires the exact public script")
    def test_wide_selection_rejection_never_clicks_save(self):
        from playwright.async_api import Mouse

        real_click = Mouse.click

        async def tracked(mouse, *args, **kwargs):
            calls.append(True)
            return await real_click(mouse, *args, **kwargs)

        # The first screen is valid. Change only the post-click state at wide sizes.
        hook = b'document.getElementById("count").textContent="1"'
        self.assertEqual(PAGE.count(hook), 1)
        for label, change in [
            ("COUNT", b'document.getElementById("count").textContent="OTHER"'),
            ("LINES", b'document.getElementById("lines").textContent="1"'),
            ("MARK_HIDDEN", b'btn.classList.remove("chosen")'),
            ("MARK_MISSING", b'btn.querySelector(".mark").remove()'),
            ("MARK_DUPLICATE", b'btn.append(btn.querySelector(".mark").cloneNode(true))'),
            ("MARK_MULTIPLE", b'grid.children[1].classList.add("chosen")'),
            ("MARK_OWNER", b'btn.classList.remove("chosen");'
                           b'grid.children[1].classList.add("chosen")'),
            ("TREE", b'btn.replaceWith(btn.cloneNode(true))'),
            ("BUTTON", b'save.disabled=true'),
            ("SAVE_HIT", b'save.style.pointerEvents="none"'),
            ("TILE_HIT", b'btn.style.pointerEvents="none"'),
            ("STATE", b'document.body.append(document.createElement("input"))'),
        ]:
            page = PAGE.replace(hook, hook + b";if(innerWidth>=1900){" + change + b"}")
            calls = []
            with self.subTest(label=label), patch.object(Mouse, "click", tracked):
                with self.assertRaisesRegex(ValueError, "^PRINT_SELECT_" + label + "$"):
                    self.verify(page, viewport=(1920, 1080))
                self.assertEqual(len(calls), 1)

    def test_unpinned_library_never_available(self):
        with self.assertRaisesRegex(ValueError, "PRINT_LIBRARY"):
            probe.observe({"index.html": PAGE, "print.js": b"bad"}, FIT, SPEC, 1366, 768)

    @unittest.skipUnless(LIB, "requires the exact public script")
    def test_wait_for_paint_after_delayed_transition(self):
        # A real CSS transition starts later than the old 900 ms snapshot.
        # There is no script retry or second activation.
        hook = b".mark{opacity:0"
        self.assertEqual(PAGE.count(hook), 1)
        page = PAGE.replace(hook, b".mark{transition:opacity 220ms 1050ms;opacity:0")
        data, width, height = self.verify(page)
        self.assertTrue(data and (width, height) == (1000, 760))

    @unittest.skipUnless(LIB, "requires the exact public script")
    def test_two_viewports_restore_without_download(self):
        for size in [(1366, 768), (1920, 1080)]:
            with self.subTest(size=size):
                data, width, height = self.verify(PAGE, viewport=size)
                self.assertEqual((width, height), (1000, 760))
                self.assertTrue(data.startswith(b"\x89PNG"))

    @unittest.skipUnless(LIB, "requires the exact public script")
    def test_deny_wrong_count_double_capture_navigation_and_user_data(self):
        for name, page, spec in [
            ("count", PAGE, dict(SPEC, after=SPEC["before"])),
            ("duplicate", PAGE.replace(b"link.click();", b"link.click();link.click();"), SPEC),
            ("frame", PAGE.replace(b"<body>", b"<body><iframe></iframe>"), SPEC),
            ("private", PAGE.replace(b"<body>", b"<body><input>"), SPEC),
            ("size", PAGE.replace(b"scale:2", b"scale:1"), SPEC),
            ("state", PAGE.replace(b"save.disabled=false",
                                   b"save.disabled=false;document.getElementById('count')"
                                   b".textContent='2'"), SPEC),
        ]:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "^PRINT_"):
                self.verify(page, spec)


if __name__ == "__main__":
    unittest.main()
