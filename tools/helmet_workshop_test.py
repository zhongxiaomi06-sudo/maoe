"""Synthetic free-play sessions using the observation protocol's public fixture keys."""

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import helmet_cook_test as cook  # noqa: E402
import helmet_drain_test as drain  # noqa: E402
import helmet_gesture_test as gesture  # noqa: E402
import helmet_parcel_test as parcel  # noqa: E402
import helmet_pour_test as pour  # noqa: E402
import helmet_prep_test as prep  # noqa: E402
import helmet_touch_test as touch  # noqa: E402
import helmet_transition_test as doors  # noqa: E402
import helmet_vessel_test as vessel  # noqa: E402
import helmet_wash_test as wash  # noqa: E402
import helmet_workshop as workshop  # noqa: E402

NODE = TOOLS.parent / "native/runtime/node_modules/node-bin-darwin-arm64/bin/node"


def fixture():
    transition = dict(
        doors.MAPPING, next=doors.SECOND, collect=gesture.COLLECT, pack=gesture.PACK,
        home=gesture.HOME, wash=wash.WASH, prep=prep.PREP, cut=prep.CUT, vessel=vessel.VESSEL,
        cook=cook.COOK, drain=drain.DRAIN,
        parcel=dict(parcel.PARCEL, stop="finish"), pour=pour.POUR,
    )
    return copy.deepcopy(dict(touch.TOUCH, transition=transition,
                              workshop=dict(chapter="chapter", guideText="text")))


# Deliberately permissive movement, stale hints, and non-identity pairing
# commands. The host must route real inputs without relying on a walkthrough.
CORE = b"""
export function initial(chapter="hat", prizes=[]){
  return {chapter,prizes:[...prizes],wearing:null,place:"atrium",
    crop:{present:false,spot:"branch",grade:"fresh"},
    carton:{present:false,spot:"store"},potState:"empty",potRoom:"atrium",potStart:0};
}
export function hint(s){
  return {source:"portal",text:"Visit "+s.place};
}
export function combine(a,b){
  const pairs={"pear:tray":"put:tray","pear:sink":"begin:rinse",
    "pear:cuttingboard":"carry:board","pear:cookpot":"pear:cookpot",
    "cookpot:fryer":"cookpot:fryer","cookpot:coolrack":"cookpot:coolrack",
    "carton:tray":"carton:tray","carton:coolrack":"carton:coolrack",
    "cookpot:carton":"cookpot:carton"};
  return pairs[a+":"+b]??null;
}
export function advance(s,cmd){
  const crop={...s.crop},box={...s.carton};
  const next={...s,crop,carton:box,prizes:[...s.prizes]};
  const home=s.place==="atrium";
  let signal=null;
  if(cmd.startsWith("go:"))next.place=cmd.slice(3);
  else if(cmd==="pluck"&&s.place==="garden"&&!crop.present)crop.present=true;
  else if(cmd==="fetchcarton"&&s.place==="store"&&!box.present)box.present=true;
  else if(cmd==="put:tray"&&crop.present&&crop.spot==="branch")crop.spot="basket";
  else if(cmd==="carton:tray"&&box.present&&box.spot==="store")box.spot="basket";
  else if(cmd==="carton:coolrack"&&home&&box.spot==="basket")box.spot="coolrack";
  else if(cmd==="begin:rinse"&&home&&crop.present&&crop.grade==="fresh"){
    crop.spot="basin";signal="finish:rinse";
  }else if(cmd==="finish:rinse"&&crop.spot==="basin")crop.grade="rinsed";
  else if(cmd==="carry:board"&&home&&crop.grade==="rinsed")crop.spot="cuttingboard";
  else if(cmd==="paringknife"&&home&&crop.spot==="cuttingboard"&&crop.grade==="rinsed")
    crop.grade="diced";
  else if(cmd==="pear:cookpot"&&home&&crop.grade==="diced"){
    crop.spot="cookpot";next.potState="diced";
  }else if(cmd==="cookpot:fryer"&&home&&s.potState==="diced"){
    next.potState="heating";next.potRoom="fryer";next.potStart=1;signal="potState";
  }else if(cmd==="finish:heat"&&s.potState==="heating")next.potState="cooked";
  else if(cmd==="cookpot:coolrack"&&home&&s.potState==="cooked"){
    next.potState="drained";next.potRoom="coolrack";
  }else if(cmd==="cookpot:carton"&&home&&s.potState==="drained"&&box.spot==="coolrack")
    signal="seal";
  else if(cmd==="seal"&&s.potState==="drained"){
    next.potState="empty";next.prizes.push("hat");next.wearing="hat";signal="awarded";
  }else return {progress:s,signal:null};
  return {progress:next,signal};
}
"""

