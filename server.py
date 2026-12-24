"""VoxCore 0.0.1 — local, dependency-free experimental voxel server."""
import argparse
import base64
import hashlib
import json
import math
import struct
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
LIMITS = ((-24, 24), (0, 24), (-24, 24))
MATERIALS = {0, 1, 2, 3, 4, 5}
GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'


def valid_cell(p):
    return isinstance(p, list) and len(p) == 3 and all(type(v) is int and a <= v <= b for v, (a,b) in zip(p,LIMITS))


def initial_world():
    w = {}
    for x in range(-10, 11):
        for z in range(-9, 10):
            w[x, 0, z] = 2 if (x+z)%5 == 0 else 1
    for y in range(1,4):
        for x in range(-10,11):
            if not (-1 <= x <= 1 and y <= 2): w[x,y,-9] = 2
        for z in range(-8,10):
            w[-10,y,z] = 3 if y == 2 and -5 <= z <= 5 else 2
            w[10,y,z] = 3 if y == 2 and -5 <= z <= 5 else 2
        for x in range(-10,11):
            if not (-2 <= x <= 2 and y <= 2): w[x,y,9] = 2
        for x in range(-9,-3):
            if x != -6 or y == 3: w[x,y,-2] = 2
    for x,z in [(-7,-6),(-6,-6),(-5,-6),(5,-5),(6,-5),(6,-4)]: w[x,1,z] = 4
    for x in range(-2,3): w[x,1,-5] = 5
    for x,z in [(-9,-8),(9,-8),(-9,8),(9,8)]: w[x,3,z] = 5
    return w


class Peer:
    def __init__(self, sock):
        self.sock = sock
        self.id = uuid.uuid4().hex[:12]
        self.lock = threading.Lock()
        self.position = None

    def frame(self, opcode, payload=b''):
        n = len(payload)
        header = bytes([0x80 | opcode]) + (bytes([n]) if n < 126 else b'\x7e' + struct.pack('!H',n) if n < 65536 else b'\x7f' + struct.pack('!Q',n))
        with self.lock:
            self.sock.sendall(header + payload)

    def send(self, obj):
        self.frame(1, json.dumps(obj, ensure_ascii=False, separators=(',',':')).encode())


