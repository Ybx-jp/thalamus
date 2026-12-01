// Shared by the jobs and board pages. Nothing here knows what a job is: it fetches
// through the console's /api/jobs/ proxy, builds DOM without ever parsing a string as
// HTML, and maps a source-sent tone onto a class. Every word the pages show arrives
// from the jobs source already composed; these helpers print it.
"use strict";

const SURFACE_TIMEOUT_MS = 15000;

// A fresh AbortController per request: a signal is single-use, and a hoisted one
// would wedge every later request after the first timeout.
function surfaceFetch(url, opts) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), SURFACE_TIMEOUT_MS);
  return fetch(url, Object.assign({}, opts, { signal: ctl.signal }))
    .finally(() => clearTimeout(timer));
}

// GET a jobs-source path. Resolves to the parsed body; rejects with an Error whose
// message is the source's own `error` field when it sent one, so the page can print
// the reason rather than a status code.
async function api(path) {
  const res = await surfaceFetch("api/jobs/" + path);
  return apiBody(res);
}

async function apiPost(path, body) {
  const res = await surfaceFetch("api/jobs/" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  return apiBody(res);
}

async function apiBody(res) {
  let data = null;
  try { data = await res.json(); } catch (_) { data = null; }
  if (!res.ok) {
    const err = new Error((data && data.error) || ("HTTP " + res.status));
    err.status = res.status;
    throw err;
  }
  return data || {};
}

// h("div.card.wide", {onclick}, child, "text", [more]) — the only DOM builder. Strings
// become text nodes, always; there is no path from data to markup.
function h(spec, attrs, ...kids) {
  const [tag, ...classes] = spec.split(".");
  const el = document.createElement(tag || "div");
  if (classes.length) el.className = classes.join(" ");
  if (attrs && (typeof attrs !== "object" || attrs instanceof Node || Array.isArray(attrs))) {
    kids.unshift(attrs);
    attrs = null;
  }
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className += (el.className ? " " : "") + v;
    else if (k === "text") el.textContent = v;
    else if (k === "style" && typeof v === "object") {
      // setProperty, not Object.assign: a custom property ("--scope") assigned as a
      // field on CSSStyleDeclaration is silently dropped.
      for (const [prop, val] of Object.entries(v)) {
        if (prop.startsWith("--")) el.style.setProperty(prop, val);
        else el.style[prop] = val;
      }
    }
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, String(v));
  }
  appendKids(el, kids);
  return el;
}

function appendKids(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k == null || k === false) continue;
    el.appendChild(k instanceof Node ? k : document.createTextNode(String(k)));
  }
}

// A scope's identity hue — the roster's, verbatim (pinned to app.js by
// tests/test_console_surface.py), so a scope is one colour on every console page. It
// marks which scope a row belongs to and means nothing about how the row is doing; a
// status is always a tone beside a word.
const MAIN_HUE = "#9a8cff";                                        // violet
const PALETTE = ["#e0a45c", "#4db6a6", "#6db3f2", "#e07a9c",       // amber, teal, sky, rose
                 "#8fce6b", "#c79bf0"];                            // moss, orchid
function hashHue(name) {
  let h = 0;
  for (let i = 0; i < name.length; i++) h = (Math.imul(h, 31) + name.charCodeAt(i)) >>> 0;
  return PALETTE[h % PALETTE.length];
}
// A row with no scope gets the hairline grey: it belongs to nobody, which is not a hue.
function scopeHue(name) {
  if (!name) return "var(--muted)";
  return name === "main" ? MAIN_HUE : hashHue(name);
}

const TONES = ["ok", "faint", "danger", "pending", "muted", "accent", "warn"];

// The class for a source-sent tone. An unknown tone renders as muted rather than as
// nothing, so a source newer than this page still shows its word.
function toneClass(tone) {
  return "tone-" + (TONES.indexOf(tone) >= 0 ? tone : "muted");
}

// A status as the source sent it: the word, in its tone's colour. Null renders nothing.
function statusWord(status, extra) {
  if (!status || !status.word) return null;
  return h("span." + toneClass(status.tone) + (extra ? "." + extra : ""), status.word);
}

let toastTimer = 0;
function toast(msg) {
  let el = document.getElementById("s-toast");
  if (!el) {
    el = h("div.s-toast", { id: "s-toast", role: "status", hidden: true });
    document.body.appendChild(el);
  }
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 3500);
}

