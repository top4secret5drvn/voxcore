import { $, blocks, mats, key, state } from "./state.js";
import { pos } from "./camera.js";
import { render } from "./renderer.js";
import { targetBlock } from "./editor.js";
import { send, connect } from "./network.js";
import { update } from "./controls.js";
connect();
let last = performance.now(),
  lastPose = 0,
  lastHUD = 0;
function tick(now) {
  const dt = Math.min(0.05, (now - last) / 1000);
  last = now;
  update(dt);
  if (now - lastPose > 100) {
    send({ type: "pose", p: pos.map((v) => Math.round(v * 100) / 100) });
    lastPose = now;
  }
  const target = targetBlock();
  render(target);
  if (now - lastHUD > 120) {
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
