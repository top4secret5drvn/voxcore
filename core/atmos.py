"""Sparse, conservative six-face transport. External boundaries never allocate cells."""

from collections import defaultdict, deque
from itertools import islice, product
from math import floor, hypot, prod
from time import monotonic

from .gases import ROOM, Mixture
from .materials import MATERIALS
from .physics import position, push, size
from .space import Space, split

DIRS = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))


def adjacent(p, d):
    return (p[0] + d[0], p[1] + d[1], p[2] + d[2])


def edge(p, q):
    return (p, q) if p < q else (q, p)


class Atmos:
    def __init__(self, w, data=None):
        self.w = w
        self.cells = Space()
        self.active = {}
        self.chunks = defaultdict(int)
        self.flow = {}
        self.events = deque(maxlen=64)
        self.unstable = set()
        self.elapsed = 0
        self.steps = 0
        self.start = monotonic()
        self.stats = dict(hz=0, links=0, ms=0)
        self.config = dict(
            hz=5,
            enabled=True,
            forces=True,
            stress=True,
            side=1.0,
            budget=512,
            bounds=w.limits,
            boundary="closed",
            outside=dict(
                fractions={"N2": 0.79, "O2": 0.21}, pressure=101325, temperature=ROOM
            ),
        )
        data = data or {}
        self.config.update(data.get("config", {}))
        if not 1 <= self.config["budget"] <= 100000 or self.config["boundary"] not in (
            "closed",
            "ambient",
            "vacuum",
        ):
            raise ValueError("Некорректные параметры Atmos")
        Mixture.fill(**self.config["outside"])
        if not 1 <= self.config["hz"] <= 5 or not 0.01 <= self.config["side"] <= 100:
            raise ValueError("Atmos: неверный шаг или масштаб")
        limits = self.config["bounds"]
        if len(limits) != 3 or any(
            not lo <= x <= y <= hi for (lo, hi), (x, y) in zip(w.limits, limits)
        ):
            raise ValueError("Границы Atmos выходят за пределы мира")
        self.devices = data.get("devices", [])
        self.volumes = {tuple(p): v for p, v in data.get("volumes", [])}
        self.faces = {
            edge(tuple(a), tuple(b)): tuple(v) for a, b, v in data.get("faces", [])
        }
        self.solids = {tuple(p): v for p, v in data.get("solids", [])}
        self.ledger = data.get(
            "ledger", {"in": [0.0, 0.0, 0.0], "out": [0.0, 0.0, 0.0]}
        )
        for p, n, u in data.get("cells", []):
            p = tuple(p)
            if not self.inside(p):
                raise ValueError("Газ вне области Atmos")
            self.cells[p] = Mixture(n, volume=self.volume(p), energy=u)
        for p in sorted(self.cells):
            self.wake(p)
        for p in self.solids:
            self.wake(p)
        self.initial = data.get("initial", self.totals())
        self.exchange = data.get("exchange", {"in": {}, "out": {}})
        self.boundary_iter = None
        self.last_manual = 0
        self.last_rate = monotonic()
        self.cached_at = 0
        self.cached = None

    def dump(self):
        return dict(
            exchange=self.exchange,
            config=self.config,
            devices=self.devices,
            ledger=self.ledger,
            initial=self.initial,
            volumes=list(self.volumes.items()),
            faces=[(p, q, v) for (p, q), v in self.faces.items()],
            solids=list(self.solids.items()),
            cells=[(p, m.moles, m.energy) for p, m in self.cells.items()],
        )

    def observe(self, p):
        # Read-only snapshot for future devices, including true vacuum.
        m = self.cells.get(p)
        return dict(
            volume=self.volume(p),
            moles=m.moles.copy() if m else {},
            temperature=m.temperature if m else None,
            pressure=m.pressure if m else 0,
            energy=m.energy if m else 0,
            flow=tuple(self.flow.get(p, (0, 0, 0))),
        )

    def inside(self, p):
        return all(a <= x <= b for x, (a, b) in zip(p, self.config["bounds"]))

    def volume(self, p):
        m = self.w.blocks.get(p)
        return (
            self.config["side"] ** 3 * MATERIALS[m]["free_volume"]
            if m
            else self.volumes.get(p, self.config["side"] ** 3)
        )

    def set_volume(self, p, v):
        if (
            not self.inside(p)
            or p in self.w.blocks
            or not (v == 0 or 1e-6 <= v <= 1e6)
            or (not v and p in self.cells)
        ):
            raise ValueError(p)
        self.volumes[p] = v
        if p in self.cells:
            self.cells[p].volume = v
        self.changed(p)

    def set_face(self, p, q, permeability, thermal=1):
        if sum(abs(a - b) for a, b in zip(p, q)) != 1 or not (
            0 <= permeability <= 1 and 0 <= thermal <= 1
        ):
            raise ValueError(p)
        self.faces[edge(p, q)] = (permeability, thermal)
        self.changed(p)
        self.changed(q)

    def permeability(self, p):
        m = self.w.blocks.get(p)
        if not m:
            return float(self.volume(p) > 0)
        mat = MATERIALS[m]
        return 0 if mat["airtight"] else min(1, mat["gas_permeability"] / 1e-14)

    def wake(self, p):
        if self.inside(p) and p not in self.active:
            self.active[p] = None
            self.chunks[split(p)[0]] += 1

    def changed(self, p):
        self.wake(p)
        for d in DIRS:
            self.wake(adjacent(p, d))
        self.w.dirty = True

    def geometry(self, p, old):
        if not self.inside(p):
            return
        if (
            old
            and not self.w.blocks.get(p)
            and any(adjacent(p, d) in self.cells for d in DIRS)
        ):
            self.event("breach", p)
        if p in self.cells:
            self.cells[p].volume = self.volume(p)
        if self.cells or self.solids or self.config["boundary"] == "ambient":
            self.changed(p)

    def event(self, name, p, value=0):
        self.events.append((self.w.tick, name, p, value))

    def account(self, sign, n=0, mass=0, u=0, packet=None):
        if packet:
            n, mass, u = packet.total, packet.mass, packet.energy
            gases = self.exchange["in" if sign > 0 else "out"]
            for k, v in packet.moles.items():
                gases[k] = gases.get(k, 0) + v
        row = self.ledger["in" if sign > 0 else "out"]
        for i, v in enumerate((n, mass, u)):
            row[i] += v

    def add(self, p, packet, external=True):
        v = self.volume(p)
        if not self.inside(p) or v <= 0:
            raise ValueError(p)
        if not packet.total:
            return
        if p not in self.cells:
            self.cells[p] = Mixture(volume=v)
        if external:
            self.account(1, packet=packet)
        self.cells[p].add(packet)
        self.changed(p)

    def take(self, p, n, gas=None, external=True):
        if p not in self.cells:
            return Mixture()
        m = self.cells[p]
        packet = m.take(n, gas)
        if external:
            self.account(-1, packet=packet)
        if not m.total:
            del self.cells[p]
        self.changed(p)
        return packet

    def transfer(self, p, q, n, gas=None):
        if not self.inside(q) or not self.volume(q):
            raise ValueError(q)
        self.add(q, self.take(p, n, gas, False), False)

    def heat(self, p, j):
        if p in self.cells:
            m = self.cells[p]
            j = max(-m.energy, min(j, 1e7 * m.capacity - m.energy))
            m.energy += j
        elif p in self.w.blocks:
            c = self.solid_capacity(p)
            j = max(-ROOM * c - self.solids.get(p, 0), j)
            self.solids[p] = self.solids.get(p, 0) + j
        else:
            return
        self.account(j, u=abs(j))
        self.changed(p)

    def solid_capacity(self, p):
        mat = MATERIALS[self.w.blocks[p]]
        return mat["specific_heat"] * mat["density"] * self.config["side"] ** 3

    def totals(self):
        n = m = u = 0.0
        for chunk in self.cells.chunks.values():
            for gas in chunk.values():
                n += gas.total
                m += gas.mass
                u += gas.energy
        return [
            n,
            m,
            u
            + sum(self.solids.values())
            + sum(e.get("heat", 0) for e in self.w.entities.values()),
        ]

    def summary(self, now):
        if self.cached is None or now - self.cached_at >= (
            3 if len(self.cells) > 10000 else 0.5
        ):
            self.cached = self.diagnostics()
            self.cached_at = now
        result = dict(self.cached)
        result["enabled"] = self.config["enabled"]
        if now - self.last_rate > 1.5:
            result["hz"] = 0
        return result

    def diagnostics(self):
        total = self.totals()
        error = [
            x - y - a + b
            for x, y, a, b in zip(
                total, self.initial, self.ledger["in"], self.ledger["out"]
            )
        ]
        return dict(
            self.stats,
            cells=len(self.cells),
            chunks=len(self.chunks),
            total=total,
            error=error,
            added=self.ledger["in"][:],
            lost=self.ledger["out"][:],
            enabled=self.config["enabled"],
            memory=round(
                (
                    640 * len(self.cells)
                    + 144 * len(self.active)
                    + 144 * len(self.solids)
                )
                / 1048576,
                3,
            ),
            warning=any(
                not abs(x) <= 1e-7 * max(1, abs(t), abs(a))
                for x, t, a in zip(error, total, self.ledger["in"])
            ),
        )

    def boundary_cells(self):
        limits = self.config["bounds"]
        for i in range(3):
            for x in limits[i]:
                yield from product(
                    *[
                        range(a, b + 1) if j != i else [x]
                        for j, (a, b) in enumerate(limits)
                    ]
                )

    def advance(self, dt):
        if not self.config["enabled"]:
            return
        self.elapsed += dt
        period = 1 / self.config["hz"]
        if self.elapsed + 1e-10 >= period:
            self.elapsed -= period
            self.step(period)

    def step(self, dt=0.2):
        start = monotonic()
        self.last_rate = start
        cfg = self.config
        if cfg["boundary"] == "ambient":
            if self.boundary_iter is None:
                self.boundary_iter = self.boundary_cells()
            for p in islice(self.boundary_iter, 64):
                self.wake(p)
        self.run_devices(dt)
        batch = sorted(islice(self.active, cfg["budget"]))
        for p in batch:
            del self.active[p]
            c = split(p)[0]
            self.chunks[c] -= 1
            if not self.chunks[c]:
                del self.chunks[c]
        selected = set(batch)
        links = []
        for p in batch:
            for d in DIRS:
                q = adjacent(p, d)
                if q in selected and q < p:
                    continue
                if self.inside(q) or cfg["boundary"] != "closed":
                    links.append((p, q))
        self.transport(links, dt)
        # Cells without a transfer can have reached equilibrium in one pass.
        for p in selected.intersection(self.unstable):
            if p not in self.flow:
                self.unstable.discard(p)
                self.event("stable", p)
        self.thermal(links, dt)
        if cfg["stress"]:
            walls = set(batch)
            for p in self.flow:
                for d in DIRS:
                    q = adjacent(p, d)
                    if q in self.w.blocks and self.inside(q):
                        walls.add(q)
            self.stress(sorted(walls), dt)
        if cfg["forces"]:
            self.forces(dt)
        self.stats.update(ms=round((monotonic() - start) * 1000, 3), links=len(links))
        self.steps += 1
        if start - self.start >= 1:
            self.stats["hz"] = round(self.steps / (start - self.start), 2)
            self.start = start
            self.steps = 0

    def transport(self, links, dt):
        cfg = self.config
        outside = (
            Mixture.fill(**cfg["outside"], volume=cfg["side"] ** 3)
            if cfg["boundary"] == "ambient"
            else None
        )
        cache = {}

        def state(p):
            if p not in cache:
                inside = self.inside(p)
                m = self.cells.get(p) if inside else outside
                cache[p] = (
                    m,
                    m.pressure if m else 0,
                    m.total if m else 0,
                    self.permeability(p) if inside else 1,
                    inside,
                )
            return cache[p]

        self.flow = {}
        outbound = defaultdict(float)
        incoming = defaultdict(Mixture)
        area = cfg["side"] ** 2
        for p, q in links:
            a, pa, na, ka, ina = state(p)
            b, pb, nb, kb, inb = state(q)
            conduct = min(ka, kb) * self.faces.get(edge(p, q), (1, 1))[0] * area * dt
            if not conduct or not (na or nb):
                continue
            if pb > pa:
                a, b, pa, pb, na, nb, ina, inb, p, q = (
                    b,
                    a,
                    pb,
                    pa,
                    nb,
                    na,
                    inb,
                    ina,
                    q,
                    p,
                )
            diff = pa - pb
            if diff > 20000:
                self.event("gradient", p, diff)
            # Limit the receiver's pressure jump for unequal pore volumes.
            receiver = b.volume if b else self.volume(q) if inb else cfg["side"] ** 3
            adv = (
                min(0.10, conduct * 0.42)
                * min(1, receiver / a.volume)
                * na
                * (diff / pa)
                if diff > 1e-6
                else 0
            )
            mix = 0
            if (
                nb
                and na
                and (
                    abs(a.temperature - b.temperature) > 1e-6
                    or any(
                        abs(a.moles.get(k, 0) / na - b.moles.get(k, 0) / nb) > 1e-9
                        for k in a.moles.keys() | b.moles.keys()
                    )
                )
            ):
                mix = min(0.025, conduct * 0.08) * min(na, nb)
            if not adv and not mix:
                continue
            for src, dst, m, n, amount, local, remote in (
                (p, q, a, na, adv + mix, ina, inb),
                (q, p, b, nb, mix, inb, ina),
            ):
                if not amount:
                    continue
                f = amount / n
                packet = Mixture(
                    {k: v * f for k, v in m.moles.items()}, energy=m.energy * f
                )
                if local:
                    outbound[src] += f
                else:
                    self.account(1, packet=packet)
                if remote:
                    incoming[dst].add(packet)
                else:
                    self.account(-1, packet=packet)
            for r in (p, q):
                if self.inside(r):
                    v = self.flow.setdefault(r, [0.0, 0.0, 0.0])
                    for i in range(3):
                        v[i] += (q[i] - p[i]) * adv / dt
        # At most six faces, each exports <= 1/8 of the initial inventory.
        for p in sorted(outbound.keys() | incoming.keys()):
            m, old, _, _, _ = cache[p]
            if not m:
                m = Mixture(volume=self.volume(p))
                self.cells[p] = m
            keep = 1 - outbound[p]
            for k in m.moles:
                m.moles[k] *= keep
            m.energy *= keep
            if p in incoming:
                m.add(incoming[p])
            self.wake(p)
            self.w.dirty = True
            change = m.pressure - old
            if abs(change) > 1:
                self.event("pressure", p, change)
                self.unstable.add(p)
                if change < -max(1000, 0.15 * old):
                    self.event("rapid", p, change)
            elif p in self.unstable:
                self.unstable.remove(p)
                self.event("stable", p)

    def thermal(self, links, dt):
        # Each node gives at most one share per incident link.
        nodes = {}
        transfers = []
        count = defaultdict(int)

        def solid(p):
            c = self.solid_capacity(p)
            return (
                ROOM + self.solids.get(p, 0) / c,
                c,
                MATERIALS[self.w.blocks[p]]["thermal_conductivity"],
            )

        def node(p):
            if p in nodes:
                return nodes[p]
            m = self.cells.get(p)
            if m:
                val = (m.temperature, m.capacity, 0.026)
            elif p in self.w.blocks:
                val = solid(p)
            else:
                val = None
            nodes[p] = val
            return val

        def link(p, q, k):
            left, right = node(p), node(q)
            if not left or not right or abs(left[0] - right[0]) < 1e-7:
                return
            g = 2 * left[2] * right[2] / (left[2] + right[2]) * k
            if g:
                transfers.append((p, q, g))
                count[p] += 1
                count[q] += 1

        for p, q in links:
            if self.inside(q):
                link(p, q, self.config["side"] * self.faces.get(edge(p, q), (1, 1))[1])
        # Pores and their solid matrix are separate thermal nodes.
        for p in list(nodes):
            if p in self.cells and p in self.w.blocks:
                matrix = ("solid", p)
                nodes[matrix] = solid(p)
                link(p, matrix, self.config["side"])
        for uid, e in self.w.entities.items():
            if not all(
                k in e for k in ("Transform", "Material", "RigidBody", "Collider")
            ):
                continue
            p = tuple(map(floor, position(e)))
            if p not in self.cells:
                continue
            mat = MATERIALS[e["Material"]]
            c = e["RigidBody"]["mass"] * mat["specific_heat"]
            nodes[uid] = (ROOM + e.get("heat", 0) / c, c, mat["thermal_conductivity"])
            s = size(e)
            link(p, uid, 2 * sum(s[i] * s[i - 1] for i in range(3)))
        du = defaultdict(float)
        for p, q, g in transfers:
            t, c, _ = nodes[p]
            u, d, _ = nodes[q]
            j = (t - u) * min(g * dt, 1 / (1 / c + 1 / d) / max(count[p], count[q]))
            du[p] -= j
            du[q] += j
        for p, j in du.items():
            if not j:
                continue
            if isinstance(p, str):
                e = self.w.entities[p]
                e["heat"] = e.get("heat", 0) + j
            elif p[0] == "solid":
                p = p[1]
                self.solids[p] = self.solids.get(p, 0) + j
            elif p in self.cells:
                self.cells[p].energy += j
            else:
                self.solids[p] = self.solids.get(p, 0) + j
            if isinstance(p, tuple):
                self.wake(p)
            self.w.dirty = True

    def pressure(self, p):
        if p in self.cells:
            return self.cells[p].pressure
        if not self.inside(p) and self.config["boundary"] == "ambient":
            return self.config["outside"]["pressure"]
        return 0

    def stress(self, batch, dt):
        from .actions import damage

        for p in batch:
            mat = MATERIALS.get(self.w.blocks.get(p))
            if not mat or not mat["airtight"]:
                continue
            dp = max(
                abs(
                    self.pressure(adjacent(p, DIRS[i]))
                    - self.pressure(adjacent(p, DIRS[i + 1]))
                )
                for i in (0, 2, 4)
            )
            load = dp * self.config["side"] ** 2
            ratio = load / mat["pressure_limit"]
            if ratio > 1:
                damage(
                    self.w,
                    list(p),
                    min(1e6, mat["strength"] * 0.1 * (ratio - 1) * dt),
                    persist=False,
                )
                self.wake(p)

    def forces(self, dt):
        for e in self.w.entities.values():
            if (
                not all(
                    k in e for k in ("Transform", "RigidBody", "Collider", "Velocity")
                )
                or not e["RigidBody"]["inverse"]
            ):
                continue
            p = tuple(map(floor, position(e)))
            if p not in self.cells and p not in self.flow:
                continue
            # Extend entrainment to objects immediately beside an open jet.
            # Closed faces never transmit this contribution.
            wind = list(self.flow.get(p, (0, 0, 0)))
            for direction in DIRS:
                q = adjacent(p, direction)
                if q not in self.flow:
                    continue
                coupling = (
                    0.22
                    * min(self.permeability(p), self.permeability(q))
                    * self.faces.get(edge(p, q), (1, 1))[0]
                )
                for axis, v in enumerate(self.flow[q]):
                    wind[axis] += coupling * v
            s = size(e)
            impulse = []
            for i in range(3):
                a, b = adjacent(p, DIRS[2 * i + 1]), adjacent(p, DIRS[2 * i])

                def sample(q):
                    if (
                        not self.permeability(q)
                        or not self.faces.get(edge(p, q), (1, 1))[0]
                        or (not self.inside(q) and self.config["boundary"] == "closed")
                    ):
                        return self.pressure(p)
                    return self.pressure(q)

                force = (
                    (0.002 * (sample(a) - sample(b)) + 0.8 * wind[i])
                    * prod(s)
                    / s[i]
                    * e["RigidBody"].get("dragAreaFactor", 1)
                )
                impulse.append(max(-500, min(500, force)) * dt)
            if hypot(*impulse) > 0.001:
                push(e, impulse, True)

    def run_devices(self, dt):
        for d in self.devices:
            p = tuple(d["p"])
            op = d["kind"]
            if not d.get("on", True):
                continue
            rate = d.get("rate", 1) * dt
            if op == "sink":
                self.take(p, rate)
            elif op == "source" and self.volume(p):
                self.add(p, Mixture({d["gas"]: rate}, d.get("temperature", ROOM)))
            elif op == "pump" and self.volume(tuple(d["to"])):
                self.transfer(p, tuple(d["to"]), rate)
                if d.get("stopEmpty") and p not in self.cells:
                    d["on"] = False
            elif op in ("heater", "cooler"):
                self.heat(p, rate if op == "heater" else -rate)
            elif op in ("pressure", "temperature", "analyzer"):
                m = self.cells.get(p) or Mixture()
                d["value"] = m.fractions if op == "analyzer" else getattr(m, op)