// A labelled switch. `onchange(checked)` may return a promise; while it is pending
// the input is disabled, and a rejection puts the knob back and toasts the reason.
function switchEl(checked, label, onchange) {
  const input = h("input", { type: "checkbox", role: "switch", "aria-label": label });
  input.checked = !!checked;
  input.addEventListener("change", async () => {
    input.disabled = true;
    try { await onchange(input.checked); }
    catch (e) { input.checked = !input.checked; toast(e.message); }
    finally { input.disabled = false; }
  });
  return h("label.s-switch", input, h("span.track"), h("span.knob"));
}

function errorBox(e) {
  return h("div.s-err", { role: "alert" }, e && e.message ? e.message : String(e));
}

// ---- rating: one component for every place a verdict is given ----
//
// The rows, the finding sheet and the reasons panel (designer N7 §2–§3, R1, R2, R5).
// Every word is the source's: the item's own (meta, headline, why, code, source) and
// the rating set's (verdict words, each verdict's question and reasons, the writing
// reasons, the note's placeholder and limit, the saved line), so a reason set changes
// without a console release. The labels framing the sheet ("Why it matters", "Close")
// are this page's own furniture, like a section heading.
//
// A rating has one draft per item, shared by the item's row and its sheet, so a verdict
// given in the sheet is the row's verdict when the sheet closes.

const RATING_DRAFTS = new WeakMap();
document.addEventListener("scroll", () => foldPassed(), true);

function ratingDraft(item) {
  let d = RATING_DRAFTS.get(item);
  if (!d) {
    const r = item.rating;
    d = { open: false, busy: false, picks: new Set(r ? r.reasons || [] : []), note: (r && r.note) || "" };
    RATING_DRAFTS.set(item, d);
  }
  return d;
}

// Back to what is saved: the panel's unsaved picks and note are dropped.
function resetDraft(item, d) {
  const r = item.rating;
  d.picks = new Set(r ? r.reasons || [] : []);
  d.note = (r && r.note) || "";
}

function writingIds(set) {
  return new Set(((set && set.writing && set.writing.reasons) || []).map((x) => x.id));
}

// What a verdict tap sends: the label alone, which the source stores with no reasons
// ("skipped"). Reasons and the note go only with Done, as a list even when empty, since
// Done with nothing picked means "looked, chose none" (designer, 2026-11-28).
function verdictBody(value) {
  return { label: value };
}

// A switch to another verdict keeps the writing reasons and the note already in the
// panel and drops the old verdict's own reasons (N7 §2); they are saved on Done.
function switchDraft(d, set) {
  const writing = writingIds(set);
  d.picks = new Set(Array.from(d.picks).filter((id) => writing.has(id)));
}

async function saveRating(item, body) {
  const res = await apiPost("findings/" + encodeURIComponent(item.id) + "/label", body);
  item.rating = res.rating || { label: body.label, reasons: body.reasons ?? null, note: body.note ?? null };
  return item.rating;
}

// The verdict buttons and, under them, the reasons panel or, once a rating has reasons
// or a note, the line saying what was said (R6). `repaint` redraws this block only, so a
// tap does not rebuild the row around it.
function ratingBlock(item, set, onRated) {
  const block = h("div.f-rating");
  const d = ratingDraft(item);
  const verdicts = (set && set.verdicts) || [];
  let outside = null;
  const close = (keep) => closePanel(item, d, set, block, repaint, keep);
  const repaint = () => {
    block.replaceChildren();
    appendKids(block, ratingKids(item, set, d, verdicts, repaint, onRated, close));
    if (d.open) OPEN_PANELS.add(block); else OPEN_PANELS.delete(block);
    for (const b of OPEN_PANELS) if (!b.isConnected) OPEN_PANELS.delete(b);
    document.body.classList.toggle("f-panels-open", OPEN_PANELS.size > 0);
    if (d.open && !outside) {
      outside = (e) => onOutside(e, block, d, close);
      document.addEventListener("click", outside, true);
    } else if (!d.open && outside) {
      document.removeEventListener("click", outside, true);
      outside = null;
      PENDING_FOLDS.delete(block);
    }
  };
  repaint();
  return block;
}

