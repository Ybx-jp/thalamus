// The bottom-sheet drag (sheet.js) and the rule that keeps it complete: every surface
// that draws a grabber bar is wired to close on a downward drag, loads the script that
// does it, and hides the bar on the desktop. A bar with no gesture behind it is the
// defect this file exists for — it looks like a control and does nothing.

import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { extractFunction, evaluate, suite, check, done, stripComments } from "./harness.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const STATIC = path.resolve(HERE, "../../packages/thalamus-console/src/thalamus_console/static");
const read = (f) => fs.readFileSync(path.join(STATIC, f), "utf8");
const sheetSrc = read("sheet.js");

// ---- a sheet that takes touches ----
class FakeEl {
  constructor(parent = null) {
    this.nodeType = 1; this.parentElement = parent; this.listeners = {};
    this.style = {}; this.scrollTop = 0; this.scrollHeight = 100; this.clientHeight = 100;
    this.isConnected = true; this.tag = "div";
  }
  addEventListener(t, f) { (this.listeners[t] ||= []).push(f); }
  removeEventListener(t, f) { this.listeners[t] = (this.listeners[t] || []).filter((x) => x !== f); }
  getClientRects() { return [1]; }
  getBoundingClientRect() { return { height: 600 }; }
  closest(sel) { return sel === "input, textarea, select, [contenteditable]" ? null : this; }
  contains() { return true; }
  fire(t, e) { for (const f of this.listeners[t] || []) f(e); }
}
const touch = (target, y, t, x = 100) => ({
  target, timeStamp: t, cancelable: true, prevented: false,
  touches: [{ clientX: x, clientY: y }], preventDefault() { this.prevented = true; },
});
const win = { matchMedia: () => ({ matches: true }), getSelection: () => "", addEventListener() {}, removeEventListener() {} };
const S = evaluate(["const SWIPE_FLICK = 0.5;", "const SWIPE_MAX_TRAVEL = 120;",
  ...["swipeCloses", "scrolledOffTop", "sheetSwipe"].map((n) => extractFunction(n, sheetSrc))].join("\n"),
  ["swipeCloses", "scrolledOffTop", "sheetSwipe"],
  { window: win, matchMedia: win.matchMedia, getComputedStyle: () => ({ visibility: "visible" }), setTimeout });

function rig(opts = {}) {
  const sheet = new FakeEl();
  const body = new FakeEl(sheet);
  const grab = new FakeEl(sheet);
  let closed = 0;
  S.sheetSwipe(sheet, Object.assign({ grab: () => grab, onClose: () => { closed++; } }, opts));
  const drag = (target, ys, dt = 16, x = () => 100) => {
    sheet.fire("touchstart", touch(target, ys[0], 0, x(0)));
    const moves = ys.slice(1).map((y, i) => { const e = touch(target, y, (i + 1) * dt, x(i + 1)); target.fire("touchmove", e); return e; });
    target.fire("touchend", {});
    return moves;
  };
  return { sheet, body, grab, drag, closed: () => closed };
}

suite("sheet — when a release closes");
check("past a quarter of the height closes", S.swipeCloses(160, 0, 600));
check("past 120 px closes a tall sheet", S.swipeCloses(121, 0, 2000));
check("a short slow drag springs back", !S.swipeCloses(60, 0.1, 600));
check("a short fast flick closes", S.swipeCloses(40, 0.8, 600));
check("a flick under 16 px does not", !S.swipeCloses(10, 2, 600));
check("upward never closes", !S.swipeCloses(-200, 3, 600));

suite("sheet — the gesture");
{
  const r = rig();
  const moves = r.drag(r.body, [100, 104, 140, 200, 300]);
  check("a downward drag from the body at its top closes the sheet", r.closed() === 1);
  check("the moves are held from the browser, so it does not overscroll", moves.every((e) => e.prevented));
}
{
  const r = rig();
  r.drag(r.body, [100, 110, 120, 130], 200);
  check("a short slow drag does not close", r.closed() === 0);
  check("and the sheet is put back", !r.sheet.style.transform);
}
{
  const r = rig();
  r.body.scrollTop = 40; r.body.scrollHeight = 900;
  const moves = r.drag(r.body, [100, 104, 140, 200, 300]);
  check("a body scrolled off its top scrolls instead", r.closed() === 0 && moves.every((e) => !e.prevented));
}
{
  const r = rig();
  r.drag(r.body, [100, 100, 101, 102, 103], 16, (i) => 100 - i * 40);
  check("a sideways swipe is left alone (the pair sheet's runs)", r.closed() === 0);
}
{
  const r = rig();
  r.drag(r.body, [300, 290, 200, 100]);
  check("an upward drag is left alone", r.closed() === 0);
}
{
  const r = rig({ grab: () => null });
  r.drag(r.body, [100, 104, 140, 200, 300]);
  check("no bar drawn, no gesture", r.closed() === 0);
}
{
  const r = rig({ startIn: ".rsum" });
  r.body.closest = (sel) => (sel === ".rsum" ? null : sel.startsWith("input") ? null : r.body);
  r.drag(r.body, [100, 104, 140, 200, 300]);
  check("startIn: a drag outside the named region does nothing (the roster's list)", r.closed() === 0);
}

