/* SecureBank AI - behavioural monitor.
 *
 * PRIVACY BY DESIGN
 *  - We never read which key was pressed (event.key / keyCode are not accessed).
 *  - Password, PIN, one-time-code and [data-no-monitor] fields are ignored completely.
 *  - Only aggregated timing numbers leave the browser, in small batches.
 *  - Mouse movement is counted once per second; coordinates are never recorded.
 */
(function () {
  "use strict";
  const BATCH_MS = (parseInt(document.body.dataset.batchSeconds, 10) || 15) * 1000;
  const MAX_GAP_KEYS = 2000;       // gaps longer than this are pauses, not typing rhythm
  const MAX_GAP_CLICKS = 60000;
  const IDLE_AFTER = 5000;
  const NAV_KEY = "sb_nav";

  let keyTimes = [], clickTimes = [], bursts = 0, lastKeyAt = 0, scrolls = 0, moveSeconds = 0, lastMoveSec = 0;
  let idleMs = 0, lastActivity = performance.now(), windowStart = performance.now(), lastTick = performance.now();
  let sending = false;

  let stopped = false;          // set when the server says consent is no longer active
  const ignore = (t) => !t || !t.closest ? false :
    !!t.closest('input[type="password"], [data-no-monitor], [autocomplete="one-time-code"], .otp-input, .swal2-popup');
  const touch = () => { lastActivity = performance.now(); };

  const listening = new AbortController();      // lets stop() remove every listener at once
  const signal = listening.signal;
  document.addEventListener("keydown", (e) => {
    if (e.repeat || ignore(e.target)) return;
    const now = performance.now();
    if (!lastKeyAt || now - lastKeyAt > 1000) bursts++;
    lastKeyAt = now; keyTimes.push(now); touch();
  }, { capture: true, signal });
  document.addEventListener("click", (e) => { if (ignore(e.target)) return; clickTimes.push(performance.now()); touch(); }, { capture: true, signal });
  document.addEventListener("scroll", () => { scrolls++; touch(); }, { passive: true, capture: true, signal });
  document.addEventListener("mousemove", () => {
    const s = Math.floor(performance.now() / 1000);
    if (s !== lastMoveSec) { lastMoveSec = s; moveSeconds++; }
    touch();
  }, { passive: true, signal });

  const idleTimer = setInterval(() => {      // idle accounting, 1 Hz
    const now = performance.now();
    if (now - lastActivity > IDLE_AFTER && !document.hidden) idleMs += now - lastTick;
    lastTick = now;
  }, 1000);

  function gaps(times, maxGap) {
    const g = [];
    for (let i = 1; i < times.length; i++) { const d = times[i] - times[i - 1]; if (d > 0 && d <= maxGap) g.push(d); }
    return g;
  }
  const mean = (a) => a.reduce((s, v) => s + v, 0) / a.length;
  const std = (a) => { const m = mean(a); return Math.sqrt(mean(a.map((v) => (v - m) ** 2))); };
  const r = (v) => Math.round(v * 100) / 100;

  /* ---- navigation: path + timestamps only, kept in sessionStorage ---- */
  function recordNavigation() {
    let nav = [];
    try { nav = JSON.parse(sessionStorage.getItem(NAV_KEY) || "[]"); } catch (e) {}
    const now = Date.now();
    nav = nav.filter((n) => now - n.t < 10 * 60 * 1000);
    nav.push({ p: location.pathname, t: now });
    try { sessionStorage.setItem(NAV_KEY, JSON.stringify(nav.slice(-40))); } catch (e) {}
  }
  function navigationFeatures() {
    let nav = [];
    try { nav = JSON.parse(sessionStorage.getItem(NAV_KEY) || "[]"); } catch (e) {}
    const now = Date.now();
    const recent = nav.filter((n) => now - n.t < 5 * 60 * 1000);
    const spanMin = Math.max(1, Math.min(5, (now - (recent[0] ? recent[0].t : now)) / 60000));
    const durations = nav.map((n, i) => ((nav[i + 1] ? nav[i + 1].t : now) - n.t) / 1000).map((d) => Math.min(d, 1800));
    return { navigation_frequency: Math.max(0.1, r(recent.length / spanMin)),
             avg_page_time: Math.max(0.5, r(mean(durations.length ? durations : [30]))) };
  }

  function buildBatch() {
    const now = performance.now();
    const win = Math.max(1, (now - windowStart) / 1000);
    const kGaps = gaps(keyTimes, MAX_GAP_KEYS), cGaps = gaps(clickTimes, MAX_GAP_CLICKS);
    const keys = keyTimes.length, clicks = clickTimes.length;
    const b = { key_count: keys, click_count: clicks, window_seconds: r(Math.min(win, 300)),
      idle_ratio: r(Math.min(1, idleMs / 1000 / win)),
      interaction_frequency: r(Math.min(2000, ((clicks + scrolls + bursts + moveSeconds) / win) * 60)),
      ...navigationFeatures() };
    if (keys >= 5 && kGaps.length >= 3) {
      const span = (keyTimes[keys - 1] - keyTimes[0]) / 1000;
      b.avg_typing_interval = r(mean(kGaps)); b.typing_variation = r(std(kGaps));
      b.typing_speed = r(Math.min(40, span > 0 ? keys / span : 0));
    }
    if (clicks >= 3 && cGaps.length >= 2) { b.avg_click_interval = r(mean(cGaps)); b.click_variation = r(std(cGaps)); }
    return b;
  }
  function reset() { keyTimes = []; clickTimes = []; bursts = 0; scrolls = 0; moveSeconds = 0; idleMs = 0; windowStart = performance.now(); lastTick = windowStart; }

  async function flush(force) {
    if (stopped || sending || (document.hidden && force !== true)) return;
    const b = buildBatch();
    if (b.key_count + b.click_count + scrolls + moveSeconds === 0) { reset(); return; }   // nothing to report
    sending = true;
    try {
      const res = await fetch("/api/behavior", { method: "POST", credentials: "same-origin", keepalive: true,
        headers: { "Content-Type": "application/json", "X-CSRFToken": window.SB.csrf(), "X-Requested-With": "XMLHttpRequest" },
        body: JSON.stringify(b) });
      if (res.status === 401) { location.href = "/login"; return; }
      if (res.status === 403) {
        const body = await res.json().catch(() => ({}));
        if (body.code === "consent_required") stop();
        return;
      }
      if (res.ok) { const data = await res.json(); window.SB.setRisk(data); }
    } catch (e) { /* offline: drop this batch */ }
    finally { sending = false; reset(); }
  }

  recordNavigation();
  const sendTimer = setInterval(() => flush(), BATCH_MS);
  function stop() {
    stopped = true; listening.abort(); clearInterval(idleTimer); clearInterval(sendTimer); reset();
    try { sessionStorage.removeItem(NAV_KEY); } catch (e) {}
  }
  // Do not lose the pattern of the page being left: send what we have (keepalive survives unload).
  window.addEventListener("pagehide", () => flush(true), { signal });
  window.SBMonitor = { flush, buildBatch };     // exposed for demos/tests; contains no raw events
})();
