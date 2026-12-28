/* Alpine.js (CSP build) components. The CSP build forbids inline expressions,
   so each component exposes plain properties, getters and methods. */
document.addEventListener("alpine:init", () => {
  Alpine.data("balanceToggle", () => ({
    visible: true, amount: "",
    init() { this.amount = this.$el.dataset.amount; },
    toggle() { this.visible = !this.visible; },
    get display() { return this.visible ? this.amount : "PKR ••••••••"; },
    get icon() { return this.visible ? "bi bi-eye" : "bi bi-eye-slash"; },
  }));
  Alpine.data("reveal", () => ({
    open: false, full: "", masked: "",
    init() { this.full = this.$el.dataset.full; this.masked = this.$el.dataset.masked; },
    toggle() { this.open = !this.open; },
    get shown() { return this.open ? this.full : this.masked; },
    get label() { return this.open ? "Hide" : "Show"; },
    async copy() { try { await navigator.clipboard.writeText(this.full); window.SB.toast("success", "Account number copied"); } catch (e) { window.SB.toast("info", "Use Show, then copy manually"); } },
  }));
});
