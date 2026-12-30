"""Offline presentation for a day dial. All intervals and totals come from the host."""

PAGE = """<!doctype html><html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>一天的安排</title>
<style>
:root{
  --ink:#173954;--sea:#156d72;--orange:#b94b1f;--paper:#faf6ec;
  --dim:#506576;--rule:#17395429;--highlight:#deeee5;
  --serif:"Songti SC","STSong","SimSun",serif;
  --digits:"Avenir Next","Segoe UI",system-ui,sans-serif;
  --size:clamp(16px,1.24vw,21px);
}
*{box-sizing:border-box}
[hidden]{display:none!important}
body,h1,h2,p,dl,dd{margin:0}
body{
  font:var(--size)/1.5 "PingFang SC","Microsoft YaHei",system-ui,sans-serif;
  color:var(--ink);font-variant-numeric:tabular-nums;
  background:radial-gradient(ellipse at 22% 40%,#fffcf4 8%,transparent 57%),var(--paper)
}
main{width:min(92%,1730px);margin:auto;display:grid;grid-template-columns:50% 50%;
  padding-block:clamp(26px,5svh,70px);min-height:100svh}
aside,article{min-width:0;display:flex;flex-direction:column}
aside{align-items:center;justify-content:space-between;padding-right:7%;position:relative}
aside:after{content:"";position:absolute;right:0;top:0;height:100%;width:1px;
  background:linear-gradient(transparent,var(--rule) 8%,var(--rule) 92%,transparent)}
h1,h2{font-family:var(--serif);line-height:1.26;text-wrap:balance;overflow-wrap:anywhere}
h1{font-size:clamp(30px,3vw,54px);letter-spacing:.06em;text-align:center}
h2{font-size:clamp(27px,2.28vw,42px);letter-spacing:.03em}
#dial{display:block;width:min(100%,68svh,780px);height:auto;aspect-ratio:1}
dl{display:grid;grid-template-columns:repeat(3,1fr);width:min(100%,740px);text-align:center}
dl div+div{border-left:1px solid var(--rule)}
dt,.note{color:var(--dim);font-size:max(14px,.83em)}
dd{font-size:max(14px,.78em);line-height:1.15;margin-top:4px}
dd b{font:600 clamp(25px,2.12vw,40px)/1.15 var(--digits);margin-right:5px}
#minutes{color:var(--orange)}
article{justify-content:center;padding-left:8%}
button{font:inherit;cursor:pointer;color:inherit;min-height:42px;line-height:1.25;
  padding:.55em 1em;background:transparent;border:1px solid #17395442;border-radius:9px}
button:not(:disabled):hover{background:#1739540b;border-color:var(--sea)}
button:not(:disabled):active{transform:translateY(1px)}
button:disabled{cursor:default;color:#6c7882}
button:focus-visible,input:focus-visible,#rows:focus-visible{
  outline:3px solid var(--orange);outline-offset:3px}
button.main{background:var(--ink);border-color:var(--ink);color:white;
  padding:.74em 1.5em;border-radius:50px;font-weight:600;letter-spacing:.04em}
button.main:hover:not(:disabled){background:var(--sea)}
button.main:disabled{background:#697984;border-color:transparent;color:white}
.plain{border-color:transparent;text-decoration:underline;text-underline-offset:5px;
  color:var(--dim);padding-inline:.5em}
.bar,.line,.actions,.pair,.head{display:flex;align-items:center;gap:10px}
.bar,.line,.head{justify-content:space-between}
.bar{flex-wrap:wrap;gap:8px 14px}
#start:after{content:"";display:inline-block;width:0;height:0;margin-left:.75em;
  border-block:.32em solid transparent;border-left:.48em solid currentColor}
#plan{display:flex;flex-direction:column;max-height:max(634px,90svh);gap:clamp(12px,2.1svh,28px)}
#plan>*{flex:none}
.settings{border-block:1px solid var(--rule);padding-block:clamp(10px,1.9svh,26px);
  display:grid;gap:clamp(7px,1.25svh,17px)}
.line{gap:8px;flex-wrap:wrap}
.line>span{font-weight:600}
.pair{gap:6px;flex-wrap:wrap}
.pair button{font-size:max(.91em,15px);min-height:40px;border-color:transparent}
.pair button[aria-pressed=true]{background:var(--highlight);color:#0e5e60;font-weight:600}
.pair button[aria-pressed=true]:before{background:var(--sea);box-shadow:inset 0 0 0 2px #deeee5}
.pair button[aria-pressed]:before{display:inline-block;content:"";height:.65em;width:.65em;
  border:1px solid currentColor;vertical-align:.02em;margin-right:.47em;border-radius:50%}
#minus,#plus{border-color:var(--rule);min-width:7em}
#plan .head{flex-wrap:wrap}
.head b{font-weight:650}
#restore{font-size:max(.84em,14px);min-height:36px}
#plan #rows{min-height:0;flex:0 1 auto;overflow-y:auto;overscroll-behavior:contain;
  scrollbar-color:#839da0 transparent}
.slot{--band:#274766;display:grid;width:100%;align-items:center;
  grid-template-columns:.54em 8em minmax(0,1fr) auto 1.1em;text-align:left;
  min-height:clamp(40px,5.65svh,64px);column-gap:1em;padding:.42em .45em;
  border:0;border-radius:0;border-bottom:1px solid var(--rule);font-size:max(15px,.94em)}
.slot[data-kind=duty]{--band:#377e92}
.slot[data-kind=care]{--band:#b87242}
.slot[data-kind=recovery]{--band:#389c8d}
.slot[data-kind=free]{--band:#b8d6cd}
.slot[data-kind=wish]{--band:#e46e33;background:#f8e5d3}
.slot:before{content:"";height:1.16em;border-radius:3px;background:var(--band)}
.slot:enabled:after{content:"";border-right:1.8px solid;border-top:1.8px solid;
  width:.42em;height:.42em;transform:rotate(45deg);justify-self:center}
.slot:enabled:hover{background:var(--highlight)}
.slot:disabled{color:var(--ink)}
.slot:focus-visible{outline-offset:-3px}
.slot time,.clock,.value{font-family:var(--digits);font-variant-numeric:tabular-nums}
.slot time{white-space:nowrap}
.slot span{font-weight:600}
.slot b{color:var(--dim);font-weight:450;font-size:.94em}
.warn{color:#9b3617;background:#fae4d5;border-left:3px solid var(--orange);
  font-size:.95em;padding:10px 14px}
.scene{display:grid;gap:clamp(16px,3.4svh,42px)}
.scene h2{font-size:clamp(32px,3.5vw,60px)}
.scene .actions{flex-wrap:wrap;border-top:1px solid var(--rule);padding-top:1.4em}
.actions .main{margin-left:auto}
.eyebrow{color:var(--sea);font-weight:650;letter-spacing:.08em}
.adjust{display:flex;align-items:center;gap:14px}
.adjust>span:first-child{margin-right:auto}
.adjust button{padding:0;min-height:0;width:2.2em;height:2.2em;border-radius:50%;font-size:1.1em}
.value{font-size:clamp(25px,2.35vw,40px);line-height:1.2;min-width:3.4em;text-align:center}
#span{font:500 clamp(32px,3.7vw,64px)/1.2 var(--digits);letter-spacing:-.04em}
#duration{font-size:1.3em;margin-right:.3em}
#actualRange{width:100%;accent-color:var(--sea);cursor:pointer;height:24px;margin:10px 0 0}
#review .line{gap:10px}
#suggest{font-weight:600;color:var(--sea)}
@media(max-height:790px){
  main{padding-block:4svh}#plan{gap:12px;max-height:max(630px,92svh)}
  .settings{gap:6px;padding-block:10px}.slot{min-height:40px}
  .scene{gap:18px}
}
@media(max-width:1030px){
  main{width:94%;grid-template-columns:44% 56%}article{padding-left:5%}
  .pair button{padding-inline:.6em}.slot{column-gap:.55em}
}
@media(max-width:850px){
  main{display:block;width:min(92%,640px)}aside{padding:0 0 26px;gap:14px}
  aside:after{display:none}#dial{width:min(80vw,420px)}article{padding:0}
  #plan,#plan #rows{max-height:none;overflow:visible}#plan{gap:16px}
}
@media(max-width:490px){
  .slot{grid-template-columns:.55em 1fr auto .8em}
  .slot:before{grid-row:1/3}.slot time{grid-column:2/4}.slot:enabled:after{grid-area:1/4/3/5}
  .adjust{gap:8px}.line{display:grid}.pair{gap:3px}
  .pair button{padding-inline:.4em}.scene .actions{gap:8px}
}
</style></head><body>
<main>
<aside>
  <h1 id="title"></h1>
  <canvas id="dial" width="1440" height="1440" aria-hidden="true"></canvas>
  <dl>
    <div><dt id="minutesLabel">我的时间</dt><dd><b id="minutes"></b>分钟</dd></div>
    <div><dt>剩余留白</dt><dd><b id="free"></b>分钟</dd></div>
    <div><dt>安排前最长空档</dt><dd><b id="gap"></b>分钟</dd></div>
  </dl>
</aside>
<article>
  <section id="plan">
    <header class="bar">
      <h2>今天的安排</h2>
      <div class="pair"><button id="start" class="main">开始预演</button>
        <button id="feedback" hidden>复盘</button></div>
    </header>
    <div class="settings">
      <div class="line"><span>我的时间</span>
        <div class="pair"><button id="minus">− 15 分钟</button>
          <button id="plus">+ 15 分钟</button></div>
      </div>
      <div class="line"><span>今天的心愿</span><div class="pair">
        <button id="pause">想喘口气</button><button id="make">做点自己的东西</button>
      </div></div>
      <div class="line"><span>今天的状态</span><div class="pair">
        <button id="steady">还不错</button><button id="low">只想轻一点</button>
      </div></div>
    </div>
    <p class="warn" id="error" aria-live="polite" hidden></p>
    <div class="head"><div><b>日程</b>　<span class="note">点有箭头的时段，调整起止时间</span></div>
      <button id="restore" class="plain">恢复初始安排</button>
    </div>
    <div id="rows"></div>
  </section>
  <section class="scene" id="edit" hidden>
    <p class="eyebrow">调整固定时段</p>
    <h2 id="editTitle"></h2>
    <p class="note">每次调整 15 分钟。确认前，时间环保留原安排。</p>
    <div class="adjust"><span>开始时间</span>
      <button id="fromLess" aria-label="开始时间提前15分钟">−</button>
      <b class="value" id="from"></b>
      <button id="fromMore" aria-label="开始时间推迟15分钟">+</button>
    </div>
    <div class="adjust"><span>结束时间</span>
      <button id="toLess" aria-label="结束时间提前15分钟">−</button><b class="value" id="to"></b>
      <button id="toMore" aria-label="结束时间推迟15分钟">+</button>
    </div>
    <p class="warn" id="invalid" aria-live="polite" hidden></p>
    <nav class="actions"><button id="discard">取消</button>
      <button class="main" id="apply">确认调整</button></nav>
  </section>
  <section class="scene" id="run" hidden>
    <div class="bar"><p class="eyebrow">预演进度　<span id="step"></span></p>
      <button id="exit" class="plain">返回计划</button></div>
    <h2 id="slotTitle" aria-live="polite"></h2>
    <p id="span"></p>
    <p>这一段有 <b id="duration"></b>分钟</p>
    <nav class="actions"><button id="previous">上一段</button>
      <button class="main" id="next">下一段</button></nav>
  </section>
  <section class="scene" id="review" hidden>
    <p class="eyebrow">回顾这一天</p>
    <h2>给自己的时间够吗？</h2>
    <div>
      <div class="adjust"><span>实际用了多少分钟</span>
        <button id="less" aria-label="减少15分钟">−</button><b class="value" id="actual"></b>
        <button id="more" aria-label="增加15分钟">+</button></div>
      <input id="actualRange" type="range" min="0" max="1440" step="1" aria-label="实际分钟数">
    </div>
    <div class="line"><span>现在感觉如何？</span>
      <div class="pair"><button id="drained">累了</button><button id="same">差不多</button>
        <button id="restored">恢复了精神</button></div></div>
    <p id="suggest" aria-live="polite"></p>
    <nav class="actions"><button id="close">返回计划</button>
      <button class="main" id="adopt">采纳建议并重排</button></nav>
  </section>
</article>
</main></body></html>"""


