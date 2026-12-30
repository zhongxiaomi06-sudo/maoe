"""Workshop free play. The observer's completion route supplies names, not steps."""

import helmet_touch
from helmet_session import ROUNDS

_FELT_FIELDS = {"material", "product", "blueprint", "started", "count"}
_FELT_VALUES = {"award", "shop", "shopDoor", "shopGo", "studio", "studioDoor", "studioGo",
                "stockId", "designId", "toolId", "confirm", "mat", "character", "worn",
                "effect", "collectionId"}


def validate(config):
    """Extend a full touch map without changing its sealed observation protocol."""
    if type(config) is not dict:
        raise ValueError("WORKSHOP")
    helmet_touch.validate({k: v for k, v in config.items() if k not in ("workshop", "felt")})
    extra = config.get("workshop")
    t = config.get("transition", {})
    if (not helmet_touch._binding(extra, {"chapter", "guideText"}, set())
            or "pour" not in t or t["parcel"]["stop"] != "finish"):
        raise ValueError("WORKSHOP")
    c, p, f, v = t["collect"], t["parcel"], t["pour"], t["vessel"]
    # Names on the scene, the progress object, and the hint are separate domains.
    fields = [t["position"], c["item"], p["item"], v["status"], v["location"],
              v["started"], f["collection"], f["wearing"], extra["chapter"]]
    hints = [t["guideSource"], c["guideTarget"], extra["guideText"]]
    ids = [t["pickId"], t["next"]["pickId"], p["doorId"], t["pack"]["returnId"],
           c["itemId"], t["cut"]["nextId"], p["item"], c["pickId"], p["stockId"],
           t["prep"]["toolId"], c["targetId"], t["home"]["targetId"], t["prep"]["place"],
           v["nextId"], t["cook"]["nextId"]]
    commands = [t["command"], t["next"]["command"], t["home"]["command"], p["command"],
                c["pickId"], p["stockId"], t["prep"]["toolId"], t["pack"]["command"],
                t["wash"]["command"], t["prep"]["command"], v["command"], t["cook"]["command"],
                t["drain"]["command"], p["load"], p["unload"], f["command"],
                t["wash"]["finish"], t["cook"]["finish"], f["finish"]]
    if "felt" in config:
        z = config["felt"]
        if not helmet_touch._binding(z, _FELT_FIELDS, _FELT_VALUES):
            raise ValueError("WORKSHOP")
        fields.extend(z[k] for k in _FELT_FIELDS)
        ids.extend(z[k] for k in ("material", "product", "shopDoor", "studioDoor", "stockId",
                                  "designId", "toolId", "mat", "character", "collectionId"))
        commands.extend(z[k] for k in ("shopGo", "studioGo", "stockId", "designId", "toolId",
                                       "confirm"))
        for name, target in [("material", c["targetId"]), ("material", z["mat"]),
                             ("product", c["targetId"]), ("product", z["character"])]:
            commands.append(z[name] + ":" + target)
        rooms = {t["origin"], t["destination"], t["next"]["destination"], p["room"],
                 z["shop"], z["studio"]}
        if (len(rooms) != 6 or z["award"] in (z["designId"], f["award"])
                or z["worn"] == z["character"] or z["effect"] == f["effect"]
                or len({z["shop"], z["studio"], z["mat"], z["worn"],
                        t["pack"]["packedPlace"]}) != 5):
            raise ValueError("WORKSHOP")
    if any(len(group) != len(set(group)) for group in (fields, hints, ids, commands)):
        raise ValueError("WORKSHOP")


