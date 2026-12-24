// Screens for scans, teaching, treatments and the pipeline. Models live in engine.js and advanced.js.
(function () {
  const $ = i => document.getElementById(i), A = Advanced, INK = "#15251f";
  let C, drawn = {};
  const slider = (id, name, min, max, step, value) => `<label><span>${name} <output id="${id}o"></output></span><input type="range" id="${id}" min="${min}" max="${max}" step="${step}" value="${value}"></label>`;
  const tick = (id, name, on) => `<label class="row" style="flex-wrap:nowrap;font-weight:500"><input type="checkbox" id="${id}" ${on ? "checked" : ""}>${name}</label>`;

  // ---- Scans ----
  const scan = { seed: 1 };
  const LABS = { a1c: ["HbA1c", "%", 5, 11], glucose: ["Blood glucose", "mg/dL", 70, 260], creat: ["Creatinine", "mg/dL", .6, 4], hgb: ["Hemoglobin", "g/dL", 8, 16], ldl: ["LDL cholesterol", "mg/dL", 70, 190], potassium: ["Potassium", "mmol/L", 3.2, 5.8], tsh: ["TSH", "mIU/L", .5, 12] };
  function newReport() {
    const r = A.random(scan.seed * 97), any = a => a[Math.floor(r() * a.length)], int = (a, b) => a + Math.floor(r() * (b - a + 1)), people = ["Asha Rao", "Vikram Nair", "Meera Joshi", "Rahul Das", "Fatima Khan", "Joseph Thomas"], two = n => String(n).padStart(2, "0");
    const left = Object.keys(LABS), pick = Array.from({ length: 5 }, () => left.splice(Math.floor(r() * left.length), 1)[0]);
    scan.labs = Object.fromEntries(pick.map(k => [k, Math.round(10 * (LABS[k][2] + r() * (LABS[k][3] - LABS[k][2]))) / 10]));
    scan.lines = ["CITY HOSPITAL - LABORATORY REPORT", "", `Patient: ${any(people)}`, `UHID: ${int(100000, 999999)}`, `DOB: ${two(int(1, 28))}/${two(int(1, 12))}/${int(1940, 2005)}`, `Phone: +91 00000 ${int(10000, 99999)}`, `Doctor: Dr. ${any(people).split(" ")[1]}`, "", "Test                Result",
      ...pick.map(k => LABS[k][0].padEnd(20) + scan.labs[k].toFixed(1) + " " + LABS[k][1]), "", "Notes: Known type 2 diabetes and", "hypertension. Denies chest pain.", "Taking metformin, amlodipine."];
  }
  function drawScan() {
    const v = id => +$(id).value, w = 630, h = 648, plain = document.createElement("canvas"); plain.width = w; plain.height = h;
    const p = plain.getContext("2d", { willReadFrequently: true }); p.fillStyle = "#f5f5f5"; p.fillRect(0, 0, w, h); p.save(); p.translate(w / 2, h / 2); p.rotate(v("tilt") * Math.PI / 180); p.translate(-w / 2, -h / 2);
    if (v("blur")) p.filter = `blur(${v("blur")}px)`; p.fillStyle = "#1e1e1e"; p.font = '600 22px "Courier New","Liberation Mono","DejaVu Sans Mono",monospace'; p.textBaseline = "top"; scan.lines.forEach((t, i) => p.fillText(t, 50, 52 + 30 * i)); p.restore();
    const d = p.getImageData(0, 0, w, h), gray = new Uint8Array(w * h), r = A.random(scan.seed + 11), stain = $("stain").checked;
    for (let i = 0; i < gray.length; i++) { const x = i % w, y = (i - x) / w; let g = d.data[4 * i] * (1 - v("shadow") * x / w); if (stain) { const q = Math.hypot(y - .55 * h, x - .6 * w) / (.16 * w); g *= 1 - .22 * Math.exp(-(((q - 1) * 7) ** 2)) - (q < 1 ? .07 : 0); } if (v("noise")) g += v("noise") * (r() + r() + r() + r() - 2) * 1.73; gray[i] = Math.max(0, Math.min(255, g)); d.data[4 * i] = gray[i]; d.data[4 * i + 1] = gray[i] * .985; d.data[4 * i + 2] = gray[i] * .95; }
    const c = $("page"); c.width = w; c.height = h; c.getContext("2d").putImageData(d, 0, 0);
    let out; try { out = C.reader.read(gray, h, w); } catch { $("scanstats").innerHTML = "<p>This page is too damaged to read.</p>"; return; }
    scan.out = out; paintRead();
    const joined = out.lines.join("\n"), flat = l => l.map(t => t.trim().split(/\s+/).join(" ")).join("\n").trim(), truth = flat(scan.lines), right = Math.max(0, 1 - A.distance(flat(out.lines), truth) / truth.length);
    $("scanstats").innerHTML = [[`${Math.abs(out.tilt).toFixed(1)}°`, "tilt found and corrected"], [C.pct(right), "of characters right"], [`${Math.min(5, out.private.length)} of 5`, "identifiers hidden"]].map(([a, b]) => `<span><b>${a}</b>${b}</span>`).join("");
    const facts = C.E.readNote(joined).facts, place = at => { for (let i = 0; i < out.lines.length; i++) { if (at <= out.lines[i].length) return [i, at]; at -= out.lines[i].length + 1; } return [0, 0]; };
    $("scanfacts").innerHTML = facts.map(f => { let value = "", check = f.status === "absent" ? "Denied" : f.score < 1 ? `${C.pct(f.score)} match` : "Known name"; if (f.kind === "lab") { const [row, col] = place(f.end); value = f.value == null ? "" : `${f.value} ${f.unit}`; check = f.value == null || !f.plausible || C.reader.doubtful(out, row, col, col + 22) ? `<b style="color:var(--bad)">A person should check this</b>` : "Read clearly"; }
      return `<tr><td data-l="Written as"><mark style="--c:${C.colour(f.concept)}">${C.esc(f.text)}</mark></td><td data-l="Concept">${C.esc(C.label(f.concept))}</td><td data-l="Value">${C.esc(value)}</td><td data-l="Check">${check}</td></tr>`; }).join("");
    ["tilt", "blur", "noise", "shadow"].forEach(k => $(k + "o").textContent = k === "tilt" ? v(k) + "°" : k === "shadow" ? C.pct(v(k)) : v(k));
  }
  function paintRead(pick) {
    const o = scan.out, w = 630, h = 648, c = $("read"); c.width = w; c.height = h; const x = c.getContext("2d"), d = x.createImageData(w, h);
    for (let i = 0; i < o.ink.length; i++) { d.data[4 * i] = d.data[4 * i + 1] = d.data[4 * i + 2] = 255 * (1 - o.ink[i]); d.data[4 * i + 3] = 255; } x.putImageData(d, 0, 0);
    x.strokeStyle = "#0a654955"; for (const q of o.cells) x.strokeRect(o.left + q.c * o.pitch, o.top + q.r * o.line, o.pitch, o.line);
    x.fillStyle = "#b3301b44"; for (const [r, q] of o.weak) x.fillRect(o.left + q * o.pitch, o.top + r * o.line, o.pitch, o.line);
    x.fillStyle = INK; for (const [r, a, b] of o.private) x.fillRect(o.left + a * o.pitch - 2, o.top + r * o.line + 1, (b - a) * o.pitch + 4, o.line - 2);
    if (pick) { x.strokeStyle = "#b3301b"; x.lineWidth = 3; x.strokeRect(o.left + pick.c * o.pitch, o.top + pick.r * o.line, o.pitch, o.line); }
  }
  function zoom(e) {
    const o = scan.out, b = $("read").getBoundingClientRect(), x = (e.clientX - b.left) * 630 / b.width, y = (e.clientY - b.top) * 648 / b.height, c = Math.floor((x - o.left) / o.pitch), r = Math.floor((y - o.top) / o.line);
    const cell = o.cells.find(q => q.r === r && q.c === c); if (!cell) return;
    if (o.private.some(([pr, a, z]) => pr === r && a <= c && c < z)) { $("zoom").innerHTML = "This character is hidden because it identifies the patient."; return; }
    paintRead(cell); $("zoom").innerHTML = `<canvas id="tiny" width="16" height="24"></canvas><div style="flex:1;max-width:460px">${cell.guess.map(([ch, p]) => C.bar(ch === " " ? "blank" : ch, p, C.pct(p, p > .995 || p < .005 ? 1 : 0))).join("")}</div>`;
    const t = $("tiny").getContext("2d"), d = t.createImageData(16, 24); cell.patch.forEach((v, i) => { d.data[4 * i] = d.data[4 * i + 1] = d.data[4 * i + 2] = 255 * (1 - v); d.data[4 * i + 3] = 255; }); t.putImageData(d, 0, 0);
  }

  // ---- Teach ----
  const teach = {};
  function queue() {
    const E = C.E; teach.items = C.extra.newNames.map(([name, truth]) => { const r = E.rank(name, 4); return { name, truth, r, wrong: r[0][0] !== truth, unsure: -(r[0][1] - r[1][1]) - r[0][1] }; }).sort((a, b) => b.unsure - a.unsure);
    teach.total = teach.items.filter(i => i.wrong).length; teach.done = []; teach.at = 0; teach.found = 0;
  }
  function drawTeach(say = "") {
    const i = teach.items[teach.at], E = C.E;
    $("card").innerHTML = i ? `${say ? `<p style="margin-bottom:16px"><b>${say}</b></p>` : ""}<p class="soft">What does this mean?</p><div class="term">${C.esc(i.name)}</div><div class="row">${i.r.map(([id, s]) => `<button data-answer="${id}">${C.esc(C.label(id))} <span class="soft">${C.pct(Math.max(0, s))}</span></button>`).join("")}<select id="other" aria-label="Another concept"><option value="">Something else…</option>${E.concepts.map(c => `<option value="${c.id}">${C.esc(c.label)}</option>`).join("")}</select></div>` : `<p><b>All 177 terms are checked.</b></p>`;
    $("foundnote").textContent = `${teach.found} of ${teach.total} found after checking ${teach.at} terms. Random checking would find about ${(teach.total * teach.at / teach.items.length).toFixed(1)}.`;
    const s = $("learn"), w = s.clientWidth || 400, h = 240, X = k => 34 + (w - 50) * k / teach.items.length, Y = v => h - 34 - (h - 60) * v / Math.max(1, teach.total); let f = 0;
    const path = "M" + [[0, 0], ...teach.done.map((d, k) => [k + 1, f += d])].map(([a, b]) => `${X(a)},${Y(b)}`).join("L");
    s.innerHTML = `<line x1="34" x2="${w - 16}" y1="${Y(0)}" y2="${Y(0)}" stroke="var(--line)"/><path d="M${X(0)},${Y(0)}L${X(teach.items.length)},${Y(teach.total)}" stroke="var(--soft)" stroke-dasharray="5 5" fill="none"/><path d="${path}" stroke="var(--link)" stroke-width="3" fill="none"/><circle cx="${X(teach.at)}" cy="${Y(teach.found)}" r="6" fill="var(--link)"/><text x="${X(teach.items.length) - 6}" y="${Y(teach.total * .72)}" text-anchor="end">Random order</text><text x="34" y="${h - 10}">0</text><text x="${w - 16}" y="${h - 10}" text-anchor="end">177 terms checked</text><text x="6" y="${Y(teach.total) + 4}">${teach.total}</text><text x="12" y="${Y(0) + 4}">0</text>`;
  }
  function answer(id, quiet) {
    const i = teach.items[teach.at]; if (!i) return; C.E.teach(i.name, id); teach.done.push(+i.wrong); teach.found += +i.wrong; teach.at++;
    if (!quiet) { drawTeach(id !== i.truth ? `The answer key says “${C.esc(i.name)}” is ${C.esc(C.label(i.truth))}. Your answer was saved.` : i.wrong ? "You fixed a mistake the model would have made." : "The model had this one right."); C.refresh(); }
  }
  async function retrain() {
    const E = C.E, taught = E.taught.slice(); if (!taught.length) { $("trainout").innerHTML = "<p>Teach it at least one term first.</p>"; return; }
    if (teach.busy) return; teach.busy = true; const rng = A.random(9), wrongly = taught.flatMap(t => t.phrase.length < 6 ? [] : [0, 1, 2].map(() => [A.typo(t.phrase, rng), t.id])), told = new Set(taught.map(t => t.phrase)), rest = C.extra.newNames.filter(n => !told.has(n[0]));
    const score = (list, use) => { if (!list.length) return null; const all = E.rows; if (!use) E.rows = all.filter(r => !r.taught); const v = list.filter(([n, id]) => E.rank(n, 1)[0][0] === id).length / list.length; E.rows = all; return v; };
    const before = [score(wrongly, false), score(rest, false)]; $("trainout").innerHTML = `<p>Training from scratch in your browser…</p><progress id="prog" max="1" value="0"></progress>`;
    const names = E.concepts.map(c => [c.label, ...c.names, ...taught.filter(t => t.id === c.id).map(t => t.phrase)]);
    teach.original ||= E.w; const w = await A.train(E, names, C.extra.related, v => { $("prog").value = v; }); E.w = w; for (const r of E.rows) r.v = E.encode(r.name);
    const after = [score(wrongly, true), score(rest, true)], pair = (t, i) => after[i] == null ? "" : `<h3 style="margin:14px 0 4px">${t}</h3>${C.bar("Before", before[i], C.pct(before[i]))}${C.bar("After", after[i], C.pct(after[i]))}`;
    $("trainout").innerHTML = pair("Misspellings of the terms you taught", 0) + pair("Terms nobody taught", 1) + `<p class="soft small" style="margin-top:10px">Teaching helps the terms you teach. It does little for unrelated ones, and that score can move either way between runs.</p>`; teach.busy = false; C.refresh();
  }

  // ---- Treatments ----
  const treat = { adjusted: true };
  function drawTreat(fresh = true) {
    const bias = +$("bias").value, effect = +$("effect").value, all = !$("hide").checked; $("biaso").textContent = bias ? bias.toFixed(1) : "none"; $("effecto").textContent = effect === 1 ? "no effect" : `${Math.round(Math.abs(1 - effect) * 100)}% ${effect < 1 ? "lower" : "higher"} risk`;
    if (fresh) { const d = A.simulate({ bias, effect, seed: 3 }), known = all ? [0, 1, 2] : [0], one = d.rows.map(() => 1), w = A.weights(d.rows, known); Object.assign(treat, { d, one, w, simple: A.change(d.rows, one), adj: A.change(d.rows, w), ci: A.interval(d.rows, known), b0: A.imbalance(d.rows, one), b1: A.imbalance(d.rows, w) }); }
    const t = treat, pts = v => `${v > 0 ? "+" : "−"}${Math.abs(100 * v).toFixed(1)} pts`, misled = Math.sign(t.simple) !== Math.sign(t.d.truth) && Math.abs(t.d.truth) > .01 && Math.abs(t.simple) > .01;
    $("treattitle").textContent = misled ? `The obvious comparison says Drug B is ${t.simple > 0 ? "worse" : "better"}. It isn’t.` : "Does Drug B prevent readmission?";
    $("treatresult").innerHTML = [["Obvious comparison", t.simple, "Just compares the two groups"], ["After matching sickness", t.adj, `Likely range ${pts(t.ci[0])} to ${pts(t.ci[1])}`], ["True effect", t.d.truth, "Known only because this is a simulation"]].map(([n, v, s]) => `<div>${n}<b>${pts(v)}</b><span class="soft small">${s}</span></div>`).join("");
    const names = ["Age", "Kidney disease", "Earlier admissions"], b = t.adjusted ? t.b1 : t.b0; $("balance").innerHTML = names.map((n, i) => C.bar(n, Math.min(1, Math.abs(b[i])), Math.abs(b[i]).toFixed(2))).join("");
    const inside = t.ci[0] <= t.d.truth && t.d.truth <= t.ci[1]; $("treatnote").textContent = !all ? "Kidney disease and earlier admissions are hidden from the method, so it cannot correct for them. Real studies always carry this risk." : inside ? "The groups are reweighted so sickness is balanced, and the likely range now contains the true effect." : "The true effect falls just outside the likely range here. A 95% range should miss about 1 time in 20.";
    $("showsimple").classList.toggle("main", !t.adjusted); $("showadjusted").classList.toggle("main", t.adjusted);
    const s = $("curve"), W = s.clientWidth || 600, H = 300, X = d => 44 + (W - 130) * d / 365, Y = v => 16 + (H - 56) * (1 - v), w = t.adjusted ? t.w : t.one, curves = [0, 1].map(g => A.survival(t.d.rows, w, g)), ends = curves.map(c => c.at(-1)[1]); let ys = ends.map(Y); if (Math.abs(ys[0] - ys[1]) < 18) { const m = (ys[0] + ys[1]) / 2, up = ends[0] >= ends[1] ? 0 : 1; ys[up] = m - 9; ys[1 - up] = m + 9; }
    s.innerHTML = [0, .25, .5, .75, 1].map(v => `<line x1="44" x2="${X(365)}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="38" y="${Y(v) + 4}" text-anchor="end">${100 * v}%</text>`).join("") + curves.map((c, g) => `<path fill="none" stroke-width="3" stroke="${g ? "var(--link)" : "var(--other)"}" d="${c.map(([d, v], i) => i ? `H${X(d).toFixed(1)}V${Y(v).toFixed(1)}` : `M${X(d)},${Y(v)}`).join("")}"/><text x="${X(365) + 8}" y="${ys[g] + 4}" font-weight="600">Drug ${"AB"[g]} ${C.pct(ends[g])}</text>`).join("") + `<text x="44" y="${H - 12}">Start</text><text x="${X(365)}" y="${H - 12}" text-anchor="end">1 year</text>`;
  }

  // ---- Pipeline ----
  const pipe = { timer: 0, last: {} };
  const labName = id => C.label(id);
  function resetPipe() { stop(); pipe.p = new A.Pipeline(C.E, C.extra.messages, $("safe").checked); pipe.last = {}; pipe.crashes = 0; pipe.pick = null; drawPipe(); }
  function stop() { clearInterval(pipe.timer); pipe.timer = 0; }
  function play() {
    if (pipe.p.crashed) { pipe.p.restart(); pipe.note = ""; }
    if (pipe.timer) stop(); else if (!pipe.p.done) pipe.timer = setInterval(() => { advance(4); if (pipe.p.done) stop(); drawPipe(); }, 90);
    drawPipe();
  }
  function advance(n) { while (n-- > 0 && !pipe.p.done && !pipe.p.crashed) { const s = pipe.p.step(); pipe.last[s.fate] = s; pipe.last.raw = s; } }
  function drawPipe() {
    const p = pipe.p, k = p.work, n = p.source.length, msg = s => s ? `${C.esc(s.m.name)} ${s.m.value} ${C.esc(s.m.unit)}` : "Waiting";
    $("play").textContent = p.crashed ? "Restart after the crash" : pipe.timer ? "Pause" : p.done ? "Finished" : p.at ? "Continue" : "Start"; $("play").disabled = p.done; $("crash").disabled = p.crashed || p.done || !p.at; $("finish").disabled = p.crashed || p.done;
    $("track").children[0].style.width = 100 * p.at / n + "%"; $("track").children[1].style.left = 100 * p.saved.checkpoint / n + "%"; $("tracknote").textContent = `Message ${p.at} of ${n}. The black mark is the last checkpoint, at ${p.saved.checkpoint}.`;
    const ready = p.ready(); $("flow").innerHTML = [["Raw", k.raw.size, "Kept exactly as it arrived", msg(pipe.last.raw)], ["Clean", k.clean.length, "Standard names and units", msg(pipe.last.clean)], ["Set aside", k.quarantine.length, "Not trusted", pipe.last.quarantine ? `${msg(pipe.last.quarantine)}: ${pipe.last.quarantine.reason.toLowerCase()}` : "Nothing yet"], ["Ready", ready.length, "Lab summaries", ready.slice(0, 3).map(r => `${C.esc(labName(r.lab))}: ${r.typical}`).join("<br>")]].map(([t, c, s, l]) => `<div>${t}<b class="big">${c}</b><span class="soft small">${s}</span><p class="last" style="margin-top:8px">${l}</p></div>`).join("");
    const rep = p.repeated(), v = $("verdict"); v.className = p.crashed || (!p.safe && rep && p.done) ? "bad" : "";
    v.innerHTML = p.crashed ? (p.safe ? `<b>Crashed.</b> The unfinished batch was rolled back to the checkpoint, so nothing is half saved.` : `<b>Crashed.</b> Some of this batch was already saved, but the checkpoint doesn't know that.`) : p.done ? (p.safe ? `<b>Every message is accounted for after ${pipe.crashes} crash${pipe.crashes === 1 ? "" : "es"}.</b> All ${n} are in raw, no clean record is repeated, and corrections replaced the older value.` : `<b>${rep} clean records are repeated.</b> ${pipe.crashes ? "Work done before the crash was done again." : "Repeats from the source got through."} Counts and summaries are now wrong. Tick the box above and start over to compare.`) : `Press ${p.at ? "Crash it at any moment" : "Start, then crash it at any moment"}.`;
    const rows = k.clean.slice(-8).reverse(); pipe.pick = k.clean.find(r => r.record === pipe.pick?.record) || k.clean.findLast?.(r => r.converted) || rows[0];
    $("records").innerHTML = rows.length ? `<table><tbody>${rows.map(r => `<tr><td><button data-trace="${r.record}" style="min-height:44px">${r.record}</button></td><td>${C.esc(labName(r.lab))}</td><td>${r.value} ${C.E.labs[r.lab][0]}</td></tr>`).join("")}</tbody></table>` : `<p class="soft">None yet.</p>`;
    const t = pipe.pick, m = t && p.source[t.position - 1]; $("lineage").innerHTML = t ? `<p><b>${t.record}</b>: ${C.esc(labName(t.lab))} ${t.value} ${C.E.labs[t.lab][0]}</p><ol style="padding-left:20px;margin:10px 0">${[`Arrived as message ${m.position} from ${m.site}: “${C.esc(m.name)}” ${m.value} ${C.esc(m.unit)}`, `Name matched to ${C.esc(labName(t.lab))}`, t.converted ? `Converted from ${C.esc(m.unit)} to ${C.E.labs[t.lab][0]}` : "Unit was already standard", `Checked against the possible range, ${C.E.labs[t.lab][1]} to ${C.E.labs[t.lab][2]}`, t.version > 1 ? "Replaced an earlier version of this record" : "First version of this record"].map(x => `<li>${x}</li>`).join("")}</ol>` : `<p class="soft">Start the pipeline first.</p>`;
    const why = {}; k.quarantine.forEach(q => why[q.reason] = (why[q.reason] || 0) + 1); const top = Math.max(1, ...Object.values(why)); $("reasons").innerHTML = Object.entries(why).map(([r, c]) => C.bar(r, c / top, c)).join("") || `<p class="soft">None yet.</p>`;
  }

  const draw = { scan: drawScan, teach: () => drawTeach(), treat: () => drawTreat(), pipeline: drawPipe };
  window.LabViews = {
    start(ctx) {
      C = ctx; C.reader = new A.Reader(C.extra);
      $("scanpanel").innerHTML = slider("tilt", "Tilt", -7, 7, .5, 4) + slider("blur", "Blur", 0, 1.6, .1, .6) + slider("noise", "Speckle", 0, 30, 1, 14) + slider("shadow", "Shadow", 0, .5, .05, .3) + tick("stain", "Coffee stain", true) + `<button id="another">Another report</button>`;
      $("treatpanel").innerHTML = slider("bias", "Sicker patients get Drug B", 0, 2, .1, 1) + slider("effect", "True effect of Drug B", .4, 1.4, .05, .7) + tick("hide", "Hide kidney disease and earlier admissions", false);
      newReport(); queue(); resetPipe(); advance(180); drawPipe();  // part way through, so there is something to look at
      let wait; $("scanpanel").addEventListener("input", () => { clearTimeout(wait); wait = setTimeout(drawScan, 60); }); $("another").onclick = () => { scan.seed++; newReport(); drawScan(); }; $("read").onclick = zoom;
      let w2; $("treatpanel").addEventListener("input", () => { clearTimeout(w2); w2 = setTimeout(drawTreat, 60); }); $("showsimple").onclick = () => { treat.adjusted = false; drawTreat(false); }; $("showadjusted").onclick = () => { treat.adjusted = true; drawTreat(false); };
      $("card").onclick = e => { const b = e.target.closest("[data-answer]"); if (b) answer(b.dataset.answer); }; $("card").onchange = e => { if (e.target.value) answer(e.target.value); };
      $("auto").onclick = () => { for (let k = 0; k < 10 && teach.items[teach.at]; k++) answer(teach.items[teach.at].truth, true); drawTeach("Ten terms answered from the answer key."); C.refresh(); }; $("retrain").onclick = retrain;
      $("restore").onclick = () => { if (teach.busy) return; C.E.forget(); if (teach.original) { C.E.w = teach.original; teach.original = null; for (const r of C.E.rows) r.v = C.E.encode(r.name); } $("trainout").innerHTML = ""; queue(); drawTeach(); C.refresh(); };
      $("play").onclick = play; $("crash").onclick = () => { stop(); pipe.p.crash(); pipe.crashes++; drawPipe(); }; $("finish").onclick = () => { stop(); advance(1e9); drawPipe(); }; $("reset").onclick = $("safe").onchange = resetPipe;
      $("records").onclick = e => { const b = e.target.closest("[data-trace]"); if (b) { pipe.pick = { record: b.dataset.trace }; drawPipe(); } };
      let last = innerWidth; addEventListener("resize", () => { if (innerWidth === last) return; last = innerWidth; if (drawn.id === "teach") drawTeach(); if (drawn.id === "treat") drawTreat(false); });
    },
    show(id) { if (id !== "pipeline" && pipe.timer) { stop(); drawPipe(); } drawn.id = id; if (C && draw[id]) draw[id](); },
  };
})();
