// The rating component every verdict goes through (designer N7 §2–§3, R1, R2, R5): the
// verdict buttons, the reasons panel, and the finding sheet, plus the raw stream's rows
// (N7 §5). The functions are lifted from surface.js and jobs.js by name and run over a
// fake DOM that dispatches clicks, so what is driven here is the shipped source.

import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { extractFunction, evaluate, suite, check, done } from "./harness.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const STATIC = path.resolve(HERE, "../../packages/thalamus-console/src/thalamus_console/static");
const surface = fs.readFileSync(path.join(STATIC, "surface.js"), "utf8");
const jobs = fs.readFileSync(path.join(STATIC, "jobs.js"), "utf8");

// ---- a DOM that holds a tree, dispatches clicks and keys, and finds by class ----
class Node {}
class Text extends Node {
  constructor(s) { super(); this.data = String(s); this.parent = null; }
  get textContent() { return this.data; }
}
class ClassList {
  constructor(el) { this.el = el; }
  get set() { return new Set(this.el.className.split(/\s+/).filter(Boolean)); }
  contains(c) { return this.set.has(c); }
  add(c) { const s = this.set; s.add(c); this.el.className = [...s].join(" "); }
  remove(c) { const s = this.set; s.delete(c); this.el.className = [...s].join(" "); }
  toggle(c, on) { const want = on === undefined ? !this.contains(c) : on; if (want) this.add(c); else this.remove(c); return want; }
}
class El extends Node {
  constructor(tag) {
    super();
    this.tagName = tag.toUpperCase(); this.children = []; this.attrs = {}; this.className = ""; this.parent = null;
    this.listeners = {}; this.style = { setProperty: () => {} }; this.classList = new ClassList(this);
    this.value = ""; this.disabled = false; this.hidden = false;
  }
  appendChild(c) { c.parent = this; this.children.push(c); return c; }
  append(...cs) { cs.forEach((c) => this.appendChild(c instanceof Node ? c : new Text(c))); }
  replaceChildren(...cs) { this.children = []; cs.forEach((c) => this.appendChild(c)); }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter((c) => c !== this); this.parent = null; }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === "disabled") this.disabled = true; if (k === "hidden") this.hidden = true; }
  getAttribute(k) { return this.attrs[k]; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  removeEventListener(t, f) { this.listeners[t] = (this.listeners[t] || []).filter((x) => x !== f); }
  fire(t, ev) { (this.listeners[t] || []).forEach((f) => f(Object.assign({ preventDefault() {} }, ev))); }
  // A click is seen by the document's capture listeners before its target, as in a browser.
  click() {
    if (this.disabled) return;
    (document.listeners["click"] || []).slice().forEach((f) => f({ target: this, preventDefault() {} }));
    this.fire("click");
  }
  focus() { document.activeElement = this; }
  get isConnected() { let n = this; while (n.parent) n = n.parent; return n === document.body; }
  contains(o) { for (let n = o; n; n = n.parent) if (n === this) return true; return false; }
  get parentElement() { return this.parent instanceof El ? this.parent : null; }
  // Layout is whatever a test sets: `rect` on an element, else the origin.
  getBoundingClientRect() { return this.rect || { top: 0, bottom: 0, height: 0 }; }
  get scrollHeight() { return 0; }
  get clientHeight() { return 0; }
  set textContent(s) { this.children = [new Text(s)]; }
  get textContent() { return this.children.map((c) => c.textContent).join(""); }
  all(cls) {
    const out = [];
    const walk = (n) => { if (n instanceof El) { if (n.classList.contains(cls)) out.push(n); n.children.forEach(walk); } };
    walk(this);
    return out;
  }
  one(cls) { return this.all(cls)[0] || null; }
}
const document = {
  createElement: (t) => new El(t),
  createTextNode: (s) => new Text(s),
  getElementById: () => null,
  body: new El("body"),
  activeElement: null,
  listeners: {},
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); },
  removeEventListener(t, f) { this.listeners[t] = (this.listeners[t] || []).filter((x) => x !== f); },
};

const PENDING_FOLDS = new Map();
const posts = [];
let failNext = null;
const toasts = [];
async function apiPost(p, body) {
  posts.push({ p, body: JSON.parse(JSON.stringify(body)) });
  if (failNext) { const e = failNext; failNext = null; throw e; }
  return { ok: true, rating: { label: body.label, reasons: body.reasons || [], note: body.note ?? null } };
}
const tick = () => new Promise((r) => setTimeout(r, 0));

const names = ["h", "appendKids", "toneClass", "ratingDraft", "resetDraft", "writingIds", "verdictBody", "switchDraft",
  "saveRating", "ratingBlock", "draftDirty", "closePanel", "onOutside", "inRating", "foldPassed", "keepBelow",
  "scrollerOf", "saidLine", "ratingKids", "reasonsPanel", "sourceLink", "findingCard", "longPlainless", "findingSheet"];
