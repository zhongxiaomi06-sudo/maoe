// Synthetic collection scene. The enclosing launcher and discarded ports must never run.
import {createHash} from 'node:crypto'
import {analyze} from './helmet-gesture.mjs'

const digest=text=>createHash('sha256').update(text,'utf8').digest('hex')
const helpers={
  registry:'const sampleTable={};',
  background:`function backdrop(root,key){
  layer(root).append(image(key,"sky",""))
}`,
  layer:`function layer(root){
  const el=node("div","layer");
  root.append(el);
  return el
}`,
  position:`function position(key,x,y,w,opt={}){
  const el=node("div","sprite");
  el.style.left=x+"%";
  el.style.top=y+"%";
  el.style.width=w+"%";
  el.style.setProperty("--angle","0deg");
  el.style.setProperty("--scale","1");
  if(opt.drag)el.setAttribute("role","button");
  el.append(image(key,"art",""));
  return el
}`,
  meter:`function meter(root,start,total){
  const frame=node("div","meter"),dots=[];
  root.append(frame);
  for(let j=start;j<total;j++){
    const badge=node("i");
    dots.push(badge);
    frame.append(badge)
  }
  return function(n){
    for(let j=0;j<dots.length;j++)dots[j].classList.toggle("active",j<n)
  }
}`,
  ambience:'function light(root){layer(root);layer(root);layer(root)}',
  node:'function node(tag,klass,extra){throw "DISCARDED_NODE"}',
  image:'function image(key,klass,alt=""){throw "DISCARDED_IMAGE"}',
  particles:'function makePulse(root){throw "DISCARDED_PULSE"}',
  audio:'const sound={miss(){throw "DISCARDED_SOUND"}};',
  finish:'function complete(ctx){throw "DISCARDED_FINISH"}',
}
const collect=`sampleTable.collect=function(ctx){
  const chapter=ctx.chapter,root=ctx.stage;
  backdrop(root,chapter.back);
  const play=layer(root),front=layer(root);
  const basket=position(chapter.goal,50,68,35);
  const actor=position(chapter.actor,13,15,17,{});
  const pieces=[position(chapter.first,20,35,16,{drag:true})];
  for(const [key,x] of [[chapter.second,50],[chapter.third,80]]){
    pieces.push(position(key,x,35,16,{drag:true}))
  }
  play.append(basket,actor,...pieces);
  front.append(position("a6.png",10,90,12,{}),position("a7.png",50,90,13,{}),
    position("a8.png",90,90,12,{}));
  const mark=meter(root,0,pieces.length);
  light(root);
  const feedback=makePulse(root);
  let count=0;
  for(const el of pieces){
    attach(el,function(box){
      if(overlap(box,basket.getBoundingClientRect())<=0.16){sound.miss();return}
      el.dataset.locked="yes";
      mark(++count);
      feedback.flash("spark",Math.round(box.left+box.width/2),Math.round(box.top+box.height/2));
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
    el.style.translate="";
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
    el.style.translate=(e.clientX-x)+"px "+(e.clientY-y)+"px"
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

export function fixture(){
  const source=['(function(){',...Object.values(helpers),collect,drag,area,
    'throw "DISCARDED_START"})()'].join('\n')
  const display=Object.fromEntries(Object.entries(helpers).map(([k,v])=>[k,digest(v)]))
  const input={source,sha256:digest(source),pins:[collect,drag,area].map(digest),display}
  const r=analyze(input,true,true,true,true,true)
  return {
    input,proofs:[r,r.session,r.display,r.isolation,r.ports,r.context].map(v=>v.proof),
    foreground:['a6.png','a7.png','a8.png'].map(digest),
    ctx:['chapter','stage'],style:['--angle','--scale','locked'],
    chapter:{back:'a0.png',first:'a1.png',second:'a2.png',third:'a3.png',goal:'a4.png',
      actor:'a5.webp',seal:'a1.png'},
  }
}

const meter=`function meter(root,start,total){
  const frame=node("div","meter");
  for(let j=start;j<total;j++)frame.appendChild(node("i"));
  root.appendChild(frame);
  return frame
}`
const position=String.raw`function position(key,x,y,w,opt={}){
  const box=node("div","sprite");
  if(opt.drag)box.setAttribute("role","button");
  box.dataset.src=key;
  box.setAttribute("aria-label",key.replace(/\.[^.]+$/,""));
  box.style.left=x+"%";
  box.style.top=y+"%";
  box.style.width=w+"%";
  box.style.setProperty("--angle","0deg");
  box.style.setProperty("--scale","1");
  box.appendChild(image(key,"",""));
  return box
}`
const projectedEntry=String.raw`sampleTable.collect=function(ctx){
  const chapter=ctx.chapter,root=ctx.stage;
  backdrop(root,chapter.back);
  const play=layer(root),front=layer(root);
  const basket=position(chapter.goal.src,50,68,35);
  const actor=position(chapter.actor.src,13,15,17,{});
  play.append(basket,actor);
  front.append(position("a6.png",10,90,12,{}),position("a7.png",50,90,13,{}),
    position("a8.png",90,90,12,{}));
  const mark=meter(root,0,chapter.items.length);
  light(root);
  const feedback=makePulse(root);
  let count=0;
  chapter.items.forEach(function(item,index){
    const el=position(item.src,20+index*30,35,16,{drag:true});
    el.setAttribute("aria-label",item.src.replace(/\.[^.]+$/,""));
    play.append(el);
    attach(el,function(box){
      if(overlap(box,basket.getBoundingClientRect())<=0.16){sound.miss();return}
      el.dataset.locked="yes";
      play.append(position(item.src,50,68,8,{}));
      count++;
      mark.children[count-1].classList.add("on");
      feedback.flash("spark",Math.round(box.left+box.width/2),Math.round(box.top+box.height/2));
      sound.hit();
      if(count===chapter.items.length)setTimeout(function(){
        const settled=play.querySelectorAll("div:not([role])");
        const held=play.querySelectorAll('[role="button"]');
        if(settled.length!==5||held.length!==3)return;
        for(const piece of settled){
          if(!piece.hasAttribute("data-folio-piece")||
            !piece.style.getPropertyValue("--folio-angle")||
            !piece.style.getPropertyValue("--folio-size"))return
        }
        for(const piece of held){
          if(piece.getAttribute("aria-disabled")!=="true"||piece.tabIndex!==-1)return
        }
        complete(ctx)
      },620);
    })
  })
};`

export function example(before,after){
  const data=fixture(),{input}=data
  const oldMeter=input.source.match(/function meter\([\s\S]*?\n\}/)[0]
  const oldPosition=input.source.match(/function position\([\s\S]*?\n\}/)[0]
  const oldCollect=input.source.match(/sampleTable\.collect=function[\s\S]*?\n};/)[0]
  const change=s=>before?s.replace(before,()=>after):s
  if(before&&(position+projectedEntry).split(before).length!==2)throw Error("fixture mismatch")
  input.source=input.source.replace(oldMeter,()=>meter).replace(oldPosition,()=>change(position))
    .replace(oldCollect,()=>change(projectedEntry))
  input.display.meter=digest(meter)
  input.display.position=digest(change(position))
  input.pins[0]=digest(change(projectedEntry))
  input.sha256=digest(input.source)
  const r=analyze(input,true,true,true,true,true)
  data.proofs=[r,r.session,r.display,r.isolation,r.ports,r.context].map(v=>v.proof)
  data.short=['a0.png','a1.png','a2.png','a3.png','a4.png','a5.webp']
  const [back,goal,actor,...items]=data.short
  data.chapter={back,goal:{src:goal},actor:{src:actor},items:items.map(src=>({src})),repeat:items[0]}
  return data
}
