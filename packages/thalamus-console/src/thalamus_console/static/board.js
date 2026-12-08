// The board: widgets the operator pins over what his jobs measure (Penpot B1–B4, D2).
//
// The jobs source reduces and this page renders. A widget is a kind plus a binding;
// the page asks the source to evaluate each one (`POST board/eval`) and draws the
// result. It never computes a number, never decides a status, and never branches on a
// word the source sent — every word on a widget is the source's, printed verbatim.
// The wire shapes are scratchpad/contract.md §Board and §App widgets, mirrored in
// docs/console.md.
//
// Layout model: a widget's x, y, w, h are cells of the DESKTOP grid (4 columns, w 1–4,
// h 1–3). The phone does not have a layout of its own; it reads the same boxes in
// row-major order and flows them two columns wide (see `phoneOrder`), so one saved
// layout serves both and editing on either moves the same widgets.
"use strict";

const COLS = 4;
const MAX_H = 3;
const ROW_PX = 72;          // one grid row; h2 = 160 px and h3 = 248 px, D2's two card heights
const GAP_PX = 16;
const WRITE_CAP_BYTES = 4096;
const WRITE_MIN_MS = 1000;
const APP_ID = /^[A-Za-z0-9._-]+$/;
const DESKTOP = window.matchMedia("(min-width: 1024px)");

// The range chip's choices, sent to eval as `range`. The comps draw one value
// ("8 weeks") and are silent on the rest; these span a week to a year because the
// widgets they drive are weekly and monthly series. Defined here, not by the source,
// because a range is a request parameter the source interprets, like a page size.
const RANGES = [
  { id: "1w", label: "1 week" },
  { id: "4w", label: "4 weeks" },
  { id: "8w", label: "8 weeks" },
  { id: "26w", label: "26 weeks" },
  { id: "52w", label: "1 year" },
];

// The eight kinds, with B2's (phone) and D2's (desktop) descriptions — the designer
// wrote both, each for its surface, so each surface prints its own.
const KINDS = [
  { kind: "number", label: "Number", phone: "one value, with a comparison", desk: "one value, with a comparison" },
  { kind: "series", label: "Series", phone: "a line or bars over time", desk: "a line or bars over time" },
  { kind: "table", label: "Table", phone: "rows from a table or a query", desk: "rows from a table or a query" },
  { kind: "tail", label: "Live tail", phone: "the newest raw events", desk: "the newest raw events as they land" },
  { kind: "inbox", label: "Inbox", phone: "findings to rate", desk: "findings to rate useful or not" },
  { kind: "control", label: "Control", phone: "a switch or a run button", desk: "a switch or a run button for a job" },
  { kind: "note", label: "Note", phone: "a question or a pin", desk: "a question or a pin, in words" },
  { kind: "app", label: "App", phone: "a small page, sandboxed", desk: "a small page you or a job built, sandboxed" },
  // N9 draws the card, not its entry here; the descriptions are frontend's, in B2's register.
  { kind: "pair", label: "Pair", phone: "two runs of one job, to judge", desk: "two runs of one job, judged side by side" },
  { kind: "changes", label: "Changes", phone: "a scope's changes being tested", desk: "the changes a scope's retro proposed, being tested" },
  // S3 draws the card, not its entry here; the descriptions are frontend's, in B2's register.
  { kind: "items", label: "Items", phone: "cards a job sends, to act on", desk: "cards a job sends, each with what you can do" },
];

// A new widget's size, in desktop cells. Chosen so each kind's comp content fits
// without a scrollbar at ROW_PX: D2 draws the number and the note at h2, the charts,
// table, inbox and controls at h3, and the app tile needs C1's ~260 px.
const DEFAULT_SIZE = {
  number: [1, 2], series: [2, 2], table: [2, 3], tail: [1, 3],
  inbox: [2, 3], control: [1, 3], note: [1, 2], app: [2, 3], pair: [2, 3], changes: [2, 3], items: [2, 3],
};

// B3 designs the Number editor only. Every other kind gets the same form pattern —
// a stack of labelled selects, a live preview above, one primary button below — with
// the fields its binding needs and nothing more. Title is on every kind. The fields are the bindings
// the source validates: it takes structured fields only, never a
// query, and refuses anything outside them with a reason the preview prints.
const KIND_FIELDS = {
  number: ["title", "source", "value", "where", "period", "window", "compare"],
  series: ["title", "source", "value", "where", "period", "count", "style"],
  table: ["title", "source", "columns", "where", "limit"],
  tail: ["title", "where", "limit"],
  inbox: ["title", "where", "limit"],
  control: ["title", "mute", "run"],
  note: ["title", "text"],
  app: ["title", "app"],
  // A pair widget binds nothing: the source serves the next pair of the chosen scope.
  pair: ["title"],
  // A changes widget lists one scope's (N10 §1); the source refuses one without a scope.
  changes: ["title", "scope"],
  // An items widget binds how many cards it shows; which rows it lists is the source's.
  items: ["title", "limit"],
};
// Row limits per kind, inside the source's bounds (table and tail 1–50, inbox 1–20, items
// 1–50). The second of each is the source's default, which the editor starts from.
const LIMITS = { table: [5, 10, 20, 50], tail: [6, 12, 20, 50], inbox: [3, 5, 10, 20], items: [1, 3, 5, 10] };
// The periods a series spans, and how many earlier periods a number sums to compare.
const COUNTS = [4, 6, 8, 12, 18, 26, 52];
const COMPARES = [null, 1, 2, 3, 4, 6, 8, 12, 26, 52];
// Tail and inbox read fixed tables; their "Only rows where" offers that table's filters.
const FIXED_SOURCE = { tail: "events", inbox: "findings" };
// A new widget's title where the designer named one (N5: the inbox is "Rate what jobs
// found"); every other kind starts untitled and prints its kind until he names it.
const DEFAULT_TITLE = { inbox: "Rate what jobs found", pair: "Which run did better?", changes: "Changes being tested" };
// How many rows a widget shows once its "N more ›" is tapped: the source's cap for its kind.
// The items widget opens the way the inbox does (designer ruling, 2026-12-01).
const OPEN_LIMIT = { inbox: 20, items: 50 };
// The pair card's version, sent with every pick (N9 §9). A change to what the card shows
// or how it measures takes a new one, so picks made on different cards are told apart.
const PAIR_WIDGET = "pair-v1";
// The two runs, in drawing order. Neither name says anything about an arm (N9 §1).
const RUN_NAMES = ["First run", "Second run"];
// How many headlines a run block shows before "+ N more", and how many lines of a digest.
const PAIR_HEADLINES = 3;
const DIGEST_LINES = 3;

// ---------------------------------------------------------------- layout (pure)

/** Do two boxes share a cell? */
function overlaps(a, b) {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
}

/** A box held to the grid: w 1–cols, h 1–maxH, inside the columns, never above row 0. */
function clampBox(box, cols, maxH) {
  const int = (v, d) => (Number.isFinite(Number(v)) ? Math.round(Number(v)) : d);
  const w = Math.min(cols, Math.max(1, int(box.w, 1)));
  const h = Math.min(maxH, Math.max(1, int(box.h, 1)));
  const x = Math.min(cols - w, Math.max(0, int(box.x, 0)));
  const y = Math.max(0, int(box.y, 0));
  return { x, y, w, h };
}

/**
 * Put widget `id` at (x, y) with size (w, h) and push whatever it lands on downward,
 * cascading, until nothing overlaps. Returns new objects; the input is untouched, so
 * a drag can re-place from its starting snapshot on every cell it crosses.
 *
 * The collision rule is react-grid-layout's and gridstack's vertical push: the moved
 * widget wins its cells, the others give way downward in reading order. Unlike both,
 * nothing floats back up afterwards — D2 draws an empty cell on the board ("drop a
 * widget here"), so a gap he leaves is his, and the board does not repack itself
 * under his hand.
 */
function placeWidget(widgets, id, x, y, w, h, cols, maxH) {
  const out = widgets.map((o) => Object.assign({}, o));
  const moved = out.find((o) => o.id === id);
  if (!moved) return out;
  Object.assign(moved, clampBox({ x, y, w, h }, cols, maxH));
  const settled = [moved];
  const rest = out.filter((o) => o !== moved).sort((a, b) => a.y - b.y || a.x - b.x);
  for (const o of rest) {
    for (;;) {
      const hits = settled.filter((s) => overlaps(s, o));
      if (!hits.length) break;
      o.y = Math.max(...hits.map((s) => s.y + s.h));
    }
    settled.push(o);
  }
  return out;
}

/** The first top-left cell, in reading order, where a w×h box overlaps nothing. */
function firstFreeSlot(widgets, w, h, cols) {
  const bottom = widgets.reduce((m, o) => Math.max(m, o.y + o.h), 0);
  for (let y = 0; y <= bottom; y++) {
    for (let x = 0; x + w <= cols; x++) {
      const box = { x, y, w, h };
      if (!widgets.some((o) => overlaps(o, box))) return { x, y };
    }
  }
  return { x: 0, y: bottom };
}

/**
 * Widgets as stored may be missing a box or overlap (a board written by hand, or by
 * an older page). Clamp each, then settle them in reading order with the same push
 * the drag uses, so what is drawn is always a legal layout.
 */
function normalizeLayout(widgets, cols, maxH) {
  const placed = [];
  for (const w of widgets) {
    const size = clampBox(w, cols, maxH);
    const hasBox = Number.isFinite(Number(w.x)) && Number.isFinite(Number(w.y));
    const at = hasBox ? size : Object.assign(size, firstFreeSlot(placed, size.w, size.h, cols));
    const o = Object.assign({}, w, at);
    for (;;) {
      const hits = placed.filter((s) => overlaps(s, o));
      if (!hits.length) break;
      o.y = Math.max(...hits.map((s) => s.y + s.h));
    }
    placed.push(o);
  }
  return placed;
}

/** The phone's order: the desktop boxes read row by row, left to right. */
function phoneOrder(widgets) {
  return widgets.slice().sort((a, b) => a.y - b.y || a.x - b.x).map((w) => w.id);
}

// The phone's flow: reading order, except that a narrow card pulls the next narrow card
// from its own desktop row up beside it (B1 puts the two numbers side by side and the
// wide series under them). A narrow card left with no narrow neighbour stretches to
// both columns rather than leaving a dead one. Display only; the stored layout is
// untouched. Returns the order and each card's span (1 or 2).
function phoneFlow(widgets) {
  const byId = new Map(widgets.map((w) => [w.id, w]));
  const queue = phoneOrder(widgets).map((id) => byId.get(id));
  const order = [];
  const spans = {};
  while (queue.length) {
    const w = queue.shift();
    order.push(w.id);
    if (Math.min(2, w.w) === 2) { spans[w.id] = 2; continue; }
    const k = queue.findIndex((o) => o.y === w.y && Math.min(2, o.w) === 1);
    if (k < 0) { spans[w.id] = 2; continue; }
    const [mate] = queue.splice(k, 1);
    order.push(mate.id);
    spans[w.id] = 1;
    spans[mate.id] = 1;
  }
  return { order, spans };
}

/** The grid cell under a point, given the grid's box and its metrics. */
function cellAt(px, py, rect, cols, rowPx, gapPx) {
  const colW = (rect.width - gapPx * (cols - 1)) / cols;
  const x = Math.floor((px - rect.left + gapPx / 2) / (colW + gapPx));
  const y = Math.floor((py - rect.top + gapPx / 2) / (rowPx + gapPx));
  return { x: Math.min(cols - 1, Math.max(0, x)), y: Math.max(0, y) };
}

// ---------------------------------------------------------- render model (pure)

/** Bars, scaled to the tallest. The last bar is the current window and is drawn bright. */
function barsModel(items) {
  const list = Array.isArray(items) ? items : [];
  const vals = list.map((it) => Math.max(0, Number(it && it.value) || 0));
  const max = Math.max(0, ...vals);
  return list.map((it, i) => ({
    label: String((it && it.label) ?? ""),
    text: it && it.text != null ? String(it.text) : String(vals[i]),
    frac: max > 0 ? vals[i] / max : 0,
    current: i === list.length - 1,
  }));
}

/**
 * A line in unit coordinates (0–1, y downward), with its first and last points
 * labelled with the source's own text. The axis gets four unlabelled gridlines from
 * zero to a little above the top value: the source sends values and their printed
 * text but no axis, and a tick label would be the page inventing a unit.
 */
function lineModel(items) {
  const list = Array.isArray(items) ? items : [];
  const vals = list.map((it) => Number(it && it.value) || 0);
  const lo = Math.min(0, ...vals);
  let hi = Math.max(lo, ...vals);
  hi = hi > lo ? lo + (hi - lo) * 1.1 : lo + 1;
  const fy = (v) => 1 - (v - lo) / (hi - lo);
  const n = list.length;
  const points = vals.map((v, i) => ({ fx: n > 1 ? i / (n - 1) : 0.5, fy: fy(v) }));
  const end = (i) => (n ? { label: String(list[i].label ?? ""), text: String(list[i].text ?? vals[i]),
                           fx: points[i].fx, fy: points[i].fy } : null);
  return {
    points,
    first: end(0),
    last: n > 1 ? end(n - 1) : null,
    grid: [0, 1, 2, 3].map((k) => fy(lo + ((hi - lo) * k) / 3)),
  };
}

/**
 * An eval result as a render model: plain data, no DOM. Unknown fields are dropped
 * here, which is where the board's own rules live — the tail shows time, source and
 * kind and nothing else (N2: "kinds only, no app names on the board"), whatever the
 * source sends.
 */
function evalModel(kind, r) {
  const res = r && typeof r === "object" ? r : {};
  const tile = res.tile && typeof res.tile === "object" ? res.tile : {};
  const foot = res.foot != null ? res.foot : tile.foot;
  // Two footers (N5): `source` is the view-mode line, where the numbers come from in
  // words and the job its link opens; `foot` keeps the table and column names, and is
  // shown only while the board is being edited.
  const src = res.source != null ? res.source : tile.source;
  const base = {
    kind,
    foot: foot != null ? String(foot) : null,
    source: src && typeof src === "object" && src.text
      ? { text: String(src.text), job: src.job ? String(src.job) : null } : null,
  };
  const arr = (v) => (Array.isArray(v) ? v : []);
  const str = (v) => (v == null ? "" : String(v));
  // The chosen scope leaves this widget out (N7 §7): the card hides until it is back.
  if (res.hidden === true) return Object.assign(base, { hidden: true });
  switch (kind) {
    case "number":
      // `period` names what the value covers ("W47"); the title prints it after the
      // widget's own title, B1's "Blitz lost on time · W47".
      return Object.assign(base, {
        value: str(res.value), compare: res.compare != null ? str(res.compare) : null,
        period: res.period != null && res.period !== "" ? str(res.period) : null,
      });
    case "series":
      if (Array.isArray(res.line)) return Object.assign(base, { chart: "line", line: lineModel(res.line) });
      return Object.assign(base, { chart: "bars", bars: barsModel(res.bars) });
    case "table":
      return Object.assign(base, {
        columns: arr(res.columns).map(str),
        rows: arr(res.rows).map((row) => arr(row).map(str)),
      });
    case "tail":
      return Object.assign(base, {
        rows: arr(res.rows).map((x) => ({ time: str(x && x.time), source: str(x && x.source), kind: str(x && x.kind) })),
      });
    case "inbox":
      // Items are the spec's Finding and go to surface.js's findingCard as sent, with
      // the rating sets beside them; the card reads only the fields it draws.
      return Object.assign(base, {
        items: arr(res.items).filter((x) => x && typeof x === "object" && x.id != null).map(findingShape)
          .filter((x) => x.headline),
        ratings: res.ratings && typeof res.ratings === "object" ? res.ratings : null,
        more: res.more ? str(res.more) : null,
      });
    case "control":
      return Object.assign(base, {
        items: arr(res.items).filter((x) => x && ["mute", "run", "auto_apply"].includes(x.type)).map((x) => {
          if (x.type === "mute") {
            return { type: "mute", scope: str(x.scope), label: str(x.label), line: x.line ? str(x.line) : null, on: !!x.on };
          }
          if (x.type === "auto_apply") return { type: "auto_apply", job: str(x.job), label: str(x.label), on: !!x.on };
          return { type: "run", job: str(x.job), label: str(x.label) };
        }),
      });
    case "note":
      // A note is pinned text and nothing else (designer ruling, 2026-11-24).
      return Object.assign(base, { text: str(res.text) });
    case "app":
      // `suffix` is what the app's tile puts after the widget's title, the way a
      // Number's period is ("Security findings held back · 2"); the app composes it.
      return Object.assign(base, {
        app: str(res.app),
        suffix: tile.suffix != null && tile.suffix !== "" ? str(tile.suffix) : null,
      });
    case "pair":
      return Object.assign(base, pairModel(res));
    case "changes":
      return Object.assign(base, { foot: res.widget ? str(res.widget) : null,
        candidates: arr(res.candidates).map(candModel).filter(Boolean) });
    case "items":
      // Each row is the source's card, whole (contract 5.1); `widget` is the card's version, the
      // edit-mode footer as a pair's is.
      return Object.assign(base, { foot: res.widget ? str(res.widget) : null,
        rows: arr(res.rows).map(itemRow).filter(Boolean), more: res.more ? str(res.more) : null });
    default:
      return Object.assign(base, { unknown: true });
  }
}

