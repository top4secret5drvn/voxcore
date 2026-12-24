import { membrane } from "./workbench.js";
import { overlay } from "./atmos.js";
import { entities, debug, selfBody } from "./matter.js";
import { $, canvas, blocks, peers, mats, key, state } from "./state.js";
import { projection, view } from "./camera.js";
import { createAtlas } from "./atlas.js";
import { SIZE, chunks, dirty, frustum } from "./chunks.js";
const meshes = new Map();
export const stats = { visible: 0, triangles: 0, rebuild: 0 };
let playerCount = 0;
const gl = canvas.getContext("webgl", { antialias: true, alpha: false });
if (!gl) {
  $("status").textContent = "WebGL недоступен";
  throw Error("WebGL unavailable");
}
const vert = `attribute vec2 aUV; varying vec2 uv; attribute vec3 aPosition;attribute vec3 aColor;uniform mat4 uProjection,uView;varying vec3 vColor;void main(){gl_PointSize=2.5;uv=aUV;vColor=aColor;gl_Position=uProjection*uView*vec4(aPosition,1.0);}`;
const frag = `precision mediump float;varying vec3 vColor;uniform float opacity; uniform sampler2D atlas; varying vec2 uv; void main(){vec4 tile=texture2D(atlas,uv);if(tile.a<0.5)discard;gl_FragColor=vec4(vColor*tile.rgb,opacity);}`;
function shader(type, src) {
  const s = gl.createShader(type);
  gl.shaderSource(s, src);
  gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS))
    throw Error(gl.getShaderInfoLog(s));
  return s;
}
const program = gl.createProgram();
gl.attachShader(program, shader(gl.VERTEX_SHADER, vert));
gl.attachShader(program, shader(gl.FRAGMENT_SHADER, frag));
gl.linkProgram(program);
if (!gl.getProgramParameter(program, gl.LINK_STATUS))
  throw Error(gl.getProgramInfoLog(program));
gl.useProgram(program);
const opacity = gl.getUniformLocation(program, "opacity");
gl.uniform1f(opacity, 1);
for (const shader of gl.getAttachedShaders(program)) {
  gl.detachShader(program, shader);
  gl.deleteShader(shader);
}
const atlas = createAtlas(gl);
const aUV = gl.getAttribLocation(program, "aUV");
gl.enableVertexAttribArray(aUV);
const aPos = gl.getAttribLocation(program, "aPosition"),
  aColor = gl.getAttribLocation(program, "aColor"),
  uProj = gl.getUniformLocation(program, "uProjection"),
  uView = gl.getUniformLocation(program, "uView");
gl.enableVertexAttribArray(aPos);
gl.enableVertexAttribArray(aColor);
gl.enable(gl.DEPTH_TEST);
gl.clearColor(0.055, 0.085, 0.12, 1);
const faces = [
  {
    d: [1, 0, 0],
    s: 0.72,
    v: [
      [1, 0, 0],
      [1, 1, 0],
      [1, 1, 1],
      [1, 0, 1],
    ],
  },
  {
    d: [-1, 0, 0],
    s: 0.85,
    v: [
      [0, 0, 1],
      [0, 1, 1],
      [0, 1, 0],
      [0, 0, 0],
    ],
  },
  {
    d: [0, 1, 0],
    s: 1,
    v: [
      [0, 1, 0],
      [0, 1, 1],
      [1, 1, 1],
      [1, 1, 0],
    ],
  },
  {
    d: [0, -1, 0],
    s: 0.45,
    v: [
      [0, 0, 1],
      [0, 0, 0],
      [1, 0, 0],
      [1, 0, 1],
    ],
  },
  {
    d: [0, 0, 1],
    s: 0.88,
    v: [
      [1, 0, 1],
      [1, 1, 1],
      [0, 1, 1],
      [0, 0, 1],
    ],
  },
  {
    d: [0, 0, -1],
    s: 0.6,
    v: [
      [0, 0, 0],
      [0, 1, 0],
      [1, 1, 0],
      [1, 0, 0],
    ],
  },
];
const tris = [0, 1, 2, 0, 2, 3],
  remoteMesh = gl.createBuffer(),
  lines = gl.createBuffer();