_HARNESS = r"""
const check=require("node:assert/strict");
let now=0,timer=null;
const performance={now:()=>now};
function setTimeout(fn,delay){
  check.equal(timer,null);
  return timer={fn,delay};
}
function clearTimeout(id){
  check.equal(timer,id);
  timer=null;
}
function tick(ms){
  check.ok(timer);
  const fn=timer.fn;
  timer=null;now+=ms;fn();
  return fn;
}
const views=[],calls=[],plays=[],chosen=[],syncs=[],starts=[];
const original={
  initial(...args){starts.push(args);return initial(...args)},
  hint,combine,
  advance(s,cmd){calls.push(cmd);return advance(s,cmd)}
};
const core={};
for(const key of Object.keys(original))
  Object.defineProperty(core,key,{get:()=>original[key]});
const game=makeWorkshop(config,core,v=>views.push(v));
const handle={
  refresh(s,h){check.equal(this,handle);syncs.push([s,h])},
  choose(id){check.equal(this,handle);chosen.push(id)},
  playCut(cmd){check.equal(this,handle);plays.push(cmd)}
};
const view=game.view;
function start(){check.equal(game.start(handle),true)}
function pick(...ids){for(const id of ids)check.equal(game.pick(id),true,id)}
function drag(a,b){check.equal(game.drop(a,b),true,a+" "+b)}
function harvest(){
  pick("portal","archway","pluck","pear","tray","exitgate");
  check.equal(view().state.crop.spot,"basket");
}
function packaging(){
  pick("portal","passage","fetchcarton");
  drag("carton","tray");pick("exitgate","carton","coolrack");
  check.equal(view().state.carton.spot,"coolrack");
}
function wash(){
  drag("pear","sink");
  check.equal(view().pending,"wash");check.equal(timer.delay,2500);
}
function cook(){
  pick("pear","cuttingboard","paringknife");
  drag("pear","cookpot");drag("cookpot","fryer");
  check.equal(view().pending,"cook");check.equal(timer.delay,2000);
}
function pour(){
  drag("cookpot","carton");
  check.equal(view().pending,"pour");check.equal(timer.delay,1100);
}
function ready(){
  harvest();wash();tick(2500);cook();tick(2000);
  drag("cookpot","coolrack");packaging();pour();
}
"""


