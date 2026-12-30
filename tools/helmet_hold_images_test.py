"""Four-frame binding against synthetic DOM nodes and the real round manager."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helmet_hold_clock import HOLD_CLOCK  # noqa: E402
from helmet_hold_images import HOLD_IMAGES  # noqa: E402
from helmet_session_test import simulate  # noqa: E402

DOM = r"""
const document={URL:"https://offline.invalid/game/",baseURI:"https://offline.invalid/game/"};
class HTMLElement{
  constructor(tag="div"){
    this.localName=tag;
    this.ownerDocument=document;
    this.parentElement=null;
    this.attributes=new Map();
  }
  contains(node){
    for(let p=node;p;p=p.parentElement)if(this===p)return true;
    return false;
  }
  closest(tag){
    for(let p=this;p;p=p.parentElement)if(p.localName===tag)return p;
    return null;
  }
  get isConnected(){return page.contains(this)}
  getAttribute(key){return this.attributes.get(key)??null}
  hasAttribute(key){return this.attributes.has(key)}
  setAttribute(key,value){
    log.push([key,value]);
    if(this.write)this.write(key,value);
    else this.attributes.set(key,value);
  }
}
class HTMLImageElement extends HTMLElement{
  constructor(src){
    super("img");
    this.attributes.set("src",src);
  }
}
const page=new HTMLElement("body"),root=new HTMLElement(),stage=new HTMLElement();
const names=["f0.png","f_1.webp","f-2.png","f3.webp"],list=names.slice();
const img=new HTMLImageElement(list[0]),lease=rounds.begin();
function mount(){root.parentElement=page;stage.parentElement=root;img.parentElement=stage}
function create(){return makeHoldImages(lease,root,list,names)}
function rejected(fn){assert.throws(fn,/HOLD_IMAGE/)}
"""


def run_images(example):
    simulate(DOM + HOLD_IMAGES + "\n" + example)


class HoldImages(unittest.TestCase):
    def test_detached_bind_then_connected_sequence_no_reload_of_initial_frame(self):
        self.assertTrue(HOLD_IMAGES.isascii())
        run_images(r"""
const api=create(),{bind,frame}=api;
assert(Object.isFrozen(api)&&Object.isFrozen(list));
assert.deepEqual(Object.keys(api).sort(),["bind","frame"]);
assert.equal(globalThis.makeHoldImages,undefined);
img.parentElement=stage;
bind(img);
rejected(()=>frame(img,list,0));
mount();
frame(img,list,0);
assert.deepEqual(log,[]);
for(let i=1;i<4;i++){
  frame(img,list,i);
  assert.equal(img.getAttribute("src"),names[i]);
}
assert.deepEqual(log,names.slice(1).map(s=>["src",s]));
rejected(()=>frame(img,list,3));
rejected(()=>frame(img,list,4));
assert.equal(log.length,3);
""")

    def test_untrusted_values_and_list_order_fail_before_writes(self):
        run_images(r"""
const bad=[NaN,undefined,false,3,{},["x.png"],new String("x.png"),"",
  "x","a/b.png","a\\b.webp","../f.png","./f.png","//cdn.invalid/0.png",
  "https://cdn.invalid/a.png","http:x.png","file:///f.webp","data:x.png",
  "cdn.invalid.png","a%2eb.png","a.png?0","a.webp#frag","a.jpg","a.PNG",
  "a.png\n","a.png\x00","x .png","\u4e00.png","a".repeat(65)+".png"];
for(const value of bad){
  const input=list.slice(); input[2]=value;
  rejected(()=>makeHoldImages(lease,root,input,input.slice()));
}
rejected(()=>makeHoldImages(lease,root,list,list));
rejected(()=>makeHoldImages(lease,root,list,names.slice().reverse()));
for(const input of [names.slice(0,3),[...names,"z.png"],[...names.slice(0,3),"f0.png"],
    [...names.slice(0,3),"F0.png"]]){
  rejected(()=>makeHoldImages(lease,root,input,input.slice()));
}
assert.deepEqual(log,[]);
""")

    def test_array_identity_holes_prototypes_and_hidden_properties(self):
        run_images(r"""
let reads=0;
const getter=list.slice(),extra=list.slice(),hole=list.slice(),hidden=list.slice();
Object.defineProperty(getter,1,{get(){reads++;return names[1]}});
Object.defineProperty(extra,Symbol("extra"),{get(){reads++;}});
delete hole[2];
Object.defineProperty(hidden,1,{enumerable:false});
for(const bad of [null,{},new Uint8Array(4),{...list,length:4},getter,extra,hole,hidden,
    Object.setPrototypeOf(list.slice(),null),Object.assign(list.slice(),{x:1})]){
  rejected(()=>makeHoldImages(lease,root,bad,names));
  rejected(()=>makeHoldImages(lease,root,list,bad));
}
const {bind,frame}=create();
mount();bind(img);
assert.throws(()=>{list[1]="tampered.png"},TypeError);
rejected(()=>frame(img,getter,0));
rejected(()=>frame(img,list.slice(),0));
assert.equal(reads,0);
assert.deepEqual(log,[]);
""")

    def test_binding_restricts_node_initial_source_and_document(self):
        run_images(r"""
