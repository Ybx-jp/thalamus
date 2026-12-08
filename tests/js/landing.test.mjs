// Job branches on the console (static/dispatch.js): where a sensorium job's commits stand,
// in the words the designer's handoff fixes (N11), and the card a branch in conflict
// becomes once it is sent to a scope (L5, S3's anatomy). The words are composed here from
// the jobs source's facts and flags, so the words are what is asserted; the card renderers
// run over a DOM small enough to read in full below, against the spec's own examples.

import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { extractFunction, evaluate, suite, check, done } from "./harness.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PKG = path.resolve(HERE, "../../packages/thalamus-console/src/thalamus_console");
const STATIC = path.join(PKG, "static");
const read = (f) => fs.readFileSync(path.join(STATIC, f), "utf8");
const dispatch = read("dispatch.js");
const surface = read("surface.js");
const jobs = read("jobs.js");
const spec = JSON.parse(fs.readFileSync(path.join(PKG, "jobs_source.openapi.json"), "utf8"));
const example = (name) => spec.components.schemas[name].examples[0];

// ---- a DOM just big enough for h() and the cards ----
class Node {}
class Text extends Node {
  constructor(s) { super(); this.data = String(s); }
  get textContent() { return this.data; }
}
class El extends Node {
  constructor(tag) {
    super();
    this.tagName = tag; this.children = []; this.attrs = {}; this.className = ""; this.dataset = {}; this.listeners = {};
    this.style = { setProperty: (k, v) => { this.style[k] = v; } };
    this.classList = { toggle: () => {}, add: () => {}, remove: () => {}, contains: () => false };
  }
  appendChild(c) { this.children.push(c); return c; }
  append(...c) { this.children.push(...c); }
  replaceChildren(...c) { this.children = c; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k]; }
  addEventListener(k, fn) { this.listeners[k] = fn; }
  remove() {}
  set textContent(s) { this.children = [new Text(s)]; }
  get textContent() { return this.children.map((c) => c.textContent).join(""); }
}
const document = { createElement: (t) => new El(t), createTextNode: (s) => new Text(s), body: new El("body") };
const all = (el, pred, out = []) => {
  if (el instanceof El) { if (pred(el)) out.push(el); el.children.forEach((c) => all(c, pred, out)); }
  return out;
};
const byClass = (el, c) => all(el, (e) => e.className.split(" ").includes(c));
const buttons = (el) => all(el, (e) => e.tagName === "button").map((b) => b.textContent);

const NAMES = ["httpsUrl", "dispatchModel", "dispatchMoving", "dispatchActs", "dispatchState", "dispatchButtons",
  "featureOf", "landingModel", "listWords", "filesText", "homePath", "whenWords", "dayTime", "ageWords", "landingWords", "bodyText",
  "branchEntry", "filesEl", "branchSent", "paintBranch", "notLiveBlock", "refusedBlock", "attemptEl", "fillBranch",
  "landingWidget", "otherBranchRow", "bothSides", "diffCard", "commonIndent"];
const constOf = (name) => {
  const m = new RegExp(`^const ${name} = ([\\s\\S]*?);[ \\t]*(?://[^\\n]*)?$`, "m").exec(dispatch);
  if (!m) throw new Error(`const ${name} not found`);
  return new Function(`return ${m[1]};`)();
};
const BRANCHES = new Map();
const asked = [];
const answers = new Map();   // path -> what the stub source answers
const api = async (path) => { asked.push(path); if (!answers.has(path)) throw new Error("404"); return answers.get(path); };
const settle = () => new Promise((r) => setTimeout(r, 0));
const F = evaluate([...["h", "appendKids"].map((n) => extractFunction(n, surface)),
  ...NAMES.map((n) => extractFunction(n, dispatch))].join("\n"), NAMES, {
  document, Node, URL, BRANCHES, api,
  FEATURE_MAX: constOf("FEATURE_MAX"), WEEKDAYS: constOf("WEEKDAYS"), MONTHS: constOf("MONTHS"),
  FILES_SHOWN: constOf("FILES_SHOWN"), LANDING_ID: constOf("LANDING_ID"),
  sendBranch: () => {}, tryMerging: () => {}, branchAct: () => {}, openBothChanges: () => {},
});