// Whether the panel holds picks or a note that differ from what is saved.
function draftDirty(item, d) {
  const r = item.rating || {};
  const saved = new Set(r.reasons || []);
  if (saved.size !== d.picks.size || Array.from(d.picks).some((id) => !saved.has(id))) return true;
  return d.note.trim() !== ((r.note || "").trim());
}

// Every way a panel closes except Skip keeps what was picked: picks or a note are
// posted as Done would post them; with nothing changed it closes as a skip (designer,
// 2026-11-28). The panel folds at once and the save follows; a refused save is printed
// and the picks stay in the draft for the next open.
async function closePanel(item, d, set, block, repaint, keep) {
  const save = keep && draftDirty(item, d) && item.rating;
  if (!save) resetDraft(item, d);
  d.open = false;
  keepBelow(block, repaint);
  if (!save) return;
  try {
    const note = d.note.trim();
    await saveRating(item, { label: item.rating.label, reasons: Array.from(d.picks), note: note || null });
    resetDraft(item, d);
  } catch (err) {
    toast(err.message);
  }
  keepBelow(block, repaint);
}

// A tap outside an open panel (designer, 2026-11-28). On another row's verdict or panel,
// this panel stays open and folds once it has scrolled fully above the view, so nothing
// under the thumb moves; anywhere else, nothing was aimed at, so it closes at once. The
// close runs in the capture phase, before the tap reaches its target, and the page is
// scrolled by however far the closing panel moved that target where there is room to.
function onOutside(e, block, d, close) {
  if (!d.open) return;
  if (!block.isConnected) { close(true); return; }
  if (block.contains(e.target)) return;
  if (inRating(e.target)) { PENDING_FOLDS.set(block, () => close(true)); return; }
  const target = e.target && e.target.getBoundingClientRect ? e.target : null;
  const before = target ? target.getBoundingClientRect().top : 0;
  close(true);
  if (target && target.isConnected) {
    const moved = target.getBoundingClientRect().top - before;
    if (moved) scrollerOf(target).scrollBy(0, moved);
  }
}

function inRating(el) {
  for (let n = el; n; n = n.parentElement) if (n.classList && n.classList.contains("f-rating")) return true;
  return false;
}

// Blocks with a panel open. While any is, the browser's scroll anchoring is off
// (surface.css): it would otherwise move the page when a second panel opens, which
// measured 481 px on a 430 px phone with the first panel scrolled half out of view; the
// component keeps content still itself (onOutside, keepBelow).
const OPEN_PANELS = new Set();

// Panels waiting to fold until they are out of view above. One capture listener sees
// the page's scroll and any container's.
const PENDING_FOLDS = new Map();

function foldPassed() {
  for (const [block, fold] of PENDING_FOLDS) {
    if (!block.isConnected) { PENDING_FOLDS.delete(block); continue; }
    const sc = scrollerOf(block);
    const top = sc === window ? 0 : sc.getBoundingClientRect().top;
    if (block.getBoundingClientRect().bottom <= top) { PENDING_FOLDS.delete(block); fold(); }
  }
}

// Repaint a block, and when it sits above the view, scroll by however much it changed
// height, so the content in view stays where it is.
function keepBelow(block, repaint) {
  const sc = block.isConnected ? scrollerOf(block) : null;
  const top = sc && sc !== window ? sc.getBoundingClientRect().top : 0;
  const r = block.getBoundingClientRect();
  repaint();
  if (!sc || r.bottom > top) return;
  const grew = block.getBoundingClientRect().height - r.height;
  if (grew) sc.scrollBy(0, grew);
}

// The element that scrolls `el` into view: its nearest ancestor that scrolls (a desktop
// board card, a sheet's body), else the page.
function scrollerOf(el) {
  for (let n = el.parentElement; n && n !== document.body; n = n.parentElement) {
    const y = getComputedStyle(n).overflowY;
    if ((y === "auto" || y === "scroll") && n.scrollHeight > n.clientHeight) return n;
  }
  return window;
}

// R6: "You said: <reason words joined by ·> · “<note>”", or null for a rating with
// neither. A reason id the set no longer offers is left out rather than printed raw.
function saidLine(item, set) {
  const r = item.rating;
  if (!r) return null;
  const words = new Map();
  for (const v of (set && set.verdicts) || []) for (const x of v.reasons || []) words.set(x.id, x.words);
  for (const x of (set && set.writing && set.writing.reasons) || []) words.set(x.id, x.words);
  const parts = (r.reasons || []).map((id) => words.get(id)).filter(Boolean);
  if (r.note && r.note.trim()) parts.push("“" + r.note.trim() + "”");
  return parts.length ? "You said: " + parts.join(" · ") : null;
}

