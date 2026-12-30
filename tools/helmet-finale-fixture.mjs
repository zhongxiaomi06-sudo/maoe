// Only synthetic siblings and fully recalculated history. Nothing is executed.
import {createHash} from 'node:crypto'
import {example} from './helmet-orbit-fixture.mjs'
import {analyze as orbit} from './helmet-orbit.mjs'
import {analyze,analyzeHold,analyzeHoldSources,analyzeHoldIsolation} from './helmet-gesture.mjs'

export const hash=s=>createHash('sha256').update(s,'utf8').digest('hex')
const notice='function displayTip(stage,label){throw "NO_TIP"}'
const phrase='function readLabel(book,index,key){throw "NO_LOOKUP"}'
const base=example().scope
const writes=Array.from({length:21},(_,i)=>'  frame.style.opacity="'+(i%2)+'";').join('\n')
const noise=Array.from({length:10},()=> '  Math.random();').join('\n')
const section=`sampleTable.finishPage=function(ctx){
  const plan=ctx.chapter;
  const stage=ctx.stage;
  backdrop(stage,plan.back);
  const panel=layer(stage);
  const frame=node("div","item");
  const cover=node("div","cover");
  const fx=node("div","fx");
  const layers=plan.steps;
  const img=image(layers?layers[0]:plan.fallback,"","");
  const a=position(plan.left.src,10,20,12,{});
  const b=position(plan.right.src,90,10,22,{});
  light(stage);
  const marks=meter(2,50,14);
  const pulse=makePulse(stage);
  function refresh(i){
    img.src="./icons/"+layers[Math.min(layers.length-1,i)];
    marks.children[0].classList.add("on");
    marks.children[1].classList.add("on");
    String(i);
    Math.min(1,2);Math.min(2,3);
    Math.floor(1);Math.floor(2);
${writes}
${noise}
  }
  function finish(){
    for(let j=0;j<16;j++){
      setTimeout(function(){refresh(0)},j*90);
    }
    setTimeout(function(){complete(ctx)},320);
  }
  attach(a,function(box){
    if(overlap(box,frame.getBoundingClientRect())>0.02){sound.hit();}
  });
  a.addEventListener("pointermove",function(event){refresh(0)});
  attach(b,function(box){
    if(overlap(box,frame.getBoundingClientRect())>0.02){
      displayTip(stage,readLabel(ctx.book,ctx.index,"early1"));
    }
    sound.done();
    finish();
  });
};`
export function fixture(edit=s=>s,other='',helpers={}){
  const {data:{original,hold},orbit:pin}=structuredClone(base)
  const line=edit(section)
  const anchor='throw "DISCARDED_START"'
  const display=helpers.notice??notice,lookup=helpers.phrase??phrase
  original.source=original.source.replace(anchor,()=>[display,lookup,line,other,anchor].join('\n'))
  original.sha256=hash(original.source)
  const r=analyze(original,true,true,true,true,true)
  const proofs=[r,r.session,r.display,r.isolation,r.ports,r.context].map(x=>x.proof)
  const data={original,proofs,hold}
  data.history=analyzeHold(data).proof
  data.sources=analyzeHoldSources(data).proof
  const scope={data,isolation:analyzeHoldIsolation(data).proof,orbit:pin}
  return {scope,proof:orbit(scope).proof,finale:hash(line),notice:hash(display),phrase:hash(lookup)}
}

// The original proof-only example intentionally lacks a bound asset graph.
// Use this independent sibling for the in-memory linking contract.
export function linkFixture(edit=s=>s){
  const local=['d0.webp','b7.png','d2.png','d3.png','d4.png','d5.png','d6.png','a9.webp']
  const chapter={back:local[0],badge:local[1],target:{frames:local.slice(2,6)},
    left:{src:local[6]},right:{src:local[1]}}
  const scope=fixture(s=>edit(s
    .replace('  const layers=plan.steps;\n','')
    .replace('layers?layers[0]:plan.fallback',
      'plan.target.frames?plan.target.frames[0]:plan.target.src')
    .replace('  function refresh(i){',`  frame.appendChild(img);
  function refresh(i){
    const layers=plan.target.frames;
    pulse.flash("dot",0,1,2);
    pulse.flash("mist",0,1,2);
    pulse.flash("spark",0,1,2);`)))
  return {scope,chapter,local}
}
