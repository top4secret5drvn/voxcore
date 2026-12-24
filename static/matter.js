import { state, peers, $, toast } from "./state.js";
import { pos, forward, yaw } from "./camera.js";
import { targetBlock } from "./editor.js";
export const entities = new Map(),
  damage = new Map();
export const selfBody = () => entities.get(state.id);
export const debug = { boxes: false };
let period = 100;
function receive(e) {
  const prev = entities.get(e.id);
  if (e.Transform) {
    e.from = prev?.center ?? e.Transform.position;
    e.center = e.from;
    e.time = performance.now();
  }
  if (e.owner) {
    peers.delete(e.owner);
    state.peerDirty = true;
  }
  entities.set(e.id, e);
}
export function sync(m) {
  if (m.type === "snapshot") {
    entities.clear();
    damage.clear();
    state.id = m.id;
    period = 1000 / m.network;
    for (const row of m.damage) damage.set(row.slice(0, 3).join(), row[3]);
    m.entities.forEach(receive);
  } else if (m.type === "motion") {
    for (const id of m.removed) entities.delete(id);
    Object.values(m.changed).forEach(receive);
  } else if (m.type === "damage") {
    if (Array.isArray(m.target) && m.health)
      damage.set(m.target.join(), m.health);
    toast(m.health ? "Осталось прочности: " + m.health : "Разрушено");
  } else if (m.type === "edit") damage.delete(m.p.join());
  for (const k of ["tick", "gravity", "paused", "editors"])
    if (k in m) state[k] = m[k];
  if (m.stats) state.physics = m.stats;
}
let last = -Infinity,
  jump = false;
export function updateBodies(keys, send) {
  const now = performance.now();
  for (const e of entities.values())
    if (e.Transform) {
      const t = Math.min(1, (now - e.time) / period);
      e.center = e.from.map((x, i) => x + (e.Transform.position[i] - x) * t);
    }
  const me = selfBody();
  if (!me) return false;
  pos.splice(0, 3, ...me.center);
  pos[1] += 0.65;
  if (now - last >= 60) {
    const a = Number(keys.has("KeyW")) - Number(keys.has("KeyS")),
      b = Number(keys.has("KeyD")) - Number(keys.has("KeyA"));
    const k = Math.max(1, Math.hypot(a, b));
    send({
      type: "input",
      p: [
        (Math.sin(yaw) * a + Math.cos(yaw) * b) / k,
        (-Math.cos(yaw) * a + Math.sin(yaw) * b) / k,
      ],
      run: keys.has("ShiftLeft") || keys.has("ShiftRight"),
      jump,
    });
    jump = false;
    last = now;
  }
  return true;
}
export function distance(center, size, d) {
  let lo = 0,
    hi = 12;
  for (let i = 0; i < 3; i++) {
    const a = center[i] - pos[i],
      r = size[i] / 2;
    if (Math.abs(d[i]) < 1e-8) {
      if (Math.abs(a) > r) return Infinity;
      continue;
    }
    const x = (a - r) / d[i],
      y = (a + r) / d[i];
    lo = Math.max(lo, Math.min(x, y));
    hi = Math.min(hi, Math.max(x, y));
  }
  return lo <= hi ? lo : Infinity;
}
function target() {
  const block = targetBlock()?.hit,
    d = forward();
  let best = block
      ? distance(
          block.map((x) => x + 0.5),
          [1, 1, 1],
          d,
        )
      : Infinity,
    selected = block;
  for (const e of entities.values())
    if (e.Collider && e.center && e !== selfBody()) {
      const t = distance(e.center, e.Collider.size, d);
      if (t < best) {
        best = t;
        selected = e.id;
      }
    }
  return selected;
}
const help = `V   персонаж / редактор
WASD · Shift — бег · пробел — прыжок
B   создать ящик перед камерой
I   компоненты под прицелом
X   убрать тело    E   импульс
R   урон 50        G   гравитация
P   пауза          N   один тик
F4  коллайдеры, скорости, координаты
H   закрыть справку`;
export function tool(code, send) {
  if (code === "Space" && selfBody()) jump = true;
  if (code === "F4") {
    debug.boxes = !debug.boxes;
    return;
  }
  if (code === "KeyV") {
    send({ type: "mode" });
    return;
  }
  if (
    ![
      "KeyH",
      "KeyI",
      "KeyX",
      "KeyE",
      "KeyR",
      "KeyG",
      "KeyP",
      "KeyN",
      "KeyB",
    ].includes(code)
  )
    return;
  const t = target(),
    obj = entities.get(t);
  if (code === "KeyI" || code === "KeyH") {
    const panel = $("inspect");
    panel.hidden = !panel.hidden && panel.dataset.code === code;
    panel.dataset.code = code;
    panel.textContent =
      code === "KeyH"
        ? help
        : obj
          ? Object.entries(obj)
              .filter(([k]) => !["from", "center", "time"].includes(k))
              .map(
                ([k, v]) =>
                  k +
                  " " +
                  JSON.stringify(v, (k, x) =>
                    typeof x === "number" ? +x.toFixed(4) : x,
                  ),
              )
              .join("\n")
          : t
            ? "Блок " + t + " · " + (damage.get(t.join()) ?? "цел")
            : "Нет цели";
    return;
  }
  if (selfBody() || !state.editors) return toast("Требуется режим редактора");
  const d = forward();
  if (code === "KeyG") {
    document.exitPointerLock();
    const raw = prompt(
      "Гравитация XYZ, м/с² (через пробел)",
      state.gravity.join(" "),
    );
    if (raw) send({ type: "gravity", p: raw.trim().split(/\s+/).map(Number) });
    return;
  }
  const type = {
    KeyB: "spawn",
    KeyE: "impulse",
    KeyR: "damage",
    KeyX: "remove",
    KeyP: "pause",
    KeyN: "step",
  }[code];
  send({
    type,
    target: t,
    amount: 50,
    p:
      type === "spawn"
        ? pos.map((x, i) => x + d[i] * 3)
        : d.map((x) => x * (obj?.RigidBody?.mass ?? 20) * 6),
  });
}
export function metrics() {
  const s = state.physics ?? {};
  return [
    "TPS / тик, мс  " + (s.tps ?? 0) + " / " + (s.ms ?? 0),
    "Тик            " + state.tick,
    "Сущностей      " + entities.size,
    "Движ. / сон    " + (s.dynamic ?? 0) + " / " + (s.sleeping ?? 0),
    "Проверки / контакты " + (s.checks ?? 0) + " / " + (s.contacts ?? 0),
    "g   " + state.gravity?.join(" "),
    "v   " +
      (selfBody()
        ?.Velocity.map((x) => x.toFixed(2))
        .join(" ") ?? "редактор"),
  ];
}