function ratingKids(item, set, d, verdicts, repaint, onRated, close) {
  const current = item.rating ? item.rating.label : null;
  const reopen = () => { resetDraft(item, d); d.open = true; repaint(); };
  const tap = async (value) => {
    if (d.busy) return;
    if (current === value) {
      // The lit verdict: reopen its reasons as saved, or fold them away keeping picks.
      if (d.open) close(true); else reopen();
      return;
    }
    d.busy = true;
    repaint();
    try {
      await saveRating(item, verdictBody(value));
      switchDraft(d, set);
      d.open = true;
      if (onRated) onRated(value);
    } catch (err) {
      toast(err.message);
    } finally {
      d.busy = false;
      repaint();
    }
  };
  const row = h("div.f-rate", { role: "group", "aria-label": "Rate this finding" },
    verdicts.map((v) => {
      const on = current === v.id;
      return h("button.f-rate-btn" + (on ? ".on" : ""), {
        type: "button", "aria-pressed": on ? "true" : "false", "aria-expanded": on ? String(d.open) : null,
        disabled: d.busy, onclick: () => tap(v.id),
      }, v.words);
    }));
  const verdict = verdicts.find((v) => v.id === current);
  if (!verdict) return [row];
  if (!d.open) {
    const said = saidLine(item, set);
    return [row, said ? h("div.f-said", h("p.f-said-t", said),
      h("button.f-edit", { type: "button", onclick: reopen }, "Edit ›")) : null];
  }
  return [row, reasonsPanel(item, set, d, verdict, repaint, close), set.saved ? h("p.f-saved", set.saved) : null];
}

// R5: the verdict's question and reasons, the writing reasons, a note, Skip and Done.
// A chip toggles in place, so the note keeps its focus and its text.
function reasonsPanel(item, set, d, verdict, repaint, close) {
  const chip = (r) => {
    const el = h("button.f-chip", { type: "button", "aria-pressed": d.picks.has(r.id) ? "true" : "false" }, r.words);
    el.addEventListener("click", () => {
      if (d.picks.has(r.id)) d.picks.delete(r.id); else d.picks.add(r.id);
      el.setAttribute("aria-pressed", d.picks.has(r.id) ? "true" : "false");
    });
    return el;
  };
  const noteSet = set.note || {};
  const note = h("textarea.f-note", { rows: 3, maxlength: noteSet.max || 1000,
    placeholder: noteSet.placeholder || "", "aria-label": noteSet.placeholder || "note" });
  note.value = d.note;
  note.addEventListener("input", () => { d.note = note.value; });
  // Done posts the reasons as a list even when none is picked: "looked, chose none".
  const done = h("button.f-done", { type: "button", disabled: d.busy, onclick: async () => {
    if (d.busy) return;
    d.busy = true;
    done.disabled = true;
    try {
      const note = d.note.trim();
      await saveRating(item, { label: item.rating.label, reasons: Array.from(d.picks), note: note || null });
      resetDraft(item, d);
      d.open = false;
    } catch (err) {
      toast(err.message);
    } finally {
      d.busy = false;
      repaint();
    }
  } }, "Done");
  const writing = set.writing || {};
  return h("div.f-panel",
    h("p.f-ask", verdict.ask),
    h("div.f-chips", (verdict.reasons || []).map(chip)),
    (writing.reasons || []).length ? [h("p.f-panel-label", writing.words), h("div.f-chips", writing.reasons.map(chip))] : null,
    note,
    h("div.f-panel-foot",
      h("button.f-skip", { type: "button", onclick: () => close(false) }, "Skip reasons"),
      done));
}

// A finding's source as a short link to the page it names, opened in a new tab. A finding
// never links to its run's raw stream (N8 §1): what it rests on is drawn in the finding
// itself, and the stream stays at the foot of the run page.
function sourceLink(src) {
  if (src && src.url) return h("a.f-src", { href: src.url, target: "_blank", rel: "noopener noreferrer" }, src.text + " ›");
  return null;
}

