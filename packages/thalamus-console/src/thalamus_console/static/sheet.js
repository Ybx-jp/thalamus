// Drag a bottom sheet down to close it.
//
// A grabber bar says "this surface came up over something and goes back down", so
// every surface that draws one is wired here, and nothing else draws one. The bar
// shows on a phone-sized view only; where it is hidden (each page's desktop rule)
// the gesture is off as well, so the affordance and the behaviour cannot disagree.
//
// Loaded before the scripts that use it, by index.html, board.html and jobs.html.
//
// Choices made here (frontend, 2026-11-30 — the comps draw the bar and say nothing
// about how it behaves; these follow the platform sheets the bar is borrowed from):
// - Touch: a drag that starts anywhere on the sheet pulls it down, provided every
//   scroller between the finger and the sheet is at its top — otherwise the touch
//   scrolls, as it would anyway. `startIn` narrows where a drag may start.
// - The sheet follows the finger. Released past a quarter of its height (at most
//   120 px), or flicked down faster than 0.5 px/ms, it slides out and closes;
//   otherwise it springs back.
// - A drag never starts in a text field or while text is selected.
// - A mouse or pen drags from the bar alone (a narrow desktop window shows it), since
//   a mouse drag anywhere else is a text selection.

const SWIPE_FLICK = 0.5;     // px per ms
const SWIPE_MAX_TRAVEL = 120; // px

/** Whether a drag released `d` px down at `v` px/ms closes a sheet `height` px tall. */
function swipeCloses(d, v, height) {
  if (d <= 0) return false;
  if (d >= Math.min(SWIPE_MAX_TRAVEL, height / 4)) return true;
  return v >= SWIPE_FLICK && d >= 16;
}

/** Whether a scroller between `el` and `stop` (inclusive) is scrolled off its top. */
function scrolledOffTop(el, stop) {
  for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
    if (n.scrollTop > 0 && n.scrollHeight > n.clientHeight) return true;
    if (n === stop) break;
  }
  return false;
}

/**
 * Wire `sheet` to close on a downward drag.
 *
 * `grab()` returns the bar, or null when none is drawn; the gesture is live only while
 * it is rendered. `startIn` is a selector a touch drag must start inside (default: the
 * whole sheet). `onClose` runs once the sheet has slid out; the sheet's transform is
 * cleared after it, so a sheet that stays in the DOM (the roster) comes back whole.
 */
function sheetSwipe(sheet, opts) {
  const grab = opts.grab;
  const live = () => {
    const g = grab();
    return !!(g && g.isConnected && g.getClientRects().length
      && getComputedStyle(g).visibility !== "hidden");
  };
  const reduced = () => window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  let g = null; // the gesture in flight

  const begin = (x, y, t, target) => {
    if (!live()) return null;
    if (target.closest && target.closest("input, textarea, select, [contenteditable]")) return null;
    if (opts.startIn && !(target.closest && target.closest(opts.startIn))) return null;
    return { x0: x, y0: y, base: 0, drag: false, off: scrolledOffTop(target, sheet), pts: [[y, t]] };
  };
  const follow = (dy) => {
    sheet.style.transition = "none";
    sheet.style.transform = dy > 0 ? `translateY(${dy}px)` : "";
  };
  const reset = () => { sheet.style.transition = ""; sheet.style.transform = ""; };
  const release = () => {
    const s = g;
    g = null;
    if (!s || !s.drag) return;
    const last = s.pts[s.pts.length - 1];
    const ref = s.pts.find((p) => last[1] - p[1] <= 100) || last;
    const v = last[1] > ref[1] ? (last[0] - ref[0]) / (last[1] - ref[1]) : 0;
    const d = last[0] - s.y0 - s.base;
    const height = sheet.getBoundingClientRect().height;
    if (!swipeCloses(d, v, height)) {
      sheet.style.transition = reduced() ? "" : "transform .18s ease-out";
      sheet.style.transform = "";
      return;
    }
    if (reduced()) { opts.onClose(); reset(); return; }
    let done = false;
    const finish = () => { if (done) return; done = true; opts.onClose(); reset(); };
    sheet.style.transition = "transform .18s ease-in";
    sheet.style.transform = `translateY(${height}px)`;
    sheet.addEventListener("transitionend", finish, { once: true });
    setTimeout(finish, 260);
  };
  const step = (x, y, t, ev) => {
    if (!g) return;
    const dx = x - g.x0, dy = y - g.y0;
    if (!g.drag) {
      // Downward from a scroller at its top: hold the browser off while deciding, or it
      // takes the touch for an overscroll and never gives it back.
      if (!g.off && dy > 0 && ev.cancelable) ev.preventDefault();
      if (Math.hypot(dx, dy) < 6) return;
      const sel = window.getSelection && String(window.getSelection() || "");
      if (g.off || dy <= 0 || Math.abs(dy) < Math.abs(dx) * 1.2 || sel) { g = null; return; }
      g.drag = true;
      g.base = dy;
    }
    if (ev.cancelable) ev.preventDefault();
    g.pts.push([y, t]);
    if (g.pts.length > 12) g.pts.shift();
    follow(Math.max(0, dy - g.base));
  };

  // The rest of a touch is heard on the element it started on, not on the sheet: a
  // touch stays targeted at that element even when a repaint takes it out of the page
  // (the roster's header is rebuilt by the poll), and a detached target's events never
  // bubble up to the sheet.
  sheet.addEventListener("touchstart", (e) => {
    g = e.touches.length === 1 ? begin(e.touches[0].clientX, e.touches[0].clientY, e.timeStamp, e.target) : null;
    if (!g) return;
    const el = e.target;
    const move = (ev) => {
      if (ev.touches.length !== 1) { cancel(); return; }
      step(ev.touches[0].clientX, ev.touches[0].clientY, ev.timeStamp, ev);
    };
    const off = () => {
      el.removeEventListener("touchmove", move);
      el.removeEventListener("touchend", end);
      el.removeEventListener("touchcancel", cancel);
    };
    const end = () => { off(); release(); };
    const cancel = () => { off(); if (g && g.drag) reset(); g = null; };
    el.addEventListener("touchmove", move, { passive: false });
    el.addEventListener("touchend", end);
    el.addEventListener("touchcancel", cancel);
  }, { passive: true });

  sheet.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "touch" || e.button !== 0) return;
    const bar = grab();
    if (!bar || !bar.contains(e.target)) return;
    g = begin(e.clientX, e.clientY, e.timeStamp, e.target);
    if (!g) return;
    e.preventDefault();
    const move = (ev) => step(ev.clientX, ev.clientY, ev.timeStamp, ev);
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
      release();
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
  });
}
