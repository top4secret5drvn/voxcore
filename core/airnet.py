"""Bounded editor operations and observer subscriptions."""

from itertools import product
from time import monotonic

from .atmos import DIRS, adjacent, edge
from .config import valid_cell
from .gases import GASES, Mixture
from .lab import instruments


def number(n, low, high):
    return type(n) in (int, float) and low <= n <= high


def request(w, peer, msg):
    a = w.air
    op = msg.get("op")
    p = msg.get("p")
    if op == "off":
        peer.observe = None
        return True
    if not valid_cell(p, w.limits) or not a.inside(p):
        return False
    p = tuple(p)
    now = monotonic()
    if op == "watch":
        peer.observe = p
        peer.air_cache = {}
        return True
    if not w.editors or peer.id in w.entities or now - peer.air_edit < 0.12:
        return False
    peer.air_edit = now
    n = msg.get("n")
    gas = msg.get("gas")
    valid = isinstance(gas, str) and gas in GASES
    if op == "toggle":
        a.config["enabled"] = not a.config["enabled"]
    elif (
        op == "step"
        and (not a.config["enabled"] or w.paused)
        and now - a.last_manual >= 0.19
    ):
        a.last_manual = now
        a.step(1 / a.config["hz"])
    elif op == "heat" and number(n, -1e7, 1e7) and (p in a.cells or p in w.blocks):
        a.heat(p, n)
    elif op == "add" and valid and number(n, 0.000001, 1e5) and a.volume(p):
        a.add(p, Mixture({gas: n}))
    elif op == "take" and valid and number(n, 0.000001, 1e6):
        a.take(p, n, gas)
    elif op == "vacuum":
        a.take(p, a.cells[p].total if p in a.cells else 0)
    elif op == "fill":
        mix = msg.get("mix")
        q = msg.get("q")
        t = msg.get("temperature")
        if (
            not valid_cell(q, w.limits)
            or not a.inside(q)
            or not number(t, 1, 5000)
            or not number(n, 0.01, 1e7)
        ):
            return False
        if (
            not isinstance(mix, dict)
            or not mix
            or not all(k in GASES and number(v, 1e-9, 1e6) for k, v in mix.items())
        ):
            return False
        axes = [range(min(x, y), max(x, y) + 1) for x, y in zip(p, q)]
        if len(axes[0]) * len(axes[1]) * len(axes[2]) > 512:
            return False
        for r in product(*axes):
            if not a.volume(r):
                continue
            if r in a.cells:
                a.take(r, a.cells[r].total)
            a.add(r, Mixture.fill(mix, n, t, a.volume(r)))
    elif op == "device":
        kind = msg.get("kind")
        if kind == "clear":
            a.devices[:] = [d for d in a.devices if tuple(d["p"]) != p]
        elif (
            kind in ("source", "sink", "heater", "cooler", "pump")
            and valid
            and len(a.devices) < 64
            and number(n, 0.001, 1e5)
        ):
            q = msg.get("q", list(p))
            if not valid_cell(q, w.limits) or not a.inside(q):
                return False
            a.devices.append(dict(p=p, kind=kind, gas=gas, rate=n, to=q))
        else:
            return False
    elif op == "switch" and type(n) is int and 0 <= n < len(a.devices):
        device = a.devices[n]
        device["on"] = not device.get("on", True)
    else:
        return False
    w.dirty = True
    return True


def publish(w, peer, now):
    if now - peer.instrument_sent >= 0.2:
        peer.instrument_sent = now
        view = instruments(w)
        if view != peer.instrument_state:
            peer.instrument_state = view
            peer.enqueue(dict(type="instruments", **view))
    p = peer.observe
    if not p or now - peer.air_send < 0.25:
        return
    peer.air_send = now
    a = w.air
    rows = []
    for offset in product(range(-2, 3), repeat=3):
        q = adjacent(p, offset)
        if not a.inside(q):
            continue
        m = a.cells.get(q)
        t = (
            m.temperature
            if m
            else 293.15 + a.solids.get(q, 0) / a.solid_capacity(q)
            if q in w.blocks
            else None
        )
        row = [
            q,
            round(m.pressure, 3) if m else 0,
            round(t, 3) if t is not None else None,
            round(m.density, 6) if m else 0,
            a.permeability(q),
            int(q in a.active),
            [round(x, 4) for x in a.flow.get(q, (0, 0, 0))],
            {k: round(x, 5) for k, x in m.fractions.items()} if m else {},
        ]
        if peer.air_cache.get(q) != row:
            rows.append(row)
            peer.air_cache[q] = row
    m = a.cells.get(p) or Mixture()
    info = dict(
        volume=a.volume(p),
        moles=m.moles.copy(),
        mass=m.mass,
        energy=m.energy,
        partial=m.partial,
        faces=[a.faces.get(edge(p, adjacent(p, d)), (1, 1))[0] for d in DIRS],
    )
    devices = [
        (d["kind"], d["p"], d.get("on", True), d.get("value")) for d in a.devices
    ]
    if rows or peer.last_info != (info, devices):
        peer.last_info = (info, devices)
        peer.enqueue(
            dict(
                type="air",
                tick=w.tick,
                p=p,
                rows=rows,
                info=info,
                devices=devices,
                events=list(a.events)[-3:],
            )
        )
