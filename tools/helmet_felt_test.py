"""Synthetic two-chapter sessions. No game modules, artwork, or browser."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import helmet_workshop as workshop  # noqa: E402
import helmet_workshop_test as base  # noqa: E402


def fixture():
    return dict(base.fixture(), felt=dict(
        material="wool", product="scarf", blueprint="design", started="working",
        count="strokes", award="wrap", shop="market", shopDoor="shopdoor",
        shopGo="go:market", studio="studio", studioDoor="studiodoor", studioGo="go:studio",
        stockId="fetchwool", designId="drawing", toolId="needle", confirm="begin",
        mat="pad", character="model", worn="neck", effect="dressed", collectionId="prizes",
    ))


# The same four exports as the one-chapter fixture. Commands intentionally
# check less than the host, in particular for movement, packing and wearing.
CORE = base.CORE.replace(b"export function ", b"function first_") + b"""
export function initial(chapter="hat",prizes=[]){
  const state=first_initial(chapter,prizes);
  return {...state,wearing:prizes[prizes.length-1]??null,
    wool:{present:false,spot:"market"},scarf:{present:false,spot:"studio"},
    design:null,working:false,strokes:0};
}
export function hint(s){
  if(s.wearing==="wrap")return {source:"prizes",text:"See both"};
  return first_hint(s);
}
export function combine(a,b){
  const cmd=a+":"+b;
  if(["wool:tray","wool:pad","scarf:tray","scarf:model"].includes(cmd))return cmd;
  return first_combine(a,b);
}
export function advance(s,cmd){
  if(s.chapter!=="wrap")return first_advance(s,cmd);
  const wool={...s.wool},scarf={...s.scarf};
  const next={...s,wool,scarf,prizes:[...s.prizes]};
  let signal=null;
  if(cmd==="fetchwool"&&s.place==="market"&&!wool.present)wool.present=true;
  else if(cmd==="drawing"&&s.place==="studio")next.design="wrap";
  else if(cmd==="begin"&&s.design==="wrap")next.working=true;
  else if(cmd==="wool:tray"&&wool.present)wool.spot="basket";
  else if(cmd==="wool:pad"&&s.place==="studio"&&s.working)wool.spot="pad";
  else if(cmd==="needle"&&s.place==="studio"&&wool.spot==="pad"&&s.strokes<8){
    next.strokes+=1;
    if(next.strokes===8)scarf.present=true;
  }else if(cmd==="scarf:tray"&&scarf.present)scarf.spot="basket";
  else if(cmd==="scarf:model"&&s.place==="atrium"&&scarf.present){
    scarf.spot="neck";next.wearing="wrap";next.prizes.push("wrap");signal="dressed";
  }else return first_advance(s,cmd);
  return {progress:next,signal};
}
"""

_HELPERS = r"""
function secondChapter(){
  start();ready();check.equal(game.advanceChapter(),false);
  tick(1100);
  const next=game.advanceChapter();
  check.equal(next.second,true);check.equal(next.stitches,0);
  check.equal(next.state.wearing,"hat");check.equal(next.state.place,"atrium");
  check.deepEqual(starts.at(-1),["wrap",["hat"]]);
  check.equal(game.pick("portal"),false);start();
}
function enterStudio(){
  pick("portal","shopdoor","fetchwool","wool","tray","studiodoor");
}
function approve(){
  pick("drawing");
  check.equal(view().confirming,true);check.equal(view().state.design,"wrap");
  check.equal(game.confirm(),true);check.equal(view().confirming,false);
  check.equal(view().state.working,true);
}
function stitch(){
  drag("wool","pad");
  for(let i=1;i<=8;i++){
    pick("needle");
    check.equal(view().stitches,i);
    check.equal(view().state.scarf.present,i===8);
  }
}
"""


class FeltTest(unittest.TestCase):
    def run_js(self, assertions, core=CORE):
        cfg = fixture()
        workshop.validate(cfg)
        source = (
            '"use strict";\nconst config=' + json.dumps(cfg) + ";\n"
            + workshop.WORKSHOP + core.decode("ascii").replace("export ", "")
            + base._HARNESS + _HELPERS + assertions
        )
        subprocess.run(
            [base.NODE, "--input-type=commonjs", "--max-old-space-size=64", "-"],
            cwd=TOOLS.parent, input=source.encode("ascii"), timeout=8, check=True,
            env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        )

    def test_worn_badges_are_separate_from_the_pattern(self):
        from xml.etree import ElementTree

        import helmet_workshop_page as page

        self.assertEqual(page.page({}), page.HTML)
        markup = page.page(fixture()).decode()
        header, result = markup.split('<section id="result"')
        result, design = result.split('<section id="design"')
        self.assertEqual(header.count(page._PIG), 1)
        self.assertEqual(design.count(page._PIG), 1)
        self.assertNotIn(page._PIG, result)
        self.assertIn(page._finished_badges(), result)
        felt, fries = ElementTree.fromstring("<root>"+page._finished_badges()+"</root>")
        self.assertEqual((felt.get("class"), fries.get("class")), ("badge feltIcon", "badge"))
        self.assertEqual(len(felt.findall("./g/ellipse")), 4)
        self.assertEqual(len(fries.findall("./g/g/path")), 18)
        self.assertNotRegex(page._finished_badges(), r"(?i)href|src=|onload|script|url\(")
        self.assertEqual(markup.count('id="again"'), 1)
        self.assertEqual(markup.count('id="nextChapter"'), 1)

    def test_mapping(self):
        cfg = fixture()
        workshop.validate(cfg)
        self.assertEqual(cfg["felt"]["collectionId"], cfg["transition"]["pour"]["collection"])
        for change in [
            {"material": "place"}, {"product": "wool"}, {"blueprint": "prototype"},
            {"toolId": "drawing"}, {"confirm": "go:market"}, {"shop": "loft"},
            {"award": "hat"}, {"award": "drawing"}, {"worn": "model"}, {"mat": "basket"},
            {"effect": "awarded"},
            {"studioDoor": "shopdoor"}, {"other": "unknown"}, {"count": 0},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                workshop.validate(dict(cfg, felt={**cfg["felt"], **change}))
        for bad in [None, {}, []]:
            with self.assertRaises(ValueError):
                workshop.validate(dict(cfg, felt=bad))

    def test_both_chapters_and_replay(self):
        self.run_js("""
          secondChapter();enterStudio();approve();stitch();
          check.equal(game.pick("needle"),false);
          check.equal(game.pick("exitgate"),false);
          check.equal(game.pick("shopdoor"),false);
          check.equal(game.drop("scarf","model"),false);
          pick("scarf","tray","exitgate","scarf","model");
          const result=view();
          check.ok(result.done&&result.second);
          check.equal(result.state.scarf.spot,"neck");
          check.equal(result.state.wearing,"wrap");
          check.equal(result.hint.source,"prizes");
          check.deepEqual(result.state.prizes,["hat","wrap"]);
          check.equal(game.pick("portal"),false);
          check.equal(game.drop("scarf","model"),false);
          check.equal(game.advanceChapter(),false);
          const replay=game.restart();
          check.deepEqual(starts.at(-1),["wrap",["hat"]]);
          check.ok(replay.second&&!replay.done&&!replay.confirming);
          check.equal(replay.stitches,0);check.equal(replay.state.wearing,"hat");
          check.deepEqual(replay.state.prizes,["hat"]);
          start();enterStudio();approve();stitch();
          drag("scarf","tray");pick("exitgate");drag("scarf","model");
          check.deepEqual(view().state.prizes,["hat","wrap"]);
          check.equal(timer,null);
        """)

    def test_locking_rooms_and_carrying(self):
        self.run_js("""
          check.equal(game.advanceChapter(),false);start();
          check.equal(game.confirm(),false);
          check.equal(view().second,false);check.equal(view().stitches,0);
          pick("portal");
          for(const id of ["shopdoor","studiodoor","wool","drawing","begin"])
            check.equal(game.pick(id),false);
          check.equal(game.drop("wool","tray"),false);
          pick("exitgate");game.restart();
          secondChapter();
          check.equal(game.pick("shopdoor"),false);
          pick("portal");
          for(const id of ["passage","studiodoor","carton","fetchcarton"])
            check.equal(game.pick(id),false);
          pick("exitgate");harvest();
          pick("portal","shopdoor","fetchwool");
          check.equal(game.pick("exitgate"),false);
          check.equal(game.pick("studiodoor"),false);
          check.equal(game.pick("fetchwool"),false);
          check.equal(game.drop("wool","pad"),false);
          drag("wool","tray");pick("exitgate");
          check.equal(view().state.wool.spot,"basket");
          check.equal(view().state.crop.spot,"basket");
          pick("portal","shopdoor","studiodoor");
          check.equal(game.drop("wool","pad"),false);
          check.equal(game.pick("needle"),false);
          check.equal(game.pick("scarf"),false);
          check.equal(game.drop("scarf","model"),false);
          approve();pick("wool","pad","shopdoor","exitgate");
          check.equal(game.pick("wool"),false);
          check.equal(game.drop("wool","tray"),false);
          pick("portal","shopdoor","studiodoor","needle");
          check.equal(view().stitches,1);
        """)

    def test_design_first_and_explicit_confirmation(self):
        self.run_js("""
          secondChapter();pick("portal","shopdoor","studiodoor");
          check.equal(game.confirm(),false);pick("drawing");
          const state=view().state;
          check.equal(state.working,false);check.equal(state.design,"wrap");
          check.equal(view().confirming,true);
          const before=calls.length;
          for(const id of ["begin","exitgate","shopdoor","needle","drawing"])
            check.equal(game.pick(id),false);
          check.equal(game.cancel(),false);
          check.equal(game.drop("wool","pad"),false);
          check.equal(view().state,state);check.equal(calls.length,before);
          check.equal(game.confirm(),true);check.equal(calls.at(-1),"begin");
          check.equal(game.confirm(),false);check.equal(view().confirming,false);
          check.equal(game.pick("needle"),false);check.equal(game.drop("wool","pad"),false);
          pick("shopdoor","fetchwool","wool");
          check.equal(game.drop("wool","unknown"),false);
          check.equal(view().selected,"wool");
          pick("tray","studiodoor");
          stitch();drag("scarf","tray");pick("shopdoor","exitgate");drag("scarf","model");
          check.deepEqual(view().state.prizes,["hat","wrap"]);
          check.equal(calls.filter(x=>x==="needle").length,8);
          check.equal(calls.filter(x=>x==="begin").length,1);
        """)

    def test_restart_and_disposal_during_prompt(self):
        self.run_js("""
          secondChapter();enterStudio();pick("drawing");
          check.equal(view().confirming,true);
          const v=game.restart();
          check.ok(v.second&&!v.confirming&&!v.state.working);
          check.equal(game.confirm(),false);
          start();check.equal(game.confirm(),false);
          enterStudio();pick("drawing");game.close();
          check.equal(view(),null);check.equal(game.confirm(),false);
          check.equal(game.advanceChapter(),false);
          check.equal(game.restart(),false);
        """)

    def test_background_work_cannot_confirm_or_reaward_first(self):
        self.run_js("""
          secondChapter();harvest();wash();enterStudio();pick("drawing");tick(2500);
          check.ok(view().confirming&&!view().state.working);
          check.equal(game.confirm(),true);
          stitch();drag("scarf","tray");pick("exitgate");
          cook();tick(2000);drag("cookpot","coolrack");
          check.equal(game.drop("cookpot","carton"),false);
          check.equal(game.drop("carton","coolrack"),false);
          check.equal(timer,null);
          check.equal(calls.filter(x=>x==="cookpot:carton").length,1);
          check.deepEqual(view().state.prizes,["hat"]);
          drag("scarf","model");check.ok(view().done);
        """)

    def test_no_old_timer_after_wearing(self):
        self.run_js("""
          secondChapter();enterStudio();approve();stitch();
          drag("scarf","tray");pick("exitgate");
          harvest();wash();const old=timer.fn;
          drag("scarf","model");check.equal(timer,null);
          old();check.ok(view().done);check.deepEqual(view().state.prizes,["hat","wrap"]);
          check.equal(view().pending,null);
          game.restart();start();old();check.equal(view().stitches,0);
          check.deepEqual(view().state.prizes,["hat"]);
        """)

    def test_reject_wrong_pair_and_abnormal_results(self):
        self.run_js("""
          secondChapter();pick("portal","shopdoor","fetchwool","wool");
          check.equal(game.pick("tray"),false);
          check.equal(view().selected,null);check.equal(view().state.wool.spot,"market");
          check.equal(game.drop("wool","tray"),false);
          check.equal(calls.at(-1),"fetchwool");
        """, CORE.replace(b"return cmd;", b'return "wool:pad";'))
        play = """
          secondChapter();enterStudio();approve();stitch();drag("scarf","tray");
          pick("exitgate");drag("scarf","model");
        """
        for old, new in [
            (b"design:null", b"design:undefined"),
            (b"design:null", b'design:""'),
            (b"next.strokes+=1", b"next.strokes+=2"),
            (b'next.design="wrap"', b'next.design="wrap",next.working=true'),
            (b"next.strokes===8", b"next.strokes===7"),
            (b'next.prizes.push("wrap")', b'next.prizes.push("wrap","wrap")'),
            (b'signal="dressed"', b'signal="awarded"'),
            (b'scarf.spot="neck"', b'scarf.spot="model"'),
            (b'source:"prizes"', b'source:"prizes",target:null'),
        ]:
            with self.subTest(old=old, new=new):
                self.assertIn(old, CORE)
                self.run_js(
                    "check.throws(()=>{" + play + "},/WORKSHOP/);check.equal(view(),null);",
                    CORE.replace(old, new),
                )


if __name__ == "__main__":
    unittest.main()
