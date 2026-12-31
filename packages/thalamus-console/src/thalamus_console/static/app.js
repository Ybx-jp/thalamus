// Thalamus console — client. Polls /api/panes, renders the active session's
// screen, and drives every window by index — never changing the tmux active
// window, so a terminal attached to the same session stays where the operator
// left it.
"use strict";

// Every URL in this file is relative, so the app runs at the origin root or under
// whatever path a reverse proxy mounts it at. index.html canonicalizes a missing
// trailing slash before this file loads.

const POLL_MS = 1200;
const STALE_MS = 5000;

// `fetch` has no default timeout, and a phone gives it every chance to need one:
// a network handoff, a sleeping radio, a tailnet re-handshake. A request that
// stalls that way never settles — it neither resolves nor rejects — and the poll
// chain below is single-flight, so `pollInFlight` clears only in `poll()`'s
// `finally`. One stalled request therefore wedges the whole app until a reload:
// no transcript item ever lands again, and the view toggle stops repainting
// because every later `pollLoop()` returns at the latch. Both read as "the
// session paused". A request that cannot finish has to fail instead of hanging.
const REQ_TIMEOUT_MS = 10000;
// The latch is meant to be released by the timeout above. This is the backstop for
// the case that release never happens — belt and braces on the one failure that
// costs a reload.
const POLL_STUCK_MS = REQ_TIMEOUT_MS * 2;

// Same signature as `fetch`, so call sites read unchanged. AbortError surfaces as
// a rejection, which every caller already handles as "this poll failed". A read that
// gets no answer is also asked on a second connection (net.js).
function req(url, opts) { return netFetch(url, opts, REQ_TIMEOUT_MS); }

// How often coming back to the page asks for a newer shell, and how long after opening a
// reload onto one still reads as the opening.
const SHELL_CHECK_MS = 60000;
const JUST_OPENED_MS = 5000;

// Per-session channel hue. `main` is fixed — it is the anchor every roster has —
// and every other scope draws a stable colour from its own name, so adding an
// expert manifest colours its tab without anyone editing a table here.
const MAIN_HUE = "#9a8cff";                                        // violet
const PALETTE = ["#e0a45c", "#4db6a6", "#6db3f2", "#e07a9c",       // amber, teal, sky, rose
                 "#8fce6b", "#c79bf0"];                            // moss, orchid
function hashHue(name) {
  let h = 0;
  for (let i = 0; i < name.length; i++) h = (Math.imul(h, 31) + name.charCodeAt(i)) >>> 0;
  return PALETTE[h % PALETTE.length];
}
function hueFor(name, idx) {
  if (name === "main") return MAIN_HUE;
  return hashHue(name);
}
// In a room the colour comes from the ROOM, not the scope — so co-membership is
// what reads at a glance, which is the thing a room is. Two `homelab` tabs in
// different rooms are then different colours, and a room's `main` and `literature`
// are the same one. The room badge on the tab carries the name, because a palette
// of six cannot promise two rooms different colours.
function hueForRoom(room) { return hashHue("room:" + room); }
function hueOf(w) { return w.room ? hueForRoom(w.room) : hueFor(w.name, w.index); }

const els = {
  wsbar: document.getElementById("wsbar"),
  smark: document.getElementById("smark"),
  smarkName: document.getElementById("smark-name"),
  smarkWhere: document.getElementById("smark-where"),
  smarkPill: document.getElementById("smark-pill"),
  screen: document.getElementById("screen"),
  wrap: document.getElementById("screen-wrap"),
  msg: document.getElementById("msg"),
  hints: document.getElementById("hints"),
  send: document.getElementById("send"),
  sendNotes: document.getElementById("send-notes"),
  form: document.getElementById("composer"),
  conn: document.getElementById("conn"),
  connLabel: document.getElementById("conn-label"),
  admin: document.getElementById("admin"),
  adminServices: document.getElementById("admin-services"),
  adminPolicy: document.getElementById("admin-policy"),
  adminExtractor: document.getElementById("admin-extractor"),
  adminSweep: document.getElementById("admin-sweep"),
  adminLog: document.getElementById("admin-log"),
  recycleNote: document.getElementById("recycle-note"),
  spawn: document.getElementById("spawn"),
  spawnKindSec: document.getElementById("spawn-kind-sec"),
  spawnKinds: document.getElementById("spawn-kinds"),
  spawnKindNote: document.getElementById("spawn-kind-note"),
  spawnExpertSec: document.getElementById("spawn-expert-sec"),
  spawnRoomSec: document.getElementById("spawn-room-sec"),
  spawnScopes: document.getElementById("spawn-scopes"),
  spawnHarnesses: document.getElementById("spawn-harnesses"),
  spawnHarnessNote: document.getElementById("spawn-harness-note"),
  spawnRooms: document.getElementById("spawn-rooms"),
  spawnDirs: document.getElementById("spawn-dirs"),
  spawnStar: document.getElementById("spawn-star"),
  spawnGo: document.getElementById("spawn-go"),
  spawnLog: document.getElementById("spawn-log"),
  dialogue: document.getElementById("dialogue"),
  dialogueRoom: document.getElementById("dialogue-room"),
  dialogueText: document.getElementById("dialogue-text"),
  dialoguePartial: document.getElementById("dialogue-partial"),
  dialogueGo: document.getElementById("dialogue-go"),
  dialogueCheck: document.getElementById("dialogue-check"),
  dialogueLog: document.getElementById("dialogue-log"),
  dialogueX: document.getElementById("dialogue-x"),
  roster: document.getElementById("roster"),
  buildBar: document.getElementById("build-bar"),
  buildMsg: document.getElementById("build-msg"),
  buildDo: document.getElementById("build-do"),
  adminBuild: document.getElementById("admin-build"),
  adminBuildSec: document.getElementById("admin-build-sec"),
  adminDeploy: document.getElementById("admin-deploy"),
  read: document.getElementById("read"),
  readWait: document.getElementById("read-wait"),
  viewToggle: document.getElementById("view-toggle"),
};

let windows = [];          // last known window list
let activeIdx = null;      // selected window index
// `?session=<id>`: an app's "Open in console" and "Watch the session"; a notification's
// tap names one as `#session=<id>` and sets this too (notify.js). The
// window is opened once it is in the list; an app-started session's ledger row can lag its
// window by a few seconds, so the link waits up to DEEP_LINK_WAIT_MS before giving up.
const DEEP_LINK_WAIT_MS = 15000;
let deepLink = deepLinkTarget(location.search, Date.now(), DEEP_LINK_WAIT_MS);
let rosterSig = "";        // last drawn roster, so a 1.2s poll does not rebuild it
let openRow = null;        // the one row showing its controls, by window index
let lastDistill = [];      // last served records, for a redraw between polls
let lastGrace = 0;
let lastOk = 0;            // ms of last good poll
let lastFitCols = 0;       // column count the current fit was computed for
let fitPx = 13;            // auto-fit size so a full pane line fits the viewport
// User nudge from fit. v2 key: nudges saved against the old (overflowing) fit
// baseline shouldn't carry over.
let fontDelta = +(localStorage.getItem("plane-font-delta2") || 0);

// ---- Workspaces (cwd contexts) ----
// A session is (expert, directory), not just expert — the same scope can be spawned
// in several projects, and a tab that showed only the scope rendered both as an
// identical "homelab".
//
// The project is a *group*, not a filter. B2 heads each group with its path and
// lands on the unfiltered roster, because the question the landing view answers is
// "what needs me", and a filtered one answers "what needs me in this project" —
// a blocked session in another project is either on screen or it is not.
//
// A device that selected a project before the filter existed is holding a key that
// nothing can now clear, and a filter with no control is a session list that is
// silently short. Dropping the key is the migration.
localStorage.removeItem("plane-workspace");


// Rooms are the second dimension over the same set of windows. A session is now
// (expert, directory, room), and the two filters compose: they answer different
// questions — "what project" and "which collaboration" — and a session that is in
// a room is still somewhere.
let activeRoom = localStorage.getItem("plane-room") || null;
function roomsPresent() {
  return [...new Set(windows.map((w) => w.room).filter(Boolean))];
}
// Tabs the rail shows: all of them, or just the selected room's. The project is no
// longer a filter — it is the roster's group header.
const visibleWindows = () =>
  windows.filter((w) => activeRoom === null || (w.room || "") === activeRoom);

function setChannelHue(hue) {
  document.documentElement.style.setProperty("--chan", hue);
}

function renderWsBar() {
  const rooms = roomsPresent();
  // No rooms (the common case) → no bar at all, and the pane heads straight into the
  // mirror. The project chips that used to sit here are the roster's group headers
  // now; a room is a different question and keeps its control.
  if (rooms.length === 0) {
    els.wsbar.hidden = true;
    els.wsbar.innerHTML = "";
    return;
  }
  els.wsbar.hidden = false;
  els.wsbar.innerHTML = "";
  const mkRoom = (label, room, title, hue) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "ws room-ws" + (activeRoom === room ? " on" : "");
    b.textContent = label;
    b.title = title;
    if (hue) b.style.setProperty("--chan-room", hue);
    b.addEventListener("click", () => selectRoom(activeRoom === room ? null : room));
    return b;
  };
  els.wsbar.appendChild(mkRoom("◈ any", null, "Sessions in every room, and outside"));
  for (const r of rooms) {
    const count = windows.filter((x) => x.room === r).length;
    els.wsbar.appendChild(
      mkRoom(`◈ ${r} ${count}`, r, `Only room ${r}`, hueForRoom(r)));
  }
  const solo = windows.filter((x) => !x.room).length;
  if (solo) els.wsbar.appendChild(mkRoom(`solo ${solo}`, "", "Only sessions in no room"));
  // Only when ONE room is selected. `null` is "any room" and `""` is "no room", and
  // neither names something a message could be addressed to — offering the control
  // there would invite a fan-out across rooms, which is the boundary a room is.
  if (activeRoom) {
    const say = document.createElement("button");
    say.type = "button";
    say.className = "ws room-ws room-say";
    say.textContent = "✎ say";
    say.title = `Say something to every live member of ${activeRoom}`;
    say.style.setProperty("--chan-room", hueForRoom(activeRoom));
    say.addEventListener("click", () => openDialogue(activeRoom));
    els.wsbar.appendChild(say);
  }
}

function selectRoom(room) {
  activeRoom = room;
  if (room === null) localStorage.removeItem("plane-room");
  else localStorage.setItem("plane-room", room);
  renderWsBar();
  // The filter must never hide the window being viewed — the pane would keep
  // updating with no tab to explain where it came from.
  if (!visibleWindows().some((w) => w.index === activeIdx)) {
    const first = visibleWindows()[0];
    if (first) selectWindow(first.index);
  }
}


// Header hue, tab title, and the command cache follow the active window — including
// when poll() picks one for us (first load, or the viewed tab going away), which
// previously left the chrome showing the wrong channel.
let chromeIdx = null;
function syncActiveChrome() {
  if (activeIdx === chromeIdx) return;
  chromeIdx = activeIdx;
  const w = windows.find((x) => x.index === activeIdx);
  if (!w) return;
  setChannelHue(hueOf(w));
  document.title = w.cwd_label ? `${w.name} · ${w.cwd_label}` : `${w.name} · Thalamus`;
  // B1 names the session in the composer. "the active expert" was a phrase that made
  // sense while a rail above the pane decided which one was active; the marker under
  // it now says which session you are in, and the placeholder agrees with it.
  // media.js words it, since an attachment in the tray changes what it asks for.
  els.msg.placeholder = typeof composerPlaceholder === "function"
    ? composerPlaceholder() : `Message ${w.name}…`;
  if (typeof updateMediaButton === "function") updateMediaButton();
  commands = null; // project skills are per-directory; refetch for this window
}

function selectWindow(idx) {
  activeIdx = idx;
  syncActiveChrome();
  const cur = windows.find((x) => x.index === idx);
  renderedText = null; // force a repaint even if the new window's text matches
  pendingScreen = null;
  if (cur) renderScreen(cur.lines);
  computeFit(); // window widths can differ; refit for the one now shown
  els.msg.focus({ preventScroll: true });
}

let pendingScreen = null;   // capture waiting to paint while a selection is held
let renderedText = null;    // text currently painted (skip no-op repaints)

// Is there a live (non-collapsed) text selection inside the screen? On a phone the
// 1.2s repaint used to replace the pane every poll, wiping the highlight before it
// could be copied. While a selection is held we defer the repaint instead.
function selectionInScreen() {
  // A hidden pane holds no highlight worth protecting, and this is not a shortcut:
  // switching to the read view hides `.screen` with the selection still anchored
  // inside it, and the browser does not reliably collapse it. Without this line the
  // guard below answers "yes" forever, every repaint defers, and the pane is frozen
  // on the snapshot it held at the moment of the toggle — including after switching
  // back, since `applyView` resets `renderedText` but this check runs first.
  if (els.screen.hidden) return false;
  const sel = window.getSelection();
  if (!sel || sel.isCollapsed || sel.rangeCount === 0) return false;
  return els.screen.contains(sel.anchorNode) && els.screen.contains(sel.focusNode);
}

