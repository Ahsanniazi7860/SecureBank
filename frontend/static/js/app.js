/* SecureBank AI - core client helpers: CSRF-aware API, toasts, risk UI, step-up verification. */
(function () {
  "use strict";
  const csrf = () => (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  const Toast = () => Swal.mixin({ toast: true, position: "top-end", showConfirmButton: false, timer: 3500, timerProgressBar: true });

  const SB = {
    csrf,
    money: (n) => "PKR " + Number(n).toLocaleString("en-PK", { minimumFractionDigits: 2, maximumFractionDigits: 2 }),
    toast: (icon, title) => Toast().fire({ icon, title }),
    error: (msg) => Swal.fire({ icon: "error", title: "Could not complete that", text: msg, confirmButtonText: "OK" }),
    async confirm({ title, text, confirmText = "Confirm", icon = "question", danger = false }) {
      const r = await Swal.fire({ title, text, icon, showCancelButton: true, confirmButtonText: confirmText,
        confirmButtonColor: danger ? "#E74C3C" : "#087DAB", focusCancel: danger });
      return r.isConfirmed;
    },
    /* Ask for the simulated 4-digit transaction PIN (password-type: never monitored). */
    async askPin(title = "Enter your demo transaction PIN") {
      const r = await Swal.fire({ title, text: "Demo PIN only - never use a real banking PIN.", input: "password",
        inputAttributes: { maxlength: 4, inputmode: "numeric", autocomplete: "off", "data-no-monitor": "1" },
        showCancelButton: true, confirmButtonText: "Confirm",
        inputValidator: (v) => (/^\d{4}$/.test(v) ? undefined : "Enter exactly 4 digits.") });
      return r.isConfirmed ? r.value : null;
    },
    async api(url, { method = "POST", body, retry = true } = {}) {
      let res;
      try {
        res = await fetch(url, { method, credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest" },
          body: body !== undefined ? JSON.stringify(body) : undefined });
      } catch (e) { return { ok: false, status: 0, data: { error: "Network error. Check your connection." } }; }
      let data = {};
      try { data = await res.json(); } catch (e) { /* non-JSON */ }
      if (res.status === 401) { window.location.href = "/login"; return { ok: false, status: 401, data }; }
      if (retry && [403, 423].includes(res.status) &&
          ["verification_required", "high_risk_restricted", "step_up_required"].includes(data.code)) {
        SB.refreshRisk();
        if (await Verify.open(data.code)) return SB.api(url, { method, body, retry: false });
        return { ok: false, status: res.status, data: { ...data, cancelled: true } };
      }
      if (res.status === 429) data.error = "Too many requests. Please wait a moment.";
      return { ok: res.ok && data.ok !== false, status: res.status, data };
    },
    /* Run an API call, show errors, return data or null. */
    async run(url, opts) {
      const r = await SB.api(url, opts);
      if (!r.ok) { if (!r.data.cancelled) SB.error(r.data.error || "Something went wrong."); return null; }
      return r.data;
    },
    setBusy(btn, busy, label) {
      if (!btn) return;
      if (busy) { btn.dataset.label = btn.innerHTML; btn.disabled = true; btn.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>' + (label || "Working..."); }
      else { btn.disabled = false; btn.innerHTML = btn.dataset.label || btn.innerHTML; }
    },
    /* ---- live risk UI ---- */
    risk: { category: "low", score: 0 },
    setRisk(s) {
      if (!s || !s.risk_category) return;
      SB.risk = { category: s.risk_category, score: s.risk_score, verification: s.verification_required, restricted: s.restricted };
      document.querySelectorAll("[data-risk-chip]").forEach((el) => {
        el.className = "risk-chip risk-" + s.risk_category;
        el.textContent = s.risk_category === "low" ? "Low risk" : s.risk_category === "medium" ? "Medium risk" : "High risk";
      });
      document.querySelectorAll("[data-risk-score]").forEach((el) => (el.textContent = Math.round(s.risk_score)));
      const banner = document.getElementById("risk-banner");
      if (banner) {
        banner.className = s.verification_required ? "show " + s.risk_category : "";
        const t = banner.querySelector("[data-banner-title]"), m = banner.querySelector("[data-banner-msg]");
        if (t) t.textContent = s.restricted ? "Sensitive actions are restricted" : "Verification requested";
        if (m) m.textContent = s.message || "";
      }
      document.dispatchEvent(new CustomEvent("sb:risk", { detail: s }));
    },
    async refreshRisk() {
      try { const r = await fetch("/api/security/status", { credentials: "same-origin" }); if (r.ok) SB.setRisk(await r.json()); } catch (e) {}
    },
  };

  /* ---------------- Step-up verification (simulated one-time code) ---------------- */
  const Verify = {
    resolve: null, modal: null, el: null,
    init() {
      this.el = document.getElementById("verifyModal");
      if (!this.el || !window.bootstrap) return;
      this.modal = new bootstrap.Modal(this.el);
      this.el.addEventListener("hidden.bs.modal", () => { if (this.resolve) { this.resolve(false); this.resolve = null; } });
      this.el.querySelector("[data-verify-submit]").addEventListener("click", () => this.submit());
      this.el.querySelector("[data-verify-resend]").addEventListener("click", () => this.challenge());
      this.el.querySelector("[data-verify-code]").addEventListener("keydown", (e) => { if (e.key === "Enter") this.submit(); });
      document.querySelectorAll("[data-open-verify]").forEach((b) => b.addEventListener("click", () => this.open()));
    },
    open(reason) {
      if (!this.modal) { window.location.href = "/security/verify"; return Promise.resolve(false); }
      this.el.querySelector("[data-verify-error]").textContent = "";
      this.el.querySelector("[data-verify-code]").value = "";
      const high = SB.risk.category === "high" || reason === "high_risk_restricted";
      this.el.querySelector("[data-verify-title]").textContent = high ? "Security alert: verify it's you" : "Verify it's you";
      this.el.querySelector("[data-verify-lead]").textContent = high
        ? "Unusual activity was detected, so sensitive actions are paused. Enter the one-time code to restore access."
        : "Enter the one-time code to continue with this action.";
      this.modal.show();
      this.challenge();
      return new Promise((res) => { this.resolve = res; });
    },
    async challenge() {
      const sms = this.el.querySelector("[data-verify-sms]");
      sms.textContent = "Sending code...";
      const r = await SB.api("/api/security/challenge", { retry: false });
      if (!r.ok) { sms.textContent = r.data.error || "Could not send a code."; return; }
      sms.innerHTML = r.data.demo_code
        ? 'Simulated SMS (demo only): <span class="code">' + r.data.demo_code + "</span>"
        : "A one-time code was sent to your registered number.";
      this.el.querySelector("[data-verify-code]").focus();
    },
    async submit() {
      const input = this.el.querySelector("[data-verify-code]"), err = this.el.querySelector("[data-verify-error]");
      const btn = this.el.querySelector("[data-verify-submit]");
      SB.setBusy(btn, true, "Verifying...");
      const r = await SB.api("/api/security/verify", { body: { code: input.value }, retry: false });
      SB.setBusy(btn, false);
      if (r.ok) {
        SB.setRisk(r.data);
        const done = this.resolve; this.resolve = null;
        this.modal.hide();
        SB.toast("success", "Verified. Access restored.");
        if (done) done(true);
      } else { err.textContent = r.data.message || r.data.error || "Verification failed."; input.select(); }
    },
  };
  SB.Verify = Verify;
  window.SB = SB;

  document.addEventListener("DOMContentLoaded", () => {
    Verify.init();
    // data-confirm on forms/buttons -> SweetAlert confirmation before submit
    document.querySelectorAll("form[data-confirm]").forEach((f) => f.addEventListener("submit", async (e) => {
      if (f.dataset.confirmed) return;
      e.preventDefault();
      if (await SB.confirm({ title: f.dataset.confirm, text: f.dataset.confirmText || "", confirmText: f.dataset.confirmBtn || "Yes, continue", icon: "warning", danger: true })) { f.dataset.confirmed = "1"; f.submit(); }
    }));
    // flash messages -> toasts (server renders them in #flash-data)
    document.querySelectorAll("#flash-data [data-cat]").forEach((el) => {
      const cat = el.dataset.cat; SB.toast(cat === "danger" ? "error" : cat === "info" ? "info" : cat, el.textContent.trim());
    });
    const verifyBtn = document.getElementById("banner-verify");
    if (verifyBtn) verifyBtn.addEventListener("click", () => Verify.open());
    if (document.body.dataset.risk) SB.setRisk({ risk_category: document.body.dataset.risk, risk_score: parseFloat(document.body.dataset.score || 0),
      verification_required: document.body.dataset.verification === "1", restricted: document.body.dataset.restricted === "1",
      message: document.body.dataset.riskMsg || "" });
  });
})();
