from math import floor
from time import monotonic

from .config import valid_cell
from .materials import MATERIALS
from .physics import UNIT, box, free, overlap, push


def vector(v, n=3, limit=100):
    return (
        isinstance(v, list)
        and len(v) == n
        and all(type(x) in (int, float) and -limit <= x <= limit for x in v)
    )


def damage(w, target, amount, debris=True, persist=True):
    if type(amount) not in (int, float) or not 0 < amount <= 1e6:
        return False
    if isinstance(target, str):
        e = w.entities.get(target)
        if not e or "Health" not in e or "owner" in e:
            return False
        hp = e["Health"]
        left = max(0, hp["current"] - amount)
        hp["current"] = left
        if not left:
            w.remove(target)
    else:
        if not valid_cell(target, w.limits):
            return False
        c = tuple(target)
        m = w.blocks.get(c)
        if not m:
            return False
        left = max(0, w.damage.get(c, MATERIALS[m]["strength"]) - amount)
        if left:
            w.damage[c] = left
        else:
            if not w.edit(c, 0, persist):
                return False
            if debris and sum("expires" in e for e in w.entities.values()) < 32:
                shard = box([x + 0.5 for x in c], m, (0.4,) * 3, permanent=False)
                shard["expires"] = w.tick + round(8 / w.sim.dt)
                shard["Velocity"][1] = 2
                w.entities[shard["id"]] = shard
    w.dirty = True
    for kind in ["damage"] if left else ["damage", "destroy"]:
        w.broadcast(dict(type=kind, target=target, health=left, tick=w.tick))
    return True


def command(w, peer, msg):
    op = msg.get("type")
    uid = peer.id
    player = w.entities.get(uid)
    p = msg.get("p")
    if op == "mode":
        if player:
            w.remove(uid)
            return True
        if peer.position is None:
            return False
        x, y, z = peer.position
        for i in range(12):
            center = [x, y - 0.65 + i * 0.5, z]
            if not valid_cell(list(map(floor, center)), w.limits):
                continue
            e = box(center, 5, (0.65, 1.8, 0.65), 80, permanent=False)
            if free(w, e):
                e.update(id=uid, owner=uid)
                e["RigidBody"].update(restitution=0, friction=0.1)
                w.entities[uid] = e
                peer.position = None
                return True
        return False
    if (
        op == "input"
        and player
        and vector(p, 2, 1)
        and all(type(msg.get(k)) is bool for k in ("run", "jump"))
    ):
        w.inputs[uid] = (
            p,
            msg["run"],
            msg["jump"] or w.inputs.get(uid, (0, 0, False))[2],
            monotonic(),
        )
        return True
    if (
        op == "input"
        and not player
        and vector(p, 2, 1)
        and all(type(msg.get(k)) is bool for k in ("run", "jump"))
    ):
        return True
    if player or not w.editors:
        return False
    target = msg.get("target")
    e = w.entities.get(target) if isinstance(target, str) else None
    if op == "edit" and valid_cell(p, w.limits):
        m = msg.get("material")
        if type(m) is not int or m not in MATERIALS:
            return False
        if m and any(
            "Collider" in obj
            and "Transform" in obj
            and overlap(obj, [x + 0.5 for x in p], UNIT)
            for obj in w.entities.values()
        ):
            return False
        return w.edit(tuple(p), m)
    if op == "gravity" and vector(p):
        w.set_gravity(p)
    elif op == "pause":
        w.paused = not w.paused
    elif op == "step" and w.paused:
        w.sim.step()
    elif (
        op == "spawn"
        and vector(p, 3, 1e6)
        and valid_cell(list(map(floor, p)), w.limits)
        and len(w.entities) < 1024
    ):
        e = box(p, mass=20)
        if not free(w, e):
            return False
        w.entities[e["id"]] = e
    elif op == "damage":
        return damage(w, target, msg.get("amount"))
    elif e and "owner" not in e and op == "remove":
        w.remove(target)
    elif (
        e
        and "RigidBody" in e
        and "owner" not in e
        and op == "impulse"
        and vector(p, 3, 10000)
    ):
        push(e, p, True)
    else:
        return False
    w.dirty = True
    return True
