// Fixed synthetic data only. No file resolver, game assets, launcher or storage.
import {createHash} from 'node:crypto'

const digest=text=>createHash('sha256').update(text,'utf8').digest('hex')
const helpers={
  registry:'const sampleTable={};',
  background:`function backdrop(root,key){
  picture(layer(root),key,0)
}`,
  layer:'function layer(root){return element("div",root)}',
  position:`function position(root,key,x,y,variant=0){
  const el=element("div",root);
  el.style.left=x+"px";
  el.style.top=y+"px";
  picture(el,key,variant);
  return el
}`,
  meter:`function meter(root,start,total){
  const frame=element("div",root);
  const badge=element("i");
  frame.append(badge);
  badge.textContent=start+"/"+total;
  return function(n){badge.textContent=n+"/"+total}
}`,
  ambience:'function light(root){layer(root);layer(root);layer(root)}',
  // If any discarded helper or the surrounding auto-start runs, the test fails.
  node:'function element(tag,parent,extra){throw "DISCARDED_NODE"}',
  image:'function picture(root,key,variant=0){throw "DISCARDED_IMAGE"}',
  particles:'function makePulse(root){throw "DISCARDED_PULSE"}',
  audio:'const sound={miss(){throw "DISCARDED_SOUND"}};',
  finish:'function complete(ctx){throw "DISCARDED_FINISH"}',
}
const collect=`sampleTable.collect=function(ctx){
  const root=ctx.stage,plan=ctx.plan;
  backdrop(root,plan.background);
  const play=layer(root),front=layer(root);
  const basket=position(play,"goal",400,150);
  const pieces=[
    position(play,"item",20,20,1),
    position(play,"item",20,160,2),
    position(play,"item",20,300,3)
  ];
  position(front,"edge",398,148,1);
  position(front,"edge",398,271,2);
  position(front,"edge",398,148,3);
  const mark=meter(root,0,pieces.length);
  light(root);
  const feedback=makePulse(root);
  let count=0;
  for(const el of pieces){
    attach(el,function(box,distance){
      if(overlap(box,basket.getBoundingClientRect())<=0.16){sound.miss();return}
      el.dataset.locked="yes";
      mark(++count);
      feedback.flash(el,count,distance);
      sound.hit();
      if(count===pieces.length)setTimeout(function(){complete(ctx)},620);
    })
  }
};`
const drag=`function attach(el,submit){
  let held=null,x=0,y=0;
  function end(e){
    if(held!==e.pointerId)return;
    held=null;
    el.classList.remove("moving");
    const box=el.getBoundingClientRect();
    el.style.transform="";
    submit(box,Math.hypot(e.clientX-x,e.clientY-y))
  }
  el.addEventListener("pointerdown",function(e){
    if(el.dataset.locked==="yes")return;
    held=e.pointerId;
    x=e.clientX;y=e.clientY;
    el.setPointerCapture(held);
    el.classList.add("moving")
  });
  el.addEventListener("pointermove",function(e){
    if(held!==e.pointerId)return;
    el.style.transform="translate("+(e.clientX-x)+"px,"+(e.clientY-y)+"px)"
  });
  el.addEventListener("pointerup",end);
  el.addEventListener("pointercancel",end);
  return el;
}`
const area=`function overlap(a,b){
  const dx=Math.max(0,Math.min(a.right,b.right)-Math.max(a.left,b.left));
  const dy=Math.max(0,Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top));
  return dx*dy/(a.width*a.height)
}`

export function fixtureInput(){
  const source=['(function(){',...Object.values(helpers),collect,drag,area,
    'throw "DISCARDED_START"})()'].join('\n')
  const display=Object.fromEntries(Object.entries(helpers).map(([k,v])=>[k,digest(v)]))
  return {source,sha256:digest(source),pins:[collect,drag,area].map(digest),display}
}