// Escape HTML first, then wrap bare URLs as real <a>. Trailing sentence punctuation
// is left outside the link. Tap opens; long-press gives the native copy menu — so a
// login URL in the pane becomes reachable without fighting the text selector.
function linkify(text) {
  return escapeHtml(text).replace(
    /(https?:\/\/[^\s<>"'()]+[^\s<>"'().,;:!?])/g,
    (u) => `<a href="${u}" target="_blank" rel="noopener noreferrer">${u}</a>`);
}

// Zero windows is a different failure from a window with no output, and it is the
// first thing a fresh install shows. The server answered, so the beacon is already
// green; without this the page is a blank rectangle that manages to look connected
// and broken at the same time. `thalamus console` creates its session at startup and
// serves even when that fails — it prints the failure to its own stderr, which nobody
// holding a phone can read — and the session can also end later, when its last
// window exits. Say which session was looked for and how to get it back.
function renderNoSession(session, socket) {
  const s = session || "thalamus";
  // The socket comes from the server: the roster lives on its own tmux server
  // (`-L`), so a pasted command without it addresses the box's default server and
  // creates a session this console will never see.
  const L = socket || "thalamus";
  els.screen.className = "screen-empty onboard";
  els.screen.textContent =
    `No windows in tmux session "${s}".\n\n` +
    `Tap roster sync in ⚙ to open the main window again, ` +
    `or ＋ to start a session.\n\n` +
    `Or bridge any tmux session you like:\n\n` +
    `  tmux -L ${L} new -d -s ${s} -n main`;
  renderedText = "";
}

function paintScreen(text) {
  if (!text || !text.trim()) {
    els.screen.className = "screen-empty";
    els.screen.textContent = "No output captured. The window may be idle — send a message or a key.";
  } else {
    els.screen.className = "screen";
    els.screen.innerHTML = linkify(text.replace(/\s+$/g, ""));
  }
  renderedText = text;
}

function renderScreen(text) {
  const sc = scroller();
  const atBottom = sc.scrollHeight - sc.scrollTop - sc.clientHeight < 40;
  if (selectionInScreen()) { pendingScreen = text; return; } // don't clobber a highlight
  if (text === renderedText) return;                         // unchanged; keep links stable
  pendingScreen = null;
  paintScreen(text);
  // Re-resolve: paintScreen swaps `.screen` for `.screen-empty` and back, so under a
  // frame the element that scrolls is not the one measured a moment ago.
  const after = scroller();
  if (atBottom) after.scrollTop = after.scrollHeight;
}

// When the user releases a selection, apply whatever repaint we deferred.
document.addEventListener("selectionchange", () => {
  if (pendingScreen !== null && !selectionInScreen()) {
    const t = pendingScreen;
    pendingScreen = null;
    renderScreen(t);
  }
});

// ---- Read view ----
// The pane mirror shows a *rendering* of a session — an 80-column repaint with the
// colours stripped by tmux and no structure left. This shows the session itself:
// the server projects Claude Code's own JSONL transcript into prose and one-line
// tool chips (console/transcript.py). Two things it buys on a phone that no amount
// of work on the mirror could — text that wraps to the screen instead of to fixed
// columns, and a forty-line diff that reads as `Edit src/foo.py`.
//
// It is a second view, never a replacement. A pending permission prompt is never
// written to the transcript at all, so the feed alone cannot tell a running tool call
// from one held at a prompt. The window's `blocked` can: it is the session's own
// status, reduced on the server. The wait banner says only what one of the two knows,
// and the terminal stays one tap away for answering.

let readMode = localStorage.getItem("plane-read-mode") === "1";
let readShownIdx = null;
const readState = new Map();

function readStateFor(idx) {
  let st = readState.get(idx);
  if (!st) {
    st = { seq: 0, sid: null, items: new Map(), nodes: new Map(), order: [],
           pendingAsk: false, reason: null,
           runs: new Map(), runNodes: new Map(), openRuns: new Set() };
    readState.set(idx, st);
  }
  return st;
}

function applyView() {
  els.viewToggle.textContent = readMode ? "term" : "read";
  els.viewToggle.classList.toggle("on", readMode);
  els.screen.hidden = readMode;
  els.read.hidden = !readMode;
  // Returning to the pane repaints from scratch, so a capture deferred before the
  // toggle is stale by definition — dropping it keeps it from being flushed over
  // fresher content by a later `selectionchange`.
  if (!readMode) { els.readWait.hidden = true; renderedText = null; pendingScreen = null; }
  else { readShownIdx = null; }   // force a re-attach of this window's nodes
  if (typeof renderBackground === "function") renderBackground(activeIdx);
  if (typeof renderCacheLine === "function") renderCacheLine(activeIdx);
  refreshPlaceholder();
}

function setReadMode(on) {
  readMode = on;
  localStorage.setItem("plane-read-mode", on ? "1" : "0");
  applyView();
  pollLoop();
}

els.viewToggle.addEventListener("click", () => setReadMode(!readMode));

// A name cut to fit is cut in the middle, keeping its last `tail` characters, so names
// that share a beginning stay told apart: `research-ev…dence` and `research-pr…sence`, not
// `research…` twice. A name that fits is drawn whole.
function fillName(el, text, tail) {
  el.textContent = "";
  if (text.length <= tail + 4) { el.textContent = text; return; }
  // Inline pieces, not flex items: the name stays one run of text, so it reads,
  // selects, copies and finds as one word whether or not it is cut.
  el.classList.add("split-name");
  el.style.setProperty("--tail", `${tail}ch`);
  el.title = text;
  const head = document.createElement("span");
  head.className = "nm-head";
  head.textContent = text.slice(0, -tail);
  const end = document.createElement("span");
  end.className = "nm-tail";
  end.textContent = text.slice(-tail);
  el.append(head, end);
}

function readItemNode(idx, it) {
  const el = document.createElement("div");
  el.className = "rd rd-" + it.kind + (it.sidechain ? " rd-side" : "");
  if (it.kind === "tool") {
    // The tool's name and what the call does, in plain words (`.rd-text`, one
    // wrapping text: a long phrase wraps under the name, and the time and dot hold
    // the first line's right end). The input itself is behind a tap: in the call's
    // details, or in `.rd-body` for a call on its own.
    el.innerHTML =
      `<div class="rd-head"><span class="rd-text"><span class="rd-name"></span> ` +
      `<span class="rd-phrase"></span></span><span class="rd-dot"></span></div>` +
      `<div class="rd-ask" hidden></div>` +
      `<div class="rd-body" hidden></div>`;
    // Inside a work line a call opens its details; on its own it expands in place.
    el.querySelector(".rd-head").addEventListener("click", () => {
      if (typeof inWorkLine === "function" && inWorkLine(el)) openCallDetails(idx, it.id);
      else toggleBody(idx, it.id, el);
    });
  } else if (it.kind === "thinking") {
    // The whole thought, wrapped, with its own line breaks kept. It used to show 90
    // characters and expand on a tap; with nothing cut there is nothing to expand.
    el.innerHTML = `<div class="rd-head"><span class="rd-text"><span class="rd-name">` +
                   `thinking</span> <span class="rd-sum"></span></span></div>`;
  }
  return el;
}

// A call's row words, as the server composed them: "bash:" and the phrase. An empty
// phrase is one still to come, and the row is the name alone until it does.
function setCallWords(el, it) {
  el.querySelector(".rd-name").textContent = `${it.label || it.name}:`;
  el.querySelector(".rd-phrase").textContent = it.phrase || "";
}

function updateReadNode(el, it) {
  if (it.kind === "tool" && it.alert) {
    renderRefused(el, it);
  } else if (it.kind === "tool") {
    setCallWords(el, it);
    el.querySelector(".rd-dot").className = "rd-dot " + (it.status || "pending");
    renderAsk(el.querySelector(".rd-ask"), it);
  } else if (it.kind === "thinking") {
    el.querySelector(".rd-sum").textContent = it.text.trim();
  } else if (it.kind === "notice") {
    renderNotice(el, it);
  } else if (it.kind === "report" || it.kind === "message") {
    renderVoiceCard(el, it);
  } else if (it.kind === "output") {
    renderOutput(el, it);
  } else if (it.kind === "user" && (it.cmd || it.parts)) {
    renderOwnParts(el, it);
  } else {
    // Prose and operator turns are the point of this view: real wrapped text,
    // with the markdown it was written in actually rendered.
    el.innerHTML = renderMarkdown(it.text);
  }
}

// ---- Not yours: what else lands in the operator's slot (designer, frame 11) ----
// Only what he wrote keeps his rule. The server reads each kind out of its harness
// wrapper; these draw the words it sends and no tag, id or path. Built with
// textContent wherever the text is not markdown: it is a peer's or a task's words, the
// same trust class as tool output.

function el$(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}

// A body held to `rows` lines with `shut` (say "show all · N lines") under it, opening
// in place to `open`. The button shows when the source runs past `rows` lines or the text wraps
// past them; the open state lives on the row, so a re-render keeps it. The row carries
// `held-open` while it is open, for anything drawn on the row that follows the state.
function heldBody(row, body, rows, lines, shut, opened) {
  body.style.setProperty("--rows", String(rows));
  body.classList.add("held");
  const more = el$("button", "rd-more");
  more.type = "button";
  const open = row.dataset.open === "1";
  const sync = () => {
    const now = row.dataset.open === "1";
    body.classList.toggle("open", now);
    row.classList.toggle("held-open", now);
    more.textContent = now ? opened : shut;
    more.setAttribute("aria-expanded", String(now));
  };
  sync();
  more.hidden = !(lines > rows || open);
  more.addEventListener("click", (e) => {
    e.stopPropagation();
    row.dataset.open = row.dataset.open === "1" ? "" : "1";
    sync();
  });
  if (more.hidden) {
    requestAnimationFrame(() => {
      if (body.scrollHeight > body.clientHeight + 1) more.hidden = false;
    });
  }
  return more;
}

// A notice's long text in the paste's inset, held to four lines. `key` names it on the
// button and keeps its open state on the notice's row, so a re-render keeps it.
function noticeInset(el, key, body, lines) {
  const box = el$("div", "rd-paste");
  const holder = el$("div");
  holder.dataset.open = el.dataset[key + "Open"] || "";
  // One long line can wrap past the four, and has no count worth giving.
  const all = lines > 1 ? `show all ${lines} lines` : "show all";
  const btn = heldBody(holder, body, 4, lines, `${key} · ${all}`, `${key} · show less`);
  btn.addEventListener("click", () => { el.dataset[key + "Open"] = holder.dataset.open; });
  box.append(body, btn);
  return box;
}

// A background task's notice: the status word in its column, the task's own
// description beside it. A tap opens the facts the description leaves out. A monitor's
// event is under them in an inset, as raw text with its own line breaks, and needs no
// tap to be seen: it is what the monitor had to say, not a detail of it (#591).
function renderNotice(el, it) {
  el.textContent = "";
  const head = el$("button", "nt-head");
  head.type = "button";
  head.append(el$("span", "nt-word nt-" + (it.tone || "muted"), it.word || ""),
              el$("span", "nt-text", it.text || ""));
  const facts = el$("div", "nt-facts");
  facts.hidden = el.dataset.open !== "1";
  const fact = (k, v) => {
    if (v == null || v === "") return;
    const row = el$("div", "nt-fact");
    row.append(el$("span", "nt-k", k), el$("span", "nt-v", String(v)));
    facts.appendChild(row);
  };
  fact("exit code", it.exit);
  fact("output", it.output_file);
  fact("task", it.task_id);
  // A compaction opens to the line the server composed ("automatic · 327k → 18k
  // tokens") and, full width under it, the summary in the paste's inset.
  if (it.facts) facts.appendChild(el$("div", "nt-fact", it.facts));
  const more = el$("div", "nt-more");
  more.hidden = facts.hidden;
  if (it.summary) {
    const body = el$("div", "rd-paste-body rd-md");
    body.innerHTML = renderMarkdown(it.summary);
    more.appendChild(noticeInset(el, "summary", body, it.summary_lines || 1));
  }
  head.addEventListener("click", () => {
    el.dataset.open = el.dataset.open === "1" ? "" : "1";
    facts.hidden = more.hidden = el.dataset.open !== "1";
  });
  el.append(head, facts, more);
  if (it.event) {
    el.appendChild(noticeInset(el, "event", el$("div", "rd-paste-body", it.event),
                               it.event_lines || 1));
  }
}

// A call auto mode refused, or gave no verdict on (designer, frames 14, 14b). The
// server took it out of its work line, which counts it apart, and composed the word,
// its tone and the line under the call: drawn here in the notice's grammar, the word in
// its column and the call's own row words beside it, ink, with the reason under them.
// A tap opens the call and when it was made. No advice and no settings link: the
// session's next reply says what happens next. The row words keep `.rd-name` and
// `.rd-phrase`, so a phrase that arrives later is set in place like any call's.
function renderRefused(el, it) {
  const a = it.alert;
  el.classList.add("rd-notice", "rd-refused");
  el.dataset.outOf = it.out_of != null ? String(it.out_of) : "";
  el.textContent = "";
  const head = el$("button", "nt-head");
  head.type = "button";
  const main = el$("span", "nt-main");
  const call = el$("span", "nt-text nt-call");
  call.append(el$("span", "rd-name"), document.createTextNode(" "), el$("span", "rd-phrase"));
  main.append(call, el$("span", "nt-why", a.why || ""));
  head.append(el$("span", "nt-word nt-" + (a.tone || "muted"), a.word || ""), main);
  setCallWords(head, it);
  const facts = el$("div", "nt-facts");
  facts.hidden = el.dataset.open !== "1";
  const fact = (k, v, cls) => {
    if (v == null || v === "") return;
    const row = el$("div", "nt-fact");
    row.append(el$("span", "nt-k", k), el$("span", "nt-v" + (cls ? " " + cls : ""), String(v)));
    facts.appendChild(row);
  };
  fact("call", a.call, "nt-code");
  fact("at", fmtClock(it.start));
  head.addEventListener("click", () => {
    el.dataset.open = el.dataset.open === "1" ? "" : "1";
    facts.hidden = el.dataset.open !== "1";
  });
  el.append(head, facts);
}

/** Epoch seconds → `20:41:07`, local time; "" for none. */
function fmtClock(epoch) {
  if (epoch == null) return "";
  const d = new Date(epoch * 1000);
  return [d.getHours(), d.getMinutes(), d.getSeconds()]
    .map((n) => String(n).padStart(2, "0")).join(":");
}

// A subagent's report or another session's message: a card under the feed's own
// prose, held to a few lines. A message's rule is its sender's identity hue, named in
// words beside it; a report's is the faint rule, since a subagent has no identity.
function renderVoiceCard(el, it) {
  const report = it.kind === "report";
  el.textContent = "";
  el.classList.add("rd-card");
  const sender = report ? null : windows.find((w) => w.index === it.from_index);
  if (sender) el.style.setProperty("--card-rule", hueOf(sender));
  else el.style.removeProperty("--card-rule");
  // While the card is open its head sticks to the top of the read pane and carries a
  // second `show less`, so a long card can be shut from anywhere in it (#484). The name
  // keeps its ellipsis and gives up the width.
  const head = el$("div", "rd-card-head");
  const name = el$("span", "rd-card-name");
  name.append(el$("span", "rd-card-kind", report ? "report" : "from"), " ",
              el$("span", "rd-card-title",
                  report ? it.title || "" : it.from_window || it.from_name || "another session"));
  const less = el$("button", "rd-card-less", "show less");
  less.type = "button";
  head.append(name, less);
  const body = el$("div", "rd-card-body");
  body.innerHTML = renderMarkdown(it.text || "");
  const foot = el$("div", "rd-card-foot");
  const lines = it.lines || 1;
  const more = heldBody(el, body, report ? 5 : 4, lines, `show all · ${lines} lines`,
                        "show less");
  const shown = () => {
    less.hidden = el.dataset.open !== "1";
    less.setAttribute("aria-expanded", String(!less.hidden));
  };
  shown();
  // The foot button is the one path that opens and shuts the card; the head's button
  // and a double-tap both go through it. A collapse from mid-card brings the head back
  // to the top of the pane, and focus left on the head's button moves to the foot's.
  more.addEventListener("click", () => {
    const focused = document.activeElement === less;
    shown();
    if (el.dataset.open === "1") return;
    keepHeadInView(head);
    if (focused) more.focus({ preventScroll: true });
  });
  less.addEventListener("click", (e) => { e.stopPropagation(); more.click(); });
  foot.appendChild(more);
  if (report && it.ran != null && typeof fmtSpan === "function") {
    foot.appendChild(el$("span", "rd-card-ran", "ran " + fmtSpan(it.ran)));
  }
  el.append(head, body, foot);
}

// How much of the read pane's top its own sticky notes cover (the wait banner, the
// restart note; both stick at the top and the later one draws over the other). An
// open card's head sticks under them rather than behind them, and a collapse lands
// the head under them: #484 says `top: 0`, written without the banner in view.
function paneCover() {
  let h = 0;
  for (const n of [els.recycleNote, els.readWait]) if (!n.hidden) h = Math.max(h, n.offsetHeight);
  return h;
}

// After a card shuts: if its head is above the top of the pane, put it at the top,
// directly and without a smooth scroll. A head already on screen stays where it is.
// Without this the body shrinks above the reader and drops them in the feed below.
function keepHeadInView(head) {
  if (typeof scroller !== "function") return;
  const sc = scroller();
  const off = head.getBoundingClientRect().top - (sc.getBoundingClientRect().top + paneCover());
  if (off < 0) sc.scrollTop += off;
}

// A touch double-tap on a report or message card opens or shuts it (#484): two
// pointerups within 300 ms and 24 px on the same card. Pointer timing rather than
// `dblclick`, which is unmeasured on Chrome for Android under this page's viewport.
// A mouse double-click keeps selecting a word, and a single tap still does nothing.
function isDoubleTap(prev, now) {
  return !!prev && prev.card === now.card && now.t - prev.t <= 300 &&
         Math.hypot(now.x - prev.x, now.y - prev.y) <= 24;
}

let lastCardTap = null;
function onCardTap(e) {
  if (e.pointerType !== "touch" || !e.isPrimary) return;
  const card = e.target.closest(".rd-card");
  // A tap on a link or a button is that control's, and it breaks a pair either side.
  if (!card || e.target.closest("a, button")) { lastCardTap = null; return; }
  const now = { card, t: e.timeStamp, x: e.clientX, y: e.clientY };
  if (!isDoubleTap(lastCardTap, now)) { lastCardTap = now; return; }
  lastCardTap = null;
  // A live selection inside the card is someone copying; leave the card as it is.
  const sel = window.getSelection();
  if (sel && !sel.isCollapsed && sel.rangeCount && sel.getRangeAt(0).intersectsNode(card)) return;
  const more = card.querySelector(".rd-card-foot .rd-more");
  if (!more || more.hidden) return;
  more.click();
  // The browser's own click for this tap is hit-tested after the card has shut and the
  // pane has moved, so it lands on whatever is now under the finger, a link or another
  // card's button included (measured on a 390 px render). Swallow that one click.
  const ghost = (ev) => { ev.preventDefault(); ev.stopPropagation(); };
  window.addEventListener("click", ghost, { capture: true, once: true });
  setTimeout(() => window.removeEventListener("click", ghost, { capture: true }), 400);
}
els.read.addEventListener("pointerup", onCardTap);

// What a slash or `!` command printed: a closed line that opens to the text.
function renderOutput(el, it) {
  el.textContent = "";
  const head = el$("button", "out-head");
  head.type = "button";
  head.append(el$("span", "wl-chev", "›"),
              el$("span", "out-words", `output · ${it.lines || 1} lines`));
  const body = el$("pre", "out-body", it.text || "");
  const open = el.dataset.open === "1";
  body.hidden = !open;
  el.classList.toggle("open", open);
  head.addEventListener("click", () => {
    el.dataset.open = el.dataset.open === "1" ? "" : "1";
    body.hidden = el.dataset.open !== "1";
    el.classList.toggle("open", el.dataset.open === "1");
  });
  el.append(head, body);
}

// His own turn when it holds a command or a paste. A command is drawn in mono; a
// paste is an inset under his rule, held to four lines.
function renderOwnParts(el, it) {
  el.textContent = "";
  if (it.cmd) { el.appendChild(el$("div", "rd-cmd", it.text || "")); return; }
  it.parts.forEach((part, n) => {
    if (part.t === "paste") {
      const box = el$("div", "rd-paste");
      const body = el$("div", "rd-paste-body", part.text || "");
      const holder = el$("div");
      holder.dataset.open = el.dataset["open" + n] || "";
      const lines = part.lines || 1;
      const more = heldBody(holder, body, 4, lines, `pasted · show all ${lines} lines`,
                            "pasted · show less");
      more.addEventListener("click", () => { el.dataset["open" + n] = holder.dataset.open; });
      box.append(body, more);
      el.appendChild(box);
    } else {
      const words = el$("div", "rd-words");
      words.innerHTML = renderMarkdown(part.text || "");
      el.appendChild(words);
    }
  });
}

// A question put to the operator, shown in full rather than collapsed to a chip:
// it is the one tool call in the feed that is not a report of work done but a
// request for something only the reader can supply. The dialog itself is a TUI
// modal that writes nothing while it is up, so without this the session simply
// stops — the read view's most confusing state, and the whole reason the pane had
// to be the only place a blocked session was visible.
//
// Built with textContent throughout. This is tool input, the same trust class as
// every other string in the feed, and it must not reach innerHTML.
function renderAsk(host, it) {
  if (!host) return;
  const asks = (it.ask || []).filter((q) => q && q.question);
  if (!asks.length) { host.hidden = true; return; }
  const pending = (it.status || "pending") === "pending";
  // Rebuilt only when something the reader can see actually changed.
  const stamp = asks.length + ":" + pending;
  if (host.dataset.stamp === stamp) return;
  host.dataset.stamp = stamp;
  host.hidden = false;
  host.className = "rd-ask" + (pending ? " waiting" : "");
  host.textContent = "";
  for (const q of asks) {
    const qEl = document.createElement("div");
    qEl.className = "rd-q";
    qEl.textContent = q.question;
    host.appendChild(qEl);
    if (q.options && q.options.length) {
      const ul = document.createElement("ul");
      ul.className = "rd-opts";
      for (const label of q.options) {
        const li = document.createElement("li");
        li.textContent = label;
        ul.appendChild(li);
      }
      host.appendChild(ul);
    }
  }
  if (pending) {
    // Say where to act, not just that action is needed. Typing an answer into the
    // composer is the trap: a modal discards the text and Enter actuates whatever
    // option is highlighted, so the answer would be silently wrong.
    const note = document.createElement("div");
    note.className = "rd-ask-note";
    note.textContent = "waiting on you — answer in term with ↑ ↓ and ⏎";
    host.appendChild(note);
  }
}

// A call that stands on its own opens in place to what its details sheet would show:
// the full input, under the server's label for it, then the output. A call still
// running, or one that would not load, is asked for again on the next opening.
async function toggleBody(idx, id, el) {
  const body = el.querySelector(".rd-body");
  if (!body.hidden) { body.hidden = true; return; }
  body.hidden = false;
  if (body.dataset.loaded) return;
  body.textContent = "…";
  const it = readStateFor(idx).items.get(id);
  const running = !!it && (it.status || "pending") === "pending";
  try {
    const r = await req(`api/read/body?index=${idx}&item=${id}`, { cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    const d = await r.json();
    body.textContent = "";
    body.append(el$("div", "rd-io-label", d.input_label || "input"),
                el$("pre", "rd-io", d.input || "(none)"),
                el$("div", "rd-io-label", "output"),
                el$("pre", "rd-io", d.body || (running ? "(still running)" : "(no output)")));
    if (!running) body.dataset.loaded = "1";
  } catch (e) {
    body.textContent = "(could not load)";
  }
}

function renderRead(idx) {
  const st = readStateFor(idx);
  const sc = scroller();
  const atBottom = sc.scrollHeight - sc.scrollTop - sc.clientHeight < 60;
  // Set before any early return, so the banner is always about the window shown: a
  // blocked window whose transcript is out of reach still says so, and a shell
  // opened after a blocked window does not inherit its banner.
  const wait = waitWords(st.pendingAsk, windows.find((w) => w.index === idx));
  els.readWait.hidden = !wait;
  els.readWait.textContent = wait;
  els.read.style.setProperty("--pane-cover", `${paneCover()}px`);
  // The background strip and the cache line (work.js) follow the same window and the
  // same poll.
  if (typeof renderBackground === "function") renderBackground(idx);
  if (typeof renderCacheLine === "function") renderCacheLine(idx);

  if (st.reason) {
    els.read.className = "read read-note";
    // `pending` is the state every new window starts in and is not a fault: the
    // transcript is written on the first turn, so saying "can't tell which session"
    // here was both wrong and alarming — the session is known, it is just empty.
    els.read.textContent =
      st.reason === "no-package"
        ? "The read view needs the thalamus package alongside the console; this one is running as a bare tmux bridge."
      : st.reason === "pending"
        ? "Nothing written yet — this session hasn't taken its first turn. Send it a message and the transcript starts here."
      : st.reason === "shell"
        ? "This is a shell, not a session: there is no transcript to read. The terminal view beside this one is the whole of what it says."
      : "Can't tell which session is in this window yet. Sessions started before the console learned to record it resolve on their next restart (the session's own row → restart).";
    readShownIdx = null;
    return;
  }
  els.read.className = "read";
  if (readShownIdx !== idx) {          // switched windows — re-attach this one's nodes
    els.read.textContent = "";
    // Only what has already been built: on a cold open the ids are known a beat
    // before their nodes exist, and the build loop below appends the rest in the
    // same ascending order.
    // A call in a run is re-attached by way of its work line, once per line.
    const attached = new Set();
    for (const id of st.order) {
      const built = st.nodes.get(id);
      if (!built) continue;
      const it = st.items.get(id);
      const wl = it && it.run && st.runNodes.get(it.run);
      const top = wl ? wl.el : built;
      if (!attached.has(top)) { els.read.appendChild(top); attached.add(top); }
    }
    readShownIdx = idx;
  }
  // Placed after the previous item's node, not appended: the media list's "jump to
  // turn" can load a turn older than everything held, and its items have to land above
  // the ones already drawn.
  // A call or thinking item the server filed under a run goes into that run's work
  // line, which takes the item's place in the feed; everything else is placed itself.
  let prev = null;
  const lines = new Map();   // each work line, and the last of its calls placed so far
  for (const id of st.order) {
    const it = st.items.get(id);
    let node = st.nodes.get(id);
    const made = !node;
    if (made) {
      node = readItemNode(idx, it);
      st.nodes.set(id, node);
    }
    const wl = it.run && !it.sidechain && typeof workLineFor === "function"
      ? workLineFor(idx, st, it.run) : null;
    const top = wl ? wl.el : node;
    // A call taken out of its work line (refused by auto mode) stands as a notice
    // directly under that line, wherever it sat in the run; until the line is drawn
    // it holds its own place. It may still be inside the line's list from when it was
    // pending, so being attached is not being placed.
    if (!wl && it.out_of != null && placeUnderLine(st, it.out_of, node)) {
      /* placed */
    } else if (!top.isConnected || (!wl && top.parentNode !== els.read)) {
      if (prev) prev.after(top);
      else els.read.prepend(top);
    }
    // In feed order inside the line as well: a page of earlier items can start in the
    // middle of a run whose later calls are already drawn.
    if (wl && node.parentNode !== wl.list) {
      const above = lines.get(wl);
      if (above) above.after(node);
      else wl.list.prepend(node);
    }
    if (node.dataset.seq !== String(it.seq)) {
      updateReadNode(node, it);
      if (wl && it.kind === "tool") renderCallTime(node, it);
      // Media the server placed on this item: tiles, chips, a render still running.
      if (typeof renderItemMedia === "function") renderItemMedia(node, idx, it);
      node.dataset.seq = String(it.seq);
    }
    if (wl) lines.set(wl, node);
    prev = top;
  }
  for (const wl of lines.keys()) {
    const line = st.runs.get(wl.rid);
    const stamp = line ? JSON.stringify(line) : "";
    if (wl.stamp !== stamp || line && line.live) { renderWorkLine(st, wl); wl.stamp = stamp; }
  }
  // An empty transcript says so, unless the bottom of the feed has something to show:
  // the first prompt to a fresh session is drawn the moment it is sent.
  const tailHas = !!(st.waiting || (st.queued || []).length || (st.echoes || []).length);
  if (!st.order.length && !tailHas) {
    els.read.className = "read read-note";
    els.read.textContent = "Nothing in this session's transcript yet.";
  } else if (!st.order.length) {
    els.read.className = "read";
    for (const n of [...els.read.childNodes]) if (n.nodeType === Node.TEXT_NODE) n.remove();
  }
  if (typeof renderTail === "function" && (st.order.length || tailHas)) renderTail(st);
  if (atBottom) { const after = scroller(); after.scrollTop = after.scrollHeight; }
}

// Put `node` under run `rid`'s work line, after the line's other notices: true when
// the line is drawn, false to leave the node to its own place.
function placeUnderLine(st, rid, node) {
  const line = st.runNodes && st.runNodes.get(rid);
  if (!line || !line.el.isConnected || line.el.parentNode !== els.read) return false;
  let after = line.el;
  for (let n = line.el.nextElementSibling; n && n.dataset.outOf === String(rid);
       n = n.nextElementSibling) {
    if (n === node) return true;
    after = n;
  }
  after.after(node);
  return true;
}

// The read view's wait banner, or "" for none. Said only when it is known, never
// inferred from how long a call has run. A question open on the main thread is waiting
// on the reader by what it is; any other wait is known only from the window's
// `blocked`, which the server reads from the session's own status (A0278, cites-as-live). A call that is
// merely slow says nothing (its row's dot marks it open), and an unobserved window
// (`blocked` null) claims nothing.
function waitWords(pendingAsk, win) {
  if (pendingAsk) return "this session is waiting on your answer — open term and pick with ↑ ↓ then ⏎";
  if (win && win.blocked) return "this session is waiting on you — answer its prompt in term";
  return "";
}

async function pollRead(idx) {
  const st = readStateFor(idx);
  const r = await req(`api/read?index=${idx}&since=${st.seq}&pv=${st.pv || 0}`,
                      { cache: "no-store" });
  if (!r.ok) throw new Error(r.status);
  const d = await r.json();
  if (!d.available) { st.reason = d.reason || "unresolved"; renderRead(idx); return; }
  st.reason = null;
  // A recycle or a /clear mints a new session id and a new transcript. Everything
  // held for the old one is about a process that no longer exists — drop it and let
  // the next poll cold-open the replacement.
  // A console restart is the same break from the page's side: item ids and the `since`
  // mark were issued by a process that no longer exists, and the new one numbers the
  // transcript afresh, so the held drawings go too (#473).
  if ((st.sid && d.session_id !== st.sid) || (st.epoch && d.epoch !== st.epoch)) {
    readState.delete(idx);
    readShownIdx = null;
    if (typeof renderBackground === "function") renderBackground(idx);
    if (typeof renderCacheLine === "function") renderCacheLine(idx);
    return;
  }
  st.sid = d.session_id;
  st.epoch = d.epoch;
  st.mediaCount = d.media_count || 0;
  if (idx === activeIdx && typeof updateMediaButton === "function") updateMediaButton();
  if (st.suggestion !== (d.suggestion || "")) {
    st.suggestion = d.suggestion || "";
    if (idx === activeIdx) refreshPlaceholder();
  }
  const newTurns = [];
  for (const it of d.items || []) {
    if (!st.items.has(it.id)) {
      st.order.push(it.id);
      if (it.kind === "user" && !it.sidechain) newTurns.push(it.text);
    }
    st.items.set(it.id, it);
  }
  st.waiting = d.waiting || null;
  st.queued = d.queued || [];
  // What is still running in the background, and the strip's counts in words: both
  // composed on the server, drawn as given.
  st.background = d.background || [];
  st.backgroundWords = d.background_words || "";
  // The prompt cache's clock once the turn is over, or null (work.js, renderCacheLine).
  st.cache = d.cache || null;
  if (typeof settleEchoes === "function") settleEchoes(st, newTurns);
  // Phrases that arrived for calls already held: set in place, so the row's media
  // and everything else on it stay as they are.
  for (const [id, phrase] of Object.entries(d.phrases || {})) {
    const it = st.items.get(Number(id));
    if (!it) continue;
    it.phrase = phrase;
    const node = st.nodes && st.nodes.get(it.id);
    if (node && node.querySelector(".rd-phrase")) setCallWords(node, it);
  }
  st.pv = Math.max(st.pv || 0, d.phrase_version || 0);
  // What each run's work line says, composed on the server.
  for (const r of d.runs || []) st.runs.set(r.id, r);
  // Only the run the server names may say "working". A run the newest items ended is
  // not resent, so a copy held from when it was live is closed here (#474).
  for (const [rid, line] of st.runs) {
    if (line.live && rid !== d.live_run) st.runs.set(rid, { ...line, live: false });
  }
  st.order.sort((a, b) => a - b);
  st.seq = Math.max(st.seq, d.seq || 0);
  // The newest item on the *main* thread, not simply the newest item. A subagent
  // writes into the same transcript, so while the session sits blocked on a
  // question its sidechain keeps emitting — and a bare last-item test then reads
  // that traffic as progress and never says the session is waiting on you.
  let latest = null;
  for (let i = st.order.length - 1; i >= 0; i--) {
    const it = st.items.get(st.order[i]);
    if (it && !it.sidechain) { latest = it; break; }
  }
  st.pendingAsk = !!(latest && latest.kind === "tool" && latest.status === "pending" &&
                     latest.ask && latest.ask.length);
  renderRead(idx);
  pageEarlier();
}

// ---- Earlier items ----
//
// A cold open holds the newest items only; the server keeps more. Scrolling up loads
// the ones before, a page at a time, until the server has none older.
const EARLIER_PAGE = 60;   // the size of a cold open (COLD_OPEN_ITEMS in transcript.py)

// Load the items from id `from` up to the first one held, and draw them above it with
// what the reader is looking at left where it is. Returns how many the server sent, or
// null when the answer was not about the session held.
async function loadEarlier(idx, from) {
  const st = readStateFor(idx);
  const first = st.order.length ? st.order[0] : Infinity;
  const until = st.order.length ? `&before=${first}` : "";
  const r = await req(`api/read?index=${idx}&from=${from}${until}`, { cache: "no-store" });
  if (!r.ok) throw new Error(r.status);
  const d = await r.json();
  // The window's session or the console changed while this was on its way: these ids
  // are numbered for another transcript than the one now held.
  if (!d.available || readState.get(idx) !== st || (st.sid && d.session_id !== st.sid) ||
      (st.epoch && d.epoch !== st.epoch)) return null;
  // Only what is older than the feed: anything newer is the poll's to deliver, which is
  // also where a sent prompt's echo is settled.
  const older = (d.items || []).filter((it) => it.id < first);
  for (const it of older) {
    if (st.items.has(it.id)) continue;
    st.order.push(it.id);
    st.items.set(it.id, it);
  }
  st.order.sort((a, b) => a - b);
  // The older runs' work lines. One already held is kept: the poll has it current.
  for (const line of d.runs || []) if (!st.runs.has(line.id)) st.runs.set(line.id, line);
  if (!older.length || idx !== activeIdx || !readMode) return older.length;
  // Browsers do not hold the view for content added above it when the feed is at its
  // very top, so the first thing in view is measured before and after instead.
  const sc = scroller();
  const edge = sc.getBoundingClientRect().top;
  const kept = [...els.read.children].find((n) => n.getBoundingClientRect().bottom > edge);
  const was = kept ? kept.getBoundingClientRect().top : 0;
  renderRead(idx);
  if (kept && kept.isConnected) sc.scrollTop += kept.getBoundingClientRect().top - was;
  return older.length;
}

// Load a page when the reader is within a screen of the top, and go on until they are
// not: a page of calls can fold into one line, and a feed shorter than the screen never
// scrolls at all. Asked on every scroll and after every poll, so a page that failed to
// load is asked for again by the next poll.
let pagingEarlier = false;
async function pageEarlier() {
  if (pagingEarlier) return;
  pagingEarlier = true;
  try {
    while (readMode && activeIdx !== null) {
      const idx = activeIdx, st = readStateFor(idx), sc = scroller();
      if (st.reason || st.noEarlier || !st.order.length || readShownIdx !== idx ||
          sc.scrollTop >= sc.clientHeight) break;
      const first = st.order[0];
      const got = first > 1 ? await loadEarlier(idx, Math.max(1, first - EARLIER_PAGE)) : 0;
      if (got === null) break;
      if (!got) st.noEarlier = true;
    }
  } catch (e) { /* the next poll or scroll asks again */ }
  finally { pagingEarlier = false; }
}
els.wrap.addEventListener("scroll", pageEarlier, { passive: true });


// The header's scale (style.css, ---- Header ----). Its reference is the widest row
// it can ever hold at full size: the logo button with its chevron and box, "no
// signal", the source's app words, "media 139", ＋ and ⚙. That row is measured once in an
// off-screen copy, in session view whatever view is showing, so the scale depends on
// the device width alone and the bar never shrinks or jumps when a word appears.
// Never above 1: a wide screen keeps the full size.
let headerRef = 0;
function fitHeader(remeasure) {
  const head = document.querySelector("header");
  if (!head) return;
  if (!headerRef || remeasure) {
    const probe = head.cloneNode(true);
    // The probe drops ids, so a rule that sizes anything in the header must select it
    // by class; an #id rule sizes the live row but not this measurement of it.
    for (const el of probe.querySelectorAll("[id]")) el.removeAttribute("id");
    for (const el of probe.querySelectorAll("[hidden]")) el.hidden = false;
    const conn = probe.querySelector(".conn");
    if (conn) { conn.className = "conn stale"; conn.lastElementChild.textContent = "no signal"; }
    const n = probe.querySelector(".media-n");
    if (n) n.textContent = "139";
    probe.style.cssText =
      "position:absolute;left:-10000px;top:0;visibility:hidden;width:max-content;--hs:1";
    const view = document.body.dataset.view;
    document.body.dataset.view = "session";
    document.body.appendChild(probe);
    headerRef = probe.getBoundingClientRect().width;
    probe.remove();
    if (view === undefined) delete document.body.dataset.view;
    else document.body.dataset.view = view;
  }
  const s = headerRef ? Math.min(1, document.documentElement.clientWidth / headerRef) : 1;
  document.documentElement.style.setProperty("--hs", s.toFixed(4));
}
fitHeader();
if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => fitHeader(true));
window.addEventListener("resize", () => fitHeader());

// The apps the app source puts in the header: each app in its list with `nav: true`, as a
// word linking to app.html#<id>. At most NAV_APPS_MAX, so a source cannot crowd out the
// header; an id out of shape is skipped, and a title is printed as text, cut to 24 characters.
const NAV_APPS_MAX = 3;
function navApps(list) {
  const out = [];
  for (const a of Array.isArray(list) ? list : []) {
    if (!a || a.nav !== true || typeof a.id !== "string") continue;
    if (!/^[A-Za-z0-9._-]{1,80}$/.test(a.id) || a.id.indexOf("..") >= 0) continue;
    const title = typeof a.title === "string" && a.title.trim() ? a.title.trim().slice(0, 24) : a.id;
    out.push({ id: a.id, title, href: "app.html#" + a.id });
    if (out.length === NAV_APPS_MAX) break;
  }
  return out;
}

// Asked once per page load: the list changes when the source's config does, not per poll.
let navAppsAsked = false;
async function showNavApps() {
  if (navAppsAsked) return;
  navAppsAsked = true;
  let list = [];
  try {
    const r = await req("api/source/apps", { cache: "no-store" });
    if (r.ok) list = (await r.json()).apps;
  } catch (_) { /* no source, no links */ }
  const links = navApps(list).map((a) => {
    const el = document.createElement("a");
    el.className = "admin-btn navlink";
    el.href = a.href;
    el.textContent = a.title;
    return el;
  });
  const box = document.getElementById("app-links");
  if (!box || !links.length) return;
  box.replaceChildren(...links);
  fitHeader(true);
}

function setConn(state) {
  els.conn.className = "conn " + state;
  els.connLabel.textContent =
    state === "live" ? "live" : state === "stale" ? "no signal" : "connecting";
}

async function poll() {
  try {
    // The poll carries which session is in view (notify.js), so a wait in front of the
    // operator is not also sent to their phone.
    const viewing = typeof notifyViewingNow === "function" ? notifyViewingNow() : "";
    const r = await req("api/panes" + viewing, { cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    const data = await r.json();
    const next = data.windows || [];
    lastOk = Date.now();
    // App words exist only where the server has an app source.
    if (data.apps) showNavApps();

    const changed = next.length !== windows.length ||
      next.some((w, i) => !windows[i] || windows[i].index !== w.index ||
                          windows[i].name !== w.name || windows[i].cwd !== w.cwd);

    windows = next;
    // A just-spawned window is the highest index — jump to it once it appears.
    if (selectNewestOnNextPoll && windows.length) {
      const newest = windows.reduce((a, b) => (b.index > a.index ? b : a));
      selectNewestOnNextPoll = false;
      activeIdx = newest.index;
    }
    if (deepLink) {
      const hit = windows.find((w) => w.session_id === deepLink.id);
      if (hit || Date.now() > deepLink.until) {
        deepLink = null;
        history.replaceState(history.state, "", location.pathname + location.hash);
        if (hit) openSession(hit.index);
      }
    }
    if (activeIdx === null || !windows.some((w) => w.index === activeIdx)) {
      const vis = visibleWindows();
      const act = vis.find((w) => w.active) || vis[0];
      activeIdx = act ? act.index : null;
    }
    if (changed) renderWsBar();
    syncActiveChrome();
    // `grace_s` is served rather than hardcoded, so the deadline the row draws is
    // the one the server actually enforces.
    renderRoster(next, data.distill || [], Date.now() / 1000, data.grace_s);
    // The marker summarises the roster, so it is redrawn from the same payload in
    // the same tick. Reading it a beat later is how the bar comes to disagree with
    // the list it is standing in for.
    renderMarker();

    const cur = windows.find((w) => w.index === activeIdx);
    if (!cur) {
      // No window to read. The onboarding text lives in the pane element, so show
      // that regardless of which view is selected — a read view of nothing would
      // just be a second empty rectangle.
      els.screen.hidden = false;
      els.read.hidden = true;
      els.readWait.hidden = true;
      renderNoSession(data.session, data.tmux_socket);
    } else if (readMode) {
      els.screen.hidden = true;
      els.read.hidden = false;
      await pollRead(cur.index).catch(() => {});
    } else {
      renderScreen(cur.lines);
      // The header's "media N" in the terminal view too. Media is found in the
      // transcript, so the count rides a read request that asks for no items; its own
      // guard keeps it to one every MEDIA_COUNT_MS, and it is not awaited.
      if (typeof refreshMediaCount === "function") refreshMediaCount(cur.index);
    }
    if (cur && cur.closing) {
      els.recycleNote.hidden = false;
      els.recycleNote.textContent = "session ending & distilling to memory — this tab will close";
    } else if (cur && cur.recycling) {
      els.recycleNote.hidden = false;
      els.recycleNote.textContent = "session restarting — input is paused until the new process is up";
    } else {
      els.recycleNote.hidden = true;
    }
    if (activeCols() !== lastFitCols) computeFit(); // e.g. an attached terminal resized it
    setConn("live");
    // Rides this poll rather than owning a timer, and is not awaited: the roster must
    // not wait on it, and its own guard keeps it to one request per BUILD_POLL_MS.
    refreshBuild(false);
  } catch (e) {
    if (Date.now() - lastOk > STALE_MS) setConn("stale");
  }
}

// Resolves to null when the server took it, else to `why` it did not, in words a caller
// can show, and `kept`: the message is in the session's own input, typed but not
// submitted. It never rejects: a key press or a mode change has nothing to put back, and
// the next poll shows its state.
async function post(path, body) {
  try {
    const r = await req(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    setTimeout(poll, 120); // reflect the change fast
    if (r.ok) return null;
    const d = await r.json().catch(() => null);
    return { why: (d && d.error) || `the console answered ${r.status}`, kept: !!(d && d.kept) };
  } catch (e) { return { why: "the console did not answer", kept: false }; }
}

function sendMessage() {
  // A failure is reported, and the message kept (A0367, cites-as-live)
  if (activeIdx === null) return;
  // An attachment still uploading holds the send; SEND is disabled for the same reason,
  // and Enter in the field must not get round it.
  if (typeof trayBusy === "function" && trayBusy()) return;
  const text = els.msg.value;
  // An empty composer takes the session's suggested prompt into the field, the way
  // Tab does in Claude Code. Only a second SEND sends it, so it can be read or edited
  // first, as Claude Code's own Enter does not send a suggestion that was not taken.
  if (!text.trim() && !(typeof tray !== "undefined" && tray.length)) {
    if (currentSuggestion()) takeSuggestion(activeIdx);
    return;
  }
  const files = typeof tray !== "undefined" ? tray.slice() : [];
  const attach = typeof takeTray === "function" ? takeTray() : [];
  if (!text.trim() && !attach.length) return;
  clearSendNotes();
  const body = attach.length ? { index: activeIdx, text, attach } : { index: activeIdx, text };
  const idx = activeIdx;
  const name = (windows.find((w) => w.index === idx) || {}).name || "the session";
  if (readMode && text.trim()) sendEchoed(idx, name, body, text, files);
  else {
    // No echo to mark here, so a failure is said in a note above the input line.
    // A kept message is not put back, as in sendEchoed.
    post("api/send", body).then((fail) => {
      if (fail) noteUnsent(name, fail, text, files, !fail.kept && putBack(idx, text, files));
    });
  }
  els.msg.value = "";
  autosize();
  updateHints();
}

// What a failed send took out of the composer goes back into it, if the operator is still
// on that window and has not started another message; the answer says whether it did.
function putBack(idx, text, files) {
  if (idx !== activeIdx || els.msg.value.trim()) return false;
  els.msg.value = text;
  if (files.length) returnToTray(files);
  autosize();
  updateHints();
  return true;
}

// One row per failed send: which session it was for and why it failed. When the message
// could not go back into the composer the row carries its text and file names, so it is
// not lost, and stays until dismissed; otherwise the next send clears it. A kept message
// is not lost either: the row says it is in the session's input and carries no copy.
function noteUnsent(name, fail, text, files, back) {
  const { why, kept } = fail;
  const row = document.createElement("div");
  row.className = "send-note";
  row.dataset.back = back || kept ? "1" : "";
  const words = document.createElement("div");
  words.className = "send-note-words";
  const head = document.createElement("div");
  head.className = "send-note-head";
  head.textContent = kept ? `${name} — ${why}` : `not sent to ${name} — ${why}`;
  words.appendChild(head);
  if (!back && !kept) {
    const held = document.createElement("div");
    held.className = "send-note-text";
    held.textContent = [text.trim(), ...files.map((t) => t.name)].filter(Boolean).join("\n");
    words.appendChild(held);
  }
  const x = document.createElement("button");
  x.type = "button";
  x.className = "tray-x";
  x.textContent = "✕";
  x.setAttribute("aria-label", "dismiss");
  x.addEventListener("click", () => row.remove());
  row.append(words, x);
  els.sendNotes.appendChild(row);
}

function clearSendNotes() {
  for (const row of [...els.sendNotes.children]) if (row.dataset.back) row.remove();
}

// A send from the read view shows the prompt at the bottom of the feed at once, as it
// will look once the transcript has it; the transcript's turn (or its queued entry)
// replaces it. A send that fails stays, marked "not sent", and its text and
// attachments go back into an empty composer. When they cannot, the note holds them: the
// echo names no files, is not seen from another window, and goes with the read state.
// One the session kept in its own input (`kept`) is marked as that instead and is not put
// back: a second SEND would double it there.
async function sendEchoed(idx, name, body, text, files) {
  const st = readStateFor(idx);
  // Sending the same text again takes down the copy that failed, so the new echo alone
  // says how it went. A kept one is not a failed copy: it is still in the session's input.
  // (A0369, cites-as-live)
  const t = normText(text);
  st.echoes = (st.echoes || []).filter((e) => !e.failed || e.kept || normText(e.text) !== t);
  const echo = { text, at: Date.now() / 1000, failed: false };
  st.echoes.push(echo);
  if (idx === activeIdx) renderRead(idx);
  const fail = await post("api/send", body);
  if (fail) {
    echo.failed = true;
    echo.kept = fail.kept;
    if (!fail.kept && !putBack(idx, text, files)) noteUnsent(name, fail, text, files, false);
  }
  if (idx === activeIdx) renderRead(idx);
}

// The suggestion as the session holds it, not as the placeholder shows it: the pane
// draws it clipped to one row with "…", so the server presses Tab there, reads the
// whole text back out of the session's input and empties that input again. The text
// lands in the composer only if the composer is still empty and on the same window.
async function takeSuggestion(idx) {
  try {
    const r = await req("api/suggestion", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ index: idx }),
    });
    if (!r.ok) return;
    const { text } = await r.json();
    if (text && idx === activeIdx && !els.msg.value.trim()) {
      els.msg.value = text;
      autosize();
      updateHints();
    }
  } catch (e) { /* the placeholder still shows it; SEND again retries */ }
}

// The suggested next prompt the active session shows greyed out, read on the server
// off its pane; "" outside the read view, since the terminal view shows it itself.
function currentSuggestion() {
  if (!readMode || activeIdx === null) return "";
  const st = readState.get(activeIdx);
  return (st && st.suggestion) || "";
}

function refreshPlaceholder() {
  if (typeof composerPlaceholder === "function") els.msg.placeholder = composerPlaceholder();
}

function autosize() {
  els.msg.style.height = "auto";
  els.msg.style.height = Math.min(els.msg.scrollHeight, window.innerHeight * 0.4) + "px";
}

// Auto-fit: pick a font size so the active window's full column width fits the
// screen area — no horizontal scroll — then apply the user's A−/A+ nudge on top.
function activeCols() {
  const w = windows.find((x) => x.index === activeIdx);
  return (w && w.width) || 60;
}
// Glyph advances don't scale linearly with font-size at small fractional sizes
// (hinting/rounding), so measure a full line AT the candidate size and step down
// until it truly fits — a linear estimate from a large probe overflows on some
// devices (seen on Pixel 9 Pro).
const probe = document.createElement("pre");
probe.style.cssText =
  "position:absolute;left:-9999px;top:0;visibility:hidden;white-space:pre;margin:0;padding:0";
document.body.appendChild(probe);
function lineWidthAt(px, cols) {
  probe.style.fontFamily = getComputedStyle(els.screen).fontFamily;
  probe.style.fontSize = px.toFixed(2) + "px";
  probe.textContent = "M".repeat(cols);
  return probe.getBoundingClientRect().width;
}
function computeFit() {
  const cs = getComputedStyle(els.screen);
  const padX = parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight);
  // Under a frame the text is sized to the panel, not to the window.
  const box = framed() ? panelRect().w : els.wrap.clientWidth;
  const avail = box - padX - 1; // -1 guards rounding overflow
  const cols = activeCols();
  let px = (avail / cols) / (lineWidthAt(100, cols) / 100 / cols); // linear first guess
  px = Math.max(7, Math.min(30, px));
  for (let i = 0; i < 40 && px > 7 && lineWidthAt(px, cols) > avail; i++) px -= 0.1;
  fitPx = px;
  lastFitCols = cols;
  applyFont();
}
function applyFont() {
  const px = Math.max(7, Math.min(40, fitPx + fontDelta));
  document.documentElement.style.setProperty("--screen-size", px.toFixed(2) + "px");
  // The read view is not column-fitted — that is the whole difference between it
  // and the pane. Its text wraps to the screen, so sizing it by what makes 80
  // monospace columns fit would blow prose up to 24px on a desktop and shrink it
  // to nothing on a narrow phone. Fixed reading size, still moved by A−/A+.
  const rpx = Math.max(11, Math.min(26, 15 + fontDelta));
  document.documentElement.style.setProperty("--read-size", rpx.toFixed(2) + "px");
}

// ---- Slash-command hints ----
// Typing "/" at the start of the composer filters a strip of known commands
// (claude built-ins + user/project skills, served by /api/commands).
let commands = null;
let commandsPending = false;
// Fetch once per window, then call updateHints back exactly once. It must never
// re-enter updateHints on the cached path: a resolved promise chained back into
// its own caller is an infinite microtask loop, which starves the event loop and
// hangs the tab hard enough that Android kills the PWA (hit by picking a command
// off the strip, whose trailing space stops the regex below from matching).
async function loadCommands() {
  if (commands || commandsPending || activeIdx === null) return;
  const idx = activeIdx;
  commandsPending = true;
  let list = [];
  try {
    // Scoped to the active window — its project's .claude/skills, not the anchor's.
    const r = await req(`api/commands?index=${idx}`);
    if (r.ok) list = (await r.json()).commands || [];
  } catch (e) { /* strip just stays hidden */ }
  commandsPending = false;
  if (activeIdx !== idx) return; // switched under us; that window fetches its own
  commands = list;               // [] on failure: a remembered miss, not a refetch per keystroke
  updateHints();
}
function updateHints() {
  const v = els.msg.value;
  const m = v.match(/^\/([\w-]*)$/); // only while typing the command itself
  if (!m) { els.hints.hidden = true; return; }
  if (!commands) {
    els.hints.hidden = true;
    loadCommands();
    return;
  }
  const q = m[1].toLowerCase();
  const hits = commands.filter((c) => c.name.toLowerCase().startsWith(q)).slice(0, 12);
  if (!hits.length) { els.hints.hidden = true; return; }
  els.hints.innerHTML = "";
  for (const c of hits) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "hint";
    b.innerHTML = `<span class="hint-name">/${escapeHtml(c.name)}</span>` +
      (c.description ? `<span class="hint-desc">${escapeHtml(c.description)}</span>` : "");
    b.addEventListener("click", () => {
      els.msg.value = "/" + c.name + " ";
      els.hints.hidden = true;
      els.msg.focus({ preventScroll: true });
      autosize();
    });
    els.hints.appendChild(b);
  }
  els.hints.hidden = false;
}

// ---- Settings ----
// The gear panel. Restart replaces a window's claude process — MCP servers arm
// per process, so this is how a server or env change takes effect. Everything the
// panel does could be typed into the composer by hand; this is the one-tap version.
function adminLog(line) {
  const t = new Date().toTimeString().slice(0, 8);
  els.adminLog.textContent += `[${t}] ${line}\n`;
  els.adminLog.scrollTop = els.adminLog.scrollHeight;
}
async function postJson(path, body) {
  const r = await req(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  let data = {};
  try { data = await r.json(); } catch (e) { /* log shows what we know */ }
  return { ok: r.ok, data };
}
// ---- the session row -------------------------------------------------------
//
// One row per session carrying its whole life, replacing three lists that showed
// the same sessions and disagreed. Everything below decides *what the row says*;
// none of it decides liveness. `observed`, `blocked`, `activity` and the distill
// state all arrive already reduced, and the row prints them.

/**
 * Seconds → `0:42`, `6h47m`, `6d 2h`.
 *
 * The precision tapers because the digits stop being read. Four significant figures
 * on a six-day stall is false precision on a number nobody consumes that way, and it
 * crowds out the magnitude, which is the part that matters at that scale.
 */
function fmtDur(s) {
  s = Math.max(0, Math.floor(s || 0));
  if (s < 3600) return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  if (s < 86400) {
    return `${Math.floor(s / 3600)}h${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}m`;
  }
  return `${Math.floor(s / 86400)}d ${Math.floor((s % 86400) / 3600)}h`;
}

/** Epoch seconds → `18:38`. The identity line's clock is absolute on purpose: it
 *  is stable across polls, so rows do not reflow every second, and it is how a
 *  person recalls a session ("the one from this morning"). */
function fmtOpened(epoch) {
  if (!epoch) return "";
  const d = new Date(epoch * 1000);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

// ---- The prompt cache's clock (designer, frames 15–16) ----
// The server reads the clock out of the transcript and serves `cache` as
// {expires_at, ttl, tokens}, or null while a turn runs and wherever there is nothing to
// read; the minutes left are worked out here against this device's clock, at draw
// time. Minutes are floored, so the words change once a minute. Ten minutes or less is
// the expiring band (`--pending`), which a 5-minute cache is in from its start. An
// expired cache is `--muted` on the read view's line, where it stays until the next
// send and raises no alarm, and nothing on a roster row: a row with no clock has
// expired or compacted, both inert, and opening the session says which. Never money:
// tokens, rounded to k.

/** The clock's state for `cache` at `now` (epoch seconds), or null for no cache. */
function cacheClock(cache, now) {
  if (!cache || cache.expires_at == null) return null;
  const left = cache.expires_at - now;
  const mins = Math.floor(Math.abs(left) / 60);
  return {
    left, mins, expired: left <= 0,
    soon: left > 0 && left <= 600,
    span: mins < 1 ? "under a minute" : `${mins} min`,
    frac: left > 0 && cache.ttl ? Math.min(1, left / cache.ttl) : 0,
  };
}

/** How long ago a cache expired, as its line says it: "18 min" under an hour, whole
 *  hours under a day ("3 h"), whole days after ("2 d"); "under a minute" first. */
function agoSpan(sec) {
  const s = Math.max(0, sec);
  if (s < 60) return "under a minute";
  if (s < 3600) return `${Math.floor(s / 60)} min`;
  if (s < 86400) return `${Math.floor(s / 3600)} h`;
  return `${Math.floor(s / 86400)} d`;
}

/** The expiry as the line's clock says it: `21:52` on the day it is read, and the
 *  weekday before it on an earlier day, `Fri 21:52`. No date. */
function expiryClock(epoch, now) {
  const at = new Date(epoch * 1000), today = new Date(now * 1000);
  const same = at.toDateString() === today.toDateString();
  const day = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][at.getDay()];
  return (same ? "" : `${day} `) + fmtOpened(epoch);
}

/** `94k`: a token count as the cache line says it. */
function fmtTokens(n) {
  return n >= 1000 ? `${Math.round(n / 1000)}k` : String(Math.max(0, Math.round(n || 0)));
}

/** A roster row's cache words and tone (frame 16), or text "" for none: no cache,
 *  or one that has expired. */
function cacheWords(cache, now) {
  const c = cacheClock(cache, now);
  if (!c) return { text: "", tone: "" };
  if (c.expired) return { text: "", tone: "" };
  return { text: c.mins < 1 ? "cache under 1 min" : `cache ${c.mins} min`,
           tone: c.soon ? "pending" : "muted" };
}

/** The read view's cache line (frames 15, 15b, 15c): its first line, the clock at the
 *  right, the second line ("" for none), the tone and the bar's fill (0 to 1). */
function cacheLineWords(cache, now) {
  const c = cacheClock(cache, now);
  if (!c) return null;
  const at = expiryClock(cache.expires_at, now);
  const size = fmtTokens(cache.tokens);
  if (c.expired) {
    return { head: `cache expired ${agoSpan(-c.left)} ago`, clock: `at ${at}`,
             second: `the next message re-reads up to ${size} tokens`, tone: "muted", frac: 0 };
  }
  if (c.soon) {
    return { head: `cache expires in ${c.span}`, clock: `until ${at}`,
             second: `after that, a message re-reads up to ${size} tokens`,
             tone: "pending", frac: c.frac };
  }
  return { head: `cache warm · ${c.span} left`, clock: `until ${at}`, second: "",
           tone: "muted", frac: c.frac };
}

/**
 * What the row's state slot says, or the band that replaces it.
 *
 * Returns `{ text, pill, mono, band, detail, truncated, elapsed }`. `band` is set
 * only for the three terminal states — work lost or possibly lost, nothing further
 * happening without the operator — and a banded row loses the slot entirely rather
 * than colouring a word in it. That structural difference is the whole reason the
 * loud channel stays rare enough to be worth reading.
 *
 * `mono: false` marks a non-observation — the console saying it cannot see, rather
 * than reporting what it saw. It renders sans italic and dimmed so it cannot be
 * mistaken for a state that was actually read.
 *
 * Order matters and is the design's, not this function's convenience: terminal, then
 * an operator-initiated operation in flight, then distillation, then the one state
 * that cannot resolve without a human, then the admission that we cannot see, and
 * only then the ordinary word.
 */
function rowState(w, d, now, graceS) {
  const band = (text, rec) => ({
    text: "", band: text, mono: true,
    detail: (rec && rec.detail) || "", truncated: !!(rec && rec.detail_truncated),
  });
  const slot = (text, opts) => Object.assign(
    { text, band: "", mono: true, detail: "", truncated: false }, opts || {});

  // Terminal. A record outliving its window is the steady state, not an edge case,
  // so these are reachable with no `w` at all.
  if (d && d.state === "unknown") {
    const how = d.op === "recycle" ? "restarted" : d.op === "close" ? "closed" : "killed";
    return band(`never distilled — window was ${how}, SessionEnd never ran`, d);
  }
  if (d && d.state === "error") return band("distillation failed", d);
  // Same channel as a failure, deliberately not the same sentence: a failed
  // extraction has a traceback to act on and an abandoned one has nothing, so the
  // remedies differ and the wording should not pretend otherwise.
  // No detail line: the reason is structural and identical every time, so it would
  // be the same sentence on every such row, and the band already carries it.
  if (d && d.state === "abandoned") {
    return band(`distillation abandoned — nothing has moved in ${fmtDur(d.age)}`, null);
  }

  // A worker that leaks its flag crosses the deadline on its own and says so,
  // instead of reading `restarting` forever. No new detection needed: a served
  // grace and a start stamp are sufficient.
  const op = w && w.recycling ? "recycling" : w && w.closing ? "closing" : "";
  if (op && graceS && now - w[op] > graceS) {
    return Object.assign(
      band(`restart exceeded ${graceS}s grace — the window may be gone`, null),
      { elapsed: fmtDur(now - w[op]) });
  }

  // The tone is reinforcement and never the carrier: every one of these is a word
  // first, and the word alone is complete. It is set here beside the sentence that
  // earns it rather than derived in the renderer, so a state cannot acquire a colour
  // without someone writing down which state it is.
  if (op === "recycling") {
    return slot(`restarting ${fmtDur(now - w.recycling)}`, { tone: "warn" });
  }
  if (op === "closing") return slot(`closing ${fmtDur(now - w.closing)}`, { tone: "warn" });

  // `age` is precomputed server-side; stalled keeps steady geometry because it is
  // past the stall clock but has not failed and may still complete. The two are one
  // sentence apart, so they are also one tone apart — the `· stalled` clause is what
  // says it, and the colour only agrees with it.
  if (d && d.state === "active") {
    return slot(`distilling ${fmtDur(d.age)}`, { tone: "ok" });
  }
  if (d && d.state === "stalled") {
    return slot(`distilling ${fmtDur(d.age)} · stalled`, { tone: "stalled" });
  }

  if (!w) return slot("");

  // Ranked above every liveness word, because the console *knows* why it cannot read
  // a descriptor here. Drawing `not in reach` over a window that has ended would
  // claim a blindness it does not have, and a stale `waiting` would be worse still —
  // asking the operator to answer a prompt that no longer exists.
  //
  // `ended`, not the field's own word: a session that exited is not a failure and
  // must not read as one. It gets no band either — the band is for work lost or
  // possibly lost, and a window being gone does not mean anything was. When work
  // *was* lost, the distill record says so and bands this same row above.
  if (w.dead) return slot("ended");

  // The state with no cost ceiling. The duration is the finding, not the pill:
  // a row that needs a human is otherwise indistinguishable from ones that do not.
  if (w.blocked) {
    return slot(w.blocked_since ? `stopped ${fmtDur(now - w.blocked_since)} ago` : "",
                { pill: "needs you", tone: "blocked" });
  }
  // A terminal, not a session: there is no descriptor to observe and there never
  // will be one, so `not in reach` below would report a blindness that is really an
  // absence. What a shell has instead is its foreground command, which is a state
  // that was genuinely read — `bash` at a prompt, `htop` while one is running.
  // Ranked under `dead` and the in-flight operations, which are true of any window,
  // and above every liveness word, none of which is true of this one.
  if (w.shell) return slot(w.command || "shell");
  // Branch on `observed` first: `blocked === null` is "we cannot know", which is not
  // the same claim as "not stuck" and must not render as one.
  if (!w.observed) return slot("not in reach", { mono: false });

  // The server composed the word and decided which states carry a clock. The elapsed
  // is drawn iff the stamp is present — never by reading the word back.
  if (w.activity) {
    return slot(w.activity + (w.activity_since ? ` ${fmtDur(now - w.activity_since)}` : ""));
  }
  return slot("");
}

/**
 * The operator's home directory, read back off the server's own `~`-relative form.
 *
 * The client is never told `$HOME`, and the group header needs it: a header carries
 * a repository path, and `/home/op/code/thalamus` is the same fact as
 * `~/code/thalamus` at twice the width. `cwd` and `cwd_short` are one path
 * tildified and not, so the prefix the server stripped is recoverable from any live
 * window. Underivable — no live window, or a roster rooted outside home — leaves the
 * headers absolute, which is long but true.
 */
function homePrefix(windows) {
  for (const w of windows || []) {
    const abs = w.cwd || "", short = w.cwd_short || "";
    if (!abs || !short || short[0] !== "~") continue;
    return short === "~" ? abs : abs.slice(0, abs.length - short.length + 1);
  }
  return "";
}

/** `/home/op/code/thalamus` → `~/code/thalamus`, given the prefix to strip. */
function tildePath(path, home) {
  const p = String(path || "");
  if (!home || !p) return p;
  if (p === home) return "~";
  return p.startsWith(home + "/") ? "~" + p.slice(home.length) : p;
}

/**
 * Sessions grouped for display, newest-active first within each group.
 *
 * Grouping is a render choice, not a schema commitment — the row carries both keys,
 * so undoing this costs a rerender rather than a migration. The key is `project`,
 * else `repo_root`, else the trailing no-project group: name first because it is the
 * only field that can unite a worktree with its checkout, and the fallback order is
 * chosen for its failure direction. Splitting one project across two headers is a
 * missing relation that shows itself; merging two projects asserts a relation that
 * does not hold and looks exactly like a correct one.
 *
 * A cwd is never a grouping key. Deriving a project from a directory string would
 * group `~/code/thalamus` and `~/code/thalamus/lab` as two, and a guessed hierarchy
 * is worse than none because it is indistinguishable from a real one.
 */
function groupSessions(windows, distill) {
  // The group key shells sort under — a literal no project can produce, since a
  // project name cannot contain a NUL. Local because the tests lift this function
  // out of the file by name and evaluate it alone: a module-scope constant it closed
  // over would be undefined there, and on a branch nothing exercised yet the hole
  // would sit latent until a shell row first reached it.
  const SHELL_GROUP = "\u0000shell";
  const byId = new Map();
  for (const d of distill || []) byId.set(d.session, d);

  const rows = [];
  for (const w of windows || []) {
    // The full id first; a record made before records were keyed on it names only
    // the first eight characters.
    const full = w.session_id || "";
    const key = byId.has(full) ? full : full.slice(0, 8);
    const d = (key && byId.get(key)) || null;
    if (d) byId.delete(key);
    rows.push({ w, d });
  }
  // Whatever is left belongs to a window that is already gone. It renders from the
  // record alone, which is why the record carries its own identity.
  for (const d of byId.values()) rows.push({ w: null, d });

  const home = homePrefix(windows);
  const groups = new Map();
  for (const r of rows) {
    const src = r.w || r.d || {};
    const project = src.project || "";
    const repoRoot = src.repo_root || "";
    // A shell is not a session and has no project to be grouped by. Left to the
    // fallback it would land in the no-project group, whose header states a reason —
    // "these sessions started before the ledger carried one" — that is false about a
    // window the ledger was never going to carry. Its own group states the truth
    // once, at the header, instead of implying a wrong one per row.
    const shell = !!src.shell;
    const key = shell ? SHELL_GROUP : (project || repoRoot || "");
    if (!groups.has(key)) {
      groups.set(key, {
        key, rows: [], repoRoot: shell ? "" : repoRoot, shell,
        // B2 heads the group with the path, not the basename. The row never repeats
        // it, so the header is the only place the operator learns where a session is
        // rooted, and two checkouts of one project stop reading as the same group.
        //
        // The path is `repo_root` — a launch fact, and the same field
        // `annotateCollisions` compares each row against, so the header and the
        // rows' "this copy differs" marks cannot disagree about which root is the
        // group's. A *cwd* cannot head a group even though it reads like the same
        // thing: it is live, so a session that cds into a worktree or a subdirectory
        // renames the header of a group whose membership never changed. The project
        // name is the fallback for a record that outlived the window that knew its
        // path.
        label: shell ? "shells" : (tildePath(repoRoot, home) || project),
        // `known` is a claim about a project, and a shell group makes none — it is
        // named, which is a different thing, and `shell` is what says so.
        known: !shell && !!key,
      });
    }
    groups.get(key).rows.push(r);
  }

  const out = Array.from(groups.values());
  for (const g of out) annotateCollisions(g.rows, g.repoRoot);
  // The no-project group trails, and is self-liquidating: every restarted session
  // leaves it, and when it empties it disappears. Shells trail even that: they are
  // the only group that is not sessions at all, so they are the one an operator
  // scanning the roster for work should reach last.
  const rank = (g) => (g.shell ? 2 : g.known ? 0 : 1);
  out.sort((a, b) => rank(a) - rank(b) || a.label.localeCompare(b.label));
  return out;
}

/**
 * Mark the rows a group cannot tell apart, and the ones whose copy differs.
 *
 * Grouping fixes the header, not the row: several windows can be the same scope in
 * the same checkout and stay byte-identical under it. `name` plus the absolute open
 * time separates most of them; ledger stamps are 1-second resolution and roster sync
 * spawns in a burst, so when even that collides — and only then — the rows show
 * `#index`. `session_id` is the join key and never a label; it identifies
 * nothing to a human.
 */
function annotateCollisions(rows, groupRoot) {
  const seen = new Map();
  for (const r of rows) {
    const src = r.w || r.d || {};
    const k = `${src.scope || src.name || ""}|${fmtOpened(src.started || src.updated)}`;
    seen.set(k, (seen.get(k) || 0) + 1);
    r._k = k;
  }
  for (const r of rows) {
    const src = r.w || r.d || {};
    r.showIndex = seen.get(r._k) > 1 && r.w && typeof r.w.index === "number";
    // The group answers which project; the row answers which copy.
    r.showCwd = !!(src.repo_root && groupRoot && src.repo_root !== groupRoot);
    delete r._k;
  }
  return rows;
}

/**
 * Draw the roster: one row per session, grouped.
 *
 * Rebuilt only when the rendered content actually changes. At a 1.2 s poll a blind
 * rebuild would restart every animation and drop any open row on the floor; the
 * signature below is the same guard the distillation list already uses, widened to
 * the fields a row draws.
 */
function renderRoster(windows, distill, now, graceS) {
  lastDistill = distill;
  lastGrace = graceS;
  const groups = groupSessions(windows, distill);
  const sig = JSON.stringify(groups.map((g) => [g.key, g.rows.map((r) => {
    const s = rowState(r.w, r.d, now, graceS);
    // The cache's words are in the signature so the minute they change redraws the row.
    return [r.w && r.w.index, s.text, s.band, s.pill, r.showIndex, r.showCwd,
            cacheWords(r.w && r.w.cache, now).text];
  })]));
  if (sig === rosterSig) return;
  rosterSig = sig;

  els.roster.innerHTML = "";
  if (!groups.length) {
    const empty = document.createElement("p");
    empty.className = "roster-empty";
    empty.textContent = "no sessions";
    els.roster.appendChild(empty);
    return;
  }
  els.roster.appendChild(rosterSummary(groups, now, graceS));
  for (const g of groups) {
    els.roster.appendChild(groupHeader(g));
    for (const r of g.rows) els.roster.appendChild(sessionRow(r, now, graceS));
  }
}

/**
 * B2's sheet header: what the roster is, and what it adds up to.
 *
 * The count of sessions needing a human is the one number worth carrying above the
 * fold, because it is the only one that is a demand. It is derived the same way the
 * row is — from the presence of a pill, never by re-deciding the state here — so the
 * summary and the rows beneath it cannot disagree about how many there are.
 */
function rosterSummary(groups, now, graceS) {
  const head = document.createElement("div");
  head.className = "rsum";

  const grab = document.createElement("span");
  grab.className = "rsum-grab";
  head.appendChild(grab);

  const label = document.createElement("span");
  label.className = "rsum-label";
  label.textContent = "SESSIONS";
  head.appendChild(label);

  let sessions = 0, needs = 0;
  for (const g of groups) {
    for (const r of g.rows) {
      sessions++;
      if (rowState(r.w, r.d, now, graceS).pill) needs++;
    }
  }
  const bits = [String(sessions)];
  if (groups.length > 1) bits.push(`${groups.length} projects`);
  if (needs) bits.push(`${needs} needs you`);

  const tally = document.createElement("span");
  tally.className = "rsum-tally";
  tally.textContent = bits.join(" · ");
  head.appendChild(tally);
  return head;
}

function groupHeader(g) {
  const head = document.createElement("div");
  // `shells` is a name we chose, not a fact we failed to read, so it keeps the
  // ordinary voice even though it heads a group with no project. It still needs the
  // room the second line takes, which is why that is a class of its own.
  head.className = "grp" + (g.known || g.shell ? "" : " unknown") + (g.shell ? " shells" : "");
  const name = document.createElement("span");
  name.className = "grp-name";
  // "we were not told" is not a project name and must not sit in the same voice as
  // one, so it takes the non-observation treatment the row uses for the same reason.
  name.textContent = g.known || g.shell ? g.label : "no project recorded";
  head.appendChild(name);
  const n = document.createElement("span");
  n.className = "grp-n";
  n.textContent = String(g.rows.length);
  head.appendChild(n);
  if (!g.known) {
    const why = document.createElement("span");
    why.className = "grp-why";
    why.textContent = g.shell
      ? "terminals — no agent, no memory, nothing to distil"
      : "these sessions started before the ledger carried one";
    head.appendChild(why);
  }
  return head;
}

function sessionRow(r, now, graceS) {
  const w = r.w, d = r.d;
  const src = w || d || {};
  const st = rowState(w, d, now, graceS);

  const row = document.createElement("div");
  const open = !!w && w.index === openRow;
  // The pill's presence is what tints the qualifier lane, so the two channels cannot
  // disagree: B2 draws the demand twice, as the filled pill and as the red lane under
  // it, and neither is the sole carrier — the words say it in both places.
  row.className = "srow" + (st.band ? " terminal" : "") + (open ? " open" : "")
    + (st.pill ? " needs" : "");
  row.style.setProperty("--tab", w ? hueOf(w) : "var(--faint)");
  if (w) {
    row.tabIndex = 0;
    row.setAttribute("role", "button");
    row.addEventListener("click", () => openSession(w.index));
  }

  const line1 = document.createElement("div");
  line1.className = "srow-1";
  const nm = document.createElement("span");
  nm.className = "srow-name";
  fillName(nm, src.name || src.scope || "?", 5);
  line1.appendChild(nm);

  if (st.pill) {
    const pill = document.createElement("span");
    pill.className = "srow-pill";
    pill.textContent = st.pill;
    line1.appendChild(pill);
  }
  // On a row with the pill, the slot's words (how long it has been stopped) go to
  // line 2 rather than line 1: the name is what the operator acts on and the pill is
  // the signal, so at a phone's width they keep line 1 and the duration gives way.
  // At every width, so a blocked row looks the same wherever it is drawn.
  let slotEl = null;
  if (!st.band) {
    slotEl = document.createElement("span");
    // The typeface is the claim: a state that was read is monospace, and the console
    // saying it cannot see is not. The distinction survives greyscale. The tone is a
    // second and weaker channel laid over it — the word is what carries the state,
    // and every one of these reads complete with the colour removed.
    slotEl.className = "srow-slot" + (st.mono ? "" : " unseen")
      + (st.tone ? ` t-${st.tone}` : "");
    slotEl.textContent = st.text;
    if (!st.pill) line1.appendChild(slotEl);
  }
  row.appendChild(line1);

  const line2 = document.createElement("div");
  line2.className = "srow-2";
  // Everything true of a row that is not its state, with one exception: on a row with
  // the pill, how long it has been stopped leads this line (see the slot above).
  const bits = [];
  // Only a window knows when it opened. A record's `updated` is when its
  // distillation last moved, which is not the same fact and must not borrow the
  // same word — the row would be asserting a start time nobody recorded. A record
  // that outlived its window identifies itself by directory instead, and its timing
  // is already in the slot or the band.
  // Qualifier order is the spec's, not this file's convenience: `viewing` first
  // (§4.1b — "a line-2 qualifier, first in that lane"), then `old posture`,
  // `anchor`, `cwd_label`, and `#index` last since it appears on collision only
  // (§3). The lane reads most-about-you to least, so the fact the operator is
  // standing in comes before the facts about the window's configuration.
  //
  // `◈ room` is not in §3's enumeration — the spec predates the room badge on the
  // row. Placed after the enumerated set rather than inside it, so the spec's own
  // order stays readable against this code and a later ruling can slot it without
  // disturbing anything above.
  if (w && w.started) bits.push(`opened ${fmtOpened(w.started)}`);
  else if (d && d.dir) bits.push(d.dir);
  if (w && w.index === activeIdx) bits.push("viewing");
  if (w && w.policy_stale) bits.push("old posture");
  if (w && w.anchor) bits.push("anchor");
  if (r.showCwd && src.cwd_label) bits.push(src.cwd_label);
  if (r.showIndex) bits.push(`#${w.index}`);
  if (w && w.room) bits.push(`◈ ${w.room}`);
  line2.textContent = "";
  // The qualifiers take the ellipsis; the cache, at the right, never truncates.
  const quals = document.createElement("span");
  quals.className = "srow-quals";
  if (st.pill && slotEl && st.text) {
    quals.appendChild(slotEl);
    if (bits.length) quals.appendChild(document.createTextNode(" · "));
  }
  quals.appendChild(document.createTextNode(bits.join(" · ")));
  line2.appendChild(quals);
  // The prompt cache's clock (frame 16), stacked under the state slot as one column:
  // its right edge on the slot's, keeping the expander's lane. It keeps its own
  // colour on a row that needs you: the red belongs to the qualifiers' lane. The
  // server serves no cache on a row it must not show one on (a running turn, a shell, ended,
  // no window, a harness with no usage, no assistant turn yet).
  const cw = cacheWords(w && w.cache, now);
  if (cw.text) {
    const cache = document.createElement("span");
    cache.className = `srow-cache t-${cw.tone}`;
    cache.textContent = cw.text;
    line2.appendChild(cache);
  }
  row.appendChild(line2);

  if (st.band) row.appendChild(terminalBand(r, st));
  if (w) {
    // Opening the row is the operator expressing intent about this session, and that
    // discontinuity is what guards the controls — not distance from the thumb, which
    // was never the measured rule (Parhi is significant for size, not for location).
    const more = document.createElement("button");
    more.type = "button";
    more.className = "srow-more";
    more.textContent = open ? "▾" : "⋯";
    more.setAttribute("aria-expanded", String(open));
    more.setAttribute("aria-label", `Controls for ${w.name}`);
    more.addEventListener("click", (e) => {
      e.stopPropagation();
      openRow = open ? null : w.index;
      rosterSig = "";               // the open row is not in the payload; force a redraw
      // Opening the row is the demand §5.1 sizes the design around: mode rides on
      // `/api/read`, which resolves one window, and never on the poll. The fetch is
      // fired here rather than inside the renderer on purpose — §8 makes a row
      // renderer that grew its own fetch a design violation, and the renderer stays
      // handed data.
      if (openRow !== null) fetchMode(openRow);
      renderRoster(windows, lastDistill, Date.now() / 1000, lastGrace);
    });
    line1.appendChild(more);
    if (open) {
      // A shell has no permission mode, and no transcript for one to be read from:
      // the block would say `cannot read this session's mode` about a window that is
      // not a session, which reads as a fault instead of an absence.
      if (!w.shell) row.appendChild(modeControl(w));
      row.appendChild(rowControls(w));
    }
  }
  return row;
}

// ---- §5. Permission mode, in the opened row --------------------------------
//
// Mode is a standing setting, so §5.1 keeps it off the poll — carrying it would cost
// +63% steady state across nine windows on a phone — and makes it something you look
// at when you open the row. Only the opened row draws it: `pending` is ordinary right
// after a spawn, and drawing it on every fresh row would build exactly the constant
// channel §4.2 exists to avoid.
//
// **The segmented picker §5.2 specifies is not built, and the reason is a measurement
// rather than a shortcut.** The picker walks to a chosen mode by pressing `BTab` k
// times, which needs the ladder's membership and its order. Both are contradicted by
// the transcripts on this box: the spec's ladder is `manual｜acceptEdits｜auto`, and
// across 3,563 permission-mode records `manual` occurs zero times while `default`
// occurs 2,255, `dontAsk` 194 and `plan` once. A `manual` segment could never confirm,
// and two real modes have no segment at all. The order is not recoverable either —
// `default` is followed by both `auto` and `plan`, `auto` by both `acceptEdits` and
// `default`, because most records are launch-time sets rather than keypresses. So k is
// not computable from anything we hold. This is open question §1.4 for the designer.
//
// What ships is §5.2's own degraded branch, which is honest under that uncertainty: a
// single control that advances one step, "which is exactly what the hardware does".
const MODE_POLLS = 5;      // readback attempts before we admit we cannot confirm
const MODE_POLL_MS = 700;  // ~3.5s total — a keypress reaches tmux far inside that
// The ladder B3's picker walks, in the order the segments are drawn. It is the
// harness's cycle order, so a segment's distance from the current mode is the number
// of BTab presses that reach it — this array is the only thing that makes the picker
// possible, and a mode not on it degrades the control rather than guessing a
// position. Not every mode a transcript can record appears here; a reading we cannot
// place is drawn as one, never as a segment.
const MODE_LADDER = ["manual", "acceptEdits", "auto"];
// Past any real `seq`, so `/api/read` returns its envelope without the 60-item cold
// open. The mode is a field on that response; the transcript is not what we asked for.
const MODE_SINCE = Number.MAX_SAFE_INTEGER;

// idx -> { read, mode, phase, before, polls, sid }
// phase: "loading" | "idle" | "awaiting" | "unconfirmed"
const modeState = new Map();

function modeStateFor(idx) {
  let st = modeState.get(idx);
  if (!st) {
    st = { read: "", mode: "", phase: "loading", before: "", polls: 0, sid: null };
    modeState.set(idx, st);
  }
  return st;
}

/**
 * Forget what we knew about a window whose session was replaced.
 *
 * A recycle or a `/clear` mints a new session in the same window, and mode is a
 * property of the session rather than of the pane. Keeping the old value would draw a
 * confident reading of a process that no longer exists — the same reason `pollRead`
 * drops its whole feed on a session-id change, one field smaller.
 */
function forgetModeIfReplaced(idx, sid) {
  const st = modeState.get(idx);
  if (st && st.sid && sid && st.sid !== sid) modeState.delete(idx);
}

async function fetchMode(idx) {
  const w = windows.find((x) => x.index === idx);
  if (w) forgetModeIfReplaced(idx, w.session_id);
  const st = modeStateFor(idx);
  if (w) st.sid = w.session_id || st.sid;
  try {
    const r = await req(`api/read?index=${idx}&since=${MODE_SINCE}`, { cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    const d = await r.json();
    // One contracted field (§1), with the older shape behind it: before
    // `permission_mode_read` existed the same four facts were carried by
    // `available` plus `reason`, so a server that predates the field still answers
    // rather than reporting every session unreadable.
    st.read = d.permission_mode_read || (d.available ? "ok" : (d.reason || "unresolved"));
    st.mode = d.available ? (d.permission_mode || "") : "";
  } catch (e) {
    st.read = "unresolved";
    st.mode = "";
  }
  if (st.phase === "loading") st.phase = "idle";
  repaintRoster();
}

function repaintRoster() {
  rosterSig = "";   // mode is not in the poll payload, so the signature cannot see it
  renderRoster(windows, lastDistill, Date.now() / 1000, lastGrace);
}

/**
 * Advance `steps` positions and then watch for the readback.
 *
 * The act is not finished when the key is sent (§5.2). `BTab` cycles the mode in the
 * terminal, and the only evidence it landed is the session writing a permission-mode
 * record we can read back. Until that arrives the control says so rather than
 * claiming the change.
 *
 * `steps` is how the picker reaches a segment that is not adjacent: the key has no
 * random access, so distance is walked. It is sent as one `count` rather than as N
 * requests — the server already clamps repeat, and N round trips would interleave
 * with the readback poll and race it.
 */
async function cycleMode(idx, steps = 1) {
  const st = modeStateFor(idx);
  if (st.phase === "awaiting") return;
  st.before = st.mode;
  st.phase = "awaiting";
  st.polls = 0;
  repaintRoster();
  await post("api/key", { index: idx, key: "shift-tab", count: steps });
  const tick = async () => {
    // Bail if this state object is no longer the window's — a recycle drops it, and a
    // loop still writing into the orphan would resolve a readback for a session that
    // has been replaced.
    if (modeState.get(idx) !== st) return;
    if (st.phase !== "awaiting") return;      // the row closed, or a newer press won
    st.polls++;
    await fetchMode(idx);
    if (st.phase !== "awaiting") return;
    if (st.read !== "ok") { st.phase = "idle"; repaintRoster(); return; }
    // A readback that moved is a confirmation, wherever it landed. The step is the
    // hardware's to choose; ours was only to ask for one.
    if (st.mode && st.mode !== st.before) { st.phase = "idle"; repaintRoster(); return; }
    if (st.polls >= MODE_POLLS) { st.phase = "unconfirmed"; repaintRoster(); return; }
    setTimeout(tick, MODE_POLL_MS);
  };
  setTimeout(tick, MODE_POLL_MS);
}

/**
 * What the opened row says about this session's permission mode.
 *
 * Three things it must never do. It must not render a mode it was not given — `""`
 * means no such record exists and is never `manual` (§1), so absence is drawn as an
 * absence in the voice §3.4 uses for one. It must not confuse "no record exists" with
 * "we could not read this session", which is the whole reason `permission_mode_read`
 * is a separate field. And it must not report the press as done before the readback,
 * because the key cycles blind and a control that lies about that is the problem §5.2
 * was written to solve.
 */
function modeControl(w) {
  const st = modeStateFor(w.index);
  const box = document.createElement("div");
  box.className = "srow-mode";

  const label = document.createElement("span");
  label.className = "mode-label";
  box.appendChild(label);

  if (st.phase === "loading") {
    label.textContent = "reading mode…";
    label.classList.add("unseen");
    return box;
  }
  if (st.read !== "ok") {
    // Only ever here, never on the collapsed row: the instrument's confidence in a
    // state is not itself a state (§5.2).
    label.textContent = `cannot read this session's mode (${st.read})`;
    label.classList.add("unseen");
    return box;
  }

  label.textContent = "PERMISSION MODE";
  label.classList.add("mode-head");

  // B3 draws a segmented picker; J states why it cannot always be one. The keycap
  // sends BTab, which *advances one step* — it does not set. Random access is only
  // available when we know where the ladder currently is, because the number of
  // presses is the distance from here to there. So the control is state-dependent:
  // a picker when the mode was read, and the single step the hardware actually
  // offers when it was not. The degraded branch is the same one §5.2 prescribes.
  const at = MODE_LADDER.indexOf(st.mode);
  if (at < 0) {
    const why = document.createElement("span");
    why.className = "mode-label unseen";
    // `""` means no such record exists and is never `manual` (§1); a mode off the
    // ladder is a real reading we cannot place, and neither is drawn as a position.
    why.textContent = st.mode
      ? `mode ${st.mode} — not on the ladder this control walks`
      : "no mode recorded";
    box.appendChild(why);
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "mode-cycle" + (st.phase === "awaiting" ? " awaiting" : "");
    btn.textContent = st.phase === "awaiting" ? "awaiting readback" : "cycle mode";
    btn.disabled = st.phase === "awaiting";
    btn.addEventListener("click", (e) => { e.stopPropagation(); cycleMode(w.index); });
    box.appendChild(btn);
    return modeNote(box, st);
  }

  const seg = document.createElement("div");
  seg.className = "mode-seg";
  seg.setAttribute("role", "group");
  seg.setAttribute("aria-label", "Permission mode");
  MODE_LADDER.forEach((name, i) => {
    const b = document.createElement("button");
    b.type = "button";
    const on = i === at;
    // Selection is carried by the fill, the ink and `aria-pressed` together — the
    // fill alone would be one channel, and this row has to read in greyscale.
    b.className = "mode-chip" + (on ? " on" : "");
    b.textContent = name;
    b.setAttribute("aria-pressed", String(on));
    b.disabled = st.phase === "awaiting";
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      // The distance, not the destination: k presses forward around the ladder.
      const k = (i - at + MODE_LADDER.length) % MODE_LADDER.length;
      if (k) cycleMode(w.index, k);
    });
    seg.appendChild(b);
  });
  box.appendChild(seg);
  return modeNote(box, st);
}

/** The readback's own voice, appended to whichever control was drawn. */
function modeNote(box, st) {
  if (st.phase === "awaiting") {
    const note = document.createElement("span");
    note.className = "mode-note";
    note.textContent = "awaiting readback";
    box.appendChild(note);
  }
  if (st.phase === "unconfirmed") {
    const note = document.createElement("span");
    note.className = "mode-note";
    note.textContent = "could not confirm — mode unchanged on screen?";
    box.appendChild(note);
  }
  return box;
}

/**
 * The destructive controls, revealed only on an opened row.
 *
 * Equal size, and differentiated by outline rather than by silhouette: shipping the
 * more final action as the smaller target is how this surface used to be, and a
 * control that looks like the safe one beside it is the one that gets hit by
 * accident. The separation is the measured fix — 4 mm took unintended taps from
 * 5.2% to 0% at no cost in time.
 */
function rowControls(w) {
  const strip = document.createElement("div");
  strip.className = "srow-acts";
  const inFlight = !!w.recycling || !!w.closing;

  const restart = document.createElement("button");
  restart.type = "button";
  restart.className = "srow-act";
  restart.textContent = w.dead ? "revive" : "restart";
  restart.disabled = inFlight;
  restart.addEventListener("click", (e) => { e.stopPropagation(); recycle(w); });
  strip.appendChild(restart);

  // The anchor is the console's own reference window and the one it must never close.
  if (!w.anchor) {
    const close = document.createElement("button");
    close.type = "button";
    close.className = "srow-act final";
    close.textContent = "close";
    close.disabled = inFlight;
    close.addEventListener("click", (e) => { e.stopPropagation(); closeWin(w); });
    strip.appendChild(close);
  }
  return strip;
}

/**
 * The full-width band a terminal row gains in place of its state slot.
 *
 * Height is the salience channel — detectable without reading, and it survives
 * greyscale and colour blindness where a red word does not. No motion: it is the
 * channel that habituates fastest and nothing measured recommends it here.
 */
function terminalBand(r, st) {
  const band = document.createElement("div");
  band.className = "srow-band";
  // The sentence and its control share a line; the detail, which can run long, gets
  // the full width beneath. Otherwise the control wraps alone and the band grows
  // tall on empty space, spending the height that is supposed to be the signal.
  const top = document.createElement("div");
  top.className = "band-top";
  const what = document.createElement("span");
  what.className = "band-what";
  what.textContent = st.band + (st.elapsed ? ` · ${st.elapsed}` : "");
  top.appendChild(what);
  band.appendChild(top);

  if (st.detail) {
    // Straight from the extract log, so it is set as text and never as markup.
    const detail = document.createElement("span");
    detail.className = "band-detail";
    detail.textContent = st.detail + (st.truncated ? " […]" : "");
    band.appendChild(detail);
  }
  // It will not leave on its own. If a killed-window row vanished on the next poll
  // the failure would evaporate and we would be back to two silences with extra
  // steps; it has to still be here hours later, when someone next looks.
  if (r.d) {
    const x = document.createElement("button");
    x.type = "button";
    x.className = "band-x";
    x.textContent = "dismiss";
    x.setAttribute("aria-label", `Dismiss ${r.d.session}`);
    x.addEventListener("click", (e) => { e.stopPropagation(); dismissDistill(r.d.session); });
    top.appendChild(x);
  }
  return band;
}

/**
 * The session a `?session=` link names, as {id, until}, or null. A session id is a UUID; the
 * link is matched whole so it can carry nothing else.
 */
function deepLinkTarget(search, nowMs, waitMs) {
  const m = /(?:^\?|&)session=([0-9a-f-]{8,64})(?:&|$)/.exec(search || "");
  return m ? { id: m[1], until: nowMs + waitMs } : null;
}

/** Roster → one session's mirror. The marker under the pane is the way back. */
function openSession(idx) {
  selectWindow(idx);
  setView("session");
}

function setView(v) {
  document.body.dataset.view = v;
  // On the roster the logo is the mark alone, not a control: nothing to go back to.
  const home = document.getElementById("roster-btn");
  home.tabIndex = v === "roster" ? -1 : 0;
  home.setAttribute("aria-hidden", v === "roster" ? "true" : "false");
  els.smark.hidden = v !== "session";
  if (v === "session") { scheduleFit(); renderMarker(); }
}

/**
 * The four facts the pane cannot carry, in the bar above the composer.
 *
 * The count is what earns the bar its height: it is the one roster fact that stays
 * true while you are reading something else, so it is the one worth the vertical
 * space on a surface where everything else is the session you already chose.
 *
 * It is derived from the roster's own grouping and the same pill the rows draw —
 * never counted separately here — so the marker and the list it summarises cannot
 * disagree about how many sessions there are or how many want you.
 */
function renderMarker() {
  const w = windows.find((x) => x.index === activeIdx);
  if (!w) { els.smark.hidden = true; return; }
  els.smark.hidden = document.body.dataset.view !== "session";
  els.smark.style.setProperty("--tab", hueOf(w));

  els.smarkName.textContent = w.name || "?";

  const groups = groupSessions(windows, lastDistill);
  const now = Date.now() / 1000;
  let sessions = 0, needs = 0;
  for (const g of groups) {
    for (const r of g.rows) {
      sessions++;
      if (rowState(r.w, r.d, now, lastGrace).pill) needs++;
    }
  }
  // The plural is the count's, not a fixed word: "1 sessions" reads as a bug in the
  // console rather than as one session.
  const bits = [];
  if (w.cwd_short) bits.push(w.cwd_short);
  bits.push(`${sessions} session${sessions === 1 ? "" : "s"}`);
  if (groups.length > 1) bits.push(`${groups.length} projects`);
  els.smarkWhere.textContent = bits.join(" · ");

  // Nothing blocked is drawn as nothing. A zero here would be a standing reassurance
  // that costs the same space as the demand it is standing in for.
  els.smarkPill.hidden = !needs;
  if (needs) els.smarkPill.textContent = `${needs} needs you`;

  els.smark.setAttribute(
    "aria-label",
    `${w.name} — back to all ${sessions} sessions` + (needs ? `, ${needs} needing you` : ""));
}

// Destructive-action prompts must name the directory too — "Restart homelab?" is
// ambiguous the moment the same expert runs in two projects, and the wrong answer
// ends a conversation.
const wlabel = (w) => (w.room ? `${w.room}-${w.name}` : w.name) +
  (w.cwd_label ? ` (${w.cwd_label})` : "");

async function recycle(w, quiet) {
  // Recycling the window you're conversing in ends that conversation. The console
  // can't know which window "you" are in beyond the one you're viewing, so the
  // viewed window gets the sharp warning.
  if (!quiet) {
    // A shell gets its own sentence because the agent one is false about it in every
    // clause: there is no conversation, no /exit, nothing distils, and the server
    // does not wait out a grace budget — the shell is killed and started again in
    // the same directory, now.
    const msg = w.shell
      ? `Restart ${wlabel(w)}? The shell is killed immediately — anything running in it stops — and a fresh one opens in the same directory.`
      : w.index === activeIdx
      ? `⚠ ${wlabel(w)} is the session you're viewing right now. Restarting ENDS the conversation in it — it /exits and distills cleanly, then respawns fresh. Restart anyway?`
      : `Restart ${wlabel(w)}? Sends /exit (distills), then respawns; force-kills only after 4 min.`;
    if (!confirm(msg)) return;
  }
  adminLog(`restart ${wlabel(w)} requested`);
  await postJson("api/recycle", { index: w.index });
  poll();
}
async function closeWin(w) {
  // Close = end the session and distill it (SessionEnd → thalamus extract), then the
  // window is removed. Same self-termination hazard as recycle for the viewed window.
  const msg = w.shell
    ? `Close ${wlabel(w)}? The window is removed immediately and anything running in it stops. Nothing is distilled — a shell has no memory.`
    : w.index === activeIdx
    ? `⚠ ${wlabel(w)} is the session you're viewing. Closing ENDS it — it /exits, distills to memory, and the tab disappears. Close it?`
    : `Close ${wlabel(w)}? Sends /exit (distills to memory), then removes the window. Force-kills only after 4 min.`;
  if (!confirm(msg)) return;
  adminLog(`close ${wlabel(w)} requested`);
  await postJson("api/close", { index: w.index });
  poll();
}

// ---- Spawn a session on demand ----
// Pick a scope (expert) + a directory; the server opens a detached pinned window via
// ---- Distillation widget ----
// A session's memory is written after its window is gone, by a detached process
// nothing else reports on. These rows are that process, made visible: one per
// session still distilling or finished badly. A clean finish is deliberately
// silent — the row simply stops appearing — so an empty list means "nothing owed",
// which is the state this is really here to let you confirm at a glance.

function shortAge(s) {
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  const h = Math.floor(s / 3600);
  return `${h}h ${Math.floor((s % 3600) / 60)}m`;
}

async function dismissDistill(session) {
  const { ok, data } = await postJson("api/distill-dismiss", { session });
  // A dismissal that did not take has to say so. The row is rebuilt off the next
  // poll either way, so a refusal that logged nothing reads as a control that does
  // nothing at all — and the operator's only remaining move is to stop trusting the
  // button, which is worse than the row it failed to clear.
  if (!ok || !data.ok) {
    adminLog(data.error || `dismiss ${session}: nothing on the server to clear`);
  }
  rosterSig = "";         // force a rebuild off the next poll's fresh list
  poll();
}

// `thalamus spawn`. Experts are no longer all booted at bring-up — only spawned when used.
let spawnOpts = null, spawnScope = null, spawnDir = null, selectNewestOnNextPoll = false;
// Which CLI the window runs. Chosen alongside the scope rather than derived from it,
// because the pair is what decides how much of an expert the session is: see
// `harnessCaveat`.
let spawnHarness = "claude";
// "" is solo — the ordinary roster. A room is chosen, or typed to make a new one:
// naming it IS creating it, since the launcher provisions the config dir on the way
// in. There is no separate create step to forget from a phone.
let spawnRoom = "";
// What the sheet opens. A session is an agent pinned to a scope; a shell is a plain
// terminal — tmux's login shell in a directory, with no scope, no harness, no room
// and no memory. They share the directory picker and nothing else, which is why this
// is one sheet with a kind rather than two sheets.
let spawnKind = "session";

// The kinds this server can actually open. A shell is offered only when the server
// says so: `static/` is served off disk while server.py is whatever the last restart
// loaded, so a client newer than its server is the normal state for a while after
// every edit — and a chip whose POST would 404 is a button that does nothing, which
// is the failure this console is least able to explain on a phone.
function spawnKindChoices(opts) {
  return opts && opts.shell ? ["session", "shell"] : ["session"];
}

// A chosen kind the server no longer offers falls back, for the same reason
// `pickHarness` does: the alternative is a lit chip whose spawn is refused.
function pickKind(opts, chosen) {
  const kinds = spawnKindChoices(opts);
  return kinds.includes(chosen) ? chosen : kinds[0];
}

// What each kind needs before it can be opened. A shell needs only somewhere to
// stand; a session needs the expert it is pinned to as well.
function spawnReady(kind, scope, dir) {
  return kind === "shell" ? !!dir : !!(scope && dir);
}

function kindNote(kind) {
  return kind === "shell"
    ? "A plain terminal: the login shell, in the directory you pick. No agent, no " +
      "scope, no memory — type commands and read what they print. Close it from its " +
      "own row when you're done."
    : "Open a pinned expert session on demand, in the project you pick. Its work and " +
      "its distilled memory scope to that expert; the directory sets what it's " +
      "about. Close it from its own row to end & distill it.";
}

async function openSpawn() {
  els.spawn.hidden = false;
  els.admin.hidden = true;
  els.spawnLog.hidden = true;
  els.spawnLog.textContent = "";
  // Only a good answer is cached. A fetch that dies on a radio handoff, or a proxy
  // that answers 502 while the tailnet reconnects, renders an empty sheet for this
  // open and is asked again on the next one — cached, it emptied the sheet for the
  // rest of the page's life while the poll, which retries, kept the sessions live.
  if (!spawnOpts || spawnOpts.failed) {
    els.spawnScopes.textContent = "…";
    try {
      const r = await req("api/spawn-options", { cache: "no-store" });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      spawnOpts = await r.json();
    } catch (e) {
      spawnOpts = { scopes: [], dirs: [], rooms: [], failed: true };
      els.spawnLog.hidden = false;
      els.spawnLog.textContent =
        `could not load the roster and directories (${e.message || e}); ` +
        "close this sheet and open it again to retry.";
    }
  }
  renderSpawnChips();
}
function chip(text, on, onClick) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "chip" + (on ? " on" : "");
  b.textContent = text;
  b.addEventListener("click", onClick);
  return b;
}
// Rooms live and dead in one list: a room whose members have all been closed is
// still a room (its config dir, and its members' transcripts, are still there),
// and rejoining it is the normal way to pick a collaboration back up.
//
// `chosen` is in the list even when it is in neither source, which is the whole
// point of the `+ new` chip: naming a room IS creating it, so a name typed into
// the prompt has no config dir and no live window yet, and a list built only from
// what already exists renders no chip for it. The sheet then answers a typed name
// by turning `solo` off and showing nothing on — indistinguishable from having
// dismissed the prompt.
function spawnRoomChoices(known, wins, chosen) {
  return [...new Set([...(known || []),
                      ...(wins || []).map((w) => w.room).filter(Boolean),
                      ...(chosen ? [chosen] : [])])];
}
// The harness row. `/api/spawn-options` names every harness that can be pinned and
// whether that harness's pin carries a persona; the server is the only thing that
// knows, since the list is `harness/launcher.py`'s and a spawn is validated against
// the same table.
//
// The empty case is version skew and it is real, not defensive padding: the static
// files are read from disk on every request while `server.py` is whatever was loaded
// at the last restart, so an updated client routinely runs for a while against an
// older server that sends no harnesses at all. Falling back to the default keeps the
// sheet spawnable instead of showing an empty row above a working button.
function spawnHarnessChoices(offered) {
  const named = (offered || []).filter((h) => h && h.harness);
  return named.length ? named : [{ harness: "claude", persona: true }];
}
// A chosen harness the server no longer offers is not honoured — the spawn would be
// refused with `unknown harness` after the tap, which on a phone reads as the button
// having failed for no reason.
function pickHarness(offered, chosen) {
  const list = spawnHarnessChoices(offered);
  return list.some((h) => h.harness === chosen) ? chosen : list[0].harness;
}
// What the operator is giving up by picking this one. A Cursor pin has no `--agent`
// equivalent, so the scope still routes its memory and still holds its boundary, but
// the session never reads the expert's charter — it is a smaller object than a Claude
// Code pin and the sheet is where that has to be said, because everything else about
// the two choices looks identical.
function harnessCaveat(offered, chosen) {
  const h = spawnHarnessChoices(offered).find((x) => x.harness === chosen);
  if (!h || h.persona) return "";
  return `${h.harness} has no persona flag: this session's scope routes its memory ` +
         `and holds its boundary, but it will not think like the expert.`;
}
function renderSpawnChips() {
  const kinds = spawnKindChoices(spawnOpts);
  spawnKind = pickKind(spawnOpts, spawnKind);
  els.spawnKinds.innerHTML = "";
  for (const k of kinds) {
    els.spawnKinds.appendChild(
      chip(k, k === spawnKind, () => { spawnKind = k; renderSpawnChips(); }));
  }
  // One kind is not a choice, and a row of one chip reads as one: a console whose
  // server cannot open a shell shows the sheet it always showed.
  els.spawnKindSec.hidden = kinds.length < 2;
  els.spawnKindNote.textContent = kindNote(spawnKind);
  const shellKind = spawnKind === "shell";
  // Hidden rather than disabled: a scope, a harness and a room are not weaker
  // choices for a shell, they are choices that do not exist for one, and a greyed
  // row invites the operator to wonder what would unlock it.
  els.spawnExpertSec.hidden = shellKind;
  els.spawnRoomSec.hidden = shellKind;
  els.spawnScopes.innerHTML = "";
  for (const s of spawnOpts.scopes || []) {
    const c = chip(s, s === spawnScope, () => { spawnScope = s; renderSpawnChips(); });
    c.style.setProperty("--tab", hueFor(s, 0));
    els.spawnScopes.appendChild(c);
  }
  els.spawnHarnesses.innerHTML = "";
  spawnHarness = pickHarness(spawnOpts.harnesses, spawnHarness);
  for (const h of spawnHarnessChoices(spawnOpts.harnesses)) {
    els.spawnHarnesses.appendChild(
      chip(h.harness, h.harness === spawnHarness,
           () => { spawnHarness = h.harness; renderSpawnChips(); }));
  }
  const caveat = harnessCaveat(spawnOpts.harnesses, spawnHarness);
  els.spawnHarnessNote.textContent = caveat;
  els.spawnHarnessNote.hidden = !caveat;
  els.spawnDirs.innerHTML = "";
  for (const d of spawnOpts.dirs || []) {
    const label = (d.favorite ? "★ " : "") + d.label;
    els.spawnDirs.appendChild(
      chip(label, d.path === spawnDir, () => { spawnDir = d.path; renderSpawnChips(); }));
  }
  // One star button for the section, acting on the highlighted directory. The
  // server sorts starred directories first, so a toggle moves the chip; the
  // highlight follows it because it is keyed on the path, not the position.
  const picked = (spawnOpts.dirs || []).find((d) => d.path === spawnDir);
  els.spawnStar.disabled = !picked;
  els.spawnStar.textContent = picked && picked.favorite ? "★ unstar" : "☆ star";
  els.spawnStar.setAttribute("aria-pressed", picked && picked.favorite ? "true" : "false");
  els.spawnRooms.innerHTML = "";
  const rooms = spawnRoomChoices(spawnOpts.rooms, windows, spawnRoom);
  els.spawnRooms.appendChild(
    chip("solo", spawnRoom === "", () => { spawnRoom = ""; renderSpawnChips(); }));
  for (const r of rooms) {
    const live = windows.filter((w) => w.room === r).length;
    const c = chip(live ? `◈ ${r} ${live}` : `◈ ${r}`, r === spawnRoom,
                   () => { spawnRoom = r; renderSpawnChips(); });
    c.style.setProperty("--tab", hueForRoom(r));
    els.spawnRooms.appendChild(c);
  }
  els.spawnRooms.appendChild(chip("+ new", false, newRoom));
  els.spawnGo.textContent = shellKind ? "open shell" : "spawn";
  els.spawnGo.disabled = !spawnReady(spawnKind, spawnScope, spawnDir);
}
// A prompt, not an inline field: it is the rarest action on the sheet, and a
// text input in the chip row would take the tap target every other choice needs
// at 60 columns.
function newRoom() {
  const name = (prompt("New room name (lowercase letters, digits, hyphens):") || "").trim();
  if (!name) return;
  if (!/^[a-z0-9][a-z0-9-]*$/.test(name)) {
    els.spawnLog.hidden = false;
    els.spawnLog.textContent =
      `"${name}" is not a room name — lowercase letters, digits and hyphens only.`;
    return;
  }
  spawnRoom = name;
  renderSpawnChips();
}
// The server keeps the stars (`~/.thalamus/console/favorites.json`), so one set
// from the phone is the same set the desktop sees. Rendered from the response
// rather than re-fetched — the picker's only feedback is what it shows.
async function toggleFavorite() {
  const d = (spawnOpts && spawnOpts.dirs || []).find((x) => x.path === spawnDir);
  if (!d) return;
  els.spawnStar.disabled = true;
  const { ok, data } = await postJson("api/favorite", { path: d.path, favorite: !d.favorite });
  if (ok && data.ok && Array.isArray(data.dirs)) spawnOpts.dirs = data.dirs;
  renderSpawnChips(); // re-enables the button from the list, changed or not
}
async function doSpawn() {
  if (!spawnReady(spawnKind, spawnScope, spawnDir)) return;
  const shellKind = spawnKind === "shell";
  els.spawnGo.disabled = true;
  els.spawnLog.hidden = false;
  els.spawnLog.textContent = shellKind
    ? `opening a shell in ${spawnDir}…`
    : `spawning ${spawnScope} on ${spawnHarness} in ${spawnDir}` +
      (spawnRoom ? ` — room ${spawnRoom}` : "") + "…";
  const { ok, data } = shellKind
    ? await postJson("api/shell", { dir: spawnDir })
    : await postJson("api/spawn",
        { scope: spawnScope, dir: spawnDir, room: spawnRoom, harness: spawnHarness });
  if (ok && data.ok) {
    els.spawnLog.textContent = data.output || (shellKind ? "opened." : "spawned.");
    selectNewestOnNextPoll = true;
    setTimeout(() => { els.spawn.hidden = true; poll(); }, 700);
  } else {
    els.spawnLog.textContent = (shellKind ? "could not open a shell:\n" : "spawn failed:\n")
      + (data.output || data.error || "unknown error");
    els.spawnGo.disabled = false;
  }
}
// ---- Cursor distillation ----
// Cursor sessions do not distill themselves, so an unswept one is a session whose
// memory never exists. The count is what makes that visible; the button is what a
// laptop used to be needed for.
let sweepState = null;

function sweepSummary(s) {
  if (!s || !s.available) return "";
  if (s.running) return "sweeping…";
  const bits = [`${s.ready} session${s.ready === 1 ? "" : "s"} on disk`];
  // Surfaced rather than hidden: these are found on the filesystem with no scope any
  // hook ever resolved, so the sweep refuses them instead of defaulting them into
  // `main`. Without a line here they sit undistillable with nothing saying why.
  if (s.unresolved) bits.push(`${s.unresolved} awaiting a scope`);
  return bits.join(" · ");
}

function renderSweep() {
  const sec = document.getElementById("admin-sweep-sec");
  sec.hidden = !(sweepState && sweepState.available);
  if (sec.hidden) return;
  const go = document.getElementById("admin-sweep-go");
  go.disabled = !!sweepState.running || sweepState.ready === 0;
  go.textContent = sweepState.running ? "sweeping…" : "sweep now";
  els.adminSweep.innerHTML = "";
  const row = document.createElement("div");
  row.className = "admin-row";
  row.innerHTML =
    `<span class="admin-dot${sweepState.running ? "" : " ok"}"></span>` +
    `<span class="admin-name">${escapeHtml(sweepSummary(sweepState))}</span>`;
  els.adminSweep.appendChild(row);
  if (sweepState.last) {
    const last = document.createElement("div");
    last.className = "admin-row";
    last.innerHTML = `<span class="admin-name pol-title">last: ` +
      `${escapeHtml(sweepState.last)}</span>`;
    els.adminSweep.appendChild(last);
  }
}

async function loadSweep() {
  try {
    const r = await req("api/cursor-sweep", { cache: "no-store" });
    sweepState = await r.json();
  } catch (e) {
    sweepState = null;
  }
  renderSweep();
}

async function runSweep() {
  const { ok, data } = await postJson("api/cursor-sweep", {});
  adminLog(data.message || (ok ? "sweep started" : "sweep refused"));
  sweepState = data.available === undefined ? sweepState : data;
  renderSweep();
  // It runs for minutes and outlives this request, so the panel follows it rather
  // than reporting once and going quiet.
  if (ok) sweepFollow();
}

let sweepTimer = null;
function sweepFollow() {
  clearInterval(sweepTimer);
  sweepTimer = setInterval(async () => {
    const before = sweepState && sweepState.running;
    await loadSweep();
    if (before && sweepState && !sweepState.running) {
      clearInterval(sweepTimer);
      adminLog(sweepState.last || "sweep finished");
    }
    if (els.admin.hidden) clearInterval(sweepTimer);
  }, 5000);
}

// ---- Launch posture ----
// Which capability is mid-choice, as "<harness>/<key>", while its lifetime chips are
// showing. A loose posture needs two taps — the rung, then how long — and the second
// row only exists during that pause. Kept out of the DOM so a poll-driven re-render
// cannot resurrect a pending choice the operator walked away from.
let policyPending = null;
let policyState = [];

// How long a loose posture lasts, in words — including the option of not lapsing at
// all, which is `null`. The server ships the hours and owns the list; this only spells
// them, so adding a lifetime server-side needs no client change.
function ttlLabel(hours) {
  if (hours === null || hours === undefined) return "until I turn it off";
  if (hours === 1) return "for 1 hour";
  if (hours % 24 === 0) return `for ${hours / 24} day${hours === 24 ? "" : "s"}`;
  return `for ${hours} hours`;
}

// What the countdown says with `expires_at` this far off. Minutes below an hour,
// because "0h left" on a posture that is still live reads as expired.
function expiryLabel(expiresAt, now) {
  if (!expiresAt) return "";
  const left = new Date(expiresAt).getTime() - now;
  if (!(left > 0)) return "lapsed";
  const mins = Math.round(left / 60000);
  return mins < 60 ? `reverts in ${mins}m` : `reverts in ${Math.round(mins / 60)}h`;
}

// Is picking `option` a step up, and to a rung looser than the harness default? Those
// are the picks that get the second row — a confirmation, and the offer of a lifetime.
// The server already decided and sent both flags; this is only the read, so the two
// cannot disagree about which taps are which.
function loosens(option) {
  return !!(option && option.widening && option.above_default);
}

function renderLaunchPolicy() {
  const sec = document.getElementById("admin-policy-sec");
  sec.hidden = policyState.length === 0;
  els.adminPolicy.innerHTML = "";
  const now = Date.now();
  for (const h of policyState) {
    for (const cap of h.capabilities) {
      const box = document.createElement("div");
      box.className = "pol-cap";
      const pendKey = `${h.harness}/${cap.key}`;
      const head = document.createElement("div");
      head.className = "pol-head";
      head.innerHTML =
        `<span class="pol-harness">${escapeHtml(h.harness)}</span>` +
        `<span class="pol-title">${escapeHtml(cap.title)}</span>`;
      const expiry = expiryLabel(cap.expires_at, now);
      if (expiry) {
        head.innerHTML += `<span class="pol-expiry">${escapeHtml(expiry)}</span>`;
      }
      box.appendChild(head);

      const chips = document.createElement("div");
      chips.className = "chips";
      for (const opt of cap.options) {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "chip" + (opt.value === cap.value ? " on" : "") +
          (opt.above_default ? " loose" : "");
        chip.textContent = opt.label;
        chip.addEventListener("click", () => {
          if (opt.value === cap.value) return;
          if (loosens(opt)) {
            // Don't commit yet: a loose posture is chosen together with its lifetime,
            // so the second row is the confirmation rather than a modal on top of it.
            policyPending = { key: pendKey, value: opt.value, cap, harness: h.harness };
            renderLaunchPolicy();
            return;
          }
          setPolicy(h.harness, cap.key, opt.value, null);
        });
        chips.appendChild(chip);
      }
      box.appendChild(chips);

      const pending = policyPending && policyPending.key === pendKey ? policyPending : null;
      const drops = document.createElement("div");
      drops.className = "pol-drops";
      const shown = cap.options.find(o => o.value === (pending ? pending.value : cap.value));
      drops.textContent = shown && shown.drops ? `Drops: ${shown.drops}` : "";
      box.appendChild(drops);

      if (pending) {
        const ttl = document.createElement("div");
        ttl.className = "chips";
        // `null` last: the lifetimes read as the safer answers, so they come first.
        for (const hours of [...cap.ttl_choices, null]) {
          const chip = document.createElement("button");
          chip.type = "button";
          chip.className = "chip loose";
          chip.textContent = ttlLabel(hours);
          chip.addEventListener("click", () =>
            setPolicy(h.harness, cap.key, pending.value, hours));
          ttl.appendChild(chip);
        }
        const cancel = document.createElement("button");
        cancel.type = "button";
        cancel.className = "chip";
        cancel.textContent = "cancel";
        cancel.addEventListener("click", () => { policyPending = null; renderLaunchPolicy(); });
        ttl.appendChild(cancel);
        box.appendChild(ttl);
      }
      els.adminPolicy.appendChild(box);
    }
  }
}

async function loadLaunchPolicy() {
  try {
    const r = await req("api/launch-policy", { cache: "no-store" });
    const data = await r.json();
    policyState = data.harnesses || [];
  } catch (e) {
    policyState = [];
  }
  renderLaunchPolicy();
}

async function setPolicy(harness, capability, value, ttlHours) {
  policyPending = null;
  const { ok, data } = await postJson("api/launch-policy",
    { harness, capability, value, ttl_hours: ttlHours });
  if (ok && data.ok) {
    policyState = data.harnesses || policyState;
    const c = data.change || {};
    adminLog(`${harness} ${capability}: ${c.from} → ${c.to} (${c.direction}` +
      (c.ttl_hours ? `, ${ttlLabel(c.ttl_hours)}` : "") + ")");
    renderLaunchPolicy();
    // Windows already running keep the argv they were created with, so the badges
    // beside them are the thing that just changed.
    poll();
  } else {
    // The server's refusal is written for the person mid-decision — show it, don't
    // translate it into a status code.
    adminLog(data.error || "posture change refused");
    renderLaunchPolicy();
  }
}

// ---- Extraction passes ----
//
// The launch-posture panel above chooses what a session starts with; this chooses what
// happens once a session ends, and what happens when a document is ingested. Kept as its
// own card rather than a fourth capability on that one, because the two settings reach a
// pass through different carriers and at different moments: a posture rides the argv and
// is fixed when a window is created, while these are read at the moment the pass runs.
// Rendering them as one kind of control would imply the "restart to adopt" rule applies
// here, and it does not.
//
// One renderer for both passes rather than one per pass: the two differ only in what
// deferring means, which the server states per pass (`options[0].label`, `resolved`), so
// a second copy of this code could only drift from the first.
let extractorState = null;

// The one-line statement of what is in force. Pure over the server's payload so the
// phrasing is testable without a DOM: an operator reading "codex · gpt-5.6-terra" has to
// be able to tell it apart from a pass that is deferring, and — where the payload can
// say what deferring resolves to — from one that is deferring to something expensive.
function extractorSummary(state) {
  if (!state || !state.value) return "";
  const named = (h) => {
    const opt = (state.options || []).find((o) => o.value === h);
    return (opt && opt.label) || h;
  };
  const harness = state.value.harness || "";
  if (harness) {
    const opt = (state.options || []).find((o) => o.value === harness);
    const model = state.value.model || (opt && opt.default_model) || "";
    return model ? `${named(harness)} · ${model}` : named(harness);
  }
  // Deferring. The label alone ("follow distillation") names a rule and not an outcome,
  // and the outcome is the whole question the operator opened this card to answer, so
  // the concrete answer rides along wherever the server can name one. Distillation
  // following the session is the case where it cannot: no session has ended yet.
  const inherit = (state.options || [])[0];
  const label = (inherit && inherit.label) || "";
  const r = state.resolved || {};
  if (!r.harness) return label;
  return `${label} → ${named(r.harness)}${r.model ? ` · ${r.model}` : ""}`;
}

// The model chips for one harness: its declared slugs, with the one a blank selection
// resolves to marked. The default is shown as a *named* chip rather than a "default"
// chip, because the operator is choosing a model and "default" is not one — the
// distinction that matters to him is which slug will run, not whether he typed it.
function extractorModelOptions(state, harness) {
  if (!state || !harness) return [];
  const opt = (state.options || []).find((o) => o.value === harness);
  if (!opt || !opt.models || !opt.models.length) return [];
  const chosen = (state.value && state.value.model) || "";
  // The lit chip is the only mark: with nothing chosen it is the CLI's default,
  // because that is what will run. The default carries no mark of its own once
  // something else is chosen — one highlight per row, nothing else to decode.
  return opt.models.map((m) => ({
    value: m,
    label: m,
    on: chosen ? m === chosen : m === opt.default_model,
  }));
}

function renderExtractorCard(state) {
  const box = document.createElement("div");
  box.className = "pol-cap";

  const head = document.createElement("div");
  head.className = "pol-head";
  head.innerHTML =
    `<span class="pol-harness">${escapeHtml(state.label || state.pass)}</span>` +
    `<span class="pol-title">${escapeHtml(extractorSummary(state))}</span>`;
  box.appendChild(head);

  const chips = document.createElement("div");
  chips.className = "chips";
  for (const opt of state.options) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip" + (opt.value === state.value.harness ? " on" : "");
    b.textContent = opt.label;
    if (!opt.available) {
      // Shown and disabled rather than dropped. An operator who expected codex here
      // needs to be told it is missing; an option that silently is not offered says
      // nothing at all, which is the same silence a failed distillation already has.
      b.disabled = true;
      b.title = "not on this box's PATH";
      b.textContent = `${opt.label} (not installed)`;
    } else {
      b.addEventListener("click", () => {
        if (opt.value === state.value.harness) return;
        setExtractorPolicy(state.pass, opt.value, "");
      });
    }
    chips.appendChild(b);
  }
  box.appendChild(chips);

  const models = extractorModelOptions(state, state.value.harness);
  if (models.length) {
    const row = document.createElement("div");
    row.className = "chips";
    for (const m of models) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "chip" + (m.on ? " on" : "");
      b.textContent = m.label;
      b.addEventListener("click",
                        () => setExtractorPolicy(state.pass, state.value.harness, m.value));
      row.appendChild(b);
    }
    box.appendChild(row);
  }

  // Always appended, empty or not — the same reserved line the posture card uses, so
  // choosing a cost-free option does not reflow the sheet under a moving thumb.
  const drops = document.createElement("div");
  drops.className = "pol-drops";
  const current = (state.options || []).find((o) => o.value === state.value.harness);
  drops.textContent = current && current.drops ? `Drops: ${current.drops}`
    : (current && current.note ? current.note : "");
  box.appendChild(drops);

  if (state.unusable) {
    const warn = document.createElement("div");
    warn.className = "pol-warn";
    warn.textContent = state.unusable;
    box.appendChild(warn);
  }
  return box;
}