const jobNames = ["eventRow", "clampTap"];
const F = evaluate([...names.map((n) => extractFunction(n, surface)), ...jobNames.map((n) => extractFunction(n, jobs))].join("\n"),
  [...names, ...jobNames], {
    document, Node, apiPost, toast: (m) => toasts.push(m), RATING_DRAFTS: new WeakMap(),
    TONES: ["ok", "faint", "danger", "pending", "muted", "accent", "warn"], requestAnimationFrame: (f) => f(),
    window: { scrollBy: () => {} }, PENDING_FOLDS, OPEN_PANELS: new Set(), getComputedStyle: () => ({ overflowY: "visible" }),
  });

const RS = { finding: {
  verdicts: [
    { id: "useful", words: "Useful", ask: "What made it useful? Pick any.", reasons: [{ id: "new_to_me", words: "New to me" }] },
    { id: "not_useful", words: "Not worth it", ask: "Why isn't it worth it? Pick any.",
      reasons: [{ id: "too_minor", words: "Too minor" }, { id: "already_knew", words: "Already knew it" }] },
    { id: "wrong", words: "Incorrect", ask: "What's wrong with it? Pick any.", reasons: [{ id: "facts_wrong", words: "Facts are wrong" }] }],
  writing: { words: "About the writing", reasons: [{ id: "didnt_understand", words: "Didn't understand it" },
    { id: "too_long", words: "Too long" }] },
  note: { placeholder: "Anything else?", max: 1000 },
  saved: "The rating saved when you tapped it. Reasons and notes are extra." } };
const item = (over) => Object.assign({ id: "f1", kind: "finding", meta: "qe dive · qe design",
  headline: "New ledger entries get a fingerprint the checker rejects",
  why: "claims-ledger stamps each entry with a fingerprint so it can tell later whether the entry was edited.",
  code: { title: "authoring.render_entry omits sources", observation: "render_entry hashes the body without the sources.", line: null },
  source: { text: "issue #95 on claims-ledger", url: "https://github.com/o/r/issues/95", run: null }, rating: null }, over || {});
const btn = (root, words) => root.all("f-rate-btn").find((b) => b.textContent === words);
const chip = (root, words) => root.all("f-chip").find((b) => b.textContent === words);
const pressed = (el) => el.getAttribute("aria-pressed") === "true";

suite("what a verdict tap sends");
{
  check("a tap sends the label alone", JSON.stringify(F.verdictBody("useful")) === '{"label":"useful"}');
  const d = { picks: new Set(["too_minor", "didnt_understand"]), note: "hm" };
  F.switchDraft(d, RS.finding);
  check("a switch keeps the writing reasons and the note in the panel and drops the verdict's own",
    JSON.stringify([...d.picks]) === '["didnt_understand"]' && d.note === "hm");
}

suite("the row: rate, give reasons, switch, reopen");
{
  posts.length = 0;
  const it = item();
  const card = F.findingCard(it, RS, {});
  document.body.append(card);
  check("the row draws meta, headline and why, and no source link (R1 leaves it to the sheet)",
    card.one("f-meta").textContent === it.meta && card.one("f-headline").textContent === it.headline
    && card.one("f-why").textContent === it.why && card.one("f-src") === null);
  check("the verdict buttons are the served words, in order",
    card.all("f-rate-btn").map((b) => b.textContent).join("|") === "Useful|Not worth it|Incorrect");
  check("no panel before a verdict", card.one("f-panel") === null);

  btn(card, "Not worth it").click();
  await tick();
  check("a tap saves the label at once", posts.length === 1 && posts[0].p === "findings/f1/label"
    && JSON.stringify(posts[0].body) === '{"label":"not_useful"}');
  check("and opens that verdict's reasons under the buttons", card.one("f-ask").textContent === "Why isn't it worth it? Pick any."
    && pressed(btn(card, "Not worth it")) && card.one("f-saved").textContent.startsWith("The rating saved"));
  check("the panel offers the verdict's reasons, then the writing reasons",
    card.all("f-chip").map((c) => c.textContent).join("|") === "Too minor|Already knew it|Didn't understand it|Too long"
    && card.one("f-panel-label").textContent === "About the writing");

  chip(card, "Too minor").click();
  chip(card, "Didn't understand it").click();
  const note = card.one("f-note");
  note.value = "  the second paragraph lost me  ";
  note.fire("input");
  check("a chip shows it is picked", pressed(chip(card, "Too minor")) && !pressed(chip(card, "Already knew it")));

  btn(card, "Incorrect").click();
  await tick();
  check("switching saves the new verdict alone", JSON.stringify(posts[1].body) === '{"label":"wrong"}');
  check("the panel swaps to the new verdict's reasons and keeps the writing pick and the note",
    card.one("f-ask").textContent === "What's wrong with it? Pick any." && pressed(chip(card, "Didn't understand it"))
    && !pressed(chip(card, "Facts are wrong")) && card.one("f-note").value.trim() === "the second paragraph lost me");

  chip(card, "Facts are wrong").click();
  card.one("f-done").click();
  await tick();
  check("Done posts the verdict, every picked reason and the note",
    JSON.stringify(posts[2].body) === '{"label":"wrong","reasons":["didnt_understand","facts_wrong"],"note":"the second paragraph lost me"}');
  check("and folds the panel away", card.one("f-panel") === null && pressed(btn(card, "Incorrect")));

  btn(card, "Incorrect").click();
  await tick();
  check("tapping the saved verdict reopens it as saved, with no POST", posts.length === 3
    && pressed(chip(card, "Facts are wrong")) && pressed(chip(card, "Didn't understand it"))
    && card.one("f-note").value === "the second paragraph lost me");
  chip(card, "Facts are wrong").click();
  card.one("f-skip").click();
  await tick();
  check("Skip folds it away and drops what was not saved", posts.length === 3 && card.one("f-panel") === null);
  btn(card, "Incorrect").click();
  check("so it reopens as saved", pressed(chip(card, "Facts are wrong")));
  card.one("f-done").click();
  await tick();
}