DRAW = r"""
function draw(blocks,cursor,input){
  const canvas=$("dial"), c=canvas.getContext("2d");
  const ink="#173954", teal="#156d72", warm="#e46e33", paper="#fffdf7";
  const palette={sleep:"#274766",duty:"#377e92",care:"#b87242",
    recovery:"#389c8d",free:"#b8d6cd",wish:warm};
  const tau=Math.PI*2, angle=minutes=>tau*(minutes/1440-.25);
  const active=blocks[cursor], ready=blocks.some(block=>block.kind==="wish");
  const digits='"Avenir Next","Segoe UI",system-ui,sans-serif';
  const han='"PingFang SC","Microsoft YaHei",system-ui,sans-serif';
  function arc(r,w,color,a=0,b=tau){
    c.beginPath();c.arc(0,0,r,a,b);c.strokeStyle=color;c.lineWidth=w;c.stroke()
  }
  function dot(x,y,r,color){
    c.beginPath();c.arc(x,y,r,0,tau);c.fillStyle=color;c.fill()
  }
  function line(x,y,u,v,w,color){
    c.beginPath();c.moveTo(x,y);c.lineTo(u,v);c.strokeStyle=color;c.lineWidth=w;c.stroke()
  }
  function spoke(a,r,s,w,color){
    const x=Math.cos(a), y=Math.sin(a);
    line(x*r,y*r,x*s,y*s,w,color)
  }
  function label(text,x,y,font,color){
    c.fillStyle=color;c.font=font;c.fillText(text,x,y)
  }
  c.save();
  c.setTransform(canvas.width/240,0,0,canvas.height/240,canvas.width/2,canvas.height/2);
  c.clearRect(-120,-120,240,240);
  c.textAlign="center";c.textBaseline="middle";c.lineCap="butt";
  dot(0,0,116,paper);arc(116,.45,"#c6b99c");arc(114.3,.25,"#c6b99c");
  arc(98,.3,"#b7c2bd");arc(79,23,"#ebe9df");arc(61,.35,"#92a7a7");
  // Outer quarter-hours and inner hour indices use the same midnight origin.
  for(let i=0;i<96;i++){
    const a=angle(15*i), hour=i%4===0, quarter=i%24===0;
    spoke(a,hour?92:94.9,97.6,hour?.73:.44,hour?ink:"#799397");
    if(hour)spoke(a,quarter?56.8:59,61,quarter?1.1:.55,quarter?warm:teal);
    if(i%8===0){
      label(String(i/4).padStart(2,"0"),106*Math.cos(a),106*Math.sin(a),
        (quarter?"700 8px ":"500 6.4px ")+digits,ink)
    }
  }
  // Keep even the shortest projected interval visible. Never round its endpoints.
  blocks.forEach((block,i)=>{
    const a=angle(block.startMin),b=angle(block.endMin);
    const gap=Math.min(.008,(b-a)*.08),selected=i===cursor;
    const color=palette[block.kind];
    c.save();
    if(active&&!selected)c.globalAlpha=.31;
    arc(79,selected?25.5:23,color,a+gap,b-gap);
    if(selected){
      arc(64,1.6,ink,a,b);
      const mid=(a+b)/2;
      c.rotate(mid);
      c.beginPath();c.moveTo(63,0);c.lineTo(56,-3.2);c.lineTo(56,3.2);
      c.closePath();c.fillStyle=ink;c.fill()
    }
    c.restore()
  });
  // A small three-colour print in the clear space above the time. All
  // coordinates are local to the dial. The indicator ends at radius 56.
  function miniature(kind){
    c.save();
    c.translate(0,-31);
    c.lineCap="round";c.lineJoin="round";
    const mist="#b8d6cd",glow="#f4bb83",night="#274766";
    function shape(d,fill,stroke=ink,width=.8){
      const p=new Path2D(d);
      if(fill){c.fillStyle=fill;c.fill(p)}
      if(stroke){c.lineWidth=width;c.strokeStyle=stroke;c.stroke(p)}
    }
    function star(x,y,r,color){
      line(x-r,y,x+r,y,.64,color);
      line(x,y-r*1.4,x,y+r*1.4,.64,color)
    }
    function water(){
      line(-20,7,20,7,.8,teal);
      line(-15,9.5,-3,9.5,.54,teal);
      line(0,9.5,8,9.5,.54,teal)
    }
    if(kind==="sleep"){
      // Crescent over the far ridge.
      dot(-4,-3.8,6.65,night);dot(-1.2,-5.7,5.84,paper);
      star(6,-6.5,1.5,warm);star(-16,-4,1,teal);star(13,-1.7,.9,teal);
      dot(0,-3,.69,night);dot(18,-6,.57,warm);
      shape("M-19 6 Q-13 -.5 -5 4 Q1 7 8 3 Q14 0 20 6 Z",mist,null);
      shape("M-19 6 Q-12 -.5 -5 4 Q1 7 8 3 Q14 0 20 6",null,teal);
      water()
    }else if(kind==="duty"){
      // A double spread with a folded ribbon.
      dot(-12,-2,6,glow);
      shape("M-15 -4 L-15 7 L-3 7 Q0 10 3 7 L15 7 V-4Z",teal);
      shape("M0 -4 Q-6 -8 -13 -5 V5 Q-5 3 0 6 Q5 3 13 5 V-5 Q6 -8 0 -4Z",paper);
      line(0,-4,0,6,.74,ink);
      shape("M-10 -2 Q-6 -3 -3 -1 M-10 1 Q-6 0 -3 2 M3 -1 L6 -2 M3 2 L6 1",null,teal,.7);
      shape("M8 -6 L8 2 L10 .3 L11.7 1.8 V-5.5Z",warm,ink,.55);
      star(3,-8.5,1.4,warm);star(18,1,1,teal);
      line(-20,7.8,-10,7.8,.59,ink);line(10,7.8,20,7.8,.59,ink)
    }else if(kind==="care"){
      // Two bowls and their rising steam.
      for(const x of [-9,9]){
        shape("M"+(x-1)+" -10 q-2 2 0 3.4 t-.1 3.6",null,teal,.8);
        shape("M"+(x+2)+" -7 q-1 1.7 .3 3.1",null,teal,.65);
        c.save();c.translate(x,0);
        shape("M-3 4 H3 V7 H-3Z",paper);
        shape("M-8 -1 Q-7 5 0 5.4 Q7 5 8 -1Z",x<0?mist:glow);
        line(-6,.8,6,.8,.68,ink);
        dot(-2,2.9,.64,ink);dot(0,2.9,.64,ink);dot(2,2.9,.64,ink);
        c.restore()
      }
      water()
    }else if(kind==="recovery"){
      // Teacup and a sprig.
      shape("M5 -2 C14 -6 13 4 4 3",null,ink,1.1);
      shape("M-11 -3 L6 -3 Q6 5 0 6 H-5 Q-11 5 -11 -3Z",mist);
      shape("M-8 -3 Q-3 -7 3 -3",warm,ink,.62);
      shape("M-4 -10 Q-7 -9 -4 -7 M0 -11 Q-2 -9 0 -7",null,teal,.72);
      line(-15,6.8,10,6.8,1,teal);line(-10,9,5,9,.65,ink);
      shape("M11 7 Q17 2 17 -6 M16 -1 Q12 -2 14 -6 Q17 -4 16 -1 M16 1 Q17 -3 21 -2 Q20 1 16 1",
            mist,teal,.75);
      star(-16,-4,1.3,warm)
    }else if(kind==="free"){
      // Paper boat on a quiet stretch of water.
      dot(9,-4,5.3,glow);
      shape("M-19 -4 H-16 Q-15 -8 -12 -6 Q-9 -12 -6 -6 L-3 -5",null,teal);
      shape("M-5 2 L1 -7 L6 2Z",paper);
      shape("M-13 -1 L0 3 L13 -1 L8 7 H-7Z",mist);
      shape("M-7 7 L0 3 L8 7",paper);
      water()
    }else{
      // A paper plane with a loop of dotted trail.
      shape("M-6 -3 L15 -10 L8 6 L2 1 L-1 5 L-1 0Z",glow);
      shape("M-1 0 L15 -10 L2 1 L-1 5Z",paper);
      line(2,1,8,6,.78,ink);
      for(const [x,y] of [[-20,6],[-16,7],[-12,7],[-10,4],[-13,2],[-15,4],[-13,7],
        [-9,9],[-5,8],[-3,6]])dot(x,y,.64,teal);
      star(-12,-6,1.3,warm);star(16,3,1.6,teal)
    }
    c.restore()
  }
  if(active)miniature(active.kind);
  else{
    // Keep the original sunrise on the plan, editor and review screens.
    c.save();c.translate(0,-26);
    for(let k=0;k<=12;k++)spoke(Math.PI+k*Math.PI/12,10.2,k%2?12:14,.6,warm);
    dot(0,0,8,warm);
    c.fillStyle=paper;c.fillRect(-24,0,48,10);
    c.lineCap="round";
    for(const [y,r] of [[0,20],[2.5,13],[5,8]])line(-r,y,r,y,.65,teal);
    c.restore()
  }
  const number=active?String(Math.floor(active.startMin/60)).padStart(2,"0")+":"+
    String(active.startMin%60).padStart(2,"0"):ready?String(input.minutes):"—";
  const caption=active?"开始时刻":ready?"分钟，留给自己":"等待调整";
  label(number,0,1,"600 "+(active?26:32)+"px "+digits,ink);
  label(caption,0,27,"550 7.4px "+han,teal);
  c.restore()
}
"""
