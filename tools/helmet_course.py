"""Bounded offline reachability check, completely separate from the input bridge."""

import json


def validate_result(level, obj, *, diversify=False):
    def check(value):
        if not value:
            raise ValueError("JUMP_RESULT")

    fields = {"level", "hz", "settle", "short", "completed", "replays", "frames",
              "landings", "springs", "walls", "attempts", "steps", "releases", "end"}
    check(type(diversify) is bool)
    if diversify:
        fields |= {"platforms", "depth", "frontier"}
    check(type(obj) is dict and set(obj) == fields)
    check(all(type(obj[k]) is int and obj[k] >= 0 for k in fields - {"releases", "end"}))
    check(obj["level"] == level and obj["hz"] == 120 and obj["completed"] in (0, 1))
    check(obj["settle"] <= 240 and (level != 1 or not obj["settle"]) and 2 <= obj["short"] <= 240)
    check(1 <= obj["attempts"] <= 4096 and obj["attempts"] <= obj["steps"] <= 400000)
    ticks, end = obj["releases"], obj["end"]
    check(type(ticks) is list and type(end) is str)
    count, frames = len(ticks), obj["frames"]
    if diversify:
        # A new release needs a prior landing. Each candidate landing costs
        # at least one step beyond the launch; a launch cannot add support.
        attempts, steps, frontier = obj["attempts"], obj["steps"], obj["frontier"]
        check(max(1, count) <= obj["depth"] <= min(64, attempts, frontier+1))
        check(frontier <= min(attempts, steps-attempts))
        check(1 <= obj["platforms"] <= 1+steps-attempts)
    if obj["completed"]:
        check(end == "WON" and obj["replays"] == 2 and 1 <= count <= 64)
        check(1 <= frames <= 14400 and frames <= obj["steps"] + obj["settle"])
        check(all(type(v) is int and 0 < abs(v) <= frames for v in ticks))
        check(obj["settle"] < abs(ticks[0]) and obj["attempts"] >= count)
        check(all(abs(b)-abs(a) >= 2 for a, b in zip(ticks, ticks[1:])))
        check(count-1 <= obj["landings"] <= frames and obj["walls"] <= frames)
        check(obj["springs"] + count + obj["landings"] <= frames)
    else:
        check(end == "UNRESOLVED" and not ticks and not any(
            obj[k] for k in ("replays", "frames", "landings", "springs", "walls")))
    check(len(json.dumps(obj, separators=(",", ":"))) < 1200)


# Candidate exploration is diagnostic only. It never drives a mounted game.
# Only trials from fresh(), replayed independently, can establish a witness.
def body(advance, expected, *, diversify=False):
    if type(diversify) is not bool:
        raise ValueError("JUMP_PLAN")
    program = _COURSE
    if diversify:
        # Both paths must start at the pinned contact and use the very same
        # two fresh, step-by-step replays. Do not fork either of those checks.
        first = program.index("    const distance=")
        last = program.index("    exact(snapshot(levels)===original);", first)
        program = program[:first] + _DIVERSE + program[last:]
    return program.replace("__ADVANCE__", advance).replace("__CONTACT__", json.dumps(expected))


