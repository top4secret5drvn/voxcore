// 16 tiles of 16 pixels. Tile zero is white.
export function createAtlas(gl) {
  const pixels = new Uint8Array(256 * 16 * 4);
  for (let y = 0; y < 16; y++)
    for (let x = 0; x < 16; x++) {
      const edge = Math.min(x, y, 15 - x, 15 - y);
      const noise = (x * 23 + y * 31 + x * y * 9) % 19;
      const rivet = (x === 2 || x === 13) && (y === 2 || y === 13);
      const tiles = [
        255,
        y % 8 === 0 ? 115 : 205 + noise,
        rivet ? 95 : edge === 0 ? 145 : edge === 1 ? 255 : 218 + noise,
        edge === 0 ? 170 : (x + y) % 10 < 2 ? 255 : 196,
        edge === 0 || x === 7 ? 120 : rivet ? 255 : 204 + noise,
        edge < 2 ? 110 : edge === 3 ? 185 : 255,
        edge === 0 ? 110 : (x + y) % 6 < 2 ? 173 : 224 + noise,
      ];
      for (let i = 7; i < 16; i++)
        pixels.set([...equipment(i, x, y), 255], 4 * (y * 256 + i * 16 + x));
      tiles.forEach((v, i) => {
        const offset = 4 * (y * 256 + i * 16 + x);
        const hole =
          i === 3 && edge > 0 && (x + y) % 10 >= 2 && (x + y) % 2 === 0;
        pixels.set([v, v, v, hole ? 0 : 255], offset);
      });
    }
  const texture = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, texture);
  gl.texImage2D(
    gl.TEXTURE_2D,
    0,
    gl.RGBA,
    256,
    16,
    0,
    gl.RGBA,
    gl.UNSIGNED_BYTE,
    pixels,
  );
  for (const param of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER])
    gl.texParameteri(gl.TEXTURE_2D, param, gl.NEAREST);
  return texture;
}
// Service panels, stamped steel, translucent tank and caution markings.
function equipment(i, x, y) {
  const u = x - 7.5,
    v = y - 7.5,
    r = Math.hypot(u, v),
    edge = Math.min(x, y, 15 - x, 15 - y);
  const steel = [59, 83, 96],
    dark = [13, 27, 38],
    light = [194, 221, 220],
    amber = [255, 175, 44],
    cyan = [64, 223, 255],
    mint = [76, 255, 169],
    red = [255, 92, 45];
  if (i === 14)
    return edge === 0
      ? dark
      : edge === 1
        ? light
        : (x + y) % 8 < 4
          ? amber
          : dark;
  if (edge === 0) return dark;
  if (edge === 1) return x === y || x + y === 15 ? light : steel;
  if (i === 7 || i === 8) {
    const lamp = i === 8 ? mint : amber;
    if (r > 6) return y === 13 ? lamp : dark;
    if (r > 5) return light;
    if (r < 1.6) return lamp;
    return Math.sin(5 * Math.atan2(v, u) + r * 0.7) > 0 ? lamp : dark;
  }
  if (i === 9)
    return Math.abs(u) > 4
      ? steel
      : Math.abs(v) > 4
        ? light
        : Math.abs(u) < 2
          ? cyan
          : x === 4
            ? light
            : dark;
  if (i === 10 || i === 11) {
    if (i === 10)
      return Math.abs(Math.abs(u) - 3 * Math.abs(Math.sin(v * 0.69))) < 1.25
        ? red
        : dark;
    return Math.abs(u) < 1 ||
      Math.abs(v) < 1 ||
      Math.abs(Math.abs(u) - Math.abs(v)) < 0.6
      ? cyan
      : dark;
  }
  if (i === 15)
    return Math.hypot(u, v + 3) < 3 || (Math.abs(u) < 1 && v < 5)
      ? red
      : Math.abs(u) < 2 && v < 6
        ? light
        : dark;
  if (i === 12)
    return r > 5
      ? steel
      : r > 4
        ? light
        : Math.abs(u - v) < 1 && v >= -1
          ? amber
          : dark;
  if (i === 13) return x % 3 !== 0 && y <= 4 + ((x * 5) % 10) ? mint : dark;
  return edge === 2 || Math.abs(Math.abs(u) - Math.abs(v)) < 1 ? light : steel;
}