/**
 * A pair result (N9 §10) as the card reads it. The job's words go after the card's title
 * the way a Number's period does ("Which run did better? · qe dive"); with no pair there is
 * no job, so the title stands alone. The widget version is the edit-mode footer (N9 §8).
 * A pair without exactly two runs cannot be drawn as two sides, and is an error rather
 * than a card that shows one run as if it had been compared.
 */
function pairModel(res) {
  const str = (v) => (v == null ? "" : String(v));
  const arr = (v) => (Array.isArray(v) ? v : []);
  const waiting = Math.max(0, Math.floor(Number(res.waiting)) || 0);
  const out = { waiting, foot: res.widget ? str(res.widget) : null, suffix: null, pair: null };
  const p = res.pair;
  if (!p || typeof p !== "object") return out;
  const runs = arr(p.runs).filter((r) => r && typeof r === "object" && r.key);
  if (runs.length !== 2 || runs[0].key === runs[1].key) {
    return Object.assign(out, { error: "the source sent a pair without two runs" });
  }
  const pick = p.pick && typeof p.pick === "object" && p.pick.pick
    ? { pick: str(p.pick.pick), note: p.pick.note ? str(p.pick.note) : null } : null;
  out.suffix = p.job_label ? str(p.job_label) : null;
  out.pair = {
    id: str(p.id),
    jobLabel: str(p.job_label),
    input: p.input != null && p.input !== "" ? str(p.input) : null,
    runs: runs.map((r) => ({
      key: str(r.key),
      findings: arr(r.findings).filter((f) => f && f.id != null && f.headline)
        .map((f) => ({ id: str(f.id), headline: str(f.headline), why: f.why ? str(f.why) : null })),
      digest: r.digest && typeof r.digest === "object" && r.digest.markdown != null
        ? { title: str(r.digest.title), markdown: str(r.digest.markdown) } : null,
    })),
    // null when the source sent no list: the card then cannot say what the runs share,
    // and says nothing about it either way (N9 §2 b).
    same: Array.isArray(p.same) ? p.same.filter((x) => Array.isArray(x) && x.length === 2).map((x) => x.map(str)) : null,
    pick,
  };
  return out;
}

/**
 * One side of a pair as its block and its sheet pane draw it. Findings the two runs share
 * fold into one line ("+ 2 the second run also found"); the rest show their headlines in
 * the run's order, at most PAIR_HEADLINES, then "+ N more". In the sheet every finding
 * shows, and its meta says whether the other run found it too — or nothing, when the
 * source sent no `same` list and so the page does not know.
 */
function pairSide(pair, i) {
  const run = pair.runs[i];
  const other = pair.runs[1 - i];
  const otherName = ["first", "second"][1 - i];
  let shared = null;
  if (pair.same) {
    shared = new Set();
    for (const [a, b] of pair.same) {
      // A match names one finding on each side; one that does not is not a match.
      const mine = [a, b].find((x) => x.startsWith(run.key + ":"));
      const theirs = [a, b].find((x) => x.startsWith(other.key + ":"));
      if (mine && theirs) shared.add(mine.slice(run.key.length + 1));
    }
  }
  const n = run.findings.length;
  const only = run.findings.filter((f) => !shared || !shared.has(f.id));
  const both = n - only.length;
  const headlines = only.slice(0, PAIR_HEADLINES).map((f) => f.headline);
  const digest = !n && run.digest ? { title: run.digest.title, lines: digestLines(run.digest.markdown, DIGEST_LINES) } : null;
  return {
    key: run.key,
    name: RUN_NAMES[i],
    label: digest ? RUN_NAMES[i] : `${RUN_NAMES[i]} · ${n} finding${n === 1 ? "" : "s"}`,
    tab: digest ? RUN_NAMES[i] : `${RUN_NAMES[i]} · ${n}`,
    headlines,
    more: only.length > headlines.length ? `+ ${only.length - headlines.length} more` : null,
    shared: both ? `+ ${both} the ${otherName} run also found` : null,
    digest,
    markdown: !n && run.digest ? run.digest.markdown : null,
    digestTitle: !n && run.digest ? run.digest.title : null,
    findings: run.findings.map((f) => ({
      headline: f.headline, why: f.why,
      meta: !shared ? null : shared.has(f.id) ? `the ${otherName} run found this too` : "only in this run",
    })),
  };
}

/**
 * The first `n` lines of a digest as plain text, for the card: the sheet renders the
 * Markdown, and a card that showed `## ` and `**` would be showing syntax, not the answer.
 */
function digestLines(markdown, n) {
  const out = [];
  let fenced = false;
  for (const raw of String(markdown || "").split("\n")) {
    if (/^ {0,3}```/.test(raw)) { fenced = !fenced; continue; }
    let s = fenced ? raw : raw.replace(/^\s{0,3}(?:#{1,6}\s+|>\s?|[-*+]\s+|\d+[.)]\s+)/, "")
      .replace(/\*\*|__|`/g, "").replace(/\[([^\]]*)\]\([^)]*\)/g, "$1");
    s = s.trim();
    if (!s || /^([-*_])(\s*\1){2,}$/.test(s)) continue;
    out.push(s);
    if (out.length >= n) break;
  }
  return out;
}

/**
 * The body of a pick POST (N9 §9). `o.changedFrom` is the pick this one replaces, null on
 * a first pick and on a note added afterwards, which repeats the pick and the first
 * pick's measurements (`ms`, `from`, `opened`) so every row of a pair agrees.
 */
function pickBody(pair, pick, o) {
  const int = (v) => (Number.isFinite(v) ? Math.max(0, Math.round(v)) : null);
  let opened = null;
  if (o.opened) {
    opened = {};
    for (const r of pair.runs) opened[r.key] = int(o.opened[r.key]) || 0;
  }
  const width = int(o.width);
  return {
    pick,
    note: o.note ? String(o.note) : null,
    shown: pair.runs.map((r) => r.key),
    ms_to_pick: int(o.ms),
    opened,
    from: o.from === "card" || o.from === "sheet" ? o.from : null,
    changed_from: o.changedFrom || null,
    widget: PAIR_WIDGET,
    width: width && width < 10000 ? width : null,
  };
}

/** The title a card prints: the widget's own, then the period its value covers. */
function cardTitle(widgetTitle, period, fallback) {
  const t = widgetTitle || fallback;
  return period ? t + " · " + period : t;
}

/** The words for a Window choice, given the period the value is bucketed by. */
function windowLabel(id, period) {
  const p = period || "day";
  if (id === "current") return p === "day" ? "today" : "this " + p;
  if (id === "latest") return "the latest " + p + " with rows";
  if (id === "all") return "all time";
  return String(id);
}

/** The words for a Compare choice: N earlier periods, summed, or nothing. */
function compareLabel(n, period) {
  if (n == null) return "nothing";
  return `previous ${n} ${period || "day"}${n === 1 ? "" : "s"}, summed`;
}

// ------------------------------------------------------ app widget host (pure)

/**
 * May this write go out? A row is capped at `cap` bytes of JSON and one write per
 * `minMs` per app. Returns {ok, bytes} or {ok: false, error}.
 */
function writeGate(lastMs, nowMs, row, cap, minMs) {
  if (!row || typeof row !== "object" || Array.isArray(row)) return { ok: false, error: "row must be an object" };
  let bytes;
  try { bytes = new TextEncoder().encode(JSON.stringify(row)).length; }
  catch (_) { return { ok: false, error: "row is not JSON" }; }
  if (bytes > cap) return { ok: false, error: `row is ${bytes} bytes; the cap is ${cap}` };
  if (lastMs != null && nowMs - lastMs < minMs) return { ok: false, error: "one write per second" };
  return { ok: true, bytes };
}

/**
 * What a message from an app frame asks for, or null to drop it. The frame is found by
 * `source` — the window that posted — and by nothing in the body: an app cannot name
 * another widget, because it is never asked who it is. A tile may open itself; only
 * the full-screen frame may close.
 *
 * A tile opening itself may name a `view` (the full page's hash, so it opens on one
 * item) and ask for a `sheet`: the full page laid over the board behind a scrim, for
 * a page that draws a bottom sheet rather than a screen of its own. Either frame may
 * ask the board to go to a job run (`app/run`, the jobs page's run view) or to open an
 * https link in a new tab (`app/link`); the frame itself can navigate nowhere.
 */
function routeAppMessage(registry, source, data) {
  const entry = registry.get(source);
  if (!entry) return null;
  if (!data || typeof data !== "object" || typeof data.thalamus !== "string") return null;
  const id = (typeof data.id === "string" && data.id.length <= 64) || Number.isFinite(data.id) ? data.id : null;
  switch (data.thalamus) {
    case "app/ready": return { entry, act: "data" };
    case "app/write": return { entry, act: "write", id, row: data.row };
    case "app/open": {
      if (entry.mode !== "tile") return null;
      // A view token is the full page's hash; a run id is what the jobs source's
      // `runs/<id>` route takes. Both are matched whole, so neither can carry a path.
      const view = typeof data.view === "string" && /^[A-Za-z0-9._-]{1,64}$/.test(data.view) ? data.view : null;
      return { entry, act: "open", view, sheet: data.sheet === true };
    }
    case "app/run":
      return typeof data.run === "string" && /^[0-9a-f]{4,32}$/.test(data.run) ? { entry, act: "run", run: data.run } : null;
    case "app/link": {
      const url = httpsUrl(data.url);
      return url ? { entry, act: "link", url } : null;
    }
    case "app/close": return entry.mode === "full" ? { entry, act: "close" } : null;
    case "app/resize": {
      const px = Number(data.height);
      if (entry.mode !== "tile" || !Number.isFinite(px)) return null;
      // The floor only keeps a tile from vanishing; an app's empty state may be shorter
      // than a full one (Q3's "Nothing held back" is two lines).
      return { entry, act: "resize", height: Math.min(640, Math.max(40, Math.round(px))) };
    }
    // A board item's session (the board-and-Claude contract, 4.2). Only the full page may
    // talk about one, never a tile; the item is checked for shape here and the app's grant
    // for its kind by the caller, and the console's source checks both again.
    case "session/watch":
    case "session/unwatch":
    case "session/console":
    case "session/ask": {
      if (entry.mode !== "full") return null;
      const item = sessionItem(data.item);
      if (!item) return null;
      const act = "session-" + data.thalamus.slice("session/".length);
      if (act !== "session-ask") return { entry, act, item };
      const text = typeof data.text === "string" ? data.text.trim() : "";
      if (!text || text.length > ASK_MAX_CHARS) return null;
      return { entry, act, item, text, context: sessionContext(data.context) };
    }
    default: return null;
  }
}

// The shape of a board item's kind and id, matched whole so neither can carry a path
// (contract 1). Which kinds exist is the jobs source's, and the console's check is the same
// (board_sessions.KIND, ITEM_ID).
const SESSION_KIND = /^[a-z][a-z0-9-]{0,40}$/;
const SESSION_ID = /^[A-Za-z0-9_-]{1,64}$/;
const ASK_MAX_CHARS = 2000;
const POINT_ID = /^[A-Za-z0-9_-]{1,40}$/;

/** {kind, id} when both have a board item's shape, else null. */
function sessionItem(v) {
  if (!v || typeof v !== "object" || typeof v.kind !== "string" || typeof v.id !== "string") return null;
  return SESSION_KIND.test(v.kind) && SESSION_ID.test(v.id) ? { kind: v.kind, id: v.id } : null;
}

/** What he was looking at when he asked: declared ids only, never a selector or a value. */
function sessionContext(v) {
  if (!v || typeof v !== "object") return null;
  const out = {};
  if (typeof v.view === "string" && POINT_ID.test(v.view)) out.view = v.view;
  if (typeof v.mark === "string" && POINT_ID.test(v.mark)) out.mark = v.mark;
  return Object.keys(out).length ? out : null;
}

/** Does `app` hold the `sessions` grant for `kind` (contract 4.7)? No grant, no session. */
function sessionGranted(appList, app, kind) {
  const a = (Array.isArray(appList) ? appList : []).find((x) => x && x.id === app);
  const kinds = a && a.grant && Array.isArray(a.grant.sessions) ? a.grant.sessions : [];
  return kinds.indexOf(kind) >= 0;
}

/**
 * The sheet's state: the feed's own `state` once there is a feed (contract, change 7), else from
 * find: "none" with no binding, "live" or "waiting" with a window, and without one "starting"
 * for a session this page started less than `startWaitMs` ago, else "ended".
 */
function sessionState(find, feedState, startedMs, nowMs, startWaitMs) {
  if (!find || !find.binding) return "none";
  if (["starting", "live", "waiting", "ended"].indexOf(feedState) >= 0) return feedState;
  if (find.live) return find.waiting ? "waiting" : "live";
  return startedMs != null && nowMs - startedMs < startWaitMs ? "starting" : "ended";
}

// ---------------------------------------------------------------- page state

const S = {
  widgets: [],          // as saved
  version: null,        // the saved board's version, sent back as `base`
  draft: null,          // a copy while editing; null otherwise
  range: "8w",
  scope: "all",
  opened: new Set(),    // inbox widget ids whose "N more to rate ›" was tapped (view only, not saved)
  scopes: null,         // scope names, from the jobs list (lazy)
  jobs: null,           // runnable jobs, from the jobs list (lazy)
  sources: null,        // GET board/sources (lazy)
  suggestions: [],      // GET board's suggestions: B4's list and B2's "from your jobs"
  apps: null,           // GET apps (lazy)
  results: new Map(),   // widget id -> render model | {error}
  gen: new Map(),       // widget id -> eval generation, so a stale answer is dropped
  cards: new Map(),     // widget id -> card element, kept so an app frame is not reloaded
  selected: null,       // desktop edit: the selected widget id
  dockView: "add",      // desktop edit: "add" | "editor"
  dockHidden: false,    // desktop edit: the dock folded away by its ✕
  loaded: false,
  error: null,
  cands: [],            // GET candidates for the chosen scope: what J5 and J4 draw
  candErr: null,
  undoneHere: new Set(), // candidate ids undone from a J5 card on this page: drawn as J5b
  undoRefused: new Map(), // candidate id -> the reason an Undo from its J5 card was refused, drawn on the card (N11 L3b)
  candLanding: new Map(), // landing id -> the job branch a not-live J5 change waits on (null: asked, did not load)
  closedOpen: new Set(), // changes widget ids whose "+ N closed ›" is open (view only, not saved)
};
const apps = new Map();       // contentWindow -> {widgetId, app, mode, frame}
const lastWrite = new Map();  // app id -> ms of its last accepted write

const mainEl = document.getElementById("main");
const dockEl = document.getElementById("dock");
const chipsEl = document.getElementById("chips");
const editBtn = document.getElementById("edit");
const hintEl = document.getElementById("hint");

function live() { return S.draft || S.widgets; }
function editing() { return S.draft != null; }
function newId() {
  const b = new Uint8Array(6);
  crypto.getRandomValues(b);
  return "w-" + Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
}
function kindInfo(kind) { return KINDS.find((k) => k.kind === kind) || { kind, label: kind, phone: "", desk: "" }; }

// ---------------------------------------------------------------- loading

async function load() {
  try {
    const b = await api("board");
    S.widgets = normalizeLayout(Array.isArray(b.widgets) ? b.widgets : [], COLS, MAX_H);
    S.version = b.version ?? null;
    S.suggestions = Array.isArray(b.suggestions) ? b.suggestions : [];
    S.error = null;
  } catch (e) {
    S.error = e;
  }
  S.loaded = true;
  S.results.clear();
  render();
  evalAll();
  loadCandidates();
  loadLanding();
}

// The changes retros proposed, for the chosen scope (every scope under "all"). A source
// that serves no candidates answers 404, which is the same as none.
async function loadCandidates() {
  const scope = S.scope;
  try {
    const d = await api("candidates" + (scope !== "all" ? "?scope=" + encodeURIComponent(scope) : ""));
    if (scope !== S.scope) return;
    S.cands = (Array.isArray(d.candidates) ? d.candidates : []).map(candModel).filter(Boolean);
    S.candErr = null;
  } catch (e) {
    if (scope !== S.scope) return;
    S.cands = [];
    S.candErr = e.status === 404 ? null : e;
  }
  renderNotices();
}

function evalAll() { for (const w of live()) evalWidget(w); }

async function evalWidget(w) {
  const g = (S.gen.get(w.id) || 0) + 1;
  S.gen.set(w.id, g);
  let model;
  // A pair judged on this device stays on its card until Next is tapped, reload or not
  // (J3): the source serves it again, pick filled, when the binding names it.
  const held = w.kind === "pair" ? heldPair(w.id) : null;
  try {
    // An opened inbox or items widget asks for more rows; the saved widget keeps its own limit.
    const extra = Object.assign({}, S.opened.has(w.id) ? { limit: OPEN_LIMIT[w.kind] } : null,
      held ? { pair: held } : null);
    const asked = Object.keys(extra).length ? Object.assign({}, w, { binding: Object.assign({}, w.binding, extra) }) : w;
    const r = await apiPost("board/eval", { widget: asked, range: S.range, scope: S.scope });
    model = evalModel(w.kind, r);
  } catch (e) {
    // The held pair is gone, or outside the scope now chosen: show the next one instead.
    if (held && e.status === 404 && S.gen.get(w.id) === g) { holdPair(w.id, null); return evalWidget(w); }
    model = { kind: w.kind, error: e.message || String(e) };
  }
  if (S.gen.get(w.id) !== g) return;
  S.results.set(w.id, model);
  const card = S.cards.get(w.id);
  if (card) fillCard(card, w, model);
}

