"""Offline excavation on the synthetic terrain, with real transferable mesh replies."""

import asyncio
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_density_test as prior  # noqa: E402
import helmet_excavate as app  # noqa: E402
import helmet_ground_test as support  # noqa: E402

h, t = app.h, app.terrain
SPEC = dict(edit="cut", wait="settle")
EDIT = dict(calls=1, densityDeeper=True, geometryDeeper=True, replaced=True,
            meshSent=3, meshReceived=1, detailSent=1, detailReceived=0)
SAMPLE = dict(support.OK, density=prior.GOOD, edit=EDIT, sent=5, received=3,
              detailSent=2, detailReceived=1, visible=2, hidden=0, vertices=6,
              triangles=2, bytes=360)


class History(unittest.TestCase):
    invoke = prior.History.invoke
    enter = prior.History.enter

    def setUp(self):
        prior.History.setUp(self)
        seal = prior.History.send(self)["seal"]
        self.previous = prior.History.send(self, confirm=seal)
        self.run.reset_mock()
        self.run.return_value = SAMPLE
        self.req = dict(self.req, densityRelease="d"*40, densitySeal=seal)
        self.resolve = self.enterContext(patch.object(app, "resolve", return_value=SPEC))

    def send(self, **extra):
        return self.invoke(app, "e"*40, dict(self.req, **extra))

    def history(self):
        return {f: f.read_bytes() for f in self.hub.rglob("*")
                if f.is_file() and "terrain-edits" not in f.parts}

    def test_read_only_history_and_single_execution(self):
        before = self.history()
        self.assertTrue(before)
        with patch.object(app.density, "_handoff", wraps=app.density._handoff) as older:
            seal = self.send()["seal"]
            self.run.assert_not_called()
            result = self.send(confirm=seal)
            self.assertEqual(result["scope"], "terrain-edit")
            self.assertEqual(result["sample"], SAMPLE)
            self.assertEqual(result["files"], self.previous["files"])
            phase = self.run.call_args.kwargs["ground"]
            self.assertNotEqual(phase.observer_digest(), phase.prior.observer_digest())
            self.assertTrue(result["verified"] and result["current"])
            self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))
            with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
                self.send(confirm=seal)
            self.assertEqual(older.call_count, 4)
            for call in older.call_args_list:
                self.assertTrue(call.kwargs["rebuild"])
                self.assertEqual(set(call.args[3]), app.density.FIELDS | {"audit"})
                self.assertEqual(call.args[3]["audit"], self.req["densitySeal"])
        self.run.assert_awaited_once()
        self.assertIsInstance(self.run.call_args.kwargs["ground"], app.excavate.Phase)
        self.assertEqual(self.history(), before)
        files = [p for p in (self.hub/"terrain-edits").rglob("*") if p.is_file()]
        self.assertTrue(files)
        for p in files:
            for token in (b"PRIVATE", b"query", b"settle"):
                self.assertNotIn(token, p.read_bytes())

    def test_changed_history_and_failed_audit(self):
        for bad in (dict(densitySeal="a"*64), dict(bindings=list(reversed(self.req["bindings"]))),
                    dict(edit="cut"), dict(confirm="a"*64, audit="a"*64)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.send(**bad)
        self.resolve.assert_not_called()
        seal = self.send()["seal"]
        self.run.side_effect = ValueError("EDIT_GEOMETRY")
        result = self.send(confirm=seal)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["code"], "EDIT_GEOMETRY")
        self.assertEqual(self.send(audit=seal), dict(result, readOnly=True))
        with self.assertRaisesRegex(ValueError, "ALREADY_STARTED"):
            self.send(confirm=seal)
        self.run.assert_awaited_once()


class Limits(unittest.TestCase):
    def test_receipt(self):
        validate = app.excavate.Phase.validate
        validate(SAMPLE)
        for change in (dict(calls=True), dict(meshReceived=0), dict(meshSent=4),
                       dict(detailSent=0), dict(detailReceived=3), dict(replaced=False),
                       dict(densityDeeper=1), dict(geometryDeeper=False), dict(distance=1)):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "EDIT_SNAPSHOT"):
                validate(dict(SAMPLE, edit={**EDIT, **change}))


# Adapt only the compiled synthetic fixture. The actual handoff must use
# exactly the previous three scripts and never substitute a world or worker.
_WORLD = b"""
class Field {
    query(x,y,z,dx,dy,dz,limit) {
        if (x!==2.5 || y!==145.25 || z!==4.5 || dx!==0 || dy!==-1 || dz!==0 ||
            !Number.isFinite(limit) || limit<3.5) throw 1;
        return this.dug ? 2.625 : 1.625;
    }
}
class Space {
    grid=new Field();
    cut(x,y,z,r) {
        if (this.grid.dug || x!==2.5 || y!==143.625 || z!==4.5 || r!==1.5) throw 2;
        this.grid.dug=true;
        this.pending=this.refresh({edit:true,x,y,z,r});
        return [];
    }
    settle(top=-100) { return new Promise(done=>this.pending.then(done)); }
"""

