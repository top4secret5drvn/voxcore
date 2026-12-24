import { useTarget, trackPointer } from "./workbench.js";
import { tool, selfBody, updateBodies } from "./matter.js";
import { $, canvas, state, toast } from "./state.js";

import { reset, turn, move } from "./camera.js";
import { edit, pick } from "./editor.js";
import { send } from "./network.js";
const keys = new Set();
export function update(dt) {
  if (!updateBodies(keys, send) && locked()) move(keys, dt);
}
function locked() {
  return document.pointerLockElement === canvas;
}
canvas.addEventListener("mousedown", (e) => {
  if (
    state.ready &&
    e.button === 0 &&
    (locked() || state.lab || selfBody()) &&
    useTarget(e, send)
  )
    return;
  if (!locked()) {
    if (e.button === 0) {
      try {
        const p = canvas.requestPointerLock();
        if (p?.catch) p.catch(() => toast("Не удалось захватить курсор"));
      } catch {
        toast("Не удалось захватить курсор");
      }
    }
    return;
  }
  if (state.ready && !selfBody()) edit(e.button, send);
});
canvas.addEventListener("contextmenu", (e) => e.preventDefault());
document.addEventListener("pointerlockchange", () => {
  $("hint").style.display = locked() ? "none" : "block";
  keys.clear();
});
document.addEventListener("mousemove", (e) => {
  if (locked()) turn(e);
  else if (e.target === canvas) trackPointer(e);
});
window.addEventListener("keydown", (e) => {
  if (e.target.closest?.("#airPanel")) return;
  if (!e.repeat && state.ready) tool(e.code, send);
  if (/^Digit[1-9]$/.test(e.code)) pick(Number(e.code.slice(-1)));
  if (
    locked() &&
    [
      "KeyW",
      "KeyA",
      "KeyS",
      "KeyD",
      "Space",
      "ShiftLeft",
      "ShiftRight",
      "ArrowUp",
      "ArrowDown",
    ].includes(e.code)
  ) {
    e.preventDefault();
    keys.add(e.code);
  }
});
window.addEventListener("keyup", (e) => keys.delete(e.code));
window.addEventListener("blur", () => keys.clear());
$("reset").onclick = reset;
$("mode").onclick = () => send({ type: "mode" });
$("capture").onclick = () => canvas.requestPointerLock();
$("retry").onclick = () => location.reload();
window.addEventListener("keydown", (e) => {
  if (e.code === "F3") {
    e.preventDefault();
    if (!e.repeat) $("debug").hidden = !$("debug").hidden;
  }
});