const HOUR = 3600e3, DAY = 86400e3;
const NOW = new Date(2026, 11, 1, 20, 4).getTime();   // Tue Dec 1 2026, 20:04 local
// What the source's landing blocks name each branch (`feature`), as the source answers it.
const SOURCE_FEATURES = {
  "jobs/notes-add": { name: "Notes additions", plural: true },
  "jobs/notes-refine": { name: "Notes edits", plural: true },
  "jobs/tune": { name: "Tuning", plural: false, of: "tuning" },
  "jobs/ab-review": { name: "A change that shipped by itself", plural: false, of: "change shipped by itself" },
};
const row = (o) => F.landingModel(Object.assign({ feature: SOURCE_FEATURES[(o && o.branch) || "jobs/notes-refine"] || null }, {
  id: "notes-repo--notes-refine", branch: "jobs/notes-refine",
  repo: { id: "notes-repo", name: "notes-repo", path: "/home/op/code/notes-repo" },
  job: "notes-refine", owner: "notes", state: "conflict", files: ["notes.md"],
  reason: null, ahead: 3, oldest_ms: NOW - 2 * DAY, tip: "a91e0d2", needs_you: true, can_send: true, can_merge: false,
}, o));
const say = (m, full) => {
  const w = F.landingWords(m, NOW, full);
  return Object.assign({}, w, { text: F.bodyText(w.body) });
};

suite("job branches — the feature name heads the row, never the branch (N11 §2)");
const ADDS = { name: "Notes additions", plural: true };
const TUNE = { name: "Tuning", plural: false, of: "tuning" };
check("the source's feature names the branch", F.featureOf("jobs/notes-add", "x", [], ADDS).name === "Notes additions"
  && F.featureOf("jobs/notes-add", "x", [], ADDS).plural === true);
check("tune is <job> tuning, from the row's tuned", F.featureOf("jobs/tune", "tune-job", ["weekly-digest"], TUNE).name
  === "weekly-digest tuning");
check("two tuned jobs are joined", F.featureOf("jobs/tune", "tune-job", ["a", "b"], TUNE).name === "a and b tuning");
check("tune with nothing tuned is the feature's name", F.featureOf("jobs/tune", "tune-job", [], TUNE).name === "Tuning");
check("the board reads tuned and the feature off the row", F.landingWords(F.landingModel({ id: "x--tune", branch: "jobs/tune",
  state: "waiting", tuned: ["weekly-digest"], feature: TUNE, needs_you: true }), Date.now(), false).heading
  === "weekly-digest tuning needs you");
check("a feature without a usable name is ignored", F.featureOf("jobs/a", "a", [], { name: "" }).name === "a's commits"
  && F.featureOf("jobs/a", "a", [], { name: "x".repeat(81) }).name === "a's commits" && F.featureOf("jobs/a", "a", [], "Edits").name === "a's commits");
check("a branch with no feature is its job's commits", F.featureOf("jobs/daily-set", "daily-set").name
  === "daily-set's commits");
check("an undeclared branch is named from jobs/<name>, without the jobs/", F.featureOf("jobs/scratch", null).name
  === "scratch's commits");
for (const st of ["conflict", "waiting", "merged"]) {
  const w = say(row({ state: st, can_send: st === "conflict", can_merge: st === "waiting", needs_you: false }), true);
  check(`${st}: no heading carries the branch`, !w.heading.includes("jobs/") && !w.heading.includes("notes-refine"));
}