_SETUP = b"""
    world.refresh=notice=>{
        for (const worker of workers) worker.postMessage(notice);
        extra.postMessage(notice);
        const w=workers[0], attach=w.onmessage;
        return new Promise((done,fail)=>{
            w.onerror=fail;
            w.onmessage=event=>{
                world.group.remove(world.center);
                attach.call(w,event);
                done();
            };
            w.postMessage({task:0,x:arg.x,y:arg.y,z:arg.z});
        });
    };
"""

# Consume edit broadcasts without sending replies. Only the next normal
# task on worker zero produces new geometry, from that worker's own state.
_NOTIFY = b"""
let appliedCut=false;
self.addEventListener("message", e=>{
    if (e.data?.edit!==true) return;
    e.stopImmediatePropagation();
    const {x,y,z,r}=e.data;
    if (appliedCut || x!==2.5 || y!==143.625 || z!==4.5 || r!==1.5) throw 4;
    appliedCut=true;
},true);
"""

# Interior contact at the original X/Z. Keep the original winding, normals,
# index and actual four transferred buffers in both mesh replies.
_MESH = b"""
    if (task===0) {
        const v=y-1.625-(appliedCut ? 1 : 0);
        position.set([x-.25,v,z-.25, x-.25,v,z+.75, x+.75,v,z-.25]);
    }
"""


def _replace(raw, key, value):
    if raw.count(key) != 1:
        raise ValueError("FIXTURE_CHANGED")
    return raw.replace(key, value)


def _scripts(original, case):
    scripts = support.phase.link(original.scripts)
    host, mesh = scripts["host"], scripts["mesh"]
    setup, world, shape = _SETUP, _WORLD, _MESH
    if case == "fixed density":
        world = _replace(world, b"2.625", b"1.625")
    elif case == "fixed mesh":
        shape = _replace(shape, b"appliedCut ? 1 : 0", b"0")
    elif case == "missing detail":
        setup = _replace(setup, b"extra.postMessage(notice);", b"")
    elif case == "missing mesh notice":
        setup = _replace(setup, b"worker of workers)", b"worker of workers.slice(0,1))")
    elif case == "non-array edit":
        world = _replace(world, b"return [];", b"return {};")
    elif case != "ok":
        raise ValueError("FIXTURE_CASE")
    host = _replace(host, b"class Space {", world)
    # Remember task zero by identity, independent of worker completion order.
    host = _replace(host, b"resolve(i);\n        };\n        w.postMessage(",
                    b"if(i===0)world.center=world.group.children.at(-1);\n"
                    b"            resolve(i);\n        };\n        w.postMessage(")
    end = b"return Promise.all(tasks).then(() => world);"
    host = _replace(host, end, setup+end)
    reply = b"self.postMessage({ task, position, normal, color, index },"
    workers = dict(mesh=_NOTIFY + _replace(mesh, reply, shape+reply),
                   detail=_NOTIFY + scripts["detail"])
    for role, updated in workers.items():
        host = _replace(host, h.sha(scripts[role]).encode(), h.sha(updated).encode())
    return dict(workers, host=host)


@unittest.skipUnless(support.fixture.LIB, "requires the pinned library")
class Browser(unittest.TestCase):
    def test_edit_and_rejections(self):
        original = support.fixture.Offline
        original.setUpClass()
        phase = app.excavate.Phase(app.excavate.density.Phase(prior.SPEC), SPEC)
        proof = phase.observer_digest()

        async def exercise():
            async with t.probe.desktop._browser(raster_2d=True) as browser:
                async def drive(case):
                    scripts = _scripts(original, case)
                    return await asyncio.wait_for(
                        t.probe._drive(browser, scripts, h.fingerprint(scripts), original.roles,
                                       original.point, proof, ground=phase), 105)

                data = await drive("ok")
                self.assertEqual(data["edit"], dict(EDIT, meshSent=data["pool"]+1))
                self.assertEqual(data["density"], prior.GOOD)
                self.assertEqual(data["contact"], support.CONTACT)
                self.assertEqual(data["visible"], data["pool"])
                self.assertEqual(data["sent"], 2*data["pool"]+1)
                self.assertEqual(data["received"], data["pool"]+1)
                self.assertEqual((data["detailSent"], data["detailReceived"]), (2, 1))
                self.assertTrue(data["closed"] and data["ready"])
                self.assertFalse(browser.contexts)
                for case, code in (("fixed density", "DENSITY"), ("fixed mesh", "GEOMETRY"),
                                   ("missing detail", "MESSAGES"), ("missing mesh notice", "MESSAGES"),
                                   ("non-array edit", "RESULT")):
                    with self.subTest(case=case), self.assertRaisesRegex(ValueError, "^EDIT_"+code+"$"):
                        await drive(case)
                    self.assertFalse(browser.contexts)

        asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()