class WorkshopTest(unittest.TestCase):
    def run_js(self, assertions):
        cfg = fixture()
        workshop.validate(cfg)
        source = (
            '"use strict";\nconst config=' + json.dumps(cfg) + ";\n"
            + workshop.WORKSHOP + CORE.decode("ascii").replace("export ", "")
            + _HARNESS + assertions
        )
        subprocess.run(
            [NODE, "--input-type=commonjs", "--max-old-space-size=64", "-"],
            cwd=TOOLS.parent, input=source.encode("ascii"), timeout=8, check=True,
            env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"},
        )

    def test_mapping(self):
        good = fixture()
        workshop.validate(good)
        for extra in [None, {}, {"chapter": "place", "guideText": "text"},
                      {"chapter": "chapter", "guideText": "source"},
                      {"chapter": "prototype", "guideText": "text"},
                      {**good["workshop"], "script": "unsafe"}]:
            with self.assertRaises(ValueError):
                workshop.validate({**good, "workshop": extra})
        for key, value in [("doorId", "paringknife"), ("room", "atrium"),
                           ("stockId", "finish:heat")]:
            bad = fixture()
            bad["transition"]["parcel"][key] = value
            with self.assertRaises(ValueError):
                workshop.validate(bad)
        limited = fixture()
        del limited["transition"]["pour"]
        limited["transition"]["parcel"]["stop"] = "counter"
        with self.assertRaises(ValueError):
            workshop.validate(limited)

    def test_first_play_and_replay(self):
        self.run_js(r"""
          check.deepEqual(starts,[[]]);
          check.equal(views.length,0);check.equal(game.pick("portal"),false);
          start();check.equal(views.length,1);check.equal(syncs.length,0);
          check.equal(chosen.length,0);check.equal(view().text,"Visit atrium");
          check.throws(()=>{view().state.crop.present=true},TypeError);
          check.throws(()=>{views[0].hint.source="changed"},TypeError);
          ready();check.equal(view().done,false);
          const finalWake=tick(1100);
          check.equal(view().done,true);check.equal(view().pending,null);
          check.deepEqual(view().state.prizes,["hat"]);check.equal(view().state.wearing,"hat");
          check.deepEqual(plays,["paringknife","cookpot:carton"]);
          check.equal(syncs.length,calls.length);check.equal(chosen.at(-1),null);
          for(const [state,h] of syncs)check.deepEqual(h,hint(state));
          check.equal(game.pick("portal"),false);
          check.equal(game.drop("cookpot","carton"),false);
          finalWake();check.equal(views.filter(v=>v.done).length,1);
          game.restart();check.deepEqual(starts.at(-1),["hat",[]]);
          check.equal(view().done,false);check.equal(view().state.place,"atrium");
          check.equal(game.pick("portal"),false);
          start();ready();tick(1100);
          check.deepEqual(view().state.prizes,["hat"]);
          check.equal(views.filter(v=>v.done).length,2);
        """)

    def test_early_packaging_and_no_single_item_limit(self):
        self.run_js(r"""
          start();
          packaging();harvest();wash();tick(2500);cook();tick(2000);
          drag("cookpot","coolrack");pour();tick(1100);
          check.equal(view().done,true);
          game.restart();start();
          pick("portal","passage","fetchcarton","carton","tray","exitgate");
          harvest();
          check.equal(view().state.carton.spot,"basket");
          drag("carton","coolrack");
          check.equal(view().state.crop.spot,"basket");
        """)

    def test_doors_selection_and_wrong_targets(self):
        self.run_js(r"""
          start();check.equal(game.pick("archway"),false);check.equal(game.pick("exitgate"),false);
          pick("portal","exitgate","portal","passage","exitgate");
          pick("portal","archway","exitgate","portal","passage","fetchcarton","carton");
          check.equal(game.pick("exitgate"),false);check.equal(view().selected,null);
          check.equal(game.pick("archway"),false);check.equal(view().state.place,"store");
          pick("carton","carton");
          check.equal(game.drop("carton","void"),false);check.equal(view().selected,"carton");
          check.equal(game.cancel(),true);check.equal(view().selected,null);
          pick("carton","tray","carton","exitgate","portal","archway","pluck");
          check.equal(game.pick("exitgate"),false);check.equal(view().state.place,"garden");
          pick("pear","carton");check.equal(view().selected,"carton");
          drag("pear","tray");check.equal(view().selected,null);
          pick("pear","exitgate","pear");
          const old=view().state;
          check.equal(game.pick("cuttingboard"),false);
          check.equal(view().state,old);check.equal(view().selected,null);
          check.equal(calls.at(-1),"carry:board");
          check.equal(game.pick("paringknife"),false);check.deepEqual(plays,[]);
          check.equal(game.pick("seal"),false);check.equal(game.pick("go:loft"),false);
          check.equal(game.drop("cookpot","carton"),false);
          check.equal(view().done,false);check.equal(timer,null);
        """)

    def test_resolve_latest_state_after_moves_during_each_timer(self):
        self.run_js(r"""
          start();harvest();wash();
          check.equal(game.drop("pear","sink"),false);
          check.equal(calls.filter(x=>x==="begin:rinse").length,1);
          tick(2499);check.equal(timer.delay,1);
          pick("portal","passage","fetchcarton");
          const late=tick(1);
          check.equal(view().state.place,"store");check.equal(view().state.carton.present,true);
          check.equal(view().state.crop.grade,"rinsed");check.equal(view().pending,null);
          drag("carton","tray");pick("exitgate");cook();
          late();check.equal(view().pending,"cook");
          drag("carton","coolrack");pick("portal");tick(2005);
          check.equal(view().state.place,"loft");check.equal(view().state.carton.spot,"coolrack");
          pick("exitgate");drag("cookpot","coolrack");pour();
          check.equal(game.drop("cookpot","carton"),false);
          pick("portal");tick(1100);check.equal(view().done,true);
          check.equal(view().state.place,"loft");
        """)

    def test_background_completion_preserves_only_a_live_parcel_pick(self):
        self.run_js(r"""
          start();harvest();wash();
          pick("portal","passage","fetchcarton","carton");
          tick(2500);
          check.equal(view().selected,"carton");check.equal(chosen.at(-1),"carton");
          check.equal(views.at(-1).selected,"carton");check.equal(view().pending,null);
          pick("tray");
          check.equal(view().state.carton.spot,"basket");check.equal(view().selected,null);
          pick("carton","exitgate");check.equal(view().selected,null);
          cook();pick("carton");tick(2000);
          check.equal(view().selected,"carton");check.equal(chosen.at(-1),"carton");
          pick("coolrack");check.equal(view().selected,null);
          drag("cookpot","coolrack");pour();pick("carton");tick(1100);
          check.equal(view().done,true);check.equal(chosen.at(-1),null);
          check.equal(view().selected,null);
          game.restart();start();packaging();harvest();wash();pick("carton");tick(2500);
          check.equal(view().selected,"carton");
          cook();pick("carton");game.cancel();tick(2000);
          check.equal(view().selected,null);check.equal(chosen.at(-1),null);
        """)

    def test_background_completion_does_not_restore_inaccessible_or_changed_items(self):
        self.run_js(r"""
          start();harvest();wash();pick("carton");tick(2500);
          check.equal(chosen.at(-1),null);
          cook();pick("pear");tick(2000);check.equal(view().selected,null);
          game.restart();start();packaging();harvest();wash();
          pick("portal","carton");tick(2500);check.equal(view().selected,null);
          for(const change of [s=>s.carton.present=false,s=>s.place="atrium",
                                s=>s.carton.spot="basket"]){
            const altered=makeWorkshop(config,{...original,advance(s,cmd){
              const out=advance(s,cmd);
              if(cmd==="finish:rinse")change(out.progress);
              return out;
            }},()=>{});
            altered.start(handle);
            for(const id of ["portal","archway","pluck","pear","tray","exitgate","pear","sink",
                             "portal","passage","fetchcarton","carton"])check.ok(altered.pick(id));
            tick(2500);
            check.equal(altered.view().selected,null);check.equal(chosen.at(-1),null);
            altered.close();
          }
        """)

    def test_restart_or_destroy_with_pending_work(self):
        self.run_js(r"""
          for(const schedule of [()=>{harvest();wash()},()=>{
            harvest();wash();tick(2500);cook();
          },ready]){
            start();schedule();
            const stale=timer.fn;
            game.restart();
            check.equal(timer,null);check.equal(view().pending,null);
            start();schedule();
            const latest=view(),live=timer;
            stale();check.equal(view().state,latest.state);check.equal(live,timer);
            check.equal(view().done,false);game.restart();
          }
          start();ready();const stale=timer.fn,count=views.length;
          game.close();game.close();stale();
          check.equal(timer,null);check.equal(view(),null);check.equal(views.length,count);
          check.equal(game.pick("portal"),false);check.equal(game.restart(),false);
        """)

    def test_removes_only_current_prize_and_consumes_invalid_pairing(self):
        self.run_js(r"""
          const alternate=makeWorkshop(config,{...original,
            initial(...args){
              if(args.length)check.deepEqual(args,["hat",["other"]]);
              return args.length?initial(...args):initial("hat",["other"]);
            },
            combine(a,b){return b==="portal"?"blocked":combine(a,b)}
          },()=>{});
          alternate.start(handle);alternate.pick("cookpot");
          check.equal(alternate.pick("portal"),false);
          check.equal(alternate.view().state.place,"atrium");
          check.equal(alternate.view().selected,null);
          alternate.restart();check.deepEqual(alternate.view().state.prizes,["other"]);
        """)

    def test_invalid_result_never_announces_completion(self):
        for fault in ['out.signal=null', 'out.progress.prizes.push("hat")',
                      'out.progress.wearing=null', 'out.progress.prizes=[]']:
            self.run_js(r"""
              const fallback=original.advance;
              const altered=makeWorkshop(config,{...original,advance(s,cmd){
                const out=fallback(s,cmd);
                if(cmd==="seal"){FAULT}
                return out;
              }},v=>views.push(v));
              altered.start(handle);
              for(const id of ["portal","archway","pluck","pear","tray","exitgate","pear","sink"])
                check.ok(altered.pick(id));
              tick(2500);
              for(const id of ["pear","cuttingboard","paringknife","pear","cookpot",
                               "cookpot","fryer"])check.ok(altered.pick(id));
              tick(2000);
              for(const id of ["cookpot","coolrack","portal","passage","fetchcarton",
                               "carton","tray","exitgate","carton","coolrack","cookpot","carton"])
                check.ok(altered.pick(id));
              check.throws(()=>tick(1100),/WORKSHOP/);
              check.equal(views.some(v=>v.done),false);check.equal(altered.view(),null);
            """.replace("FAULT", fault))

    def test_reentry_and_handle_integrity(self):
        self.run_js(r"""
          const reentrant=makeWorkshop(config,core,()=>{
            check.equal(reentrant.pick("portal"),false);
            check.equal(reentrant.restart(),false);
          });
          reentrant.start(handle);
          check.equal(reentrant.view().state.place,"atrium");
          check.equal(reentrant.pick("portal"),true);
          check.equal(reentrant.view().state.place,"loft");
          check.throws(()=>game.start({...handle,get choose(){throw Error("GETTER")}}),/WORKSHOP/);
          check.equal(view(),null);
          check.throws(()=>makeWorkshop(config,{...original,initial:async()=>({})},()=>{}),
                       /WORKSHOP/);
          check.throws(()=>makeWorkshop(config,Object.create(original),()=>{}),/WORKSHOP/);
        """)


if __name__ == "__main__":
    unittest.main()
