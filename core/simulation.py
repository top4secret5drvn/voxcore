from copy import deepcopy
from math import hypot
from threading import Event, Thread
from time import monotonic

from .airnet import publish as publish_air
from .physics import physics, wake


def control(w, dt):
    for uid, (direction, run, jump, stamp) in list(w.inputs.items()):
        e = w.entities.get(uid)
        if not e:
            continue
        x, z = direction
        if monotonic() - stamp > 0.4:
            x = z = 0
            jump = False
        k = (7 if run else 4) / max(1, hypot(x, z))
        v = e["Velocity"]
        v[0], v[2] = x * k, z * k
        if x or z or jump:
            wake(e)
        if jump and e["RigidBody"]["grounded"]:
            v[1] = 6
        w.inputs[uid] = (direction, run, False, stamp)


class Simulation:
    def __init__(self, w, hz=20, network=10):
        if not 5 <= hz <= 120 or not 1 <= network <= 60:
            raise ValueError("Некорректная частота")
        self.w = w
        self.dt = 1 / hz
        self.interval = 1 / network
        self.systems = [control, lambda world, dt: world.air.advance(dt), physics]
        self.done = Event()
        self.thread = Thread(target=self.run)
        self.debt = 0
        self.sent = {}
        self.last_stats = 0

    def step(self):
        w = self.w
        start = monotonic()
        for system in self.systems:
            system(w, self.dt)
        w.tick += 1
        for uid, e in list(w.entities.items()):
            if e.get("expires", w.tick + 1) <= w.tick:
                w.remove(uid)
        w.stats["ms"] = round((monotonic() - start) * 1000, 3)

    def advance(self, elapsed):
        self.debt = min(self.debt + elapsed, 4 * self.dt)
        while self.debt + 1e-10 >= self.dt:
            self.debt -= self.dt
            if not self.w.paused:
                self.step()

    def publish(self, now):
        w = self.w
        if not w.peers:
            return
        changed = {
            k: deepcopy(v) for k, v in w.entities.items() if self.sent.get(k) != v
        }
        removed = list(self.sent.keys() - w.entities.keys())
        for k in removed:
            self.sent.pop(k)
        self.sent.update(changed)
        msg = dict(type="motion", tick=w.tick, changed=changed, removed=removed)
        if now - self.last_stats >= 0.5:
            w.stats["air"] = w.air.summary(now)
            msg.update(stats=dict(w.stats), gravity=w.gravity, paused=w.paused)
            self.last_stats = now
        for peer in w.peers.values():
            publish_air(w, peer, now)
        if changed or removed or "stats" in msg:
            w.broadcast(msg)

    def run(self):
        w = self.w
        prev = sample = send = save = monotonic()
        tick = w.tick
        while not self.done.is_set():
            with w.lock:
                now = monotonic()
                self.advance(now - prev)
                prev = now
                if now - sample >= 1:
                    w.stats["tps"] = round((w.tick - tick) / (now - sample), 1)
                    tick, sample = w.tick, now
                if now >= send:
                    self.publish(now)
                    send = now + self.interval
                if now - save >= 15:
                    save = now
                    if w.dirty or any(
                        e.get("permanent", False) for e in w.entities.values()
                    ):
                        try:
                            w.save()
                        except OSError as exc:
                            print("Ошибка сохранения", exc)
            self.done.wait(
                max(0.001, min(self.dt - self.debt, send - now) - (monotonic() - now))
            )

    def stop(self):
        self.done.set()
        self.thread.join()
        with self.w.lock:
            if self.w.dirty or any(
                e.get("permanent", False) for e in self.w.entities.values()
            ):
                self.w.save()
