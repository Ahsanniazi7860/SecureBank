/* SecureBank AI admin console: dashboard charts, audited actions, DataTables. */
(function () {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const page = document.body.dataset.page;
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pill = (v) => '<span class="pill-d risk-' + esc(v) + '-d">' + esc(String(v).charAt(0).toUpperCase() + String(v).slice(1)) + "</span>";
  const statusPill = (v) => { const m = { active: "low", verified: "low", completed: "low", suspended: "high", failed: "high", expired: "medium", pending: "medium", locked: "high" }; return pill(m[v] || "medium").replace(/>[^<]*</, ">" + esc(v[0].toUpperCase() + v.slice(1)) + "<"); };
  const GRID = "rgba(255,255,255,.07)", TXT = "#8DA2BF";

  if (window.Chart) { Chart.defaults.color = TXT; Chart.defaults.font.family = getComputedStyle(document.body).fontFamily; }
  const COL = { low: "#16A779", medium: "#F5A623", high: "#E74C3C" };

  async function dashboard() {
    const r = await fetch("/admin/api/overview", { credentials: "same-origin" }); const d = await r.json();
    Object.entries(d.cards).forEach(([k, v]) => { const el = $('[data-kpi="' + k + '"]'); if (el) el.textContent = v.toLocaleString(); });
    const axes = { y: { beginAtZero: true, grid: { color: GRID }, ticks: { precision: 0 } }, x: { grid: { display: false } } };
    new Chart($("#c-dist"), { type: "doughnut", data: { labels: ["Low", "Medium", "High"], datasets: [{ data: [d.distribution.low, d.distribution.medium, d.distribution.high], backgroundColor: Object.values(COL), borderColor: "#071D36", borderWidth: 3 }] },
      options: { maintainAspectRatio: false, cutout: "68%", plugins: { legend: { position: "bottom" } } } });
    new Chart($("#c-timeline"), { type: "bar", data: { labels: d.labels, datasets: ["low", "medium", "high"].map((k, i) => ({ label: k[0].toUpperCase() + k.slice(1), data: d.timeline[i], backgroundColor: COL[k], borderRadius: 4 })) },
      options: { maintainAspectRatio: false, scales: { x: { stacked: true, grid: { display: false } }, y: { stacked: true, beginAtZero: true, grid: { color: GRID }, ticks: { precision: 0 } } }, plugins: { legend: { position: "bottom" } } } });
    new Chart($("#c-normal"), { type: "line", data: { labels: d.labels, datasets: [
      { label: "Normal", data: d.normal_vs[0], borderColor: "#00D6B5", backgroundColor: "rgba(0,214,181,.15)", fill: true, tension: .35, pointRadius: 0 },
      { label: "Anomalous", data: d.normal_vs[1], borderColor: "#E74C3C", backgroundColor: "rgba(231,76,60,.15)", fill: true, tension: .35, pointRadius: 0 }] },
      options: { maintainAspectRatio: false, scales: axes, plugins: { legend: { position: "bottom" } } } });
    new Chart($("#c-sessions"), { type: "bar", data: { labels: d.labels, datasets: [{ label: "Sign-ins", data: d.sessions, backgroundColor: "#087DAB", borderRadius: 4 }] },
      options: { maintainAspectRatio: false, scales: axes, plugins: { legend: { display: false } } } });
    const m = d.model, keys = [["accuracy", "Accuracy"], ["precision", "Precision"], ["recall", "Recall"], ["f1_score", "F1"], ["specificity", "Specificity"], ["roc_auc", "ROC AUC"]];
    new Chart($("#c-model"), { type: "bar", data: { labels: keys.map((k) => k[1]), datasets: [{ data: keys.map((k) => (m[k[0]] == null ? 0 : +(m[k[0]] * 100).toFixed(1))), backgroundColor: "#00D6B5", borderRadius: 4 }] },
      options: { indexAxis: "y", maintainAspectRatio: false, scales: { x: { max: 100, grid: { color: GRID }, ticks: { callback: (v) => v + "%" } }, y: { grid: { display: false } } }, plugins: { legend: { display: false } } } });
    $("#recent-events").innerHTML = d.recent.length ? d.recent.map((e) => "<tr><td>#" + e.id + "</td><td>" + esc(e.user) + "</td><td>" + esc(e.type.replace(/_/g, " ")) + "</td><td>" + Math.round(e.score) + "</td><td>" + pill(e.category) + "</td><td>" + esc(e.time) + "</td></tr>").join("")
      : '<tr><td colspan="6" class="text-secondary">No events yet.</td></tr>';
  }

  /* ---------- table definitions ---------- */
  const T = {
    users: { cols: [["id", "ID"], ["username", "Username"], ["email", "Email"], ["role", "Role"], ["status", "Status", (v) => statusPill(v)], ["last_login", "Last sign-in"], ["created", "Created"],
      ["_", "", (v, r) => (r.role === "admin" ? "" : '<button class="btn btn-sm ' + (r.status === "active" ? "btn-outline-danger" : "btn-outline-success") + '" data-user="' + r.id + '" data-to="' + (r.status === "active" ? "suspended" : "active") + '">' + (r.status === "active" ? "Suspend" : "Activate") + "</button>")]], filter: "status" },
    sessions: { cols: [["id", "Session"], ["user", "User"], ["device", "Device"], ["ip", "Network"], ["login", "Signed in"], ["last", "Last active"], ["risk_score", "Score"], ["risk", "Risk", pill],
      ["restricted", "Restricted", (v) => (v ? '<span class="text-danger">Yes</span>' : "No")], ["_", "", (v, r) => '<button class="btn btn-sm btn-outline-danger" data-term="' + r.id + '">Terminate</button>']], filter: "risk" },
    alerts: { cols: [["id", "Event ID", (v) => "#" + v], ["user", "User"], ["session", "Session"], ["score", "Risk score"], ["category", "Category", pill], ["response", "Security response", (v) => esc(v.replace(/_/g, " "))], ["time", "Timestamp"],
      ["ack", "Ack", (v) => (v ? '<i class="bi bi-check2-circle text-success"></i>' : '<span class="text-warning">New</span>')], ["_", "", (v, r) => '<button class="btn btn-sm btn-outline-info" data-event="' + r.id + '">Details</button>']], filter: "category" },
    risk: { cols: [["id", "Event ID", (v) => "#" + v], ["user", "User"], ["session", "Session"], ["score", "Risk score"], ["category", "Category", pill], ["type", "Type", (v) => esc(v.replace(/_/g, " "))], ["response", "Security response", (v) => esc(v.replace(/_/g, " "))], ["time", "Timestamp"],
      ["_", "", (v, r) => '<button class="btn btn-sm btn-outline-info" data-event="' + r.id + '">Details</button>']], filter: "category" },
    behavior: { cols: [["id", "ID"], ["user", "User"], ["session", "Session"], ["typing", "Typing ms"], ["variation", "Variation"], ["click", "Click ms"], ["nav", "Nav/min"], ["idle", "Idle %"], ["freq", "Events/min"], ["score", "Score"], ["category", "Risk", (v) => (v ? pill(v) : "-")], ["time", "Recorded"]], filter: "category" },
    verifications: { cols: [["id", "ID"], ["user", "User"], ["session", "Session"], ["status", "Status", statusPill], ["method", "Method", (v) => esc(v.replace(/_/g, " "))], ["purpose", "Reason", (v) => esc((v || "").replace(/_/g, " "))], ["attempts", "Attempts"], ["time", "Timestamp"]], filter: "status" },
    transactions: { cols: [["id", "ID"], ["ref", "Reference"], ["user", "User"], ["type", "Type", (v) => esc(v.replace(/_/g, " "))], ["direction", "Direction"], ["amount", "Amount (PKR)", (v) => Number(v).toLocaleString("en-PK", { minimumFractionDigits: 2 })], ["status", "Status", statusPill], ["risk", "Session risk", (v) => (v === "-" ? "-" : pill(v))], ["time", "Timestamp"]], filter: "type" },
    logs: { cols: [["id", "ID"], ["source", "Source"], ["actor", "Actor"], ["detail", "Detail"], ["time", "Timestamp"]], filter: "source" },
  };

  async function table() {
    const card = $("#admin-table-card"), name = card.dataset.table, def = T[name];
    $("#admin-head").innerHTML = def.cols.map((c) => "<th>" + esc(c[1]) + "</th>").join("");
    const dt = new DataTable("#admin-table", {
      ajax: (data, cb) => { fetch("/admin/api/table/" + name, { credentials: "same-origin" }).then((r) => r.json()).then((j) => { cb({ data: j.data || [] }); buildFilter(j.data || []); }).catch(() => cb({ data: [] })); },
      order: [[0, "desc"]], scrollX: true, pageLength: 15, lengthMenu: [10, 15, 25, 50, 100], language: { emptyTable: "No records yet.", search: "Search:" },
      columns: def.cols.map((c, i) => ({ data: c[0] === "_" ? null : c[0], orderable: c[0] !== "_", defaultContent: "", render: (v, t, row) => (t === "display" ? (c[2] ? c[2](v, row) : esc(v)) : v) })) });
    let built = false;
    function buildFilter(rows) {
      if (built || !def.filter) return; built = true;
      const idx = def.cols.findIndex((c) => c[0] === def.filter), vals = [...new Set(rows.map((r) => r[def.filter]).filter(Boolean))].sort();
      const sel = $("#admin-filter"); sel.hidden = false;
      sel.innerHTML = '<option value="">All ' + esc(def.cols[idx][1].toLowerCase()) + "</option>" + vals.map((v) => '<option value="' + esc(v) + '">' + esc(String(v).replace(/_/g, " ")) + "</option>").join("");
      sel.addEventListener("change", () => dt.column(idx).search(sel.value ? "^" + sel.value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "$" : "", true, false).draw());
    }
    $("#admin-refresh").addEventListener("click", () => dt.ajax.reload());
    const act = async (url, body) => { const r = await SB.api(url, { body }); if (r.ok) { SB.toast("success", "Done"); dt.ajax.reload(); } else SB.error(r.data.error || "Action failed"); };
    $("#admin-table").addEventListener("click", async (e) => {
      const b = e.target.closest("button"); if (!b) return;
      if (b.dataset.user) { if (await SB.confirm({ title: (b.dataset.to === "suspended" ? "Suspend" : "Activate") + " this account?", confirmText: "Yes", icon: "warning", danger: b.dataset.to === "suspended" })) act("/admin/api/users/" + b.dataset.user + "/status", { status: b.dataset.to }); }
      if (b.dataset.term) { if (await SB.confirm({ title: "Terminate this session?", text: "The user will be signed out immediately.", confirmText: "Terminate", icon: "warning", danger: true })) act("/admin/api/sessions/" + b.dataset.term + "/terminate", {}); }
      if (b.dataset.event) openEvent(b.dataset.event, dt);
    });
  }

  async function openEvent(id, dt) {
    const r = await fetch("/admin/api/events/" + id, { credentials: "same-origin" }); if (!r.ok) return SB.error("Could not load event.");
    const e = (await r.json()).event, ex = e.explanation;
    const kv = (k, v) => '<div class="col-sm-6"><div class="stat-label">' + k + '</div><div class="fw-semibold">' + v + "</div></div>";
    let html = '<div class="row g-3 mb-3">' + kv("User", esc(e.user)) + kv("Session", e.session) + kv("Risk score", Math.round(e.score)) + kv("Category", pill(e.category)) + kv("Anomaly status", esc(e.status)) + kv("Security response", esc(e.response.replace(/_/g, " "))) + kv("Timestamp", esc(e.time)) + kv("Type", esc(e.type.replace(/_/g, " "))) + "</div>";
    html += '<div class="stat-label">Details</div><p>' + esc(e.details || "-") + "</p>";
    if (ex && ex.top_features) {
      html += '<div class="stat-label mb-1">Top contributing features (' + esc(ex.method) + ')</div><ul>' + ex.top_features.map((f) => "<li>" + esc(f.label) + " = " + esc(f.value) + " <span class='text-secondary'>(impact " + esc(f.impact) + ")</span></li>").join("") + "</ul>";
      if (ex.baseline_deviation && ex.baseline_deviation.length) html += '<div class="stat-label mb-1">Deviation from user baseline</div><ul>' + ex.baseline_deviation.map((f) => "<li>" + esc(f.label) + ": " + esc(f.z) + " σ</li>").join("") + "</ul>";
      if (ex.rules && ex.rules.length) html += '<div class="stat-label mb-1">Rules triggered</div><ul>' + ex.rules.map((x) => "<li>" + esc(x) + "</li>").join("") + "</ul>";
    }
    $("#ev-id").textContent = "#" + e.id; $("#ev-body").innerHTML = html;
    const ack = $("#ev-ack"); ack.hidden = e.acknowledged; ack.onclick = async () => { const a = await SB.api("/admin/api/events/" + e.id + "/ack", { body: {} }); if (a.ok) { bootstrap.Modal.getInstance($("#eventModal")).hide(); SB.toast("success", "Alert acknowledged"); dt.ajax.reload(); } };
    bootstrap.Modal.getOrCreateInstance($("#eventModal")).show();
  }

  function model() {
    const c = $("#c-sev"); if (!c) return; const m = JSON.parse(c.dataset.metrics);
    const bar = (el, labels, data, color) => new Chart(el, { type: "bar", data: { labels, datasets: [{ data, backgroundColor: color, borderRadius: 4 }] },
      options: { maintainAspectRatio: false, scales: { y: { max: 100, beginAtZero: true, grid: { color: GRID }, ticks: { callback: (v) => v + "%" } }, x: { grid: { display: false } } }, plugins: { legend: { display: false } } } });
    bar(c, ["Moderate", "Severe"], [m.per_severity.moderate.detection_rate_medium * 100, m.per_severity.severe.detection_rate_medium * 100].map((v) => +v.toFixed(1)), ["#F5A623", "#E74C3C"]);
    const a = m.per_archetype_detection; bar($("#c-arch"), Object.keys(a).map((k) => k.replace(/_/g, " ")), Object.values(a).map((v) => +(v * 100).toFixed(1)), "#087DAB");
  }
  document.addEventListener("DOMContentLoaded", () => { ({ "admin-dashboard": dashboard, "admin-table": table, "admin-model": model }[page] || (() => {}))(); });
})();