// A finding row (R1, R3): meta, the headline and why, each clamped to two lines, and a
// chevron; tapping the text opens the sheet with all of it (N7 §6). Then the evidence
// strip (E4), then the verdicts. `opts.source` draws the source link under the row as
// well as in the sheet (R3 draws it there; R1 leaves it to the sheet), except where an
// evidence strip already stands in its place (N8 §1); `opts.onRated(value)` runs after a
// verdict is stored.
function findingCard(item, ratings, opts) {
  const o = opts || {};
  const set = ratings && ratings.finding;
  const card = h("div.f-item");
  const paint = () => { card.replaceChildren(); appendKids(card, [
    h("button.f-open", { type: "button", onclick: () => findingSheet(item, ratings, o, paint) },
      h("span.f-open-b",
        item.meta ? h("span.f-meta", item.meta) : null,
        h("span.f-headline", item.headline),
        item.why ? h("span.f-why", item.why) : null),
      h("span.f-chev", { "aria-hidden": "true" }, "›")),
    evidenceStrip(item.evidence, () => findingSheet(item, ratings, Object.assign({}, o, { at: "evidence" }), paint)),
    ratingBlock(item, set, o.onRated),
    o.source && !item.evidence ? sourceLink(item.source) : null]); };
  paint();
  return card;
}

// E4: what the finding rests on, in one strip under the why. One button, named
// "<summary>, open evidence", that opens the sheet scrolled to the evidence. A series
// draws its sparkline where the others draw their lead. Without a lead (evidence the
// source cannot match to the finding) the summary stands alone behind a faint rule, which
// claims no side (designer, 2026-11-28). No evidence, no strip.
function evidenceStrip(ev, open) {
  if (!ev || !ev.summary) return null;
  const sum = h("span.f-ev-sum", ev.summary + " ›");
  const series = seriesOf(ev);
  const lead = ev.lead && ev.lead.text ? ev.lead : null;
  const body = series
    ? h("span.f-ev-strip-b.spark", sparkline(series.points), sum)
    : h("span.f-ev-strip-b.ruled." + ruleClass(lead ? lead.tone : "faint"),
      lead ? h("span.f-ev-lead", ev.kind === "quotes" ? quoted(lead.text) : lead.text) : null, sum);
  return h("button.f-ev-strip", { type: "button", "aria-label": ev.summary + ", open evidence", onclick: open }, body);
}

// A quote in curly marks, which are what say "word for word from its page": the source
// sends the bare words. Text that already opens with a quote mark is left as it is
// (designer, 2026-11-28). Only a quotes block's items and lead are quotes; a pull's title,
// a version or a value is not.
function quoted(text) {
  const s = String(text);
  return s && "\"“”‘’'«".indexOf(s[0]) >= 0 ? s : "“" + s + "”";
}

// The series an evidence block draws, or null when it has no points to draw.
function seriesOf(ev) {
  const s = ev && ev.series;
  return s && Array.isArray(s.points) && s.points.length ? s : null;
}

// The class for a rule in a source-sent tone. An unknown tone draws the faint rule, so a
// newer source still gets a rule and never a meaning this page does not know.
function ruleClass(tone) {
  return "f-rule-" + (TONES.indexOf(tone) >= 0 ? tone : "faint");
}

// The row's word-sized chart: one 6 px bar per point, 3 px apart, the tallest 24 px, on
// a zero baseline. A non-zero value never rounds away to nothing.
function sparkline(points) {
  const vals = points.map((p) => Math.max(0, Number(p && p.value) || 0));
  const max = Math.max(...vals) || 1;
  return h("span.f-spark", { "aria-hidden": "true" },
    vals.map((v) => h("span.f-spark-bar", { style: { height: (v ? Math.max(1, Math.round((v / max) * 24)) : 0) + "px" } })));
}

