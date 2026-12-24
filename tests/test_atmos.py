import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from core.actions import damage
from core.airnet import publish
from core.atmos import Atmos
from core.config import ATMOS
from core.gases import GASES, Mixture, R
from core.physics import box
from core.world import World

A = (0, 0, 0)
B = (1, 0, 0)
C = (2, 0, 0)


class Air(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.json"
        self.path.write_text('{"blocks":[]}')
        self.w = World(self.path)
        self.a = self.w.air
        self.a.config.update(bounds=[[0, 1], [0, 0], [0, 0]], stress=False)

    def pair(self):
        self.a.add(A, Mixture({"O2": 20}))
        self.a.add(B, Mixture({"N2": 20}))

    def balanced(self, a=None):
        a = a or self.a
        self.assertFalse(a.diagnostics()["warning"], a.diagnostics())
        for p in a.cells:
            m = a.cells[p]
            self.assertTrue(
                math.isfinite(m.temperature)
                and math.isfinite(m.pressure)
                and m.energy >= 0
                and all(n >= 0 for n in m.moles.values())
            )

    def test_gas(self):
        m = Mixture({"O2": 1, "N2": 3}, 300, 2)
        self.assertAlmostEqual(m.pressure, 600 * R)
        self.assertAlmostEqual(m.partial["O2"], 150 * R)
        self.assertAlmostEqual(m.temperature, 300)
        self.assertAlmostEqual(m.mass, 0.031998 + 3 * 0.028014)
        self.assertAlmostEqual(m.energy / m.capacity, 300)
        self.assertEqual(len(GASES), 8)

    def test_vacuum(self):
        for n in (0, 1e-40):
            m = Mixture({"He": n})
            self.assertTrue(math.isfinite(m.pressure))
            self.assertAlmostEqual(m.pressure, 0)
        self.assertEqual(Mixture().fractions, {})
        with self.assertRaises(ValueError):
            Mixture({"He": -1})

    def test_selective_transfer(self):
        self.a.add(A, Mixture({"O2": 2, "N2": 10}, 320))
        self.a.transfer(A, B, 1, "O2")
        self.assertEqual(self.a.cells[B].moles, {"O2": 1})
        self.assertAlmostEqual(self.a.cells[A].temperature, 320)
        self.balanced()

    def test_diffusion(self):
        self.pair()
        self.a.step()
        self.assertGreater(self.a.cells[A].moles["N2"], 0)
        self.assertAlmostEqual(self.a.pressure(A), self.a.pressure(B))
        self.balanced()

    def test_equalization(self):
        self.a.add(A, Mixture({"Ar": 100}))
        for _ in range(150):
            self.a.step()
        self.assertAlmostEqual(self.a.pressure(A), self.a.pressure(B), delta=0.001)
        self.balanced()

    def test_cross_chunk(self):
        self.a.config["bounds"] = [[-1, 0], [0, 0], [0, 0]]
        self.a.add(A, Mixture({"Ar": 100}))
        self.a.step()
        self.assertEqual(len(self.a.cells.chunks), 2)
        self.balanced()

    def test_seal_and_breach(self):
        self.a.config["bounds"][0][1] = 2
        self.w.edit(B, 2)
        self.a.add(A, Mixture({"Ar": 10}))
        self.a.step()
        self.assertEqual(len(self.a.cells), 1)
        damage(self.w, list(B), 350, False)
        self.a.step()
        self.assertGreater(self.a.pressure(B), 0)
        self.assertIn("breach", [e[1] for e in self.a.events])
        self.balanced()

    def test_porous(self):
        self.w.edit(B, 1)
        self.a.add(A, Mixture({"Ar": 10}))
        self.a.step()
        self.assertTrue(0 < self.a.cells[B].total < 0.1)
        self.balanced()

    def test_reject_solid(self):
        self.pair()
        self.assertFalse(self.w.edit(A, 2))
        self.assertNotIn(A, self.w.blocks)
        self.assertEqual(self.a.cells[A].total, 20)

    def test_volume(self):
        self.pair()
        p = self.a.pressure(A)
        self.a.set_volume(A, 0.5)
        self.assertAlmostEqual(self.a.pressure(A), 2 * p)
        with self.assertRaises(ValueError):
            self.a.set_volume(A, 0)

    def test_valve(self):
        self.a.set_face(A, B, 0)
        self.a.add(A, Mixture({"He": 1}))
        self.a.step()
        self.assertNotIn(B, self.a.cells)
        self.assertFalse(self.a.active)
        self.a.set_face(A, B, 1)
        self.a.step()
        self.assertIn(B, self.a.cells)

    def test_leak(self):
        self.a.config["boundary"] = "vacuum"
        self.a.add(A, Mixture({"Ar": 10}))
        for _ in range(50):
            self.a.step()
        self.assertGreater(self.a.ledger["out"][0], 9)
        self.assertLessEqual(len(self.a.cells), 2)
        self.balanced()

    def test_ambient(self):
        self.a.config["boundary"] = "ambient"
        for _ in range(60):
            self.a.step()
        self.assertAlmostEqual(self.a.pressure(A), 101325, delta=0.01)
        self.balanced()

    def test_body(self):
        self.pair()
        e = box([0.5] * 3, mass=2)
        self.w.entities[e["id"]] = e
        self.a.step()
        self.assertEqual(e["Velocity"], [0, 0, 0])
        self.a.take(B, 20)
        self.a.step()
        self.assertGreater(e["Velocity"][0], 0)

    def test_stress(self):
        self.a.config["stress"] = True
        self.w.edit(B, 3)
        self.a.add(A, Mixture.fill({"N2": 1}, 1e6))
        self.a.step()
        self.assertIn(B, self.w.damage)
        for _ in range(20):
            self.a.step()
        self.assertNotIn(B, self.w.blocks)
        self.assertGreater(self.a.pressure(B), 0)

    def test_thermal(self):
        self.w.edit(B, 2)
        self.a.add(A, Mixture({"He": 1}, 500))
        self.a.step()
        self.assertGreater(self.a.solids[B], 0)
        self.assertTrue(293.15 < self.a.cells[A].temperature < 500)
        self.balanced()

    def test_vacuum_heat(self):
        self.w.edit(B, 2)
        self.a.heat(B, 1e6)
        self.a.step()
        self.assertEqual(self.a.solids[B], 1e6)
        self.w.edit(A, 3)
        self.a.step()
        self.assertGreater(self.a.solids[A], 0)
        self.balanced()

    def test_devices(self):
        self.a.devices = [
            dict(p=A, kind="source", gas="He", rate=5),
            dict(kind="pump", p=A, to=B, rate=2),
            dict(kind="heater", p=B, rate=10),
        ]
        self.a.step()
        self.assertAlmostEqual(self.a.totals()[0], 1)
        self.balanced()

    def test_old_and_save(self):
        self.assertFalse(self.a.cells)
        self.pair()
        self.a.set_face(A, B, 0.5)
        self.a.step()
        self.w.save()
        b = World(self.path).air
        self.assertEqual(self.a.totals(), b.totals())
        self.assertEqual(b.faces, self.a.faces)
        self.balanced(b)

    def test_order_and_long(self):
        states = []
        for order in ((A, B, C), (C, B, A)):
            a = Atmos(self.w)
            a.config.update(bounds=[[0, 2], [0, 0], [0, 0]])
            for p in order:
                a.add(
                    p,
                    Mixture(
                        {"He": 1e6 if p == A else 1e-9, "CO2": 1},
                        1000 if p == A else 10,
                    ),
                )
            for _ in range(1500):
                a.step()
            self.balanced(a)
            for k, n in [("He", 1e6 + 2e-9), ("CO2", 3)]:
                self.assertAlmostEqual(
                    sum(m.moles[k] for m in a.cells.values()), n, delta=1e-6
                )
            states.append([a.pressure(p) for p in (A, B, C)])
        self.assertEqual(*states)

    def test_permissions(self):
        peer = Mock(id="a", position=None)
        self.w.join(peer)
        for n in (True, -1, float("nan"), 1e12):
            peer.air_edit = 0
            self.w.message(peer, dict(type="air", op="add", p=list(A), gas="O2", n=n))
            self.assertEqual(peer.enqueue.call_args.args[0]["type"], "error")
        self.w.editors = False
        peer.air_edit = 0
        self.w.message(peer, dict(type="air", op="add", p=list(A), gas="He", n=2))
        self.assertFalse(self.a.cells)

    def test_observation(self):
        peer = Mock(id="a", position=None)
        self.w.join(peer)
        self.w.message(peer, dict(type="air", op="watch", p=list(A)))
        publish(self.w, peer, 10)
        self.assertEqual(len(peer.enqueue.call_args.args[0]["rows"]), 2)
        peer.enqueue.reset_mock()
        publish(self.w, peer, 11)
        peer.enqueue.assert_not_called()

    def test_clock(self):
        self.pair()
        for _ in range(3):
            self.w.sim.step()
        self.assertEqual(self.a.steps, 0)
        self.w.sim.step()
        self.assertEqual(self.a.steps, 1)

    def test_gas_body_heat(self):
        e = box([0.5] * 3, mass=10)
        self.w.entities[e["id"]] = e
        self.a.add(A, Mixture({"He": 20}, 400))
        self.a.step()
        self.assertGreater(e["heat"], 0)
        self.balanced()
        self.w.save()
        self.balanced(World(self.path).air)

    def test_steps_budget(self):
        self.a.config["budget"] = 1
        self.a.add(A, Mixture({"O2": 1}))
        self.a.step()
        self.assertEqual(self.a.stats["links"], 1)
        self.assertGreater(self.a.pressure(B), 0)
        self.balanced()

    def test_thermal_equilibrium_limit(self):
        self.a.add(A, Mixture({"O2": 0.001}, 100))
        self.a.add(B, Mixture({"O2": 0.001}, 400))
        self.a.set_face(A, B, 0, 1)
        self.a.step(1000)
        for m in self.a.cells.values():
            self.assertAlmostEqual(m.temperature, 250)
        self.balanced()

    def test_lab_impulse_and_balance(self):
        w = World(self.path.with_name("lab.json"), demo=ATMOS)
        w.edit((0, 2, 4), 0, False)
        for _ in range(16):
            w.sim.step()
        self.assertGreater(w.air.pressure((0, 2, 3)), 0)
        self.assertTrue(
            any(e["Transform"]["position"][2] < 5.5 for e in w.entities.values())
        )
        self.balanced(w.air)

    def test_network_region(self):
        import threading
        from http.server import ThreadingHTTPServer

        from core.network import Handler
        from tests.test_foundation import Client

        self.w.paused = True
        self.a.wake(B)  # Keep the neighbor activity flag stable while testing deltas.
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        server.world = self.w
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.w.sim.thread.start()
        self.addCleanup(self.w.sim.stop)
        clients = [Client(self, server.server_address) for _ in range(2)]

        def receive(c):
            for _ in range(16):
                m = c.read()
                if m["type"] == "air":
                    return m
            self.fail("Нет данных наблюдения")

        for c in clients:
            self.assertNotIn("air", c.read())
            c.send(dict(type="air", op="watch", p=list(A)))
            self.assertEqual(receive(c)["info"]["moles"], {})
        clients[0].send(dict(type="air", op="add", gas="N2", p=list(A), n=20))
        for c in clients:
            m = receive(c)
            self.assertEqual(m["info"]["moles"], {"N2": 20})
            self.assertEqual(len(m["rows"]), 1)

    def test_pore_heat(self):
        self.w.edit(A, 1)
        self.a.add(A, Mixture({"N2": 2}, 400))
        self.a.step()
        self.assertGreater(self.a.solids[A], 0)
        self.balanced()

    def test_small_volume(self):
        self.a.set_volume(A, 0.00001)
        self.a.add(B, Mixture({"Ar": 100}))
        for _ in range(120):
            self.a.step()
        self.assertAlmostEqual(self.a.pressure(A), self.a.pressure(B), delta=10)
        self.balanced()