suite("Done with nothing picked; closing keeps picks; another row's tap defers the fold");
{
  posts.length = 0;
  document.body.children = [];
  const a = item({ id: "f6" }), b = item({ id: "f7" }), c = item({ id: "f8" });
  const ca = F.findingCard(a, RS, {}), cb = F.findingCard(b, RS, {}), cc = F.findingCard(c, RS, {});
  const empty = new El("div");
  document.body.append(ca, cb, cc, empty);
  btn(ca, "Useful").click();
  await tick();
  ca.one("f-done").click();
  await tick();
  check("Done with nothing picked still sends a list", JSON.stringify(posts[1].body) === '{"label":"useful","reasons":[],"note":null}');

  btn(ca, "Useful").click();
  chip(ca, "New to me").click();
  empty.click();
  await tick();
  check("a tap on empty space closes the panel at once and posts its picks as Done",
    ca.one("f-panel") === null && JSON.stringify(posts[2].body) === '{"label":"useful","reasons":["new_to_me"],"note":null}');
  check("and the row then says what was said, with Edit", ca.one("f-said-t").textContent === "You said: New to me"
    && ca.one("f-edit").textContent === "Edit ›");

  btn(cb, "Not worth it").click();
  await tick();
  empty.click();
  await tick();
  check("closing with nothing picked is a skip: no second post", posts.length === 4 && cb.one("f-said") === null);

  ca.one("f-edit").click();
  check("Edit reopens the panel with the saved picks", ca.one("f-panel") !== null && pressed(chip(ca, "New to me")));
  chip(ca, "Too long").click();
  btn(cc, "Incorrect").click();
  await tick();
  check("a tap on another row's verdict rates that row and leaves this panel open",
    ca.one("f-panel") !== null && cc.one("f-panel") !== null && posts[4].p === "findings/f8/label");
  ca.one("f-rating").rect = { top: -300, bottom: 40, height: 340 };
  F.foldPassed();
  check("it stays open while any of it is in view", ca.one("f-panel") !== null);
  ca.one("f-rating").rect = { top: -900, bottom: -10, height: 890 };
  F.foldPassed();
  await tick();
  check("once it has scrolled fully above, it folds and keeps its picks as Done", ca.one("f-panel") === null
    && JSON.stringify(posts[5].body) === '{"label":"useful","reasons":["new_to_me","too_long"],"note":null}');
  ca.one("f-rating").rect = null;

  cc.one("f-skip").click();
  await tick();
  check("Skip drops the picks and posts nothing", posts.length === 6 && cc.one("f-panel") === null);

  btn(ca, "Useful").click();
  check("the lit verdict reopens as saved", pressed(chip(ca, "Too long")));
  ca.one("f-note").value = "hm";
  ca.one("f-note").fire("input");
  btn(ca, "Useful").click();
  await tick();
  check("and tapped again, folds keeping the note", ca.one("f-panel") === null
    && JSON.stringify(posts[6].body) === '{"label":"useful","reasons":["new_to_me","too_long"],"note":"hm"}'
    && ca.one("f-said-t").textContent === "You said: New to me · Too long · “hm”");
}

