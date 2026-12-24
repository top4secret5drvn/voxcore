import { $, blocks, mats, key } from "./state.js";
import { pos, forward } from "./camera.js";
let selected = 2;
// Exact voxel traversal: the previous empty cell is the placement position.
export function raycast(origin, dir, max = 12) {
  const p = origin.map(Math.floor),
    step = dir.map((v) => (v > 0 ? 1 : v < 0 ? -1 : 0)),
    delta = dir.map((v) => (v ? Math.abs(1 / v) : Infinity)),
    next = dir.map((v, i) =>
      v ? ((step[i] > 0 ? p[i] + 1 : p[i]) - origin[i]) / v : Infinity,
    );
  let prev = null,
    t = 0;
  while (t <= max) {
    if (blocks.has(key(...p))) return { hit: [...p], prev };
    prev = [...p];
    let i =
      next[0] <= next[1] && next[0] <= next[2] ? 0 : next[1] <= next[2] ? 1 : 2;
    t = next[i];
    p[i] += step[i];
    next[i] += delta[i];
  }
  return null;
}
export function targetBlock() {
  return raycast(pos, forward());
}
export function pick(n) {
  if (!mats[n]) return;
  selected = n;
  for (const b of $("palette").children)
    b.classList.toggle("selected", Number(b.dataset.material) === n);
}
export function setMaterials(list) {
  for (const id of Object.keys(mats)) delete mats[id];
  $("palette").replaceChildren();
  if (!list.some((m) => m.id === selected)) selected = list[0]?.id;
  for (const m of list) {
    const i = m.id;
    mats[i] = m;
    const b = document.createElement("button"),
      sw = document.createElement("i"),
      num = document.createElement("b");
    b.dataset.material = i;
    sw.style.background = `rgb(${m.color.map((v) => Math.round(v * 255)).join(",")})`;
    num.textContent = i;
    b.append(sw, document.createTextNode(m.name), num);
    b.onclick = () => pick(i);
    $("palette").append(b);
  }
  pick(selected);
}
export function edit(button, send) {
  const t = raycast(pos, forward());
  if (!t) return;
  if (button === 0) send({ type: "edit", p: t.hit, material: 0 });
  else if (button === 2 && t.prev)
    send({ type: "edit", p: t.prev, material: selected });
}
