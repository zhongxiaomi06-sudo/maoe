// Deliberately synthetic sibling. Two distinct presses with a movement each
// finish this fixture in any direction. No project data or launcher is run.
import {createHash} from 'node:crypto'
import {example as heating} from './helmet-heating-fixture.mjs'
import {analyze,analyzeHold,analyzeHoldSources,analyzeHoldIsolation} from './helmet-gesture.mjs'

const sha=text=>createHash('sha256').update(text,'utf8').digest('hex')
const sample=`sampleTable.orbit=function(ctx){
  const chapter=ctx.chapter;
  const stage=ctx.stage;
  backdrop(stage,chapter.back);
  const base=layer(stage);
  const middle=layer(stage);
  const front=layer(stage);
  const panel=node("div","panel");
  const handle=node("div","handle");
  panel.style.position="absolute";
  panel.style.left="50%";
  panel.style.top="49%";
  panel.style.width="86%";
  panel.style.transform="translate(-50%,-50%)";
  const initial=image(chapter.before,"","");
  const final=image(chapter.after,"","");
  const hand=image(chapter.hand||"tiles/grip.png","","");
  initial.style.width="100%";
  Object.assign(final.style,{
    position:"absolute",inset:"0",width:"100%",height:"100%",
    objectFit:"contain",opacity:"0",transition:"opacity 0s"
  });
  panel.appendChild(initial);
  panel.appendChild(final);
  base.appendChild(panel);
  const pieces=(chapter.items||[]).map(function(item){
    const piece=position(item.src,item.x,item.y,item.w,{});
    middle.appendChild(piece);
    return piece;
  });
  handle.appendChild(hand);
  middle.appendChild(handle);
  front.appendChild(position("tiles/sprig.png",15,25,16,{}));
  front.appendChild(position("tiles/cloud.png",82,70,18,{}));
  light(stage);
  const mark=meter(stage,0,3);
  const pulse=makePulse(stage);
  let held=false;
  let moved=false;
  let half=false;
  let finished=false;
  function press(){
    if(finished||held)return;
    moved=false;
    held=true;
    sound.hit();
  }
  function move(event){
    if(!held||moved||finished)return;
    moved=true;
    if(!half){
      half=true;
      final.style.opacity="0.3";
      return;
    }
    finished=true;
    const box=stage.getBoundingClientRect();
    const x=event.clientX-box.left;
    const y=event.clientY-box.top;
    const r=Math.sqrt(x*x+y*y);
    const a=Math.abs(Math.atan2(y,x));
    const dx=Math.min(Math.PI,Math.max(0,a));
    const dy=Math.min(Math.PI*2,Math.max(0,r));
    const size=Math.min(Math.ceil(Math.PI),Math.floor(Math.PI+1));
    pulse.flash("dot",dx+Math.random(),dy+Math.random(),size+Math.random());
    pulse.flash("glow",x+Math.random(),y+Math.random(),Math.PI+Math.random());
    pulse.flash("spark",Math.random()*x,Math.random()*y,Math.random()+Math.random());
    pulse.wisp(x+Math.random(),y+Math.random());
    final.style.opacity=String(1);
    if(mark.children)Array.prototype.forEach.call(mark.children,function(dot,index){
      dot.classList.toggle("on",index<3);
    });
    sound.done();
    complete(ctx);
  }
  function stop(){held=false}
  stage.addEventListener("pointerdown",press);
  stage.addEventListener("pointermove",move);
  stage.addEventListener("pointerup",stop);
  stage.addEventListener("pointerleave",stop);
  stage.addEventListener("pointercancel",stop);
};`

export function example(edit=s=>s){
  const {data:{original,hold}}=heating()
  const text=edit(sample),marker='throw "DISCARDED_START"'
  original.source=original.source.replace(marker,()=>text+'\n'+marker)
  original.sha256=sha(original.source)
  const root=analyze(original,true,true,true,true,true)
  const proofs=[root,root.session,root.display,root.isolation,root.ports,root.context].map(r=>r.proof)
  const data={original,proofs,hold}
  data.history=analyzeHold(data).proof
  data.sources=analyzeHoldSources(data).proof
  const scope={data,isolation:analyzeHoldIsolation(data).proof,orbit:sha(text)}
  const local=['c0.webp','c1.png','c2.png','c3.png','c4.png','c5.png','a5.png',
    'c7.png','c8.png','a7.png','a9.webp']
  const fixed=['tiles/sprig.png','tiles/cloud.png','tiles/grip.png'].map(sha)
  const chapter={back:local[0],badge:local[1],before:local[2],after:local[1],
    items:local.slice(3,7).map((src,i)=>({src,x:35+i*15,y:54,w:10})),hand:local[7]}
  return {scope,chapter,local,fixed}
}
