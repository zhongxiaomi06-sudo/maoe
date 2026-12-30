"""Synthetic round lifetimes and a manual clock. No renderer or game code."""

import subprocess
import sys
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from helmet_session import ROUNDS  # noqa: E402

NODE = TOOLS.parent / "native/runtime/node_modules/node-bin-darwin-arm64/bin/node"
HARNESS = r"""
"use strict";
const assert=require("node:assert/strict");
let time=0, sequence=0, failSet=false, failClear=false;
const performance={now:()=>time};
const jobs=new Map(), cleared=[], log=[];
function setTimeout(fn,ms){
  if(failSet)throw Error("SET");
  const id=sequence++;
  jobs.set(id,{fn,ms,id});
  return id;
}
function clearTimeout(id){
  cleared.push(id);
  if(failClear)throw Error("CLEAR");
  jobs.delete(id);
}
function job(){
  assert.equal(jobs.size,1);
  return jobs.values().next().value;
}
function wake(task,at){
  time=at;
  if(jobs.get(task.id)===task)jobs.delete(task.id);
  task.fn();
}
const rounds=makeRounds();
"""


def simulate(example):
    program = HARNESS + ROUNDS + example
    subprocess.run([NODE, "--input-type=commonjs", "--max-old-space-size=64", "-"],
                   cwd=TOOLS.parent, input=program.encode("ascii"), timeout=8, check=True,
                   env={"HOME": "/dev/null", "PATH": "/usr/bin:/bin"})


