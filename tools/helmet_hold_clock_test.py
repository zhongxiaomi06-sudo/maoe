"""Synchronous binding and timer tests with the manual clock and real round leases."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helmet_hold_clock import HOLD_CLOCK  # noqa: E402
from helmet_session_test import simulate  # noqa: E402


def run_clock(example):
    simulate(HOLD_CLOCK + "\n" + example)


class HoldClock(unittest.TestCase):
    def test_local_binding_and_exact_periods(self):
        self.assertTrue(HOLD_CLOCK.isascii())
        run_clock(r"""
const lease=rounds.begin(), clock=makeHoldClock(lease);
assert.equal(makeHoldClock(lease),clock);
assert(Object.isFrozen(clock));
assert.deepEqual(Object.keys(clock).sort(),["clearInterval","pause","setInterval","setTimeout"]);
assert.throws(()=>makeHoldClock({}),/HOLD_LEASE/);
assert.throws(()=>lease.after(700,()=>{}),/ROUND_DELAY/);
for(const [schedule,delay] of [[clock.setInterval,260],[clock.setTimeout,700]]){
  for(const wrong of [null,false,0,String(delay),delay+.1,delay-1,delay+1,Infinity,NaN]){
    assert.throws(()=>schedule(()=>{},wrong),/HOLD_DELAY/);
  }
  for(const fn of [null,false,"js",{},42])
    assert.throws(()=>schedule(fn,delay),/HOLD_CALLBACK/);
  assert.throws(()=>schedule(()=>{},delay,1),/HOLD_ARGUMENTS/);
}
assert.equal(jobs.size,0);
assert.equal(globalThis.makeHoldClock,undefined);
rounds.end();
assert.throws(()=>makeHoldClock(lease),/HOLD_INACTIVE/);
assert.throws(()=>clock.setInterval(()=>{},260),/HOLD_INACTIVE/);
assert.throws(()=>clock.setTimeout(()=>{},700),/HOLD_INACTIVE/);
""")

    def test_pause_resume_preserves_captured_progress_and_rejects_old_ticks(self):
        run_clock(r"""
const clock=makeHoldClock(rounds.begin());
function bind(setInterval,clearInterval,setTimeout){
  let handle,frame=1,beats=0;
  function press(){
    handle=setInterval(function(){
      if(++beats===3){ frame++; beats=0; }
      if(frame===4)setTimeout(()=>log.push("done"),700);
    },260);
  }
  return {press,release(){clearInterval(handle)},read(){return [frame,beats]}};
}
const control=bind(clock.setInterval,clock.clearInterval,clock.setTimeout);
control.press();
const first=job();
time=99;control.press();
assert.equal(job(),first);
wake(first,260);
wake(job(),520);
assert.deepEqual(control.read(),[1,2]);
const stale=job();
control.release();
assert.equal(jobs.size,0);
sequence=stale.id;
time=3000;control.press();
const fresh=job();
wake(stale,3260);
assert.equal(job(),fresh);
assert.deepEqual(control.read(),[1,2]);
wake(fresh,3260);
assert.deepEqual(control.read(),[2,0]);
for(const reason of ["blur","cancel","leave"]){
  const old=job();
  clock.pause();clock.pause();
  assert.equal(jobs.size,0);
  wake(old,time+1000);
  assert.deepEqual(control.read(),[2,0]);
  control.press();
}
for(let i=1;i<=6;i++)wake(job(),time+260);
assert.deepEqual(control.read(),[4,0]);
control.release();clock.pause();
assert.equal(job().ms,700);
const complete=job();
wake(complete,time+700);wake(complete,time+700);
assert.deepEqual(log,["done"]);
assert.equal(jobs.size,0);
""")

    def test_delay_uses_monotonic_deadline_and_never_catches_up_a_burst(self):
        run_clock(r"""
const clock=makeHoldClock(rounds.begin());
time=7.25;
const key=clock.setInterval(()=>log.push(time),260);
const tick=job();
wake(tick,267);
assert.equal(job().ms,1);
const valid=job();
wake(tick,267.25);
assert.equal(job(),valid);
wake(valid,267.25);
const late=job();
wake(late,5000);wake(late,5000);
assert.deepEqual(log,[267.25,5000]);
assert.equal(job().ms,260);
clock.clearInterval(key);
const newer=clock.setInterval(()=>log.push("new"),260);
clock.clearInterval(key);
assert.notEqual(key,newer);
wake(job(),5260);
clock.setTimeout(()=>log.push("done"),700);
const first=job();
wake(first,5959);
const second=job();
assert.equal(second.ms,1);
wake(first,5960);
assert.equal(job(),second);
wake(second,5960);
assert.deepEqual(log,[267.25,5000,"new","done"]);
""")

    def test_one_completion_and_no_reentrant_or_parallel_registration(self):
        run_clock(r"""
