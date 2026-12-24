import { $, state, canvas, blocks, toast } from "./state.js";
import { pos, forward, view, projection, reset } from "./camera.js";
import { raycast } from "./editor.js";
import { entities, selfBody, distance } from "./matter.js";

export const demo = new URLSearchParams(location.search).has("lab");
export const names = {
  pump: "Насос",
  tank: "Баллон",
  pressure: "Манометр",
  analyzer: "Анализатор",
  temperature: "Термометр",
  heater: "Нагреватель",
  cooler: "Охладитель",
  source: "Источник",
  sink: "Поглотитель",
};
const sensors = ["pressure", "temperature", "analyzer", "tank"];
let pointing = null;
export function sceneMessage(m) {
  if (m.type === "notice") toast(m.message);
  if (m.type === "snapshot") {
    state.lab = m.atmos;
    state.instruments = m.instruments;
    document.body.classList.toggle("lab", m.atmos);
    $("quickLab").hidden = !m.editors || demo;
    $("returnWorld").hidden = !demo;
    $("retry").hidden = !demo;
    $("mapName").textContent = m.atmos
      ? "Atmos Lab"
      : m.lab
        ? "Matter Lab"
        : m.large
          ? "Квартал"
          : "Станция «Ноль»";
    if (demo) {
      $("leftTank").style.color = m.gases.He.color;
      $("rightTank").style.color = m.gases.Ar.color;
    }
    if (state.lab) {
      state.slot = [0, 0.88, -0.88, 1.76, -1.76][(m.count - 1) % 5];
      reset();
    }
  }
  if (m.type === "instruments") state.instruments = m;
}
export function membrane(p) {
  return (
    state.lab &&
    p[2] === 4 &&
    Math.abs(p[0]) <= 1 &&
    p[1] >= 1 &&
    p[1] <= 3 &&
    blocks.get(p.join()) === 4
  );
}
function direction(event) {
  if (!event || document.pointerLockElement === canvas) return forward();
  const r = canvas.getBoundingClientRect(),
    m = view(),
    pr = projection(r.width / r.height);
  const x = (((event.clientX - r.left) * 2) / r.width - 1) / pr[0],
    y = (1 - ((event.clientY - r.top) * 2) / r.height) / pr[5];
  const d = forward().map((v, i) => v + x * m[i * 4] + y * m[i * 4 + 1]);
  return d.map((v) => v / Math.hypot(...d));
}
function pick(ray) {
  const hit = raycast(pos, ray, 6.5)?.hit;
  let best = hit
    ? distance(
        hit.map((v) => v + 0.5),
        [1, 1, 1],
        ray,
      )
    : 6.5;
  let target = hit
    ? {
        kind: "block",
        key: hit,
        text: membrane(hit)
          ? "Вскрыть перегородку"
          : selfBody() && (state.lab || document.pointerLockElement === canvas)
            ? "Ударить блок"
            : null,
      }
    : null;
  for (const f of state.instruments?.fixtures ?? []) {
    const t = distance(f.center, f.size, ray);
    if (t >= best) continue;
    best = t;
    target = {
      kind: "device",
      key: f.index,
      text:
        names[f.kind] +
        " · " +
        (sensors.includes(f.kind)
          ? "показания"
          : f.on
            ? "выключить"
            : "включить"),
    };
  }
  for (const e of entities.values()) {
    if (!e.Collider || !e.center || e === selfBody()) continue;
    const t = distance(e.center, e.Collider.size, ray);
    if (t >= best) continue;
    best = t;
    target = {
      kind: "body",
      key: e.id,
      text: e.RigidBody?.inverse && !e.owner ? "Толкнуть ящик" : null,
    };
  }
  return target;
}
export function useTarget(event, send) {
  const ray = direction(event),
    hit = pick(ray);
  if (!hit?.text) return false;
  if (!selfBody() && hit.kind === "body" && !state.lab) return false;
  if (!selfBody()) send({ type: "pose", p: pos });
  send({ type: "use", ray, kind: hit.kind, key: hit.key });
  return true;
}
export function trackPointer(event) {
  pointing = event;
}
export function updateLab() {
  const player = !!selfBody(),
    locked = document.pointerLockElement === canvas;
  document.body.classList.toggle("walking", player);
  const hit = pick(direction(locked ? null : pointing));
  state.hover = hit?.kind === "device" ? hit.key : -1;
  const text = hit?.text;
  canvas.style.cursor = !locked && text ? "pointer" : "crosshair";
  const action = $("action");
  action.hidden = !text || (!player && !state.lab && hit.kind !== "device");
  action.textContent = "ЛКМ  ·  " + (text ?? "");
  $("mode").textContent = player ? "Свободный полёт" : "Стать персонажем";
  if (!state.lab) return;
  const {
    pressures: [a, b],
    tanks,
    fixtures,
  } = state.instruments;
  const pumps = [-2, 2].map((x) =>
    fixtures.find((f) => f.kind === "pump" && f.p.join() === [x, 1, 10].join()),
  );
  const open = [-1, 0, 1].some((x) =>
    [1, 2, 3].some((y) => !blocks.has([x, y, 4].join())),
  );
  $("highP").textContent = a.toFixed(1);
  $("lowP").textContent = b.toFixed(1);
  $("deltaP").textContent = "Δ " + Math.abs(a - b).toFixed(1) + " кПа";
  $("seal").textContent = open ? "ПРОБОИНА" : "ГЕРМЕТИЧНО";
  $("seal").classList.toggle("open", open);
  tanks.forEach((n, i) => {
    $(i ? "rightTank" : "leftTank").textContent =
      (pumps[i]?.on ? "● " : "○ ") +
      (demo ? (i ? "Ar " : "He ") : "") +
      n.toFixed(1);
  });
  $("lesson").textContent = state.paused
    ? "Пауза мира · P"
    : state.physics?.air?.enabled === false
      ? "Atmos остановлен · F6"
      : open
        ? "Сравните давление в камерах"
        : pumps.some((f) => f?.on) || tanks.some((n) => n === 0)
          ? "Нажмите на жёлтую перегородку"
          : "Нажмите на турбину слева или справа";
  $("retry").disabled = state.count > 1;
  $("retry").title =
    state.count > 1
      ? "Для повтора все участники должны выйти из опыта"
      : "Начать заново";
}
