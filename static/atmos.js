import { $, state, toast } from "./state.js";
import { targetBlock } from "./editor.js";
import { pos, forward } from "./camera.js";

import { names } from "./workbench.js";
import { selfBody } from "./matter.js";

const rows = new Map();
let selected, displayed, gases, send;
const xyz = (id) => $(id).value.trim().split(/\s+/).map(Number);
const num = (id) => Number($(id).value);
let jetUntil = 0;
let bounds,
  autoAt = 0,
  watching = false;
function focusPoint() {
  const d = forward(),
    p = pos.map((v, i) => Math.floor(v + (state.lab ? 4.6 : 3.4) * d[i]));
  return p.map((x, i) => Math.max(bounds[i][0], Math.min(bounds[i][1], x)));
}
export function followAir(now) {
  if (!state.ready || !$("airPanel").hidden || now < autoAt) return;
  autoAt = now + 300;
  if (!state.lab && !$("layer").selectedIndex && !state.physics?.air?.cells) {
    if (watching) {
      send({ type: "air", op: "off" });
      rows.clear();
      watching = false;
    }
    return;
  }
  const p = focusPoint();
  if (!watching || String(p) !== String(selected)) watch(p);
}
function cycle() {
  jetUntil = 0;
  const s = $("layer");
  s.selectedIndex = (s.selectedIndex + 1) % s.options.length;
  autoAt = 0;
}
function watch(p) {
  if (
    p.length !== 3 ||
    p.some(
      (x, i) => !Number.isInteger(x) || x < bounds[i][0] || x > bounds[i][1],
    )
  )
    return toast("Ячейка за пределами Atmos");
  watching = true;
  selected = p;
  $("readout").textContent = "Ожидание данных…";
  $("composition").textContent = "";
  $("ap").value = p.join(" ");
  send({ type: "air", op: "watch", p });
}
function toggle() {
  const panel = $("airPanel");
  panel.hidden = !panel.hidden;
  if (panel.hidden) {
    autoAt = 0;
    return;
  }
  document.exitPointerLock();
  $("debug").hidden = true;
  if (!$("layer").selectedIndex) $("layer").selectedIndex = 1;
  watch(selected ?? focusPoint());
}
export function setupAir(transmit) {
  send = transmit;
  $("showAir").onclick = toggle;
  $("layerCycle").onclick = cycle;
  window.addEventListener("keydown", (e) => {
    if (e.code === "F7" && !e.repeat) {
      e.preventDefault();
      if (state.ready) cycle();
    }
    if (e.code === "F6" && !e.repeat) {
      e.preventDefault();
      if (state.ready) toggle();
    }
  });
  $("airPanel").onclick = (e) => {
    const op = e.target.dataset.op;
    if (!op) return;
    if (op === "off") return toggle();
    if (op === "watch") return watch(xyz("ap"));
    if (op === "aim") return watch(targetBlock()?.prev ?? pos.map(Math.floor));
    const q = $("aq").value.trim() ? xyz("aq") : selected;
    const mix = Object.fromEntries(
      $("recipe")
        .value.trim()
        .split(/\s+/)
        .map((pair) => {
          const [k, v] = pair.split(":");
          return [k, Number(v)];
        }),
    );
    send({
      type: "air",
      op,
      p: selected,
      q,
      gas: $("gas").value,
      mix,
      temperature: num("temp"),
      kind: $("device").value,
      n:
        op === "fill"
          ? num("pressure") * 1000
          : op === "device"
            ? num("rate")
            : op === "switch"
              ? Number(e.target.dataset.index)
              : num("amount"),
    });
  };
}
const fmt = (x) => Number(x.toPrecision(5));
export function airMessage(m) {
  if (m.type === "motion" || m.type === "snapshot") {
    const disabled = !state.editors || !!selfBody();
    $("tools").disabled = disabled;
    $("inspectOnly").hidden = !state.editors || !selfBody();
    $("devices").inert = disabled;
  }
  if (
    m.type === "edit" &&
    state.lab &&
    !m.material &&
    m.p[2] === 4 &&
    Math.abs(m.p[0]) <= 1 &&
    m.p[1] >= 1 &&
    m.p[1] <= 3 &&
    !$("layer").selectedIndex
  )
    jetUntil = performance.now() + 6500;
  if (m.type === "snapshot") {
    bounds = m.airBounds;
    watching = false;
    autoAt = 0;
    gases = m.gases;
    $("gas").replaceChildren(
      ...Object.values(gases).map((g) => new Option(g.symbol, g.id)),
    );
    $("airPanel").hidden = true;
    rows.clear();
    jetUntil = 0;
    selected = m.atmos ? [0, 2, 5] : null;
  }
  if (m.type !== "air" || String(m.p) !== String(selected) || !watching) return;
  if (String(displayed) !== String(selected)) rows.clear();
  displayed = selected;
  for (const row of m.rows) rows.set(row[0].join(), row);
  const r = rows.get(selected.join());
  if (!r) return;
  $("readout").textContent = [
    selected.join(" / ") + "   ·   " + m.info.volume + " м³",
    fmt(r[1] / 1000) + " кПа    " + (r[2] === null ? "—" : fmt(r[2]) + " К"),
    fmt(m.info.mass) +
      " кг    " +
      fmt(r[3]) +
      " кг/м³    " +
      fmt(m.info.energy) +
      " Дж",
  ].join("\n");
  $("composition").textContent =
    Object.entries(m.info.moles)
      .map(
        ([k, v]) =>
          gases[k].symbol +
          "   " +
          fmt(v) +
          " моль   " +
          fmt(r[7][k] * 100) +
          "%   " +
          fmt(m.info.partial[k] / 1000) +
          " кПа",
      )
      .join("\n") || "Газа нет";
  const devices = $("devices");
  const hash = JSON.stringify(m.devices);
  if (devices.dataset.hash !== hash) {
    devices.dataset.hash = hash;
    devices.replaceChildren(
      ...m.devices.map(([k, p, on, value], i) => {
        const b = document.createElement("button");
        b.dataset.op = "switch";
        b.dataset.index = i;
        b.textContent =
          (on ? "● " : "○ ") +
          names[k] +
          " [" +
          p +
          "] " +
          (typeof value === "number"
            ? fmt(value) + (k === "pressure" ? " Па" : " К")
            : value
              ? Object.entries(value)
                  .map(([k, v]) => k + " " + fmt(v * 100) + "%")
                  .join(" ")
              : "");
        b.disabled = k === "tank";
        return b;
      }),
    );
  }
  const event = m.events.at(-1);
  if (event)
    $("airEvent").textContent =
      {
        pressure: "Давление",
        rapid: "Декомпрессия",
        stable: "Стабилизация",
        gradient: "Перепад",
        breach: "Пробоина",
      }[event[1]] +
      " · " +
      event[2];
}
export function airMetrics() {
  const a = state.physics?.air;
  if (!a) return [];
  return [
    "ATMOS  " + a.hz + " Гц · " + a.ms + " мс " + (a.enabled ? "" : "СТОП"),
    "Ячейки / чанки " + a.cells + " / " + a.chunks,
    "Связи " + a.links + " · ~" + a.memory + " МиБ",
    fmt(a.total[0]) + " моль · " + fmt(a.total[1]) + " кг",
    fmt(a.total[2]) + " Дж",
    "+ " + fmt(a.added[1]) + " кг / " + fmt(a.added[2]) + " Дж",
    "− " + fmt(a.lost[1]) + " кг / " + fmt(a.lost[2]) + " Дж",
    "Δn " + fmt(a.error[0]) + " ΔU " + fmt(a.error[2]),
    a.warning ? "⚠ Нарушен баланс" : "",
  ];
}
const thresholds = {
  O2: 0.36,
  CO2: 0.05,
  He: 0.025,
  Ar: 0.025,
  CH4: 0.05,
  H2: 0.05,
  H2O: 0.15,
  N2: 0.95,
};
function tracer(p, pressure, x, wind, point, time) {
  if (pressure < 1000) return;
  for (const [gas, f] of Object.entries(x)) {
    if (f < (thresholds[gas] ?? 0.2)) continue;
    const n = Math.min(16, Math.ceil(45 * f * Math.min(1, pressure / 40000)));
    const c = gases[gas].color
      .match(/[0-9a-f]{2}/gi)
      .map((v) => parseInt(v, 16) / 255);
    for (let i = 0; i < n; i++) {
      const seed =
        p[0] * 47 +
        p[1] * 997 +
        p[2] * 5 +
        i * 59 +
        gas.charCodeAt(0) * 13 +
        (gas.charCodeAt(1) || 0);
      point(
        p.map((v, j) => {
          const drift =
            Math.max(-2, Math.min(2, wind[j] * 0.22)) + (j === 1 ? 0.055 : 0);
          const a = Math.sin(seed * 5.3 + 19 * j) * 1121.7 + drift * time;
          return v + (a - Math.floor(a));
        }),
        c,
      );
    }
  }
}
export function overlay(cube, line, point) {
  if (!rows.size) {
    if ($("airKey")) $("airKey").hidden = true;
    return;
  }
  const time = performance.now() / 1000;
  const mode =
    $("layer").selectedIndex || (performance.now() < jetUntil ? 6 : 0);
  const scale = [
    "",
    "0 — 200 кПа",
    "200 — 400 К",
    "0 — 2 кг/м³",
    "0 — 100%",
    "0 — 1",
    "0 — 20 моль/с",
    "Сон — активность",
  ][mode];
  if ($("scale").textContent !== scale) $("scale").textContent = scale;
  const active = state.physics?.air?.enabled;
  const title = active ? "Остановить" : "Запустить";
  if ($("toggleAir").textContent !== title) $("toggleAir").textContent = title;
  $("airKey").hidden = !mode;
  const legend =
    $("layer").options[mode].textContent +
    (mode === 4 ? " " + gases[$("gas").value].symbol : "") +
    " · " +
    scale;

  let painted = 0;
  for (const [p, pressure, temp, rho, k, on, v, x] of rows.values()) {
    tracer(p, pressure, x, v, point, time);
    if (!mode || (!k && mode !== 5 && mode !== 7)) continue;
    const speed = Math.hypot(...v);
    if (mode === 6 && speed < 1e-5) continue;
    if (mode === 4 && !x[$("gas").value]) continue;
    const t = Math.min(
      1,
      Math.max(
        0,
        [
          0,
          pressure / 2e5,
          (temp - 200) / 200,
          rho / 2,
          x[$("gas").value] ?? 0,
          k,
          speed / 20,
          on,
        ][mode],
      ),
    );
    const color = [
      0.1 + 0.9 * t,
      0.35 + 0.45 * (1 - Math.abs(2 * t - 1)),
      1 - 0.85 * t,
    ];
    painted++;
    cube(p, color);
    if (mode === 6) {
      const a = p.map((x) => x + 0.5),
        b = a.map((x, i) => x + (0.43 * v[i]) / speed);
      line(a, b);
      const side =
        Math.abs(v[0]) > Math.abs(v[1]) ? [-v[2], 0, v[0]] : [0, -v[2], v[1]];
      for (const sign of [-1, 1])
        line(
          b,
          b.map((x, i) => x + (0.1 * sign * side[i] - 0.15 * v[i]) / speed),
        );
    }
  }
  const status =
    legend +
    (!painted && mode === 6
      ? " · нет потока"
      : !painted && mode === 4
        ? " · нет газа в зоне"
        : "");
  if ($("airKey").textContent !== status) $("airKey").textContent = status;
}