async function ensureSources() {
  if (S.sources) return S.sources;
  try { S.sources = await api("board/sources"); }
  catch (e) { S.sources = { sources: [], error: e.message }; }
  return S.sources;
}

// Scopes and runnable jobs come from the jobs list: the board has no list of its own,
// and the scope chip filters by the same scopes the jobs page groups under.
async function ensureJobs() {
  if (S.scopes) return;
  try {
    const d = await api("jobs");
    const groups = Array.isArray(d.groups) ? d.groups : [];
    S.scopes = groups.map((g) => g.name).filter((n) => n);
    S.jobs = [].concat(...groups.map((g) => g.jobs || [])).filter((j) => j.runnable)
      .map((j) => ({ id: j.id, name: j.name || j.id }));
  } catch (_) {
    S.scopes = [];
    S.jobs = [];
  }
}

async function ensureApps() {
  if (S.apps) return S.apps;
  try { S.apps = (await api("apps")).apps || []; }
  catch (_) { S.apps = []; }
  return S.apps;
}

// ---------------------------------------------------------------- chips

function renderChips() {
  const chip = (label, value, options, onchange) => {
    const sel = h("select.b-chip-sel", { "aria-label": label },
      options.map((o) => h("option", { value: o.id, selected: o.id === value }, o.label)));
    sel.addEventListener("change", () => onchange(sel.value));
    return h("label.b-chip", h("span.b-chip-k", label), sel);
  };
  const scopes = [{ id: "all", label: "all" }].concat((S.scopes || []).map((s) => ({ id: s, label: s })));
  chipsEl.replaceChildren(
    chip("range", S.range, RANGES, (v) => { S.range = v; evalAll(); }),
    chip("scope", S.scope, scopes, (v) => { S.scope = v; evalAll(); loadCandidates(); }));
}

// ---------------------------------------------------------------- board

function render() {
  editBtn.textContent = editing() ? "done" : "edit";
  editBtn.classList.toggle("on", editing());
  editBtn.hidden = !S.loaded || !!S.error;
  hintEl.hidden = !editing();
  document.body.classList.toggle("b-editing", editing());
  renderChips();
  // B4 draws no chips: on an empty board there is nothing for them to drive.
  chipsEl.hidden = S.loaded && !S.error && !live().length && !editing();
  if (S.error) {
    S.cards.clear();
    mainEl.replaceChildren(errorBox(S.error));
    return;
  }
  if (!S.loaded) {
    mainEl.replaceChildren(h("p.s-empty", "loading the board…"));
    return;
  }
  if (!live().length && !editing()) {
    S.cards.clear();
    mainEl.replaceChildren(emptyBoard());
    renderDock();
    return;
  }
  renderGrid();
  renderDock();
}

// B4. The suggestions are the source's ("from what your jobs already measure").
function emptyBoard() {
  const sugg = S.suggestions;
  return h("div.b-empty",
    h("h2.b-empty-t", "Nothing pinned yet"),
    h("p.b-empty-s", "Start from what your jobs already measure."),
    h("div.b-sugg-list", sugg.map((s) => h("div.b-sugg-card",
      h("div.grow", h("div.b-sugg-t", s.title || ""), h("div.b-sugg-l.mono", s.line || "")),
      h("button.s-link.b-add", { type: "button", onclick: () => addSuggestion(s) }, "add")))),
    h("button.s-btn.b-empty-add", { type: "button", onclick: () => { startEditing(); openAdd(); } }, "Add widget"));
}

function renderGrid() {
  let grid = mainEl.querySelector(".b-grid");
  if (!grid) {
    grid = h("div.b-grid");
    grid.style.setProperty("--row", ROW_PX + "px");
    grid.style.setProperty("--gap", GAP_PX + "px");
    mainEl.replaceChildren(grid);
    S.cards.clear();
  }
  const ws = live();
  const ids = new Set(ws.map((w) => w.id));
  for (const [id, card] of S.cards) {
    if (!ids.has(id)) { card.remove(); S.cards.delete(id); }
  }
  for (const w of ws) {
    let card = S.cards.get(w.id);
    if (!card) {
      card = h("section.b-card", { "data-id": w.id });
      S.cards.set(w.id, card);
      grid.appendChild(card);
      fillCard(card, w, S.results.get(w.id));
    }
  }
  pruneApps();
  layoutGrid(grid);
}

/** Position every card from the live layout without rebuilding any of them. */
function layoutGrid(grid) {
  const ws = live();
  const { order, spans } = phoneFlow(ws);
  for (const w of ws) {
    const card = S.cards.get(w.id);
    if (!card) continue;
    card.style.setProperty("--x", w.x + 1);
    card.style.setProperty("--y", w.y + 1);
    card.style.setProperty("--w", w.w);
    card.style.setProperty("--h", w.h);
    card.style.setProperty("--pw", spans[w.id]);
    card.style.order = order.indexOf(w.id);
    card.classList.toggle("sel", editing() && S.selected === w.id);
    const m = S.results.get(w.id);
    if (m && m.hidden) fillCard(card, w, m);
    if (card._slots) paintFoot(card._slots, w, m);
    card.querySelectorAll(".b-tools").forEach((t) => t.remove());
    if (editing() && S.selected === w.id) card.appendChild(toolsFor(w));
  }
  let drop = grid.querySelector(".b-drop");
  if (editing()) {
    const size = firstFreeFor(ws);
    if (!drop) {
      drop = h("button.b-drop", { type: "button", onclick: () => openAdd(drop._slot) },
        h("span.b-drop-desk", "+ drop a widget here"), h("span.b-drop-phone", "+ add a widget"));
      grid.appendChild(drop);
    }
    drop._slot = size;
    drop.style.setProperty("--x", size.x + 1);
    drop.style.setProperty("--y", size.y + 1);
    drop.style.setProperty("--w", size.w);
    drop.style.setProperty("--h", size.h);
  } else if (drop) {
    drop.remove();
  }
  const bottom = ws.reduce((m, w) => Math.max(m, w.y + w.h), 0);
  grid.style.setProperty("--rows", bottom + (editing() ? 3 : 0));
}

// The dashed cell D2 draws sits in the first gap a 2×2 widget fits; on a board too
// full for that, the first 1×2, then 1×1.
function firstFreeFor(ws) {
  let best = null;
  for (const [w, hh] of [[2, 2], [1, 2], [1, 1]]) {
    const at = firstFreeSlot(ws, w, hh, COLS);
    if (!best || at.y < best.y) best = Object.assign(at, { w, h: hh });
  }
  return best;
}

// A card is built once and then refilled in place. Its body element is never
// detached, because moving an iframe in the document reloads it: an app tile keeps
// its frame (and the app its state) across every re-evaluation and every drag.
function cardSlots(card, id) {
  if (card._slots) return card._slots;
  const title = h("span.b-card-t");
  const handle = h("button.b-handle", { type: "button", title: "drag to move" }, "⠿");
  const slots = {
    title, handle,
    body: h("div.b-card-b"),
    foot: h("div.b-foot"),
    resize: h("span.b-resize", { "aria-hidden": "true", title: "drag the corner to resize" }),
  };
  card.replaceChildren(h("div.b-card-h", title, handle), slots.body, slots.foot, slots.resize);
  card._slots = slots;
  if (id) wireCard(card, id);
  return slots;
}

function fillCard(card, w, model) {
  const s = cardSlots(card, card.dataset.id);
  card.dataset.kind = w.kind;
  // A changes widget's title names the scope it lists (N10: "Changes being tested · career").
  const suffix = w.kind === "changes" ? (w.binding && w.binding.scope) || null : model && (model.period || model.suffix);
  const titleText = cardTitle(w.title, suffix, kindInfo(w.kind).label);
  s.title.textContent = titleText;
  s.handle.setAttribute("aria-label", "Move " + titleText);
  const frame = s.body.querySelector(":scope > iframe.b-app-frame");
  const keep = (w.kind === "app" && frame && model && !model.error && frame.dataset.app === model.app)
    || (model && model.hidden && !editing());
  if (!keep) s.body.replaceChildren(...[].concat(cardBody(w, model)).filter((x) => x != null));
  paintFoot(s, w, model);
  card.hidden = !!(model && model.hidden) && !editing();
  paintScopeEmpty();
}

// N7 §7: when the chosen scope leaves every widget out, the board says so and offers
// the edit that adds one, instead of showing an empty grid.
function paintScopeEmpty() {
  const grid = mainEl.querySelector(".b-grid");
  if (!grid) return;
  const ws = live();
  const empty = !editing() && S.scope !== "all" && ws.length > 0
    && ws.every((w) => { const m = S.results.get(w.id); return m && m.hidden; });
  let el = mainEl.querySelector(".b-scope-empty");
  if (!empty) { if (el) el.remove(); return; }
  if (!el) {
    el = h("div.b-scope-empty");
    mainEl.insertBefore(el, grid);
  }
  el.replaceChildren(h("p.b-scope-empty-t", "Nothing on the board for " + S.scope + "."),
    h("button.s-link.b-scope-empty-a", { type: "button", onclick: () => startEditing() }, "Edit to add one ›"));
}

// The footer alone, repainted whenever edit mode turns on or off: the body is left as it
// is (an app frame must not reload), only the line under it changes.
function paintFoot(s, w, model) {
  s.foot.replaceChildren();
  const foot = cardFoot(w, model);
  if (foot) s.foot.append(foot);
  s.foot.hidden = !foot;
}

// A card's last line. Editing: the table and column names, in mono (D2). Viewing: where
// the numbers come from, in words, linking the job that writes them (C1 "from <the job's
// source> ›"); an inbox instead offers the findings it is not showing (B1 "3 more to rate ›"),
// and an items widget its cards the same way, the same line and the same tap.
function cardFoot(w, m) {
  if (!m || m.error) return null;
  if (editing()) return m.foot ? h("span.b-foot-names.mono", m.foot) : null;
  if (w.kind === "inbox" || w.kind === "items") {
    if (!m.more) return null;
    return h("button.s-link.b-more", { type: "button", onclick: () => { S.opened.add(w.id); evalWidget(w); } },
      m.more + " ›");
  }
  if (!m.source) return null;
  return m.source.job
    ? h("a.b-src", { href: "jobs.html#/job/" + encodeURIComponent(m.source.job) }, m.source.text + " ›")
    : h("span.b-src", m.source.text);
}

function cardBody(w, m) {
  if (!m) return h("div.b-wait.muted", "…");
  if (m.error) return h("div.b-wid-err", "could not evaluate · " + m.error);
  if (m.unknown) return h("div.muted", "this page cannot draw a “" + w.kind + "” widget");
  if (m.hidden) return h("div.muted.b-none", "hidden while the scope is " + S.scope);
  switch (w.kind) {
    case "number": return numberBody(m);
    case "series": return m.chart === "line" ? lineBody(m.line) : barsBody(m.bars);
    case "table": return tableBody(m);
    case "tail": return tailBody(m);
    case "inbox": return inboxBody(w, m);
    case "control": return controlBody(w, m);
    case "note": return noteBody(m);
    case "app": return appTile(w, m);
    case "pair": return pairBody(w, m);
    case "changes": return changesBody(w, m);
    case "items": return itemsBody(w, m);
    default: return null;
  }
}

function numberBody(m) {
  return [
    h("div.b-num.mono", m.value),
    m.compare ? h("div.b-cmp", m.compare) : null,
  ];
}

// Bars for counts. Every bar carries its value as text above it, so the bar's height
// is never the only way to read a number; the current window is the bright one and
// is also the rightmost, labelled with its week.
function barsBody(bars) {
  if (!bars.length) return h("div.muted.b-none", "no rows in this range");
  return h("div.b-bars", { role: "img", "aria-label": bars.map((b) => b.label + " " + b.text).join(", ") },
    bars.map((b) => h("div.b-bar" + (b.current ? ".cur" : ""),
      // The value sits on top of its bar; the column keeps 1.1rem for it at full height.
      h("span.b-bar-col",
        h("span.b-bar-v.mono", b.text),
        h("span.b-bar-fill", { style: { height: `max(2px, calc(${b.frac.toFixed(4)} * (100% - 1.1rem)))` } })),
      h("span.b-bar-l.mono", b.label))));
}

const SVGNS = "http://www.w3.org/2000/svg";
function svg(tag, attrs) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, String(v));
  return el;
}

// A line for shares. The path is drawn in a stretched SVG with non-scaling strokes;
// the labels are HTML placed by percentage, so text never stretches with the chart.
function lineBody(L) {
  if (!L.points.length) return h("div.muted.b-none", "no rows in this range");
  const pct = (f) => (f * 100).toFixed(2) + "%";
  const chart = svg("svg", { class: "b-line-svg", viewBox: "0 0 100 100", preserveAspectRatio: "none", "aria-hidden": "true" });
  for (const fy of L.grid) {
    chart.appendChild(svg("line", { x1: 0, x2: 100, y1: fy * 100, y2: fy * 100, class: "b-grid-ln",
                                    "vector-effect": "non-scaling-stroke" }));
  }
  chart.appendChild(svg("polyline", {
    points: L.points.map((p) => `${p.fx * 100},${p.fy * 100}`).join(" "),
    class: "b-line-ln", "vector-effect": "non-scaling-stroke",
  }));
  const plot = h("div.b-line-plot", chart,
    [L.first, L.last].filter(Boolean).map((e, i) => [
      h("span.b-line-dot", { style: { left: pct(e.fx), top: pct(e.fy) } }),
      h("span.b-line-v.mono" + (i ? ".last" : ""), { style: { left: pct(e.fx), top: pct(e.fy) } }, e.text),
    ]));
  const label = [L.first, L.last].filter(Boolean).map((e) => e.label + " " + e.text).join(" to ");
  return h("div.b-line", { role: "img", "aria-label": label }, plot,
    h("div.b-line-ax.mono", h("span", L.first ? L.first.label : ""), h("span", L.last ? L.last.label : "")));
}

function tableBody(m) {
  if (!m.rows.length) return h("div.muted.b-none", "no rows");
  return h("div.b-table-wrap", h("table.b-table",
    h("thead", h("tr", m.columns.map((c) => h("th.mono", c)))),
    h("tbody", m.rows.map((row) => h("tr", row.map((c, j) => h("td" + (j ? ".mono" : ""), c)))))));
}

// The newest row is ink, the rest muted: order already says which is newest, the
// colour only reinforces it.
function tailBody(m) {
  if (!m.rows.length) return h("div.muted.b-none", "no events in this range");
  return h("div.b-tail.mono", m.rows.map((r, i) => h("div.b-tail-r" + (i ? "" : ".newest"),
    h("span", r.time), h("span", r.source), h("span", r.kind))));
}

// R1's "Rate what jobs found": a caption, then each finding as surface.js's findingCard,
// with its evidence strip (E4) and, in the sheet a row opens, its source link. A rated row
// stays until the next evaluation, so its reasons panel has somewhere to open.
function inboxBody(w, m) {
  const cap = h("div.b-inbox-cap", "Tap one to read all of it. Your ratings tune what each job reports.");
  if (!m.items.length) return [cap, h("div.muted.b-none", "nothing left to rate")];
  return [cap, h("div.b-inbox", m.items.map((it) => findingCard(it, m.ratings)))];
}

function controlBody(w, m) {
  if (!m.items.length) return h("div.muted.b-none", "no switches or jobs bound");
  return h("div.b-ctl", m.items.map((it) => {
    if (it.type === "mute") {
      // The switch is the label's subject ("career notifications"): on = they arrive.
      // Switching off sends no date: the source mutes for its own default span and
      // composes the line that says until when, which is printed beside the switch.
      return h("div.b-ctl-row",
        h("div.grow", h("div.b-ctl-l", it.label), it.line ? h("div.b-ctl-s.muted", it.line) : null),
        switchEl(it.on, it.label, async (on) => {
          await apiPost("scopes/" + encodeURIComponent(it.scope) + "/notifications", { on });
          evalWidget(w);
        }));
    }
    if (it.type === "auto_apply") {
      return h("div.b-ctl-row", h("div.grow", h("div.b-ctl-l", it.label)),
        switchEl(it.on, it.label, async (on) => {
          await apiPost("jobs/" + encodeURIComponent(it.job) + "/auto-apply", { on });
          evalWidget(w);
        }));
    }
    const btn = h("button.s-btn.b-run", { type: "button" }, it.label);
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        const r = await apiPost("jobs/" + encodeURIComponent(it.job) + "/run", {});
        toast("started" + (r.unit ? " · " + r.unit : ""));
      } catch (e) { toast(e.message); }
      finally { btn.disabled = false; }
    });
    return btn;
  }));
}

function noteBody(m) {
  return [h("div.b-note", m.text)];
}

// ------------------------------------------------------------ pair widget (N9)
//
// Two runs of one job on one input, judged blind: J1 the card, J2 the sheet that reads
// one run in full, J3 the card after a pick. The page never learns which run is which
// and so cannot say; it measures what N9 §9 asks for and sends it with each pick.
//
// Decisions N9 leaves to the page, taken here:
// - Before a pick, "N more pairs waiting" is a count, not a link. The source serves
//   pairs in a fixed order and has no skip, so a link there would lead back to this
//   same pair. After a pick it becomes J3's "Next pair · N waiting ›".
// - A pick made in the sheet keeps the sheet open, its button filled, and opens the note
//   flyout on the card underneath, where it is when the sheet closes. The sheet stays a
//   place to read.
// - A changed pick carries the note already saved, since the newest row is the pair's
//   pick and a change should not drop what was written about it.
// - "Time to pick" starts when half the card is on screen, or half the viewport is the
//   card, for a card taller than two screens; without IntersectionObserver it starts
//   when the card is drawn.

