// The read view's work line: a run of tool calls folded to one line that counts them.
//
// The design is the designer's (mockup "Console activity — the work line"). A run is
// the calls between two things the reader reads: prose, an operator turn, a question.
// The server decides which run each call belongs to and composes what the line says
// (`runs` on /api/read); this file only lays it out. A run of one call stays the row
// it always was, since a line would be no shorter. Tapping the line opens the run's
// calls in place; tapping a call opens its details, a sheet on a phone and the docked
// panel on a desktop.

// ---- pure helpers ----

// Elapsed time as the line prints it: "41s", "1m 52s", "2h 5m".
function fmtSpan(sec) {
  const s = Math.max(0, Math.floor(sec));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${s % 60}s`;
  return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
}

// A call's own time, or "" under a second (the mockup shows none there).
function callSpan(it, now) {
  if (it.start == null) return "";
  const end = it.end != null ? it.end : now;
  return end - it.start < 1 ? "" : fmtSpan(end - it.start);
}

// The line's words as runs of text with the class each is drawn in. Numbers are ink and
// words muted; a failure is a word in the danger text colour, never only a dot. Closed,
// the line names the first kinds and counts the rest as "N more"; open, it names every
// kind, in the same order, and has no "more".
function lineWords(line, open) {
  const out = [];
  const sep = () => { if (out.length) out.push({ text: " · ", cls: "wl-sep" }); };
  const all = !!(open && line.all_parts);
  if (line.live) out.push({ text: "working", cls: "wl-working" });
  for (const [n, word] of (all ? line.all_parts : line.parts) || []) {
    sep();
    out.push({ text: String(n), cls: "wl-n" }, { text: ` ${word}`, cls: "wl-w" });
  }
  if (line.more && !all) {
    sep();
    out.push({ text: String(line.more), cls: "wl-n" }, { text: " more", cls: "wl-w" });
  }
  if (line.failed) { sep(); out.push({ text: `${line.failed} failed`, cls: "wl-failed" }); }
  // Calls auto mode refused or did not review never ran: counted apart, under neither
  // their kind nor failed, and each stands as a notice under the line (frame 14).
  if (line.blocked) { sep(); out.push({ text: `${line.blocked} blocked`, cls: "wl-blocked" }); }
  if (line.not_run) { sep(); out.push({ text: `${line.not_run} not run`, cls: "wl-w" }); }
  return out;
}

// The line's words as plain text, for the details sheet's "in a run of …": always the
// closed form, whichever the line is showing.
function lineText(line) {
  return lineWords({ ...line, live: false }).map((w) => w.text).join("");
}

// The status word a call's details print.
function callStatusWord(it) {
  return it.status === "error" ? "failed" : it.status === "done" ? "done" : "running";
}

// A call open longer than this says so on the live line's second row: a slow call and
// one held at a prompt look the same in the transcript, and the call's own time is
// true either way.
const OPEN_HINT_S = 8;

// ---- the line ----

function workLineFor(idx, st, rid) {
  if (!st.runNodes) st.runNodes = new Map();
  let wl = st.runNodes.get(rid);
  if (wl) return wl;
  const el = document.createElement("div");
  el.className = "wl single";
  el.innerHTML =
    `<button type="button" class="wl-head"><span class="wl-chev" aria-hidden="true">›</span>` +
    `<span class="wl-words"></span><span class="wl-time"></span><span class="rd-dot"></span></button>` +
    `<div class="wl-now" hidden><span class="rd-text"><span class="rd-name"></span> ` +
    `<span class="rd-phrase"></span></span><span class="wl-open"></span></div>` +
    `<div class="wl-list"></div>`;
  const head = el.querySelector(".wl-head");
  head.addEventListener("click", () => {
    if (el.classList.contains("bare")) return;
    if (!st.openRuns) st.openRuns = new Set();
    if (st.openRuns.has(rid)) st.openRuns.delete(rid); else st.openRuns.add(rid);
    el.classList.toggle("open", st.openRuns.has(rid));
    head.setAttribute("aria-expanded", String(st.openRuns.has(rid)));
    // The words follow the state at once: a poll repaints a line only when the
    // server's line has changed, which a tap does not do.
    const line = st.runs && st.runs.get(rid);
    if (line) renderWorkWords(el, line, st.openRuns.has(rid));
  });
  wl = { el, list: el.querySelector(".wl-list"), rid };
  st.runNodes.set(rid, wl);
  return wl;
}

// The line's words into its head, closed or open. They wrap between counts and never
// inside one: each count ("3 reads", "1 failed") is a no-wrap group, and the
// separator's leading space is non-breaking so a wrapped line never starts with "·".
// An open line names every kind and may run to several lines on a phone.
function renderWorkWords(el, line, open) {
  const words = el.querySelector(".wl-words");
  words.textContent = "";
  let group = null;
  for (const w of lineWords(line, open)) {
    const span = document.createElement("span");
    span.className = w.cls;
    if (w.cls === "wl-sep") {
      span.textContent = w.text.replace(/^ /, " ");
      words.appendChild(span);
      group = null;
      continue;
    }
    span.textContent = w.text;
    if (!group) {
      group = document.createElement("span");
      group.className = "wl-part";
      words.appendChild(group);
    }
    group.appendChild(span);
  }
}

function renderWorkLine(st, wl) {
  const line = st.runs && st.runs.get(wl.rid);
  if (!line) return;
  // One call is today's row; the line appears from the second, or from the first
  // while the run is live, so the line that held the place after a prompt fills in
  // rather than giving way to a row. With no call yet it is bare: no chevron, no count.
  wl.el.classList.toggle("single", line.calls < 2 && !line.live);
  wl.el.classList.toggle("bare", line.calls === 0);
  wl.el.classList.toggle("live", !!line.live);
  const expanded = !!(st.openRuns && st.openRuns.has(wl.rid));
  wl.el.classList.toggle("open", expanded);
  renderWorkWords(wl.el, line, expanded);
  const time = wl.el.querySelector(".wl-time");
  time.dataset.start = line.start != null ? String(line.start) : "";
  time.dataset.end = !line.live && line.end != null ? String(line.end) : "";
  wl.el.querySelector(".wl-head .rd-dot").className = "rd-dot " + (line.live ? "pending" : "done");
  // The call open now, named under a live line.
  const now = wl.el.querySelector(".wl-now");
  const open = line.live && line.open != null ? st.items.get(line.open) : null;
  now.hidden = !open;
  if (open) {
    setCallWords(now, open);
    now.querySelector(".wl-open").dataset.start = open.start != null ? String(open.start) : "";
  }
  tickWorkTimes(wl.el);
}

// The clocks: a live line's elapsed, a call's own time, and "open 1m 12s".
function tickWorkTimes(root) {
  const now = Date.now() / 1000;
  for (const t of root.querySelectorAll(".wl-time")) {
    const start = parseFloat(t.dataset.start);
    const end = t.dataset.end ? parseFloat(t.dataset.end) : now;
    t.textContent = Number.isFinite(start) ? fmtSpan(end - start) : "";
  }
  for (const t of root.querySelectorAll(".wl-open")) {
    const start = parseFloat(t.dataset.start);
    const open = Number.isFinite(start) ? now - start : 0;
    t.textContent = open >= OPEN_HINT_S ? `open ${fmtSpan(open)}` : "";
  }
  for (const t of root.querySelectorAll(".rd-time[data-live]")) {
    const start = parseFloat(t.dataset.start);
    t.textContent = Number.isFinite(start) && now - start >= 1 ? fmtSpan(now - start) : "";
  }
  for (const t of root.querySelectorAll(".rd-qtime")) {
    const since = parseFloat(t.dataset.since);
    t.textContent = Number.isFinite(since) ? `queued · ${fmtSpan(now - since)}` : "queued";
  }
}
setInterval(() => { if (typeof els !== "undefined" && !els.read.hidden) tickWorkTimes(els.read); }, 1000);

// A call row's time, right-aligned inside a line: its own span, "failed · 14s" on an
// error, and a ticking time while it runs.
function renderCallTime(node, it) {
  let t = node.querySelector(":scope > .rd-head > .rd-time");
  if (!t) {
    t = document.createElement("span");
    t.className = "rd-time";
    node.querySelector(".rd-head").insertBefore(t, node.querySelector(".rd-head .rd-dot"));
  }
  const failed = it.status === "error";
  t.classList.toggle("failed", failed);
  if (it.status === "pending") {
    t.dataset.live = "1";
    t.dataset.start = it.start != null ? String(it.start) : "";
    t.textContent = "";
  } else {
    delete t.dataset.live;
    const span = callSpan(it, Date.now() / 1000);
    t.textContent = failed ? (span ? `failed · ${span}` : "failed") : span;
  }
}

// ---- the call's details ----

let callsOpen = null;   // { idx, rid, ids, at }

function inWorkLine(el) {
  const wl = el.closest(".wl");
  return !!(wl && !wl.classList.contains("single"));
}

function callIdsOf(st, rid) {
  // The run's calls in order; thinking is listed in the line but not stepped through.
  return st.order.filter((id) => {
    const it = st.items.get(id);
    return it && it.run === rid && it.kind === "tool";
  });
}

function openCallDetails(idx, id) {
  const st = readStateFor(idx);
  const it = st.items.get(id);
  if (!it || !it.run) return;
  const ids = callIdsOf(st, it.run);
  const first = !callsOpen;
  callsOpen = { idx, rid: it.run, ids, at: Math.max(0, ids.indexOf(id)) };
  const sheet = callsSheet();
  sheet.hidden = false;
  document.body.classList.add("calls-open");
  if (first) pushOverlay("calls", hideCallDetails);
  showCall();
}

function hideCallDetails() {
  const sheet = document.getElementById("calls");
  if (sheet) sheet.hidden = true;
  document.body.classList.remove("calls-open");
  for (const r of document.querySelectorAll(".rd.picked")) r.classList.remove("picked");
  callsOpen = null;
}

function stepCall(d) {
  if (!callsOpen) return;
  const at = callsOpen.at + d;
  if (at < 0 || at >= callsOpen.ids.length) return;
  callsOpen.at = at;
  showCall();
}

async function showCall() {
  const { idx, rid, ids, at } = callsOpen;
  const st = readStateFor(idx);
  const id = ids[at];
  const it = st.items.get(id);
  const line = st.runs && st.runs.get(rid);
  const sheet = callsSheet();
  for (const r of document.querySelectorAll(".rd.picked")) r.classList.remove("picked");
  const row = st.nodes.get(id);
  if (row) row.classList.add("picked");
  sheet.querySelector(".cd-name").textContent = `${it.label || it.name}:`;
  sheet.querySelector(".cd-phrase").textContent = it.phrase || "";
  const status = sheet.querySelector(".cd-status");
  status.textContent = callStatusWord(it);
  status.className = "cd-status" + (it.status === "error" ? " failed" : it.status === "pending" ? " running" : "");
  const span = callSpan(it, Date.now() / 1000);
  sheet.querySelector(".cd-facts").textContent =
    [span, it.turn ? `turn ${it.turn}` : ""].filter(Boolean).map((s) => ` · ${s}`).join("");
  sheet.querySelector(".cd-run").textContent = line ? `in a run of ${lineText(line)}` : "";
  sheet.querySelector(".cd-pos").textContent = `${at + 1} of ${ids.length}`;
  sheet.querySelector(".cd-hint").hidden = ids.length < 2;
  const input = sheet.querySelector(".cd-input");
  const output = sheet.querySelector(".cd-output");
  input.textContent = "…";
  output.textContent = "…";
  sheet.querySelector(".cd-input-label").textContent = "input";
  try {
    const r = await req(`api/read/body?index=${idx}&item=${id}`, { cache: "no-store" });
    const d = await r.json();
    if (!callsOpen || callsOpen.ids[callsOpen.at] !== id) return;   // stepped on meanwhile
    sheet.querySelector(".cd-input-label").textContent = d.input_label || "input";
    input.textContent = d.input || "(none)";
    output.textContent = d.body || (it.status === "pending" ? "(still running)" : "(no output)");
  } catch (e) {
    input.textContent = "(could not load)";
    output.textContent = "(could not load)";
  }
}

// Built once, on first use. A phone gets a full-screen sheet with close at the bottom
// left like the media viewer; a desktop gets the 400 px panel the media list docks in.
function callsSheet() {
  let sheet = document.getElementById("calls");
  if (sheet) return sheet;
  sheet = document.createElement("div");
  sheet.id = "calls";
  sheet.className = "calls";
  sheet.hidden = true;
  sheet.setAttribute("role", "dialog");
  sheet.setAttribute("aria-label", "Call details");
  sheet.innerHTML =
    `<div class="cd-top"><div class="cd-titles"><div class="cd-title"><span class="cd-name"></span> ` +
    `<span class="cd-phrase"></span></div><div class="cd-meta"><span class="cd-status"></span>` +
    `<span class="cd-facts"></span></div><div class="cd-run"></div></div>` +
    `<button type="button" class="cd-x" aria-label="Close the call">✕</button></div>` +
    `<div class="cd-body"><div class="cd-label cd-input-label">input</div><pre class="cd-pre cd-input"></pre>` +
    `<div class="cd-label">output</div><pre class="cd-pre cd-output"></pre></div>` +
    `<div class="cd-hint">swipe for the next call</div>` +
    `<div class="cd-bar"><button type="button" class="cd-close">close</button>` +
    `<span class="cd-pos"></span><span class="cd-keys">↑ ↓ to step · esc</span></div>`;
  document.body.appendChild(sheet);
  sheet.querySelector(".cd-close").addEventListener("click", () => closeOverlay("calls"));
  sheet.querySelector(".cd-x").addEventListener("click", () => closeOverlay("calls"));
  // Swipe sideways to step through the run's calls.
  let x0 = null, y0 = null;
  sheet.addEventListener("pointerdown", (e) => { x0 = e.clientX; y0 = e.clientY; });
  sheet.addEventListener("pointerup", (e) => {
    if (x0 === null) return;
    const dx = e.clientX - x0, dy = e.clientY - y0;
    x0 = null;
    if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.5) stepCall(dx < 0 ? 1 : -1);
  });
  return sheet;
}

// Esc closes and ↑ ↓ step. On `window` in the capture phase, ahead of the pane
// passthrough on `document`, so the keys are not also sent to the session.
window.addEventListener("keydown", (ev) => {
  if (!callsOpen) return;
  if (typeof typingInField === "function" && typingInField()) return;
  if (ev.key === "Escape") { ev.preventDefault(); ev.stopImmediatePropagation(); closeOverlay("calls"); }
  else if (ev.key === "ArrowDown") { ev.preventDefault(); ev.stopImmediatePropagation(); stepCall(1); }
  else if (ev.key === "ArrowUp") { ev.preventDefault(); ev.stopImmediatePropagation(); stepCall(-1); }
}, true);

// ---- after you send (mockup "Console activity — the work line", v5) ----
//
// The bottom of the feed, below every item: the live line holding the place after a
// prompt while nothing has come back (`waiting`, from the server), the operator's
// prompts Claude Code is holding (`queued`, from its queue records), and the prompts
// this device just sent that the transcript does not show yet (`echoes`, local).

// How long an echo with no match waits before it is taken down. A prompt shows up as
// a turn or as queued within a poll or two; one that never does (a slash command)
// is not left on screen.
const ECHO_TTL_S = 20;

function normText(s) { return String(s || "").replace(/\s+/g, " ").trim(); }

// Echoes the transcript now shows, as a turn or as queued, are dropped; so are stale
// ones that never matched. A failed send stays until the reader sends again; one left in
// the session's input stays until an Enter there submits it.
function settleEchoes(st, newTurns) {
  if (!st.echoes || !st.echoes.length) return;
  const now = Date.now() / 1000;
  const queued = (st.queued || []).map((q) => normText(q.text));
  const turns = newTurns.map((t) => normText(t));
  st.echoes = st.echoes.filter((e) => {
    if (e.failed && !e.kept) return true;
    const t = normText(e.text);
    const hit = turns.findIndex((u) => t && u.includes(t));
    if (hit >= 0) { turns.splice(hit, 1); return false; }
    if (queued.includes(t)) return false;
    return e.failed || now - e.at < ECHO_TTL_S;
  });
}

function renderTail(st) {
  let tail = st.tailEl;
  if (!tail) {
    tail = st.tailEl = document.createElement("div");
    tail.className = "rd-tail";
  }
  if (tail !== els.read.lastElementChild) els.read.appendChild(tail);
  const sig = JSON.stringify([st.waiting, st.queued, (st.echoes || []).map((e) => [e.text, e.failed])]);
  if (tail.dataset.sig === sig) return;
  tail.dataset.sig = sig;
  tail.textContent = "";
  if (st.waiting) {
    const wl = document.createElement("div");
    wl.className = "wl live bare";
    wl.innerHTML =
      `<div class="wl-head"><span class="wl-words"><span class="wl-part">` +
      `<span class="wl-working">working</span></span></span>` +
      `<span class="wl-time"></span><span class="rd-dot pending"></span></div>`;
    wl.querySelector(".wl-time").dataset.start =
      st.waiting.start != null ? String(st.waiting.start) : String(Date.now() / 1000);
    tail.appendChild(wl);
  }
  for (const q of st.queued || []) {
    const el = document.createElement("div");
    el.className = "rd rd-user rd-queued";
    const body = document.createElement("div");
    body.className = "rd-qbody";
    body.innerHTML = renderMarkdown(q.text);
    const time = document.createElement("span");
    time.className = "rd-qtime";
    if (q.since != null) time.dataset.since = String(q.since);
    el.append(body, time);
    tail.appendChild(el);
  }
  for (const e of st.echoes || []) {
    const el = document.createElement("div");
    el.className = "rd rd-user rd-local" + (e.failed ? " failed" : "");
    el.innerHTML = renderMarkdown(e.text);
    if (e.failed) {
      const note = document.createElement("div");
      note.className = "rd-notsent";
      note.textContent = e.kept ? "not submitted: still in the session's input" : "not sent";
      el.appendChild(note);
    }
    tail.appendChild(el);
  }
  tickWorkTimes(tail);
}

// ---- Background (designer, "Console activity — the work line", frames 13–13c) ----
//
// What the session still has running: agents, shells and monitors launched and not
// yet ended. The server reduces the transcript to the list (`background` on /api/read)
// and composes the folded strip's counts (`background_words`); this draws them. The
// strip shows only in the read view and only while the list has something in it.

// How long ago, as a monitor row's second line says it: "40s", "3m", "2h".
function fmtSince(sec) {
  const s = Math.max(0, Math.floor(sec));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  return `${Math.floor(s / 3600)}h`;
}

// A row's second line, or null for none: an agent's name (mono) and what its own
// transcript says it is doing, or a monitor's last event. A shell has none, and so does
// an agent the server could say nothing about, whatever its name (designer, drift
// review: "Not known: no second line").
function bgSecond(row, now) {
  if (row.kind === "monitor") {
    return { name: "", text: row.last_event != null
      ? `last event ${fmtSince(now - row.last_event)} ago` : "no events yet" };
  }
  if (row.kind === "agent" && row.sub) return { name: row.name || "", text: row.sub };
  return null;
}

let bgOpen = false;

function setBgOpen(open) {
  bgOpen = open;
  document.getElementById("bg-panel").classList.toggle("open", open);
  document.getElementById("bg-sheet").hidden = !open;
  document.getElementById("bg-head").setAttribute("aria-expanded", open ? "true" : "false");
  // Folded it points up, the way the sheet opens; opened, down, the way it closes.
  document.getElementById("bg-chev").textContent = open ? "⌄" : "⌃";
}

function bgRow(idx, row, now) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "bg-row";
  const kind = document.createElement("span");
  kind.className = "bg-kind";
  kind.textContent = row.kind;
  const main = document.createElement("span");
  main.className = "bg-main";
  const text = document.createElement("span");
  text.className = "bg-text";
  text.textContent = row.text || "";
  main.appendChild(text);
  const second = bgSecond(row, now);
  if (second) {
    b.classList.add("two");
    const sub = document.createElement("span");
    sub.className = "bg-sub";
    if (second.name) {
      const name = document.createElement("span");
      name.className = "bg-name";
      name.textContent = second.name;
      sub.appendChild(name);
    }
    const said = document.createElement("span");
    said.textContent = second.text;
    if (row.kind === "monitor" && row.last_event != null) {
      said.className = "bg-ago";
      said.dataset.at = String(row.last_event);
    }
    sub.appendChild(said);
    main.appendChild(sub);
  }
  const time = document.createElement("span");
  time.className = "bg-time";
  if (row.started != null) time.dataset.start = String(row.started);
  b.append(kind, main, time);
  b.addEventListener("click", () => {
    setBgOpen(false);
    if (row.item != null) jumpToCall(idx, row.item);
  });
  return b;
}

function renderBackground(idx) {
  const strip = document.getElementById("bgstrip");
  if (!strip) return;
  const st = idx == null ? null : readState.get(idx);
  const rows = (st && !st.reason && st.background) || [];
  const show = readMode && idx === activeIdx && rows.length > 0;
  // Another window's strip starts folded.
  if (strip.dataset.idx !== String(idx)) { strip.dataset.idx = String(idx); setBgOpen(false); }
  strip.hidden = !show;
  if (!show) { if (bgOpen) setBgOpen(false); return; }
  const counts = document.getElementById("bg-counts");
  if (counts.textContent !== st.backgroundWords) counts.textContent = st.backgroundWords;
  const list = document.getElementById("bg-rows");
  const sig = JSON.stringify(rows);
  if (list.dataset.sig !== sig) {
    list.dataset.sig = sig;
    list.textContent = "";
    const now = Date.now() / 1000;
    for (const row of rows) list.appendChild(bgRow(idx, row, now));
  }
  tickBackground();
}

// The rows' clocks: elapsed since launch in the run line's format, and a monitor's
// "last event 3m ago".
function tickBackground() {
  const strip = document.getElementById("bgstrip");
  if (!strip || strip.hidden) return;
  const now = Date.now() / 1000;
  for (const t of strip.querySelectorAll(".bg-time[data-start]")) {
    t.textContent = fmtSpan(now - parseFloat(t.dataset.start));
  }
  for (const s of strip.querySelectorAll(".bg-ago[data-at]")) {
    s.textContent = `last event ${fmtSince(now - parseFloat(s.dataset.at))} ago`;
  }
}
setInterval(tickBackground, 1000);

// The feed scrolled to the call that launched a task, the way the media list's "jump to
// turn" lands on a turn: loading from that call on when it is older than what is held.
// A call folded into a closed work line is found by its line.
async function jumpToCall(idx, item) {
  const st = readStateFor(idx);
  if (!st.items.has(item)) {
    try {
      const r = await req(`api/read?index=${idx}&from=${item}`, { cache: "no-store" });
      const d = await r.json();
      for (const it of d.items || []) {
        if (!st.items.has(it.id)) st.order.push(it.id);
        st.items.set(it.id, it);
      }
      st.order.sort((a, b) => a - b);
      renderRead(idx);
    } catch (e) { /* nothing older is loaded; the scroll below finds nothing */ }
  }
  const node = st.nodes.get(item);
  if (!node) return;
  const it = st.items.get(item);
  const wl = it && it.run ? st.runNodes.get(it.run) : null;
  const target = node.offsetParent === null && wl ? wl.el : node;
  target.scrollIntoView({ block: "start" });
}

document.getElementById("bg-head").addEventListener("click", () => setBgOpen(!bgOpen));

// ---- The prompt cache (designer, "Console activity — the work line", frames 15–15c) ----
//
// One line above the session bar, under the background strip, once the turn is over:
// how long the session's cached context has left, and what a message costs once it has
// gone. The server serves `cache` on /api/read only while the session is idle or
// waiting on the operator; the words are worked out against this device's clock
// (`cacheLineWords`, app.js). Never the wait banner: that stays the only alarm.
function renderCacheLine(idx) {
  const line = document.getElementById("cacheline");
  if (!line) return;
  const st = idx == null ? null : readState.get(idx);
  const words = readMode && idx === activeIdx && st && !st.reason
    ? cacheLineWords(st.cache, Date.now() / 1000) : null;
  line.hidden = !words;
  if (!words) return;
  const sig = JSON.stringify(words);
  if (line.dataset.sig === sig) return;
  line.dataset.sig = sig;
  line.className = `cacheline t-${words.tone}`;
  document.getElementById("cl-head").textContent = words.head;
  document.getElementById("cl-clock").textContent = words.clock;
  const second = document.getElementById("cl-second");
  second.textContent = words.second;
  second.hidden = !words.second;
  document.getElementById("cl-fill").style.width = `${(words.frac * 100).toFixed(2)}%`;
}
// The minute tick: the words change once a minute, the bar a little every second.
setInterval(() => { if (typeof activeIdx !== "undefined") renderCacheLine(activeIdx); }, 1000);
