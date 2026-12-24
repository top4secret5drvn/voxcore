import { state } from "./state.js";
export let pos = [0.5, 5.0, 8.2],
  yaw = 0,
  pitch = -0.42;
const dot = (a, b) => a.reduce((s, v, i) => s + v * b[i], 0),
  cross = (a, b) => [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ],
  norm = (a) => {
    let l = Math.hypot(...a) || 1;
    return a.map((v) => v / l);
  };
export function forward() {
  return [
    Math.sin(yaw) * Math.cos(pitch),
    Math.sin(pitch),
    -Math.cos(yaw) * Math.cos(pitch),
  ];
}
export function view() {
  const f = forward(),
    r = norm(cross(f, [0, 1, 0])),
    u = cross(r, f);
  return new Float32Array([
    r[0],
    u[0],
    -f[0],
    0,
    r[1],
    u[1],
    -f[1],
    0,
    r[2],
    u[2],
    -f[2],
    0,
    -dot(r, pos),
    -dot(u, pos),
    dot(f, pos),
    1,
  ]);
}
export function projection(aspect) {
  let n = 0.05,
    f = 120,
    t = 1 / Math.tan((70 * Math.PI) / 360);
  return new Float32Array([
    t / aspect,
    0,
    0,
    0,
    0,
    t,
    0,
    0,
    0,
    0,
    (f + n) / (n - f),
    -1,
    0,
    0,
    (2 * f * n) / (n - f),
    0,
  ]);
}
export function reset() {
  pos = state.lab ? [0.5 + state.slot, 2.56, 10.45] : [0.5, 5, 8.2];
  yaw = 0;
  pitch = state.lab ? 0.025 : -0.42;
}
export function turn(e) {
  yaw += e.movementX * 0.0023;
  pitch = Math.max(-1.52, Math.min(1.52, pitch - e.movementY * 0.0023));
}
export function move(keys, dt) {
  const f = [Math.sin(yaw), 0, -Math.cos(yaw)],
    r = [Math.cos(yaw), 0, Math.sin(yaw)],
    a = Number(keys.has("KeyW")) - Number(keys.has("KeyS")),
    b = Number(keys.has("KeyD")) - Number(keys.has("KeyA")),
    c =
      Number(keys.has("Space")) -
      Number(keys.has("ShiftLeft") || keys.has("ShiftRight"));
  const d = [f[0] * a + r[0] * b, c, f[2] * a + r[2] * b],
    mag = Math.hypot(...d);
  if (mag)
    pos = pos.map((v, i) =>
      Math.max(
        state.limits[i][0] - 16,
        Math.min(state.limits[i][1] + 16, v + (d[i] / mag) * 6 * dt),
      ),
    );
}
