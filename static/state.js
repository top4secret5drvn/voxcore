export const $ = (id) => document.getElementById(id),
  canvas = $("world");
export const key = (x, y, z) => `${x},${y},${z}`;
export const blocks = new Map(),
  peers = new Map(),
  mats = {};
export const state = {
  revision: 0,
  count: 0,
  limits: Array(3).fill([-256, 255]),
  peerDirty: true,
  ready: false,
};
export function toast(s) {
  $("toast").textContent = s;
  $("toast").style.display = "block";
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => ($("toast").style.display = "none"), 2400);
}