suite("job branches — a conflict (N11 §1)");
{
  const w = say(row({}), false);
  check("heading: <Feature> can't merge by themselves", w.heading === "Notes edits can't merge by themselves", w.heading);
  check("one sentence naming the file, and who can merge it",
    w.text === "It and main changed the same lines of notes.md. notes can merge it.", w.text);
  check("warn rule", w.tone === "warn");
  check("one push: Send to <owner>, primary", w.action && w.action.label === "Send to notes" && w.action.primary);
  check("the board's mono line: repo · since <day>", w.meta.length === 1 && w.meta[0] === "notes-repo · since Sun Nov 29", w.meta[0]);
  check("the board offers no See both changes", w.see === false);
  const f = say(row({}), true);
  check("in full: the owner's part is its own muted sentence", f.text === "It and main changed the same lines of notes.md."
    && f.more.startsWith("notes can combine both sides and merge it."), f.more);
  check("in full: since, then branch · sha, in mono", f.meta[0] === "since Sun Nov 29 20:04" && f.meta[1] === "jobs/notes-refine · a91e0d2",
    f.meta.join(" | "));
  check("in full: See both changes and who owns the job", f.see && f.owns === "notes owns notes-refine.");
  check("a singular feature can't merge by itself", say(row({ branch: "jobs/tune", job: "tune-job" }), false).heading
    === "Tuning can't merge by itself");
  check("no Send without can_send", say(row({ can_send: false }), false).action === null);
}

suite("job branches — waiting on edits in progress, and needs you");
{
  const base = { state: "waiting", can_send: false, can_merge: true, needs_you: false, branch: "jobs/notes-add",
    job: "notes-add", oldest_ms: NOW - 2 * HOUR };
  const w = say(row(base), false);
  check("heading: <Feature> are waiting", w.heading === "Notes additions are waiting", w.heading);
  check("muted rule", w.tone === "muted");
  check("names the file and the checkout of main", w.text === "notes.md has edits in progress in ~/code/notes-repo.", w.text);
  check("the board pushes nothing on a waiting row that does not need him", w.action === null);
  check("the board's mono line: repo · waiting since <time today>", w.meta[0] === "notes-repo · waiting since 18:04", w.meta[0]);
  const nt = say(row(Object.assign({}, base, { next_try_ms: new Date(2026, 11, 8, 20, 0).getTime() })), false);
  check("with the next scheduled run: · next try <day time>", nt.meta[0]
    === "notes-repo · waiting since 18:04 · next try Tue Dec 8 20:00", nt.meta[0]);
  const ntf = say(row(Object.assign({}, base, { next_try_ms: new Date(2026, 11, 8, 20, 0).getTime() })), true);
  check("in full: waiting since · next try, then branch · sha", ntf.meta[0] === "waiting since 18:04 · next try Tue Dec 8 20:00"
    && ntf.meta[1] === "jobs/notes-add · a91e0d2", ntf.meta.join(" | "));
  const f = say(row(base), true);
  check("in full: Try merging now, not primary", f.action && f.action.label === "Try merging now" && !f.action.primary);
  check("in full: it merges by itself once the edits are committed or dropped",
    f.more === "They merge by themselves once those edits are committed or dropped and another job runs in notes-repo.", f.more);
  check("a singular feature: It merges by itself",
    say(row(Object.assign({}, base, { branch: "jobs/tune", job: "tune-job" })), true).more.startsWith("It merges by itself"));
  const two = say(row(Object.assign({}, base, { files: ["a.md", "b.md"] })), false);
  check("two files have edits", two.text.startsWith("a.md and b.md have edits in progress"), two.text);
  const five = say(row(Object.assign({}, base, { files: ["a", "b", "c", "d", "e"] })), false);
  check("past three files: and N more", five.text.startsWith("a, b, c and 2 more have edits"), five.text);
  const n = say(row(Object.assign({}, base, { needs_you: true, oldest_ms: NOW - 8 * DAY, branch: "jobs/tune", job: "tune-job",
    files: ["prompts/weekly-digest-assess.md"] })), false);
  check("needs you: heading", n.heading === "Tuning needs you", n.heading);
  check("needs you: how long, and what to do", n.text
    === "Still waiting: prompts/weekly-digest-assess.md has had edits in progress for 8 days. Commit or drop them.", n.text);
  check("needs you: warn rule and Try merging now", n.tone === "warn" && n.action && n.action.label === "Try merging now");
  const r = say(row(Object.assign({}, base, { files: [], reason: "no job has merged it yet" })), true);
  check("a reason with no files is printed as its own sentence, not as git refusing",
    r.text === "No job has merged it yet." && !r.text.includes("git refused"), r.text);
  check("ages: minutes, hours, then days", F.ageWords(NOW - 5 * 60e3, NOW) === "5 min" && F.ageWords(NOW - 3 * HOUR, NOW) === "3 h"
    && F.ageWords(NOW - DAY, NOW) === "1 day" && F.ageWords(NOW - 9 * DAY, NOW) === "9 days");
}

