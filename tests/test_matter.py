import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock

from core.actions import damage
from core.config import LAB
from core.network import Handler
from core.physics import box, position, push
from core.world import World
from tests.test_foundation import Client


class Matter(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "world.json"
        self.path.write_text('{"blocks":[]}')
        self.w = World(self.path)
        self.w.set_gravity([0, 0, 0])

    def add(self, p=(0.5, 3, 0.5), **kw):
        e = box(p, mass=2, **kw)
        self.w.entities[e["id"]] = e
        return e

    def step(self, n=1):
        for _ in range(n):
            self.w.sim.step()

    def test_clock(self):
        d = []
        self.w.sim.systems.append(lambda w, dt: d.append(dt))
        self.w.sim.advance(0.02)
        self.w.sim.advance(0.08)
        self.w.sim.advance(2)
        self.assertEqual(d, [0.05] * 6)
        self.w.paused = True
        self.w.sim.advance(0.1)
        self.assertEqual(self.w.tick, 6)
        self.w.sim.thread.start()
        self.w.sim.stop()
        self.assertFalse(self.w.sim.thread.is_alive())

    def test_free_motion_and_force(self):
        e = self.add()
        e["RigidBody"]["drag"] = 0
        push(e, [4, 0, 0], True)
        push(e, [0, 4, 0])
        self.step(20)
        self.assertAlmostEqual(position(e)[0], 2.5)
        self.assertAlmostEqual(e["Velocity"][1], 0.1)
        self.w.set_gravity([0, 0, -3])
        self.step()
        self.assertLess(e["Velocity"][2], 0)

    def test_all_axes_fast(self):
        self.w.blocks[0, 0, 0] = 2
        for i in range(3):
            for sign in (-1, 1):
                self.w.entities.clear()
                e = self.add((0.5, 0.5, 0.5))
                position(e)[i] += 1.5 * sign
                e["Velocity"][i] = -30 * sign
                self.step(2)
                self.assertGreaterEqual((position(e)[i] - 0.5) * sign, 0.8999)
                self.assertGreater(self.w.stats["checks"], 0)

    def test_rest_and_support(self):
        self.w.blocks[0, 0, 0] = 1
        self.w.set_gravity([0, -9.81, 0])
        e = self.add()
        self.step(150)
        self.assertAlmostEqual(position(e)[1], 1.4)
        self.assertTrue(e["RigidBody"]["sleeping"])
        push(e, [0, 1, 0])
        self.assertFalse(e["RigidBody"]["sleeping"])
        self.step(20)
        self.w.edit((0, 0, 0), 0)
        self.step()
        self.assertLess(position(e)[1], 1.4)

    def test_pairs(self):
        for kind in ("dynamic", "kinematic", "static"):
            self.w.entities.clear()
            a = self.add()
            b = self.add((1.4, 3, 0.5), kind=kind)
            a["Velocity"][0] = 6
            self.step()
            self.assertLess(a["Velocity"][0], 4)
            self.assertGreaterEqual(position(b)[0] - position(a)[0], 0.799999)
            if kind == "dynamic":
                self.assertGreater(b["Velocity"][0], 0)

    def test_damage_save(self):
        self.w.blocks[0, 0, 0] = 1
        e = self.add()
        self.add(permanent=False)
        e["Velocity"][0] = 2
        damage(self.w, [0, 0, 0], 10)
        damage(self.w, e["id"], 10)
        self.w.save()
        w = World(self.path)
        self.assertEqual(w.entities, {e["id"]: e})
        self.assertEqual(w.gravity, [0, 0, 0])
        self.assertEqual(w.damage[(0, 0, 0)], 30)
        damage(w, [0, 0, 0], 30)
        self.assertNotIn((0, 0, 0), w.blocks)
        self.assertFalse(w.damage)
        damage(w, e["id"], 190)
        self.assertNotIn(e["id"], w.entities)

    def test_commands(self):
        peer = Mock(id="a", position=None)
        self.w.join(peer)
        for cmd in [
            dict(type="gravity", p=[0, float("nan"), 0]),
            dict(type="spawn", p=[1, True, 2]),
            dict(type="input", p=[10, 0]),
            dict(type="remove", target=[]),
        ]:
            self.w.message(peer, cmd)
            self.assertEqual(peer.enqueue.call_args.args[0]["type"], "error")
        self.w.editors = False
        self.w.message(peer, dict(type="pause"))
        self.assertFalse(self.w.paused)
        self.w.editors = True
        peer.tokens = 0
        self.w.message(peer, dict(type="pause"))
        self.assertFalse(self.w.paused)

    def test_character(self):
        peer = Mock(id="a", position=[0.5, 1, 0.5])
        self.w.join(peer)
        self.w.blocks[0, 0, 0] = 1
        self.w.set_gravity([0, -9.81, 0])
        self.w.message(peer, dict(type="mode"))
        e = self.w.entities["a"]
        self.assertGreaterEqual(position(e)[1], 1.9)
        self.step(30)
        self.w.message(peer, dict(type="input", p=[1, 0], run=True, jump=True))
        self.step()
        self.assertGreater(e["Velocity"][1], 0)
        self.assertTrue(0 < e["Velocity"][0] <= 7)

    def test_two_clients_motion(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        server.world = self.w
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        a = Client(self, server.server_address)
        a.read()
        a.read()
        e = self.add()
        e["Velocity"][0] = 1
        self.step()
        b = Client(self, server.server_address)
        self.assertEqual(b.read()["entities"], [e])
        self.assertEqual(a.read()["tick"], 1)
        a.read()
        b.read()
        self.step()
        self.w.sim.publish(1)
        m = a.read()
        self.assertEqual(m, b.read())
        self.assertEqual(m["changed"][e["id"]], e)
        self.w.remove(e["id"])
        self.w.sim.publish(2)
        for c in [a, b]:
            self.assertEqual(c.read()["removed"], [e["id"]])

    def test_lab(self):
        w = World(self.path.with_name("lab.json"), demo=LAB)
        self.assertGreater(len(w.entities), 5)

    def test_wake_by_moving_kinematic(self):
        e = self.add()
        self.step(15)
        self.assertTrue(e["RigidBody"]["sleeping"])
        k = self.add((-0.4, 3, 0.5), kind="kinematic")
        k["Velocity"][0] = 3
        self.step()
        self.assertFalse(e["RigidBody"]["sleeping"])
        self.assertGreater(e["Velocity"][0], 0)

    def test_damage_events_and_debris(self):
        p = Mock(id="editor", position=None)
        self.w.join(p)
        self.w.blocks[1, 1, 1] = 1
        damage(self.w, [1, 1, 1], 50)
        self.assertEqual(
            [c.args[0]["type"] for c in p.enqueue.call_args_list[-3:]],
            ["edit", "damage", "destroy"],
        )
        self.assertEqual(len(self.w.entities), 1)
        self.step(160)
        self.assertFalse(self.w.entities)

    def test_pause_and_single_step(self):
        p = Mock(id="editor", position=None)
        self.w.join(p)
        self.w.message(p, dict(type="pause"))
        self.w.sim.advance(1)
        self.w.message(p, dict(type="step"))
        self.assertEqual(self.w.tick, 1)
        self.assertTrue(self.w.paused)

    def test_no_repeated_body(self):
        p = Mock(id="editor", position=None)
        self.add(kind="static")
        self.w.join(p)
        p.enqueue.reset_mock()
        self.w.sim.publish(0.1)
        p.enqueue.assert_not_called()
