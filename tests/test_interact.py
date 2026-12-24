import math
import unittest
from unittest.mock import Mock

from core.interact import use
from core.lab import DemoRoom, MEMBRANE, fixtures, new_demo
from core.physics import position


class InteractionTests(unittest.TestCase):
    def setUp(self):
        self.w = new_demo()
        self.peer = Mock(id="visitor", position=[0.5, 2.56, 10.45])
        self.w.join(self.peer)
        self.w.message(self.peer, dict(type="mode"))
        for _ in range(4):
            self.w.sim.step()
        self.eye = position(self.w.entities[self.peer.id]).copy()
        self.eye[1] += 0.65
        self.boxes = [e for e in self.w.entities.values() if "owner" not in e]

    def click(self, kind, key, center):
        d = [x - o for x, o in zip(center, self.eye)]
        ray = [x / math.hypot(*d) for x in d]
        self.peer.last_use = 0
        return use(self.w, self.peer, dict(kind=kind, key=key, ray=ray))

    def panel(self, kind):
        f = next(f for f in fixtures(self.w) if f["kind"] == kind)
        return self.click("device", f["index"], f["center"])

    def breach(self):
        return self.click("block", [0, 2, 4], [0.5, 2.5, 4.5])

    def test_finite_pump_starts_air_and_conserves_charge(self):
        a = self.w.air
        a.config["enabled"] = False
        tank = (-2, 1, 10)
        total = a.cells[tank].moles["He"]
        self.assertTrue(self.panel("pump"))
        self.assertTrue(a.config["enabled"])
        a.step(0.2)
        self.assertAlmostEqual(a.cells[tank].total, total - 1.6)
        self.assertGreater(a.cells[-2, 2, 6].moles["He"], 0)
        self.assertFalse(a.diagnostics()["warning"])
        for _ in range(40):
            a.run_devices(0.2)
        self.assertNotIn(tank, a.cells)
        self.assertFalse(next(d for d in a.devices if d["kind"] == "pump")["on"])
        self.assertFalse(a.diagnostics()["warning"])

    def test_reach_occlusion_and_invalid_rays(self):
        w = self.w
        for ray in ([0, 0, 0], [0, 0, -2], [True, 0, 0], [0, 0, float("nan")]):
            self.assertFalse(
                use(w, self.peer, dict(kind="block", key=[0, 2, 4], ray=ray))
            )
        self.assertFalse(self.click("device", 1, [0.5, 2.5, 4.5]))
        position(w.entities[self.peer.id])[2] = 11.9
        self.assertFalse(self.breach())
        position(w.entities[self.peer.id])[2] = self.eye[2]
        p = (0, 2, 8)
        w.air.take(p, w.air.cells[p].total)
        self.assertTrue(w.edit(p, 1))
        self.assertFalse(self.breach())
        self.assertTrue(MEMBRANE.issubset(w.blocks))

    def test_guest_can_read_but_cannot_modify(self):
        self.w.editors = False
        self.assertTrue(self.panel("pressure"))
        self.assertIn("кПа", self.peer.enqueue.call_args.args[0]["message"])
        self.assertFalse(self.panel("heater"))
        self.assertFalse(self.breach())

    def test_player_can_push_box(self):
        e = min(self.boxes, key=lambda e: abs(position(e)[0] - 0.5))
        self.assertTrue(self.click("body", e["id"], position(e)))
        self.assertLess(e["Velocity"][2], 0)

    def test_breach_revisions_and_entrainment(self):
        w = self.w
        observer = Mock(id="other", position=None)
        w.join(observer)
        r = w.revision
        self.assertTrue(self.breach())
        for peer in [self.peer, observer]:
            edits = [
                call.args[0]
                for call in peer.enqueue.call_args_list
                if call.args[0]["type"] == "edit"
            ]
            self.assertEqual([m["revision"] for m in edits], list(range(r + 1, r + 10)))
            self.assertEqual({tuple(m["p"]) for m in edits}, MEMBRANE)
        for _ in range(40):
            w.sim.step()
        self.assertGreater(w.air.pressure((0, 2, 3)), 0)
        self.assertTrue(all(position(e)[2] < 3 for e in self.boxes))
        self.assertFalse(w.air.diagnostics()["warning"])

    def test_no_wind_no_scripted_movement(self):
        self.w.air.config["forces"] = False
        self.assertTrue(self.breach())
        for _ in range(40):
            self.w.sim.step()
        self.assertGreater(self.w.air.pressure((0, 2, 3)), 0)
        for e in self.boxes:
            self.assertAlmostEqual(position(e)[2], 5.5)

    def test_latest_watch_wins(self):
        w = self.w
        for p in [[0, 2, 5], [0, 2, 3]]:
            w.message(self.peer, dict(type="air", op="watch", p=p))
        w.sim.publish(1)
        air = [
            c.args[0]
            for c in self.peer.enqueue.call_args_list
            if c.args[0]["type"] == "air"
        ]
        self.assertEqual([m["p"] for m in air], [(0, 2, 3)])
        self.assertEqual(air[0]["info"]["moles"], {})

    def test_shared_demo_resets_on_last_disconnect(self):
        room = DemoRoom()
        self.addCleanup(room.stop)
        w = room.enter()
        self.assertIsNone(w.path)
        self.assertIs(room.enter(), w)
        with w.lock:
            w.edit((0, 2, 4), 0)
        room.leave()
        self.assertIs(room.world, w)
        room.leave()
        self.assertFalse(w.sim.thread.is_alive())
        self.assertTrue(MEMBRANE.issubset(room.enter().blocks))