function renderExtractorPolicy() {
  const sec = document.getElementById("admin-extractor-sec");
  const passes = (extractorState && extractorState.passes) || [];
  sec.hidden = !passes.length;
  els.adminExtractor.innerHTML = "";
  if (sec.hidden) return;
  for (const state of passes) els.adminExtractor.appendChild(renderExtractorCard(state));
}

async function loadExtractorPolicy() {
  try {
    const r = await req("api/extractor-policy", { cache: "no-store" });
    extractorState = await r.json();
  } catch (e) {
    extractorState = null;
  }
  renderExtractorPolicy();
}

async function setExtractorPolicy(pass, harness, model) {
  const { ok, data } = await postJson("api/extractor-policy", { pass, harness, model });
  if (ok && data.ok) {
    extractorState = data.passes ? { passes: data.passes } : extractorState;
    const c = data.change || {};
    // The deferring label is read off the payload rather than spelled here: "follow the
    // session" and "follow distillation" are the same stored value on two passes, and a
    // log line naming the wrong one is a record of a change that did not happen.
    const state = ((extractorState && extractorState.passes) || [])
      .find((s) => s.pass === c.pass);
    const deferring =
      (state && (state.options || [])[0] && state.options[0].label) || "default";
    const side = (h, m) => (h ? `${h}/${m || "default"}` : deferring);
    adminLog(`${(state && state.label) || c.pass}: ` +
             `${side(c.from_harness, c.from_model)} → ${side(c.to_harness, c.to_model)}`);
  } else {
    // The server's refusal is written for the person mid-decision — show it, don't
    // translate it into a status code.
    adminLog(data.error || "extractor change refused");
  }
  renderExtractorPolicy();
}