// E1–E3: the evidence section of the sheet. The heading, then a series (E2) or what the
// job checked against (E3), then the groups — or, for evidence the source cannot tell
// apart, its line in their place and every item behind a disclosure — then the note and
// what would settle it. Every word is the source's except "What would settle it", which
// frames the source's sentence the way "Why it matters" frames the why.
function evidenceSection(ev) {
  if (!ev) return null;
  const un = ev.unresolved && ev.unresolved.line ? ev.unresolved : null;
  const unBox = h("div.f-ev-un");
  let allOpen = false;
  const paintUn = () => {
    const all = un.all || {};
    unBox.replaceChildren();
    appendKids(unBox, [
      h("p.f-ev-unline", un.line),
      all.label ? h("button.f-disc", { type: "button", "aria-expanded": String(allOpen),
        onclick: () => { allOpen = !allOpen; paintUn(); } },
        h("span.f-disc-b", h("span.f-disc-t", all.label)),
        h("span.f-chev", { "aria-hidden": "true" }, "›")) : null,
      allOpen ? h("div.f-disc-x", evidenceGroups(ev.kind, all.groups, "faint")) : null]);
  };
  if (un) paintUn();
  const series = seriesOf(ev);
  return h("div.f-ev",
    ev.label ? h("p.s-label.f-sheet-l", ev.label) : null,
    series ? seriesChart(series) : null,
    ev.against ? h("p.f-ev-against.ruled.f-rule-faint", ev.against) : null,
    un ? unBox : evidenceGroups(ev.kind, ev.groups),
    ev.note ? h("p.f-ev-note", ev.note) : null,
    ev.settle ? [h("p.s-label.f-sheet-l", "What would settle it"), h("p.f-ev-settle", ev.settle)] : null);
}

// The groups, each drawn by its style: pills (E3's versions), quotes (E1), or a list of
// titled references (E3's pulls). A group's label carries its meaning in words; on quotes
// the tone colours that word and the rule beside each quote repeats it. Label weight
// follows the shape, as the comps draw it: a quote group's label is the tone-coloured
// 13/600 line, a reference list's is the mono caps section label, a pill group's is the
// 12 px muted caption over its pills (frontend, 2026-11-28).
// `tone` overrides every group's: the quotes behind an unresolved fold were judged for or
// against their own research question, not this finding, so they draw in faint whatever
// tone arrives, and no colour there claims support the finding cannot show (designer
// review of f70e7b0, 2026-11-28).
function evidenceGroups(kind, groups, tone) {
  return (Array.isArray(groups) ? groups : []).filter((g) => g && typeof g === "object").map((g) => {
    const items = (Array.isArray(g.items) ? g.items : []).filter((it) => it && it.text);
    if (g.style === "pills") {
      const words = (it) => (kind === "quotes" ? quoted(it.text) : it.text);
      return h("div.f-ev-g", g.label ? h("p.f-ev-pl", g.label) : null,
        h("div.f-ev-pills", items.map((it) => it.url
          ? h("a.f-ev-pill.mono", { href: it.url, target: "_blank", rel: "noopener noreferrer" }, words(it))
          : h("span.f-ev-pill.mono", words(it)))));
    }
    if (kind === "quotes") {
      const t = tone || g.tone;
      return h("div.f-ev-g", g.label ? h("p.f-ev-gl." + toneClass(t), g.label) : null,
        quoteRuns(items).map((run) => quoteRun(run, t)));
    }
    return h("div.f-ev-g", g.label ? h("p.s-label.f-ev-sl", g.label) : null, items.map(refItem));
  });
}

// Consecutive quotes from one page share one source line and one link to it.
function quoteRuns(items) {
  const runs = [];
  for (const it of items) {
    const last = runs[runs.length - 1];
    if (last && it.url && last[0].url === it.url) last.push(it);
    else runs.push([it]);
  }
  return runs;
}

// One page's quotes, word for word, each its own paragraph, over the page's source line,
// behind the group's rule: a link to the page, named by that source line.
function quoteRun(run, tone) {
  const first = run[0];
  const line = (first.source || "") + (run.length > 1 ? " · " + run.length + " quotes from this page" : "");
  const kids = [
    h("span.f-ev-q-b.ruled." + ruleClass(tone),
      run.map((it) => h("span.f-ev-qt", quoted(it.text))),
      line ? h("span.f-ev-src", line) : null),
    first.url ? h("span.f-chev", { "aria-hidden": "true" }, "›") : null];
  return first.url
    ? h("a.f-ev-q", { href: first.url, target: "_blank", rel: "noopener noreferrer", "aria-label": line || null }, kids)
    : h("div.f-ev-q", kids);
}