function face(out, x, y, z, f, c, size = 1, tile = 0) {
  const scale = Array.isArray(size) ? size : [size, size, size];
  for (const i of tris) {
    const v = f.v[i];
    out.push(
      x + v[0] * scale[0],
      y + v[1] * scale[1],
      z + v[2] * scale[2],
      c[0] * f.s,
      c[1] * f.s,
      c[2] * f.s,
      (tile * 16 + (i >= 2 ? 15.5 : 0.5)) / 256,
      (i === 1 || i === 2 ? 15.5 : 0.5) / 16,
    );
  }
}
function upload(buf, arr) {
  gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(arr), gl.DYNAMIC_DRAW);
  return arr.length / 8;
}
const sides = ["+x", "-x", "+y", "-y", "+z", "-z"];
function rebuild(id) {
  const old = meshes.get(id);
  const cells = chunks.get(id);
  const arr = [];
  if (cells)
    for (const [k, [x, y, z]] of cells) {
      const m = blocks.get(k),
        mat = mats[m];
      for (let i = 0; i < 6; i++) {
        const f = faces[i];
        const other = blocks.get(key(x + f.d[0], y + f.d[1], z + f.d[2]));
        if (other && (other === m || mats[other].transparency === 0)) continue;
        if (membrane([x, y, z])) face(arr, x, y, z, f, [1, 1, 1], 1, 14);
        else
          face(
            arr,
            x,
            y,
            z,
            f,
            mat.color,
            1,
            mat.faces[sides[i]] ?? mat.texture,
          );
      }
    }
  if (!arr.length) {
    if (old) gl.deleteBuffer(old.buf);
    meshes.delete(id);
    return;
  }
  const buf = old?.buf ?? gl.createBuffer();
  const center = id.split(",").map((n) => (Number(n) + 0.5) * SIZE);
  meshes.set(id, { buf, center, count: upload(buf, arr) });
}
function rebuildPeers() {
  const arr = [];
  for (const p of peers.values()) {
    for (const f of faces)
      face(
        arr,
        p[0] - 0.22,
        p[1] - 0.35,
        p[2] - 0.22,
        f,
        [0.9, 0.28, 0.8],
        0.44,
      );
  }
  playerCount = upload(remoteMesh, arr);
  state.peerDirty = false;
}
function draw(buf, n, mode = gl.TRIANGLES) {
  if (!n) return;
  gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.vertexAttribPointer(aPos, 3, gl.FLOAT, false, 32, 0);
  gl.vertexAttribPointer(aColor, 3, gl.FLOAT, false, 32, 12);
  gl.vertexAttribPointer(aUV, 2, gl.FLOAT, false, 32, 24);
  gl.drawArrays(mode, 0, n);
}
const corners = [
    [0, 0, 0],
    [1, 0, 0],
    [1, 1, 0],
    [0, 1, 0],
    [0, 0, 1],
    [1, 0, 1],
    [1, 1, 1],
    [0, 1, 1],
  ],
  edges = [
    [0, 1],
    [1, 2],
    [2, 3],
    [3, 0],
    [4, 5],
    [5, 6],
    [6, 7],
    [7, 4],
    [0, 4],
    [1, 5],
    [2, 6],
    [3, 7],
  ];
