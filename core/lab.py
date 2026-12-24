"""Atmos Lab scene data. Control heads can be remote from the simulated ports."""

from threading import Lock

from .config import ATMOS
from .gases import Mixture

MEMBRANE = {(x, y, 4) for x in range(-1, 2) for y in range(1, 4)}
# Front panel center, dimensions. A positive z faces the starting camera.
PANELS = {
    ("pump", (-2, 1, 10)): ((-1.92, 2.48, 5.29), (1.32, 1.32, 0.56)),
    ("pump", (2, 1, 10)): ((2.92, 2.48, 5.29), (1.32, 1.32, 0.56)),
    ("tank", (-2, 1, 10)): ((-1.92, 1.41, 5.3), (1.05, 0.78, 0.58)),
    ("tank", (2, 1, 10)): ((2.92, 1.41, 5.3), (1.05, 0.78, 0.58)),
    ("pressure", (0, 2, 5)): ((-0.64, 4.5, 5.18), (0.88, 0.88, 0.32)),
    ("analyzer", (0, 2, 3)): ((0.5, 4.5, 5.18), (0.88, 0.88, 0.32)),
    ("temperature", (-6, 2, 6)): ((1.64, 4.5, 5.18), (0.88, 0.88, 0.32)),
    ("heater", (-6, 2, 6)): ((-1.92, 3.69, 5.18), (0.94, 0.94, 0.32)),
    ("cooler", (6, 2, 6)): ((2.92, 3.69, 5.18), (0.94, 0.94, 0.32)),
}


def fixtures(w):
    result = []
    for i, d in enumerate(w.air.devices):
        p = tuple(d["p"])
        mount = PANELS.get((d["kind"], p)) if w.atmos_lab else None
        if mount is None:
            mount = (tuple(x + 0.5 for x in p), (0.68,) * 3)
        center, dims = mount
        result.append(
            dict(
                index=i,
                kind=d["kind"],
                center=center,
                size=dims,
                on=d.get("on", True),
                p=p,
            )
        )
    return result


def instruments(w):
    result = dict(fixtures=fixtures(w))
    if w.atmos_lab:
        result.update(
            pressures=[round(w.air.pressure((0, 2, z)) / 1000, 2) for z in (5, 3)],
            tanks=[
                round(w.air.cells[x, 1, 10].total, 2)
                if (x, 1, 10) in w.air.cells
                else 0
                for x in (-2, 2)
            ],
        )
    return result


def new_demo():
    from .world import World

    w = World(None, demo=ATMOS)
    # Finite tracer charges in the two isolated tanks; no scripted motion.
    a = w.air
    for d in a.devices:
        if d["kind"] != "pump":
            continue
        p = tuple(d["p"])
        x = p[0]
        a.take(p, a.cells[p].total, external=False)
        charge = Mixture.fill({"He" if x < 0 else "Ar": 1}, 500000, volume=a.volume(p))
        a.add(p, charge, external=False)
        d.update(to=[x, 2, 6], rate=8, stopEmpty=True)
    a.initial = a.totals()
    # Spread lightweight samples across the full width of the opening.
    for e in w.entities.values():
        p = e["Transform"]["position"]
        if p[0] != 0.5:
            p[0] = -0.54 if p[0] < 0 else 1.54
            e["RigidBody"].update(mass=7, inverse=1 / 7)
    return w


class DemoRoom:
    """One ephemeral room per server, discarded when the last visitor leaves."""

    def __init__(self):
        self.lock = Lock()
        self.world = None
        self.users = 0
        self.closed = False

    def enter(self):
        with self.lock:
            if self.closed:
                return None
            if self.world is None:
                self.world = new_demo()
                self.world.sim.thread.start()
            self.users += 1
            return self.world

    def leave(self):
        with self.lock:
            self.users -= 1
            if not self.users and self.world:
                self.world.sim.stop()
                self.world = None

    def stop(self):
        with self.lock:
            self.closed = True
            if self.world:
                self.world.sim.stop()
            self.world = None
