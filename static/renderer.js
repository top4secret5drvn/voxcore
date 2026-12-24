import { $, canvas, blocks, peers, mats, key, state } from "./state.js";
import { projection, view } from "./camera.js";
let meshCount = 0,
  playerCount = 0;
const gl = canvas.getContext("webgl", { antialias: true, alpha: false });
if (!gl) {
  $("status").textContent = "WebGL недоступен";
  throw Error("WebGL unavailable");
}
const vert = `attribute vec3 aPosition;attribute vec3 aColor;uniform mat4 uProjection,uView;varying vec3 vColor;void main(){vColor=aColor;gl_Position=uProjection*uView*vec4(aPosition,1.0);}`;
const frag = `precision mediump float;varying vec3 vColor;void main(){gl_FragColor=vec4(vColor,1.0);}`;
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
  mesh = gl.createBuffer(),
  remoteMesh = gl.createBuffer(),
  lines = gl.createBuffer();
function face(out, x, y, z, f, c, size = 1) {
  for (const i of tris) {
    const v = f.v[i];
    out.push(
      x + v[0] * size,
      y + v[1] * size,
      z + v[2] * size,
      c[0] * f.s,
      c[1] * f.s,
      c[2] * f.s,
    );
  }
}
function upload(buf, arr) {
  gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(arr), gl.DYNAMIC_DRAW);
  return arr.length / 6;
}
function rebuild() {
  const arr = [];
  for (const [k, m] of blocks) {
    const [x, y, z] = k.split(",").map(Number);
    const c = mats[m].color;
    for (const f of faces) {
      if (blocks.has(key(x + f.d[0], y + f.d[1], z + f.d[2]))) continue;
      face(arr, x, y, z, f, c);
    }
  }
  meshCount = upload(mesh, arr);
  state.dirty = false;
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
  gl.vertexAttribPointer(aPos, 3, gl.FLOAT, false, 24, 0);
  gl.vertexAttribPointer(aColor, 3, gl.FLOAT, false, 24, 12);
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
      arr.push(...v.map((n, j) => p[j] + (n ? 1.005 : -0.005)), 0.72, 1, 0.91);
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
  gl.uniformMatrix4fv(uProj, false, projection(w / h));
  gl.uniformMatrix4fv(uView, false, view());
  if (state.dirty) rebuild();
  if (state.peerDirty) rebuildPeers();
  draw(mesh, meshCount);
  draw(remoteMesh, playerCount);
  if (target) outline(target.hit);
}
