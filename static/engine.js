import { updateLab } from "./workbench.js";
import { airMetrics, followAir } from "./atmos.js";
import { metrics, selfBody } from "./matter.js";
import { chunks, chunkOf } from "./chunks.js";
import { $, blocks, mats, key, state } from "./state.js";
import { pos } from "./camera.js";
import { render, stats } from "./renderer.js";
import { targetBlock } from "./editor.js";
import { send, connect } from "./network.js";
import { update } from "./controls.js";
connect();
let last = performance.now(),
  lastPose = 0,
  lastHUD = 0;
function tick(now) {
  measure(now);
  const dt = Math.min(0.05, (now - last) / 1000);
  last = now;
  update(dt);
  followAir(now);
  if (!selfBody() && now - lastPose > 100) {
    send({ type: "pose", p: pos.map((v) => Math.round(v * 100) / 100) });
    lastPose = now;
  }
  const target = targetBlock();
  render(target);
  if (now - lastHUD > 120) {
    updateLab();
    document.querySelector(".kicker").textContent =
      (selfBody() ? "ПЕРСОНАЖ" : "ПОЛЁТ") +
      (state.paused
        ? " · ПАУЗА"
        : " · " + (state.editors ? "H — КОМАНДЫ" : "ГОСТЬ"));
    $("stats").textContent =
      `Блоков: ${blocks.size}\nРевизия: ${state.revision}\nПодключено: ${state.count}\nXYZ: ${pos.map((v) => v.toFixed(1)).join(" / ")}`;
    $("target").textContent = target
      ? `Цель: ${target.hit.join(", ")} · ${mats[blocks.get(key(...target.hit))].name}`
      : "Цель: —";
    lastHUD = now;
  }
  requestAnimationFrame(tick);
}
requestAnimationFrame(tick);

let sample = performance.now(),
  frames = 0;
function measure(now) {
  frames++;
  const elapsed = now - sample;
  if (elapsed < 400) return;
  const ms = elapsed / frames;
  frames = 0;
  sample = now;
  if (!$("debug").hidden)
    $("debug").textContent = [
      "FPS            " + (1000 / ms).toFixed(1),
      "Кадр           " + ms.toFixed(2) + " мс",
      "Камера         " + pos.map((n) => n.toFixed(1)).join(" "),
      "Чанк           " + chunkOf(pos).join(" "),
      "Загружено      " + chunks.size,
      "Видимых чанков " + stats.visible,
      "Блоков         " + blocks.size,
      "Треугольников  " + stats.triangles,
      "Пересборка     " + stats.rebuild.toFixed(2) + " мс",
      "Ревизия        " + state.revision,
      "Клиентов       " + state.count,
      ...metrics(),
      ...airMetrics(),
    ].join("\n");
}
