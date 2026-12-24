import { blocks, key } from "./state.js";
export const SIZE = 16,
  chunks = new Map(),
  dirty = new Set();
export const chunkOf = (p) => p.map((x) => Math.floor(x / SIZE));

export function resetBlocks(rows) {
  for (const id of chunks.keys()) dirty.add(id);
  chunks.clear();
  blocks.clear();
  for (const [x, y, z, m] of rows) setBlock([x, y, z], m, true);
}

export function setBlock(p, m, loading = false) {
  const cell = key(...p),
    c = chunkOf(p),
    id = key(...c);
  if (m) {
    blocks.set(cell, m);
    if (!chunks.has(id)) chunks.set(id, new Map());
    chunks.get(id).set(cell, p);
  } else {
    blocks.delete(cell);
    const cells = chunks.get(id);
    cells?.delete(cell);
    if (!cells?.size) chunks.delete(id);
  }
  dirty.add(id);
  if (loading) return;
  for (let i = 0; i < 3; i++) {
    const local = p[i] - c[i] * SIZE;
    if (local !== 0 && local !== SIZE - 1) continue;
    const next = [...p];
    next[i] += local === 0 ? -1 : 1;
    if (!blocks.has(key(...next))) continue;
    dirty.add(key(...chunkOf(next)));
  }
}

// World-space clip planes from rows 4 ± 1,2,3 of projection * view.
export function frustum(proj, view) {
  const rows = [0, 1, 2, 3].map((r) =>
    [0, 1, 2, 3].map((c) =>
      [0, 1, 2, 3].reduce(
        (sum, k) => sum + proj[4 * k + r] * view[4 * c + k],
        0,
      ),
    ),
  );
  const planes = [];
  for (let r = 0; r < 3; r++)
    for (const sign of [-1, 1]) {
      const [x, y, z, d] = rows[3].map((v, i) => v + sign * rows[r][i]);
      const radius = (SIZE / 2) * (Math.abs(x) + Math.abs(y) + Math.abs(z));
      planes.push([x, y, z, d + radius]);
    }
  return ([a, b, c]) =>
    planes.every(([x, y, z, d]) => a * x + b * y + c * z + d >= 0);
}