// The Services section manages systemd --user units named with
// `thalamus console --service <unit>`. Nothing named → no section at all, rather
// than an empty box implying the console lost track of something.
async function loadServices() {
  const sec = document.getElementById("admin-services-sec");
  els.adminServices.textContent = "…";
  try {
    const r = await req("api/admin", { cache: "no-store" });
    const data = await r.json();
    // Before the units early-return below: the build panel is not conditional on
    // anything having been named with --service, and a console with no managed units
    // still runs from a checkout that can be behind.
    if (data.build) {
      buildInfo = data.build;
      buildFetchedAt = Date.now();
      renderBuild(buildInfo);
      renderBuildBar(buildInfo);
    }
    const units = data.services || [];
    sec.hidden = units.length === 0;
    if (!units.length) return;
    els.adminServices.innerHTML = "";
    for (const s of units) {
      const row = document.createElement("div");
      row.className = "admin-row";
      const ok = s.state === "active";
      row.innerHTML =
        `<span class="admin-dot ${ok ? "ok" : "bad"}"></span>` +
        `<span class="admin-name">${escapeHtml(s.unit.replace(".service", ""))}</span>` +
        `<span class="admin-state${ok ? "" : " bad"}">${escapeHtml(s.state)}</span>`;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "admin-act";
      btn.textContent = "restart";
      btn.addEventListener("click", async () => {
        if (!confirm(`Restart ${s.unit}? If it is the unit serving this page, ` +
                     "the console blips offline for a moment and comes back.")) return;
        adminLog(`restart ${s.unit}`);
        await postJson("api/service", { unit: s.unit });
        setTimeout(loadServices, 1500);
      });
      row.appendChild(btn);
      els.adminServices.appendChild(row);
    }
  } catch (e) {
    els.adminServices.textContent = "status unavailable";
  }
}
document.getElementById("admin-btn").addEventListener("click", () => {
  els.admin.hidden = !els.admin.hidden;
  if (!els.admin.hidden) {
    els.spawn.hidden = true;
    loadNotify();
    loadServices();
    loadLaunchPolicy();
    loadExtractorPolicy();
    loadSweep();
  }
});
document.getElementById("admin-x").addEventListener("click", () => { els.admin.hidden = true; });
document.getElementById("spawn-btn").addEventListener("click", () => {
  if (els.spawn.hidden) openSpawn(); else els.spawn.hidden = true;
});
document.getElementById("spawn-x").addEventListener("click", () => { els.spawn.hidden = true; });
document.getElementById("roster-btn").addEventListener("click", () => setView("roster"));
els.spawnGo.addEventListener("click", doSpawn);
els.spawnStar.addEventListener("click", toggleFavorite);
document.getElementById("admin-restart-all").addEventListener("click", async () => {
  if (!windows.length) return;
  if (!confirm(restartAllPrompt(windows, lastDistill, activeIdx))) return;
  for (const w of windows) await recycle(w, true);
});