suite("job branches — merged");
{
  const w = say(row({ state: "merged", can_send: false, commit: { sha: "5be21a0", on_main: true, undo: { available: true, reason: null, commits: 3 } } }), true);
  check("<Feature> are in main", w.heading === "Notes edits are in main" && w.tone === "ok");
  check("its mono line is branch · the commit", w.meta[0] === "jobs/notes-refine · 5be21a0", w.meta[0]);
  check("no push", w.action === null && !w.see);
  const ran = say(row({ state: "merged", branch: "jobs/notes-add", sha: "5be21a0", commits: 3, tip: "zzz" }), false);
  check("a branch a run merged: merged N commits as <sha>", ran.heading === "Notes additions are in main"
    && ran.meta[0] === "merged 3 commits as 5be21a0", ran.meta[0]);
  const one = say(row({ state: "merged", sha: "5be21a0", commits: 1 }), false);
  check("one commit is a commit", one.meta[0] === "merged 1 commit as 5be21a0");
}

suite("job branches — the paths and times");
check("the home directory is ~", F.homePath("/home/op/code/instance-repo") === "~/code/instance-repo"
  && F.homePath("/srv/x") === "/srv/x");
check("today is a time, another day a date", F.whenWords(NOW - HOUR, NOW, true) === "19:04"
  && F.whenWords(new Date(2026, 10, 30, 10, 2).getTime(), NOW, false) === "Mon Nov 30"
  && F.whenWords(new Date(2026, 10, 30, 10, 2).getTime(), NOW, true) === "Mon Nov 30 10:02");
check("no time is no words", F.whenWords(null, NOW) === "");
check("a check time is a weekday and a time", F.dayTime(new Date(2026, 10, 30, 20, 4).getTime()) === "Mon 20:04");
check("a row that is not one is null", F.landingModel(null) === null && F.landingModel({ id: "../x" }) === null);

suite("job branches — a dispatch of a branch reads the console's job-branch fields");
{
  const d = F.dispatchModel({ state: "done", rank: 2, heading: "Merged · 7f3c1a2", evidence: ["4 commits merged"],
    actions: [{ id: "undo", label: "Undo the merge (4 commits)", side_effect: true }], kind: "job-branch", id: "r--j",
    subject: { repo: "notes-repo", title: "t", branch: "resolve/r--j" }, merged: { sha: "7f3c1a2", commits: 4 }, reverted: null });
  check("the merge it made", d.merged.sha === "7f3c1a2" && d.merged.commits === 4 && d.reverted === null);
  check("the repository", d.repo === "notes-repo");
  check("muted only when the console says so", F.dispatchModel({ state: "merging", tone: "muted" }).tone === "muted"
    && F.dispatchModel({ state: "merging", tone: "loud" }).tone === null);
}

