// The pages render the jobs-source spec's own examples.
//
// `jobs_source.openapi.json` is the one agreement between the console's pages, a jobs
// source and qe's contract cases. tests/test_console_jobs_spec.py checks every example
// in it against its schema; this file renders those same examples through the shipped
// renderers, so a field the spec names and a page no longer reads, or the reverse,
// fails here instead of on the phone. The renderers are lifted from jobs.js, surface.js
// and board.js by name and run over a DOM small enough to read in full below.

import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { extractFunction, evaluate, suite, check, done } from "./harness.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PKG = path.resolve(HERE, "../../packages/thalamus-console/src/thalamus_console");
const STATIC = path.join(PKG, "static");
const read = (f) => fs.readFileSync(path.join(STATIC, f), "utf8");
const jobs = read("jobs.js");
const surface = read("surface.js");
const board = read("board.js");
const spec = JSON.parse(fs.readFileSync(path.join(PKG, "jobs_source.openapi.json"), "utf8"));
const example = (name) => spec.components.schemas[name].examples[0];

// ---- a DOM just big enough for h() ----
class Node {}
class Text extends Node {
  constructor(s) { super(); this.data = String(s); }
  get textContent() { return this.data; }
}
class El extends Node {
  constructor(tag) {
    super();
    this.tagName = tag; this.children = []; this.attrs = {}; this.className = "";
    this.style = { setProperty: (k, v) => { this.style[k] = v; } };
    this.classList = { toggle: () => {}, add: () => {}, remove: () => {}, contains: () => false };
  }
  appendChild(c) { this.children.push(c); return c; }
  replaceChildren(...c) { this.children = c; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k]; }
  addEventListener() {}
  remove() {}
  set textContent(s) { this.children = [new Text(s)]; }
  get textContent() { return this.children.map((c) => c.textContent).join(""); }
}
const document = {
  createElement: (t) => new El(t),
  createElementNS: (_, t) => new El(t),
  createTextNode: (s) => new Text(s),
  getElementById: () => null,
  body: new El("body"),
};
const constOf = (name, src) => {
  // Up to the `;` that ends a line, allowing a trailing `// comment` after it.
  const m = new RegExp(`^const ${name} = ([\\s\\S]*?);[ \\t]*(?://[^\\n]*)?$`, "m").exec(src);
  if (!m) throw new Error(`const ${name} not found`);
  return new Function(`return ${m[1]};`)();
};

const surfaceFns = ["h", "appendKids", "toneClass", "statusWord", "hashHue", "scopeHue", "switchEl", "toast", "findingCard",
  "ratingDraft", "resetDraft", "writingIds", "verdictBody", "switchDraft", "saveRating", "ratingBlock", "draftDirty",
  "closePanel", "onOutside", "inRating", "keepBelow", "scrollerOf", "saidLine", "ratingKids", "reasonsPanel",
  "sourceLink", "longPlainless", "findingSheet", "findingShape", "evidenceStrip", "seriesOf", "ruleClass", "sparkline",
  "evidenceSection", "evidenceGroups", "quoteRuns", "quoteRun", "refItem", "seriesValue", "seriesPlaces", "seriesChart", "openAt", "quoted"];
const jobsFns = ["listView", "bannerShown", "sameCommit", "jobRow", "link", "jobView", "runPicker", "stageItem", "progressBar", "jobActions",
  "armTwice", "historyView", "historyItem", "changeView", "gateCard", "changeFoot", "runView",
  "findingRow", "setAsideRow", "eventRow", "clampTap", "repoView", "columnWidths", "graphLayout", "routeEdge", "graphView", "graphNode", "laneView", "selectEl",
  "sharedItem", "pickJob"];
// J4's diff block is dispatch.js's, shared with See both changes.
const dispatchFns = ["diffCard", "commonIndent"];
const F = evaluate(
  [...surfaceFns.map((n) => extractFunction(n, surface)), ...jobsFns.map((n) => extractFunction(n, jobs)),
    ...dispatchFns.map((n) => extractFunction(n, read("dispatch.js")))].join("\n"),
  [...surfaceFns, ...jobsFns, ...dispatchFns],
  {
    document, Node, window: {}, location: { hash: "" },
    TONES: constOf("TONES", surface), PALETTE: constOf("PALETTE", surface), MAIN_HUE: constOf("MAIN_HUE", surface),
    RATING_DRAFTS: new WeakMap(), PENDING_FOLDS: new Map(), OPEN_PANELS: new Set(), requestAnimationFrame: () => 0, CANVAS: constOf("CANVAS", jobs), canvasState: constOf("canvasState", jobs),
    LANE: constOf("LANE", jobs),
    api: async () => ({}), apiPost: async () => ({}), route: () => {}, replayOnHead: () => {},
    setTimeout: () => 0, clearTimeout: () => {},
  },
);