/**
 * The confirm for the one control that is not a per-session act.
 *
 * It enumerates rather than counts. A single confirm standing in for N irreversible
 * losses has to say what those N are, and it names the projects from the same
 * grouping the roster renders, so the sentence and the list cannot disagree about
 * what is about to be restarted.
 */
function restartAllPrompt(wins, distill, viewingIdx) {
  const groups = groupSessions(wins, distill).filter((g) => g.rows.some((r) => r.w));
  const where = groups
    .map((g) => `${g.known ? g.label : "no project recorded"} (${g.rows.filter((r) => r.w).length})`)
    .join(", ");
  const viewing = wins.find((w) => w.index === viewingIdx);
  return `Restart all ${wins.length} sessions across ${groups.length} ` +
    `${groups.length === 1 ? "group" : "groups"}: ${where}.\n\n` +
    "Each /exits, distills, and respawns. Every conversation in flight ends." +
    (viewing ? `\n\n⚠ Includes ${wlabel(viewing)} — the session you are viewing.` : "");
}
document.getElementById("admin-roster").addEventListener("click", async () => {
  adminLog("roster sync…");
  const { data } = await postJson("api/roster", {});
  adminLog((data.output || "no output").trim());
  poll();
});

// ---- Desktop surface ----
// Two engines, picked by capability rather than by user-agent string: a rotated
// phone stays mobile (its pointer is still coarse), a narrow desktop window
// degrades to the mobile surface, and a tablet with a trackpad gets the surface it
// can actually drive. The mobile path is deliberately untouched by everything
// below this line — no keystroke capture, no poll change.
const DESKTOP_Q = window.matchMedia("(pointer: fine) and (min-width: 900px)");
let isDesktop = DESKTOP_Q.matches;