class World:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.peers = {}
        self.blocks = initial_world()
        self.revision = 0
        if path.exists():
            data = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(data,dict) or not isinstance(data.get('blocks'),list): raise ValueError('Invalid world file')
            self.blocks = {tuple(b[:3]): b[3] for b in data['blocks'] if isinstance(b,list) and len(b)==4 and valid_cell(b[:3]) and type(b[3]) is int and b[3] in MATERIALS-{0}}
            self.revision = int(data.get('revision',0))

    def save(self):
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps({'revision':self.revision,'blocks':[list(p)+[v] for p,v in self.blocks.items()]},separators=(',',':')),encoding='utf-8')
        tmp.replace(self.path)

    def broadcast(self, message, exclude=None):
        # Called under world lock: edits and snapshots arrive in revision order.
        for peer in list(self.peers.values()):
            if peer.id != exclude:
                try: peer.send(message)
                except OSError: pass

    def join(self, peer):
        with self.lock:
            peer.send({'type':'snapshot','id':peer.id,'revision':self.revision,'blocks':[list(p)+[v] for p,v in self.blocks.items()], 'peers':{p.id:p.position for p in self.peers.values() if p.position is not None},'count':len(self.peers)+1})
            self.peers[peer.id] = peer
            self.broadcast({'type':'count','count':len(self.peers)})

    def leave(self, peer):
        with self.lock:
            if self.peers.pop(peer.id,None) is not None:
                self.broadcast({'type':'leave','id':peer.id,'count':len(self.peers)})

    def message(self, peer, msg):
        if not isinstance(msg,dict): return
        with self.lock:
            if msg.get('type') == 'edit':
                p,v = msg.get('p'),msg.get('material')
                if not valid_cell(p) or type(v) is not int or v not in MATERIALS:
                    peer.send({'type':'error','message':'Недопустимый блок'}); return
                p = tuple(p)
                old = self.blocks.get(p,0)
                if old == v: return
                if v: self.blocks[p]=v
                else: self.blocks.pop(p,None)
                self.revision += 1
                try: self.save()
                except OSError:
                    if old: self.blocks[p]=old
                    else: self.blocks.pop(p,None)
                    self.revision -= 1
                    peer.send({'type':'error','message':'Не удалось сохранить мир'}); return
                self.broadcast({'type':'edit','p':list(p),'material':v,'revision':self.revision})
            elif msg.get('type') == 'pose':
                p = msg.get('p')
                if isinstance(p,list) and len(p)==3 and all(type(v) in (int,float) and -100 <= v <= 100 for v in p):
                    peer.position = p
                    self.broadcast({'type':'pose','id':peer.id,'p':p},exclude=peer.id)


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/ws':
            return self.websocket()
        files = {'/':('index.html','text/html; charset=utf-8'),'/engine.js':('engine.js','text/javascript; charset=utf-8'),'/style.css':('style.css','text/css; charset=utf-8')}
        if path not in files: return self.send_error(404)
        name,mime = files[path]
        data = (ROOT/'static'/name).read_bytes()
        self.send_response(200); self.send_header('Content-Type',mime); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(data)

    def websocket(self):
        key = self.headers.get('Sec-WebSocket-Key','')
        try: valid_key = len(base64.b64decode(key,validate=True)) == 16
        except ValueError: valid_key = False
        origin = self.headers.get('Origin')
        if not valid_key or self.headers.get('Upgrade','').lower() != 'websocket' or self.headers.get('Sec-WebSocket-Version') != '13': return self.send_error(400)
        if origin and urlsplit(origin).netloc != self.headers.get('Host'): return self.send_error(403)
        accept = base64.b64encode(hashlib.sha1((key+GUID).encode()).digest()).decode()
        self.send_response(101); self.send_header('Upgrade','websocket'); self.send_header('Connection','Upgrade'); self.send_header('Sec-WebSocket-Accept',accept); self.end_headers(); self.wfile.flush()
        self.close_connection = True
        peer = Peer(self.connection)
        world = self.server.world
        def read(n):
            b = self.rfile.read(n)
            if len(b) != n: raise EOFError
            return b
        try:
            world.join(peer)
            while True:
                a,b = read(2)
                opcode = a & 15; n = b & 127
                if n==126: n=struct.unpack('!H',read(2))[0]
                elif n==127: n=struct.unpack('!Q',read(8))[0]
                if not a&128 or a&112 or not b&128 or n>4096 or (opcode>=8 and n>125):
                    peer.frame(8,struct.pack('!H',1002)); break
                mask = read(4); raw=read(n); payload=bytes(v^mask[i%4] for i,v in enumerate(raw))
                if opcode==8: peer.frame(8,payload); break
                if opcode==9: peer.frame(10,payload); continue
                if opcode==10: continue
                if opcode!=1: peer.frame(8,struct.pack('!H',1003)); break
                try: msg=json.loads(payload.decode('utf-8'))
                except (UnicodeError,ValueError,RecursionError): continue
                world.message(peer,msg)
        except (OSError,EOFError): pass
        finally: world.leave(peer)

    def log_message(self, fmt, *args):
        if '%s' in fmt and len(args)>1 and str(args[1])=='101': return
        super().log_message(fmt,*args)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--host',default='127.0.0.1'); ap.add_argument('--port',type=int,default=8080); ap.add_argument('--world',type=Path,default=ROOT/'world.json')
    args=ap.parse_args()
    server=ThreadingHTTPServer((args.host,args.port),Handler); server.daemon_threads=True; server.world=World(args.world)
    print(f'VoxCore 0.0.1: http://{args.host}:{server.server_port}',flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__=='__main__': main()