// Every status word and every display line in an example must reach the page's text.
function words(obj, out = []) {
  if (Array.isArray(obj)) obj.forEach((x) => words(x, out));
  else if (obj && typeof obj === "object") {
    if (typeof obj.word === "string" && typeof obj.tone === "string") out.push(obj.word);
    for (const [k, v] of Object.entries(obj)) {
      if (["line", "title", "subject", "summary", "heading", "meta", "observation", "hidden", "headline", "why"].includes(k)
          && typeof v === "string") out.push(v);
      words(v, out);
    }
  }
  return out;
}

function renders(name, node, data, skip = []) {
  const text = node.textContent;
  const missing = words(data).filter((w) => !skip.includes(w) && !text.includes(w));
  check(`${name}: every word and line in the spec's example is printed`, missing.length === 0,
    missing.slice(0, 3).join(" | "));
}

suite("jobs pages render the spec's examples");
renders("JobList (J1)", F.listView(example("JobList")), example("JobList"));
const job = example("Job");
// The run picker prints its own label ("run  <label>  on <version>"), and the pinned
// line belongs to the desktop inspector, not J2.
renders("Job (J2)", F.jobView(job, { job: job.id, params: {} }), job, [job.pinned.title, job.pinned.line]);
renders("History (J3)", F.historyView(example("History"), { job: "weekly-digest", params: {} }, true), example("History"));
renders("ChangeReceipt (J4)", F.changeView(example("ChangeReceipt")), example("ChangeReceipt"));
// A run's title is the page header (setChrome), not part of the view. A finding's code
// terms and the rating sets' words are drawn in the sheet and the reasons panel, which a
// tap opens, not in the row.
const run = example("Run");
const codeWords = run.findings.items.flatMap((x) => (x.code ? words(x.code) : []));
renders("Run (J5)", F.runView(run), run, [run.title, ...codeWords, ...words(run.ratings)]);
{
  // N11 L1: where the run's commits went sits between the tiles and the findings.
  const landing = document.createElement("section");
  const kids = F.runView(run, landing).children;
  const at = kids.indexOf(landing);
  check("Run (J5): the job-branch section is after the tiles and before the findings",
    at > 0 && kids[at - 1].className.includes("j-tiles") && kids[at + 1].className.includes("j-find-head"));
}
renders("Repo (J6)", F.repoView(example("Repo"), true), example("Repo"));
const graph = example("Graph");
const g = F.graphView(graph);
check("Graph (D1): every node's title is drawn", graph.nodes.every((n) => g.textContent.includes(n.title)));
const lane = F.laneView(graph.lane);
check("Graph (D1): every lane mark is drawn", graph.lane.jobs.every((j) => j.marks.every((m) => lane.textContent.includes(m.text))));

suite("the tone vocabulary is the spec's");
const specTones = spec.components.schemas.Tone.enum;
const pageTones = constOf("TONES", surface);
check("the page knows exactly the spec's tones", JSON.stringify([...specTones].sort()) === JSON.stringify([...pageTones].sort()),
  `spec ${specTones} · page ${pageTones}`);
for (const t of specTones) {
  check(`surface.css colours tone ${t}`, read("surface.css").includes(`.tone-${t} {`));
  check(`surface.css rules evidence in tone ${t}`, read("surface.css").includes(`.f-rule-${t} {`));
}

