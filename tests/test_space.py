import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock

from core.config import LARGE
from core.materials import RANGES, palette
from core.network import Handler
from core.space import Space, global_cell, split
from core.world import World
from tests.test_foundation import Client, edit


class SpaceTests(unittest.TestCase):
    def test_split_signed_axes(self):
        for n, c, i in [
            (-33, -3, 15),
            (-17, -2, 15),
            (-16, -1, 0),
            (-1, -1, 15),
            (0, 0, 0),
            (15, 0, 15),
            (16, 1, 0),
        ]:
            self.assertEqual(split((n,) * 3), ((c,) * 3, (i,) * 3))
        p = (-17, 16, -1)
        self.assertEqual(split(p), ((-2, 1, -1), (15, 0, 15)))
        self.assertEqual(global_cell(*split(p)), p)

    def test_sparse_lifetime(self):
        s = Space()
        self.assertEqual(s.get((-1, -1, -1), 0), 0)
        self.assertFalse(s.chunks)
        s[-1, -1, -1] = 1
        s[-16, -16, -16] = 2
        s[-1, -1, -1] = 3
        self.assertEqual(len(s), 2)
        self.assertEqual(len(s.chunks), 1)
        del s[-1, -1, -1]
        self.assertEqual(s[-16, -16, -16], 2)
        s[-16, -16, -16] = 0
        self.assertFalse(s.chunks)

    def test_boundary_neighbors(self):
        for axis in range(3):
            for edge in (-16, 0, 16):
                s = Space()
                a, b = [1] * 3, [1] * 3
                a[axis], b[axis] = edge - 1, edge
                s[tuple(a)] = 1
                s[tuple(b)] = 2
                self.assertEqual(len(s.chunks), 2)
                del s[tuple(a)]
                self.assertEqual(len(s.chunks), 1)
                self.assertEqual(s[tuple(b)], 2)

    def test_legacy_and_bounds(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "old.json"
            path.write_text('{"revision":7,"blocks":[[1,2,3,4]]}')
            w = World(path, ((-16, 16),) * 3)
            peer = Mock()
            w.message(peer, edit(2, [-17, 0, 0]))
            self.assertEqual(w.revision, 7)
            w.message(peer, edit(5, [-16, -1, -16]))
            self.assertEqual(World(path).blocks, w.blocks)
            self.assertEqual(json.loads(path.read_text())["revision"], 8)
            with self.assertRaises(ValueError):
                World(path, ((-10, 10),) * 3)

    def test_large_demo(self):
        with tempfile.TemporaryDirectory() as folder:
            w = World(Path(folder) / "test.json", demo=LARGE)
            self.assertGreater(len(w.blocks), 60000)
            self.assertGreater(len(w.blocks.chunks), 300)
            with self.assertRaises(ValueError):
                World(LARGE)

    def test_registry(self):
        entries = palette()
        self.assertEqual({m["id"] for m in entries}, set(range(1, 6)))
        for m in entries:
            for name, (lo, hi) in RANGES.items():
                self.assertTrue(lo <= m[name] <= hi)
        self.assertNotEqual(entries[0]["texture"], entries[0]["faces"]["+y"])

    def test_three_clients_cross_boundary(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        server.world = World(Path(folder.name) / "session.json")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        clients = []
        for _ in range(3):
            client = Client(self, server.server_address)
            clients.append(client)
            start = client.read()
            self.assertEqual(start["type"], "snapshot")
            for c in clients:
                self.assertEqual(c.read()["count"], len(clients))
        for index, msg in enumerate(
            [edit(2, [-17, -1, -1]), edit(3, [-16, -1, -1]), edit(0, [-17, -1, -1])]
        ):
            clients[index].send(msg)
            for c in clients:
                self.assertEqual(
                    c.read(), dict(msg, revision=start["revision"] + index + 1)
                )