_DIVERSE = r"""
    const queue=[],seen=new Set(),platforms=new Set([read(first).ground]);
    const lanes=new Map(),zones=new Map();
    const opening=new Set([4,8,12,16,20,24,28,32,37,44,54,66,96,132,180]);
    let winner=null,turn=0;
    row.depth=0;row.frontier=0;
    const visits=(map,k)=>map.get(k)||0;
    // Keep a bounded pool of *actual* states. Coordinates, velocities and
    // arrival times rank or thin the pool, never manufacture a successor.
    // Alternate forward, high, sparsely explored and opposing approaches.
    function score(r,mode){
      const zone=visits(zones,r.zone),lane=visits(lanes,r.lane);
      if(mode===0)return r.x-.25*r.y-8*zone-30*r.pass;
      if(mode===1)return .7*r.x-1.35*r.y-20*zone-42*r.pass;
      if(mode===2)return r.x-.4*r.y-88*zone-65*r.pass;
      return .6*r.x-.4*r.y-38*lane-36*r.pass+(lane===0?240:0);
    }
    function enqueue(r){
      queue.push(r);
      if(queue.length<=128)return;
      let worst=0;
      for(let i=1;i<queue.length;i++)if(score(queue[i],2)<score(queue[worst],2))worst=i;
      queue.splice(worst,1);
    }
    function offer(s,t,keys){
      if(keys.length>=64||t>=14399)return;
      const {ground,vx}=read(s),x=own(s,p.x),y=own(s,p.y);
      const lane=[ground,Math.sign(vx)].join(":");
      const zone=[lane,Math.floor(x/48),Math.floor(y/32)].join(":");
      // Timed hazards may distinguish two adjacent arrival ticks.
      const cell=[lane,Math.floor(x/4),Math.floor(y/4),Math.floor(vx/4),t].join(":");
      if(seen.has(cell))return;
      seen.add(cell);
      enqueue({s,t,keys,x,y,lane,zone,pass:0});
    }
    function contact(a){
      if(a.now.ground>=0)platforms.add(a.now.ground);
    }
    offer(first,settle,[]);
    while(queue.length&&!winner&&!exhausted()){
      const mode=turn++%4;
      let best=0;
      for(let i=1;i<queue.length;i++)if(score(queue[i],mode)>score(queue[best],mode))best=i;
      const root=queue.splice(best,1)[0],{keys,zone,lane}=root;
      const used=visits(zones,zone);
      zones.set(zone,used+1);lanes.set(lane,visits(lanes,lane)+1);
      // Interleave the wait samples of neighbouring landings. A revisited
      // state fills a different residue until all offsets have been tried.
      if(!root.pass)root.offset=(used*7+root.t*3)%13;
      const offset=(1+root.offset+root.pass*7)%13;
      const s=structuredClone(root.s);
      let t=root.t;
      for(let d=0;d<=208&&t<14400&&!winner&&!exhausted();d++){
        if(d>0){
          row.steps++;
          const a=tick(s);t++;
          contact(a);
          if(a.now.status===p.won&&keys.length)winner={s,t,keys};
          if(a.now.status!==p.playing)break;
        }
        if(d===0||d===27||(!keys.length&&opening.has(d))){
          if(root.pass)continue;
        }else if(d%13!==offset)continue;
        const now=read(s);
        if(now.ground<0||now.vy!==0||t>=14399)continue;
        for(const key of [p.long,p.short]){
          if(winner||exhausted())break;
          const trial=structuredClone(s);
          const route=keys.concat((t+1)*(key===p.long?-1:1));
          row.depth=Math.max(row.depth,route.length);
          row.attempts++;
          for(let i=1;i<=480&&t+i<=14400&&row.steps<400000;i++){
            row.steps++;
            const a=tick(trial,i===1?key:null,true);
            if(!a)break;
            contact(a);
            if(a.now.status===p.won){
              winner={s:trial,t:t+i,keys:route};break;
            }
            if(a.now.status===p.failed)break;
            if(a.land){
              row.frontier++;
              offer(trial,t+i,route);break;
            }
          }
        }
      }
      if(++root.pass<13)enqueue(root);
    }
    row.platforms=platforms.size;
"""