const PAIR_STATE = new Map();   // pair id -> what this page measured and holds for it
let pairSheet = null;           // {id, repaint} while a pair's sheet is open

function pairState(id) {
  let st = PAIR_STATE.get(id);
  if (!st) {
    st = { drawnAt: performance.now(), seenAt: null, opened: {}, openKey: null, openSince: 0,
           pick: undefined, note: undefined, first: null, noteOpen: false, draft: null, busy: false };
    PAIR_STATE.set(id, st);
  }
  return st;
}

// The pair a widget is holding on this device after a pick. Per-viewer state in
// localStorage, which may be absent or throw; without it J3 lasts until the next
// evaluation rather than the next reload.
function heldPair(widgetId) {
  try { return localStorage.getItem("board.pair." + widgetId) || null; } catch (_) { return null; }
}
function holdPair(widgetId, pairId) {
  try {
    if (pairId) localStorage.setItem("board.pair." + widgetId, pairId);
    else localStorage.removeItem("board.pair." + widgetId);
  } catch (_) { /* storage unavailable */ }
}

function pickOf(p, st) { return st.pick !== undefined ? st.pick : p.pick ? p.pick.pick : null; }
function noteOf(p, st) { return st.note !== undefined ? st.note : p.pick ? p.pick.note : null; }

// Milliseconds each run has been open in the sheet, counting the one open now.
function openedNow(p, st, now) {
  const out = {};
  for (const r of p.runs) {
    out[r.key] = (st.opened[r.key] || 0) + (st.openKey === r.key ? now - st.openSince : 0);
  }
  return out;
}

const pairSeen = typeof IntersectionObserver === "function" ? new IntersectionObserver((entries) => {
  for (const e of entries) {
    const st = PAIR_STATE.get(e.target.dataset.pair);
    if (!st || st.seenAt != null) { pairSeen.unobserve(e.target); continue; }
    const half = e.intersectionRatio >= 0.5
      || (e.rootBounds && e.intersectionRect.height >= e.rootBounds.height / 2);
    if (half) { st.seenAt = performance.now(); pairSeen.unobserve(e.target); }
  }
}, { threshold: [0, 0.25, 0.5, 0.75, 1] }) : null;

/** The live widget for an id, and a repaint of its card and of its pair's open sheet. */
function repaintPair(widgetId) {
  const w = live().find((x) => x.id === widgetId);
  const card = S.cards.get(widgetId);
  const m = S.results.get(widgetId);
  if (w && card && m) fillCard(card, w, m);
  if (pairSheet && m && m.pair && pairSheet.id === m.pair.id) pairSheet.repaint();
}

async function sendPick(widgetId, p, key, from) {
  const st = pairState(p.id);
  const prev = pickOf(p, st);
  if (key === prev) { st.noteOpen = true; repaintPair(widgetId); return; }
  if (st.busy) return;
  const now = performance.now();
  const ms = now - (st.seenAt != null ? st.seenAt : st.drawnAt);
  const opened = openedNow(p, st, now);
  const body = pickBody(p, key, { note: noteOf(p, st), ms, opened, from, changedFrom: prev, width: window.innerWidth });
  const before = { pick: st.pick, first: st.first, noteOpen: st.noteOpen };
  // Saved at once, as R1's verdicts are: the button fills on the tap, and goes back with
  // the reason if the source refuses it.
  st.pick = key;
  if (!st.first) st.first = { ms, from, opened };
  if (!st.noteOpen) st.draft = noteOf(p, st) || "";
  st.noteOpen = true;
  st.busy = true;
  repaintPair(widgetId);
  try {
    await apiPost("pairs/" + encodeURIComponent(p.id) + "/pick", body);
    holdPair(widgetId, p.id);
  } catch (e) {
    Object.assign(st, before);
    toast(e.message);
  } finally {
    st.busy = false;
    repaintPair(widgetId);
  }
}

async function sendNote(widgetId, p, text) {
  const st = pairState(p.id);
  const pick = pickOf(p, st);
  if (!pick || st.busy) return;
  const note = String(text || "").trim() || null;
  const f = st.first || {};
  const body = pickBody(p, pick, { note, ms: f.ms, opened: f.opened, from: f.from, changedFrom: null,
                                   width: window.innerWidth });
  st.busy = true;
  repaintPair(widgetId);
  try {
    await apiPost("pairs/" + encodeURIComponent(p.id) + "/pick", body);
    st.note = note;
    st.noteOpen = false;
    st.draft = null;
  } catch (e) {
    toast(e.message);
  } finally {
    st.busy = false;
    repaintPair(widgetId);
  }
}

// The three answers, in R1's grid. The picked one fills, and says so to a screen reader.
function pickButtons(widgetId, p, from) {
  const st = pairState(p.id);
  const picked = pickOf(p, st);
  const answers = [[p.runs[0].key, RUN_NAMES[0]], ["same", "About the same"], [p.runs[1].key, RUN_NAMES[1]]];
  return h("div.f-rate.b-picks", { role: "group", "aria-label": "Which would you rather have got?" },
    answers.map(([key, label]) => h("button.f-rate-btn.b-pick" + (picked === key ? ".on" : ""), {
      type: "button", "aria-pressed": String(picked === key), disabled: st.busy,
      onclick: (e) => { e.stopPropagation(); sendPick(widgetId, p, key, from); },
    }, label)));
}

function pairBody(w, m) {
  if (!m.pair) return h("div.muted.b-none", "nothing left to judge");
  const p = m.pair;
  const st = pairState(p.id);
  const picked = pickOf(p, st);
  const note = noteOf(p, st);
  const isLive = !editing() && S.cards.has(w.id);
  const blocks = [0, 1].map((i) => {
    const s = pairSide(p, i);
    return h("button.b-run-blk", { type: "button", onclick: () => openPairSheet(w.id, p, i) },
      h("span.b-run-b",
        h("span.b-run-l.mono", s.label),
        s.headlines.map((t) => h("span.b-run-h", t)),
        s.digest ? [h("span.b-run-h", s.digest.title), s.digest.lines.map((t) => h("span.b-run-d", t))] : null,
        s.more ? h("span.b-run-s", s.more) : null,
        s.shared ? h("span.b-run-s", s.shared) : null),
      h("span.b-run-chev", { "aria-hidden": "true" }, "›"));
  });
  let flyout = null;
  if (picked && st.noteOpen) {
    const field = h("textarea.f-note", { rows: 3, maxlength: 1000, "aria-label": "Note",
                                         placeholder: "What made it better, or why you couldn't tell" });
    field.value = st.draft != null ? st.draft : note || "";
    field.addEventListener("input", () => { st.draft = field.value; });
    flyout = h("div.f-panel.b-pair-note",
      h("p.f-ask", "Anything to add? Optional."),
      field,
      h("div.f-panel-foot",
        h("button.f-skip", { type: "button", onclick: () => { st.noteOpen = false; st.draft = null; repaintPair(w.id); } },
          "Skip"),
        h("button.f-done", { type: "button", disabled: st.busy, onclick: () => sendNote(w.id, p, field.value) }, "Done")));
  }
  const said = picked && !st.noteOpen && note
    ? h("div.f-said", h("p.f-said-t", note),
      h("button.f-edit", { type: "button", onclick: () => { st.noteOpen = true; st.draft = note; repaintPair(w.id); } },
        "Edit"))
    : null;
  const waits = m.waiting === 1 ? "1 more pair waiting" : `${m.waiting} more pairs waiting`;
  const tail = !picked
    ? (m.waiting ? h("p.b-pair-wait", waits) : null)
    : (m.waiting ? h("div.b-pair-next", h("button.s-link", { type: "button",
        onclick: () => { holdPair(w.id, null); evalWidget(w); } }, `Next pair · ${m.waiting} waiting ›`)) : null);
  // While the board is being edited the card is a picture of itself: no pick, no sheet.
  const body = h("div.b-pair", { "data-pair": p.id, inert: editing() },
    h("p.b-pair-cap", "The same job ran twice on the same input, set up two ways. Tap a run to read all of it."),
    p.input ? h("p.b-pair-in", "Input · " + p.input) : null,
    h("div.b-runs", blocks),
    h("p.b-pair-ask", "Which would you rather have got?"),
    pickButtons(w.id, p, "card"),
    flyout,
    picked && st.noteOpen ? h("p.f-saved", "Your pick saved when you tapped it. A note is extra.") : null,
    said,
    tail);
  if (isLive && pairSeen && st.seenAt == null) pairSeen.observe(body);
  return body;
}

// J2: one run in full, the other a tap or a swipe away, the answers pinned to the foot.
function openPairSheet(widgetId, p, start) {
  if (pairSheet) return;
  const st = pairState(p.id);
  const sides = [pairSide(p, 0), pairSide(p, 1)];
  const before = document.activeElement;
  let cur = -1;
  const panes = sides.map((s) => {
    const pane = h("div.b-pane", { role: "tabpanel", "aria-label": s.name, tabindex: "-1", hidden: true });
    if (s.findings.length) {
      appendKids(pane, s.findings.map((f) => h("div.b-pf",
        f.meta ? h("p.f-meta", f.meta) : null,
        h("h3.b-pf-h", f.headline),
        f.why ? h("p.b-pf-why", f.why) : null)));
    } else if (s.markdown != null) {
      const md = h("div.rd-prose.b-digest");
      // markdown.js escapes every character of the source before writing its own tags.
      if (typeof renderMarkdown === "function") md.innerHTML = renderMarkdown(s.markdown);
      else md.textContent = s.markdown;
      appendKids(pane, [s.digestTitle ? h("h2.f-sheet-h.b-digest-t", s.digestTitle) : null, md]);
    } else {
      appendKids(pane, h("p.muted.b-none", "This run found nothing."));
    }
    return pane;
  });
  const tabs = sides.map((s, j) => h("button.b-switch-t", { type: "button", role: "tab", onclick: () => show(j) }, s.tab));
  const settle = () => {
    if (st.openKey) st.opened[st.openKey] = (st.opened[st.openKey] || 0) + performance.now() - st.openSince;
    st.openKey = null;
  };
  // Each pane scrolls on its own, so each run keeps its place while the other is read.
  const show = (j) => {
    if (j === cur) return;
    settle();
    cur = j;
    st.openKey = p.runs[j].key;
    st.openSince = performance.now();
    tabs.forEach((t, k) => { t.setAttribute("aria-selected", String(k === j)); t.tabIndex = k === j ? 0 : -1; });
    panes.forEach((x, k) => { x.hidden = k !== j; });
  };
  const tablist = h("div.b-switch", { role: "tablist", "aria-label": "Runs" }, tabs);
  tablist.addEventListener("keydown", (e) => {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") { show(e.key === "ArrowLeft" ? 0 : 1); tabs[cur].focus(); }
  });
  const panesEl = h("div.b-panes", panes);
  let touch = null;
  panesEl.addEventListener("touchstart", (e) => {
    const t = e.touches[0];
    touch = e.touches.length === 1 ? { x: t.clientX, y: t.clientY } : null;
  }, { passive: true });
  panesEl.addEventListener("touchend", (e) => {
    if (!touch) return;
    const t = e.changedTouches[0];
    const dx = t.clientX - touch.x, dy = t.clientY - touch.y;
    touch = null;
    if (Math.abs(dx) > 60 && Math.abs(dx) > 1.5 * Math.abs(dy)) show(dx < 0 ? 1 : 0);
  }, { passive: true });
  const foot = h("div.b-psheet-foot");
  const repaint = () => foot.replaceChildren(h("p.b-pair-ask", "Which would you rather have got?"),
    pickButtons(widgetId, p, "sheet"));
  const onKey = (e) => { if (e.key === "Escape") close(); };
  const close = () => {
    settle();
    root.remove();
    pairSheet = null;
    document.body.classList.remove("f-sheet-open");
    document.removeEventListener("keydown", onKey);
    if (before && before.isConnected && before.focus) before.focus({ preventScroll: true });
  };
  const closeBtn = h("button.f-close", { type: "button", onclick: close }, "Close");
  const top = p.jobLabel + (p.input ? " · input " + p.input : "");
  const grab = h("div.f-grab", { "aria-hidden": "true" });
  const sheetEl = h("section.f-sheet.b-psheet", { role: "dialog", "aria-modal": "true", "aria-label": "Which run did better?" },
    grab, h("div.b-psheet-top", h("span.f-meta", top), closeBtn), tablist, panesEl, foot);
  const root = h("div.f-sheet-root", h("div.f-scrim", { onclick: close }), sheetEl);
  sheetSwipe(sheetEl, { grab: () => grab, onClose: close });
  repaint();
  show(start);
  pairSheet = { id: p.id, repaint };
  document.body.appendChild(root);
  document.body.classList.add("f-sheet-open");
  document.addEventListener("keydown", onKey);
  closeBtn.focus({ preventScroll: true });
}

// ------------------------------------------------------------ app widget host

// The tile is the app's; the host draws its title and footer around it and nothing
// inside. `allow-scripts` and nothing else: no allow-same-origin (the frame would
// share this page's origin and could call the console's API directly), no
// allow-popups, no allow-top-navigation, no allow-forms.
function appFrame(app, mode, view) {
  const hash = mode === "tile" ? "#tile" : view ? "#" + view : "";
  const src = "api/jobs/apps/" + encodeURIComponent(app) + "/files/index.html" + hash;
  const f = h("iframe.b-app-frame", { sandbox: "allow-scripts", referrerpolicy: "no-referrer", src,
                                       title: app + (mode === "tile" ? " tile" : ""), "data-app": app });
  return f;
}

function registerFrame(frame, widgetId, app, mode) {
  if (frame.contentWindow) apps.set(frame.contentWindow, { widgetId, app, mode, frame });
}

function appTile(w, m) {
  if (!APP_ID.test(m.app || "")) return h("div.b-wid-err", "the source named no app");
  const f = appFrame(m.app, "tile");
  // Registered once it is in the document, which is when it gets a window.
  queueMicrotask(() => { if (f.isConnected) registerFrame(f, w.id, m.app, "tile"); });
  return f;
}

function pruneApps() {
  for (const [win, e] of apps) if (!e.frame.isConnected) apps.delete(win);
}

let overlay = null;
function openApp(entry, view, sheet) {
  if (overlay) return;
  const f = appFrame(entry.app, "full", view);
  overlay = h(sheet ? "div.b-app-full.b-app-sheet" : "div.b-app-full", { role: "dialog", "aria-label": entry.app }, f);
  document.body.appendChild(overlay);
  document.body.classList.add("b-app-open");
  registerFrame(f, entry.widgetId, entry.app, "full");
  // The app's back chevron posts app/close. A page that never does must not trap him:
  // the system back gesture and Escape close it too.
  history.pushState({ boardApp: true }, "");
}
function closeApp(fromHistory) {
  if (!overlay) return;
  overlay.remove();
  overlay = null;
  document.body.classList.remove("b-app-open");
  pruneApps();
  if (!fromHistory && history.state && history.state.boardApp) history.back();
}
window.addEventListener("popstate", () => closeApp(true));
window.addEventListener("keydown", (e) => { if (e.key === "Escape" && overlay) closeApp(false); });

function post(win, msg) { try { win.postMessage(msg, "*"); } catch (_) { /* frame gone */ } }

async function sendData(win, app) {
  try { post(win, { thalamus: "app/data", data: await api("apps/" + encodeURIComponent(app) + "/data") }); }
  catch (e) { post(win, { thalamus: "app/data", data: null, error: e.message }); }
}

// A write changes what every frame of that app shows, not only the one that wrote: the
// tile under a sheet drops a released row, and the card's title suffix is re-read.
function refreshApp(app, writer, data) {
  for (const [win, e] of apps) {
    if (e.app === app && win !== writer && e.frame.isConnected && data !== undefined) {
      post(win, { thalamus: "app/data", data });
    }
  }
  for (const w of live()) if (w.kind === "app" && w.binding && w.binding.app === app) evalWidget(w);
}

window.addEventListener("message", async (ev) => {
  const r = routeAppMessage(apps, ev.source, ev.data);
  if (!r) return;
  const win = ev.source;
  const app = r.entry.app;
  if (r.act === "data") return sendData(win, app);
  if (r.act === "open") return openApp(r.entry, r.view, r.sheet);
  if (r.act === "run") { location.href = "jobs.html#/run/" + encodeURIComponent(r.run); return; }
  if (r.act === "link") { window.open(r.url, "_blank", "noopener,noreferrer"); return; }
  if (r.act === "close") return closeApp(false);
  if (r.act === "resize") { r.entry.frame.style.height = r.height + "px"; return; }
  if (r.act === "write") {
    const now = Date.now();
    const gate = writeGate(lastWrite.get(app) ?? null, now, r.row, WRITE_CAP_BYTES, WRITE_MIN_MS);
    if (!gate.ok) return post(win, { thalamus: "app/written", id: r.id, ok: false, error: gate.error });
    lastWrite.set(app, now);
    try {
      // The body is the row itself (the source's app write takes it whole and checks it
      // against the app's write grant); the reply carries the fresh granted data.
      const res = await apiPost("apps/" + encodeURIComponent(app) + "/write", r.row);
      const msg = { thalamus: "app/written", id: r.id, ok: true };
      if (res.data !== undefined) msg.data = res.data;
      post(win, msg);
      refreshApp(app, win, res.data);
    } catch (e) {
      post(win, { thalamus: "app/written", id: r.id, ok: false, error: e.message });
    }
    return;
  }
  if (r.act.startsWith("session-")) return sessionMessage(win, r);
});

