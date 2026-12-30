"""Native controls for the sealed schedule and review module."""

SCRIPT = r"""
const core=globalThis.MAOECore, initial=globalThis.MAOEData;
const labels={sleep:"睡眠",duty:"工作或上课",care:"照顾家人",recovery:"休整",
              free:"留白",wish:"我的时间"};
const energyNames={low:"只想轻一点",steady:"还不错"};
const minute=n=>Number.isInteger(n)&&n>=0&&n<=1440;
const lengthOK=n=>Number.isInteger(n)&&n>=15&&n<=120&&n%15===0;
const copy=x=>structuredClone(x);
function requireDial(ok){if(!ok)throw new Error("DIAL")}
function fields(obj,...names){
  requireDial(obj&&typeof obj==="object"&&!Array.isArray(obj)&&
    Reflect.ownKeys(obj).length===names.length&&names.every(name=>{
      const desc=Object.getOwnPropertyDescriptor(obj,name);
      return desc&&Object.hasOwn(desc,"value");
    }));
}
function compute(data){
  const arg=copy(data), before=JSON.stringify(arg);
  const p=core.plan(arg);
  requireDial(JSON.stringify(arg)===before);
  if(p.ok===false&&(p.code==="INVALID"||p.code==="OVERLAP")){
    fields(p,"ok","code");
    return p;
  }
  const keys=["ok","blocks","freeMin","maxGapMin"];
  if(p.ok===false&&p.code==="NO_ROOM")keys.push("code");
  else requireDial(p.ok===true);
  fields(p,...keys);
  requireDial(minute(p.freeMin)&&minute(p.maxGapMin)&&Array.isArray(p.blocks)&&
              p.blocks.length>0&&p.blocks.length<=2*data.locks.length+3);
  const locks=new Set(), indices=[];
  let end=0,wishes=0,unused=0,gap=0,longest=0;
  for(const block of p.blocks){
    fields(block,"startMin","endMin","kind");
    const {startMin:a,endMin:b,kind}=block;
    requireDial(a===end&&minute(b)&&b>a);
    end=b;
    gap=(kind==="free"||kind==="wish")?gap+b-a:0;
    longest=Math.max(longest,gap);
    if(kind==="free")unused+=b-a;
    let index=-1;
    if(kind==="wish"){
      requireDial(b-a===data.minutes);
      wishes++;
    }else if(kind!=="free"){
      index=data.locks.findIndex(l=>l.kind===kind&&l.startMin===a&&l.endMin===b);
      requireDial(index>=0&&!locks.has(index));
      locks.add(index);
    }
    indices.push(index);
  }
  requireDial(end===1440&&locks.size===data.locks.length&&wishes===Number(p.ok));
  requireDial(p.freeMin===unused&&p.maxGapMin===longest&&p.ok===(longest>=data.minutes));
  return {...copy(p),indices};
}
let input,schedule,draft,editing=-1,cursor=-1,completed=false,page=null;
let feel,actual,suggestion;
function text(id,value){$(id).textContent=String(value)}
function warning(id,value=""){text(id,value);$(id).hidden=!value}
function clock(n){
  return String(Math.floor(n/60)).padStart(2,"0")+":"+String(n%60).padStart(2,"0");
}
const span=b=>clock(b.startMin)+" – "+clock(b.endMin);
const duration=b=>b.endMin-b.startMin;
function safe(action){
  try{action()}catch{
    document.body.replaceChildren("无法读取安排，请检查原始数据。");
    throw new Error("DIAL");
  }
}
function on(id,action){
  $(id).addEventListener("click",event=>{
    if(event.isTrusted&&!event.currentTarget.disabled)safe(action);
  });
}
function pressed(ids,selected){
  for(const id of ids)$(id).setAttribute("aria-pressed",String(id===selected));
}
function show(name,primary){
  const focus=page!==null&&page!==name;
  page=name;
  for(const id of ["plan","edit","run","review"])$(id).hidden=id!==name;
  draw(schedule.blocks,name==="run"?cursor:-1,input);
  if(focus)$(primary).focus();
}
function renderRows(){
  const rows=$("rows");
  rows.replaceChildren();
  schedule.blocks.forEach((block,i)=>{
    const row=document.createElement("button"), index=schedule.indices[i];
    row.className="slot";
    row.dataset.kind=block.kind;
    row.disabled=index<0;
    for(const [tag,value] of [["time",span(block)],["span",labels[block.kind]],
                              ["b",duration(block)+" 分钟"]]){
      const child=document.createElement(tag);
      child.textContent=value;
      row.append(child);
    }
    rows.append(row);
    if(index>=0){
      row.id="lock"+index;
      on(row.id,()=>{
        editing=index;
        draft=copy(input);
        renderEdit();
      });
    }
  });
}
function renderPlan(){
  cursor=-1;
  editing=-1;
  draft=null;
  suggestion=null;
  text("minutesLabel",schedule.ok?"我的时间":"所需时长");
  text("minutes",input.minutes);
  text("free",schedule.freeMin);
  text("gap",schedule.maxGapMin);
  pressed(["pause","make"],input.wish);
  pressed(["steady","low"],input.energy);
  $("minus").disabled=input.minutes===15;
  $("plus").disabled=input.minutes===120;
  $("start").disabled=!schedule.ok;
  $("feedback").hidden=!completed;
  warning("error",schedule.ok?"":"没有足够的连续空档，请缩短时长或调整固定时段。");
  renderRows();
  show("plan",schedule.ok?"start":input.minutes>15?"minus":"plus");
}
function change(data){
  const result=compute(data);
  if(!result.ok&&result.code!=="NO_ROOM"){
    requireDial(page==="edit");
    warning("invalid",result.code==="OVERLAP"?"时段重叠，请调整。":"开始时间应早于结束时间。");
    return;
  }
  input=data;
  schedule=result;
  completed=false;
  renderPlan();
}
function renderEdit(){
  const lock=draft.locks[editing];
  text("editTitle",labels[lock.kind]);
  warning("invalid");
  for(const [id,n] of [["from",lock.startMin],["to",lock.endMin]]){
    text(id,clock(n));
    $(id+"Less").disabled=n<15;
    $(id+"More").disabled=n>1425;
  }
  show("edit","apply");
}
function run(index){
  requireDial(schedule.ok&&index>=0&&index<schedule.blocks.length);
  cursor=index;
  const b=schedule.blocks[cursor];
  text("step",(cursor+1)+" / "+schedule.blocks.length);
  text("slotTitle",labels[b.kind]);
  text("span",span(b));
  text("duration",duration(b));
  $("previous").disabled=cursor===0;
  text("next",cursor===schedule.blocks.length-1?"结束预演":"下一段");
  show("run","next");
}
function review(){
  requireDial(completed&&minute(actual));
  const arg=copy(input),before=JSON.stringify(arg);
  const r=core.review(arg,actual,feel);
  fields(r,"ok","deltaMin","nextMinutes","nextEnergy");
  requireDial(JSON.stringify(arg)===before&&r.ok===true&&r.deltaMin===actual-input.minutes&&
    lengthOK(r.nextMinutes)&&["steady","low"].includes(r.nextEnergy));
  suggestion=copy(r);
  text("actual",actual);
  $("actualRange").value=String(actual);
  $("less").disabled=actual===0;
  $("more").disabled=actual===1440;
  pressed(["drained","same","restored"],feel);
  text("suggest","建议 "+r.nextMinutes+" 分钟 · "+energyNames[r.nextEnergy]);
  show("review","adopt");
}
safe(()=>{
  text("title",TITLE);
  on("restore",()=>change(copy(initial)));
  for(const [field,values] of [["wish",["pause","make"]],["energy",["low","steady"]]]){
    for(const value of values)on(value,()=>{
      if(input[field]!==value)change({...input,[field]:value});
    });
  }
  for(const [id,delta] of [["minus",-15],["plus",15]]){
    on(id,()=>change({...input,minutes:input.minutes+delta}));
  }
  for(const [id,field] of [["from","startMin"],["to","endMin"]]){
    for(const [suffix,delta] of [["Less",-15],["More",15]]){
      on(id+suffix,()=>{draft.locks[editing][field]+=delta;renderEdit()});
    }
  }
  on("discard",renderPlan);
  on("apply",()=>change(draft));
  on("start",()=>run(0));
  on("previous",()=>run(cursor-1));
  on("next",()=>{
    if(cursor+1<schedule.blocks.length)run(cursor+1);
    else{completed=true;renderPlan()}
  });
  on("exit",renderPlan);
  on("feedback",()=>{actual=input.minutes;feel="same";review()});
  on("less",()=>{actual=Math.max(0,actual-15);review()});
  on("more",()=>{actual=Math.min(1440,actual+15);review()});
  $("actualRange").addEventListener("input",event=>{
    if(event.isTrusted)safe(()=>{actual=event.currentTarget.valueAsNumber;review()});
  });
  for(const id of ["drained","same","restored"])on(id,()=>{feel=id;review()});
  on("close",renderPlan);
  on("adopt",()=>change({...input,minutes:suggestion.nextMinutes,energy:suggestion.nextEnergy}));
  change(copy(initial));
});
"""
