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

const EVIDENCE_FNS = ["evidenceStrip", "seriesOf", "ruleClass", "sparkline", "evidenceSection", "evidenceGroups",
  "quoteRuns", "quoteRun", "refItem", "seriesValue", "seriesPlaces", "seriesChart", "openAt", "quoted"];
const names = ["h", "appendKids", "toneClass", "ratingDraft", "resetDraft", "writingIds", "verdictBody", "switchDraft",
  "saveRating", "ratingBlock", "draftDirty", "closePanel", "onOutside", "inRating", "foldPassed", "keepBelow",
  "scrollerOf", "saidLine", "ratingKids", "reasonsPanel", "sourceLink", "findingCard", "longPlainless", "findingSheet",
  ...EVIDENCE_FNS];
const jobNames = ["eventRow", "clampTap"];
const swipes = [];
const F = evaluate([...names.map((n) => extractFunction(n, surface)), ...jobNames.map((n) => extractFunction(n, jobs))].join("\n"),
  [...names, ...jobNames], {
    document, Node, apiPost, toast: (m) => toasts.push(m), RATING_DRAFTS: new WeakMap(),
    TONES: ["ok", "faint", "danger", "pending", "muted", "accent", "warn"], requestAnimationFrame: (f) => f(),
    window: { scrollBy: () => {} }, PENDING_FOLDS,
    sheetSwipe: (sheet, o) => swipes.push({ sheet, o }), OPEN_PANELS: new Set(), getComputedStyle: () => ({ overflowY: "visible" }),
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
  const card = F.findingCard(it, RS, {});
  document.body.append(card);
  card.one("f-open").click();
  const sheet = document.body.one("f-sheet");
  check("tapping the row's text opens the sheet", sheet !== null && sheet.getAttribute("role") === "dialog");
  check("the sheet prints why it matters whole", sheet.one("f-sheet-why").textContent === it.why);
  const sw = swipes[swipes.length - 1];
  check("its grabber is wired to close it on a downward drag (sheet.js)",
    sw && sw.sheet === sheet && sw.o.grab() === sheet.one("f-grab"));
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

suite("evidence beside the finding (E1–E4, N8)");
{
  document.body.children = [];
  const quotes = { kind: "quotes", label: "What it read · 4 quotes from 3 postings",
    summary: "4 quotes from 3 postings · 3 support it, 1 cuts against",
    lead: { text: "“1–5 years in software”", tone: "ok" },
    groups: [
      { label: "Supports it · 3", tone: "ok", style: "list", items: [
        { text: "“1–5 years in software”", source: "Mercor · Evals", url: "https://a.example/1" },
        { text: "“You like testing”", source: "Built In NYC · Eval Engineer", url: "https://b.example/2" },
        { text: "“Python tests across APIs”", source: "Built In NYC · Eval Engineer", url: "https://b.example/2" }] },
      { label: "Cuts against it · 1", tone: "warn", style: "list", items: [
        { text: "“3+ years of ML”", source: "Scale AI · Research Engineer", url: "https://c.example/3" }] }],
    series: null, against: null, note: "Each quote was found word for word on its page.",
    settle: "Count the postings with no ML-years clause.", unresolved: null };
  const it = item({ id: "e1", evidence: quotes, source: { text: "evidence", url: null, run: "r1" },
    code: { title: "t", observation: "o", line: null, label: "The job's full assessment" } });
  const card = F.findingCard(it, RS, { source: true });
  document.body.append(card);
  const strip = card.one("f-ev-strip");
  check("the row draws one strip, a button named by its summary", strip !== null && strip.tagName === "BUTTON"
    && strip.getAttribute("aria-label") === quotes.summary + ", open evidence");
  check("the strip shows the lead over the summary, the rule in the lead's tone",
    strip.one("f-ev-lead").textContent === quotes.lead.text && strip.one("f-ev-sum").textContent === quotes.summary + " ›"
    && strip.one("f-rule-ok") !== null);
  check("the strip sits between the why and the verdicts", card.children.indexOf(strip) === 1
    && card.children[2].classList.contains("f-rating"));
  check("a finding with evidence links to no run, under the row or anywhere", card.one("f-src") === null);
  strip.click();
  const sheet = document.body.one("f-sheet");
  const sec = sheet.one("f-ev");
  check("tapping the strip opens the sheet scrolled to the evidence", sheet !== null && sec !== null
    && sheet.one("f-sheet-b").scrollTop !== undefined);
  check("the section heading is the source's", sec.children[0].textContent === quotes.label);
  check("each group's word is printed in its tone", sec.one("f-ev-gl").textContent === "Supports it · 3"
    && sec.one("f-ev-gl").classList.contains("tone-ok") && sec.all("f-ev-gl")[1].classList.contains("tone-warn"));
  const links = sec.all("f-ev-q");
  check("consecutive quotes from one page share one link and one source line", links.length === 3
    && links[1].all("f-ev-qt").length === 2 && links[1].all("f-ev-src").length === 1
    && links[1].one("f-ev-src").textContent === "Built In NYC · Eval Engineer · 2 quotes from this page");
  check("each quote link opens its page in a new tab, named by its source line", links.every((a) => a.tagName === "A"
    && a.getAttribute("target") === "_blank" && a.getAttribute("rel") === "noopener noreferrer")
    && links[0].getAttribute("href") === "https://a.example/1" && links[0].getAttribute("aria-label") === "Mercor · Evals"
    && links[1].getAttribute("aria-label") === "Built In NYC · Eval Engineer · 2 quotes from this page");
  check("each quote's rule repeats its group's tone", links[0].one("f-rule-ok") !== null && links[2].one("f-rule-warn") !== null);
  check("the note and what would settle it follow the groups", sec.one("f-ev-note").textContent === quotes.note
    && sec.one("f-ev-settle").textContent === quotes.settle && sec.textContent.includes("What would settle it"));
  const kids = sheet.one("f-sheet-b").children;
  const at = (cls) => kids.findIndex((k) => k.classList.contains(cls));
  check("the section sits after why it matters and before the original-text fold",
    at("f-sheet-why") < at("f-ev") && at("f-ev") < at("f-code"));
  check("the fold is labelled by its job", sheet.one("f-disc-t").textContent === "The job's full assessment");
  check("a run-only source draws no link in the sheet", sheet.one("f-src") === null);
  document.body.one("f-close").click();

  card.one("f-open").click();
  check("opened from the headline, the sheet is not scrolled", document.body.one("f-sheet-b").scrollTop === undefined);
  document.body.one("f-close").click();

  const bare = item({ id: "e2", evidence: null });
  const bc = F.findingCard(bare, RS, { source: true });
  check("no evidence: no strip, and the url source stays under an R3 row", bc.one("f-ev-strip") === null
    && bc.one("f-src").getAttribute("href") === bare.source.url);
  F.findingSheet(bare, RS, {}, null);
  check("no evidence: no section and no words saying so", document.body.one("f-ev") === null
    && !/evidence/i.test(document.body.one("f-sheet").textContent));
  check("a fold the source has not labelled keeps today's label",
    document.body.one("f-disc-t").textContent === "What it found, in code terms");
  document.body.one("f-close").click();

  F.findingSheet(item({ id: "e3", evidence: quotes, doubt: { line: "disputed" } }), RS, {}, null);
  check("a disputed summary opens with the evidence in view and the code terms open",
    document.body.one("f-sheet-b").scrollTop !== undefined && document.body.one("f-code-o") !== null);
  document.body.one("f-close").click();

  const un = Object.assign({}, quotes, { label: "What its run read · 4 quotes",
    unresolved: { line: "This run numbered its quotes; they can't be told apart.",
      all: { label: "All 4 quotes this run checked", groups: [
        Object.assign({}, quotes.groups[0], { label: "Do eval roles ask for software years?" }),
        Object.assign({}, quotes.groups[1], { label: "Do eval roles ask for ML years?" })] } } });
  F.findingSheet(item({ id: "e4", evidence: un }), RS, {}, null);
  const us = document.body.one("f-ev");
  check("unresolved evidence draws its line in place of the groups", us.one("f-ev-unline").textContent === un.unresolved.line
    && us.one("f-ev-q") === null);
  const disc = us.all("f-disc")[0];
  check("behind a disclosure titled by the source", disc.one("f-disc-t").textContent === un.unresolved.all.label
    && disc.getAttribute("aria-expanded") === "false");
  disc.click();
  check("which expands every group inline under its question", us.all("f-ev-q").length === 3
    && us.all("f-disc")[0].getAttribute("aria-expanded") === "true"
    && us.all("f-ev-gl").map((l) => l.textContent).join("|") === "Do eval roles ask for software years?|Do eval roles ask for ML years?");
  check("the heading names the run, as the source sent it", us.children[0].textContent === "What its run read · 4 quotes");
  check("every group in the fold is faint whatever tone arrives: no colour claims support or contradiction",
    us.all("f-ev-gl").every((l) => l.classList.contains("tone-faint"))
    && us.all("f-ev-q").every((q) => q.one("f-rule-faint") !== null)
    && us.one("tone-ok") === null && us.one("tone-warn") === null && us.one("f-rule-ok") === null && us.one("f-rule-warn") === null);
  const ustrip = F.evidenceStrip(Object.assign({}, un, { lead: null, groups: [], summary: "4 quotes this run checked" }), () => {});
  check("an unresolved strip is its summary alone, behind a faint rule", ustrip.one("f-ev-lead") === null
    && ustrip.one("f-rule-faint") !== null && ustrip.one("f-ev-sum").textContent === "4 quotes this run checked ›");
  document.body.one("f-close").click();

  const refs = { kind: "refs", label: "What it checked", summary: "and 3 more shipped since",
    lead: { text: "Publish the core", tone: "faint" }, series: null,
    against: "Your evidence library's entry says no release has shipped.",
    groups: [
      { label: "What shipped since · 1", tone: "faint", style: "list", items: [
        { text: "Publish the core", source: "pull #359 · merged Oct 17", url: "https://g.example/359" }] },
      { label: "On PyPI", tone: "faint", style: "pills", items: [{ text: "0.1.0", source: null, url: "https://p.example/0.1.0" },
        { text: "0.1.1", source: null, url: null }] }],
    note: null, settle: null, unresolved: null };
  F.findingSheet(item({ id: "e5", evidence: refs }), RS, {}, null);
  const rs = document.body.one("f-ev");
  check("refs: what it checked against, behind a faint rule", rs.one("f-ev-against").textContent === refs.against
    && rs.one("f-ev-against").classList.contains("f-rule-faint"));
  check("refs: a list item is its title over its source line, linking out", rs.one("f-ev-ref").tagName === "A"
    && rs.one("f-ev-ref-t").textContent === "Publish the core" && rs.one("f-ev-ref").one("f-ev-src").textContent === "pull #359 · merged Oct 17");
  const pills = rs.all("f-ev-pill");
  check("refs: pills under their caption, a link only where there is a page", rs.one("f-ev-pl").textContent === "On PyPI"
    && pills.length === 2 && pills[0].tagName === "A" && pills[1].tagName === "SPAN");
  check("no note, no settle: neither is drawn", rs.one("f-ev-note") === null && rs.one("f-ev-settle") === null);
  check("a reference's title and a version are not quotes: no quote marks", rs.one("f-ev-ref-t").textContent === "Publish the core"
    && pills[0].textContent === "0.1.0");
  check("a refs strip's lead is not a quote", F.evidenceStrip(refs, () => {}).one("f-ev-lead").textContent === "Publish the core");
  document.body.one("f-close").click();

  const bareQ = Object.assign({}, quotes, { lead: { text: "Python tests across APIs", tone: "ok" }, groups: [
    { label: "Context · 2", tone: "faint", style: "list", items: [
      { text: "Significant experience building agents", source: "pydantic.dev", url: "https://d.example/1" },
      { text: "“Already marked”", source: "infoworld.com", url: "https://e.example/2" }] }] });
  F.findingSheet(item({ id: "e7", evidence: bareQ }), RS, {}, null);
  const qs = document.body.one("f-ev").all("f-ev-qt").map((q) => q.textContent);
  check("a quote the source sends bare is drawn in curly marks; one already marked is not doubled",
    qs[0] === "“Significant experience building agents”" && qs[1] === "“Already marked”");
  check("a quotes strip's lead is drawn in curly marks",
    F.evidenceStrip(bareQ, () => {}).one("f-ev-lead").textContent === "“Python tests across APIs”");
  document.body.one("f-close").click();

  const pts = [["Dec 2025", 15.4], ["Jan", 17.3], ["Feb", 0], ["Mar", 19.4], ["Nov 2026", 26.7]].map(([label, value]) => ({ label, value }));
  const series = { kind: "series", label: "What it measured", summary: "26.7% in Nov · 15.4% a year ago", lead: null,
    groups: [], series: { caption: "Share of posts naming agent engineering", unit: "%", points: pts,
      foot: "739 of 3,527 posts over these months." }, against: null, note: null, settle: null, unresolved: null };
  const sc = F.findingCard(item({ id: "e6", evidence: series }), RS, {});
  const ss = sc.one("f-ev-strip");
  const sbars = ss.all("f-spark-bar");
  check("a series strip draws a sparkline in place of a lead", ss.one("f-ev-lead") === null && sbars.length === 5
    && ss.one("f-spark").getAttribute("aria-hidden") === "true");
  check("the sparkline is 24 px at its tallest, zero at zero, on one scale", sbars[4].style.height === "24px"
    && sbars[2].style.height === "0px" && sbars[0].style.height === Math.round(15.4 / 26.7 * 24) + "px");
  F.findingSheet(item({ id: "e6", evidence: series }), RS, { at: "evidence" }, null);
  const chart = document.body.one("f-ev-chart");
  check("the chart is one image named by its first value, last value and foot", chart.getAttribute("role") === "img"
    && chart.getAttribute("aria-label") === "Dec 2025: 15.4%. Nov 2026: 26.7%. 739 of 3,527 posts over these months.");
  const cols = chart.all("f-ev-col");
  check("direct labels on the first and last bar only", cols.map((c) => c.one("f-ev-bl") ? c.one("f-ev-bl").textContent : "")
    .join("|") === "15.4%||||26.7%");
  check("first, middle and last label under the axis", chart.all("f-ev-tick").map((t) => t.textContent).join("|") === "Dec 2025|Feb|Nov 2026");
  cols[1].click();
  check("a tapped bar prints its label and value", document.body.one("f-ev-read").textContent === "Jan · 17.3%"
    && chart.all("f-ev-col")[1].one("f-ev-bl").textContent === "17.3%");
  chart.all("f-ev-col")[1].click();
  check("and a second tap clears it", document.body.one("f-ev-read").textContent === "");
  check("every value is printed at the series' precision, so a zero among tenths reads 0.0",
    F.seriesValue({ value: 0 }, "%", F.seriesPlaces(pts)) === "0.0%" && F.seriesPlaces([{ value: 3 }, { value: 12 }]) === 0
    && F.seriesValue({ value: 4.6 }, "%", 1) === "4.6%");
  check("the foot is the source's, with the page's hint after it",
    document.body.one("f-ev-series").one("f-ev-note").textContent === "739 of 3,527 posts over these months. Tap a bar for its month.");
  document.body.one("f-close").click();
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