_COURSE = r"""
    const level=own(plan,"courseLevel"), [settle,short]=__CONTACT__;
    const clock=120, start=levels[level-1], first=fresh(start);
    const pristine=snapshot(first);
    const row={level,hz:clock,settle,short,attempts:0,steps:0,frames:0,landings:0,
      springs:0,walls:0,completed:0,end:"UNRESOLVED",releases:[],replays:0};
    function exact(ok){code="JUMP_REPLAY";must(ok)}
    function begin(){
      const state=fresh(start);
      exact(snapshot(state)===pristine&&snapshot(levels)===original);
      return state;
    }
    function tick(state,key=null,trial=false){
      const prior=read(state),launch=key!==null;
      code="JUMP_STATE";
      must(prior.status===p.playing&&(!launch||prior.ground>=0&&prior.vy===0));
__ADVANCE__
      code="JUMP_EVENT";
      const failed=tags.includes(p.hurt)||tags.includes(p.fall);
      must(failed===(now.status===p.failed)&&tags.includes(p.goal)===(now.status===p.won));
      must(!jump||launch&&!land&&!spring&&now.ground===-1&&now.vy<0);
      if(launch&&!jump){
        // A candidate release can be ignored, e.g. if contact already ended
        // the run. Discard it entirely. Never allow this during replay.
        must(trial);
        return null;
      }
      must(!spring||now.ground===-1&&now.vy<0);
      must(!land||now.ground>=0&&now.vy===0);
      if(now.status===p.playing&&prior.ground<0)must(land===(now.ground>=0));
      return {now,tags,land,spring};
    }
    // Match the parent contact before considering alternative input sequences.
    function initial(state){
      let n=0;
      while(read(state).ground<0&&n<240){
        const a=tick(state);
        exact(!a.spring&&a.now.status===p.playing);
        n++;
      }
      exact(n===settle&&read(state).ground>=0);
    }
    const base=begin();
    initial(base);
    for(let i=1;i<=short;i++){
      const a=tick(base,i===1?p.short:null);
      exact(a.now.status===p.playing&&(a.spring||a.land)===(i===short));
    }
    initial(first);
    const exhausted=()=>row.steps>=400000||row.attempts>=4096;
    const distance=s=>own(s,p.x);
    // Local copies are search scratch. Their identities are not relied upon for replay.
    const candidates=[{s:first,t:settle,keys:[]}];
    let winner=null;
    for(let depth=0;depth<64&&!winner&&!exhausted()&&candidates.length;depth++){
      const frontier=[];
      for(const root of candidates){
        let {s,t,keys}=root;
        for(let d=0;d<=180&&t<14400&&!winner&&!exhausted();d++){
          if(d>0){
            row.steps++;
            const a=tick(s);t++;
            if(a.now.status===p.won&&keys.length)winner={s,t,keys};
            if(a.now.status!==p.playing)break;
          }
          if(d!==0&&d!==8&&d!==16&&d!==28&&d!==44&&d!==66&&d!==96&&d!==132&&d!==180)continue;
          if(read(s).ground<0||t>=14399)continue;
          for(const key of [p.long,p.short]){
            if(exhausted()||winner)break;
            row.attempts++;
            const trial=structuredClone(s);
            const route=keys.concat((t+1)*(key===p.long?-1:1));
            for(let i=1;i<=480&&t+i<=14400&&row.steps<400000;i++){
              row.steps++;
              const a=tick(trial,i===1?key:null,true);
              if(!a)break;
              if(a.now.status===p.won){
                winner={s:trial,t:t+i,keys:route};break;
              }
              if(a.now.status===p.failed)break;
              if(a.land){
                frontier.push({s:trial,t:t+i,keys:route});break;
              }
            }
          }
        }
        if(winner||exhausted())break;
      }
      candidates.length=0;
      frontier.sort((a,b)=>distance(b.s)-distance(a.s)||a.t-b.t);
      // Retain different landing zones instead of three near-identical trajectories.
      for(const r of frontier){
        if(candidates.some(q=>Math.abs(distance(r.s)-distance(q.s))<20&&
          read(r.s).ground===read(q.s).ground))continue;
        candidates.push(r);
        if(candidates.length===3)break;
      }
      // If all three lanes would converge, keep a distinct arrival time
      // or approach anyway. A later jump may depend on a moving obstacle.
      for(const r of frontier){
        if(candidates.length===3)break;
        if(!candidates.some(q=>distance(r.s)===distance(q.s)&&r.t===q.t))
          candidates.push(r);
      }
    }
    exact(snapshot(levels)===original);
    if(!winner)return row;
    const a=begin(),b=begin();
    let index=0;
    for(let i=1;i<=winner.t;i++){
      const when=winner.keys[index];
      const key=Math.abs(when)===i?(when>0?p.short:p.long):null;
      if(key!==null)index++;
      const one=tick(a,key),two=tick(b,key);
      exact(one.now.status===(i===winner.t?p.won:p.playing)&&
        JSON.stringify(one.tags)===JSON.stringify(two.tags)&&snapshot(a)===snapshot(b));
      if(one.land)row.landings++;
      if(one.spring)row.springs++;
      if(one.tags.includes(p.wall))row.walls++;
    }
    exact(index===winner.keys.length&&snapshot(a)===snapshot(winner.s)&&snapshot(levels)===original);
    return {...row,frames:winner.t,end:"WON",completed:1,replays:2,releases:winner.keys}
"""
