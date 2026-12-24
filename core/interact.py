"""Short, server-tested rays for direct interactions. No client-supplied hit or force."""

from itertools import product
from math import floor, hypot, inf
from time import monotonic

from .actions import damage, vector
from .lab import MEMBRANE, fixtures
from .physics import position, push, size

REACH = 6.5


def distance(origin, ray, center, dims):
    near, far = 0.0, REACH
    for o, v, c, s in zip(origin, ray, center, dims):
        if abs(v) < 1e-8:
            if abs(c - o) > s / 2:
                return inf
            continue
        a, b = (c - o - s / 2) / v, (c - o + s / 2) / v
        near = max(near, min(a, b))
        far = min(far, max(a, b))
        if far < near:
            return inf
    return near


def pick(w, uid, origin, ray):
    best, target = inf, None
    # Bounded box around a short ray, independent of world size.
    axes = []
    for x, v in zip(origin, ray):
        a, b = sorted((floor(x), floor(x + v * REACH)))
        axes.append(range(a, b + 1))
    for p in product(*axes):
        if p not in w.blocks:
            continue
        t = distance(origin, ray, [x + 0.5 for x in p], (1, 1, 1))
        if t < best:
            best, target = t, ("block", p)
    for f in fixtures(w):
        t = distance(origin, ray, f["center"], f["size"])
        if t < best:
            best, target = t, ("device", f["index"])
    for key, e in w.entities.items():
        if key == uid or not ("Collider" in e and "Transform" in e):
            continue
        t = distance(origin, ray, position(e), size(e))
        if t < best:
            best, target = t, ("body", key)
    return target


def use(w, peer, msg):
    ray = msg.get("ray")
    now = monotonic()
    if (
        not vector(ray, 3, 1.001)
        or not 0.999 <= hypot(*ray) <= 1.001
        or now - peer.last_use < 0.18
    ):
        return False
    peer.last_use = now
    player = w.entities.get(peer.id)
    if player:
        origin = position(player).copy()
        origin[1] += 0.65
    else:
        origin = peer.position
    if origin is None:
        return False
    target = pick(w, peer.id, origin, ray)
    if not target:
        return False
    kind, key = target
    expected = list(key) if kind == "block" else key
    if msg.get("kind") != kind or msg.get("key") != expected:
        return False
    if kind == "device":
        d = w.air.devices[key]
        p = tuple(d["p"])
        m = w.air.cells.get(p)
        if d["kind"] in ("pressure", "temperature", "analyzer", "tank"):
            text = (
                "Вакуум"
                if not m
                else f"{m.pressure / 1000:.2f} кПа · {m.temperature:.1f} К · {m.total:.2f} моль · "
                + " ".join(f"{k} {v:.1%}" for k, v in m.fractions.items())
            )
        elif w.editors:
            if d.get("stopEmpty") and not m:
                peer.enqueue(
                    dict(
                        type="notice",
                        message="Баллон пуст · повторите опыт для заправки",
                    )
                )
                return True
            d["on"] = not d.get("on", True)
            w.dirty = True
            text = "Устройство выключено"
            if d["on"]:
                w.air.config["enabled"] = True
                text = "Устройство включено"
            if w.paused:
                text += " · Мир на паузе"
        else:
            return False
        peer.enqueue(dict(type="notice", message=text))
        return True
    if not w.editors:
        return False
    if kind == "body":
        e = w.entities[key]
        if "owner" in e or not e.get("RigidBody", {}).get("inverse"):
            return False
        push(e, [x * min(120, 4 * e["RigidBody"]["mass"]) for x in ray], True)
        return True
    if w.atmos_lab and key in MEMBRANE and w.blocks.get(key) == 4:
        for p in sorted(MEMBRANE):
            if w.blocks.get(p) == 4:
                damage(w, list(p), 200, debris=False, persist=False)
        return True
    return bool(player) and damage(w, list(key), 50)