suite("a finding's evidence renders the spec's example");
{
  const ev = example("Finding").evidence;
  const sec = F.evidenceSection(ev).textContent;
  const want = [ev.label, ev.note, ev.settle,
    ...ev.groups.flatMap((g) => [g.label, ...g.items.map((i) => i.text)])];
  const missing = want.filter((w) => w && !sec.includes(w));
  check("Finding (E1): the heading, every group, quote, note and next check is printed", missing.length === 0,
    missing.slice(0, 3).join(" | "));
  const lines = ev.groups.flatMap((g) => g.items.map((i) => i.source)).filter((s) => s && !sec.includes(s));
  check("Finding (E1): every source line is printed", lines.length === 0, lines.slice(0, 3).join(" | "));
  const strip = F.evidenceStrip(ev, () => {}).textContent;
  check("Finding (E4): the strip prints the lead and the summary", strip.includes(ev.lead.text) && strip.includes(ev.summary));
  const un = example("Evidence");
  const us = F.evidenceSection(un).textContent;
  check("Evidence (unresolved): the run's heading, the line and the fold's title are printed",
    [un.label, un.unresolved.line, un.unresolved.all.label, un.note, un.settle].every((w) => us.includes(w)));
  check("Evidence (unresolved): no quote is printed until the fold opens",
    un.unresolved.all.groups.every((g) => g.items.every((i) => !us.includes(i.text))));
}

suite("board renders the spec's eval example");
const B = evaluate(extractFunction("evalModel", board) + "\n" + extractFunction("barsModel", board) + "\n" +
  extractFunction("lineModel", board) + "\n" + extractFunction("findingShape", surface) + "\n" +
  ["pairModel", "pairSide", "digestLines", "pickBody"].map((n) => extractFunction(n, board)).join("\n"),
  ["evalModel", "pairSide", "pickBody"],
  { PAIR_WIDGET: "pair-v1", RUN_NAMES: ["First run", "Second run"], PAIR_HEADLINES: 3, DIGEST_LINES: 3 });
const num = B.evalModel("number", example("Eval"));
check("a number keeps its value and comparison", num.value === example("Eval").value && num.compare === example("Eval").compare);
{
  const ex = example("PairEval");
  const pm = B.evalModel("pair", ex);
  const sides = [B.pairSide(pm.pair, 0), B.pairSide(pm.pair, 1)];
  const shown = JSON.stringify(sides);
  check("a pair keeps its job words, its waiting count and both runs in order", pm.suffix === ex.pair.job_label
    && pm.waiting === ex.waiting && sides.map((s) => s.key).join() === ex.pair.runs.map((r) => r.key).join());
  check("every finding of both runs reaches the sheet", ex.pair.runs.every((r, i) =>
    r.findings.every((f) => sides[i].findings.some((g) => g.headline === f.headline))));
  check("the matched findings fold on the card", sides[0].shared === "+ 1 the second run also found");
  check("a run key is never printed", ex.pair.runs.every((r) => !JSON.stringify(sides.map((s) =>
    [s.label, s.tab, s.headlines, s.more, s.shared, s.findings])).includes(r.key)) && shown.length > 0);
  const pickOp = spec.paths["/pairs/{pair}/pick"].post;
  const body = B.pickBody(pm.pair, ex.pair.runs[1].key, { note: null, ms: 41200, opened: { [ex.pair.runs[0].key]: 9300 },
    from: "card", changedFrom: null, width: 412 });
  const allowed = Object.keys(pickOp.requestBody.content["application/json"].schema.properties);
  check("the pick body the page sends names only fields the spec's pick body has",
    Object.keys(body).every((k) => allowed.includes(k)));
}
{
  const C = evaluate([...["candModel", "tallyView", "owesNotice"].map((n) => extractFunction(n, board)),
    extractFunction("httpsUrl", read("dispatch.js"))].join("\n"),
    ["candModel", "tallyView", "owesNotice"]);
  const ex = example("Candidate");
  const c = C.candModel(ex);
  check("a candidate keeps its words, its edit and its counts", c.headline === ex.headline && c.why === ex.why && c.meta === ex.meta
    && JSON.stringify(c.edit.parts) === JSON.stringify(ex.edit.parts) && c.tally.judged === ex.tally.judged
    && c.bar.words === ex.bar.words && c.steady === ex.steady && c.cites.map((x) => x.kind + ":" + x.text).join("|")
      === ex.cites.map((x) => x.kind + ":" + x.text).join("|") && c.cites[0].times === 2 && c.cites[1].jobLabel === "weekly review");
  check("the example under test owes no J5 card", !C.owesNotice(c) && C.tallyView(c.tally).rows.length === 3);
}

done();
