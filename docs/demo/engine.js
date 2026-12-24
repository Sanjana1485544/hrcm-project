// Browser port of clinical_ai/engine.py and clinical_ai/quality.py.
// tests/test_parity.py checks that both give the same answers.
(function (root) {
  const SCOPE_END = /[.;:\n]|\b(but|however|with|who|reports|presents|plan|(?<!not )(?<!not currently )taking|(?<!not )currently)\b/g;
  const PRIVATE = [
    ["email", /[\w.+-]+@[\w-]+\.[\w.]+/g],
    ["phone", /(?<!\w)\+?\d[\d -]{8,}\d/g],
    ["record number", /\b(?:MRN|UHID)[:# ]*\d+/gi],
    ["date", /\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b/g],
    ["name", /\b(?:Mr|Mrs|Ms|Dr)\.? [A-Z][a-z]+(?: [A-Z][a-z]+)?/g],
  ];
  const round = (x, d) => Math.round(x * 10 ** d) / 10 ** d;
  const words = t => [...t.toLowerCase().replaceAll("'", " ").matchAll(/[a-z0-9]+/g)].map(m => [m[0], m.index, m.index + m[0].length]);

  class Engine {
    constructor(model) {
      Object.assign(this, model);
      const raw = atob(model.weights);
      this.w = new Int8Array(raw.length);
      for (let i = 0; i < raw.length; i++) this.w[i] = raw.charCodeAt(i);
      this.stop = new Set(model.stop); this.generic = new Set(model.generic); this.inner = new Set(model.inner);
      this.byId = Object.fromEntries(model.concepts.map(c => [c.id, c]));
      this.rows = []; this.exact = new Map(); this.taught = [];
      for (const c of model.concepts) for (const n of [c.label, ...c.names]) this.addName(n, c.id);
    }
    key(t) { return words(t).map(w => w[0]).join(" "); }
    addName(name, id) {
      this.rows.push({ name, id, v: this.encode(name) });
      const k = this.key(name);
      if (!this.exact.has(k)) this.exact.set(k, id);
    }
    // A person confirmed what a phrase means. It works straight away, with no retraining.
    teach(phrase, id) { this.exact.set(this.key(phrase), id); this.rows.push({ name: phrase, id, v: this.encode(phrase), taught: true }); this.taught.push({ phrase, id }); }
    forget() {
      this.rows = this.rows.filter(r => !r.taught);
      for (const t of this.taught) this.exact.delete(this.key(t.phrase));
      this.taught = [];
    }
    hash(t) {
      let v = 2166136261;
      for (let i = 0; i < t.length; i++) v = Math.imul(v ^ t.charCodeAt(i), 16777619) >>> 0;
      return v % this.buckets;
    }
    encode(text) {
      const ws = text.toLowerCase().replaceAll("'", "").match(/[a-z0-9]+/g) || [], z = new Float64Array(this.dim);
      const add = (key, n) => { const o = this.hash(key) * this.dim; for (let d = 0; d < this.dim; d++) z[d] += n * this.w[o + d]; };
      ws.forEach((w, i) => {
        add("w:" + w, 2);
        const p = `<${w}>`;
        for (const s of [3, 4]) for (let j = 0; j + s <= p.length; j++) add("c:" + p.slice(j, j + s), 1);
        if (i) add(`b:${ws[i - 1]}_${w}`, 1);
      });
      const n = Math.max(Math.hypot(...z), 1e-9);
      return z.map(x => x / n);
    }
    rank(phrase, limit = 3) {
      const q = this.encode(phrase), best = new Map();
      for (const r of this.rows) {
        let s = 0;
        for (let d = 0; d < this.dim; d++) s += r.v[d] * q[d];
        if (s > (best.get(r.id) ?? -1)) best.set(r.id, s);
      }
      const e = this.exact.get(this.key(phrase));
      if (e) best.set(e, 1);
      return [...best].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).slice(0, limit);
    }
    link(text, { classes = true } = {}) {
      const f = words(text), options = [];
      for (let i = 0; i < f.length; i++) for (let n = 1; n < 6; n++) {
        const win = f.slice(i, i + n);
        if (win.length < n || /[.;:,\n]/.test(text.slice(win[0][1], win.at(-1)[2]))) break;
        const phrase = win.map(w => w[0]).join(" "), hit = this.exact.get(phrase), last = win.at(-1)[0];
        if (hit) { options.push([1 + 0.04 * n, i, n, hit, 1]); continue; }
        if (this.stop.has(win[0][0]) || (this.stop.has(last) && last !== "level" && last !== "high")) continue;
        if (win.some(w => this.stop.has(w[0]) && !this.inner.has(w[0])) || phrase.length < 4 || /^\d+$/.test(last) || win.some(w => /^\d{2,}$/.test(w[0]))) continue;
        if (n === 1 && (this.generic.has(phrase) || this.stop.has(phrase))) continue;
        const [id, score] = this.rank(phrase, 1)[0];
        if (this.byId[id].kind === "class" && !classes) continue;
        if (score >= this.sure) options.push([score + 0.04 * n, i, n, id, score]);
      }
      options.sort((a, b) => b[0] - a[0] || a[1] - b[1] || a[2] - b[2]);
      const used = new Set(), out = [];
      for (const [, i, n, id, score] of options) {
        const span = Array.from({ length: n }, (_, k) => i + k);
        if (span.some(k => used.has(k))) continue;
        span.forEach(k => used.add(k));
        const start = f[i][1], end = f[i + n - 1][2];
        out.push({ concept: id, score: round(score, 3), start, end, text: text.slice(start, end) });
      }
      return out.sort((a, b) => a.start - b.start);
    }
    negated(text, start) {
      const before = text.slice(0, start).toLowerCase();
      let from = 0;
      for (const m of before.matchAll(SCOPE_END)) from = m.index + m[0].length;
      return this.negators.some(c => new RegExp(`\\b${c}\\b`).test(before.slice(from)));
    }
    readNote(text) {
      const family = [...text.matchAll(/family history[^.]*\.?/gi)].map(m => [m.index, m.index + m[0].length]);
      const facts = this.link(text, { classes: false }).map(m => {
        const kind = this.byId[m.concept].kind;
        const status = family.some(([a, b]) => a <= m.start && m.start < b) ? "family" : this.negated(text, m.start) ? "absent" : "present";
        return { ...m, kind, status, ...(kind === "lab" ? this.labValue(m.concept, text.slice(m.end)) : {}) };
      });
      const hidden = PRIVATE.flatMap(([type, p]) => [...text.matchAll(p)].map(m => ({ type, start: m.index, end: m.index + m[0].length })));
      return { facts, private: hidden };
    }
    labValue(id, rest) {
      const m = rest.match(/^\s*(?:level|of|is|was|at|:|=)*\s*(\d+(?:\.\d+)?)\s*(%|[a-zµ]+\/[a-z]+)?/i);
      if (!m) return {};
      const [unit, low, high, , , conversions] = this.labs[id];
      const factor = conversions[(m[2] || unit).replace("µ", "u").toLowerCase()] ?? 1, value = round(parseFloat(m[1]) * factor, 2);
      return { raw: m[0].trim(), value, unit, converted: factor !== 1, plausible: low <= value && value <= high };
    }
    understand(question) {
      let text = question.toLowerCase();
      const rules = [], unsure = [];
      const blank = (a, b) => { text = text.slice(0, a) + " ".repeat(b - a) + text.slice(b); };
      for (const m of this.link(text).reverse()) {
        if (this.byId[m.concept].kind !== "lab") continue;
        const after = text.slice(m.end).match(new RegExp(`^\\s*(?:level|is|of)?\\s*(?:(${this.over})|(${this.under}))\\s*(\\d+(?:\\.\\d+)?)\\s*%?`));
        const before = text.slice(0, m.start).match(/(high|elevated|raised|abnormal|low|reduced)\s*$/);
        const [, , , lowCut, highCut] = this.labs[m.concept];
        if (after) {
          rules.push({ type: "lab", concept: m.concept, op: after[1] ? ">" : "<", value: parseFloat(after[3]) });
          blank(m.start, m.end + after[0].length);
        } else if (before) {
          const isLow = before[1] === "low" || before[1] === "reduced";
          rules.push({ type: "lab", concept: m.concept, op: isLow ? "<" : ">", value: isLow ? lowCut : highCut });
          blank(before.index, m.end);
        }
      }
      const take = (pattern, use) => { const m = text.match(pattern); if (m) { use(m); blank(m.index, m.index + m[0].length); } };
      take(/between (\d{1,3}) (?:and|to) (\d{1,3})/, m => rules.push({ type: "age", op: ">", value: +m[1] - 1 }, { type: "age", op: "<", value: +m[2] + 1 }));
      for (const [op, p] of [[">", this.over], ["<", this.under]])
        take(new RegExp(`(?:aged?\\s*)?${p}\\s*(\\d{1,3})(?:\\s*(?:years?|yrs?)(?: old)?)?`), m => rules.push({ type: "age", op, value: +m[1] }));
      take(/\b(kids?|child|children|minors?)\b/, () => rules.push({ type: "age", op: "<", value: 18 }));
      take(/\b(elderly|seniors?)\b/, () => rules.push({ type: "age", op: ">", value: 64 }));
      take(/\b(women|woman|females?|ladies)\b/, () => rules.push({ type: "gender", value: "Female" }));
      take(/\b(men|man|males?)\b/, () => rules.push({ type: "gender", value: "Male" }));
      let masked = text;
      for (const m of this.link(text)) {
        rules.push({ type: "concept", concept: m.concept, exclude: this.negated(text, m.start), text: m.text, score: m.score });
        masked = masked.slice(0, m.start) + "|".repeat(m.end - m.start) + masked.slice(m.end);
      }
      for (const run of masked.matchAll(/[a-z][a-z0-9' -]*/g)) {
        const kept = words(run[0]).map(w => w[0]).filter(w => !this.stop.has(w));
        if (kept.length === 1 && this.generic.has(kept[0]) && rules.some(r => r.type === "concept")) continue;
        if (kept.length && kept.join("").length > 2)
          unsure.push({ text: kept.join(" "), options: this.rank(kept.join(" ")).filter(o => o[1] >= 0.2).map(([concept, s]) => ({ concept, score: round(s, 3) })) });
      }
      const order = { concept: 0, lab: 1, age: 2, gender: 3 };
      rules.sort((a, b) => order[a.type] - order[b.type] || !!a.exclude - !!b.exclude);
      return { rules, unsure };
    }
    matches(r, p) {
      if (r.type === "gender") return p.gender === r.value;
      if (r.type === "age") return r.op === ">" ? p.age > r.value : p.age < r.value;
      if (r.type === "lab") { const v = p.labs[r.concept]; return v != null && (r.op === ">" ? v > r.value : v < r.value); }
      return [r.concept, ...(this.children[r.concept] || [])].some(c => p.present.includes(c)) !== r.exclude;
    }
    // ---- claim risk ----
    claimRisk(c) {
      const m = this.claims, x = { log_claim_amount: Math.log1p(c.amount), patient_age: c.age, has_pre_auth: c.preAuth ? 1 : 0 };
      const parts = Object.entries(m.numeric).map(([k, n]) => [k, n.weight * (x[k] - n.mean) / n.scale]);
      // Show each category against the average claim, so the reasons share one baseline.
      let base = m.intercept;
      for (const [k, v] of [["hospital_type", c.hospital], ["provider", c.insurer]]) { parts.push([k, m.categorical[k][v] - m.average[k]]); base += m.average[k]; }
      const score = base + parts.reduce((s, p) => s + p[1], 0);
      return { risk: 1 / (1 + Math.exp(score)), parts: parts.map(([k, v]) => [k, -v]) };
    }
    // ---- feed monitor ----
    makeFeed(seed = 1, days = 21, perDay = 25) {
      const rng = random(seed), out = [];
      for (let day = 0; day < days; day++) for (const site of this.sites) for (const [lab, [typical, spread]] of Object.entries(this.feedLabs)) {
        const n = Math.max(5, Math.round(perDay + gauss(rng) * Math.sqrt(perDay)));
        for (let i = 0; i < n; i++) out.push({ id: out.length + 1, day, site, lab, value: round(typical * Math.exp(spread * gauss(rng)), 2) });
      }
      return out;
    }
    breakFeed(records, fault, site, lab, day, seed = 1) {
      const rng = random(seed), out = [];
      for (const r0 of records) {
        const r = { ...r0 };
        if (r.site !== site || r.lab !== lab || r.day !== day) { out.push(r); continue; }
        if (fault === "missing") continue;
        if (fault === "units") r.value = round(r.value / Object.values(this.feedLabs[lab][3])[0], 2);
        if (fault === "renamed") { r.result_value = r.value; r.value = null; }
        if (fault === "impossible" && rng() < 0.15) r.value = rng() < 0.5 ? -1 : 99999;
        if (fault === "drift") r.value = round(r.value * 1.2, 2);
        out.push(r);
        if (fault === "duplicate" && rng() < 0.4) out.push({ ...r });
      }
      return out;
    }
    checkFeed(records, day) {
      const groups = new Map(), alerts = [];
      for (const r of records) if (r.day <= day) {
        const k = r.site + "|" + r.lab;
        if (!groups.has(k)) groups.set(k, new Map());
        const g = groups.get(k);
        if (!g.has(r.day)) g.set(r.day, []);
        g.get(r.day).push(r);
      }
      for (const k of [...groups.keys()].sort()) {
        const [site, lab] = k.split("|"), g = groups.get(k), today = g.get(day) || [];
        const past = [...g.keys()].filter(d => d < day).sort((a, b) => a - b).map(d => g.get(d)), usual = median(past.map(p => p.length));
        const alert = (kind, severity, detail) => alerts.push({ site, lab, kind, severity, detail });
        if (!today.length) { alert("missing", 3, `No records arrived. This feed usually sends about ${usual} a day.`); continue; }
        const repeats = today.length - new Set(today.map(r => r.id)).size;
        if (repeats) alert("duplicate", 2, `${repeats} records arrived more than once.`);
        if (today.length - repeats < 0.4 * usual) alert("missing", 3, `Only ${today.length - repeats} records arrived, against about ${usual} a day.`);
        const empty = today.filter(r => r.value == null);
        if (empty.length > 0.05 * today.length) {
          const extra = [...new Set(empty.flatMap(Object.keys))].filter(x => !["id", "day", "site", "lab", "value"].includes(x)).sort();
          alert("renamed", 3, `${empty.length} records have no value.` + (extra.length ? ` The numbers look to be in a new field, '${extra[0]}'.` : ""));
        }
        const values = today.map(r => r.value).filter(v => v != null);
        if (values.length < 5) continue;
        const [low, high] = this.feedLabs[lab][2], good = values.filter(v => low <= v && v <= high);
        const daily = past.map(p => Math.log(median(p.map(r => r.value)))), centre = median(daily);
        const wobble = Math.max(0.02, 1.4826 * median(daily.map(d => Math.abs(d - centre))));
        const now = median(values.filter(v => v > 0)), jump = Math.log(now) - centre;
        const unit = Object.entries(this.feedLabs[lab][3]).find(([, f]) => Math.abs(jump + Math.log(f)) < 0.25);
        if (unit) { alert("units", 3, `Values look like ${unit[0]}. Typical value moved from ${Math.exp(centre).toFixed(1)} to ${now.toFixed(1)}.`); continue; }
        if (good.length < values.length) alert("impossible", 3, `${values.length - good.length} values are outside ${low} to ${high}.`);
        if (good.length >= 5) {
          const move = Math.log(median(good)) - centre;
          if (Math.abs(move) > Math.max(4 * wobble, 0.1)) {
            const pct = Math.round(100 * (Math.exp(move) - 1));
            alert("drift", 1, `Typical value moved ${pct > 0 ? "+" : ""}${pct}% from the usual ${Math.exp(centre).toFixed(1)}.`);
          }
        }
      }
      return alerts.sort((a, b) => b.severity - a.severity || (a.site + a.lab < b.site + b.lab ? -1 : 1));
    }
  }
  const median = a => { const s = [...a].sort((x, y) => x - y), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
  const random = seed => () => { seed = (seed + 0x6D2B79F5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const gauss = rng => Math.sqrt(-2 * Math.log(1 - rng())) * Math.cos(2 * Math.PI * rng());
  root.ClinicalEngine = Engine;
  if (typeof module !== "undefined") module.exports = Engine;
})(typeof window !== "undefined" ? window : globalThis);
