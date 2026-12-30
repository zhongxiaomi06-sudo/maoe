// Synthetic sibling of the collection fixture. No project inputs or external files.
import {createHash} from 'node:crypto'
import {example as collection} from './helmet-folio-fixture.mjs'
import {analyze,analyzeHold,analyzeHoldSources,analyzeHoldIsolation} from './helmet-gesture.mjs'

const digest=text=>createHash('sha256').update(text,'utf8').digest('hex')
const held=`sampleTable.hold=function(ctx){
  const chapter=ctx.chapter;
  const root=ctx.stage;
  let slot=null;
  let page=1;
  let beats=0;
  let timer=null;
  let finished=false;
  backdrop(root,chapter.back);
  const play=layer(root);
  const glow=node("div","glow");
  const shade=node("div","shade");
  const steam=node("div","steam");
  const heat=node("div","heat");
  const hand=node("div","hand");
  heat.style.left=50+"%";
  heat.style.top=55+"%";
  heat.style.width=76+"%";
  if(chapter.wrapper){
    slot=image(chapter.wrapper.src,"","");
    heat.appendChild(slot);
  }
  heat.setAttribute("role","button");
  heat.setAttribute("tabindex","0");
  hand.style.left=78+"%";
  hand.style.top=96+"%";
  hand.style.width=18+"%";
  hand.style.transform="translate(-50%,-50%) rotate(-10deg)";
  hand.appendChild(image(chapter.detail?chapter.detail.src:"old/hand.png","",""));
  if(chapter.decor)glow.style.background=chapter.decor.shades[0];
  play.append(glow,shade,steam,heat,hand);
  const front=layer(root);
  front.appendChild(position("fixed.png",15,89,20,{}));
  light(root);
  const mark=meter(root,0,4);
  const pulse=makePulse(root);
  function refresh(){
    if(chapter.art&&slot)slot.src="./tiles/"+chapter.art[page-1];
    if(chapter.filters&&slot){
      slot.style.transition="none";
      slot.style.filter=chapter.filters[page-1];
    }
    if(chapter.decor)shade.style.background=chapter.decor.shades[page-1];
    steam.style.opacity=String(page/4);
    Array.prototype.forEach.call(mark.children,function(dot,index){
      dot.classList.toggle("on",index<page);
    });
  }
  function advance(){
    if(finished||page>=4)return;
    page+=1;
    beats=0;
    refresh();
    sound.hit(page);
    pulse.flash(Math.random()*100,Math.random()*100);
    if(page===4){
      finished=true;
      sound.hit();
      pulse.flash("heat",Math.random()*100,Math.random()*100,Math.random());
      setTimeout(function(){complete(ctx)},700);
    }
  }
  function press(event){
    if(finished)return;
    heat.style.transform="translate(-50%,-50%) scale(1.015)";
    sound.hit(1);
    timer=setInterval(function(){
      if(finished)return;
      beats+=1;
      if(beats%3===0)advance();
    },260);
  }
  function stop(){
    heat.style.transform="";
    if(timer){
      clearInterval(timer);
      timer=null;
    }
    sound.miss();
  }
  heat.addEventListener("pointerdown",press);
  heat.addEventListener("pointerup",stop);
  heat.addEventListener("pointercancel",stop);
  heat.addEventListener("pointerleave",stop);
  heat.addEventListener("keydown",function(event){
    if(event.key===" "||event.key==="Enter")advance();
  });
  refresh();
};`

export function example(){
  const {input:original}=collection('"--angle","0deg"','"--angle",0+"deg"')
  const marker='throw "DISCARDED_START"'
  original.source=original.source.replace(marker,()=>held+'\n'+marker)
  original.sha256=digest(original.source)
  const r=analyze(original,true,true,true,true,true)
  const proofs=[r,r.session,r.display,r.isolation,r.ports,r.context].map(v=>v.proof)
  const data={original,proofs,hold:digest(held)}
  data.history=analyzeHold(data).proof
  data.sources=analyzeHoldSources(data).proof
  const isolation=analyzeHoldIsolation(data).proof
  const chapter={back:'b0.webp',badge:'b1.png',wrapper:{src:'b2.png'},
    art:['b2.png','b3.png','b4.png','b5.png'],detail:{src:'b6.png'}}
  return {data,isolation,chapter,foreground:digest('fixed.png'),fallback:digest('old/hand.png')}
}