mount();
rejected(()=>makeHoldImages(null,root,list,names));
rejected(()=>makeHoldImages(lease,{},list,names));
const {bind,frame}=create();
rejected(create);
rejected(()=>frame(img,list,0));
for(const node of [null,{},new HTMLElement("img"),new HTMLImageElement("https://x/f0.png"),
    new HTMLImageElement("./f0.png"),new HTMLImageElement(list[1])]){
  rejected(()=>bind(node));
}
img.ownerDocument={};
rejected(()=>bind(img));
img.ownerDocument=document;
img.parentElement=page;
rejected(()=>bind(img));
mount();
bind(img);
rejected(()=>bind(img));
const copy=new HTMLImageElement(names[0]);
copy.parentElement=stage;
rejected(()=>bind(copy));
rejected(()=>frame(copy,list,0));
assert.deepEqual(log,[]);
""")

    def test_no_source_selection_override_or_foreign_base(self):
        run_images(r"""
const {bind,frame}=create();
mount();
const picture=new HTMLElement("picture");
picture.parentElement=root;
stage.parentElement=picture;
rejected(()=>bind(img));
stage.parentElement=root;
img.attributes.set("srcset","");
rejected(()=>bind(img));
img.attributes.delete("srcset");
bind(img);frame(img,list,0);
img.attributes.set("srcset","other.png 2x");
rejected(()=>frame(img,list,1));
img.attributes.delete("srcset");
stage.parentElement=picture;
rejected(()=>frame(img,list,1));
stage.parentElement=root;
document.baseURI="https://elsewhere.invalid/";
rejected(()=>frame(img,list,1));
assert.deepEqual(log,[]);
""")

    def test_order_type_unmount_and_source_drift(self):
        run_images(r"""
const {bind,frame}=create();
mount();bind(img);
for(const n of [null,undefined,false,-1,1,2,3,4,-0,"0",.25,NaN,Infinity])
  rejected(()=>frame(img,list,n));
frame(img,list,0);
for(const n of [0,2,3,4,"1",1.5])rejected(()=>frame(img,list,n));
img.parentElement=page;
rejected(()=>frame(img,list,1));
mount();root.parentElement=null;
rejected(()=>frame(img,list,1));
mount();img.attributes.set("src",list[3]);
rejected(()=>frame(img,list,1));
assert.deepEqual(log,[]);
img.attributes.set("src",list[0]);
frame(img,list,1);
assert.deepEqual(log,[["src",names[1]]]);
""")

    def test_restart_and_close_reject_old_nodes_and_ports(self):
        run_images(r"""
mount();
const old=create();
old.bind(img);old.frame(img,list,0);
const next=makeHoldImages(rounds.begin(),root,list,names);
rejected(create);
rejected(()=>old.frame(img,list,1));
rejected(()=>next.bind(img));
const fresh=new HTMLImageElement(names[0]);
fresh.parentElement=stage;
next.bind(fresh);
rejected(()=>old.frame(fresh,list,1));
rejected(()=>next.frame(img,list,0));
next.frame(fresh,list,0);
rounds.close();
rejected(()=>next.frame(fresh,list,1));
assert.deepEqual(log,[]);
""")

    def test_original_progress_drives_image_port_across_pause_and_restart(self):
        simulate(DOM + HOLD_CLOCK + HOLD_IMAGES + r"""
const {bind,frame}=create(),clock=makeHoldClock(lease);
const verified=names.slice();
names[1]="replacement.png";
mount();bind(img);frame(img,list,0);
let stageIndex=1,beats=0;
function press(){
  clock.setInterval(()=>{
    if(++beats<3)return;
    beats=0;
    stageIndex++;
    frame(img,list,stageIndex-1);
    if(stageIndex===4)clock.setTimeout(()=>log.push("stale"),700);
  },260);
}
press();
wake(job(),260);wake(job(),520);
const stale=job();
clock.pause();
wake(stale,800);
assert.deepEqual(log,[]);
press();
for(let i=0;i<7;i++)wake(job(),time+260);
assert.deepEqual(log,verified.slice(1).map(s=>["src",s]));
const pending=job();
time+=699;
const fresh=makeHoldImages(rounds.begin(),root,list,verified);
const another=new HTMLImageElement(verified[0]);
another.parentElement=stage;
fresh.bind(another);fresh.frame(another,list,0);
wake(pending,time+1);
assert.equal(log.length,3);
assert.equal(another.getAttribute("src"),verified[0]);
""")

    def test_throw_silent_write_failure_and_reentry_do_not_advance(self):
        run_images(r"""
const {bind,frame}=create();
mount();bind(img);frame(img,list,0);
img.write=()=>{throw Error("WRITE")};
assert.throws(()=>frame(img,list,1));
rejected(()=>frame(img,list,2));
img.write=()=>{};
rejected(()=>frame(img,list,1));
rejected(()=>frame(img,list,2));
img.write=(key,value)=>{
  rejected(()=>frame(img,list,1));
  img.attributes.set(key,value);
};
frame(img,list,1);
assert.deepEqual(log,Array(3).fill(["src",names[1]]));
img.write=(key,value)=>{
  img.attributes.set(key,value);
  rounds.end();
};
rejected(()=>frame(img,list,2));
rejected(()=>frame(img,list,3));
assert.equal(log.length,4);
""")


if __name__ == "__main__":
    unittest.main()