# The canvas bridge owns DOM events, handle disposal, and the lifetime of each
# mount. This controller owns only the game round, its selection, and its timer.
WORKSHOP = ROUNDS + r"""
function makeWorkshop(config,core,publish){
  "use strict";
  const t=config.transition,w=config.workshop,c=t.collect,p=t.parcel,f=t.pour;
  const z=config.felt;
  let second=false,confirming=false,cancelJob=null;
  const guard=ok=>{if(!ok)throw Error("WORKSHOP")};
  const owner=makeRounds();
  let run=null,scene=null,state,hint,selected=null,pending=null,done=false,locked=false;
  function field(obj,key){
    const d=Object.getOwnPropertyDescriptor(obj,key);
    guard(d&&"value" in d);
    return d.value;
  }
  function bind(obj,key){
    // Only the sealed linker supplies live export getters.
    guard(Object.hasOwn(obj,key));
    const fn=obj===core?obj[key]:field(obj,key);
    guard(typeof fn==="function"&&Object.getPrototypeOf(fn)===Function.prototype);
    return (...args)=>{
      const value=Reflect.apply(fn,obj,args);
      guard(value===null||typeof value!=="object"||!("then" in value));
      return value;
    };
  }
  const init=bind(core,config.init),guide=bind(core,config.guide);
  const act=bind(core,t.act),pair=bind(core,t.pack.pair);
  const movable=new Set([c.itemId,t.cut.nextId,p.item]);
  const direct=new Set([c.pickId,p.stockId,t.prep.toolId]);
  const pairs=[
    [c.itemId,c.targetId,t.pack.command],[c.itemId,t.home.targetId,t.wash.command],
    [c.itemId,t.prep.place,t.prep.command],[c.itemId,t.cut.nextId,t.vessel.command],
    [t.cut.nextId,t.vessel.nextId,t.cook.command],[t.cut.nextId,t.cook.nextId,t.drain.command],
    [p.item,c.targetId,p.load],[p.item,t.cook.nextId,p.unload],[t.cut.nextId,p.item,f.command]
  ];
  const jobs=new Map([
    [t.wash.command,{name:"wash",ms:2500,signal:t.wash.finish,finish:t.wash.finish}],
    [t.cook.command,{name:"cook",ms:2000,signal:t.cook.effect,finish:t.cook.finish}],
    [f.command,{name:"pour",ms:1100,signal:f.finish,finish:f.finish}]
  ]);
  function readonly(value,seen=new WeakSet()){
    if(!value||typeof value!=="object"||seen.has(value))return value;
    seen.add(value);
    for(const key of Object.keys(value))readonly(field(value,key),seen);
    return Object.freeze(value);
  }
  function checkFelt(next,cmd,won){
    const material=field(next,z.material),product=field(next,z.product);
    const bp=field(next,z.blueprint),started=field(next,z.started),count=field(next,z.count);
    const blank=bp===null;
    guard((blank||bp===z.award)&&typeof started==="boolean"&&(!started||!blank));
    guard(Number.isInteger(count)&&count>=0&&count<=8);
    for(const obj of [material,product]){
      guard(typeof field(obj,c.exists)==="boolean"&&typeof field(obj,c.place)==="string");
    }
    if(cmd===null){
      const history=field(next,f.collection);
      guard(blank&&!started&&count===0&&field(next,f.wearing)===history[history.length-1]);
      guard(!field(material,c.exists)&&field(material,c.place)===z.shop);
      guard(!field(product,c.exists)&&field(product,c.place)===z.studio);
      return;
    }
    guard(count===field(state,z.count)+Number(cmd===z.toolId));
    guard(bp===(cmd===z.designId?z.award:field(state,z.blueprint)));
    guard(started===(cmd===z.confirm||field(state,z.started)));
    guard(field(product,c.exists)===(count===8));
    if(cmd===z.stockId)guard(field(material,c.exists)&&field(material,c.place)===z.shop);
    if(cmd===z.material+":"+z.mat)
      guard(field(material,c.exists)&&field(material,c.place)===z.mat);
    for(const name of [z.material,z.product]){
      if(cmd===name+":"+c.targetId){
        const item=field(next,name);
        guard(field(item,c.exists)&&field(item,c.place)===t.pack.packedPlace);
      }
    }
    if(cmd===z.toolId){
      guard(started&&field(material,c.exists)&&field(material,c.place)===z.mat);
      if(count===8)guard(field(product,c.exists)&&field(product,c.place)===z.studio);
    }
    if(won)guard(count===8&&field(product,c.place)===z.worn&&field(next,f.wearing)===z.award);
  }
  function update(next,won,cmd=null){
    guard(field(next,w.chapter)===(second?z.award:f.award));
    const history=field(next,f.collection);
    guard(Array.isArray(history)&&history.filter(id=>id===f.award).length===(won||second?1:0));
    if(z)guard(history.filter(id=>id===z.award).length===(second&&won?1:0));
    if(second)checkFelt(next,cmd,won);
    else if(won)guard(field(next,f.wearing)===f.award&&field(next,t.vessel.status)===t.vessel.idle);
    const nextHint=guide(readonly(next));
    guard(typeof field(nextHint,w.guideText)==="string");
    if(second&&won)guard(field(nextHint,t.guideSource)===z.collectionId&&
      !Object.hasOwn(nextHint,c.guideTarget));
    state=next;
    hint=readonly(nextHint);
    done=won;
    // A timer from unrelated work must not dismiss a live confirmation.
    confirming=second&&cmd!==null&&(cmd===z.designId||(confirming&&cmd!==z.confirm));
    selected=null;
  }
  function view(){
    if(!run||!run.active())return null;
    return Object.freeze({state,hint,selected,pending,done,text:field(hint,w.guideText),
      second,confirming,stitches:second?field(state,z.count):0});
  }
  function close(){
    scene=null;
    owner.close();
  }
  function exclusive(fn){
    if(locked||!run.active())return false;
    locked=true;
    try{return fn()}catch(error){
      close();
      throw error;
    }finally{locked=false}
  }
  function reset(){
    scene=null;
    run=owner.begin();
    pending=null;
    cancelJob=null;
    const chapter=second?z.award:f.award;
    const next=state?init(chapter,field(state,f.collection).filter(id=>id!==chapter)):init();
    guard(field(next,t.position)===t.origin);
    update(next,false);
    return view();
  }
  function advanceChapter(){
    if(!z||!scene||!done||second)return false;
    return exclusive(()=>{second=true;return reset()});
  }
  function confirm(){
    if(!scene||!confirming)return false;
    return exclusive(()=>submit(z.confirm));
  }
  function start(handle){
    return exclusive(()=>{
      guard(!scene&&handle!==core);
      scene={sync:bind(handle,t.sync),select:bind(handle,t.select),animate:bind(handle,t.cut.animate)};
      publish(view());
      return true;
    });
  }
  function choose(id){
    selected=id;
    scene.select(id);
    if(run.active())publish(view());
    return true;
  }
  function keepParcel(next,completing){
    if(selected!==p.item||(completing!=="wash"&&completing!=="cook"))return false;
    const room=field(state,t.position),before=field(state,p.item),after=field(next,p.item);
    const place=field(before,c.place);
    if(field(next,t.position)!==room||field(after,c.place)!==place||
       field(before,c.exists)!==true||field(after,c.exists)!==true)return false;
    // Only preserve an existing pick. A carried parcel follows the player,
    // whereas a loose parcel and the counter belong to particular rooms.
    return place===t.pack.packedPlace||(room===p.room&&place===p.room)||
      (room===t.origin&&place===t.cook.nextId);
  }
  function submit(cmd,destination=null,completing=null){
    if(second&&(cmd===f.command||cmd===p.load||cmd===p.unload||completing==="pour"))return false;
    const job=jobs.get(cmd);
    if(job&&pending!==null)return false;
    const result=act(state,cmd),next=field(result,t.result);
    if(next===state)return false;
    const won=second?cmd===z.product+":"+z.character:completing==="pour";
    guard(field(result,t.effect)===(job?job.signal:won?(second?z.effect:f.effect):null));
    if(destination!==null)guard(field(next,t.position)===destination);
    const keep=keepParcel(next,completing);
    update(next,won,cmd);
    if(keep)selected=p.item;
    if(won&&cancelJob){
      cancelJob();
      pending=cancelJob=null;
    }
    if(job){
      pending=job.name;
      // The player may have changed rooms or prepared the parcel while waiting.
      // Resolve against this round's current state, never a captured snapshot.
      cancelJob=run.after(job.ms,()=>exclusive(()=>{
        guard(pending===job.name&&!done&&scene);
        pending=cancelJob=null;
        if(!submit(job.finish,null,job.name))publish(view());
      }));
    }
    scene.sync(state,hint);
    if(run.active())scene.select(selected);
    if(run.active()&&(cmd===t.prep.toolId||cmd===f.command))scene.animate(cmd);
    if(run.active())publish(view());
    return true;
  }
  function paired(a,b){
    const cmd=pair(a,b);
    if(cmd===null)return null;
    // A pairing consumes the click even if its action fails. Never reinterpret
    // it as a door, a direct action, or a different selection.
    if(second&&(a===z.material||a===z.product)){
      if(!reachable(a)||cmd!==a+":"+b)return false;
      const room=field(state,t.position);
      if(b===c.targetId)return submit(cmd);
      if(a===z.material&&b===z.mat&&room===z.studio&&field(state,z.started))return submit(cmd);
      if(a===z.product&&b===z.character&&room===t.origin&&unpacked(a,t.pack.packedPlace))
        return submit(cmd);
      return false;
    }
    if(!pairs.some(([x,y,z])=>x===a&&y===b&&z===cmd))return false;
    return submit(cmd);
  }
  function unpacked(key,location){
    const item=field(state,key);
    return field(item,c.exists)===true&&field(item,c.place)===location;
  }
  function reachable(key){
    const room=field(state,t.position);
    return unpacked(key,t.pack.packedPlace)||
      (key===z.material&&room===z.shop&&unpacked(key,z.shop))||
      (room===z.studio&&unpacked(key,key===z.product?z.studio:z.mat));
  }
  function click(id){
    const room=field(state,t.position);
    if(second){
      if(id===p.stockId||id===p.item)return false;
      if(id===z.material||id===z.product)return reachable(id)&&choose(id);
      if(id===z.stockId)return room===z.shop&&submit(id);
      if(id===z.designId)return room===z.studio&&submit(id);
      if(id===z.toolId)return room===z.studio&&field(state,z.started)&&field(state,z.count)<8&&
        unpacked(z.material,z.mat)&&submit(id);
      if(room===z.shop&&unpacked(z.material,z.shop))return false;
      if(room===z.studio&&unpacked(z.product,z.studio))return false;
      if(id===z.shopDoor&&(room===t.destination||room===z.studio))return submit(z.shopGo,z.shop);
      if(id===z.studioDoor&&room===z.shop)return submit(z.studioGo,z.studio);
      if(id===t.pack.returnId&&(room===z.shop||room===z.studio))
        return submit(t.home.command,t.origin);
    }
    if(movable.has(id))return choose(id);
    if(direct.has(id))return submit(id);
    if(room===t.origin&&id===t.pickId)return submit(t.command,t.destination);
    if(room===t.destination){
      if(id===t.next.pickId)return submit(t.next.command,t.next.destination);
      if(!second&&id===p.doorId)return submit(p.command,p.room);
    }
    if(id!==t.pack.returnId)return false;
    if(room===t.next.destination&&unpacked(c.item,c.originalPlace))return false;
    if(room===p.room&&unpacked(p.item,p.room))return false;
    if(![t.destination,t.next.destination,p.room].includes(room))return false;
    return submit(t.home.command,t.origin);
  }
  const valid=id=>typeof id==="string"&&id.length>0&&id.length<=128;
  function pick(id){
    if(!scene||done||confirming||!valid(id))return false;
    return exclusive(()=>{
      if(selected===null)return click(id);
      const accepted=paired(selected,id);
      if(accepted===true)return true;
      if(accepted===null&&click(id))return true;
      choose(null);
      return false;
    });
  }
  function drop(source,target){
    if(!scene||done||confirming||!valid(source)||!valid(target))return false;
    return exclusive(()=>paired(source,target)===true);
  }
  function cancel(){
    if(!scene||done||confirming||selected===null)return false;
    return exclusive(()=>choose(null));
  }
  reset();
  return Object.freeze({start,pick,drop,cancel,restart:()=>exclusive(reset),advanceChapter,
    confirm,close,view});
}
"""
