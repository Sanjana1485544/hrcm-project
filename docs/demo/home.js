// Overview: the revenue cycle, visit to payment. Rows come from revenue.json, written by clinical_ai/export_demo.py.
(function () {
  const $ = i => document.getElementById(i), S = { stage: "claims", month: null };
  const NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  let C, R;
  const sum = (rows, f) => rows.reduce((t, r) => t + f(r), 0), one = () => 1;
  const money = n => n >= 1e7 ? `₹${(n / 1e7).toFixed(2)} crore` : n >= 1e5 ? `₹${(n / 1e5).toFixed(1)} lakh` : "₹" + Math.round(n).toLocaleString("en-IN");
  const count = n => n.toLocaleString("en-IN"), monthName = m => `${NAMES[+R.months[m].slice(5) - 1]} ${R.months[m].slice(0, 4)}`;
  const group = (rows, key) => { const g = {}; for (const r of rows) (g[r[key]] ||= []).push(r); return Object.entries(g); };
  // Bars are drawn against the largest share in the list, so differences are easy to see.
  const share = (title, list, f) => { const values = list.map(([, rows]) => rows.length ? f(rows) : 0), top = Math.max(...values) || 1; return `<h3 class="gap">${title}</h3><div style="margin-top:10px">${list.map(([n], i) => C.bar(n, values[i] / top, C.pct(values[i]))).join("")}</div>`; };
  const denied = rows => sum(rows, r => !r.approved) / rows.length;

  // Each stage: its rows, what a row is worth, which part is solid in the charts, and the detail beside the chart.
  const STAGES = {
    visits: { name: "Visit", show: count, value: one, solid: r => r.status === "Completed", parts: ["Completed", "Cancelled or still booked"], rows: () => R.visits,
      side: rows => share("Completed, by reason for visit", group(rows, "purpose"), g => sum(g, r => r.status === "Completed") / g.length) },
    bills: { name: "Bill", show: money, value: r => r.amount, solid: r => !r.flagged, parts: ["Looks normal", "Flagged as unusual"], rows: () => R.bills,
      side: rows => { const f = rows.filter(r => r.flagged).sort((a, b) => b.amount - a.amount), top = f.slice(0, 7); return `<h3 class="gap">${f.length} unusual bill${f.length === 1 ? "" : "s"}, largest first</h3><div style="margin-top:10px">${top.map(r => C.bar(`Bill ${r.id}`, r.amount / top[0].amount, money(r.amount))).join("")}</div>`; } },
    claims: { name: "Insurance claim", show: money, value: r => r.amount, solid: r => r.approved, parts: ["Approved", "Denied"], rows: () => R.claims,
      side: rows => share("Denied, by pre-authorisation", [["Not obtained", rows.filter(r => !r.preAuth)], ["Obtained", rows.filter(r => r.preAuth)]], denied) + share("Denied, by insurer", group(rows, "insurer").sort((a, b) => denied(b[1]) - denied(a[1])), denied) },
    payments: { name: "Payment", show: money, value: r => r.amount, solidValue: r => r.paid, parts: ["Collected", "Still owed"], rows: () => R.bills, headline: rows => sum(rows, r => r.paid),
      side: rows => share("Bills, by how much is paid", [["In full", r => r.paid >= r.amount], ["Partly", r => r.paid > 0 && r.paid < r.amount], ["Not at all", r => !r.paid]].map(([n, f]) => [n, rows.filter(f)]), g => g.length / rows.length) },
  };
  const solid = (s, rows) => sum(rows, r => s.solidValue ? s.solidValue(r) : s.solid(r) ? s.value(r) : 0);
  const picked = rows => S.month == null ? rows : rows.filter(r => r.month === S.month);

  function draw() {
    $("stages").innerHTML = Object.entries(STAGES).map(([id, s], i) => {
      const rows = picked(s.rows()), all = sum(rows, s.value), a = solid(s, rows);
      return `<button data-stage="${id}" aria-pressed="${id === S.stage}"><span>${i + 1}. ${s.name}</span><span class="big">${s.show(s.headline ? s.headline(rows) : all)}</span><span class="split" aria-hidden="true"><i style="flex:${a}"></i><i style="flex:${all - a}"></i></span><dl><dt>${s.parts[0]}</dt><dd>${C.pct(all && a / all)}</dd><dt>${s.parts[1]}</dt><dd>${C.pct(all && 1 - a / all)}</dd></dl></button>`;
    }).join("");
    const s = STAGES[S.stage], months = R.months.map((_, m) => { const rows = s.rows().filter(r => r.month === m), all = sum(rows, s.value); return [all, solid(s, rows)]; }), top = Math.max(...months.map(m => m[0]));
    $("monthtitle").textContent = { visits: "Visits", bills: "Amount billed", claims: "Amount claimed", payments: "Amount billed and collected" }[S.stage] + " each month";
    $("months").classList.toggle("picked", S.month != null);
    $("months").innerHTML = months.map(([all, a], m) => `<button data-month="${m}" aria-pressed="${m === S.month}" title="${monthName(m)}: ${s.show(all)}, ${s.parts[0].toLowerCase()} ${C.pct(all && a / all)}" aria-label="${monthName(m)}: ${s.show(all)}, ${s.parts[0].toLowerCase()} ${C.pct(all && a / all)}"><i style="height:${200 / 230 * 100 * (all - a) / top}%"></i><i style="height:${200 / 230 * 100 * a / top}%"></i><span>${NAMES[+R.months[m].slice(5) - 1]}</span></button>`).join("");
    $("monthkey").innerHTML = s.parts.map(p => `<span>${p}</span>`).join("");
    $("period").innerHTML = S.month == null ? "Select a month to see it alone." : `Showing ${monthName(S.month)}. <button id="allmonths">Show the whole year</button>`;
    $("side").innerHTML = s.side(picked(s.rows())); $("side").querySelector("h3")?.classList.remove("gap");
    const worst = picked(R.claims).filter(r => !r.approved).sort((a, b) => b.amount - a.amount).slice(0, 8);
    $("worst").innerHTML = worst.map(r => { const risk = C.E.claimRisk(r).risk, other = r.preAuth ? null : C.E.claimRisk({ ...r, preAuth: true }).risk;
      return `<tr><td data-l="Claim">${r.id}</td><td data-l="Insurer">${C.esc(r.insurer)}</td><td data-l="Amount" class="n">₹${Math.round(r.amount).toLocaleString("en-IN")}</td><td data-l="Pre-authorised">${r.preAuth ? "Yes" : "No"}</td><td data-l="Predicted risk" class="n">${C.pct(risk)}</td><td data-l="With pre-auth" class="n">${other == null ? `<span class="soft">Already had it</span>` : C.pct(other)}</td><td data-l="Predictor"><button data-claim="${r.id}">Open claim</button></td></tr>`; }).join("");
  }
  window.Home = {
    start(ctx, data) {
      C = ctx; const table = t => t.rows.map(r => Object.fromEntries(t.columns.map((c, i) => [c, r[i]])));
      R = { months: data.months, visits: table(data.visits), bills: table(data.bills), claims: table(data.claims) };
      const no = denied(R.claims.filter(r => !r.preAuth)), yes = denied(R.claims.filter(r => r.preAuth)), lost = sum(R.claims.filter(r => !r.approved), r => r.amount);
      $("hometitle").textContent = `Claims sent without pre-authorisation are denied ${(no / yes).toFixed(1)} times as often`;
      $("homelead").textContent = `Insurers denied ${C.pct(no)} of them, against ${C.pct(yes)} of claims that had it. Over the year, ${money(lost)} of claims were denied. Follow the money below, then open a claim to see what would lower its risk.`;
      document.querySelector("[data-view=home]").addEventListener("click", e => {
        const b = e.target.closest("button"); if (!b) return; const d = b.dataset, keep = d.stage ? `[data-stage=${d.stage}]` : d.month ? `[data-month="${d.month}"]` : null;
        if (d.claim) return C.openClaim(R.claims.find(r => r.id === +d.claim));
        if (d.stage) S.stage = d.stage; else if (d.month) S.month = S.month === +d.month ? null : +d.month; else if (b.id === "allmonths") S.month = null;
        draw(); if (keep) document.querySelector(keep)?.focus();
      });
      draw();
    },
  };
})();
