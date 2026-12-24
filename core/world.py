import threading

from . import storage
from .config import DEMO, LIMITS, valid_cell
from .materials import MATERIALS, palette


class World:
    def __init__(self, path, limits=LIMITS, demo=DEMO):
        self.limits = limits
        self.large = demo != DEMO
        self.path = path
        self.lock = threading.RLock()
        self.peers = {}

        self.blocks, self.revision = storage.load(path, limits, demo)

    def broadcast(self, message, exclude=None):
        # Only enqueue under lock. Each connection has a single FIFO writer.
        for peer in self.peers.values():
            if peer.id != exclude:
                peer.enqueue(message)

    def join(self, peer):
        with self.lock:
            peer.enqueue(
                {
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
                self.broadcast(
                    {"type": "leave", "id": peer.id, "count": len(self.peers)}
                )

    def message(self, peer, msg):
        if not isinstance(msg, dict):
            return
        with self.lock:
            if msg.get("type") == "edit":
                p, v = msg.get("p"), msg.get("material")
                if (
                    not valid_cell(p, self.limits)
                    or type(v) is not int
                    or v not in MATERIALS
                ):
                    peer.enqueue({"type": "error", "message": "Недопустимый блок"})
                    return
                p = tuple(p)
                old = self.blocks.get(p, 0)
                if old == v:
                    return
                if v:
                    self.blocks[p] = v
                else:
                    self.blocks.pop(p, None)
                self.revision += 1
                try:
                    storage.save(self.path, self.blocks, self.revision)
                except OSError:
                    if old:
                        self.blocks[p] = old
                    else:
                        self.blocks.pop(p, None)
                    self.revision -= 1
                    peer.enqueue(
                        {"type": "error", "message": "Не удалось сохранить мир"}
                    )
                    return
                self.broadcast(
                    {
                        "type": "edit",
                        "p": list(p),
                        "material": v,
                        "revision": self.revision,
                    }
                )
            elif msg.get("type") == "pose":
                p = msg.get("p")
                if (
                    isinstance(p, list)
                    and len(p) == 3
                    and all(
                        type(v) in (int, float) and a - 32 <= v <= b + 32
                        for v, (a, b) in zip(p, self.limits)
                    )
                ):
                    peer.position = p
                    self.broadcast(
                        {"type": "pose", "id": peer.id, "p": p}, exclude=peer.id
                    )