class Session(unittest.TestCase):
    def test_independent_rounds_and_permanent_close(self):
        self.assertTrue(ROUNDS.isascii())
        simulate(r"""
rounds.end();
const a=rounds.begin(), other=makeRounds(), independent=other.begin();
assert.deepEqual(Object.keys(a).sort(),["active","after","once","own","pending"]);
a.own(()=>log.push("first"));
a.own(()=>{assert(!a.active());log.push("last")});
const b=rounds.begin();
assert.notEqual(a,b);
assert(!a.active()&&b.active()&&independent.active());
assert.deepEqual(log,["last","first"]);
a.own(()=>log.push("late"));
b.own(()=>log.push("second"));
rounds.end();rounds.end();
assert(!b.active());
const c=rounds.begin();
c.own(()=>log.push("close"));
rounds.close();rounds.close();rounds.end();
assert.deepEqual(log,["last","first","late","second","close"]);
assert(!c.active()&&independent.active());
assert.throws(()=>rounds.begin(),/ROUND_CLOSED/);
other.close();
assert(!independent.active());
""")

    def test_once_is_gated_before_dispatch_and_cannot_be_replayed(self):
        simulate(r"""
const a=rounds.begin();
const obj={fire:a.once(function(v){
  assert.equal(this,obj);
  log.push(v);
  obj.fire("nested");
  return 42;
})};
assert.equal(obj.fire("first"),42);
obj.fire("repeat");
const fail=a.once(()=>{throw Error("ONCE")});
assert.throws(fail,/ONCE/);
fail();
const stale=a.once(()=>log.push("stale"));
const advance=a.once(()=>{rounds.begin();stale()});
advance();advance();stale();
assert.deepEqual(log,["first"]);
assert.throws(()=>a.after(1100,stale),/ROUND_INACTIVE/);
""")

    def test_delay_and_callback_contract_rejects_invalid_inputs(self):
        simulate(r"""
const a=rounds.begin();
for(const delay of [true,null,"1100",1100.5,0,1,1099,1101,2001,2501,Infinity,NaN])
  assert.throws(()=>a.after(delay,()=>{}),/ROUND_DELAY/);
for(const f of [null,1,false,"run",{},undefined]){
  assert.throws(()=>a.own(f),/ROUND_CALLBACK/);
  assert.throws(()=>a.once(f),/ROUND_CALLBACK/);
  assert.throws(()=>a.after(2000,f),/ROUND_CALLBACK/);
}
assert(!a.pending());
assert.equal(jobs.size,0);
""")

    def test_each_action_cancelled_just_before_deadline_and_id_reused(self):
        simulate(r"""
for(const delay of [2500,2000,1100,620]){
  time=0;
  const a=rounds.begin();
  const cancel=a.after(delay,()=>log.push("stale"));
  assert(a.pending());
  const old=job();
  assert.equal(old.ms,delay);
  assert.throws(()=>a.after(1100,()=>{}),/ROUND_PENDING/);
  time=delay-1;
  const b=rounds.begin();
  assert(!a.active()&&!a.pending()&&!b.pending());
  assert.equal(jobs.size,0);
  sequence=old.id;
  b.after(delay,()=>log.push(delay));
  const next=job();
  assert.equal(old.id,next.id);
  cancel();cancel();wake(old,delay);
  assert(b.pending()&&job()===next);
  wake(next,2*delay-1);
  assert(!b.pending());
  wake(old,2*delay);wake(next,2*delay);
}
assert.deepEqual(log,[2500,2000,1100,620]);
assert.equal(cleared.length,4);
""")

    def test_early_wakeup_deadline_and_late_delivery(self):
        simulate(r"""
const a=rounds.begin();
time=10.25;
a.after(2500,()=>log.push(time));
const first=job();
wake(first,2000);
const second=job();
assert.equal(second.ms,511);
wake(second,2510);
const third=job();
assert.equal(third.ms,1);
wake(first,2510.25);wake(second,2510.25);
assert(a.pending()&&job()===third);
assert.deepEqual(log,[]);
wake(third,2510.25);
a.after(1100,()=>log.push(time));
const delayed=job();
wake(delayed,60000);wake(delayed,60001);
assert.deepEqual(log,[2510.25,60000]);
assert(!a.pending());
""")

    def test_callback_can_arm_next_job_even_if_it_throws(self):
        simulate(r"""
const a=rounds.begin();
const oldCancel=a.after(2000,()=>{
  assert(!a.pending());
  log.push("first");
  a.after(1100,()=>log.push("last"));
  throw Error("CALLBACK");
});
const first=job();
assert.throws(()=>wake(first,2000),/CALLBACK/);
oldCancel();wake(first,2100);
assert(a.pending());
wake(job(),3100);
const cancel=a.after(1100,()=>log.push("cancelled")), cancelled=job();
cancel();cancel();
a.after(1100,()=>log.push("third"));
cancel();wake(cancelled,4200);
wake(job(),4200);
assert.deepEqual(log,["first","last","third"]);
assert(!a.pending());
""")

    def test_callback_restarts_without_transferring_ownership(self):
        simulate(r"""
const a=rounds.begin();
let b;
a.own(()=>log.push("old"));
const cancel=a.after(2500,()=>{
  b=rounds.begin();
  b.own(()=>log.push("new"));
  b.after(2000,()=>log.push("done"));
  assert.throws(()=>a.after(2000,()=>{}),/ROUND_INACTIVE/);
});
const stale=job();
wake(stale,2500);
cancel();wake(stale,2600);
assert(!a.active()&&b.active()&&b.pending());
wake(job(),4500);
b.own(()=>{throw Error("CLOSING")});
assert.throws(()=>rounds.close(),/ROUND_CLEANUP/);
rounds.close();
assert.throws(()=>rounds.begin(),/ROUND_CLOSED/);
assert.deepEqual(log,["old","done","new"]);
""")

    def test_cleanup_errors_do_not_leak_jobs_or_activate_new_round(self):
        simulate(r"""
const a=rounds.begin();
a.after(1100,()=>log.push("stale"));
const old=job();
a.own(()=>log.push("final"));
a.own(()=>{throw Error("DISPOSE")});
a.own(()=>{
  assert(!a.active()&&!a.pending());
  rounds.end();
  assert.throws(()=>rounds.begin(),/ROUND_CLEANING/);
  log.push("start");
});
failClear=true;
assert.throws(()=>rounds.begin(),err=>{
  assert(err instanceof AggregateError);
  assert.deepEqual(err.errors.map(e=>e.message),["CLEAR","DISPOSE"]);
  return true;
});
assert(!a.active());
wake(old,1100);
assert.deepEqual(log,["start","final"]);
failClear=false;
const b=rounds.begin();
b.own(()=>rounds.close());
assert.throws(()=>rounds.begin(),/ROUND_CLOSED/);
assert(!b.active());
rounds.close();
assert.throws(()=>rounds.begin(),/ROUND_CLOSED/);
""")

    def test_failed_clock_or_timer_is_never_counted_as_completion(self):
        simulate(r"""
const a=rounds.begin();
const schedule=()=>a.after(1100,()=>log.push("bad"));
for(time of [NaN,Infinity,-1,"0",Number.MAX_SAFE_INTEGER]){
  assert.throws(schedule,/ROUND_CLOCK/);
  assert(!a.pending());
}
time=10;
failSet=true;
assert.throws(schedule,/SET/);
assert(!a.pending());
failSet=false;
schedule();
assert.throws(()=>wake(job(),9),/ROUND_CLOCK/);
assert(!a.pending());
schedule();
failSet=true;
assert.throws(()=>wake(job(),15),/SET/);
assert(!a.pending());
failSet=false;
schedule();
rounds.close();
assert(!a.pending());
assert.deepEqual(log,[]);
assert.equal(jobs.size,0);
""")


if __name__ == "__main__":
    unittest.main()