// ------------------------------------------- a board item's session (contract 2-4)
//
// An app's full page asks about the session for one of its items; this page asks the
// console, and relays what it learns back to that frame. A frame never calls the console.
//
// Decisions the contract leaves to the page, taken here:
// - The sheet's states (none, starting, live, waiting, ended) come from find; "starting" is a
//   session this page started in the last minute that has no window yet (sessionState).
// - A refusal reaches the frame as `session/state` with `error`, the console's own sentence,
//   so the sheet can say why a question did not go.
// - A point command is relayed once per item id for the life of the page, so reopening the
//   sheet over an old conversation does not replay what the session pointed at then.

const SHEET_POLL_MS = 1500;
const START_WAIT_MS = 60000;
const watches = new Map();   // "<kind>:<id>" -> {item, wins, binding, cursor, items, find, started, timer, busy, error}
const relayed = new Set();   // point item ids already sent to a frame

function watchFor(item) {
  const key = item.kind + ":" + item.id;
  let w = watches.get(key);
  if (!w) {
    w = { key, item, wins: new Set(), binding: null, cursor: null, items: [], find: null, started: null, timer: 0,
          busy: false, error: null };
    watches.set(key, w);
  }
  return w;
}

function stateMsg(w) {
  const f = w.find || {};
  const fd = w.feed || {};
  const msg = { thalamus: "session/state", item: w.item, state: sessionState(f, fd.state, w.started, Date.now(), START_WAIT_MS),
                scope: fd.scope || f.scope || null, working: (fd.working != null ? fd.working : f.working) === true };
  if (w.error) msg.error = w.error;
  return msg;
}

function tellWatchers(w, msg) { for (const win of w.wins) post(win, msg); }

async function sessionMessage(win, r) {
  const app = r.entry.app;
  // Read before anything is awaited: the mark a tap leaves lasts a few seconds.
  const acted = userJustActed(navigator);
  await ensureApps();
  if (!sessionGranted(S.apps, app, r.item.kind)) {
    if (r.act !== "session-unwatch") {
      post(win, { thalamus: "session/state", item: r.item, state: "none", scope: null, working: false,
                  error: "This page has no grant to start a session; its sessions grant is waiting for approval." });
    }
    return;
  }
  const w = watchFor(r.item);
  if (r.act === "session-watch") {
    w.wins.add(win);
    post(win, { thalamus: "session/items", item: w.item, items: w.items, reset: true });
    if (w.find) post(win, stateMsg(w));
    return pollWatch(w);
  }
  if (r.act === "session-unwatch") {
    w.wins.delete(win);
    if (!w.wins.size) { clearTimeout(w.timer); watches.delete(w.key); }
    return;
  }
  if (r.act === "session-console") {
    if (w.find && w.find.live && w.find.session_id) location.href = consoleLink(w.find.session_id);
    return;
  }
  // session-ask: only from a tap, never from a frame's script alone (userJustActed).
  if (!acted) {
    post(win, Object.assign(stateMsg(w), { error: "Not sent: a question goes only when you tap Send." }));
    return;
  }
  w.wins.add(win);
  w.error = null;
  try {
    if (!w.find || !w.find.live) {
      const st = await consolePost("board/session", { item: r.item, via: "app:" + app });
      w.binding = st.binding || w.binding;
      w.started = Date.now();
      tellWatchers(w, stateMsg(w));
      await untilLive(w);
    }
    const body = { text: r.text };
    if (r.context) body.context = r.context;
    await consolePost("board/session/" + encodeURIComponent(w.binding) + "/say", body);
  } catch (e) {
    w.error = e.message || String(e);
  }
  tellWatchers(w, stateMsg(w));
  pollWatch(w);
}

// A session that was just started has no window for a few seconds (contract 2, step 9).
async function untilLive(w) {
  const until = Date.now() + START_WAIT_MS;
  while (Date.now() < until) {
    await refreshFind(w);
    if (w.find && w.find.live) return;
    tellWatchers(w, stateMsg(w));
    await new Promise((res) => setTimeout(res, 1000));
  }
  throw new Error("The session did not start within a minute; it may be waiting in the console.");
}

async function refreshFind(w) {
  const f = await consoleApi("board/session?kind=" + encodeURIComponent(w.item.kind) + "&id=" + encodeURIComponent(w.item.id));
  if (f.binding && f.binding !== w.binding) {
    // A new session on this item: its conversation starts over.
    w.binding = f.binding;
    w.cursor = null;
    w.feed = null;
    w.items = [];
    tellWatchers(w, { thalamus: "session/items", item: w.item, items: [], reset: true });
  }
  w.find = f;
}

// Single-flight, and only while some frame is watching (contract 3: every 1.5 s while a sheet
// is open, never otherwise).
async function pollWatch(w) {
  clearTimeout(w.timer);
  for (const win of w.wins) if (!apps.has(win)) w.wins.delete(win);
  if (!w.wins.size) { watches.delete(w.key); return; }
  if (w.busy) return;
  w.busy = true;
  try {
    await refreshFind(w);
    if (w.binding) {
      const feed = await consoleApi("board/session/" + encodeURIComponent(w.binding) + "/feed"
        + (w.cursor ? "?after=" + encodeURIComponent(w.cursor) : ""));
      if (feed.cursor != null) w.cursor = String(feed.cursor);
      w.feed = feed;
      const fresh = Array.isArray(feed.items) ? feed.items.filter((x) => x && typeof x === "object") : [];
      if (fresh.length) {
        w.items = w.items.concat(fresh);
        tellWatchers(w, { thalamus: "session/items", item: w.item, items: fresh });
        for (const cmd of pointCommands(fresh, relayed)) tellWatchers(w, Object.assign({ thalamus: "session/command", item: w.item }, cmd));
        for (const act of actCommands(fresh, relayed)) tellWatchers(w, Object.assign({ thalamus: "session/act", item: w.item }, act));
      }
    }
  } catch (e) {
    // A poll that failed is retried; the sheet keeps what it has. Only a refusal of his
    // question is shown to him (sessionMessage).
  } finally {
    w.busy = false;
  }
  tellWatchers(w, stateMsg(w));
  if (watches.get(w.key) === w && w.wins.size) w.timer = setTimeout(() => pollWatch(w), SHEET_POLL_MS);
}

/**
 * The point commands among `items` not yet relayed, each {view?, mark?} with declared-id
 * shapes only; their ids are added to `seen`. `mark: null` clears a selection.
 */
function pointCommands(items, seen) {
  const out = [];
  for (const it of items) {
    if (!it || it.role !== "point" || it.id == null || seen.has(String(it.id))) continue;
    seen.add(String(it.id));
    const cmd = {};
    if (typeof it.view === "string" && POINT_ID.test(it.view)) cmd.view = it.view;
    // `board_point(mark="-")` clears a selection (contract, change 6); so does null.
    if (it.mark === null || it.mark === "-") cmd.mark = null;
    else if (typeof it.mark === "string" && POINT_ID.test(it.mark)) cmd.mark = it.mark;
    if (Object.keys(cmd).length) out.push(cmd);
  }
  return out;
}



const ACT_NAME = /^[a-z][a-z0-9_-]{0,30}$/;
const ACT_MAX_BYTES = 4096;

/**
 * The app actions among `items` not yet relayed, each {action, payload}. The jobs source checked
 * the payload against the item when the session asked for it, and the app it goes to is the
 * source's own, so the page checks only the envelope: an action's name, a plain object, at most
 * 4 KB. Ids are added to `seen`.
 */
function actCommands(items, seen) {
  const out = [];
  for (const it of items) {
    if (!it || it.role !== "act" || it.id == null || seen.has("a" + String(it.id))) continue;
    seen.add("a" + String(it.id));
    const p = it.payload;
    if (typeof it.action !== "string" || !ACT_NAME.test(it.action)) continue;
    if (!p || typeof p !== "object" || Array.isArray(p)) continue;
    let size;
    try { size = JSON.stringify(p).length; } catch (e) { continue; }
    if (size > ACT_MAX_BYTES) continue;
    out.push({ action: it.action, payload: p });
  }
  return out;
}

// ------------------------------------------------- items the source sends (S3; contract 5)
//
// An items widget lists the rows the jobs source serves, `{item, card}`, one card each, and each
// card changes in place. Every word on a card is the source's; the page reads values from three
// fields only: `tone` (the card's `data-tone`, which the stylesheet turns into S3's --ok, --warn,
// muted and busy rules), `rank` (the order) and `moving` (ask again for that card every 5 s).
// A tap is `POST board/items/<kind>/<id>/do`, and the source answers the new card.
//
// Decisions S3 and the contract leave to the page, taken here:
// - The widget is a list, like the inbox: S3's standalone card is one row in it, its rows
//   separated by a hair rule inside the board card rather than drawn as cards in a card.
// - An action with `show: "scopes"` opens the console's scope list under the card, and a tap on
//   a scope is the action with that scope. First in the row it is the primary button ("Send
//   to…"); later it is a link ("Someone else ›") (designer ruling, 2026-12-01).
// - `show: "text"` opens the action's link when the source answers one, and otherwise its text,
//   in a sheet. `show: "reply"` and a needs-you card's Reply open a one-line composer in a sheet.
//   `show: "watch"` opens the session the card names in the console.
// - A tap that the source refuses keeps the card as it was and prints the sentence under it in
//   --danger. A card whose source cannot be reached keeps its last state, with a stale line.
// - `plain` is always printed; `detail` waits behind "Read more" (designer ruling, 2026-12-01),
//   opening between the sentence and the button, so the button stays under the text it governs
//   and reads "Show less" where the reading ended; the toggle flips the open card in place rather
//   than repainting it, so focus stays on the button; the open state lives in ITEMS for as long as
//   the page does and is written nowhere else. A card with a `heading` draws its own lines and
//   neither field.

const ITEM_POLL_MS = 5000;
const ITEM_TONES = ["ok", "warn", "muted", "busy"];
const ITEM_SHOWS = ["scopes", "watch", "text", "reply"];
const ITEMS = new Map();      // "<kind>/<id>" -> {item, card, el, at, busy, error, picking, picked, open, stale}
let itemTimer = 0;
let scopeList = null;         // the console's known scopes, for a `show: "scopes"` action (lazy)

/** A card as the source composes it (contract 5.1), as the page reads it, or null. */
function cardModel(c) {
  if (!c || typeof c !== "object") return null;
  const str = (v) => (v == null ? "" : String(v));
  const arr = (v) => (Array.isArray(v) ? v : []);
  const act = (a) => (a && typeof a.id === "string" && /^[a-z][a-z0-9_-]{0,30}(:[0-9]{1,2})?$/.test(a.id) && a.label
    ? { id: a.id, label: str(a.label), side_effect: a.side_effect === true,
        show: ITEM_SHOWS.includes(a.show) ? a.show : null } : null);
  const link = c.link && typeof c.link === "object" && httpsUrl(c.link.url) ? { url: httpsUrl(c.link.url), label: str(c.link.label) } : null;
  // At most two answers as buttons; Reply is never one of them and is offered as a link beside
  // them while the source says the session waits on him (designer ruling, 2026-12-02).
  const needs = c.needs && typeof c.needs === "object"
    ? { text: str(c.needs.text), reply: c.needs.reply === true,
        replies: arr(c.needs.replies).map((a) => act(a && { ...a, side_effect: true })).filter(Boolean).slice(0, 2) } : null;
  return {
    tone: ITEM_TONES.includes(c.tone) ? c.tone : null,
    rank: Number.isInteger(c.rank) && c.rank >= 0 ? c.rank : null,
    moving: c.moving === true,
    eyebrow: str(c.eyebrow), title: str(c.title), plain: str(c.plain), detail: c.detail ? str(c.detail) : null,
    ref: c.ref ? str(c.ref) : null, link, why: c.why ? str(c.why) : null,
    heading: str(c.heading), now: str(c.now), lines: arr(c.lines).map(str).filter(Boolean),
    needs, actions: arr(c.actions).map(act).filter(Boolean).slice(0, 4),
    binding: c.session && typeof c.session === "object" && /^bs-[0-9a-f]{12}$/.test(c.session.binding || "")
      ? c.session.binding : null,
  };
}

/** A row of an items widget, `{item, card}`, as the page reads it, or null. */
function itemRow(x) {
  const item = x && typeof x === "object" ? sessionItem(x.item) : null;
  const card = item ? cardModel(x.card) : null;
  return item && card ? { item, card } : null;
}

const itemKey = (item) => item.kind + "/" + item.id;

/**
 * The order the cards stand in (designer ruling, 2026-12-01): lower `rank` first, a card with
 * none after every ranked one, so a needs-you card never sits under the "N more" line. Within
 * a rank the source's order stands (`at`).
 */
function itemOrder(cards) {
  const r = (c) => (typeof c.rank === "number" ? c.rank : Infinity);
  return cards.slice().sort((a, b) => r(a) - r(b) || a.at - b.at);
}

function itemEntry(item) {
  const key = itemKey(item);
  const cur = ITEMS.get(key) || { item, card: null, busy: false, error: null, picking: null, open: false, stale: false, at: 0 };
  if (!cur.el) cur.el = h("article.fc", { "data-item": key });
  ITEMS.set(key, cur);
  return cur;
}

function itemsBody(w, m) {
  if (!m.rows.length) return h("div.muted.b-none", "nothing here now");
  const cards = m.rows.map((r, at) => {
    const cur = itemEntry(r.item);
    cur.card = r.card;
    cur.stale = false;
    cur.at = at;
    paintItem(itemKey(r.item));
    return cur;
  });
  const list = h("div.b-found", itemOrder(cards.map((c) => ({ rank: c.card.rank, at: c.at, el: c.el }))).map((c) => c.el));
  setTimeout(pollItems, 0);
  return list;
}

/** Put a list's cards back in itemOrder after a card's rank changed. */
function reorderItems(list) {
  const cards = [...list.children].map((el) => ITEMS.get(el.dataset.item)).filter(Boolean)
    .map((c) => ({ rank: c.card && c.card.rank, at: c.at, el: c.el }));
  const order = itemOrder(cards).map((c) => c.el);
  if (order.some((el, i) => list.children[i] !== el)) list.append(...order);
}

/** Ask the source again for every card on the page that is moving, and again soon while one does. */
async function pollItems() {
  clearTimeout(itemTimer);
  for (const [k, c] of [...ITEMS]) if (!c.el.isConnected) ITEMS.delete(k);
  const moving = [...ITEMS.values()].filter((c) => c.card && c.card.moving);
  if (!moving.length) return;
  const lists = new Set();
  await Promise.all(moving.map(async (cur) => {
    const key = itemKey(cur.item);
    let next = null;
    try {
      next = cardModel(await consoleApi("board/items/" + encodeURIComponent(cur.item.kind) + "/" + encodeURIComponent(cur.item.id) + "/card"));
    } catch (_) {
      cur.stale = true;
      paintItem(key);
      return;
    }
    if (!next) return;
    if (next.rank !== cur.card.rank) lists.add(cur.el.parentElement);
    const was = JSON.stringify(cur.card);
    cur.card = next;
    if (cur.stale || JSON.stringify(next) !== was) { cur.stale = false; paintItem(key); }
  }));
  for (const list of lists) if (list) reorderItems(list);
  if ([...ITEMS.values()].some((c) => c.card && c.card.moving)) itemTimer = setTimeout(pollItems, ITEM_POLL_MS);
}

/** The ruled part of a card with a heading: the heading, the Now line, the lines and the question. */
function cardState(c) {
  const ruled = [h("p.fc-head", c.heading)];
  if (c.now) ruled.push(h("p.fc-now", "Now: " + c.now));
  if (c.lines.length) ruled.push(h("ul.fc-ev", c.lines.map((x) => h("li", h("span.fc-tick", { "aria-hidden": "true" }, "✓"), x))));
  if (c.needs && c.needs.text) ruled.push(h("p.fc-needs", c.needs.text));
  if (c.link) {
    ruled.push(h("p.fc-link", h("a.s-link", { href: c.link.url, target: "_blank", rel: "noopener noreferrer" }, c.link.label + " ›")));
  }
  return h("div.fc-state", ruled);
}

/** A card's taps in order: a needs-you card's answers, then Reply, then the source's actions. */
function cardActs(c) {
  return (c.needs ? c.needs.replies.concat(c.needs.reply ? [{ id: "reply", label: "Reply", side_effect: false, show: "reply", link: true }] : []) : [])
    .concat(c.actions.map((a, i) => (a.show === "scopes" && i > 0 ? { ...a, link: true } : a)));
}

/**
 * The card's buttons. The first is primary when it changes something, unless it takes something
 * back: Undo is always the outline style. A link-style tap reads "<label> ›".
 */
function cardButtons(key, c, cur) {
  const all = cardActs(c);
  if (!all.length) return null;
  let primary = false;
  return h("div.fc-acts", all.map((a) => {
    if (a.link) {
      return h("button.s-link" + (a.show === "reply" ? ".fc-reply-link" : ".fc-other"),
        { type: "button", disabled: cur.busy, "aria-expanded": a.show === "scopes" ? String(cur.picking === a.id) : null,
          onclick: () => itemAct(key, a) }, a.label + " ›");
    }
    const first = !primary && a.side_effect && a.id !== "undo";
    if (first) primary = true;
    return h("button.s-btn.fc-act" + (first ? ".primary.fc-send" : ""),
      { type: "button", disabled: cur.busy, "aria-expanded": a.show === "scopes" ? String(cur.picking === a.id) : null,
        onclick: () => itemAct(key, a) }, a.label);
  }));
}

