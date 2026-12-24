// Follow a bill: one visit, its bill, the claim and every payment, read from /api/cycle/bills/<id>/.
(function () {
  const $ = i => document.getElementById(i);
  let C, copy, now;
  const rupees = n => (n < 0 ? "−₹" : "₹") + Math.abs(n).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const day = d => new Date(d + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

  async function load(id) {
    if (Live.available) try { const body = await Live.get(`/api/cycle/bills/${id}/`); return [body, Live.last]; } catch (e) { if (e.status === 404) return [null]; }
    copy ||= fetch("bills.json").then(r => r.json());
    return [(await copy).find(b => b.bill.bill_id === id), "Read from the copy saved with this page, because no live API answered."];
  }
  function why(j, claim) {
    const { billed } = j.bill, insurer = j.payments.some(p => p.payer === "Insurer");
    if (claim && billed > 3 * claim.claimed) return `This bill is ${(billed / claim.claimed).toFixed(0)} times the size of its claim. A slipped decimal point is likely, so check it before asking the patient to pay.`;
    if (!j.owed) return "This bill is paid in full.";
    if (!claim) return "No insurance claim was made for this bill, so the patient pays all of it.";
    if (!claim.approved) return `${claim.insurer} denied the claim, so the whole bill falls to the patient.${claim.pre_auth ? "" : " Pre-authorisation had not been obtained."}`;
    if (!insurer) return `${claim.insurer} approved the claim, but its payment has not arrived yet.`;
    return `${claim.insurer} has paid its part. The rest is the patient’s share.`;
  }
  function draw(j, source) {
    const claim = j.claims.at(-1), { billed } = j.bill, from = who => j.payments.filter(p => p.payer === who).reduce((t, p) => t + p.amount, 0), parts = [["Insurer paid", from("Insurer"), "var(--link)"], ["Patient paid", from("Patient"), "var(--tint)"], ["Still owed", j.owed, "var(--bad)"]];
    now = claim && { id: claim.claim_id, amount: claim.claimed, age: j.patient.age, preAuth: claim.pre_auth, hospital: claim.hospital, insurer: claim.insurer, approved: claim.approved };
    $("billwhy").textContent = why(j, claim);
    $("billsplit").innerHTML = `<div class="split tall" aria-hidden="true">${parts.map(([, v, c]) => v > 0 ? `<i style="flex:${v};background:${c}"></i>` : "").join("")}</div><dl class="parts">${parts.map(([n, v, c]) => `<div><dt><span style="background:${c}"></span>${n}</dt><dd>${rupees(v)}</dd></div>`).join("")}</dl>`;
    let owed = 0; const rows = [];
    const row = (date, what, detail, amount, change = 0) => { owed = Math.round(100 * (owed + change)) / 100; rows.push([date, `<b>${what}</b><br><span class="soft">${detail}</span>`, amount, rows.length ? rupees(owed) : ""]); };
    if (j.visit) row(j.visit.visit_date, "Visit", C.esc(`${j.visit.purpose} with ${j.visit.doctor}. Patient: ${j.patient.gender.toLowerCase()}, ${j.patient.age}.`), "");
    row(j.bill.bill_date, "Bill sent", j.bill.unusual ? "Flagged as unusual, for a person to check." : "Within the usual range.", rupees(billed), billed);
    const events = [...j.claims.map(c => ({ date: c.claim_date, c })), ...j.payments.map(p => ({ date: p.payment_date, p }))].sort((a, b) => a.date < b.date ? -1 : 1);
    for (const { date, c, p } of events) p ? row(date, `${p.payer} paid`, "Added to the bill in the same transaction.", rupees(-p.amount), -p.amount)
      : row(date, `Claim ${c.approved ? "approved" : "denied"} by ${C.esc(c.insurer)}`, `${rupees(c.claimed)} claimed, ${c.pre_auth ? "with" : "without"} pre-authorisation.${c.approval_probability == null ? "" : ` The model had put the chance of denial at ${C.pct(1 - c.approval_probability)}.`}`, "");
    $("billrows").innerHTML = rows.map(([d, w, a, o]) => `<tr><td data-l="Date">${day(d)}</td><td data-l="Step">${w}</td><td data-l="Amount" class="n">${a}</td><td data-l="Still owed" class="n">${o}</td></tr>`).join("");
    $("billtest").hidden = !now; $("billsource").textContent = source; $("billjson").textContent = JSON.stringify(j, null, 2);
  }
  async function open(id, go) {
    $("billno").value = id; $("billmessage").textContent = "";
    if (go) location.hash = "bill";
    $("billbody").setAttribute("aria-busy", "true");
    const [j, source] = await load(id); $("billbody").removeAttribute("aria-busy");
    if (j) draw(j, source); else $("billmessage").textContent = `There is no bill ${id}. Seeded bills run from 1 to 1500.`;
  }
  window.Bill = {
    start(ctx) {
      C = ctx; $("billexamples").innerHTML = C.examples.map(([id, name]) => `<button type="button" data-example="${id}">${name}</button>`).join("");
      $("billform").addEventListener("submit", e => { e.preventDefault(); const id = parseInt($("billno").value, 10); if (id > 0) open(id); });
      $("billexamples").addEventListener("click", e => { const b = e.target.closest("[data-example]"); if (b) open(+b.dataset.example); });
      $("billtest").onclick = () => now && C.openClaim(now);
    },
    show() { if (!now) open(830); },
    open: id => open(id, true),
  };
})();