// A reference: its title, then its source line ("pull #359 · merged Oct 17").
function refItem(it) {
  const kids = [h("span.f-ev-ref-b", h("span.f-ev-ref-t", it.text), it.source ? h("span.f-ev-src", it.source) : null),
    it.url ? h("span.f-chev", { "aria-hidden": "true" }, "›") : null];
  return it.url ? h("a.f-ev-ref", { href: it.url, target: "_blank", rel: "noopener noreferrer" }, kids) : h("div.f-ev-ref", kids);
}

// A value as text: the number and the unit as the source sent them ("15.4" + "%"), at
// the series' own precision, so a zero among tenths reads "0.0%" as the source's summary
// writes it and not "0%" (frontend, 2026-11-28, measured on the live roles-review series).
function seriesValue(p, unit, places) {
  return Number(p.value).toFixed(places || 0) + (unit || "");
}

// The most decimal places any value in a series was sent with, at most three.
function seriesPlaces(pts) {
  return Math.min(3, Math.max(0, ...pts.map((p) => (String(p.value).split(".")[1] || "").length)));
}

// E2: one accent bar per point on a zero baseline, 4 px rounded tops, direct labels on
// the first and last bar only, the first, middle and last label under the axis, then the
// foot. A tap on a bar labels it and prints its label and value under the axis; a second
// tap clears it. To a screen reader the chart is one image named by its first and last
// value and the foot; the job's own numbers are text under the fold below.
function seriesChart(series) {
  const pts = series.points;
  const n = pts.length;
  const unit = series.unit || "";
  const places = seriesPlaces(pts);
  const vals = pts.map((p) => Math.max(0, Number(p.value) || 0));
  const max = Math.max(...vals) || 1;
  let picked = -1;
  const read = h("p.f-ev-read", { "aria-live": "polite" });
  const bars = h("div.f-ev-bars");
  const paint = () => {
    bars.replaceChildren();
    appendKids(bars, pts.map((p, i) => h("div.f-ev-col" + (i === picked ? ".on" : ""), { onclick: () => pick(i) },
      i === 0 || i === n - 1 || i === picked ? h("span.f-ev-bl.mono", seriesValue(p, unit, places)) : null,
      h("span.f-ev-bar", { style: { height: (vals[i] ? Math.max(1, (vals[i] / max) * 100) : 0) + "%" } }))));
    read.textContent = picked >= 0 ? pts[picked].label + " · " + seriesValue(pts[picked], unit, places) : "";
  };
  const pick = (i) => { picked = picked === i ? -1 : i; paint(); };
  paint();
  const ticks = n > 2 ? [0, Math.floor(n / 2), n - 1] : n === 2 ? [0, 1] : [0];
  const axis = h("div.f-ev-axis.mono", { "aria-hidden": "true" }, ticks.map((i) =>
    h("span.f-ev-tick" + (i === 0 ? ".first" : i === n - 1 ? ".last" : ""),
      { style: { left: ((i + 0.5) / n) * 100 + "%" } }, pts[i].label)));
  const first = pts[0], last = pts[n - 1];
  const name = first.label + ": " + seriesValue(first, unit, places)
    + (n > 1 ? ". " + last.label + ": " + seriesValue(last, unit, places) : "") + "." + (series.foot ? " " + series.foot : "");
  // "Tap a bar for its month." is this page's own instruction for its own gesture, so it
  // is the page's words and not the source's; it rides after the foot as the comp draws it.
  return h("div.f-ev-series",
    series.caption ? h("p.f-ev-cap", series.caption) : null,
    h("div.f-ev-chart", { role: "img", "aria-label": name }, bars, axis),
    read,
    h("p.f-ev-note", series.foot ? series.foot + " " : "", "Tap a bar for its month."));
}