suite("job branches — the board's widget renders the spec's example (L4)");
{
  const list = example("LandingList");
  const el = F.landingWidget(list, {}, null, NOW);
  const text = el.textContent;
  check("its title and the count of branches", text.includes("Job commits not in main yet") && text.includes("1 branch"));
  check("the row's heading and its file", text.includes("Notes edits can't merge by themselves") && text.includes("notes.md"));
  check("one push, Send to the owner", JSON.stringify(buttons(el)) === JSON.stringify(["Send to notes"]), buttons(el).join("|"));
  check("the row carries a warn rule", byClass(el, "lb-warn").length === 1);
  const none = F.landingWidget({ checked_ms: NOW - 60e3, needs_you: 0, repos: [{ id: "r", name: "r", path: "/r", branches: [], total: 3 },
    { id: "s", name: "s", path: "/s", branches: [], total: 1 }] }, {}, null, NOW);
  check("empty: a ✓ line, every repository's job branches, and when the source last looked",
    none.textContent.includes("Every job's commits are in main") && none.textContent.includes("4 job branches · checked Tue 20:03"),
    none.textContent);
  const err = F.landingWidget(null, {}, new Error("unreachable"), NOW);
  check("a source that fails says so, never the ✓ line", err.textContent.includes("unreachable")
    && !err.textContent.includes("Every job's commits are in main"));
}

suite("job branches — a sent conflict is one card changing in place (L5)");
{
  BRANCHES.clear();
  const list = example("LandingList");
  const id = list.repos[0].branches[0].id;
  const card = (d) => F.dispatchModel(Object.assign({ scope: "notes", elapsed: "", heading: "", now: "", evidence: [],
    needs: null, actions: [], session: { id: null }, pr: null, kind: "job-branch", id,
    subject: { repo: "notes-repo" }, merged: null, reverted: null }, d));
  let el = F.landingWidget(list, { [id]: card({ state: "working", rank: 1, heading: "notes is resolving the conflict",
    elapsed: "6 min", now: "combining both versions", actions: [{ id: "watch", label: "Watch the session" }, { id: "stop", label: "Stop", side_effect: true }] }) }, null, NOW);
  const t1 = el.textContent;
  check("on it: S3's line, the feature heading and the console's words", t1.includes("notes-refine · notes-repo")
    && t1.includes("Notes edits can't merge by themselves") && t1.includes("notes is resolving the conflict · 6 min")
    && t1.includes("Now: combining both versions"));
  check("on it: Watch the session, Stop", JSON.stringify(buttons(el)) === JSON.stringify(["Watch the session", "Stop"]));
  check("on it: the card's state is the console's", byClass(el, "lb")[0].dataset.state === "working");
  answers.set("landing/" + id, Object.assign({}, list.repos[0].branches[0], { state: "merged" }));
  el = F.landingWidget({ checked_ms: NOW, repos: [] }, { [id]: card({ state: "done", rank: 2, heading: "Merged · 7f3c1a2",
    evidence: ["4 commits merged"], actions: [{ id: "undo", label: "Undo the merge (4 commits)", side_effect: true }],
    merged: { sha: "7f3c1a2", commits: 4 } }) }, null, NOW);
  check("a merged card the listing no longer holds asks for its branch by id, never reads the id",
    asked.includes("landing/" + id));
  await settle();
  const t3 = el.textContent;
  check("merged: kept on the board after the listing lets it go, as <Feature> are in main",
    t3.includes("Notes edits are in main") && t3.includes("Merged · 7f3c1a2") && t3.includes("4 commits merged"));
  check("merged: Undo the merge (N commits)", buttons(el).includes("Undo the merge (4 commits)"));
  const undoBtn = all(el, (e) => e.tagName === "button" && e.textContent === "Undo the merge (4 commits)")[0];
  check("merged: Undo is the outline style, never primary", undoBtn && !undoBtn.className.includes("primary"));
  check("merged: the empty state still says every branch is in main", t3.includes("Every job's commits are in main"));
  const cur = BRANCHES.get(id);
  cur.refused = "a later change touches the same lines in notes.md";
  F.paintBranch(id);
  check("an Undo the server refused is a red block in place, with its reason", byClass(cur.el, "lb-refused").length === 1
    && cur.el.textContent.includes("Undo didn't run") && cur.el.textContent.includes("a later change touches the same lines"));
  el = F.landingWidget(list, { [id]: card({ state: "needs_you", rank: 0, heading: "notes needs you",
    needs: { text: "Which is true is your call.", actions: [{ id: "say:0", label: "Keep main's" }, { id: "say:1", label: "Keep the job's" }] },
    actions: [{ id: "watch", label: "Watch the session" }, { id: "stop", label: "Stop", side_effect: true }] }) }, null, NOW);
  check("needs you: the two answers, Reply › as a link, then the console's own", JSON.stringify(buttons(el))
    === JSON.stringify(["Keep main's", "Keep the job's", "Reply ›", "Watch the session", "Stop"]) && el.textContent.includes("Which is true is your call."),
    buttons(el).join("|"));
  const reply = all(el, (e) => e.tagName === "button" && e.textContent === "Reply ›")[0];
  check("Reply is a text link, not a button's box", reply && reply.className.includes("s-link") && !reply.className.includes("s-btn"));
  const first = all(el, (e) => e.tagName === "button" && e.textContent === "Keep main's")[0];
  check("the first answer is primary", first.className.includes("primary"));
  el = F.landingWidget(list, { [id]: card({ state: "stopped", rank: null, heading: "Stopped · notes",
    actions: [{ id: "retry", label: "Send again", side_effect: true }] }) }, null, NOW);
  check("stopped is not on the board's dispatch list, so the row is the branch again, Send works",
    buttons(el).includes("Send to notes"));
}

