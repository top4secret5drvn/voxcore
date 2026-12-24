import threading
from copy import deepcopy
from time import monotonic

from . import storage
from .actions import command
from .config import DEMO, LAB, LARGE, LIMITS
from .materials import palette
from .physics import wake
from .simulation import Simulation


class World:
    def __init__(self, path, limits=LIMITS, demo=DEMO):
        self.limits = limits
        self.large = demo == LARGE
        self.lab = demo == LAB
        self.path = path
        self.lock = threading.RLock()
        self.peers = {}

        self.blocks, self.revision, data = storage.load(path, limits, demo)
        self.entities = {e["id"]: e for e in data.get("entities", [])}
        if len(self.entities) != len(data.get("entities", [])):
            raise ValueError("Повтор ID сущности")
        self.damage = {tuple(row[:3]): row[3] for row in data.get("damage", [])}
        self.gravity = data.get("gravity", [0, -9.81, 0])
        self.tick = data.get("tick", 0)
        self.inputs = {}
        self.stats = {}
        self.paused = False
        self.dirty = False
        self.editors = True
        self.sim = Simulation(self, data.get("hz", 20), data.get("network", 10))

    def gravity_at(self, p):
        return self.gravity

    def wake_all(self):
        for e in self.entities.values():
            if "RigidBody" in e:
                wake(e)

    def set_gravity(self, g):
        self.gravity = list(g)
        self.wake_all()
        self.dirty = True

    def remove(self, uid):
        self.entities.pop(uid, None)
        self.inputs.pop(uid, None)
        self.wake_all()

    def extra(self, snapshot=False):
        return dict(
            format=2,
            gravity=self.gravity,
            tick=self.tick,
            hz=round(1 / self.sim.dt),
            network=round(1 / self.sim.interval),
            entities=[
                e
                for e in self.entities.values()
                if snapshot or e.get("permanent", False)
            ],
            damage=[[*p, v] for p, v in self.damage.items()],
        )

    def save(self):
        storage.save(self.path, self.blocks, self.revision, self.extra())
        self.dirty = False

    def broadcast(self, message, exclude=None):
        # Only enqueue under lock. Each connection has a single FIFO writer.
        for peer in self.peers.values():
            if peer.id != exclude:
                peer.enqueue(message)

    def join(self, peer):
        with self.lock:
            peer.tokens = 60
            peer.stamp = monotonic()
            if self.peers:
                self.sim.publish(self.sim.last_stats)
            else:
                self.sim.sent = deepcopy(self.entities)
            peer.enqueue(
                {
                    **deepcopy(self.extra(True)),
                    "paused": self.paused,
                    "lab": self.lab,
                    "editors": self.editors,
                    "type": "snapshot",
                    "limits": self.limits,
                    "large": self.large,
                    "id": peer.id,
                    "revision": self.revision,
                    "blocks": storage.rows(self.blocks),
                    "materials": palette(),
                    "peers": {
                        p.id: p.position
                        for p in self.peers.values()
                        if p.position is not None
                    },
                    "count": len(self.peers) + 1,
                }
            )
            self.peers[peer.id] = peer
            self.broadcast({"type": "count", "count": len(self.peers)})

    def leave(self, peer):
        with self.lock:
            if self.peers.pop(peer.id, None) is not None:
                if peer.id in self.entities:
                    self.remove(peer.id)
                self.broadcast(
                    {"type": "leave", "id": peer.id, "count": len(self.peers)}
                )

    def message(self, peer, msg):
        if not isinstance(msg, dict):
            return
        with self.lock:
            now = monotonic()
            if peer.id in self.peers:
                peer.tokens = min(60, peer.tokens + (now - peer.stamp) * 40)
                peer.stamp = now
                if peer.tokens < 1:
                    return
                peer.tokens -= 1
            if msg.get("type") == "pose":
                if peer.id in self.entities:
                    return
                p = msg.get("p")
                if (
                    isinstance(p, list)
                    and len(p) == 3
                    and all(
                        type(v) in (int, float) and a - 32 <= v <= b + 32
                        for v, (a, b) in zip(p, self.limits)
                    )
                ):
                    if p == peer.position:
                        return
                    peer.position = p
                    self.broadcast(
                        {"type": "pose", "id": peer.id, "p": p}, exclude=peer.id
                    )

            elif not command(self, peer, msg):
                peer.enqueue(dict(type="error", message="Команда отклонена"))

    def edit(self, p, v):
        old = self.blocks.get(p, 0)
        if old == v:
            return True
        hp = self.damage.pop(p, None)
        self.blocks[p] = v
        self.revision += 1
        try:
            self.save()
        except OSError:
            self.blocks[p] = old
            self.revision -= 1
            if hp is not None:
                self.damage[p] = hp
            return False
        self.wake_all()
        self.broadcast(dict(type="edit", p=list(p), material=v, revision=self.revision))
        return True
