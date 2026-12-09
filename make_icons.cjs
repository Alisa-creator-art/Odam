/* Odam simgeleri: saf Node + zlib ile PNG yazar (harici bağımlılık yok). */
const fs = require("fs");
const zlib = require("zlib");

const PINK = [217, 123, 166];
const BG = [253, 243, 246];
const DEEP = [185, 92, 134];

function png(width, height, pixels) {
  const raw = Buffer.alloc((width * 4 + 1) * height);
  let p = 0;
  for (let y = 0; y < height; y++) {
    raw[p++] = 0;
    for (let x = 0; x < width; x++) {
      const i = (y * width + x) * 4;
      raw[p++] = pixels[i];
      raw[p++] = pixels[i + 1];
      raw[p++] = pixels[i + 2];
      raw[p++] = pixels[i + 3];
    }
  }
  const chunk = (type, data) => {
    const len = Buffer.alloc(4);
    len.writeUInt32BE(data.length);
    const body = Buffer.concat([Buffer.from(type, "ascii"), data]);
    const crc = Buffer.alloc(4);
    crc.writeUInt32BE(crc32(body) >>> 0);
    return Buffer.concat([len, body, crc]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; ihdr[9] = 6; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    chunk("IHDR", ihdr),
    chunk("IDAT", zlib.deflateSync(raw, { level: 9 })),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

let table = null;
function crc32(buf) {
  if (!table) {
    table = new Int32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      table[n] = c;
    }
  }
  let c = -1;
  for (let i = 0; i < buf.length; i++) c = table[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  return c ^ -1;
}

// Yuvarlatılmış kare zemin + açık raf çizgileri + kalp (kitap sırtı)
function draw(size) {
  const px = new Uint8Array(size * size * 4);
  const r = size * 0.22;
  const inRound = (x, y) => {
    const cx = Math.min(Math.max(x, r), size - r);
    const cy = Math.min(Math.max(y, r), size - r);
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r || (x >= r && x <= size - r) || (y >= r && y <= size - r);
  };
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const i = (y * size + x) * 4;
      let color = BG;
      let alpha = 0;
      if (x >= r * 0.0 && y >= r * 0.0 && inRound(x, y)) {
        // pembe gradyan zemin
        const t = (x / size + y / size) / 2;
        color = [
          Math.round(245 + (247 - 245) * t),
          Math.round(214 + (219 - 214) * t),
          Math.round(231 + (236 - 231) * t),
        ];
        alpha = 255;
      }
      px[i] = color[0]; px[i + 1] = color[1]; px[i + 2] = color[2]; px[i + 3] = alpha;
    }
  }

  // kalp biçimi (ortada)
  const put = (x, y, rgb, a = 255) => {
    x = Math.round(x); y = Math.round(y);
    if (x < 0 || y < 0 || x >= size || y >= size) return;
    const i = (y * size + x) * 4;
    if (px[i + 3] === 0) return;
    px[i] = rgb[0]; px[i + 1] = rgb[1]; px[i + 2] = rgb[2]; px[i + 3] = a;
  };
  const s = size;
  const cx = s / 2, cy = s * 0.52, k = s * 0.30;
  for (let i = 0; i < 200000; i++) {
    const tt = (i / 200000) * Math.PI * 2;
    const hx = 16 * Math.sin(tt) ** 3;
    const hy = 13 * Math.cos(tt) - 5 * Math.cos(2 * tt) - 2 * Math.cos(3 * tt) - Math.cos(4 * tt);
    const x = cx + (hx / 16) * k;
    const y = cy - (hy / 16) * k;
    // içini doldur: merkeze doğru ışın
    for (let t2 = 0; t2 <= 1; t2 += 0.02) {
      put(cx + (x - cx) * t2, cy + (y - cy) * t2, DEEP);
    }
  }
  // raf çizgileri (kitaplık izlenimi)
  for (let y = Math.round(s * 0.76); y < s * 0.79; y++) {
    for (let x = Math.round(s * 0.24); x < s * 0.76; x++) put(x, y, PINK);
  }
  return px;
}

for (const size of [192, 512]) {
  const out = `static/icon-${size}.png`;
  fs.writeFileSync(out, png(size, size, draw(size)));
  console.log(out, fs.statSync(out).size, "bayt");
}

// iOS ana ekran simgesi: 180x180, saydamlık olmadan
{
  const size = 180;
  const px = draw(size);
  for (let i = 0; i < px.length; i += 4) if (px[i + 3] === 0) { px[i] = BG[0]; px[i + 1] = BG[1]; px[i + 2] = BG[2]; px[i + 3] = 255; }
  fs.writeFileSync("static/apple-touch-icon.png", png(size, size, px));
  console.log("static/apple-touch-icon.png", fs.statSync("static/apple-touch-icon.png").size, "bayt");
}
