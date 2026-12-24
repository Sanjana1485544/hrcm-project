// Overview: the revenue cycle, visit to payment. Totals come from /api/cycle/, or from revenue.json when there is no server.
// Everything is grouped by the month of the visit, so each stage describes the same care.
(function () {
  const $ = i => document.getElementById(i), S = { stage: "claims", month: null };
  const NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  let C, R;
  const sum = (rows, f) => rows.reduce((t, r) => t + f(r), 0);
  const money = n => n >= 1e7 ? `₹${(n / 1e7).toFixed(2)} crore` : n >= 1e5 ? `₹${(n / 1e5).toFixed(1)} lakh` : "₹" + Math.round(n).toLocaleString("en-IN");
  const count = n => n.toLocaleString("en-IN"), monthName = m => `${NAMES[+m.slice(5) - 1]} ${m.slice(0, 4)}`;
  const group = (rows, key) => { const g = {}; for (const r of rows) (g[r[key]] ||= []).push(r); return Object.entries(g); };
  // Bars are drawn against the largest value in the list, so differences are easy to see.
  const bars = (title, list, show) => { const top = Math.max(...list.map(l => l[1])) || 1; return `<h3 class="gap">${title}</h3><div style="margin-top:10px">${list.map(([n, v]) => C.bar(n, v / top, show(v))).join("")}</div>`; };
  const denied = rows => sum(rows, r => r.approved ? 0 : r.claims) / (sum(rows, r => r.claims) || 1), owed = r => r.billed - r.collected;

  // Each stage: its rows, what a row is worth, how much of that is solid in the charts, and the detail beside the chart.
  const STAGES = {
    visits: { name: "Visit", show: count, value: r => r.visits, part: r => r.status === "Completed" ? r.visits : 0, parts: ["Completed", "Cancelled or still booked"], rows: () => R.visits, title: "Visits each month",
      side: rows => bars("Completed, by reason for visit", group(rows, "purpose").map(([n, g]) => [n, sum(g, r => r.status === "Completed" ? r.visits : 0) / sum(g, r => r.visits)]), C.pct) },
    bills: { name: "Bill", show: money, value: r => r.billed, part: r => r.claimed, parts: ["Claimed from insurers", "Patients’ own share"], rows: () => R.bills, title: "Amount billed, by month of visit",
      side: () => { const list = picked(R.unusual); return `<h3>${list.length} unusual bill${list.length === 1 ? "" : "s"}, largest first</h3><p class="soft small" style="margin:4px 0 10px">Select one to follow it.</p><div class="links">${list.slice(0, 7).map(r => `<button data-bill="${r.bill_id}"><span>Bill ${r.bill_id}</span><b>${money(r.amount)}</b></button>`).join("")}</div>`; } },
    claims: { name: "Insurance claim", show: money, value: r => r.amount, part: r => r.approved ? r.amount : 0, parts: ["Approved", "Denied"], rows: () => R.claims, title: "Amount claimed, by month of visit",
      side: rows => bars("Denied, by pre-authorisation", [["Not obtained", denied(rows.filter(r => !r.pre_auth))], ["Obtained", denied(rows.filter(r => r.pre_auth))]], C.pct) + bars("Denied, by insurer", group(rows, "insurer").map(([n, g]) => [n, denied(g)]).sort((a, b) => b[1] - a[1]), C.pct) },
    payments: { name: "Payment", show: money, value: r => r.billed, part: r => r.collected, headline: true, parts: ["Collected", "Still owed"], rows: () => R.bills, title: "Amount billed and collected, by month of visit",
      side: rows => bars("Still owed, by claim outcome", group(rows, "outcome").map(([n, g]) => [n, sum(g, owed)]).sort((a, b) => b[1] - a[1]), money) + bars("Bills paid in full, by claim outcome", group(rows, "outcome").map(([n, g]) => [n, sum(g, r => r.paid_in_full) / sum(g, r => r.bills)]), C.pct) },
  };
  const picked = rows => S.month == null ? rows : rows.filter(r => r.month === S.month);

  function draw() {
    $("stages").innerHTML = Object.entries(STAGES).map(([id, s], i) => {
      const rows = picked(s.rows()), all = sum(rows, s.value), a = sum(rows, s.part);
      return `<button data-stage="${id}" aria-pressed="${id === S.stage}"><span>${i + 1}. ${s.name}</span><span class="big">${s.show(s.headline ? a : all)}</span><span class="split" aria-hidden="true"><i style="flex:${a}"></i><i style="flex:${all - a}"></i></span><dl><dt>${s.parts[0]}</dt><dd>${C.pct(all && a / all)}</dd><dt>${s.parts[1]}</dt><dd>${C.pct(all && 1 - a / all)}</dd></dl></button>`;
    }).join("");
    const s = STAGES[S.stage], months = R.months.map(m => { const rows = s.rows().filter(r => r.month === m), all = sum(rows, s.value); return [all, sum(rows, s.part)]; }), top = Math.max(...months.map(m => m[0]));
    $("monthtitle").textContent = s.title;
    $("months").classList.toggle("picked", S.month != null);
    $("months").innerHTML = months.map(([all, a], i) => { const m = R.months[i]; return `<button data-month="${m}" aria-pressed="${m === S.month}" title="${monthName(m)}: ${s.show(all)}, ${s.parts[0].toLowerCase()} ${C.pct(all && a / all)}" aria-label="${monthName(m)}: ${s.show(all)}, ${s.parts[0].toLowerCase()} ${C.pct(all && a / all)}"><i style="height:${200 / 230 * 100 * (all - a) / top}%"></i><i style="height:${200 / 230 * 100 * a / top}%"></i><span>${NAMES[+m.slice(5) - 1]}</span></button>`; }).join("");
    $("monthkey").innerHTML = s.parts.map(p => `<span>${p}</span>`).join("");
    $("period").innerHTML = S.month == null ? "Select a month to see it alone." : `Showing ${monthName(S.month)}. <button id="allmonths">Show the whole year</button>`;
    $("side").innerHTML = s.side(picked(s.rows())); $("side").querySelector("h3")?.classList.remove("gap");
    const seen = {}, worst = picked(R.denied).filter(r => S.month != null || (seen[r.bill_id] = (seen[r.bill_id] || 0) + 1) === 1).slice(0, 8);
    $("worst").innerHTML = worst.map(r => { const c = { amount: r.amount, age: r.age, preAuth: r.pre_auth, hospital: r.hospital, insurer: r.insurer }, risk = C.E.claimRisk(c).risk, other = r.pre_auth ? null : C.E.claimRisk({ ...c, preAuth: true }).risk;
      return `<tr><td data-l="Bill">${r.bill_id}</td><td data-l="Insurer">${C.esc(r.insurer)}</td><td data-l="Claimed" class="n">₹${Math.round(r.amount).toLocaleString("en-IN")}</td><td data-l="Still owed" class="n">₹${Math.round(r.owed).toLocaleString("en-IN")}</td><td data-l="Predicted risk" class="n">${C.pct(risk)}</td><td data-l="With pre-auth" class="n">${other == null ? `<span class="soft">Already had it</span>` : C.pct(other)}</td><td data-l="Story"><button data-bill="${r.bill_id}">Follow bill</button></td></tr>`; }).join("");
  }
  function use(data, source) {
    R = { ...data, months: [...new Set(data.bills.map(r => r.month))].sort() };
    R.visits = R.visits.filter(r => R.months.includes(r.month));  // later visits are only bookings
    const no = denied(R.claims.filter(r => !r.pre_auth)), yes = denied(R.claims.filter(r => r.pre_auth)), stuck = sum(R.bills.filter(r => r.outcome === "Denied"), owed);
    $("hometitle").textContent = `Claims sent without pre-authorisation are denied ${(no / yes).toFixed(1)} times as often`;
    $("homelead").textContent = `Insurers denied ${C.pct(no)} of them, against ${C.pct(yes)} of claims that had it. Denied claims now account for ${money(stuck)} of the ${money(sum(R.bills, owed))} that is still owed.`;
    $("source").textContent = source; draw();
  }
  window.Home = {
    start(ctx, data) {
      C = ctx;
      document.querySelector("[data-view=home]").addEventListener("click", e => {
        const b = e.target.closest("button"); if (!b) return; const d = b.dataset, keep = d.stage ? `[data-stage=${d.stage}]` : d.month ? `[data-month="${d.month}"]` : null;
        if (d.bill) return Bill.open(+d.bill);
        if (d.stage) S.stage = d.stage; else if (d.month) S.month = S.month === d.month ? null : d.month; else if (b.id === "allmonths") S.month = null;
        draw(); if (keep) document.querySelector(keep)?.focus();
      });
      use(data, "Showing the saved copy while the database answers…");
      Live.get("/api/cycle/").then(body => use(body, Live.last), () => { $("source").textContent = "Showing the copy saved with this page, because no live API answered."; });
    },
  };
})();
