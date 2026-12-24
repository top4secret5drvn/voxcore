import base64
import hashlib
import json
import socket
import struct
import threading
import uuid
from http.server import BaseHTTPRequestHandler
from queue import Full, Queue
from urllib.parse import parse_qs, urlsplit

from .config import QUEUE_SIZE, ROOT

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class Peer:
    def __init__(self, sock):
        self.sock = sock
        self.id = uuid.uuid4().hex[:12]

        self.position = None
        self.outbox = Queue(QUEUE_SIZE)
        self.closed = threading.Event()
        self.writer = threading.Thread(target=self.write_loop, daemon=True)
        self.writer.start()

    def enqueue(self, message):
        if self.closed.is_set():
            return
        try:
            self.outbox.put_nowait(message)
        except Full:
            # A slow reader must reconnect for a fresh snapshot.
            self.closed.set()
            threading.Thread(target=self.shutdown, daemon=True).start()

    def shutdown(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def write_loop(self):
        try:
            while not self.closed.is_set():
                item = self.outbox.get()
                if item is None:
                    break
                if isinstance(item, tuple):
                    self.frame(*item)
                    if item[0] == 8:
                        break
                else:
                    self.send(item)
        except OSError:
            pass
        finally:
            self.closed.set()
            self.shutdown()

    def frame(self, opcode, payload=b""):
        n = len(payload)
        header = bytes([0x80 | opcode]) + (
            bytes([n])
            if n < 126
            else b"\x7e" + struct.pack("!H", n)
            if n < 65536
            else b"\x7f" + struct.pack("!Q", n)
        )
        self.sock.sendall(header + payload)

    def send(self, obj):
        self.frame(
            1, json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
        )


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        url = urlsplit(self.path)
        path = url.path
        if (
            path == "/"
            and "lab" in parse_qs(url.query, keep_blank_values=True)
            and not getattr(self.server, "demo", None)
        ):
            self.send_response(302)
            self.send_header("Location", "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path in ("/ws", "/ws-demo"):
            room = getattr(self.server, "demo", None) if path == "/ws-demo" else None
            if path == "/ws-demo" and not room:
                return self.send_error(403)
            return self.websocket(room)
        files = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/engine.js": ("engine.js", "text/javascript; charset=utf-8"),
            "/style.css": ("style.css", "text/css; charset=utf-8"),
        }
        for module in (
            "camera",
            "controls",
            "editor",
            "renderer",
            "network",
            "state",
            "atlas",
            "chunks",
            "matter",
            "workbench",
            "atmos",
        ):
            files[f"/{module}.js"] = (f"{module}.js", "text/javascript; charset=utf-8")
        if path not in files:
            return self.send_error(404)
        name, mime = files[path]
        data = (ROOT / "static" / name).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def websocket(self, room=None):
        key = self.headers.get("Sec-WebSocket-Key", "")
        try:
            valid_key = len(base64.b64decode(key, validate=True)) == 16
        except ValueError:
            valid_key = False
        origin = self.headers.get("Origin")
        if (
            not valid_key
            or self.headers.get("Upgrade", "").lower() != "websocket"
            or self.headers.get("Sec-WebSocket-Version") != "13"
        ):
            return self.send_error(400)
        if origin and urlsplit(origin).netloc != self.headers.get("Host"):
            return self.send_error(403)
        accept = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        self.wfile.flush()
        self.close_connection = True
        peer = Peer(self.connection)
        world = room.enter() if room else self.server.world
        if world is None:
            peer.enqueue(None)
            return

        def read(n):
            b = self.rfile.read(n)
            if len(b) != n:
                raise EOFError
            return b

        try:
            world.join(peer)
            while not peer.closed.is_set():
                a, b = read(2)
                opcode = a & 15
                n = b & 127
                if n == 126:
                    n = struct.unpack("!H", read(2))[0]
                elif n == 127:
                    n = struct.unpack("!Q", read(8))[0]
                if (
                    not a & 128
                    or a & 112
                    or not b & 128
                    or n > 4096
                    or (opcode >= 8 and n > 125)
                ):
                    peer.enqueue((8, struct.pack("!H", 1002)))
                    break
                mask = read(4)
                raw = read(n)
                payload = bytes(v ^ mask[i % 4] for i, v in enumerate(raw))
                if opcode == 8:
                    peer.enqueue((8, payload))
                    break
                if opcode == 9:
                    peer.enqueue((10, payload))
                    continue
                if opcode == 10:
                    continue
                if opcode != 1:
                    peer.enqueue((8, struct.pack("!H", 1003)))
                    break
                try:
                    msg = json.loads(payload.decode("utf-8"))
                except (UnicodeError, ValueError, RecursionError):
                    continue
                world.message(peer, msg)
        except (OSError, EOFError):
            pass
        finally:
            world.leave(peer)
            if room:
                room.leave()
            peer.enqueue(None)
            peer.writer.join(timeout=1)
            if peer.writer.is_alive():
                peer.shutdown()

    def log_message(self, fmt, *args):
        if "%s" in fmt and len(args) > 1 and str(args[1]) == "101":
            return
        super().log_message(fmt, *args)