// ---- every bar is wired ----
// A bar is any class named `*-grab` or `*-grip`. The stylesheets are the census: every
// such class must be drawn somewhere this file can see, every place that draws one must
// wire sheetSwipe, and every page whose scripts wire it must load sheet.js first.
suite("sheet — every grabber has the gesture behind it");
const BAR = String.raw`[\w-]*-(?:grab|grip)`;
const css = fs.readdirSync(STATIC).filter((f) => f.endsWith(".css")).sort().map((f) => [f, read(f)]);
const barClasses = new Set(css.flatMap(([, src]) => [...src.matchAll(new RegExp(String.raw`\.(${BAR})\b`, "g"))].map((m) => m[1])));
check(`the stylesheets declare the bars: ${[...barClasses].join(", ")}`, barClasses.size > 0);

const SCRIPTS = fs.readdirSync(STATIC).filter((f) => f.endsWith(".js") && f !== "sheet.js" && f !== "sw.js");
const JS_DRAW = new RegExp(String.raw`h\("div\.(${BAR})"|className = "(${BAR})"`, "g");
const drawnIn = new Map(); // class -> where it is drawn
for (const f of SCRIPTS) {
  const src = stripComments(read(f));
  const drawn = [...src.matchAll(JS_DRAW)].map((m) => m[1] || m[2]);
  drawn.forEach((c) => drawnIn.set(c, (drawnIn.get(c) || []).concat(f)));
  if (!drawn.length) continue;
  const wired = (src.match(/\bsheetSwipe\(/g) || []).length;
  check(`${f}: ${drawn.length} bar(s) drawn (${drawn.join(", ")}), ${wired} wired`, wired >= drawn.length);
}
const PAGES = fs.readdirSync(STATIC).filter((f) => f.endsWith(".html")).sort();
for (const page of PAGES) {
  const html = read(page);
  const scripts = [...html.matchAll(/<script src="([^"]+)"><\/script>/g)].map((m) => m[1]);
  for (const m of html.matchAll(new RegExp(String.raw`class="(${BAR})"`, "g"))) {
    drawnIn.set(m[1], (drawnIn.get(m[1]) || []).concat(page));
    const wiredBy = scripts.filter((f) => f !== "sheet.js"
      && new RegExp(String.raw`sheetSwipe\([^;]*querySelector\("\.${m[1]}"\)`).test(stripComments(read(f))));
    check(`${page}: its .${m[1]} is wired by a script it loads (${wiredBy.join(", ") || "none"})`, wiredBy.length > 0);
  }
  const users = scripts.filter((f) => f !== "sheet.js" && /\bsheetSwipe\(/.test(stripComments(read(f))));
  if (!users.length) continue;
  const at = scripts.indexOf("sheet.js");
  check(`${page} loads sheet.js before ${users.join(", ")}`, at >= 0 && users.every((u) => scripts.indexOf(u) > at));
}
for (const c of barClasses) check(`.${c} is drawn where this check looks (${(drawnIn.get(c) || []).join(", ") || "nowhere"})`, drawnIn.has(c));

suite("sheet — the bar is drawn on a phone only");
for (const [f, src] of css) {
  for (const cls of new Set([...src.matchAll(new RegExp(String.raw`\.(${BAR})\s*\{`, "g"))].map((m) => m[1]))) {
    const hidden = new RegExp(String.raw`body\.desktop \.${cls}\s*\{[^}]*display:\s*none`).test(src)
      || new RegExp(String.raw`@media \(min-width: 1024px\) \{ \.${cls} \{ visibility: hidden; \} \}`).test(src);
    check(`${f}: .${cls} is hidden at the desktop width`, hidden);
  }
}
const server = fs.readFileSync(path.resolve(STATIC, "../server.py"), "utf8");
check("the server serves sheet.js", server.includes('"/sheet.js": ("sheet.js"'));
check("the service worker's shell lists it", read("sw.js").includes('"sheet.js"'));
done();