suite("job branches — the run page's card in full, and the other branches (L1, L2)");
{
  BRANCHES.clear();
  const cur = F.branchEntry(row({ needs_you: false }), true);
  const t = cur.el.textContent;
  check("See both changes, beside Send", JSON.stringify(buttons(cur.el)) === JSON.stringify(["Send to notes", "See both changes ›"]));
  check("the owner line names where the merge command is", t.includes("notes owns notes-refine.")
    && t.includes("is in See both changes"));
  check("two mono lines outside the rule", byClass(cur.el, "lb-meta").length === 2);
  const merged = F.branchEntry(row({ id: "r--m", state: "merged", branch: "jobs/notes-add", can_send: false, tip: "5be21a0" }), true);
  check("merged: a ✓ line, no buttons", merged.el.textContent.includes("✓") && merged.el.textContent.includes("Notes additions are in main")
    && buttons(merged.el).length === 0);
  const ranIn = F.otherBranchRow(row({ state: "merged", branch: "jobs/notes-add", sha: "5be21a0", commits: 3 }), NOW).textContent;
  check("another branch this run merged: ✓ <Feature> are in main · merged N commits as <sha>",
    ranIn.includes("✓") && ranIn.includes("Notes additions are in main") && ranIn.includes("merged 3 commits as 5be21a0"), ranIn);
  const other = F.otherBranchRow(row({}), NOW).textContent;
  check("another branch: heading and one line, no push", other.includes("Notes edits can't merge by themselves")
    && other.includes("same lines changed on both sides · since Sun Nov 29"));
  const many = F.filesEl(["a", "b", "c", "d"]);
  check("past three files the rest are behind and N more ›", many.textContent === "a, b, c and 1 more ›");
  many.children[1].listeners.click();
  check("which opens them all in place", many.children[0].textContent === "a, b, c and d");
}

suite("job branches — See both changes shows each file's two sides (J4's block)");
{
  const diff = spec.components.schemas.LandingDiff.examples[0];
  const kids = F.bothSides(diff, null, "jobs/notes-refine");
  const t = kids.map((k) => k.textContent).join(" ");
  check("main's side and the branch's side, each a diff block", t.includes("On main") && t.includes("On jobs/notes-refine")
    && t.includes("- first, second") && t.includes("### A new section"), t);
  check("a side with no change says so", F.bothSides({ branch: "b", files: [{ path: "a", main: null, branch: diff.files[0].branch }] }, null, "b")
    .map((k) => k.textContent).join(" ").includes("No change on this side."));
  check("a diff that fails to load says so", F.bothSides(null, new Error("unreachable"), "b")[0].textContent.includes("unreachable"));
}