// R2: the finding whole. Why it matters in full; the evidence (E1–E3); the original text
// behind a fold its job labels (`code.label`, N8 §7) when there is a plain block (without
// one, `why` already is the original text and the source sends no `code`); the source
// link; and the same verdicts and reasons panel as the row. `opts.at` of "evidence" opens
// it scrolled to the evidence, as a disputed summary also opens. `onClose` repaints the
// row it came from.
function findingSheet(item, ratings, opts, onClose) {
  const o = opts || {};
  const set = ratings && ratings.finding;
  const before = document.activeElement;
  // A summary qe's checker disputes opens on what it is checked against: the code terms
  // unfolded, and the evidence in view.
  let codeOpen = !!(item.doubt && item.code);
  const onKey = (e) => { if (e.key === "Escape") close(); };
  const close = () => {
    root.remove();
    document.body.classList.remove("f-sheet-open");
    document.removeEventListener("keydown", onKey);
    if (onClose) onClose();
    if (before && before.isConnected && before.focus) before.focus();
  };
  const closeBtn = h("button.f-close", { type: "button", onclick: close }, "Close");
  const code = item.code;
  // The fold's label is its job's own (N8 §7). The fallback is the label every finding
  // carried before the source sent one, and goes once every source sends `code.label`.
  const codeLabel = (code && code.label) || "What it found, in code terms";
  const codeBox = h("div.f-code");
  const paintCode = () => {
    codeBox.replaceChildren();
    if (!code) return;
    appendKids(codeBox, [
      h("button.f-disc", { type: "button", "aria-expanded": String(codeOpen),
        onclick: () => { codeOpen = !codeOpen; paintCode(); } },
        h("span.f-disc-b", h("span.f-disc-t", codeLabel),
          code.line ? h("span.f-disc-s.mono", code.line) : null),
        h("span.f-chev", { "aria-hidden": "true" }, "›")),
      codeOpen ? h("div.f-disc-x",
        code.title ? h("p.f-code-t", code.title) : null,
        h("p.f-code-o", code.observation)) : null]);
  };
  paintCode();
  const ev = evidenceSection(item.evidence);
  const src = sourceLink(item.source);
  const body = h("div.f-sheet-b",
    h("div.f-sheet-top", h("span.f-meta", item.meta || ""), closeBtn),
    h("h2.f-sheet-h" + (longPlainless(item) ? ".long" : ""), item.headline),
    item.why ? [h("p.s-label.f-sheet-l", "Why it matters"), h("p.f-sheet-why", item.why)] : null,
    item.doubt && item.doubt.line ? h("p.f-doubt", item.doubt.line) : null,
    ev ? [h("div.f-sheet-hr"), ev] : null,
    code || src ? h("div.f-sheet-hr") : null,
    codeBox,
    src,
    h("div.f-sheet-hr"),
    h("p.s-label.f-sheet-l", "Is it worth reporting?"),
    ratingBlock(item, set, o.onRated));
  const grab = h("div.f-grab", { "aria-hidden": "true" });
  const sheet = h("section.f-sheet", { role: "dialog", "aria-modal": "true", "aria-label": item.headline }, grab, body);
  const root = h("div.f-sheet-root", h("div.f-scrim", { onclick: close }), sheet);
  sheetSwipe(sheet, { grab: () => grab, onClose: close });
  document.body.appendChild(root);
  document.body.classList.add("f-sheet-open");
  document.addEventListener("keydown", onKey);
  closeBtn.focus({ preventScroll: true });
  if (ev) openAt(body, ev, o.at === "evidence" ? "top" : item.doubt ? "view" : null);
  return root;
}

// Where the sheet opens. "top": the evidence at the top of the sheet, for the strip that
// asked for it. "view": a disputed summary, which opens with the evidence in view but not
// at the top, since scrolling the evidence up would scroll the dispute line off: the
// sheet moves only as far as it takes to show the section's first 160 px (frontend,
// 2026-11-28 — the brief says "in view", and the line saying what is disputed has to stay
// readable beside it).
function openAt(body, ev, how) {
  if (!how) return;
  const top = ev.getBoundingClientRect().top - body.getBoundingClientRect().top;
  if (how === "top") body.scrollTop += top - 12;
  else body.scrollTop += Math.max(0, top + 160 - body.clientHeight);
}

// A finding with no plain block whose headline is a long observation rather than a
// title: the sheet sets it as body text, not as a six-line heading (designer, 2026-11-28).
// `code` is sent exactly when a plain block exists.
function longPlainless(item) {
  return !item.code && String(item.headline || "").length > 140;
}

// A finding as findingCard draws it. A source on the older shape sends a title and an
// observation and no headline; its words are drawn rather than dropped (operator
// ruling, 2026-11-28: content is never left out): the title, else the observation, as
// the headline, and the observation under a title as the why.
function findingShape(x) {
  if (x.headline) return x;
  const title = x.title ? String(x.title) : "";
  const obs = x.observation ? String(x.observation) : "";
  return Object.assign({}, x, { headline: title || obs, why: title && obs ? obs : null });
}
