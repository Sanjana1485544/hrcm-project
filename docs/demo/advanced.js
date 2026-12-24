// Browser port of clinical_ai/vision.py, pipeline.py, learn.py, study.py and the trend check in quality.py.
(function (root) {
  const H = 24, W = 16, round = (x, d) => Math.round(x * 10 ** d) / 10 ** d, sum = a => a.reduce((s, x) => s + x, 0);
  const random = seed => () => { seed = (seed + 0x6D2B79F5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const gauss = r => Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(2 * Math.PI * r());
  const median = a => { const s = [...a].sort((x, y) => x - y), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };

  // ---- vision ----
  class Reader {
    constructor(model) {
      this.chars = model.chars; this.sure = model.sureCharacter; this.form = model.form; this.w = {};
      for (const [k, b] of Object.entries(model.cnn)) this.w[k] = new Float32Array(Uint8Array.from(atob(b), c => c.charCodeAt(0)).buffer);
    }
    inkMap(g, h, w) {
      const T = new Float64Array((h + 1) * (w + 1)), s = w + 1, out = new Float64Array(h * w);
      for (let y = 0; y < h; y++) { let row = 0; for (let x = 0; x < w; x++) { row += g[y * w + x]; T[(y + 1) * s + x + 1] = T[y * s + x + 1] + row; } }
      const box = (y, x, r) => { const a = Math.max(y - r, 0), b = Math.min(y + r + 1, h), c = Math.max(x - r, 0), d = Math.min(x + r + 1, w); return (T[b * s + d] - T[a * s + d] - T[b * s + c] + T[a * s + c]) / ((b - a) * (d - c)); };
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const m = box(y, x, 15); out[y * w + x] = Math.min(1, Math.max(0, (m - box(y, x, 1)) / Math.max(m, 1) * 2.4 - 0.14)); }
      return out;
    }
    findTilt(ink, h, w) {
      let pts = []; for (let i = 0; i < ink.length; i++) if (ink[i] > 0.3) pts.push(i);
      const step = Math.max(1, Math.floor(pts.length / 12000)); pts = pts.filter((_, i) => i % step === 0);
      const sharp = deg => { const a = deg * Math.PI / 180, c = Math.cos(a), s = Math.sin(a), n = new Float64Array(6000); for (const i of pts) n[Math.floor(Math.floor(i / w) * c - (i % w) * s + 2000)]++; let t = 0; for (let i = 1; i < 6000; i++) t += (n[i] - n[i - 1]) ** 2; return t; };
      const best = list => { let b = list[0], v = -1; for (const a of list) { const q = sharp(a); if (q > v) { v = q; b = a; } } return b; };
      const rough = best(Array.from({ length: 41 }, (_, i) => (i - 20) * 0.5));
      return best(Array.from({ length: 11 }, (_, i) => rough + (i - 5) * 0.1));
    }
    rotate(p, h, w, deg) {
      const a = deg * Math.PI / 180, c = Math.cos(a), s = Math.sin(a), cy = h / 2, cx = w / 2, out = new Float64Array(h * w);
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
        const sy = (y - cy) * c + (x - cx) * s + cy, sx = -(y - cy) * s + (x - cx) * c + cx, y0 = Math.floor(sy), x0 = Math.floor(sx);
        if (y0 < 0 || x0 < 0 || y0 >= h - 1 || x0 >= w - 1) continue;
        const fy = sy - y0, fx = sx - x0, i = y0 * w + x0;
        out[y * w + x] = p[i] * (1 - fy) * (1 - fx) + p[i + 1] * (1 - fy) * fx + p[i + w] * fy * (1 - fx) + p[i + w + 1] * fy * fx;
      }
      return out;
    }
    fitGrid(profile, low, high) {
      const n = profile.length, limit = Math.max(...profile) * 0.03, reach = Math.max(1, Math.floor(low * 0.17));
      let first = 0, last = n - 1; while (profile[first] <= limit) first++; while (profile[last] <= limit) last--;
      const smooth = profile.map((_, i) => { let t = 0; for (let k = -reach; k <= reach; k++) t += profile[i + k] || 0; return t / (2 * reach + 1); });
      const border = (pitch, start) => { let a = 0, b = 0, c = 0; for (let k = 0; ; k++) { const e = start + k * pitch; if (e >= last + 1) break; const at = Math.floor(e + 0.5); if (at > first && at < last) { a += smooth[at]; b += profile[at]; c++; } } return c ? a / c + 0.5 * b / c : 1e9; };
      const starts = (pitch, count) => { let best = 1e18, at = 0; for (let k = 0; k < count; k++) { const s = first - pitch + pitch * k / count, v = border(pitch, s); if (v < best) { best = v; at = s; } } return [best, at]; };
      const average = sum(profile.slice(first, last + 1)) / (last + 1 - first);
      const coarse = Array.from({ length: Math.round((high - low) / 0.1) + 1 }, (_, i) => i * 0.1 + low).map(p => [p, starts(p, 12)[0]]), floor = Math.min(...coarse.map(c => c[1]));
      const rough = coarse.find(c => c[1] <= floor + 0.12 * average)[0];
      let pitch = rough, best = 1e18; for (let i = -10; i < 41; i++) { const p = rough + i * 0.02, v = starts(p, 24)[0]; if (v < best) { best = v; pitch = p; } }
      let start = starts(pitch, 24)[1];
      while (start + pitch <= first) start += pitch; while (start > first) start -= pitch;
      return [pitch, start, Math.ceil((last + 1 - start) / pitch)];
    }
    classify(x) {
      const w = this.w, relu = v => v > 0 ? v : 0, C = this.chars.length;
      const conv = (inp, ci, h, wd, k, co, wt, b) => { const oh = h - k + 1, ow = wd - k + 1, out = new Float32Array(co * oh * ow); for (let o = 0; o < co; o++) for (let y = 0; y < oh; y++) for (let q = 0; q < ow; q++) { let t = b[o]; for (let c = 0; c < ci; c++) for (let i = 0; i < k; i++) for (let j = 0; j < k; j++) t += wt[((o * ci + c) * k + i) * k + j] * inp[(c * h + y + i) * wd + q + j]; out[(o * oh + y) * ow + q] = relu(t); } return out; };
      const pool = (inp, c, h, wd) => { const out = new Float32Array(c * h * wd / 4); for (let o = 0; o < c; o++) for (let y = 0; y < h / 2; y++) for (let q = 0; q < wd / 2; q++) { const i = (o * h + 2 * y) * wd + 2 * q; out[(o * h / 2 + y) * wd / 2 + q] = Math.max(inp[i], inp[i + 1], inp[i + wd], inp[i + wd + 1]); } return out; };
      const dense = (v, wt, b, n) => { const out = new Float32Array(n); for (let j = 0; j < n; j++) { let t = b[j]; for (let i = 0; i < v.length; i++) t += v[i] * wt[i * n + j]; out[j] = t; } return out; };
      const p1 = pool(conv(x, 1, H, W, 5, 12, w.a, w.ab), 12, 20, 12), p2 = pool(conv(p1, 12, 10, 6, 3, 24, w.b, w.bb), 24, 8, 4);
      const z = dense(dense(p2, w.c, w.cb, 64).map(relu), w.d, w.db, C), m = Math.max(...z), e = Array.from(z, v => Math.exp(v - m)), t = sum(e);
      return e.map((v, i) => [this.chars[i], v / t]).sort((a, b) => b[1] - a[1]);
    }
    tidy(line) {
      return line.replace(/[A-Za-z0-9]+/g, word => {
        const d = (word.match(/\d/g) || []).length, l = word.length - d;
        if (d && d >= l) return word.replace(/[OoIlSB]/g, c => ({ O: "0", o: "0", I: "1", l: "1", S: "5", B: "8" })[c]);
        if (l > d && d > 0 && !/A1c|B12|T[34]/.test(word)) return word.replace(/[015]/g, c => ({ 0: "o", 1: "l", 5: "s" })[c]);
        return word;
      });
    }
    privateCells(lines) {
      return lines.flatMap((line, row) => [...line.matchAll(/([A-Za-z0-9]{3,10})\s?[:.;]\s*(\S+(?: \S+)*)/g)].flatMap(m => {
        const key = Object.keys(this.form).find(k => distance(m[1].toLowerCase(), k) <= (k.length > 4 ? 1 : 0));
        const start = m.index + m[0].length - m[2].length;
        return key ? [[row, start, start + m[2].length, this.form[key]]] : [];
      }));
    }
    read(gray, h, w, straighten = true) {
      let ink = this.inkMap(gray, h, w); const tilt = straighten ? this.findTilt(ink, h, w) : 0; if (tilt) ink = this.rotate(ink, h, w, tilt);
      const rowsum = new Array(h).fill(0), colsum = new Array(w).fill(0); for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { rowsum[y] += ink[y * w + x]; colsum[x] += ink[y * w + x]; }
      const [line, top, rows] = this.fitGrid(rowsum, 18, 40), [pitch, left, columns] = this.fitGrid(colsum, 9, 20);
      const lines = Array.from({ length: rows }, () => Array(columns).fill(" ")), weak = [], cells = [];
      for (let r = 0; r < rows; r++) for (let c = 0; c < columns; c++) {
        const patch = new Float32Array(H * W); let dark = 0;
        for (let i = 0; i < H; i++) { const y = Math.min(h - 1, Math.max(0, Math.floor(top + r * line + (i + 0.5) * line / H))); for (let j = 0; j < W; j++) { const x = Math.min(w - 1, Math.max(0, Math.floor(left + c * pitch + (j + 0.5) * pitch / W))); dark += patch[i * W + j] = ink[y * w + x]; } }
        if (dark <= 1.2) continue;
        const guess = this.classify(patch); lines[r][c] = guess[0][0]; cells.push({ r, c, patch, guess: guess.slice(0, 3) }); if (guess[0][1] < this.sure) weak.push([r, c]);
      }
      const text = lines.map(l => this.tidy(l.join("").trimEnd()));
      return { tilt, line, top, pitch, left, rows, columns, lines: text, private: this.privateCells(text), weak, cells, ink };
    }
    doubtful(page, row, start, end) {
      return page.weak.some(([r, c]) => r === row && start <= c && c < end) || /\d \d/.test(page.lines[row].slice(start, end + 3)) || !/\d\.\d/.test(page.lines[row].slice(start, end));
    }
  }
  function distance(a, b) { let row = Array.from({ length: b.length + 1 }, (_, i) => i); for (let i = 1; i <= a.length; i++) { let last = row[0]; row[0] = i; for (let j = 1; j <= b.length; j++) { const keep = row[j]; row[j] = Math.min(row[j] + 1, row[j - 1] + 1, last + (a[i - 1] !== b[j - 1])); last = keep; } } return row[b.length]; }

  // ---- pipeline: the same rules as pipeline.py, held in memory and moved one message at a time ----
  class Pipeline {
    constructor(engine, source, safe = true, batch = 50) { Object.assign(this, { engine, source, safe, batch }); this.saved = { raw: new Map(), clean: [], quarantine: [], checkpoint: 0 }; this.restart(); }
    restart() { this.at = this.saved.checkpoint; this.open(); this.crashed = false; }
    open() { this.work = this.safe ? { raw: new Map(this.saved.raw), clean: [...this.saved.clean], quarantine: [...this.saved.quarantine] } : this.saved; }
    crash() { this.crashed = true; const lost = this.at - this.saved.checkpoint; if (this.safe) this.open(); return lost; }
    get done() { return this.at >= this.source.length; }
    step() {
      if (this.done || this.crashed) return null;
      const m = this.source[this.at], [row, reason] = this.clean(m); this.work.raw.set(m.position, m);
      let fate = "clean";
      if (reason) { this.work.quarantine.push({ position: m.position, reason, m }); fate = "quarantine"; }
      else if (this.safe) { const old = this.work.clean.findIndex(r => r.record === row.record); if (old >= 0 && this.work.clean[old].version >= row.version) fate = "repeat"; else { if (old >= 0) { this.work.clean.splice(old, 1); fate = "update"; } this.work.clean.push(row); } }
      else this.work.clean.push(row);
      this.at++;
      if (this.at % this.batch === 0 || this.done) { Object.assign(this.saved, this.work, { checkpoint: this.at }); this.open(); }
      return { m, fate, reason };
    }
    clean(m) {
      if (!m.patient) return [null, "No patient"];
      const E = this.engine, [lab, score] = E.rank(m.name, 1)[0];
      if (score < 0.75 || !E.labs[lab]) return [null, "Unknown test name"];
      const [, low, high, , , conversions] = E.labs[lab], factor = conversions[m.unit.toLowerCase()] ?? 1, value = round(m.value * factor, 2);
      if (!(low <= value && value <= high)) return [null, "Impossible value"];
      return [{ record: m.record, version: m.version, patient: m.patient, lab, value, position: m.position, converted: factor !== 1 }, null];
    }
    ready() { const g = {}; for (const r of this.work.clean) (g[r.lab] ||= []).push(r.value); return Object.keys(g).sort().map(lab => ({ lab, records: g[lab].length, typical: round(median(g[lab]), 2) })); }
    repeated() { return this.work.clean.length - new Set(this.work.clean.map(r => r.record)).size; }
  }

  // ---- learning from corrections ----
  function typo(t, rng) { const spots = [...t].flatMap((c, i) => i && /[a-z]/i.test(c) ? [i] : []); if (t.length < 6 || !spots.length) return t; const i = spots[Math.floor(rng() * spots.length)], k = Math.floor(rng() * 3); if (k === 0) return t.slice(0, i) + t.slice(i + 1); if (k === 1 || i + 1 >= t.length) return t.slice(0, i) + t[i] + t.slice(i); return t.slice(0, i) + t[i + 1] + t[i] + t.slice(i + 2); }
  function parts(E, text) {
    const out = new Map(), add = (k, n) => { const h = E.hash(k); out.set(h, (out.get(h) || 0) + n); }, ws = text.toLowerCase().replaceAll("'", "").match(/[a-z0-9]+/g) || [];
    ws.forEach((w, i) => { add("w:" + w, 2); const p = `<${w}>`; for (const s of [3, 4]) for (let j = 0; j + s <= p.length; j++) add("c:" + p.slice(j, j + s), 1); if (i) add(`b:${ws[i - 1]}_${w}`, 1); });
    return [...out];
  }
  // Trains from scratch with the same contrastive loss as encoder.py. `tick` reports progress so the page stays responsive.
  async function train(E, names, related, tick, { steps = 300, temperature = 0.2, rate = 0.01, seed = 7 } = {}) {
    const rng = random(seed), D = E.dim, N = names.length, size = E.buckets * D, w = Float64Array.from({ length: size }, () => 0.05 * gauss(rng)), m = new Float64Array(size), v = new Float64Array(size), g = new Float64Array(size), seen = new Uint8Array(E.buckets), cache = new Map();
    const feats = t => { if (!cache.has(t)) cache.set(t, parts(E, t)); return cache.get(t); }, any = a => a[Math.floor(rng() * a.length)];
    const view = i => { if (rng() < 0.3) { const ws = related[i].split(" "); for (let k = ws.length - 1; k; k--) { const j = Math.floor(rng() * (k + 1)); [ws[k], ws[j]] = [ws[j], ws[k]]; } return ws.slice(0, 3).join(" "); } const n = any(names[i]); return rng() < 0.35 ? typo(n, rng) : n; };
    const encode = f => { const z = new Float64Array(D); for (const [h, n] of f) { seen[h] = 1; for (let d = 0; d < D; d++) z[d] += n * w[h * D + d]; } const len = Math.max(Math.hypot(...z), 1e-9); return [z.map(x => x / len), len]; };
    for (let step = 1; step <= steps; step++) {
      const fa = names.map((_, i) => feats(view(i))), fb = names.map((_, i) => feats(view(i))), a = fa.map(encode), b = fb.map(encode), L = new Float64Array(N * N), G = new Float64Array(N * N);
      for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) { let t = 0; for (let d = 0; d < D; d++) t += a[i][0][d] * b[j][0][d]; L[i * N + j] = Math.exp(t / temperature); }
      const rs = new Float64Array(N), cs = new Float64Array(N); for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) { rs[i] += L[i * N + j]; cs[j] += L[i * N + j]; }
      for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) G[i * N + j] = (L[i * N + j] / rs[i] + L[i * N + j] / cs[j] - (i === j ? 2 : 0)) / (2 * N * temperature);
      const push = (f, [z, len], q) => { let dot = 0; for (let d = 0; d < D; d++) dot += q[d] * z[d]; for (const [h, n] of f) for (let d = 0; d < D; d++) g[h * D + d] += n * (q[d] - dot * z[d]) / len; };
      for (let i = 0; i < N; i++) { const qa = new Float64Array(D), qb = new Float64Array(D); for (let j = 0; j < N; j++) for (let d = 0; d < D; d++) { qa[d] += G[i * N + j] * b[j][0][d]; qb[d] += G[j * N + i] * a[j][0][d]; } push(fa[i], a[i], qa); push(fb[i], b[i], qb); }
      const c1 = 1 - 0.9 ** step, c2 = 1 - 0.999 ** step;
      for (let k = 0; k < E.buckets; k++) if (seen[k]) for (let q = k * D; q < k * D + D; q++) { m[q] = 0.9 * m[q] + 0.1 * g[q]; v[q] = 0.999 * v[q] + 0.001 * g[q] * g[q]; w[q] -= rate * (m[q] / c1) / (Math.sqrt(v[q] / c2) + 1e-8); g[q] = 0; }
      if (step % 10 === 0) { tick?.(step / steps); await new Promise(r => setTimeout(r)); }
    }
    for (let k = 0; k < E.buckets; k++) if (!seen[k]) w.fill(0, k * D, k * D + D);
    return w;
  }

  // ---- treatment study ----
  const DAYS = 365;
  const hazard = (age, kidney, prior, b, effect) => 0.0011 * Math.exp(0.03 * (age - 62) + 0.7 * kidney + 0.4 * prior + Math.log(effect) * b);
  function simulate({ n = 1500, bias = 1, effect = 0.7, seed = 1 } = {}) {
    const r = random(seed), out = []; let truth = 0;
    for (let i = 0; i < n; i++) {
      const age = Math.min(95, Math.max(25, 62 + 12 * gauss(r))), kidney = +(r() < 1 / (1 + Math.exp(-(age - 70) / 12))); let prior = 0, p = r(); const stop = Math.exp(-0.8); while (p > stop) { p *= r(); prior++; }
      const sick = (age - 62) / 12 * 0.6 + (kidney - 0.35) * 1.2 + (prior - 0.8) * 0.7, b = +(r() < 1 / (1 + Math.exp(-bias * sick))), event = -Math.log(1 - r()) / hazard(age, kidney, prior, b, effect), end = Math.min(150 + 550 * r(), DAYS);
      out.push({ x: [age, kidney, prior], b, time: Math.min(event, end), happened: event <= end });
      truth += (Math.exp(-DAYS * hazard(age, kidney, prior, 0, effect)) - Math.exp(-DAYS * hazard(age, kidney, prior, 1, effect))) / n;
    }
    return { rows: out, truth };
  }
  function weights(rows, known) {
    const n = rows.length, k = known.length, mean = known.map(c => sum(rows.map(r => r.x[c])) / n), sd = known.map((c, i) => Math.max(1e-9, Math.sqrt(sum(rows.map(r => (r.x[c] - mean[i]) ** 2)) / n)));
    const Z = rows.map(r => [1, ...known.map((c, i) => (r.x[c] - mean[i]) / sd[i])]); let w = new Array(k + 1).fill(0); const P = z => 1 / (1 + Math.exp(-sum(z.map((v, i) => v * w[i]))));
    for (let s = 0; s < 8; s++) { const A = w.map((_, i) => w.map((_, j) => i === j ? 1e-6 : 0)), g = w.map(() => 0); Z.forEach((z, q) => { const p = P(z), e = rows[q].b - p; for (let i = 0; i <= k; i++) { g[i] += z[i] * e; for (let j = 0; j <= k; j++) A[i][j] += p * (1 - p) * z[i] * z[j]; } }); const d = solve(A, g); w = w.map((v, i) => v + d[i]); }
    const share = sum(rows.map(r => r.b)) / n;
    return Z.map((z, i) => { const p = Math.min(0.97, Math.max(0.03, P(z))); return rows[i].b ? share / p : (1 - share) / (1 - p); });
  }
  function solve(A, b) { const n = b.length, M = A.map((r, i) => [...r, b[i]]); for (let i = 0; i < n; i++) { let p = i; for (let r = i + 1; r < n; r++) if (Math.abs(M[r][i]) > Math.abs(M[p][i])) p = r; [M[i], M[p]] = [M[p], M[i]]; for (let r = 0; r < n; r++) if (r !== i) { const f = M[r][i] / M[i][i]; for (let c = i; c <= n; c++) M[r][c] -= f * M[i][c]; } } return M.map((r, i) => r[n] / r[i]); }
  function survival(rows, w, b) { const g = rows.map((r, i) => [r.time, r.happened, w[i], r.b]).filter(r => r[3] === b).sort((x, y) => x[0] - y[0]); let risk = sum(g.map(r => r[2])), s = 1; const out = [[0, 1]]; for (const [t, d, q] of g) { if (d) { s *= 1 - q / risk; out.push([t, s]); } risk -= q; } out.push([DAYS, s]); return out; }
  const change = (rows, w) => survival(rows, w, 0).at(-1)[1] - survival(rows, w, 1).at(-1)[1];
  function imbalance(rows, w) { return [0, 1, 2].map(c => { const m = [0, 1].map(b => { let a = 0, t = 0; rows.forEach((r, i) => { if (r.b === b) { a += w[i] * r.x[c]; t += w[i]; } }); return a / t; }), v = [0, 1].map(b => { const q = rows.filter(r => r.b === b).map(r => r.x[c]), u = sum(q) / q.length; return sum(q.map(x => (x - u) ** 2)) / q.length; }); return (m[1] - m[0]) / Math.sqrt((v[0] + v[1]) / 2); }); }
  function interval(rows, known, rounds = 60, seed = 5) { const r = random(seed), out = []; for (let k = 0; k < rounds; k++) { const pick = rows.map(() => rows[Math.floor(r() * rows.length)]); out.push(change(pick, weights(pick, known))); } out.sort((a, b) => a - b); return [out[Math.floor(rounds * 0.025)], out[Math.ceil(rounds * 0.975) - 1]]; }

  // ---- slow change in feeds ----
  const creep = (records, site, lab, day, size = 0.2, days = 5) => records.map(r => r.site === site && r.lab === lab && r.day > day - days && r.day <= day ? { ...r, value: round(r.value * (1 + size * (r.day - day + days) / days), 2) } : r);
  function checkTrend(records, day, days = 5) {
    const g = new Map(); for (const r of records) if (r.day <= day && r.value > 0) { const k = r.site + "|" + r.lab; if (!g.has(k)) g.set(k, {}); (g.get(k)[r.day] ||= []).push(r.value); }
    return [...g.keys()].sort().flatMap(k => { const [site, lab] = k.split("|"), logs = Object.entries(g.get(k)).map(([d, v]) => [+d, Math.log(median(v))]), before = logs.filter(l => l[0] <= day - days).map(l => l[1]), recent = logs.filter(l => l[0] > day - days).map(l => l[1]);
      if (before.length < 7 || recent.length < days - 1) return [];
      const centre = sum(before) / before.length, spread = Math.sqrt(sum(before.map(v => (v - centre) ** 2)) / (before.length - 1)), jump = sum(recent) / recent.length - centre, z = jump / (Math.max(spread, 0.01) * Math.sqrt(1 / recent.length + 1 / before.length));
      const pct = Math.round(100 * (Math.exp(jump) - 1)); return Math.abs(z) > 3.2 ? [{ site, lab, kind: "trend", severity: 2, detail: `The last ${days} days average ${pct > 0 ? "+" : ""}${pct}% against the ${before.length} days before.` }] : []; });
  }
  const Advanced = { Reader, Pipeline, distance, typo, train, simulate, weights, survival, change, imbalance, interval, creep, checkTrend, random };
  root.Advanced = Advanced;
  if (typeof module !== "undefined") module.exports = Advanced;
})(typeof window !== "undefined" ? window : globalThis);