const lease=rounds.begin(),clock=makeHoldClock(lease);
const start=()=>clock.setInterval(()=>log.push("beat"),260);
const complete=()=>clock.setTimeout(()=>{
  log.push("done");
  assert.throws(start,/HOLD_FINISHED/);
  assert.throws(complete,/HOLD_FINISHED/);
},700);
const token=start(),pending=job();
assert.equal(clock.setInterval(()=>log.push("wrong"),260),token);
assert.equal(job(),pending);
wake(pending,260);
const old=job();
complete();
assert.throws(complete,/HOLD_FINISHED/);
assert.throws(start,/HOLD_FINISHED/);
assert.equal(makeHoldClock(lease),clock);
clock.clearInterval(token);
wake(old,520);
wake(job(),960);
assert.throws(complete,/HOLD_FINISHED/);
assert.deepEqual(log,["beat","done"]);
assert.equal(jobs.size,0);
""")

    def test_restart_at_last_millisecond_and_close_with_reused_timer_ids(self):
        run_clock(r"""
const a=makeHoldClock(rounds.begin());
a.setTimeout(()=>log.push("stale"),700);
const pending=job();
time=699;
const b=makeHoldClock(rounds.begin());
sequence=pending.id;
b.setInterval(()=>log.push("b"),260);
const tick=job();
wake(pending,700);
assert.equal(job(),tick);
wake(tick,959);
const old=job();
const c=makeHoldClock(rounds.begin());
sequence=old.id;
c.setTimeout(()=>log.push("c"),700);
const fresh=job();
a.pause();b.pause();
wake(old,1219);
assert.equal(job(),fresh);
rounds.close();
assert.equal(jobs.size,0);
wake(fresh,1659);
assert.deepEqual(log,["b"]);
""")

    def test_reentrant_pause_or_restart_never_reschedules_the_old_tick(self):
        run_clock(r"""
const clock=makeHoldClock(rounds.begin());
clock.setInterval(()=>{
  clock.pause();
  clock.setInterval(()=>{
    const next=makeHoldClock(rounds.begin());
    next.setTimeout(()=>log.push("next"),700);
  },260);
},260);
wake(job(),260);
wake(job(),520);
assert.equal(job().ms,700);
wake(job(),1220);
assert.deepEqual(log,["next"]);
assert.equal(jobs.size,0);
""")

    def test_failed_beat_cannot_commit_a_newly_armed_completion(self):
        run_clock(r"""
const clock=makeHoldClock(rounds.begin());
let failed;
clock.setInterval(()=>{
  clock.setTimeout(()=>log.push("invalid"),700);
  failed=job();
  throw Error("BEAT");
},260);
assert.throws(()=>wake(job(),260),/BEAT/);
assert.equal(jobs.size,0);
wake(failed,960);
assert.deepEqual(log,[]);
const next=makeHoldClock(rounds.begin());
next.setTimeout(()=>log.push("valid"),700);
wake(job(),1660);
assert.deepEqual(log,["valid"]);
""")

    def test_broken_clock_timer_and_callback_fail_without_extra_ticks(self):
        run_clock(r"""
for(time of [NaN,Infinity,-1,Number.MAX_SAFE_INTEGER]){
  const clock=makeHoldClock(rounds.begin());
  assert.throws(()=>clock.setInterval(()=>{},260),/HOLD_CLOCK/);
  assert.equal(jobs.size,0);
}
time=5;
const a=makeHoldClock(rounds.begin());
a.setInterval(()=>log.push("early"),260);
assert.throws(()=>wake(job(),4),/HOLD_CLOCK/);
const b=makeHoldClock(rounds.begin());
failSet=true;
assert.throws(()=>b.setTimeout(()=>log.push("bad"),700),/SET/);
failSet=false;
const c=makeHoldClock(rounds.begin());
c.setInterval(()=>{throw Error("BEAT")},260);
assert.throws(()=>wake(job(),264),/BEAT/);
assert.equal(jobs.size,0);
const d=makeHoldClock(rounds.begin());
d.setInterval(()=>log.push("late"),260);
const stale=job();
failClear=true;
assert.throws(()=>rounds.close(),/ROUND_CLEANUP/);
wake(stale,524);
assert.deepEqual(log,[]);
""")


if __name__ == "__main__":
    unittest.main()
