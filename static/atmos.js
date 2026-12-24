import { $, state, toast } from "./state.js";
import { targetBlock } from "./editor.js";
import { pos } from "./camera.js";

const rows = new Map();
let selected, gases, send;
const xyz = (id) => $(id).value.trim().split(/\s+/).map(Number);
const num = (id) => Number($(id).value);
const names = {
  tank: "Резервуар",
  pump: "Насос",
  source: "Источник ∞",
  sink: "Поглотитель ∞",
  heater: "Нагреватель",
  cooler: "Охладитель",
  pressure: "Манометр",
  temperature: "Термометр",
  analyzer: "Анализатор",
};
function watch(p) {
  selected = p;
  rows.clear();
  $("ap").value = p.join(" ");
  send({ type: "air", op: "watch", p });
}
function toggle() {
  const panel = $("airPanel");
  panel.hidden = !panel.hidden;
  if (panel.hidden) {
    rows.clear();
    send({ type: "air", op: "off" });
    return;
  }
  document.exitPointerLock();
  $("debug").hidden = true;
  watch(selected ?? pos.map(Math.floor));
}
export function setupAir(transmit) {
  send = transmit;
  window.addEventListener("keydown", (e) => {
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
  if (m.type === "snapshot") {
    gases = m.gases;
    $("gas").replaceChildren(
      ...Object.values(gases).map((g) => new Option(g.symbol, g.id)),
    );
    $("airPanel").hidden = true;
    rows.clear();
    $("tools").disabled = !m.editors;
    selected = m.atmos ? [0, 2, 5] : null;
  }
  if (
    m.type !== "air" ||
    String(m.p) !== String(selected) ||
    $("airPanel").hidden
  )
    return;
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
export function overlay(cube, line) {
  if (!rows.size) return;
  const mode = $("layer").selectedIndex;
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
  if (!mode) return;
  for (const [p, pressure, temp, rho, k, on, v, x] of rows.values()) {
    const speed = Math.hypot(...v);
    if (mode === 6 && !speed) continue;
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
}