// ---- Frame theme (desktop only) ----
// The pane can render inside a panel drawn in a background image — the look a
// terminal emulator paints as GPU background art. That art never crosses the wire
// from the emulator, so no amount of emulator integration would transport it; what
// travels is the *data*. The server parses the frame file and is the single source
// of truth; here we reproduce the same contain-fit + panel inset in CSS, so a frame
// added there shows up with no copying. The file is a contract, not a dependency on
// any one emulator: anything emitting {name, path, panel} works. Absent or empty →
// the controls read "no frames" and do nothing.
let frames = [];
// Storage keys keep their `plane-` prefix deliberately. They are private to the
// browser and their only job is to stay stable — renaming them to match the app's
// name would silently reset every operator's saved preferences to buy nothing.
let frameIdx = +(localStorage.getItem("plane-frame-idx") || 0);
let frameOn = localStorage.getItem("plane-frame-on") === "1";
const frameDims = new Map(); // name -> {w,h}, needed to reproduce background-size:contain

const framed = () => isDesktop && frameOn && frames.length > 0;

// Under a frame the pane text is clipped to the panel and scrolls inside it, so the
// scrolling element moves from the wrap to the text node itself. Everything that
// pins scroll position has to ask rather than assume.
function scroller() { return framed() ? els.screen : els.wrap; }