function paintItem(key) {
  const cur = ITEMS.get(key);
  if (!cur || !cur.card) return;
  const c = cur.card;
  if (c.tone) cur.el.dataset.tone = c.tone; else delete cur.el.dataset.tone;
  const kids = [c.eyebrow ? h("p.fc-line.mono", c.eyebrow) : null, h("h3.fc-title", c.title)];
  if (c.heading) {
    kids.push(cardState(c));
  } else {
    if (c.plain) kids.push(h("p.fc-plain", c.plain));
    if (c.detail) kids.push(...detailFold(key, cur, c.detail));
    if (c.ref || c.link) {
      kids.push(h("p.fc-reg.mono", c.ref || "",
        c.link ? [c.ref ? " " : "", h("a.s-link.fc-reg-a", { href: c.link.url, target: "_blank", rel: "noopener noreferrer" },
          c.link.label + " ›")] : null));
    }
  }
  kids.push(cardButtons(key, c, cur));
  if (c.why) kids.push(h("p.fc-why", c.why));
  if (cur.picking) kids.push(scopePicker(key));
  if (cur.error) kids.push(h("p.fc-err", { role: "status" }, cur.error));
  if (cur.stale) kids.push(h("p.fc-stale", "The source did not answer; this is the card as it last stood."));
  cur.el.replaceChildren(...kids.filter(Boolean));
}

/** The card's detail and the "Read more" / "Show less" button under it. */
function detailFold(key, cur, text) {
  const id = "fc-detail-" + key.replace(/[^A-Za-z0-9_-]/g, "-");
  const body = h("p.fc-detail", { id, hidden: !cur.open }, text);
  const btn = h("button.s-link.fc-more", { type: "button", "aria-expanded": String(cur.open), "aria-controls": id,
    onclick: () => {
      cur.open = !cur.open;
      body.hidden = !cur.open;
      btn.setAttribute("aria-expanded", String(cur.open));
      btn.textContent = cur.open ? "Show less" : "Read more";
    } }, cur.open ? "Show less" : "Read more");
  return [body, btn];
}

function scopePicker(key) {
  const cur = ITEMS.get(key);
  if (!scopeList) {
    consoleApi("spawn-options").then((o) => { scopeList = Array.isArray(o.scopes) ? o.scopes.map(String) : []; paintItem(key); },
      () => { scopeList = []; paintItem(key); });
    return h("p.fc-pick.muted", "…");
  }
  if (!scopeList.length) return h("p.fc-pick.muted", "The console lists no scopes.");
  return h("div.fc-pick", { role: "group", "aria-label": "Choose a scope" },
    scopeList.map((sc) => h("button.b-chip-btn.fc-scope", { type: "button", onclick: () => itemDo(key, cur.picking, { scope: sc }) }, sc)));
}

// A tap that changes something outside this page runs from his tap and nothing else (contract
// 5.1): only from a click handler, and only while the tap's activation is live.
async function itemDo(key, action, extra) {
  const cur = ITEMS.get(key);
  if (!cur || cur.busy || !action || !userJustActed(navigator)) return;
  cur.busy = true;
  cur.error = null;
  paintItem(key);
  try {
    const next = cardModel(await consolePost("board/items/" + encodeURIComponent(cur.item.kind) + "/"
      + encodeURIComponent(cur.item.id) + "/do", Object.assign({ action }, extra || null)));
    if (next) {
      const moved = next.rank !== (cur.card && cur.card.rank);
      cur.card = next;
      cur.stale = false;
      if (moved && cur.el.parentElement) reorderItems(cur.el.parentElement);
    }
  } catch (e) {
    cur.error = e.message || String(e);
  }
  cur.busy = false;
  cur.picking = null;
  paintItem(key);
  pollItems();
}

function itemAct(key, a) {
  const cur = ITEMS.get(key);
  if (!cur) return;
  if (a.show === "scopes") { cur.picking = cur.picking === a.id ? null : a.id; paintItem(key); return; }
  if (a.show === "watch") return watchItem(key);
  if (a.show === "text") return openItemText(key, a);
  if (a.show === "reply") {
    return replySheet(cur.card && cur.card.heading, (text) => itemDo(key, a.id, { text }));
  }
  return itemDo(key, a.id);
}

/** Watch the session: the console's window for the session the card names. */
async function watchItem(key) {
  const cur = ITEMS.get(key);
  const b = cur && cur.card && cur.card.binding;
  if (!b) return;
  try {
    const st = await consoleApi("board/session/" + encodeURIComponent(b) + "/where");
    if (st && typeof st.session_id === "string" && st.session_id) { location.href = consoleLink(st.session_id); return; }
    cur.error = "That session is not running.";
  } catch (e) { cur.error = e.message || String(e); }
  paintItem(key);
}

// The source answers {url} (https only) or {text}.
async function openItemText(key, a) {
  const cur = ITEMS.get(key);
  if (!cur) return;
  let got;
  try {
    got = await consoleApi("board/items/" + encodeURIComponent(cur.item.kind) + "/" + encodeURIComponent(cur.item.id)
      + "/view/" + encodeURIComponent(a.id));
  } catch (e) { got = { error: e.message || String(e) }; }
  const url = httpsUrl(got && got.url);
  if (url) { window.open(url, "_blank", "noopener,noreferrer"); return; }
  const text = got && typeof got.text === "string" ? got.text : "It did not load: " + ((got && got.error) || "nothing to show");
  cardSheet(a.label, h("div.fc-diff-wrap", h("pre.fc-diff", text)));
}

// ------------------------------- job commits not in main yet (N11 L4)
//
// A widget of its own, drawn by cards.js above the grid. Decisions N11 leaves to the page,
// taken here:
// - It sits outside the saved layout: the jobs source's board/eval has no kind for it, and it
//   is a fact about every job's branches rather than a binding he pins, so every board shows
//   it under every scope.
// - It is read when the board loads and when the page comes back into view.
// - A source without the landing paths answers 404, and then the widget is not drawn.
const landingEl = document.getElementById("landing");
let landingSeq = 0;

async function loadLanding() {
  if (!landingEl) return;
  const seq = ++landingSeq;
  let list = null, err = null;
  try { list = await api("landing"); } catch (e) { err = e; }
  if (seq !== landingSeq) return;
  if (err && err.status === 404) { landingEl.hidden = true; return; }
  landingEl.replaceChildren(landingWidget(list, err, Date.now()));
  landingEl.hidden = false;
}
branchesChanged = () => loadLanding();

// ------------------------------- changes retros proposed (N9 J4, J5; N10 J4a, J4c, J7)
//
// A candidate is a change a scope's retro proposed, tested live with pairs (route
// "test") or waiting for his yes or no (route "approval"). Here the arms have names: this
// is where he decides. J7 is the scope's "changes" widget listing them; J5 is the card a
// change that shipped by itself puts at the top of its scope's board until he keeps or
// undoes it; J5b is that card after Undo; J4 (J4a for an approval) is the change in full.
//
// Decisions N9 and N10 leave to the page, taken here:
// - `what`, the change in words, follows the source's meta line as a paragraph.
// - Under the bar: `held` when the source sends one (N10 §6), else the source's
//   `auto_apply_note`, else "Auto-apply is on"; then the as-of sentence. A closed change
//   draws none of these: its counts are as they stood when it closed.
// - J4 for a closed change keeps Keep it beside Undo while J5 is still owed, so either
//   card answers it.
// - A source that sends no `route` is read by its tally (null: approval), and no
//   `closed` by its status.

/** A candidate as the views read it, or null. Unknown fields are dropped here. */
function candModel(c) {
  if (!c || typeof c !== "object" || !c.id) return null;
  const str = (v) => (v == null ? "" : String(v));
  const int = (v) => Math.max(0, Math.floor(Number(v)) || 0);
  const e = c.edit && typeof c.edit === "object" ? c.edit : {};
  const t = c.tally && typeof c.tally === "object" ? c.tally : null;
  const b = c.bar && typeof c.bar === "object" ? c.bar : null;
  return {
    id: str(c.id), jobLabel: str(c.job_label), headline: str(c.headline), what: str(c.what), why: str(c.why),
    cites: (Array.isArray(c.cites) ? c.cites : []).filter((x) => x && x.text).map((x) => {
      if (x.kind === "note") {
        return { kind: "note", text: str(x.text), times: Math.max(1, Math.floor(Number(x.times)) || 1),
                 finding: x.finding ? str(x.finding) : null };
      }
      if (x.kind === "number") return { kind: "number", text: str(x.text), jobLabel: str(x.job_label) };
      return { kind: "link", text: str(x.text), url: httpsUrl(x.url) };
    }),
    // A prompt edit is parts in prompt order (N10b §10); a source on the older shape sent
    // one {out, in}, which is one part.
    edit: e.knob != null ? { knob: str(e.knob), from: str(e.from), to: str(e.to) }
      : { parts: (Array.isArray(e.parts) ? e.parts : [e]).filter((p) => p && (p.out || p.in))
          .map((p) => ({ out: str(p.out), in: str(p.in) })) },
    tally: t ? { judged: int(t.judged), change: int(t.change), current: int(t.current), same: int(t.same),
                 asOf: str(t.as_of) } : null,
    bar: b ? { fraction: Math.min(1, Math.max(0, Number(b.fraction) || 0)), words: str(b.words) } : null,
    meta: c.meta ? str(c.meta) : str(c.job_label),
    autoApply: c.auto_apply === true,
    autoNote: c.auto_apply_note ? str(c.auto_apply_note) : null,
    held: c.held ? str(c.held) : null,
    steady: c.steady ? str(c.steady) : null,
    status: ["testing", "shipped", "dropped", "undone"].includes(c.status) ? c.status : "dropped",
    route: c.route === "test" || c.route === "approval" ? c.route : t ? "test" : "approval",
    closed: c.closed && typeof c.closed === "object" && c.closed.words
      ? { on: str(c.closed.on), words: str(c.closed.words) } : null,
    shippedBy: c.shipped_by === "itself" || c.shipped_by === "you" ? c.shipped_by : null,
    // The commit a ship made: while it is only on a job branch (`live` false) J5 says not live
    // yet and Undo waits; `landing` names that branch for landing/<id>.
    commit: c.commit && typeof c.commit === "object" && c.commit.sha
      ? { sha: str(c.commit.sha), live: c.commit.live !== false, landing: c.commit.landing ? str(c.commit.landing) : null } : null,
    acted: c.acted !== false,
  };
}

/** Is a change still open: under test, or waiting for his yes or no. */
function isOpen(c) {
  return c.status === "testing" && !c.closed;
}

/** "2026-11-28" as "Nov 28"; anything else as sent. */
function dayWords(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
  if (!m || +m[2] < 1 || +m[2] > 12) return iso || "";
  return ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][+m[2] - 1] + " " + +m[3];
}

/**
 * J7's rows (N10 §2, §3): the open changes as served (newest first), and the closed ones
 * newest closed first. Each row's muted line is the job and where it stands.
 */
function changeRows(cands) {
  const open = cands.filter(isOpen).map((c) => ({ c, closed: false,
    line: c.jobLabel + " · " + (c.route === "approval" ? "Needs your yes or no, not tested" : c.bar ? c.bar.words : "") }));
  const shut = cands.filter((c) => !isOpen(c))
    .map((c, i) => ({ c, i, on: c.closed ? c.closed.on : "" }))
    .sort((a, b) => (a.on === b.on ? a.i - b.i : a.on < b.on ? 1 : -1))
    .map(({ c }) => ({ c, closed: true, line: c.jobLabel + " · " + closedWords(c) }));
  return { open, closed: shut };
}

/** "<closed.words>, <Nov 28>", or the status in words for a source that sends no `closed`. */
function closedWords(c) {
  if (c.closed) return c.closed.on ? `${c.closed.words}, ${dayWords(c.closed.on)}` : c.closed.words;
  if (c.status === "shipped") return c.shippedBy === "itself" ? "Shipped by itself" : "Shipped";
  return c.status === "undone" ? "Undone" : "Dropped";
}

/** Is J5 owed: a change that shipped by itself, not yet kept or undone. */
function owesNotice(c) {
  return c.status === "shipped" && c.shippedBy === "itself" && !c.acted;
}

/**
 * J4's "How it's going": one sentence with the count, then three labelled rows whose
 * bars share one colour and are scaled to the largest count (the labels say what each
 * bar is). No statistic is printed (N9 §6).
 */
function tallyView(t) {
  const plural = (n, one, many) => (n === 1 ? one : many);
  const sentence = t.judged
    ? `You judged ${t.judged} ${plural(t.judged, "pair", "pairs")}. The change did better in ${t.change}.`
    : "You have not judged a pair from this test yet.";
  const max = Math.max(t.change, t.current, t.same);
  const row = (label, n) => ({ label, count: n, frac: max ? n / max : 0 });
  return { sentence, rows: [row("The change better", t.change), row("The current setup better", t.current),
                            row("About the same", t.same)] };
}

/** J5's body: the counts the change shipped on, in one sentence. */
function shippedLine(t) {
  if (!t) return null;
  return `It cleared the bar after ${t.judged} of your judgements: the change did better in ${t.change}, `
    + `the current setup in ${t.current}, about the same in ${t.same}.`;
}

/**
 * The words around the evidence bar, and the line under it: why it has not shipped
 * (`held`), else why it cannot ship by itself, else that auto-apply is on, then when the
 * counts are from. A closed change gets no line: nothing about it is still moving.
 */
function barWords(c, today) {
  const asOf = c.tally && c.tally.asOf && c.tally.asOf !== today ? `as of ${c.tally.asOf}` : "as of this morning";
  // A source that sends no reason gets a line that claims none.
  const why = c.held || c.autoNote || (c.autoApply ? `Auto-apply is on for ${c.jobLabel}.`
    : `Auto-apply is not on for ${c.jobLabel} right now, so it ships only if you ship it.`);
  return {
    heading: "How close it is to shipping by itself",
    end: "ships by itself here",
    auto: isOpen(c) ? `${why} These counts are ${asOf}; today's picks join them tomorrow.` : null,
  };
}

/** What J4 says in place of its buttons once the change is closed (N10 §7). */
function candStatusLine(c) {
  return isOpen(c) ? null : closedWords(c) + ".";
}

function localDay() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Replace a candidate with the source's newer copy, and redraw what shows it. */
function updateCand(raw) {
  const c = candModel(raw);
  if (!c) return null;
  S.cands = S.cands.some((x) => x.id === c.id) ? S.cands.map((x) => (x.id === c.id ? c : x)) : S.cands.concat([c]);
  renderNotices();
  if (candView && candView.id === c.id) candView.paint(c);
  return c;
}

async function decide(c, act, btns) {
  btns.forEach((b) => { b.disabled = true; });
  try {
    const r = await apiPost("candidates/" + encodeURIComponent(c.id) + "/" + act, {});
    if (act === "undo") S.undoneHere.add(c.id);
    updateCand(r.candidate);
    // A changes widget lists it too: ask the source again rather than patch the list.
    for (const w of live()) if (w.kind === "changes") evalWidget(w);
  } catch (e) {
    // An Undo the source refused stays on the card, in place (N11 L3b); anything else is a toast.
    if (act === "undo") { S.undoRefused.set(c.id, e.message || String(e)); renderNotices(); }
    else toast(e.message);
    btns.forEach((b) => { b.disabled = false; });
  }
}

// J5 cards for the changes that shipped by themselves, then J5b for the ones undone here.
function renderNotices() {
  const el = document.getElementById("notices");
  if (!el) return;
  const owed = S.cands.filter(owesNotice);
  const undone = S.cands.filter((c) => S.undoneHere.has(c.id) && c.status === "undone");
  const kids = [];
  if (S.candErr) kids.push(h("div.b-wid-err.b-notice-err", "could not read the changes being tested · " + S.candErr.message));
  for (const c of owed) kids.push(noticeCard(c));
  for (const c of undone) kids.push(h("section.b-notice",
    h("p.b-notice-t", "Undone · " + c.jobLabel),
    h("h2.b-notice-h", `${c.jobLabel} is back to how it ran before`),
    h("p.b-notice-b", "The change is dropped and counted as one that shipped too early. The pairs you judged stay on record.")));
  el.replaceChildren(...kids);
  el.hidden = !kids.length;
}

function noticeCard(c) {
  // Not live yet (N11 L3b): the commit is only on a job branch, so there is nothing in main to
  // undo; Undo waits, disabled, with the reason above it.
  const waits = !!(c.commit && !c.commit.live);
  const land = waits && c.commit.landing ? candBranch(c.commit.landing) : null;
  const undo = h("button.s-btn.b-notice-btn", { type: "button", disabled: waits }, "Undo");
  const keep = h("button.s-btn.b-notice-btn", { type: "button" }, "Keep it");
  // Equal outline buttons: neither is suggested (N9 §7).
  undo.addEventListener("click", () => { S.undoRefused.delete(c.id); decide(c, "undo", [undo, keep]); });
  keep.addEventListener("click", () => decide(c, "keep", [undo, keep]));
  return h("section.b-notice",
    h("p.b-notice-t", "Shipped by itself · " + c.jobLabel),
    h("h2.b-notice-h", c.headline),
    c.tally ? h("p.b-notice-b", shippedLine(c.tally)) : null,
    waits ? notLiveBlock(land, c.jobLabel + " runs the old setup until this merges.", Date.now()) : null,
    h("div.b-notice-acts", undo, keep),
    S.undoRefused.has(c.id) ? refusedBlock("Undo didn't run", S.undoRefused.get(c.id)) : null,
    h("button.s-link.b-notice-see", { type: "button", onclick: () => openCandidate(c) }, "See the change ›"),
    h("p.b-notice-c", "Undo puts the old setup back from the next run. The test counts it as a change that shipped too early."));
}

