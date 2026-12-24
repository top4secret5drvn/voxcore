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
const vert = `attribute vec2 aUV; varying vec2 uv; attribute vec3 aPosition;attribute vec3 aColor;uniform mat4 uProjection,uView;varying vec3 vColor;void main(){uv=aUV;vColor=aColor;gl_Position=uProjection*uView*vec4(aPosition,1.0);}`;
const frag = `precision mediump float;varying vec3 vColor;uniform sampler2D atlas; varying vec2 uv; void main(){vec4 tile=texture2D(atlas,uv);if(tile.a<0.5)discard;gl_FragColor=vec4(vColor*tile.rgb,1.0);}`;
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
  for (const i of tris) {
    const v = f.v[i];
    out.push(
      x + v[0] * size,
      y + v[1] * size,
      z + v[2] * size,
      c[0] * f.s,
      c[1] * f.s,
      c[2] * f.s,
      (tile * 16 + (i >= 2 ? 15.5 : 0.5)) / 128,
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
        face(arr, x, y, z, f, mat.color, 1, mat.faces[sides[i]] ?? mat.texture);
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
  draw(remoteMesh, playerCount);
  if (target) outline(target.hit);
}
window.addEventListener("pagehide", (e) => {
  if (e.persisted) return;
  for (const { buf } of meshes.values()) gl.deleteBuffer(buf);
  gl.deleteBuffer(remoteMesh);
  gl.deleteBuffer(lines);
  gl.deleteTexture(atlas);
  gl.deleteProgram(program);
});
