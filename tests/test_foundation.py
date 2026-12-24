import base64
import json
import os
import socket
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch

from core.config import DEMO, QUEUE_SIZE
from core.materials import palette
from core.network import Handler, Peer
from core.world import World


def edit(material, p=(24, 24, 24)):
    return dict(type="edit", material=material, p=list(p))


class Foundation(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "saves" / "world.json"
        self.world = World(self.path, ((-24, 24), (0, 24), (-24, 24)))
        self.rev = self.world.revision
        self.peer = Mock(id="a", position=None)
        self.world.join(self.peer)
        self.peer.enqueue.reset_mock()

    def test_invalid_edits(self):
        for msg in (
            edit(True),
            edit(-1),
            edit(999),
            edit(2, [False, 0, 0]),
            edit(1, [0, -1, 0]),
            edit(1, [25, 0, 0]),
            edit(1, [0, 0]),
            edit(1, [0, 1.0, 0]),
        ):
            self.world.message(self.peer, msg)
            self.assertEqual(self.peer.enqueue.call_args.args[0]["type"], "error")
            self.peer.enqueue.reset_mock()
        self.assertEqual(self.world.revision, self.rev)
        self.assertFalse(self.path.exists())

    def test_save_reload_delete_and_noop(self):
        original = DEMO.read_bytes()
        with self.assertRaises(ValueError):
            World(DEMO)
        for v in (3, 3, 4, 0, 0):
            self.world.message(self.peer, edit(v))
            restored = World(self.path)
            self.assertEqual(restored.blocks, self.world.blocks)
            self.assertEqual(restored.revision, self.world.revision)
        self.assertNotIn((24, 24, 24), self.world.blocks)
        self.assertEqual(self.world.revision, self.rev + 3)
        self.assertEqual(self.peer.enqueue.call_count, 3)
        self.assertEqual(DEMO.read_bytes(), original)

    def test_failed_save_rolls_back(self):
        self.world.message(self.peer, edit(4))
        self.peer.enqueue.reset_mock()
        with patch.object(Path, "replace", side_effect=OSError):
            self.world.message(self.peer, edit(0))
        self.assertEqual(self.world.revision, self.rev + 1)
        self.assertEqual(self.world.blocks[(24, 24, 24)], 4)
        self.assertEqual(World(self.path).blocks, self.world.blocks)
        self.peer.enqueue.assert_called_once()
        self.assertEqual(self.peer.enqueue.call_args.args[0]["type"], "error")

    def test_slow_socket(self):
        started = threading.Event()
        released = threading.Event()
        sock = Mock()

        def stall(data):
            started.set()
            released.wait(5)

        sock.sendall.side_effect = stall
        sock.shutdown.side_effect = lambda how: released.set()
        slow = Peer(sock)
        self.addCleanup(released.set)
        self.world.join(slow)
        self.assertTrue(started.wait(2))
        self.world.message(self.peer, edit(2))
        self.assertFalse(released.is_set())
        self.assertEqual(self.peer.enqueue.call_args.args[0]["revision"], self.rev + 1)
        for _ in range(QUEUE_SIZE):
            self.world.message(self.peer, dict(type="pose", p=[1, 2, 3]))
        self.assertTrue(released.wait(2))
        slow.writer.join(2)
        self.assertFalse(slow.writer.is_alive())


class Client:
    """Minimal masked text frames for the loopback integration test."""

    def __init__(self, case, address):
        self.sock = socket.create_connection(address, timeout=4)
        case.addCleanup(self.sock.close)
        self.stream = self.sock.makefile("rb")
        case.addCleanup(self.stream.close)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(
            (
                "GET /ws HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\n"
                "Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
                f"Sec-WebSocket-Key: {key}\r\n\r\n"
            ).encode()
        )
        case.assertIn(b" 101 ", self.stream.readline())
        while self.stream.readline() not in (b"", b"\r\n"):
            pass

    def send(self, message):
        raw = json.dumps(message).encode()
        mask = os.urandom(4)
        self.sock.sendall(
            bytes([129, 128 + len(raw)])
            + mask
            + bytes(v ^ mask[i % 4] for i, v in enumerate(raw))
        )

    def read(self):
        opcode, n = self.stream.read(2)
        if opcode != 129:
            raise AssertionError(opcode)
        if n >= 126:
            n = int.from_bytes(self.stream.read(2 if n == 126 else 8), "big")
        return json.loads(self.stream.read(n))


class Synchronization(unittest.TestCase):
    def test_two_clients(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        server.world = World(Path(folder.name) / "test.json")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        a = Client(self, server.server_address)
        start = a.read()
        self.assertEqual(start["type"], "snapshot")
        self.assertEqual(start["materials"], palette())
        self.assertEqual(a.read()["count"], 1)
        b = Client(self, server.server_address)
        snapshot = b.read()
        self.assertEqual(snapshot["blocks"], start["blocks"])
        self.assertEqual(snapshot["revision"], start["revision"])
        for client in (a, b):
            self.assertEqual(client.read()["count"], 2)
        a.send(dict(type="pose", p=[1, 2, 3]))
        self.assertEqual(b.read(), dict(type="pose", id=start["id"], p=[1, 2, 3]))
        for i in range(8):
            a.send(edit(1, [20, 20, i]))
            b.send(edit(2, [-20, 20, i]))
        events = [a.read() for _ in range(16)]
        self.assertEqual(events, [b.read() for _ in events])
        self.assertEqual(
            [m["revision"] for m in events],
            [start["revision"] + i for i in range(1, 17)],
        )
        b.sock.shutdown(socket.SHUT_RDWR)
        self.assertEqual(a.read(), dict(type="leave", count=1, id=snapshot["id"]))
        c = Client(self, server.server_address)
        latest = c.read()
        self.assertEqual(latest["revision"], events[-1]["revision"])
        for event in events:
            self.assertIn(event["p"] + [event["material"]], latest["blocks"])