function outline(p) {
  const arr = [];
  for (const e of edges)
    for (const i of e) {
      const v = corners[i];
      arr.push(
        ...v.map((n, j) => p[j] + (n ? 1.005 : -0.005)),
        0.72,
        1,
        0.91,
        0,
        0,
      );
    }
  draw(lines, upload(lines, arr), gl.LINES);
}
export function render(target) {
  const w = Math.max(
      1,
      Math.round(canvas.clientWidth * Math.min(devicePixelRatio, 2)),
    ),
    h = Math.max(
      1,
      Math.round(canvas.clientHeight * Math.min(devicePixelRatio, 2)),
    );
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  gl.viewport(0, 0, w, h);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

  const proj = projection(w / h),
    camera = view();
  gl.uniformMatrix4fv(uProj, false, proj);
  gl.uniformMatrix4fv(uView, false, camera);
  if (dirty.size) {
    const start = performance.now();
    for (const id of dirty) rebuild(id);
    dirty.clear();
    stats.rebuild = performance.now() - start;
  }
  if (state.peerDirty) rebuildPeers();
  const visible = frustum(proj, camera);
  stats.visible = 0;
  stats.triangles = playerCount / 3;
  for (const { buf, center, count } of meshes.values()) {
    if (!visible(center)) continue;
    draw(buf, count);
    stats.visible++;
    stats.triangles += count / 3;
  }
  // Hide the inside of a remote marker when editors share a spawn point.
  gl.enable(gl.CULL_FACE);
  draw(remoteMesh, playerCount);
  gl.disable(gl.CULL_FACE);
  drawBodies(proj, camera);
  drawEquipment();
  drawAir();
  if (target) outline(target.hit);
}
window.addEventListener("pagehide", (e) => {
  if (e.persisted) return;
  for (const { buf } of meshes.values()) gl.deleteBuffer(buf);
  gl.deleteBuffer(remoteMesh);
  gl.deleteBuffer(bodyBuffer);
  gl.deleteBuffer(lines);
  gl.deleteTexture(atlas);
  gl.deleteProgram(program);
});
const bodyBuffer = gl.createBuffer();
function transform(m, v) {
  return [0, 1, 2, 3].map((i) =>
    v.reduce((s, x, j) => s + x * m[4 * j + i], 0),
  );
}
function drawBodies(proj, camera) {
  const arr = [],
    wire = [],
    labels = $("labels");
  if (labels?.childElementCount) labels.replaceChildren();
  for (const e of entities.values()) {
    if (!e.center || !e.Collider || e === selfBody()) continue;
    const s = e.Collider.size,
      p = e.center.map((x, i) => x - s[i] / 2),
      mat = mats[e.Material];
    if (e.Renderable && mat)
      for (const f of faces) face(arr, ...p, f, mat.color, s, mat.texture);
    if (!debug.boxes) continue;
    for (const edge of edges)
      for (const j of edge)
        wire.push(
          ...p.map((x, i) => x + s[i] * corners[j][i]),
          0,
          1,
          0.7,
          0,
          0,
        );
    if (e.Velocity)
      for (const t of [0, 0.4])
        wire.push(
          ...e.center.map((x, i) => x + e.Velocity[i] * t),
          1,
          0.4,
          0.1,
          0,
          0,
        );
    const [x, y, z, w] = transform(proj, transform(camera, [...e.center, 1]));
    if (w > 0 && Math.abs(z) < w) {
      const label = document.createElement("span");
      label.style.left = (1 + x / w) * 50 + "%";
      label.style.top = (1 - y / w) * 50 + "%";
      label.textContent =
        e.id.slice(0, 5) + " " + e.center.map((x) => x.toFixed(1)).join(" ");
      labels.append(label);
    }
  }
  if (arr.length) {
    const count = upload(bodyBuffer, arr);
    draw(bodyBuffer, count);
    stats.triangles += count / 3;
  }
  if (wire.length) {
    gl.disable(gl.DEPTH_TEST);
    draw(lines, upload(lines, wire), gl.LINES);
    gl.enable(gl.DEPTH_TEST);
  }
}

function drawEquipment() {
  const fixtures = state.instruments?.fixtures;
  if (!fixtures?.length) return;
  const arr = [];
  for (const device of fixtures) {
    const { kind, center, size, on, index } = device;
    const p = center.map((v, i) => v - size[i] / 2);
    const tile =
      {
        tank: 9,
        pump: on ? 8 : 7,
        pressure: 12,
        analyzer: 13,
        temperature: 15,
        heater: 10,
        cooler: 11,
        sink: 7,
        source: 8,
      }[kind] ?? 15;
    const k = state.hover === index ? 1.45 : 1.05;
    for (const f of faces)
      face(arr, ...p, f, [k, k, k], size, f.d[1] ? 2 : tile);
    const light = on ? [0.28, 1, 0.61] : [1, 0.34, 0.09];
    for (const f of faces)
      face(
        arr,
        p[0] + size[0] * 0.25,
        p[1] + size[1] * 0.05,
        p[2] + size[2],
        f,
        light,
        [size[0] * 0.5, 0.05, 0.018],
      );
  }
  const n = upload(bodyBuffer, arr);
  draw(bodyBuffer, n);
  stats.triangles += n / 3;
}
function drawAir() {
  const fill = [],
    points = [],
    wire = [];
  overlay(
    (p, c) => {
      for (const f of faces) face(fill, ...p.map((x) => x + 0.1), f, c, 0.8);
    },
    (a, b) => {
      for (const p of [a, b]) wire.push(...p, 1, 1, 0.6, 0, 0);
    },
    (p, c) => points.push(...p, ...c, 0, 0),
  );
  if (!fill.length && !points.length) return;
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
  gl.depthMask(false);
  if (fill.length) {
    gl.uniform1f(opacity, 0.12);
    draw(bodyBuffer, upload(bodyBuffer, fill));
  }
  if (points.length) {
    gl.uniform1f(opacity, 0.72);
    draw(bodyBuffer, upload(bodyBuffer, points), gl.POINTS);
  }
  gl.uniform1f(opacity, 1);
  gl.depthMask(true);
  gl.disable(gl.BLEND);
  if (wire.length) draw(lines, upload(lines, wire), gl.LINES);
}
