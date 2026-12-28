/* SecureBank AI - page behaviours. One init function per page (body[data-page]). */
(function () {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const num = (v) => parseFloat(String(v).replace(/,/g, ""));
  const PALETTE = ["#087DAB", "#00D6B5", "#062B52", "#F5A623", "#16A779", "#E74C3C", "#7C8DB5", "#9B6BD6", "#4DB6E8", "#C0CAD9", "#2F9E8F"];
  const page = document.body.dataset.page;
  const go = (url) => { window.location.href = url; };

  /* ---------- shared: charts on dashboard + analytics ---------- */
  async function spendingCharts() {
    if (!window.Chart) return;
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.color = "#5E6C84";
    const r = await fetch("/api/analytics/summary", { credentials: "same-origin" });
    if (!r.ok) return;
    const d = await r.json();
    const cats = Object.entries(d.categories).sort((a, b) => b[1] - a[1]);
    const c1 = $("#chart-categories");
    if (c1) {
      if (!cats.length) { c1.parentElement.classList.add("d-none"); $("#categories-empty").classList.remove("d-none"); }
      else new Chart(c1, { type: "doughnut", data: { labels: cats.map((c) => c[0][0].toUpperCase() + c[0].slice(1)),
        datasets: [{ data: cats.map((c) => c[1]), backgroundColor: PALETTE, borderWidth: 2, borderColor: "#fff" }] },
        options: { maintainAspectRatio: false, cutout: "66%", plugins: { legend: { position: "right", labels: { boxWidth: 10, usePointStyle: true } },
          tooltip: { callbacks: { label: (c) => " " + SB.money(c.parsed) } } } } });
    }
    const c2 = $("#chart-series");
    if (c2) new Chart(c2, { type: "bar", data: { labels: d.series.map((s) => s.label), datasets: [
      { label: "Income", data: d.series.map((s) => s.income), backgroundColor: "#00D6B5", borderRadius: 6 },
      { label: "Spending", data: d.series.map((s) => s.spending), backgroundColor: "#087DAB", borderRadius: 6 }] },
      options: { maintainAspectRatio: false, scales: { y: { ticks: { callback: (v) => "PKR " + (v / 1000) + "k" }, grid: { color: "#EEF2F8" } }, x: { grid: { display: false } } },
        plugins: { tooltip: { callbacks: { label: (c) => " " + c.dataset.label + ": " + SB.money(c.parsed.y) } } } } });
  }

  /* ---------- transactions (DataTables) ---------- */
  function initTransactions() {
    const form = $("#tx-filters");
    const money = (v, dir) => '<span class="' + (dir === "credit" ? "amt-credit" : "amt-debit") + '">' + (dir === "credit" ? "+" : "-") + SB.money(v) + "</span>";
    const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    const dt = new DataTable("#tx-table", {
      ajax: (data, cb) => {
        const qs = new URLSearchParams(new FormData(form)); [...qs.keys()].forEach((k) => !qs.get(k) && qs.delete(k));
        fetch("/api/transactions?" + qs, { credentials: "same-origin" }).then((r) => r.json()).then((j) => cb({ data: j.data || [] })).catch(() => cb({ data: [] }));
      },
      order: [[0, "desc"]], scrollX: true, pageLength: 15, lengthMenu: [10, 15, 25, 50],
      language: { emptyTable: "No transactions match these filters.", search: "Search:" },
      columns: [
        { data: "date", render: (v, t) => (t === "display" ? new Date(v + "Z").toLocaleString("en-PK", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : v) },
        { data: "description", render: (v) => esc(v) },
        { data: "type", render: (v) => esc(v.replace(/_/g, " ")).replace(/\b\w/g, (c) => c.toUpperCase()) },
        { data: "account", render: (v) => esc(v[0].toUpperCase() + v.slice(1)) },
        { data: "amount", className: "text-end", render: (v, t, row) => (t === "display" ? money(row.direction === "credit" ? v : v + row.fee, row.direction) : v) },
        { data: "status", render: (v) => '<span class="status-pill st-' + esc(v) + '">' + esc(v[0].toUpperCase() + v.slice(1)) + "</span>" },
        { data: "reference", orderable: false, render: (v) => '<a class="mono" href="/receipt/' + encodeURIComponent(v) + '">' + esc(v) + "</a>" },
      ] });
    form.addEventListener("submit", (e) => { e.preventDefault(); dt.ajax.reload(); });
    $("#tx-reset").addEventListener("click", () => setTimeout(() => dt.ajax.reload(), 0));
    $("#tx-export").addEventListener("click", () => {
      const rows = dt.rows({ search: "applied" }).data().toArray();
      const csv = ["Date,Reference,Description,Type,Direction,Amount (PKR),Fee,Status"].concat(rows.map((r) =>
        [r.date, r.reference, '"' + String(r.description).replace(/"/g, '""') + '"', r.type, r.direction, r.amount, r.fee, r.status].join(","))).join("\n");
      const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(new Blob([csv], { type: "text/csv" })), download: "securebank-transactions-simulated.csv" });
      a.click(); URL.revokeObjectURL(a.href);
    });
  }

  /* ---------- transfers ---------- */
  function initTransfers() {
    let kind = "own";
    const step = (n) => { [1, 2].forEach((i) => ($("#step-" + i).hidden = i !== n));
      $$("[data-step-ind]").forEach((el) => { const i = +el.dataset.stepInd; el.className = "sb-step" + (i < n ? " done" : i === n ? " current" : ""); }); };
    const benSel = $("#tf-ben"), all = $$("#ben-all option");
    function setKind(k) {
      kind = k;
      $$("#kind-switch button").forEach((b) => b.classList.toggle("active", b.dataset.kind === k));
      $("#to-own-wrap").classList.toggle("d-none", k !== "own"); $("#to-ben-wrap").classList.toggle("d-none", k === "own");
      $("#fee-hint").hidden = k !== "interbank";
      if (k !== "own") {
        const want = k === "bank" ? "1" : "0";
        benSel.innerHTML = ""; all.filter((o) => o.dataset.same === want).forEach((o) => benSel.add(new Option(o.textContent, o.value)));
        $("#ben-empty").hidden = benSel.options.length > 0;
      }
    }
    $$("#kind-switch button").forEach((b) => b.addEventListener("click", () => setKind(b.dataset.kind)));
    const label = (sel) => sel.options[sel.selectedIndex] ? sel.options[sel.selectedIndex].text : "";
    $("#to-step-2").addEventListener("click", () => {
      const amt = num($("#tf-amount").value);
      if (!(amt >= 1)) return SB.error("Enter an amount of at least PKR 1.");
      if (kind !== "own" && !benSel.value) return SB.error("Select a beneficiary first.");
      if (kind === "own" && $("#tf-from").value === $("#tf-to").value) return SB.error("Choose two different accounts.");
      const fee = kind === "interbank" ? 25 : 0;
      const rows = [["From", label($("#tf-from"))], ["To", kind === "own" ? label($("#tf-to")) : label(benSel)], ["Amount", SB.money(amt)],
        ["Fee", SB.money(fee)], ["Total debit", SB.money(amt + fee)], ["Note", $("#tf-note").value || "-"]];
      $("#confirm-summary").innerHTML = rows.map(([a, b]) => '<dt class="col-4 text-secondary fw-normal">' + a + '</dt><dd class="col-8"></dd>').join("");
      $$("#confirm-summary dd").forEach((dd, i) => (dd.textContent = rows[i][1]));   // textContent: no HTML injection
      step(2);
    });
    $("#back-1").addEventListener("click", () => step(1));
    $("#send-now").addEventListener("click", async () => {
      const pin = await SB.askPin("Confirm transfer with your PIN"); if (!pin) return;
      const btn = $("#send-now"); SB.setBusy(btn, true, "Sending...");
      const d = await SB.run("/api/transfers", { body: { kind, from_account_id: +$("#tf-from").value, to_account_id: +$("#tf-to").value || null,
        beneficiary_id: +benSel.value || null, amount: $("#tf-amount").value, note: $("#tf-note").value, pin } });
      SB.setBusy(btn, false);
      if (d) go(d.receipt_url);
    });
    setKind("own");
  }

  /* ---------- beneficiaries ---------- */
  function initBeneficiaries() {
    $("#ben-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const d = await SB.run("/api/beneficiaries", { body: { bank_name: $("#b-bank").value, name: $("#b-name").value, account_number: $("#b-acct").value, nickname: $("#b-nick").value } });
      if (d) { await SB.toast("success", "Beneficiary saved"); setTimeout(() => location.reload(), 700); }
    });
    $$("[data-delete-ben]").forEach((b) => b.addEventListener("click", async () => {
      if (!(await SB.confirm({ title: "Remove " + b.dataset.name + "?", text: "You can add them again later.", confirmText: "Remove", icon: "warning", danger: true }))) return;
      const d = await SB.run("/api/beneficiaries/" + b.dataset.deleteBen, { method: "DELETE" });
      if (d) { $("#ben-" + b.dataset.deleteBen).remove(); SB.toast("success", "Beneficiary removed"); }
    }));
  }

  /* ---------- bills ---------- */
  function initBills() {
    let cat = null, bill = null;
    const billers = $$("#biller-data option");
    const pick = (el) => { $$(".bill-tile").forEach((t) => t.classList.toggle("selected", t === el)); cat = el.dataset.cat;
      $("#bill-biller").innerHTML = ""; billers.filter((o) => o.dataset.cat === cat).forEach((o) => $("#bill-biller").add(new Option(o.textContent, o.textContent)));
      $("#bill-form").hidden = false; $("#bill-result").hidden = true; bill = null; };
    $$(".bill-tile").forEach((t) => { t.addEventListener("click", () => pick(t)); t.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(t); } }); });
    $("#bill-inquire").addEventListener("click", async () => {
      const d = await SB.run("/api/bills/inquiry", { body: { category: cat, biller: $("#bill-biller").value, consumer_no: $("#bill-consumer").value } });
      if (!d) return; bill = d.bill;
      $("#bill-name").textContent = bill.biller + " · " + bill.customer_name; $("#bill-amount").textContent = SB.money(bill.amount);
      $("#bill-meta").textContent = "Due " + bill.due_date + " · Consumer no. " + bill.consumer_no; $("#bill-result").hidden = false;
    });
    $("#bill-pay").addEventListener("click", async () => {
      if (!bill) return;
      const pin = await SB.askPin("Pay " + SB.money(bill.amount) + " with your PIN"); if (!pin) return;
      SB.setBusy($("#bill-pay"), true, "Paying...");
      const d = await SB.run("/api/bills/pay", { body: { account_id: +$("#bill-account").value, category: bill.category, biller: bill.biller, consumer_no: bill.consumer_no, pin } });
      SB.setBusy($("#bill-pay"), false); if (d) go(d.receipt_url);
    });
  }

  /* ---------- mobile top-up ---------- */
  function initTopup() {
    let op = null, mode = "prepaid", pkg = null;
    const pkgs = $$("#pkg-data span");
    $$("[data-op]").forEach((t) => t.classList.contains("bill-tile") && t.addEventListener("click", () => { op = t.dataset.op;
      $$(".bill-tile").forEach((x) => x.classList.toggle("selected", x === t)); renderPkgs(); }));
    function renderPkgs() {
      const list = $("#pkg-list"); list.innerHTML = ""; pkg = null;
      pkgs.filter((p) => p.dataset.op === op).forEach((p) => { const b = document.createElement("button"); b.type = "button"; b.className = "list-group-item list-group-item-action d-flex justify-content-between";
        const n = document.createElement("span"); n.textContent = p.dataset.name; const pr = document.createElement("b"); pr.textContent = SB.money(p.dataset.price);
        b.append(n, pr); b.addEventListener("click", () => { pkg = p.dataset.name; $$("#pkg-list .active").forEach((x) => x.classList.remove("active")); b.classList.add("active"); }); list.appendChild(b); });
      $("#pkg-hint").hidden = !!op;
    }
    $$("#tu-mode button").forEach((b) => b.addEventListener("click", () => { mode = b.dataset.mode; $$("#tu-mode button").forEach((x) => x.classList.toggle("active", x === b));
      $("#mode-prepaid").hidden = mode !== "prepaid"; $("#mode-package").hidden = mode !== "package"; }));
    $$("[data-amt]").forEach((b) => b.addEventListener("click", () => ($("#tu-amount").value = b.dataset.amt)));
    $("#tu-pay").addEventListener("click", async () => {
      if (!op) return SB.error("Choose a mobile operator.");
      if (mode === "package" && !pkg) return SB.error("Choose a package.");
      const pin = await SB.askPin("Confirm top-up with your PIN"); if (!pin) return;
      SB.setBusy($("#tu-pay"), true, "Processing...");
      const d = await SB.run("/api/topup", { body: { account_id: +$("#tu-account").value, operator: op, phone: $("#tu-phone").value, mode, amount: $("#tu-amount").value, package: pkg, pin } });
      SB.setBusy($("#tu-pay"), false); if (d) go(d.receipt_url);
    });
  }

  /* ---------- cards ---------- */
  function initCards() {
    $$(".card-block").forEach((blk) => {
      const id = blk.dataset.card, vcard = $("#vcard-" + id), overlay = $("#overlay-" + id);
      const paint = (state) => { vcard.classList.toggle("frozen", state === "frozen"); vcard.classList.toggle("inactive", state === "deactivated");
        overlay.textContent = state === "frozen" ? "Card frozen" : "Card deactivated";
        $('[data-card-toggle="active"]', blk).checked = state !== "deactivated"; $('[data-card-toggle="freeze"]', blk).checked = state === "frozen"; };
      $$("[data-card-toggle]", blk).forEach((sw) => sw.addEventListener("change", async () => {
        const want = sw.checked, d = await SB.run("/api/cards/" + id + "/" + sw.dataset.cardToggle, { body: { value: want } });
        if (!d) { sw.checked = !want; return; }
        paint(d.state); SB.toast("success", "Card updated");
      }));
      $("[data-save-limit]", blk).addEventListener("click", async () => {
        const d = await SB.run("/api/cards/" + id + "/limit", { body: { value: $("#limit-" + id).value } });
        if (d) { SB.toast("success", "Daily limit set to " + SB.money(d.limit)); setTimeout(() => location.reload(), 700); }
      });
      $("[data-purchase]", blk).addEventListener("click", async () => {
        const pin = await SB.askPin("Authorise card payment"); if (!pin) return;
        const d = await SB.run("/api/cards/" + id + "/purchase", { body: { merchant: $("[data-purchase-merchant]", blk).value, amount: $("[data-purchase-amount]", blk).value, online: $("[data-purchase-online]", blk).checked } });
        if (d) go(d.receipt_url);
      });
    });
  }

  /* ---------- QR ---------- */
  function initQr() {
    let payload = null;
    const show = (on) => { $("#qr-step-1").hidden = on; $("#qr-step-2").hidden = !on; };
    async function scan(p) {
      const d = await SB.run("/api/qr/resolve", { body: { payload: p } }); if (!d) return;
      payload = p; $("#qr-target").textContent = d.target.name; $("#qr-kind").textContent = d.target.kind === "person" ? document.body.dataset.brand + " customer" : "Demo merchant"; show(true); $("#qr-amount").focus();
    }
    $$("[data-scan]").forEach((b) => b.addEventListener("click", () => scan(b.dataset.scan)));
    $("#qr-paste-go").addEventListener("click", () => scan($("#qr-paste").value));
    $("#qr-cancel").addEventListener("click", () => { payload = null; show(false); });
    $("#copy-qr").addEventListener("click", async () => { try { await navigator.clipboard.writeText($("#copy-qr").dataset.payload); SB.toast("success", "QR text copied"); } catch (e) { SB.toast("info", "Copy not available in this browser"); } });
    $("#qr-pay").addEventListener("click", async () => {
      if (!(num($("#qr-amount").value) >= 1)) return SB.error("Enter an amount.");
      const pin = await SB.askPin("Confirm QR payment with your PIN"); if (!pin) return;
      SB.setBusy($("#qr-pay"), true, "Paying...");
      const d = await SB.run("/api/qr/pay", { body: { payload, amount: $("#qr-amount").value, account_id: +$("#qr-account").value, pin } });
      SB.setBusy($("#qr-pay"), false); if (d) go(d.receipt_url);
    });
  }

  /* ---------- analytics: budgets & goals ---------- */
  function initAnalytics() {
    $("#bud-save").addEventListener("click", async () => {
      const d = await SB.run("/api/budgets", { body: { category: $("#bud-cat").value, limit: $("#bud-limit").value } }); if (d) location.reload(); });
    $$("[data-del-budget]").forEach((b) => b.addEventListener("click", async () => {
      if (await SB.confirm({ title: "Delete this budget?", confirmText: "Delete", icon: "warning", danger: true })) { const d = await SB.run("/api/budgets/" + b.dataset.delBudget, { method: "DELETE" }); if (d) location.reload(); } }));
    $("#goal-save").addEventListener("click", async () => {
      const d = await SB.run("/api/goals", { body: { name: $("#goal-name").value, target: $("#goal-target").value, target_date: $("#goal-date").value || null } }); if (d) location.reload(); });
    $$("[data-del-goal]").forEach((b) => b.addEventListener("click", async () => {
      if (await SB.confirm({ title: "Delete this goal?", confirmText: "Delete", icon: "warning", danger: true })) { const d = await SB.run("/api/goals/" + b.dataset.delGoal, { method: "DELETE" }); if (d) location.reload(); } }));
    $$("[data-add-funds]").forEach((b) => b.addEventListener("click", async () => {
      const sel = $("#goal-accounts select");
      const r = await Swal.fire({ title: "Add funds to " + b.dataset.name, html: '<input id="sw-amt" class="swal2-input" placeholder="Amount (PKR)" inputmode="numeric" autocomplete="off"><div id="sw-sel"></div>',
        didOpen: () => { const c = sel.cloneNode(true); c.className = "swal2-select"; c.id = "sw-acct"; c.style.display = "flex"; $("#sw-sel").appendChild(c); },
        showCancelButton: true, confirmButtonText: "Continue", preConfirm: () => ({ amount: $("#sw-amt").value, account: $("#sw-acct").value }) });
      if (!r.isConfirmed) return;
      const pin = await SB.askPin("Confirm with your PIN"); if (!pin) return;
      const d = await SB.run("/api/goals/" + b.dataset.addFunds + "/contribute", { body: { amount: r.value.amount, account_id: +r.value.account, pin } });
      if (d) go(d.receipt_url);
    }));
  }

  /* ---------- security centre ---------- */
  function initSecurity() {
    const arc = $("#gauge-arc"), LEN = 251.3, colors = { low: "#16A779", medium: "#F5A623", high: "#E74C3C" };
    const paint = (s) => { arc.style.strokeDashoffset = LEN * (1 - Math.min(100, s.risk_score) / 100); arc.style.stroke = colors[s.risk_category];
      $("#risk-message").textContent = s.message || ""; $("#sec-verify").hidden = !s.verification_required; };
    document.addEventListener("sb:risk", (e) => paint(e.detail));
    SB.refreshRisk();
    const live = () => { if (!window.SBMonitor) return; const b = SBMonitor.buildBatch();
      $$("[data-live]").forEach((el) => { const v = b[el.dataset.live]; el.textContent = v === undefined ? "-" : (Math.round(v * 10) / 10); }); };
    live(); setInterval(live, 2000);
    $$("[data-sim]").forEach((btn) => btn.addEventListener("click", async () => {
      SB.setBusy(btn, true, "Scoring...");
      const d = await SB.run("/api/security/simulate", { body: { kind: btn.dataset.sim, batches: 3 }, retry: false });
      SB.setBusy(btn, false);
      if (d) { SB.setRisk(d); $("#sim-result").textContent = "Model risk " + d.ml_risk + " → session score " + d.risk_score + " (" + d.risk_category + "). Action: " + d.label + "."; }
    }));
  }

  /* ---------- verify page ---------- */
  function initVerifyPage() {
    const next = $("#verify-page").dataset.next;
    $("#open-verify").addEventListener("click", async () => { if (await SB.Verify.open()) go(next); });
    SB.refreshRisk();
  }

  document.addEventListener("DOMContentLoaded", () => {
    $$("[data-print]").forEach((b) => b.addEventListener("click", () => window.print()));
    const m = document.getElementById("profile-tabs");
    if (m && location.hash) { const t = m.querySelector('a[href="' + location.hash + '"]'); if (t && window.bootstrap) bootstrap.Tab.getOrCreateInstance(t).show(); }
    const ad = $("#month-select"); if (ad) ad.addEventListener("change", () => ad.form.submit());
    if (location.hash === "#mini") { const t = document.querySelector('a[href="#mini"]'); if (t && window.bootstrap) bootstrap.Tab.getOrCreateInstance(t).show(); }
    const init = { dashboard: spendingCharts, analytics: () => { spendingCharts(); initAnalytics(); }, transactions: initTransactions, transfers: initTransfers,
      beneficiaries: initBeneficiaries, bills: initBills, topup: initTopup, cards: initCards, qr: initQr, security: initSecurity, verify: initVerifyPage }[page];
    if (init) init();
  });
})();