function currentFrame() {
  if (!frames.length) return null;
  return frames[((frameIdx % frames.length) + frames.length) % frames.length];
}

// Where the panel lands, in wrap-local px. The art is contain-fit and centred, so the
// panel fractions (which are fractions of the IMAGE) have to be mapped through the
// letterbox offset — CSS alone can't express that.
function panelRect() {
  const W = els.wrap.clientWidth, H = els.wrap.clientHeight;
  const f = currentFrame();
  const dim = f && frameDims.get(f.name);
  if (!f || !dim) return { x: 0, y: 0, w: W, h: H };
  const scale = Math.min(W / dim.w, H / dim.h);
  const dw = dim.w * scale, dh = dim.h * scale;
  const ox = (W - dw) / 2, oy = (H - dh) / 2;
  return {
    x: ox + dw * f.panel.left,
    y: oy + dh * f.panel.top,
    w: Math.max(80, dw * (1 - f.panel.left - f.panel.right)),
    h: Math.max(60, dh * (1 - f.panel.top - f.panel.bottom)),
  };
}

function applyFrame() {
  const on = framed();
  els.wrap.classList.toggle("framed", on);
  if (!on) {
    els.wrap.style.backgroundImage = "";
    computeFit();
    return;
  }
  const f = currentFrame();
  els.wrap.style.backgroundImage = `url("frame/${encodeURIComponent(f.name)}")`;
  const r = panelRect();
  const s = els.wrap.style;
  s.setProperty("--panel-x", r.x.toFixed(1) + "px");
  s.setProperty("--panel-y", r.y.toFixed(1) + "px");
  s.setProperty("--panel-w", r.w.toFixed(1) + "px");
  s.setProperty("--panel-h", r.h.toFixed(1) + "px");
  computeFit();
}

// naturalWidth/Height rather than a server-side image parse: the browser has to
// decode the art anyway, so this costs nothing extra and keeps PNG/GIF/WebP support
// as whatever the browser handles.
function measureFrame(f) {
  if (frameDims.has(f.name)) return Promise.resolve();
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => { frameDims.set(f.name, { w: img.naturalWidth, h: img.naturalHeight }); resolve(); };
    img.onerror = resolve; // a frame that won't decode just never themes
    img.src = `frame/${encodeURIComponent(f.name)}`;
  });
}

async function loadFrames() {
  if (!isDesktop) return;
  try {
    const r = await req("api/frames");
    frames = (await r.json()).frames || [];
  } catch (e) { frames = []; }
  renderFrameLabel();
  if (!frames.length) return;
  await measureFrame(currentFrame());
  applyFrame();
  renderFrameLabel();
}

function setFrame(i) {
  if (!frames.length) return;
  frameIdx = ((i % frames.length) + frames.length) % frames.length;
  localStorage.setItem("plane-frame-idx", frameIdx);
  // Measure before applying, else the first paint of a new frame uses the previous
  // frame's dimensions and the panel lands in the wrong place for one tick.
  measureFrame(currentFrame()).then(() => { applyFrame(); renderFrameLabel(); });
}

function toggleFrame() {
  frameOn = !frameOn;
  localStorage.setItem("plane-frame-on", frameOn ? "1" : "0");
  if (frameOn && frames.length) {
    measureFrame(currentFrame()).then(() => { applyFrame(); renderFrameLabel(); });
  } else { applyFrame(); renderFrameLabel(); }
}

function nextFrame() {
  // With the theme off, next turns it back on where you left it.
  if (!frameOn) { toggleFrame(); return; }
  setFrame(frameIdx + 1);
}

function renderFrameLabel() {
  const el = document.getElementById("frame-label");
  if (!el) return;
  const f = currentFrame();
  // No frame file, or one that yielded nothing: the controls go away rather than
  // sitting there inert. A `frame` button and a `▸` that visibly do nothing, beside
  // a label reading "no frames", tell an operator there is something broken to fix
  // — when the truth is that `--frames` was simply never passed.
  const have = frames.length > 0;
  for (const id of ["frame-toggle", "frame-next"]) {
    const b = document.getElementById(id);
    if (b) b.hidden = !have;
  }
  const toggle = document.getElementById("frame-toggle");
  if (toggle) toggle.setAttribute("aria-pressed", String(have && frameOn));
  el.hidden = !have;
  if (!have) { el.textContent = ""; return; }
  el.textContent = frameOn && f ? f.name.replace(/\.(png|gif|jpe?g|webp)$/i, "") : "theme off";
}

// ---- Desktop keystroke passthrough ----
// Native feel means keys reach tmux as you type, not a line at a time. Two things
// make that safe: printable characters coalesce into one send (a POST per keypress
// is a request storm and the responses can land out of order), and every send goes
// through one serial chain so ordering is exactly what was typed.
const KEY_COALESCE_MS = 24;
const FAST_POLL_MS = 100;
const FAST_WINDOW_MS = 3000; // how long typing keeps the poll hot
let passthrough = localStorage.getItem("plane-passthrough") !== "0";
let keyBuf = "";
let keyTimer = null;
let namedBuf = null;        // {key, count} — a run of the same held key
let namedTimer = null;
let sendChain = Promise.resolve();
let fastUntil = 0;
// One request may stand for at most this many repeats. A held key that outruns the
// cap starts another request rather than growing one without bound.
const KEY_REPEAT_CAP = 64;

// Named keys we forward. Anything not here and not printable is left to the browser.
const PASS_KEYS = {
  Enter: "enter", Escape: "escape", Tab: "tab", Backspace: "backspace",
  Delete: "delete", ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left",
  ArrowRight: "right", Home: "home", End: "end", PageUp: "pageup", PageDown: "pagedown",
};

function queue(fn) { sendChain = sendChain.then(fn).catch(() => {}); }

function flushKeys() {
  clearTimeout(keyTimer);
  keyTimer = null;
  if (!keyBuf || activeIdx === null) { keyBuf = ""; return; }
  const text = keyBuf;
  keyBuf = "";
  const idx = activeIdx;
  queue(() => post("api/send", { index: idx, text, submit: false }));
}

function typeChar(ch) {
  flushNamed();   // ordering: a held key queued before this text lands before it
  keyBuf += ch;
  if (!keyTimer) keyTimer = setTimeout(flushKeys, KEY_COALESCE_MS);
}

// A held key repeats at ~30/s. Printable characters were already coalesced into one
// `api/send` per 24ms window, but every named key was its own request, and `queue`
// serialises them — so holding backspace for three seconds built a chain of ~90
// round trips, each spawning its own `tmux send-keys`, that went on draining long
// after the key came up. The UI is not doing anything else during that, which is
// what "locked up" looked like. Repeats now coalesce exactly like text does, into
// one request carrying a count.
function flushNamed() {
  clearTimeout(namedTimer);
  namedTimer = null;
  if (!namedBuf || activeIdx === null) { namedBuf = null; return; }
  const { key, count } = namedBuf;
  namedBuf = null;
  const idx = activeIdx;
  queue(() => post("api/key", { index: idx, key, count }));
}

function sendNamed(key) {
  flushKeys(); // ordering: buffered text must land before the control key
  if (activeIdx === null) return;
  if (namedBuf && namedBuf.key === key && namedBuf.count < KEY_REPEAT_CAP) {
    namedBuf.count++;
  } else {
    flushNamed();             // a different key ends the run, in order
    namedBuf = { key, count: 1 };
  }
  if (!namedTimer) namedTimer = setTimeout(flushNamed, KEY_COALESCE_MS);
}

function goFast() { fastUntil = Date.now() + FAST_WINDOW_MS; }

// Passthrough is suspended while a real input has focus, so the composer, the spawn
// sheet and the admin panel keep working normally.
function typingInField() {
  const a = document.activeElement;
  return !!a && (a.tagName === "INPUT" || a.tagName === "TEXTAREA" || a.isContentEditable);
}

document.addEventListener("keydown", (e) => {
  // NOTE: F11 is the browser's own fullscreen and Chrome does not reliably deliver
  // it to the page — the `full` button in the desktop bar is the guaranteed path.
  if (isDesktop && !typingInField() && e.key === "F11") {
    e.preventDefault(); toggleFullscreen(); return;
  }
  // F9/F12 mirror the emulator's own frame bindings, so the same keys do the same
  // thing whether the pane is in a terminal or in this page. Claimed only when a
  // frame file actually yielded frames: F12 is Chrome's DevTools key, and taking
  // it from every console on every box to toggle a feature that is off is a bad
  // trade — `frames.length` is the same test the deskbar controls use.
  if (isDesktop && frames.length && !typingInField() && e.key === "F9") {
    e.preventDefault(); nextFrame(); return;
  }
  if (isDesktop && frames.length && !typingInField() && e.key === "F12") {
    e.preventDefault(); toggleFrame(); return;
  }
  if (!isDesktop || !passthrough || typingInField()) return;
  if (!els.admin.hidden || !els.spawn.hidden) return; // a panel is open; leave it alone
  if (activeIdx === null) return;
  if (e.altKey || e.metaKey) return;                  // browser/OS chords stay the browser's

  if (e.ctrlKey) {
    // Leave the copy/paste/find/reload chords to the browser — losing Ctrl-C for copy
    // would be a worse regression than not having Ctrl-C for SIGINT, and the keycap
    // in the composer still sends a real interrupt.
    if (["c", "v", "x", "a", "f", "r", "t", "w", "l", "n"].includes(e.key.toLowerCase())) return;
    if (/^[a-z]$/i.test(e.key)) {
      e.preventDefault(); goFast(); sendNamed("ctrl-" + e.key.toLowerCase()); return;
    }
    return;
  }
  if (e.key === "Tab" && e.shiftKey) { e.preventDefault(); goFast(); sendNamed("shift-tab"); return; }
  if (PASS_KEYS[e.key]) { e.preventDefault(); goFast(); sendNamed(PASS_KEYS[e.key]); return; }
  if (e.key.length === 1) { e.preventDefault(); goFast(); typeChar(e.key); return; }
}, true);