suite("job branches — J5's change that shipped by itself, not live yet (L3b)");
{
  const m = row({ id: "instance-repo--ab-review", branch: "jobs/ab-review", state: "waiting", can_send: false, can_merge: true,
    needs_you: false, files: ["prompts/qe-dive.md"], repo: { name: "instance-repo", path: "/home/op/code/instance-repo" } });
  const t = F.notLiveBlock(m, "qe dive runs the old setup until this merges.", NOW).textContent;
  check("Not live yet, the file and checkout, then what still runs", t.startsWith("Not live yet: waiting to merge into main")
    && t.includes("prompts/qe-dive.md has edits in progress in ~/code/instance-repo. qe dive runs the old setup until this merges."), t);
  check("before the branch loads: the heading and what still runs", F.notLiveBlock(null, "qe dive runs the old setup until this merges.", NOW)
    .textContent === "Not live yet: waiting to merge into mainqe dive runs the old setup until this merges.");
}

suite("job branches — the change page (L3)");
{
  BRANCHES.clear();
  const env = evaluate([...["h", "appendKids", "toast", "switchEl"].map((n) => extractFunction(n, surface)),
    ...["changeFoot", "armTwice"].map((n) => extractFunction(n, jobs))].join("\n"), ["changeFoot"],
  { document, Node, apiPost: async () => ({}), route: () => {}, setTimeout: () => 0, clearTimeout: () => {} });
  const d = Object.assign({}, example("ChangeReceipt"), { live: false,
    revert: { available: false, reason: "not live yet: the job branch holding it has not merged" } });
  const foot = env.changeFoot(d, "jobs/tune").textContent;
  check("Revert says why there is nothing to revert, naming the branch", foot.includes(
    "Nothing to revert yet: 43ade4c is only on jobs/tune, not in main. Revert comes back once it merges."), foot);
  check("without the branch, the source's own reason", env.changeFoot(d, null).textContent.includes(d.revert.reason));
  const disabled = all(env.changeFoot(d, "jobs/tune"), (e) => e.tagName === "button" && e.textContent === "Revert")[0];
  check("Revert is disabled", disabled && "disabled" in disabled.attrs);
  const cl = evaluate([...["h", "appendKids"].map((n) => extractFunction(n, surface)), extractFunction("changeLanding", jobs)].join("\n"),
    ["changeLanding"], { document, Node, api, landingModel: F.landingModel, branchEntry: F.branchEntry, paintBranch: F.paintBranch });
  answers.set("landing/instance-repo--tune", row({ id: "instance-repo--tune", branch: "jobs/tune", state: "waiting", can_send: false,
    can_merge: true, needs_you: false, tuned: ["career-discover"] }));
  const got = await cl.changeLanding(Object.assign({}, example("ChangeReceipt"), { live: false, landing: "instance-repo--tune", job: "career-discover" }));
  check("the receipt's landing id is what the page asks for", asked.includes("landing/instance-repo--tune") && got.branch === "jobs/tune");
  const bare = await cl.changeLanding(Object.assign({}, example("ChangeReceipt"), { live: false, landing: null, job: "career-discover" }));
  check("no landing id: Not live yet alone, and Revert keeps the source's reason", bare.branch === null
    && bare.el.textContent.includes("Not live yet: waiting to merge into main"));
  const cur = F.branchEntry(row({ id: "instance-repo--tune", branch: "jobs/tune", job: "tune-job", state: "waiting",
    can_send: false, can_merge: true, needs_you: false, files: ["prompts/career-discover-plan.md"],
    repo: { name: "instance-repo", path: "/home/op/code/instance-repo" }, tip: "43ade4c" }), true);
  cur.lead = "career-discover keeps running the old setup until this merges.";
  F.paintBranch("instance-repo--tune");
  const t = cur.el.textContent;
  check("headed Not live yet, the lead first, then the file", t.includes("Not live yet: waiting to merge into main")
    && t.includes("career-discover keeps running the old setup until this merges. prompts/career-discover-plan.md has edits in progress in ~/code/instance-repo."), t);
  check("Try merging now, and jobs/tune · sha in mono", buttons(cur.el).includes("Try merging now") && t.includes("jobs/tune · 43ade4c"));
}

done();
