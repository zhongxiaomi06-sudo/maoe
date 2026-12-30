"""Only an invented page is projected here. It has no real application imports."""

import asyncio
import hashlib
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_room_actions as actions  # noqa: E402
import helmet_room_usage_fixture as source  # noqa: E402
import helmet_room_view_test as fixture  # noqa: E402

scene = """export function world(){
    return {scope,pick,walk,approach,resize,removeKey,openDoor,enter,
            position,room,height,left,highlight,restore,teardown}
}"""
glow = """const flash = (key:Key) => {
   const world = A.current
   if (!world) return
   world.highlight(key)
   setTimeout(() => { try { A.current?.restore(key) } catch {} }, 180)
}"""
body = """const onItem = (key: Key) => {
    const world = A.current
    if (!world || locked) return
    const goal = world.approach(key)
    setLocked(true)
    flash(key)
    world.walk(goal.x, goal.z)
    const decide = () => {
      setLocked(false)
      if (key === 'ruby') {
        if (food) { fail('Repeat'); return }
        world.resize('tall')
        change('tall')
        eat(true)
        next('jade')
        win('Taller')
        return
      }
      if (key === 'jade') {
        if (taken) { fail('Already'); return }
        if (size !== 'tall') { fail('Short'); return }
        world.removeKey()
        take(true)
        next('sky')
        win('Right', 1500)
        return
      }
      if (key === 'sky') {
        if (used) { fail('Empty'); return }
        if (!taken) { fail('Nothing'); return }
        world.resize('tiny')
        change('tiny')
        drink(true)
        next('gate')
        win('Tiny')
        return
      }
      if (key === 'gate') {
        if (!taken) { fail('No key'); return }
        if (size !== 'tiny') { fail('Too tall'); return }
        world.openDoor()
        setTimeout(() => {
          world.enter()
          enter('outside')
          next('person')
          tip('Go', 1400)
        }, 620)
        return
      }
      if (key === 'person') {
        if (place !== 'outside') { fail('Wait'); return }
        phase('end')
        return
      }
    }
    decide()
}"""
head = """import {unavailable} from 'omitted'
throw Error('must not load')
function Demo(){
 const [food,eat] = setup(), [taken,take] = setup(), [used,drink] = setup()
 const [size,change] = setup(), [place,enter] = setup(), [locked,setLocked] = setup()
"""


def example(handler=body, helper=glow, prefix=head):
    page = prefix + helper + "\n" + handler + "\nreturn <div/>}"
    return dict(page=page, pageHash=hashlib.sha256(page.encode()).hexdigest(),
                actionHash=hashlib.sha256(handler.encode()).hexdigest(),
                others=["gate", "person"], scales=["regular", "tall", "tiny"],
                rooms=["inside", "outside"])


def link(req, model=scene):
    return actions.project(model, source.route._IDS.copy(), req)


class Usage(unittest.TestCase):
    def test_static(self):
        script, proof = link(example())
        self.assertNotIn(b'must not load', script)
        self.assertNotIn(b'omitted', script)
        self.assertIn(b'world.resize', script)
        self.assertEqual(proof["counts"]["returns"], 15)
        self.assertFalse(proof["executed"])
        with self.assertRaisesRegex(ValueError, "ROOM_ACTION_PROOF"):
            actions.script(scene, source.route._IDS, example(), '3'*64)

    def test_invalid(self):
        for data in [
            dict(example(), pageHash="a"*64), dict(example(), actionHash="a"*64),
            dict(example(), others=["ruby", "person"]),
            dict(example(), scales=["normal", "tiny", "tall"]),
            example(body.replace('goal.x, goal.z', 'goal.z, goal.x')),
            example(body.replace('!taken', 'taken')),
            example(body.replace('620', '619')),
            example(body.replace('world.enter()', 'world.removeKey()')),
            example(body.replace('flash(key)', 'other(key)')),
            example(body.replace('decide()', 'decide(); world.enter()')),
            example(helper=glow.replace('180', '160')),
            example(helper=glow.replace('catch {}', 'catch { notify() }')),
            example(helper=glow.replace('catch {}', 'catch (err) {}')),
            example(helper=glow.replace('catch {}', 'finally {}')),
            example(helper=glow.replace('try { ', '').replace(' } catch {}', '')),
            example(prefix=head.replace('[food,eat]', '[eat,food]')),
        ]:
            with self.assertRaisesRegex(ValueError, "ROOM_ACTION_"):
                link(data)

    def test_real_clicks(self):
        linkjs, _ = link(example())
        with patch.object(actions.view, "VIEWS", fixture._SIZES):
            entries, paths, base = fixture.inputs(source.module())
            original = actions.badges.program(actions.mouse.program(base))
            driver = actions.program(original, linkjs)
            observed = asyncio.run(actions.run(entries, paths, driver, source.route._IDS,
                                               source.route._POINTS))
        for (sample, pictures), size in zip(observed, fixture._SIZES, strict=True):
            with self.subTest(size=size):
                self.assertIsInstance(sample, dict, sample)
                self.assertEqual(dict(trusted=5, picks=5, approaches=5, moves=5, restores=5,
                                      rejected=2, resizes=2, removed=1, arrivals=5), sample["input"])
                self.assertEqual(len(pictures), 6)
                self.assertGreaterEqual(len({actions.view.frame(p, size) for p in pictures}), 4)