/** The job branch a not-live change waits on, as loaded; asks for it once and draws the notices again. */
function candBranch(id) {
  if (S.candLanding.has(id)) return S.candLanding.get(id);
  S.candLanding.set(id, null);
  api("landing/" + encodeURIComponent(id)).then((row) => {
    S.candLanding.set(id, landingModel(row));
    renderNotices();
  }, () => {});
  return null;
}

// J4: the change in full, over the board, with the browser's back to close it.
let candView = null;

function openCandidate(c) {
  if (!c || candView) return;
  const id = c.id;
  const before = document.activeElement;
  const title = h("span.s-title");
  const body = h("div.b-cand-b");
  const back = h("button.s-back", { type: "button", "aria-label": "Back to the board" }, "‹");
  const root = h("div.b-cand", { role: "dialog", "aria-modal": "true" },
    h("div.s-head.b-cand-h", back, title), body);
  const paint = (cur) => {
    title.textContent = !isOpen(cur) ? "Change"
      : cur.route === "approval" ? "Change to approve" : "Change being tested";
    root.setAttribute("aria-label", title.textContent);
    body.replaceChildren();
    appendKids(body, candBody(cur));
  };
  // A sheet opened over J4 (a finding, the whole change) takes Escape first.
  const onKey = (e) => { if (e.key === "Escape" && !document.querySelector(".f-sheet-root")) close(false); };
  const close = (fromHistory) => {
    if (!candView) return;
    root.remove();
    candView = null;
    document.body.classList.remove("b-cand-open");
    document.removeEventListener("keydown", onKey);
    if (!fromHistory && history.state && history.state.boardCand) history.back();
    if (before && before.isConnected && before.focus) before.focus({ preventScroll: true });
  };
  back.addEventListener("click", () => close(false));
  candView = { id, paint, close };
  paint(c);
  document.body.appendChild(root);
  document.body.classList.add("b-cand-open");
  document.addEventListener("keydown", onKey);
  history.pushState({ boardCand: true }, "");
  back.focus({ preventScroll: true });
}
window.addEventListener("popstate", () => { if (candView) candView.close(true); });

/** One part of a prompt edit: Takes out above Puts in, each only when it has lines. */
function editPart(p) {
  return [
    p.out ? [h("p.b-cand-k", "Takes out"), h("pre.b-cand-code.out.mono", p.out)] : null,
    p.in ? [h("p.b-cand-k", "Puts in"), h("pre.b-cand-code.in.mono", p.in)] : null,
  ];
}

/** "Your note", "You wrote this twice", "… three times", "… N times". */
function noteSource(times) {
  if (times <= 1) return "Your note";
  return "You wrote this " + (times === 2 ? "twice" : times === 3 ? "three times" : `${times} times`);
}

/**
 * What the retro went on (N10b §11), in rows: a note is its words in curly quotes and
 * where it came from; consecutive numbers from one job share one "From <job>'s own
 * numbers" line under them.
 */
function citeGroups(cites) {
  const out = [];
  for (const x of cites) {
    const last = out[out.length - 1];
    if (x.kind === "number" && last && last.kind === "numbers" && last.jobLabel === x.jobLabel) last.lines.push(x.text);
    else if (x.kind === "number") out.push({ kind: "numbers", jobLabel: x.jobLabel, lines: [x.text] });
    else if (x.kind === "note") out.push({ kind: "note", quote: `“${x.text}”`, source: noteSource(x.times), finding: x.finding });
    else out.push(x);
  }
  return out;
}

function citeRows(cites) {
  return h("div.b-cites", citeGroups(cites).map((g) => {
    if (g.kind === "note") {
      // "open ›" opens the finding the newest of these notes was left on (R2's sheet); a
      // note left on a pair has none to open.
      return h("div.b-cite", h("p.b-cite-q", g.quote), h("p.b-cite-s", g.source,
        g.finding ? [" · ", h("button.b-cite-open", { type: "button", onclick: () => openFinding(g.finding) }, "open ›")] : null));
    }
    if (g.kind === "numbers") {
      return h("div.b-cite", g.lines.map((t) => h("p.b-cite-q", t)),
        g.jobLabel ? h("p.b-cite-s", `From ${g.jobLabel}'s own numbers`) : null);
    }
    return g.url
      ? h("a.s-link.b-cand-cite", { href: g.url, target: "_blank", rel: "noopener noreferrer" }, g.text + " ›")
      : h("p.b-cite-q", g.text);
  }));
}

async function openFinding(id) {
  try {
    const r = await api("findings/" + encodeURIComponent(id));
    findingSheet(findingShape(r.finding || {}), r.ratings || null, {}, null);
  } catch (e) {
    toast(e.message);
  }
}

// J4d's sheet: every part of the change in prompt order, a hairline between parts.
function openWholeChange(c) {
  const before = document.activeElement;
  const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
  const close = () => {
    root.remove();
    document.removeEventListener("keydown", onKey, true);
    if (before && before.isConnected && before.focus) before.focus({ preventScroll: true });
  };
  const closeBtn = h("button.f-close", { type: "button", onclick: close }, "Close");
  const title = "The whole change · " + c.jobLabel;
  const grab = h("div.f-grab", { "aria-hidden": "true" });
  const sheetEl = h("section.f-sheet", { role: "dialog", "aria-modal": "true", "aria-label": title },
    grab,
    h("div.f-sheet-b",
      h("div.f-sheet-top", h("h2.f-sheet-h.b-whole-t", title), closeBtn),
      c.edit.parts.map((p) => h("div.b-whole-part", editPart(p)))));
  const root = h("div.f-sheet-root.b-whole", h("div.f-scrim", { onclick: close }), sheetEl);
  sheetSwipe(sheetEl, { grab: () => grab, onClose: close });
  document.body.appendChild(root);
  // Capture, so Escape closes this sheet and not the change under it.
  document.addEventListener("keydown", onKey, true);
  closeBtn.focus({ preventScroll: true });
}

function candBody(c) {
  const label = (t) => h("p.b-cand-l.mono", t);
  const e = c.edit;
  let edit;
  if (e.knob != null) {
    edit = h("div.b-cand-edit", h("p.b-cand-knob.mono", `${e.knob}: ${e.from} → ${e.to}`));
  } else if (c.route === "approval") {
    // J4a: words, not prompt text, so "Puts in" in sans --ink (N10 §5).
    const p = e.parts[0];
    edit = p && p.in ? h("div.b-cand-edit", h("p.b-cand-k", "Puts in"), h("p.b-cand-code.in.words", p.in)) : null;
  } else if (e.parts.length) {
    // J4d: the first part, the rest one tap away in the whole-change sheet.
    const more = e.parts.length - 1;
    edit = h("div.b-cand-edit", editPart(e.parts[0]),
      more ? h("button.b-cand-more", { type: "button", onclick: () => openWholeChange(c) },
        `+ ${more} more change${more === 1 ? "" : "s"} ›`) : null);
  }
  const parts = [
    label("The change"),
    h("h2.b-cand-head", c.headline),
    h("p.b-cand-meta", c.meta),
    c.what ? h("p.b-cand-what", c.what) : null,
    edit,
    label("Why the retro proposed it"),
    h("p.b-cand-why", c.why),
    c.cites.length ? [label("What the retro went on"), citeRows(c.cites)] : null,
  ];
  if (c.tally) {
    const tv = tallyView(c.tally);
    const words = barWords(c, localDay());
    const pct = (c.bar ? c.bar.fraction : 0) * 100;
    parts.push(label("How it's going"),
      h("p.b-cand-sent", tv.sentence),
      h("div.b-tally", tv.rows.map((r) => h("div.b-tally-r",
        h("span.b-tally-l", r.label),
        h("span.b-tally-t", { "aria-hidden": "true" },
          h("span.b-tally-f", { style: { width: `max(${r.count ? 4 : 0}px, ${(r.frac * 100).toFixed(1)}%)` } })),
        h("span.b-tally-n", String(r.count))))),
      h("p.b-cand-evh", words.heading),
      h("div.b-ev-track", { role: "img", "aria-label": c.bar ? c.bar.words : words.heading },
        h("span.b-ev-fill", { style: { width: pct.toFixed(1) + "%" } })),
      h("div.b-ev-foot", h("span", c.bar ? c.bar.words : ""), h("span", words.end)),
      words.auto ? h("p.b-cand-note", words.auto) : null,
      c.steady ? h("p.b-cand-note", c.steady) : null);
  } else if (c.route === "approval") {
    parts.push(label("How it ships"),
      h("p.b-cand-why", "This kind of change can't be tested on pairs of runs. It ships only if you say so."));
  }
  if (isOpen(c)) {
    const drop = h("button.s-btn.b-cand-btn", { type: "button" }, "Drop it");
    const ship = h("button.s-btn.primary.b-cand-btn", { type: "button" }, "Ship it");
    drop.addEventListener("click", () => decide(c, "drop", [drop, ship]));
    ship.addEventListener("click", () => decide(c, "ship", [drop, ship]));
    parts.push(h("div.b-cand-acts", drop, ship),
      h("p.b-cand-cap", c.route === "approval" ? "Doing nothing leaves it waiting." : "Doing nothing keeps the test running."));
  } else {
    parts.push(h("p.b-cand-status", candStatusLine(c)));
    if (c.status === "shipped") {
      const undo = h("button.s-btn.b-cand-btn", { type: "button" }, "Undo");
      const keep = owesNotice(c) ? h("button.s-btn.b-cand-btn", { type: "button" }, "Keep it") : null;
      const btns = [undo, keep].filter(Boolean);
      undo.addEventListener("click", () => decide(c, "undo", btns));
      if (keep) keep.addEventListener("click", () => decide(c, "keep", btns));
      parts.push(h("div.b-cand-acts", btns));
    }
  }
  return parts;
}

// J7, the scope's changes: a caption saying once what the rows' words measure, the open
// changes, then the closed ones behind one fold that opens in place (J7b).
function changesBody(w, m) {
  const { open, closed } = changeRows(m.candidates);
  const shown = S.closedOpen.has(w.id);
  const row = (r) => h("button.b-chg-row" + (r.closed ? ".closed" : ""), { type: "button", onclick: () => openCandidate(r.c) },
    h("span.b-chg-b", h("span.b-chg-h", r.c.headline), h("span.b-chg-m", r.line)),
    h("span.b-run-chev", { "aria-hidden": "true" }, "›"));
  const fold = closed.length
    ? h("button.b-chg-fold", { type: "button", "aria-expanded": String(shown),
        onclick: () => { if (shown) S.closedOpen.delete(w.id); else S.closedOpen.add(w.id); repaintCard(w.id); } },
      shown ? `Hide the ${closed.length} closed` : `+ ${closed.length} closed ›`)
    : null;
  return h("div.b-chg", { inert: editing() },
    h("p.b-pair-cap", "How close each is to shipping by itself, as of this morning. Tap one to read it, ship it or drop it."),
    open.length ? open.map(row) : h("p.muted.b-none.b-chg-none", "nothing being tested"),
    fold,
    shown ? closed.map(row) : null);
}

function repaintCard(widgetId) {
  const w = live().find((x) => x.id === widgetId);
  const card = S.cards.get(widgetId);
  const m = S.results.get(widgetId);
  if (w && card && m) fillCard(card, w, m);
}

// ---------------------------------------------------------------- editing

function startEditing() {
  if (editing()) return;
  S.draft = S.widgets.map((w) => Object.assign({}, w));
  S.selected = null;
  S.dockView = "add";
  S.dockHidden = false;
  ensureSources().then(() => { if (editing()) renderDock(); });
  ensureJobs();
  render();
}

async function finishEditing() {
  const draft = S.draft;
  editBtn.disabled = true;
  try {
    const r = await apiPost("board", { widgets: draft, base: S.version });
    S.widgets = draft;
    S.version = r.version ?? S.version;
    S.draft = null;
    closeEditor();
    render();
  } catch (e) {
    if (e.status === 409) {
      S.draft = null;
      closeEditor();
      toast("The board was saved from somewhere else meanwhile. Reloaded it; these edits were not kept.");
      await load();
    } else {
      toast(e.message);
    }
  } finally {
    editBtn.disabled = false;
  }
}

editBtn.addEventListener("click", () => (editing() ? finishEditing() : startEditing()));

document.getElementById("back").addEventListener("click", (e) => {
  if (editing() && JSON.stringify(S.draft) !== JSON.stringify(S.widgets)
      && !confirm("Leave the board without saving these edits?")) e.preventDefault();
});

function addWidget(w, slot) {
  if (!editing()) startEditing();
  const [dw, dh] = DEFAULT_SIZE[w.kind] || [1, 2];
  const size = clampBox({ w: w.w || dw, h: w.h || dh, x: 0, y: 0 }, COLS, MAX_H);
  const at = slot && slot.x != null ? { x: slot.x, y: slot.y } : firstFreeSlot(S.draft, size.w, size.h, COLS);
  const widget = Object.assign({}, w, { id: newId() }, size, at);
  S.draft = placeWidget(S.draft.concat([widget]), widget.id, at.x, at.y, size.w, size.h, COLS, MAX_H);
  S.selected = widget.id;
  render();
  evalWidget(S.draft.find((x) => x.id === widget.id));
  return widget;
}

// A suggestion added from B4, outside edit mode, is pinned in one tap — the page
// saves straight away rather than leaving him in an edit mode he did not ask for.
// Inside edit mode it joins the draft like anything else.
async function addSuggestion(s) {
  const wasEditing = editing();
  addWidget(Object.assign({}, s.widget || {}));
  if (!wasEditing) await finishEditing();
  else closeSheet();
}

function removeWidget(id) {
  S.draft = S.draft.filter((w) => w.id !== id);
  if (S.selected === id) S.selected = null;
  render();
}

function copyWidget(id) {
  const src = S.draft.find((w) => w.id === id);
  if (!src) return;
  const copy = Object.assign({}, src, { binding: JSON.parse(JSON.stringify(src.binding || {})) });
  delete copy.id;
  addWidget(copy);
}

function toolsFor(w) {
  return h("div.b-tools",
    h("button", { type: "button", onclick: (e) => { e.stopPropagation(); openEditor(w.kind, w); } }, "edit"),
    h("span", { "aria-hidden": "true" }, " · "),
    h("button", { type: "button", onclick: (e) => { e.stopPropagation(); copyWidget(w.id); } }, "copy"),
    h("span", { "aria-hidden": "true" }, " · "),
    h("button", { type: "button", onclick: (e) => { e.stopPropagation(); removeWidget(w.id); } }, "remove"));
}

// ----------------------------------------------------- dragging (pointer events)
//
// Pointer events rather than HTML5 drag-and-drop: the latter never fires on touch.
// A drag re-places from the layout it started with on every cell it crosses, so
// pushing a neighbour down and then moving away lets the neighbour back up.

let drag = null;

function wireCard(card, id) {
  const handle = card.querySelector(".b-handle");
  const corner = card.querySelector(".b-resize");
  handle.addEventListener("pointerdown", (e) => beginDrag(e, id, "move"));
  corner.addEventListener("pointerdown", (e) => beginDrag(e, id, "resize"));
  card.addEventListener("click", (e) => {
    if (!editing() || e.target.closest("button, a, input, select, label, iframe")) return;
    if (DESKTOP.matches) { S.selected = id; layoutGrid(mainEl.querySelector(".b-grid")); }
    else { const w = S.draft.find((x) => x.id === id); if (w) openEditor(w.kind, w); }
  });
}

function beginDrag(e, id, mode) {
  if (!editing() || (mode === "resize" && !DESKTOP.matches)) return;
  e.preventDefault();
  const grid = mainEl.querySelector(".b-grid");
  const start = S.draft.map((w) => Object.assign({}, w));
  const w0 = start.find((w) => w.id === id);
  const rect = grid.getBoundingClientRect();
  const c0 = cellAt(e.clientX, e.clientY, rect, COLS, ROW_PX, GAP_PX);
  drag = { id, mode, start, w0, c0, grid, key: "", pid: e.pointerId, target: e.currentTarget };
  e.currentTarget.setPointerCapture(e.pointerId);
  S.selected = id;
  S.cards.get(id)?.classList.add("dragging");
  layoutGrid(grid);
}