suite("the sheet (R2)");
{
  document.body.children = [];
  const it = item({ id: "f4" });
  const card = F.findingCard(it, RS, { runHref: (r) => "#/run/" + r });
  document.body.append(card);
  card.one("f-open").click();
  const sheet = document.body.one("f-sheet");
  check("tapping the row's text opens the sheet", sheet !== null && sheet.getAttribute("role") === "dialog");
  check("the sheet prints why it matters whole", sheet.one("f-sheet-why").textContent === it.why);
  check("the code terms are folded behind their disclosure", sheet.one("f-code-o") === null
    && sheet.one("f-disc").getAttribute("aria-expanded") === "false");
  sheet.one("f-disc").click();
  check("and open to the technical title and observation", sheet.one("f-code-t").textContent === it.code.title
    && sheet.one("f-code-o").textContent === it.code.observation);
  check("the source link is in the sheet", sheet.one("f-src").getAttribute("href") === it.source.url);
  btn(sheet, "Useful").click();
  await tick();
  check("the sheet rates with the same component", pressed(btn(sheet, "Useful")) && sheet.one("f-ask") !== null);
  document.body.one("f-close").click();
  check("Close removes the sheet and the row shows the verdict given in it",
    document.body.one("f-sheet") === null && pressed(btn(card, "Useful")));

  const plainless = item({ id: "f5", why: null, code: null, headline: "only the observation" });
  F.findingSheet(plainless, RS, {}, null);
  const s2 = document.body.one("f-sheet");
  check("without a plain block there is no code disclosure and no why to repeat",
    s2.one("f-disc") === null && s2.one("f-sheet-why") === null && s2.one("f-sheet-h").textContent === "only the observation");
  check("a short plainless headline stays a heading", !s2.one("f-sheet-h").classList.contains("long"));
  document.listeners.keydown.forEach((f) => f({ key: "Escape" }));
  const doubted = item({ id: "f11", doubt: { line: "qe's checker thinks this summary may not match what it found: the fix is in authoring, not the checker." } });
  F.findingSheet(doubted, RS, {}, null);
  const s3 = document.body.one("f-sheet");
  check("a disputed summary is shown with the source's line under the why", s3.one("f-sheet-why").textContent === doubted.why
    && s3.one("f-doubt").textContent === doubted.doubt.line);
  check("and the sheet opens on the code terms", s3.one("f-disc").getAttribute("aria-expanded") === "true"
    && s3.one("f-code-o").textContent === doubted.code.observation);
  document.body.one("f-close").click();
  F.findingSheet(item({ id: "f12", doubt: null }), RS, {}, null);
  check("no doubt, no line, code terms folded", document.body.one("f-doubt") === null
    && document.body.one("f-disc").getAttribute("aria-expanded") === "false");
  document.body.one("f-close").click();
  F.findingSheet(item({ id: "f9", why: null, code: null, headline: "x".repeat(141) }), RS, {}, null);
  check("a plainless headline past 140 characters is set as body text", document.body.one("f-sheet-h").classList.contains("long"));
  document.body.one("f-close").click();
  F.findingSheet(item({ id: "f10", headline: "y".repeat(141) }), RS, {}, null);
  check("a plain headline of any length stays a heading", !document.body.one("f-sheet-h").classList.contains("long"));
  document.body.one("f-close").click();
  check("Escape closes it", document.body.one("f-sheet") === null);
}

suite("the raw stream's rows (R4)");
{
  const group = F.eventRow({ seq: 4, last: 23, word: "thinking", detail: "20 progress updates", tone: null,
    raw: "system/thinking_tokens", rows: [
      { seq: 4, last: null, word: "thinking", detail: "120 tokens", tone: null, raw: "system/thinking_tokens", rows: null },
      { seq: 5, last: null, word: "thinking", detail: "240 tokens", tone: null, raw: "system/thinking_tokens", rows: null }] });
  check("a collapsed run shows its range, word, count and type", group.one("j-ev-seq").textContent === "4–23"
    && group.one("j-ev-word").textContent === "thinking" && group.one("j-ev-more").textContent === "20 progress updates ›"
    && group.one("j-ev-raw").textContent === "system/thinking_tokens");
  group.one("j-ev-more").click();
  check("and expands its members in place", group.one("j-ev-rows").hidden === false
    && group.one("j-ev-rows").children.length === 2 && group.one("j-ev-more").getAttribute("aria-expanded") === "true");
  const usage = F.eventRow({ seq: 26, last: null, word: "usage", detail: "limit reached, resets 14:30", tone: "warn",
    raw: "rate_limit_event", rows: null });
  check("a limit reached is printed in the warn tone, beside its words",
    usage.one("j-ev-d").classList.contains("tone-warn") && usage.one("j-ev-d").textContent === "limit reached, resets 14:30");
  check("a single event shows its seq alone", usage.one("j-ev-seq").textContent === "26");
  const old = F.eventRow({ seq: 1, type: "system", subtype: "init", text: "session started" });
  check("a row on the older shape still shows its type and text, not a bare seq",
    old.one("j-ev-d").textContent === "session started" && old.one("j-ev-raw").textContent === "system/init");
}

done();
