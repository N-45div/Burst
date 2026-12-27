// A small QR code maker. No library and no network.
// It handles text up to 106 bytes (byte mode, error correction level M, versions 1 to 6).
// qrMatrix(text) gives the rows of the code, 1 for a dark square. It gives null when the text is too long.
function qrMatrix(text) {
  const data = Array.from(new TextEncoder().encode(text));
  // For each version: all codewords, error codewords in one block, number of blocks.
  const SPEC = [null, [26, 10, 1], [44, 16, 1], [70, 26, 1], [100, 18, 2], [134, 24, 2], [172, 16, 4]];
  let v = 1;
  while (v <= 6 && data.length > SPEC[v][0] - SPEC[v][1] * SPEC[v][2] - 2) v++;
  if (v > 6) return null;
  const [total, ecLen, blocks] = SPEC[v], dataLen = total - ecLen * blocks, n = 17 + 4 * v;

  // 1. The message as codewords: mode, length, the bytes, then padding.
  const bits = [];
  const put = (val, len) => { for (let i = len - 1; i >= 0; i--) bits.push((val >> i) & 1); };
  put(4, 4); put(data.length, 8); data.forEach(b => put(b, 8));
  put(0, Math.min(4, dataLen * 8 - bits.length));
  while (bits.length % 8) bits.push(0);
  const words = [];
  for (let i = 0; i < bits.length; i += 8) words.push(parseInt(bits.slice(i, i + 8).join(''), 2));
  for (let pad = 0xEC; words.length < dataLen; pad ^= 0xEC ^ 0x11) words.push(pad);

  // 2. Error correction (Reed-Solomon), so a scratched or blurry code still reads.
  const EXP = [], LOG = [];
  for (let i = 0, x = 1; i < 255; i++) { EXP[i] = x; LOG[x] = i; x <<= 1; if (x & 256) x ^= 0x11D; }
  const mul = (a, b) => (a && b ? EXP[(LOG[a] + LOG[b]) % 255] : 0);
  let gen = [1];
  for (let i = 0; i < ecLen; i++) {
    const next = new Array(gen.length + 1).fill(0);
    gen.forEach((g, j) => { next[j] ^= g; next[j + 1] ^= mul(g, EXP[i]); });
    gen = next;
  }
  const ecOf = block => {
    const rem = new Array(ecLen).fill(0);
    block.forEach(b => { const f = b ^ rem.shift(); rem.push(0); for (let i = 0; i < ecLen; i++) rem[i] ^= mul(gen[i + 1], f); });
    return rem;
  };
  const size = dataLen / blocks, dBlocks = [], eBlocks = [];
  for (let b = 0; b < blocks; b++) { dBlocks.push(words.slice(b * size, (b + 1) * size)); eBlocks.push(ecOf(dBlocks[b])); }
  const stream = [];
  for (let i = 0; i < size; i++) dBlocks.forEach(b => stream.push(b[i]));
  for (let i = 0; i < ecLen; i++) eBlocks.forEach(b => stream.push(b[i]));

  // 3. The fixed parts of the picture: three corner squares, the dotted lines, one small square.
  const m = [], fixed = [];
  for (let r = 0; r < n; r++) { m.push(new Array(n).fill(0)); fixed.push(new Array(n).fill(false)); }
  const set = (r, c, val) => { if (r >= 0 && r < n && c >= 0 && c < n) { m[r][c] = val ? 1 : 0; fixed[r][c] = true; } };
  [[0, 0], [0, n - 7], [n - 7, 0]].forEach(([r0, c0]) => {
    for (let r = -1; r <= 7; r++) for (let c = -1; c <= 7; c++) {
      const ring = Math.max(Math.abs(r - 3), Math.abs(c - 3));
      set(r0 + r, c0 + c, ring !== 2 && ring <= 3);
    }
  });
  for (let i = 8; i < n - 8; i++) { set(6, i, i % 2 === 0); set(i, 6, i % 2 === 0); }
  if (v > 1) for (let r = -2; r <= 2; r++) for (let c = -2; c <= 2; c++) set(n - 7 + r, n - 7 + c, Math.max(Math.abs(r), Math.abs(c)) !== 1);
  for (let i = 0; i < 9; i++) { if (!fixed[8][i]) set(8, i, 0); if (!fixed[i][8]) set(i, 8, 0); }   // room for the format bits
  for (let i = 0; i < 8; i++) { set(8, n - 1 - i, 0); set(n - 1 - i, 8, i === 7); }                 // and the one always-dark square

  // 4. The message, snaking up and down in columns of two from the bottom right.
  let k = 0;
  const bit = () => { const b = k < stream.length * 8 ? (stream[k >> 3] >> (7 - (k & 7))) & 1 : 0; k++; return b; };
  for (let right = n - 1, up = true; right > 0; right -= 2, up = !up) {
    if (right === 6) right = 5;
    for (let i = 0; i < n; i++) {
      const r = up ? n - 1 - i : i;
      for (const c of [right, right - 1]) if (!fixed[r][c]) m[r][c] = bit();
    }
  }

  // 5. Try the eight masks and keep the one that is easiest for a camera to read.
  const MASKS = [(r, c) => (r + c) % 2 === 0, (r, c) => r % 2 === 0, (r, c) => c % 3 === 0, (r, c) => (r + c) % 3 === 0,
    (r, c) => ((r >> 1) + Math.floor(c / 3)) % 2 === 0, (r, c) => (r * c) % 2 + (r * c) % 3 === 0,
    (r, c) => ((r * c) % 2 + (r * c) % 3) % 2 === 0, (r, c) => ((r + c) % 2 + (r * c) % 3) % 2 === 0];
  const dress = mask => {
    const out = m.map((row, r) => row.map((val, c) => (fixed[r][c] ? val : val ^ (MASKS[mask](r, c) ? 1 : 0))));
    let rem = mask;                                    // level M is 00, so the five format bits are just the mask
    for (let i = 0; i < 10; i++) rem = (rem << 1) ^ ((rem >> 9) * 0x537);
    const f = ((mask << 10) | rem) ^ 0x5412, fb = i => (f >> i) & 1;
    for (let i = 0; i <= 5; i++) out[i][8] = fb(i);
    out[7][8] = fb(6); out[8][8] = fb(7); out[8][7] = fb(8);
    for (let i = 9; i < 15; i++) out[8][14 - i] = fb(i);
    for (let i = 0; i < 8; i++) out[8][n - 1 - i] = fb(i);
    for (let i = 8; i < 15; i++) out[n - 15 + i][8] = fb(i);
    return out;
  };
  const penalty = q => {
    let p = 0, dark = 0;
    const lines = [];
    for (let i = 0; i < n; i++) { lines.push(q[i].join('')); lines.push(q.map(row => row[i]).join('')); }
    lines.forEach(s => {
      (s.match(/0{5,}|1{5,}/g) || []).forEach(run => { p += run.length - 2; });
      for (let i = 0; i + 11 <= n; i++) { const w = s.substr(i, 11); if (w === '10111010000' || w === '00001011101') p += 40; }
    });
    for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
      dark += q[r][c];
      if (r && c && q[r][c] === q[r - 1][c] && q[r][c] === q[r][c - 1] && q[r][c] === q[r - 1][c - 1]) p += 3;
    }
    return p + 10 * Math.floor(Math.abs(dark * 100 / (n * n) - 50) / 5);
  };
  let best = null, bestP = Infinity;
  for (let mask = 0; mask < 8; mask++) { const q = dress(mask), p = penalty(q); if (p < bestP) { best = q; bestP = p; } }
  return best;
}

// The code as a picture: black on white, with the empty border a camera needs.
function qrSvg(text) {
  const q = qrMatrix(text);
  if (!q) return '';
  let d = '';
  q.forEach((row, r) => row.forEach((on, c) => { if (on) d += 'M' + (c + 4) + ' ' + (r + 4) + 'h1v1h-1z'; }));
  const w = q.length + 8;
  return '<svg viewBox="0 0 ' + w + ' ' + w + '" shape-rendering="crispEdges" role="img" aria-label="QR code to join the party">' +
    '<rect width="' + w + '" height="' + w + '" fill="#fff"/><path d="' + d + '" fill="#000"/></svg>';
}

if (typeof module !== 'undefined') module.exports = {qrMatrix, qrSvg};
