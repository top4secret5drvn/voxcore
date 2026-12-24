// Eight 16×16 grayscale tiles tinted by the material. Tile zero is white.
export function createAtlas(gl) {
  const pixels = new Uint8Array(128 * 16 * 4);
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
        255,
      ];
      tiles.forEach((v, i) => {
        const offset = 4 * (y * 128 + i * 16 + x);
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
    128,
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