// Paste straight into the pane when passthrough owns the keyboard.
document.addEventListener("paste", (e) => {
  if (!isDesktop || !passthrough || typingInField() || activeIdx === null) return;
  const text = (e.clipboardData || window.clipboardData).getData("text");
  if (!text) return;
  e.preventDefault();
  goFast();
  flushKeys();
  const idx = activeIdx;
  queue(() => post("api/send", { index: idx, text, submit: false }));
});

function toggleFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  else document.documentElement.requestFullscreen().catch(() => {});
}

function setPassthrough(on) {
  passthrough = on;
  localStorage.setItem("plane-passthrough", on ? "1" : "0");
  document.body.classList.toggle("passthrough", isDesktop && on);
  const b = document.getElementById("pass-toggle");
  if (b) {
    b.setAttribute("aria-pressed", String(on));
    b.textContent = on ? "keys: direct" : "keys: composer";
  }
}

// Desktop chrome. Built here rather than in index.html so the mobile DOM is
// byte-identical to what it would be without this file's desktop half.
function buildDesktopBar() {
  if (!isDesktop || document.getElementById("deskbar")) return;
  const bar = document.createElement("div");
  bar.className = "deskbar";
  bar.id = "deskbar";
  bar.innerHTML =
    '<button type="button" id="frame-toggle" title="Frame theme on/off (F12)" aria-pressed="false" hidden>frame</button>' +
    '<button type="button" id="frame-next" title="Next frame (F9)" hidden>▸</button>' +
    '<span class="frame-label" id="frame-label" hidden></span>' +
    '<button type="button" id="pass-toggle" title="Send keystrokes straight to the pane" aria-pressed="true">keys: direct</button>' +
    '<button type="button" id="full-toggle" title="Fullscreen (F11)">full</button>';
  document.querySelector("header").appendChild(bar);
  document.getElementById("full-toggle").addEventListener("click", toggleFullscreen);
  document.getElementById("pass-toggle").addEventListener("click", () => setPassthrough(!passthrough));
  document.getElementById("frame-toggle").addEventListener("click", toggleFrame);
  document.getElementById("frame-next").addEventListener("click", nextFrame);
  renderFrameLabel();
}

// A capability change (window dragged to another monitor, browser resized across
// the breakpoint) switches engines live — tear the desktop half down rather than
// leaving it stranded on a surface that no longer qualifies.
function onDesktopChange() {
  const was = isDesktop;
  isDesktop = DESKTOP_Q.matches;
  if (was === isDesktop) return;
  if (isDesktop) { buildDesktopBar(); setPassthrough(passthrough); loadFrames(); }
  else {
    document.body.classList.remove("passthrough");
    // A frame is a desktop-only surface: strip it rather than leaving art behind a
    // mobile layout that never sized itself to a panel.
    els.wrap.classList.remove("framed");
    els.wrap.style.backgroundImage = "";
    computeFit();
    const bar = document.getElementById("deskbar");
    if (bar) bar.remove();
    computeFit();
  }
}
DESKTOP_Q.addEventListener("change", onDesktopChange);

// ---- wiring ----
els.form.addEventListener("submit", (e) => { e.preventDefault(); sendMessage(); });
els.msg.addEventListener("input", () => { autosize(); updateHints(); });
els.msg.addEventListener("keydown", (e) => {
  // Enter is a newline, the textarea's own behaviour, so a phone keyboard's return
  // key never sends half a message; SEND sends. Ctrl+Enter (Cmd+Enter on a Mac)
  // sends from a hardware keyboard without leaving the field. Mid-composition
  // (an IME candidate open) the Enter belongs to the input method, not to us.
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !e.isComposing) {
    e.preventDefault();
    sendMessage();
  }
  // Shift+Tab from a real keyboard cycles the agent's permission mode, same as the
  // `mode` keycap.
  if (e.key === "Tab" && e.shiftKey) {
    e.preventDefault();
    sendNamed("shift-tab");
  }
});
for (const b of document.querySelectorAll(".keycap")) {
  // Through `sendNamed`, not a bare post: a tap must queue behind whatever text or
  // held key is still buffered, or it arrives out of order.
  b.addEventListener("click", () => sendNamed(b.dataset.key));
}
function nudgeFont(d) {
  fontDelta += d;
  localStorage.setItem("plane-font-delta2", fontDelta);
  applyFont();
}
document.getElementById("font-up").addEventListener("click", () => nudgeFont(1));
document.getElementById("font-dn").addEventListener("click", () => nudgeFont(-1));

// The whole marker is the target, not just the chevron: it is a 60 px bar the thumb
// already rests near, and splitting it into a label and a small control beside the
// label would put a 24 px target inboard of a 400 px inert one.
els.smark.addEventListener("click", () => setView("roster"));

// And back: the roster's grabber pulls it down onto the session it came up over (the
// marker's session, which the poll keeps selected whenever there is one). The drag
// starts on the roster's header only, not its list (frontend, 2026-11-30): the list
// is a whole page that scrolls, and a pull from its top belongs to the browser's
// refresh. The header is rebuilt on every repaint, so the bar is looked up per drag.
sheetSwipe(els.roster, {
  grab: () => els.roster.querySelector(".rsum-grab"),
  startIn: ".rsum",
  onClose: () => { if (activeIdx !== null && document.body.dataset.view === "roster") setView("session"); },
});

let fitTimer = null;
function scheduleFit() {
  clearTimeout(fitTimer);
  // A resize moves the letterbox, so under a frame the panel has to be re-placed
  // before the text is re-fitted to it — applyFrame ends in computeFit.
  fitTimer = setTimeout(() => { framed() ? applyFrame() : computeFit(); }, 120);
}
window.addEventListener("resize", scheduleFit);
window.addEventListener("orientationchange", scheduleFit);

// ---- What this console is serving, and moving it onto the next commit ----
//
// Merging a PR changes a remote, not this box. The failure that produces is a merged
// change that appears simply not to have happened, and no amount of looking at the
// phone distinguishes it from a change that does not work. `/api/build` is the server
// answering which commit it is running; the bar is that answer surfacing on its own,
// so noticing does not depend on suspecting first.
//
// The server composes `reason` and reduces `stale`. The client prints the one and
// branches on the other. Deciding here which of `behind` and `process_stale` outranks
// the other would be a second policy about one fact, and the two would drift.

const BUILD_POLL_MS = 30000;
// Keyed to the reported state, not to the sha alone. A checkout that sits still while
// the remote moves ahead keeps its sha, so a sha-keyed dismissal would silence the bar
// permanently at exactly the moment it starts being right. `behind` is the part that
// changes when the next merge lands, which is the behaviour the spec asks for.
const BUILD_DISMISS_KEY = "plane-build-dismissed";

let buildInfo = null;
// The key for whatever the bar is currently showing. Written by renderBuildBar and
// read by the dismiss control, so ✕ dismisses the state on screen rather than
// re-deriving it from a variable a caller may not have set — which is a dismissal
// that silently does nothing, and looks exactly like one that worked.
let buildBarKey = "";
let buildFetchedAt = 0;
let buildInFlight = false;
let deployInFlight = false;

/**
 * `{ show, text, key }` — whether the bar belongs on screen, and what it says.
 *
 * Split out from the DOM so the dismissal arithmetic is testable without a document.
 * Returns `show: false` for a wheel install (`vcs: false`), where there is no checkout
 * to be behind and the running code is the only code there is.
 */
function buildBarState(info, dismissed) {
  if (!info || !info.vcs || !info.stale) return { show: false, text: "", key: "" };
  const key = `${info.sha || "?"}:${info.behind || 0}:${info.process_stale ? 1 : 0}`;
  return { show: dismissed !== key, text: info.reason || "this console is out of date", key };
}

function renderBuildBar(info) {
  if (!els.buildBar) return;
  const state = buildBarState(info, localStorage.getItem(BUILD_DISMISS_KEY));
  buildBarKey = state.key;
  if (deployInFlight) return;         // mid-deploy the bar is saying something else
  els.buildBar.hidden = !state.show;
  if (state.show) els.buildMsg.textContent = state.text;
}

/**
 * Refresh the build answer, at most every `BUILD_POLL_MS`.
 *
 * Deliberately not on its own timer: it rides the 1.2 s poll and skips most ticks. A
 * second interval would be a second thing to wedge, and the server caches this for 5 s
 * anyway, so a faster cadence buys nothing. Not awaited by the caller either — a slow
 * `/api/build` must not delay the roster, and `req` carries the abort timeout.
 */
async function refreshBuild(force) {
  if (buildInFlight) return;
  if (!force && Date.now() - buildFetchedAt < BUILD_POLL_MS) return;
  buildInFlight = true;
  try {
    const r = await req("api/build", { cache: "no-store" });
    if (!r.ok) return;
    buildInfo = await r.json();
    buildFetchedAt = Date.now();
    renderBuildBar(buildInfo);
    renderBuild(buildInfo);
  } catch (e) {
    // Leave the last answer standing. A bar that blanked whenever a poll failed would
    // read as "nothing wrong" on exactly the flaky link that makes a stale console
    // hardest to notice.
  } finally {
    buildInFlight = false;
  }
}

/**
 * Fast-forward the checkout and restart the unit serving this page.
 *
 * `/api/deploy` refuses with a 200 carrying the reason, so `data.ok` is the check and
 * `ok` is not — every refusal is a fact about the checkout to go and act on, and
 * treating it as a failed request would throw the sentence away.
 *
 * When it does restart, this page's own server dies with the response already on the
 * wire. The in-flight state stays on screen: the service worker's `controllerchange`
 * reload and the connection beacon are what come back, and pretending to a completion
 * this code will not be alive to see would be a lie in the one direction that matters.
 */
async function doDeploy() {
  if (deployInFlight) return;
  deployInFlight = true;
  if (els.buildDo) els.buildDo.disabled = true;
  if (els.adminDeploy) els.adminDeploy.disabled = true;
  // The disabled controls are dimmed; the state itself is carried in this sentence,
  // which is the ground the .4 opacity is licensed on.
  if (els.buildBar) {
    els.buildBar.hidden = false;
    els.buildMsg.textContent = "deploying — the console restarts and reconnects";
  }
  adminLog("deploy");
  try {
    const { data } = await postJson("api/deploy", {});
    if (!data.ok) {
      adminLog(data.error || "deploy refused");
      if (data.output) adminLog(data.output);
      if (els.buildMsg) els.buildMsg.textContent = data.error || "deploy refused";
      return;
    }
    adminLog(data.moved ? `deployed ${data.from} → ${data.to}` : `already at ${data.to}`);
    if (data.restarting) {
      adminLog(`restarting ${data.restarting}`);
      return;                          // this process is going away; let the reload land
    }
    if (!data.moved) {
      // Nothing moved and nothing restarted, so no reload is coming to clear this.
      localStorage.removeItem(BUILD_DISMISS_KEY);
      await refreshBuild(true);
    }
  } catch (e) {
    adminLog("deploy request failed");
    if (els.buildMsg) els.buildMsg.textContent = "deploy request failed";
  } finally {
    deployInFlight = false;
    if (els.buildDo) els.buildDo.disabled = false;
    if (els.adminDeploy) els.adminDeploy.disabled = false;
  }
}

/**
 * The settings sheet's build panel: the commit, whether or not anything is wrong with it.
 *
 * Reads `build` off the `/api/admin` payload the sheet already fetches rather than
 * asking again — the server serves the same object to both surfaces, and a second
 * request is a second answer that can disagree with the bar standing above the roster.
 */
function renderBuild(info) {
  if (!els.adminBuild || !els.adminBuildSec) return;
  els.adminBuildSec.hidden = !(info && info.vcs);
  if (!info || !info.vcs) return;
  const now = Date.now() / 1000;
  const rows = [
    ["commit", `${info.sha || "?"} on ${info.branch || "?"}`, false],
    ["subject", info.subject || "", false],
    ["upstream", info.upstream
      ? `${info.upstream} — ${info.behind ? `${info.behind} behind` : "up to date"}` +
        (info.ahead ? `, ${info.ahead} ahead` : "")
      : "no upstream", !!info.behind],
    ["process", info.process_stale
      ? `up ${fmtDur(now - info.started)}, older than the checkout`
      : `up ${fmtDur(now - info.started)}`, !!info.process_stale],
    ["tree", info.dirty ? "uncommitted changes — deploy will refuse" : "clean", !!info.dirty],
    ["fetched", info.fetched ? `${fmtDur(now - info.fetched)} ago` : "never", false],
  ];
  els.adminBuild.innerHTML = "";
  for (const [name, value, bad] of rows) {
    if (!value) continue;
    const row = document.createElement("div");
    row.className = "admin-row";
    row.innerHTML =
      `<span class="admin-name">${escapeHtml(name)}</span>` +
      `<span class="admin-state${bad ? " bad" : ""}">${escapeHtml(value)}</span>`;
    els.adminBuild.appendChild(row);
  }
}

if (els.buildDo) els.buildDo.addEventListener("click", doDeploy);
if (els.adminDeploy) els.adminDeploy.addEventListener("click", doDeploy);
/**
 * Put the bar down for the state it is currently showing.
 *
 * Dismisses `buildBarKey` — what the last render actually drew — rather than
 * recomputing a key from module state the renderer may not have written. Those two
 * came apart once already: the bar went down, nothing was stored, and the next poll
 * put it straight back up, which reads as a dismiss control that does not work.
 */
function dismissBuildBar() {
  if (buildBarKey) localStorage.setItem(BUILD_DISMISS_KEY, buildBarKey);
  els.buildBar.hidden = true;
}

document.getElementById("build-x").addEventListener("click", dismissBuildBar);

// ---- Install (add to home screen) ----
const installBar = document.getElementById("install-bar");
const installMsg = document.getElementById("install-msg");
const installDo = document.getElementById("install-do");
let deferredPrompt = null;

function inStandalone() {
  return window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
}
function showInstallBar(msg, showButton) {
  if (inStandalone() || localStorage.getItem("plane-install-dismissed") === "1") return;
  installMsg.textContent = msg;
  installDo.hidden = !showButton;
  installBar.hidden = false;
}
window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  deferredPrompt = e;
  showInstallBar("Install Thalamus as an app.", true);
});
installDo.addEventListener("click", async () => {
  if (!deferredPrompt) return;
  deferredPrompt.prompt();
  await deferredPrompt.userChoice;
  deferredPrompt = null;
  installBar.hidden = true;
});
document.getElementById("install-x").addEventListener("click", () => {
  installBar.hidden = true;
  localStorage.setItem("plane-install-dismissed", "1");
});
window.addEventListener("appinstalled", () => { installBar.hidden = true; });
// iOS Safari never fires beforeinstallprompt — guide the user to the Share sheet.
if (/iphone|ipad|ipod/i.test(navigator.userAgent) && !inStandalone()) {
  showInstallBar("Install: tap Share, then “Add to Home Screen.”", false);
}
// Android fallback: if Chrome hasn't offered the prompt after a few seconds
// (already installed, or installability check failed), point at the browser menu.
if (/android/i.test(navigator.userAgent) && !inStandalone()) {
  setTimeout(() => {
    if (!deferredPrompt && installBar.hidden) {
      showInstallBar("Install: tap ⋮ menu → “Add to Home screen” → Install.", false);
    }
  }, 4000);
}

applyFont();
computeFit();
setConn("connecting");
buildDesktopBar();
setPassthrough(passthrough);
loadFrames();

// Adaptive poll. Was `setInterval(poll, POLL_MS)`, which could stack overlapping
// requests whenever a poll outran its own interval; a self-scheduling chain can't.
// The next tick is armed from a single completion callback once the data has landed
// — never by chaining the promise back into poll() itself, which is the shape that
// starved the event loop. The floor is 100ms of real network work, so
// there is no microtask-starvation path here.
let pollTimer = null;
let pollInFlight = false;
let pollAgain = false;
let pollStartedAt = 0;
function pollDelay() {
  return (isDesktop && passthrough && Date.now() < fastUntil) ? FAST_POLL_MS : POLL_MS;
}
// Single-flight. `clearTimeout` cancels a pending *timer*; it cannot cancel a `poll()`
// that is already awaiting its fetch. Every caller here is an event — the view toggle,
// a tab becoming visible — so without this guard a tap during an in-flight poll runs a
// second one beside the first, and two responses race to paint the same pane. The
// caller's intent is "refresh now", not "refresh concurrently", so a request that
// arrives mid-flight is remembered and served the moment the current one lands.
function pollLoop() {
  clearTimeout(pollTimer);
  if (pollInFlight) {
    // A latch held longer than a request can legally take means the promise never
    // settled and never will. Releasing it costs at worst one overlapping poll;
    // holding it costs every future repaint, which is the failure this guards.
    if (pollStartedAt && Date.now() - pollStartedAt > POLL_STUCK_MS) {
      setConn("stale");
    } else {
      pollAgain = true;
      return;
    }
  }
  pollInFlight = true;
  pollStartedAt = Date.now();
  poll().finally(() => {
    pollInFlight = false;
    clearTimeout(pollTimer);
    const soon = pollAgain;
    pollAgain = false;
    pollTimer = setTimeout(pollLoop, soon ? 0 : pollDelay());
  });
}
applyView();
pollLoop();
document.addEventListener("visibilitychange", () => { if (!document.hidden) pollLoop(); });

if ("serviceWorker" in navigator) {
  const registered = navigator.serviceWorker.register("sw.js").catch(() => null);
  // The shell comes from the worker's cache, so a deploy reaches this page as a new worker:
  // it takes the page over (controllerchange) and the page reloads onto the new files. An
  // installed app can stay open for days without a navigation, which is when a browser looks
  // for a new worker by itself, so coming back to it asks too.
  // Guard: on the FIRST-ever install there was no previous controller; claiming
  // then must not reload the page out from under the user.
  let hadController = !!navigator.serviceWorker.controller;
  let newShell = false;
  const openedAt = Date.now();
  const takeShell = () => {
    if (!newShell || !mayReload(document, Date.now() - openedAt)) return;
    // Back to the session on screen, by its own address: a reload alone lands on the roster.
    const w = document.body.dataset.view === "session" && windows.find((x) => x.index === activeIdx);
    if (w && w.session_id) location.replace("./?session=" + encodeURIComponent(w.session_id));
    else location.reload();
  };
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    newShell = hadController;
    hadController = true;
    takeShell();
  });
  let askedAt = Date.now();
  document.addEventListener("visibilitychange", () => {
    takeShell();
    if (document.hidden || Date.now() - askedAt < SHELL_CHECK_MS) return;
    askedAt = Date.now();
    registered.then((reg) => reg && reg.update()).catch(() => {});
  });
}

/**
 * May the page reload onto new files now? Not over anything typed or attached and not sent, and
 * not while it is being read: only just after it opened, or while the roster is out of sight. A
 * session's page out of sight may be behind the phone's file picker, whose choice a reload
 * would lose (A0386, cites-as-live).
 */
function mayReload(doc, openMs) {
  for (const el of doc.querySelectorAll("textarea, input:not([type]), input[type=text], input[type=search]")) {
    if (el.value.trim()) return false;
  }
  if (!doc.getElementById("tray").hidden) return false;
  return openMs < JUST_OPENED_MS || (doc.hidden && doc.body.dataset.view !== "session");
}

// ---- The room dialogue ----
// A composer addressed to a ROOM instead of a window. The difference from the pane
// composer is not the fan-out, it is the blindness: sending into a window you are
// watching lets you answer a permission prompt on purpose, while a room message goes
// to members nobody is looking at, where the Enter after the text would answer a
// prompt the sender never saw. So every refusal here comes from the server's
// pre-flight — this file decides nothing about who is safe to type into, and a copy
// of that rule living in the client would be a second policy that drifts.
let dialogueRoom = null;

function openDialogue(room) {
  if (!room) return;
  dialogueRoom = room;
  els.dialogueRoom.textContent = room;
  els.dialogueLog.hidden = true;
  els.dialogueLog.textContent = "";
  els.dialogueText.value = "";
  els.dialogueGo.disabled = true;
  els.dialogue.hidden = false;
  els.dialogueText.focus();
}

function closeDialogue() {
  els.dialogue.hidden = true;
  dialogueRoom = null;
}

// `check only` is a real dry run on the server: it pre-flights every member and
// writes nothing, which is how an operator asks "would this land?" without the send
// that answers it destructively.
async function runDialogue(dryRun) {
  const text = (els.dialogueText.value || "").trim();
  if (!dialogueRoom || !text) return;
  els.dialogueGo.disabled = true;
  els.dialogueCheck.disabled = true;
  els.dialogueLog.hidden = false;
  els.dialogueLog.textContent = dryRun
    ? `checking ${dialogueRoom}…`
    : `saying to ${dialogueRoom}…`;
  const { ok, data } = await postJson("api/dispatch", {
    room: dialogueRoom,
    message: text,
    partial: !!els.dialoguePartial.checked,
    dryRun: !!dryRun,
  });
  // The refusal text names the target that refused and what to do about it, so it is
  // rendered verbatim rather than replaced with a generic failure line.
  els.dialogueLog.textContent = ok
    ? (data.note || "delivered.")
    : "refused:\n" + (data.error || "unknown error");
  els.dialogueCheck.disabled = false;
  els.dialogueGo.disabled = false;
  if (ok && !dryRun) setTimeout(poll, 200);
}

if (els.dialogueText) {
  els.dialogueText.addEventListener("input", () => {
    els.dialogueGo.disabled = !els.dialogueText.value.trim();
  });
  els.dialogueGo.addEventListener("click", () => runDialogue(false));
  els.dialogueCheck.addEventListener("click", () => runDialogue(true));
  els.dialogueX.addEventListener("click", closeDialogue);
}