window.addEventListener("pointermove", (e) => {
  if (!drag || e.pointerId !== drag.pid) return;
  const { id, mode, start, w0, c0, grid } = drag;
  let next;
  if (DESKTOP.matches) {
    const c = cellAt(e.clientX, e.clientY, grid.getBoundingClientRect(), COLS, ROW_PX, GAP_PX);
    const box = mode === "move"
      ? { x: w0.x + c.x - c0.x, y: w0.y + c.y - c0.y, w: w0.w, h: w0.h }
      // A resize grows from the top-left corner, which stays put: the width is capped
      // at the columns to its right rather than letting clampBox slide it left.
      : { x: w0.x, y: w0.y, w: Math.min(COLS - w0.x, w0.w + c.x - c0.x), h: w0.h + c.y - c0.y };
    const b = clampBox(box, COLS, MAX_H);
    const key = [b.x, b.y, b.w, b.h].join(",");
    if (key === drag.key) return;
    drag.key = key;
    next = placeWidget(start, id, b.x, b.y, b.w, b.h, COLS, MAX_H);
  } else {
    // The phone flows the boxes, so a drop target is a card, not a cell: dropping on
    // a card takes its place and pushes it on down the reading order.
    const under = document.elementsFromPoint(e.clientX, e.clientY)
      .map((el) => el.closest && el.closest(".b-card")).find((el) => el && el.dataset.id !== id);
    const t = under && start.find((w) => w.id === under.dataset.id);
    const key = t ? t.id : "";
    if (!t || key === drag.key) return;
    drag.key = key;
    next = placeWidget(start, id, t.x, t.y, w0.w, w0.h, COLS, MAX_H);
  }
  S.draft = next;
  layoutGrid(grid);
});

function endDrag(e) {
  if (!drag || e.pointerId !== drag.pid) return;
  S.cards.get(drag.id)?.classList.remove("dragging");
  drag = null;
  layoutGrid(mainEl.querySelector(".b-grid"));
}
window.addEventListener("pointerup", endDrag);
window.addEventListener("pointercancel", endDrag);

// ------------------------------------------------- add panel (B2 sheet / D2 dock)

let sheet = null;
let pendingSlot = null;

function addPanel(onClose) {
  const desk = DESKTOP.matches;
  const search = h("input.b-search", { type: "search", placeholder: "search tables, jobs, widgets",
                                       "aria-label": "search tables, jobs, widgets" });
  const kindsEl = h("div.b-kinds");
  const suggEl = h("div.b-from");
  const draw = () => {
    const q = search.value.trim().toLowerCase();
    const hit = (...s) => !q || s.join(" ").toLowerCase().includes(q);
    kindsEl.replaceChildren(...KINDS.filter((k) => hit(k.label, k.phone, k.desk)).map((k) => {
      const b = h("button.b-kind", { type: "button", "data-kind": k.kind },
        h("span.b-kind-t", k.label), h("span.b-kind-d", desk ? k.desk : k.phone));
      wireKind(b, k.kind);
      return b;
    }));
    const sugg = S.suggestions.filter((s) => hit(s.title, s.line));
    suggEl.replaceChildren(
      ...(sugg.length ? [h("div.s-label.b-from-h", "from your jobs")] : []),
      ...sugg.map((s) => h("div.b-from-r",
        h("div.grow", h("div.b-from-t", s.title || ""), h("div.b-from-l", s.line || "")),
        h("button.s-link.b-add", { type: "button", onclick: () => addSuggestion(s) }, "add"))));
  };
  search.addEventListener("input", draw);
  draw();
  ensureSources().then(draw);
  return h("div.b-addp",
    h("div.b-addp-h", h("h2.b-addp-t", "Add widget"),
      onClose ? h("button.b-x", { type: "button", "aria-label": "Close", onclick: onClose }, "✕") : null),
    search,
    desk ? h("div.s-label.b-kinds-h", "kinds") : null,
    kindsEl, suggEl);
}

// A kind is tapped (opens its editor at the first free slot, or the slot the dashed
// cell offered) or, on the desktop, dragged onto the grid (opens its editor at the
// cell it was dropped on).
function wireKind(btn, kind) {
  btn.addEventListener("pointerdown", (e) => {
    if (!DESKTOP.matches) return;
    const sx = e.clientX, sy = e.clientY;
    let ghost = null;
    const move = (ev) => {
      if (!ghost && Math.hypot(ev.clientX - sx, ev.clientY - sy) < 6) return;
      if (!ghost) {
        ghost = h("div.b-ghost", kindInfo(kind).label);
        document.body.appendChild(ghost);
      }
      ghost.style.left = ev.clientX + 8 + "px";
      ghost.style.top = ev.clientY + 8 + "px";
    };
    const up = (ev) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      if (!ghost) return;
      ghost.remove();
      btn._dragged = true;
      const grid = mainEl.querySelector(".b-grid");
      if (!grid) return;
      const r = grid.getBoundingClientRect();
      if (ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top) return;
      openEditor(kind, null, cellAt(ev.clientX, ev.clientY, r, COLS, ROW_PX, GAP_PX));
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  });
  btn.addEventListener("click", () => {
    if (btn._dragged) { btn._dragged = false; return; }
    openEditor(kind, null, pendingSlot);
  });
}

function openAdd(slot) {
  if (!editing()) startEditing();
  pendingSlot = slot || null;
  if (DESKTOP.matches) {
    S.dockView = "add";
    S.dockHidden = false;
    renderDock();
    return;
  }
  closeSheet();
  const grab = h("div.b-grab", { "aria-hidden": "true" });
  const panel = h("div.b-sheet", { role: "dialog", "aria-label": "Add widget" }, grab, addPanel(null));
  sheet = h("div.b-sheet-wrap", h("div.b-scrim", { onclick: closeSheet }), panel);
  sheetSwipe(panel, { grab: () => grab, onClose: closeSheet });
  document.body.appendChild(sheet);
}
function closeSheet() { if (sheet) { sheet.remove(); sheet = null; } }

function renderDock() {
  // The dock's ✕ folds it away for more board; the dashed cell brings it back.
  const show = editing() && DESKTOP.matches && !S.dockHidden;
  dockEl.hidden = !show;
  if (!show) return;
  if (S.dockView === "editor" && editorEl) {
    if (editorEl.parentNode !== dockEl) dockEl.replaceChildren(editorEl);
    return;
  }
  dockEl.replaceChildren(addPanel(() => { S.dockHidden = true; renderDock(); }));
}

// ------------------------------------------------------------- editor (B3)

let editorEl = null;
let previewTimer = 0;

function closeEditor() {
  clearTimeout(previewTimer);
  if (editorEl) editorEl.remove();
  editorEl = null;
  S.dockView = "add";
  if (editing()) renderDock();
}

// "Only rows where" is one filter: the source accepts up to six, B3 draws one select.
// A widget saved with more keeps the rest untouched; the select edits the first.
function whereOptions(src) {
  const out = [{ id: "", label: "all rows" }];
  for (const f of (src && src.filters) || []) {
    for (const v of f.values || []) out.push({ id: JSON.stringify({ column: f.column, value: v }), label: `${f.column} = ${v}` });
  }
  return out;
}

/**
 * Open the editor for `kind`: an existing widget to change, or a new one to add at
 * `slot`. On the phone it is B3, a screen of its own; on the desktop it takes the dock.
 */
async function openEditor(kind, existing, slot) {
  if (!editing()) startEditing();
  closeSheet();
  clearTimeout(previewTimer);
  const meta = await ensureSources();
  if (["mute", "run", "scope"].some((f) => KIND_FIELDS[kind].includes(f))) await ensureJobs();
  if (kind === "app") await ensureApps();
  const sources = meta.sources || [];
  const draft = existing
    ? JSON.parse(JSON.stringify(existing))
    : { kind, title: DEFAULT_TITLE[kind] || "", binding: {} };
  draft.binding = draft.binding || {};
  if (!existing && KIND_FIELDS[kind].includes("source") && sources[0]) draft.binding.source = sources[0].name;

  const form = h("div.b-form");
  const preview = h("div.b-preview");
  // Inert: the preview's switches and buttons are pictures of the widget, not the
  // widget — a tap there must not mute a scope or start a job.
  const cardHost = h("section.b-card.b-card-prev", { inert: true });
  preview.append(h("div.s-label", "preview"), cardHost);

  const field = (label, control) => h("label.b-field", h("span.b-field-l", label), control);
  const select = (options, value, onchange, mono) => {
    const sel = h("select.b-sel" + (mono ? ".mono" : ""),
      options.map((o) => h("option", { value: o.id, selected: String(o.id) === String(value ?? "") }, o.label)));
    sel.addEventListener("change", () => { onchange(sel.value); refresh(); });
    return sel;
  };
  const b = draft.binding;
  const srcOf = () => sources.find((x) => x.name === (FIXED_SOURCE[kind] || b.source)) || null;
  // A source whose rows are week or month labels is bucketed by that; a timestamped
  // one by the period the binding picks (the source's rule, board.py `_period`).
  const fixedPeriod = () => { const t = srcOf() && srcOf().time; return t === "week" || t === "month" ? t : null; };
  const periodOf = () => fixedPeriod() || b.period || "day";
  const checks = (legend, items, isOn, onToggle, empty) => h("fieldset.b-checks", h("legend.b-field-l", legend),
    items.length ? items.map((it) => {
      const c = h("input", { type: "checkbox", checked: isOn(it.id) });
      c.addEventListener("change", () => { onToggle(it.id, c.checked); refresh(); });
      return h("label.b-check", c, h("span", it.label));
    }) : h("div.muted.b-none", empty));

  const build = () => {
    const rows = [];
    for (const f of KIND_FIELDS[kind]) {
      if (f === "title") {
        const t = h("input.b-in", { type: "text", value: draft.title || "", maxlength: 120,
                                    placeholder: "what this widget shows" });
        t.addEventListener("input", () => { draft.title = t.value; refresh(); });
        rows.push(field("Title", t));
      } else if (f === "source") {
        rows.push(field("Source", select(sources.map((x) => ({ id: x.name, label: x.name })), b.source,
          (v) => { b.source = v; delete b.value; delete b.where; delete b.columns; build(); }, true)));
      } else if (f === "value") {
        const vals = (srcOf() && srcOf().values) || [];
        if (b.value == null && vals[0]) b.value = vals[0].id;
        rows.push(field("Value", select(vals, b.value, (v) => { b.value = v; }, true)));
      } else if (f === "where") {
        const list = Array.isArray(b.where) ? b.where : [];
        rows.push(field("Only rows where", select(whereOptions(srcOf()), list[0] ? JSON.stringify(list[0]) : "",
          (v) => { b.where = (v ? [JSON.parse(v)] : []).concat(list.slice(1)); }, true)));
      } else if (f === "period") {
        if (fixedPeriod()) continue;
        const ids = Array.isArray(meta.periods) && meta.periods.length ? meta.periods : ["day", "week", "month"];
        if (b.period == null) b.period = ids[0];
        rows.push(field("By", select(ids.map((id) => ({ id, label: id })), b.period, (v) => { b.period = v; build(); })));
      } else if (f === "window") {
        const ids = Array.isArray(meta.windows) && meta.windows.length ? meta.windows : ["latest", "current", "all"];
        if (b.window == null) b.window = ids.includes("current") ? "current" : ids[0];
        rows.push(field("Window", select(ids.map((id) => ({ id, label: windowLabel(id, periodOf()) })), b.window,
          (v) => { b.window = v; })));
      } else if (f === "compare") {
        if (b.compare === undefined) b.compare = null;
        rows.push(field("Compare with", select(COMPARES.map((n) => ({ id: n == null ? "" : n, label: compareLabel(n, periodOf()) })),
          b.compare == null ? "" : b.compare, (v) => { b.compare = v ? Number(v) : null; })));
      } else if (f === "count") {
        if (b.count == null) b.count = 8;
        rows.push(field("Over", select(COUNTS.map((n) => ({ id: n, label: `the last ${n} ${periodOf()}s` })), b.count,
          (v) => { b.count = Number(v); })));
      } else if (f === "style") {
        if (b.style == null) b.style = "bars";
        rows.push(field("Draw as", select([{ id: "bars", label: "bars, for counts" }, { id: "line", label: "a line, for shares" }],
          b.style, (v) => { b.style = v; })));
      } else if (f === "columns") {
        const cols = (srcOf() && srcOf().columns) || [];
        if (!Array.isArray(b.columns)) b.columns = cols.slice(0, 4);
        rows.push(checks("Columns (up to 8)", cols.map((c) => ({ id: c, label: c })), (id) => b.columns.includes(id),
          (id, on) => { b.columns = on ? b.columns.concat([id]).slice(0, 8) : b.columns.filter((x) => x !== id); },
          "the source lists no columns"));
      } else if (f === "limit") {
        const opts = LIMITS[kind];
        if (b.limit == null) b.limit = opts[1];
        // An items widget counts cards, not rows; the cards the source ranks come on top.
        const unit = kind === "items" ? ["Cards", (n) => n + (n === 1 ? " card" : " cards")] : ["Rows", (n) => n + " rows"];
        rows.push(field(unit[0], select(opts.map((n) => ({ id: n, label: unit[1](n) })), b.limit,
          (v) => { b.limit = Number(v); })));
      } else if (f === "text") {
        const t = h("textarea.b-in.b-ta", { rows: 3, maxlength: 500, placeholder: "a question, or something to keep in view" });
        t.value = b.text || "";
        t.addEventListener("input", () => { b.text = t.value; refresh(); });
        rows.push(field("Text", t));
      } else if (f === "scope") {
        const opts = (S.scopes || []).map((s) => ({ id: s, label: s }));
        if (b.scope == null && opts[0]) b.scope = opts[0].id;
        rows.push(field("Scope", opts.length ? select(opts, b.scope, (v) => { b.scope = v; })
          : h("div.muted.b-none", "no scopes listed")));
      } else if (f === "app") {
        const opts = (S.apps || []).map((a) => ({ id: a.id, label: a.title || a.id }));
        if (b.app == null && opts[0]) b.app = opts[0].id;
        rows.push(field("App", opts.length ? select(opts, b.app, (v) => { b.app = v; })
          : h("div.muted.b-none", "the jobs source lists no apps")));
      } else if (f === "mute" || f === "run") {
        // binding.items holds both kinds in order: switches first, then run buttons.
        // An auto-apply item (bound elsewhere) is kept as it is; this form offers none.
        b.items = Array.isArray(b.items) ? b.items : [];
        const key = f === "mute" ? "scope" : "job";
        const items = f === "mute" ? (S.scopes || []).map((x) => ({ id: x, label: x + " notifications" }))
                                   : (S.jobs || []).map((j) => ({ id: j.id, label: "run " + j.name }));
        rows.push(checks(f === "mute" ? "Notification switches" : "Run buttons", items,
          (id) => b.items.some((it) => it.type === f && it[key] === id),
          (id, on) => {
            const rest = b.items.filter((it) => !(it.type === f && it[key] === id));
            b.items = on ? rest.concat([{ type: f, [key]: id }]) : rest;
            b.items.sort((x, y) => ["mute", "run", "auto_apply"].indexOf(x.type) - ["mute", "run", "auto_apply"].indexOf(y.type));
          },
          f === "mute" ? "no scopes listed" : "no runnable jobs listed"));
      }
    }
    form.replaceChildren(...rows);
    refresh();
  };

  let pgen = 0;
  const refresh = () => {
    clearTimeout(previewTimer);
    previewTimer = setTimeout(async () => {
      const g = ++pgen;
      const probe = Object.assign({ id: draft.id || "preview" }, draft);
      let model;
      try { model = evalModel(kind, await apiPost("board/eval", { widget: probe, range: S.range, scope: S.scope })); }
      catch (e) { model = { kind, error: e.message }; }
      if (g !== pgen || !cardHost.isConnected) return;
      // The preview never hosts a live app frame: one tile per app on screen.
      if (kind === "app") {
        cardHost.replaceChildren(h("div.b-card-h", h("span.b-card-t", draft.title || "App")),
          h("div.b-card-b.muted", model.error ? "could not evaluate · " + model.error : "the app draws its tile here"),
          ...(model.foot ? [h("div.b-foot.mono", model.foot)] : []));
      } else {
        fillCard(cardHost, draft, model);
      }
    }, 250);
  };

  const save = h("button.s-btn.primary.b-save", { type: "button" }, existing ? "Save changes" : "Add to board");
  save.addEventListener("click", () => {
    if (existing) {
      S.draft = S.draft.map((w) => (w.id === existing.id ? Object.assign({}, w, draft) : w));
      closeEditor();
      render();
      const fresh = S.cards.get(existing.id);
      if (fresh) fillCard(fresh, draft, S.results.get(existing.id));
      evalWidget(S.draft.find((w) => w.id === existing.id));
    } else {
      closeEditor();
      addWidget(draft, slot);
    }
  });
  const remove = existing && !DESKTOP.matches
    ? h("button.s-btn.danger.b-remove", { type: "button", onclick: () => { closeEditor(); removeWidget(existing.id); } },
      "Remove from board")
    : null;

  const head = h("div.s-head.b-ed-head",
    h("button.s-back", { type: "button", "aria-label": "Back", onclick: () => closeEditor() }, "‹"),
    h("span.s-title", kindInfo(kind).label));
  editorEl = h("div.b-editor", { role: "dialog", "aria-label": kindInfo(kind).label + " widget" },
    head, h("div.b-ed-body", preview, form), h("div.b-ed-foot", remove, save));
  if (DESKTOP.matches) {
    S.dockView = "editor";
    S.dockHidden = false;
    dockEl.hidden = false;
    dockEl.replaceChildren(editorEl);
  } else {
    document.body.appendChild(editorEl);
  }
  build();
}

// The layout changes across 1024 px: the dock and the sheet belong to different
// surfaces, so crossing it puts the add panel where the new surface keeps it.
DESKTOP.addEventListener("change", () => {
  closeSheet();
  closeEditor();
  render();
});

ensureJobs().then(renderChips);
load();
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") loadLanding(); });
