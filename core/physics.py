"""Component dictionaries, SI units, center-based axis aligned boxes."""

from itertools import product
from math import ceil, floor, hypot, prod, sqrt
from uuid import uuid4

from .materials import MATERIALS

ZERO = (0.0, 0.0, 0.0)
UNIT = (1, 1, 1)
AXES = range(3)
MAX_SPEED = 30


def box(p, material=4, size=(0.8, 0.8, 0.8), mass=None, kind="dynamic", permanent=True):
    mat = MATERIALS[material]
    if mass is None:
        mass = mat["density"] * prod(size)
    if kind not in ("static", "dynamic", "kinematic") or mass <= 0 or min(size) < 0.4:
        raise ValueError("Invalid body")
    return dict(
        id=uuid4().hex,
        permanent=permanent,
        Transform=dict(position=list(p), orientation=[0, 0, 0, 1]),
        Velocity=list(ZERO),
        Collider=dict(shape="aabb", size=list(size)),
        RigidBody=dict(
            kind=kind,
            mass=mass,
            inverse=1 / mass if kind == "dynamic" else 0,
            drag=0.05,
            friction=mat["friction"],
            restitution=0.1,
            force=list(ZERO),
            acceleration=list(ZERO),
            sleeping=False,
            rest=0,
            grounded=False,
        ),
        Material=material,
        Renderable="box",
        Health=dict(current=mat["strength"], maximum=mat["strength"]),
    )


def position(e):
    return e["Transform"]["position"]


def size(e):
    return e["Collider"]["size"]


def wake(e):
    b = e["RigidBody"]
    b.update(sleeping=False, rest=0)


def push(e, vector, impulse=False):
    b = e["RigidBody"]
    if not b["inverse"]:
        return
    wake(e)
    target = e["Velocity"] if impulse else b["force"]
    for i in AXES:
        target[i] += vector[i] * (b["inverse"] if impulse else 1)


def cells(e, scale=1):
    return product(
        *(
            range(floor((v - d / 2) / scale), floor((v + d / 2) / scale) + 1)
            for v, d in zip(position(e), size(e))
        )
    )


def overlap(a, p, s):
    delta = [x - y for x, y in zip(position(a), p)]
    depth = [(x + y) * 0.5 - abs(z) for x, y, z in zip(size(a), s, delta)]
    axis = depth.index(min(depth))
    if depth[axis] > 1e-9:
        return axis, depth[axis], 1 if delta[axis] >= 0 else -1


def free(world, e):
    for c in cells(e):
        if c in world.blocks and overlap(e, [x + 0.5 for x in c], UNIT):
            return False
    return not any(
        "Collider" in o and "Transform" in o and overlap(e, position(o), size(o))
        for o in world.entities.values()
    )


def resolve(a, other, hit, mat=None):
    i, depth, n = hit
    ba = a["RigidBody"]
    bb = other["RigidBody"] if other else mat
    ia = ba["inverse"]
    ib = bb["inverse"] if other else 0
    total = ia + ib
    if not total:
        return
    va = a["Velocity"]
    vb = other["Velocity"] if other else ZERO
    speed = (va[i] - vb[i]) * n
    if i == 1:
        if n > 0:
            ba["grounded"] = True
        elif other:
            bb["grounded"] = True
    position(a)[i] += n * depth * ia / total
    if other:
        position(other)[i] -= n * depth * ib / total
    if speed >= 0:
        return
    if other:
        if ba["sleeping"]:
            wake(a)
        if bb["sleeping"]:
            wake(other)
    bounce = min(ba["restitution"], bb.get("restitution", 1)) if speed < -1 else 0
    j = -(1 + bounce) * speed / total
    tangent = [va[k] - vb[k] if k != i else 0 for k in AXES]
    friction = min(
        1 / total,
        sqrt(ba["friction"] * bb["friction"]) * j / max(1e-9, hypot(*tangent)),
    )
    for k in AXES:
        impulse = n * j if k == i else -tangent[k] * friction
        va[k] += impulse * ia
        if ib:
            vb[k] -= impulse * ib


def physics(w, dt):
    bodies = [
        e
        for e in w.entities.values()
        if all(k in e for k in ("Transform", "Velocity", "RigidBody", "Collider"))
    ]
    checks = contacts = 0
    fastest = 0
    for e in bodies:
        b = e["RigidBody"]
        v = e["Velocity"]
        if b["kind"] == "static":
            v[:] = ZERO
            continue
        if b["sleeping"]:
            continue
        b["grounded"] = False
        if b["inverse"]:
            gravity = w.gravity_at(position(e))
            for i in AXES:
                v[i] = (
                    v[i]
                    + dt
                    * (gravity[i] + b["acceleration"][i] + b["force"][i] * b["inverse"])
                ) / (1 + dt * b["drag"])
            b["force"][:] = ZERO
        fastest = max(fastest, min(MAX_SPEED, max(map(abs, v))))
    steps = max(1, ceil(fastest * dt / 0.15))
    h = dt / steps
    # Each body advances at most 15 cm per axis. Even two moving
    # boxes cannot cross a minimum-width (40 cm) body in one step.
    for _ in range(steps):
        grid = {}
        for e in bodies:
            b = e["RigidBody"]
            if not b["sleeping"] and b["kind"] != "static":
                for i in AXES:
                    v = e["Velocity"]
                    v[i] = max(
                        -min(MAX_SPEED, 0.15 / h), min(MAX_SPEED, 0.15 / h, v[i])
                    )
                    position(e)[i] += h * v[i]
            for bucket in cells(e, 2):
                grid.setdefault(bucket, []).append(e)
        seen = set()
        for group in grid.values():
            for index, a in enumerate(group):
                for o in group[index + 1 :]:
                    pair = (a["id"], o["id"])
                    if pair in seen:
                        continue
                    seen.add(pair)
                    checks += 1
                    hit = overlap(a, position(o), size(o))
                    if hit:
                        contacts += 1
                        resolve(a, o, hit)
        for e in bodies:
            b = e["RigidBody"]
            if not b["inverse"] or b["sleeping"]:
                continue
            # Space resolves each global cell through its sparse chunk.
            for c in cells(e):
                m = w.blocks.get(c)
                checks += 1
                if m:
                    hit = overlap(e, [x + 0.5 for x in c], UNIT)
                    if hit:
                        contacts += 1
                        resolve(e, None, hit, MATERIALS[m])
    for e in bodies:
        b = e["RigidBody"]
        if not b["inverse"] or b["sleeping"]:
            continue
        b["rest"] = b["rest"] + dt if hypot(*e["Velocity"]) < 0.025 else 0
        if b["rest"] >= 0.6:
            b["sleeping"] = True
            e["Velocity"][:] = ZERO
    w.stats.update(
        checks=checks,
        contacts=contacts,
        dynamic=sum(bool(e["RigidBody"]["inverse"]) for e in bodies),
        sleeping=sum(e["RigidBody"]["sleeping"] for e in bodies),
    )
