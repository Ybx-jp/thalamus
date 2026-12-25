// Thalamus console — media. What a session made, drawn in its feed, listed per session,
// opened in one viewer inside the app; and what the operator sends in.
//
// Loaded after app.js and sharing its globals (`els`, `req`, `activeIdx`, `readMode`,
// `readStateFor`, `isDesktop`, `escapeHtml`). The server decides what is media and where
// in the feed it is drawn (`transcript.Feed`); this file draws `item.media` under its
// item and nothing else. Every URL is relative, like app.js's.
//
// Built from the designer's mockup "Console media — view and send" (Penpot file
// 4f64bc64). Where the mockup is silent
// the choice made here is noted beside the code that makes it.
"use strict";

// ---- pure helpers (tests/js/media.test.mjs lifts these by name) ----

function fmtSize(n) {
  if (n === null || n === undefined) return "";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  return `${(n / 1024 / 1024 / 1024).toFixed(1)} GB`;
}

function fmtDuration(s) {
  if (!s && s !== 0) return "";
  const t = Math.round(s);
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), sec = t % 60;
  const ss = String(sec).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}

// "4 min ago", the group headers' age. Coarse on purpose: the turn number is the
// address, the age only says roughly when.
function fmtAgo(ts, now) {
  const t = Date.parse(ts || "");
  if (!t) return "";
  const s = Math.max(0, (now - t) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 2 * 86400) return "yesterday";
  return `${Math.floor(s / 86400)} days ago`;
}

// What a file that is not there is called — one rule for the feed and the list, by
// what the transcript proves. `made` is the server's: a Write, Edit or Read that
// succeeded, or a pasted picture whose source file the transcript names, so the file
// existed and has gone. Anything else — a path a command or a reply named, a render
// that ended without its output — may never have been there at all.
function missingWords(e) {
  return e.made ? "no longer at this path" : "no file at this path";
}

// The line under a name in the media list and the viewer. A state that is not "ok"
// replaces the facts, because the facts describe a file that is not there.
function mediaFacts(e) {
  if (e.state === "missing") return missingWords(e);
  if (e.state === "rendering") return "rendering";
  if (e.type === "link") return "link · opens in a browser tab";
  const bits = [e.word];
  if (e.type === "picture" && e.width && e.height) bits.push(`${e.width} × ${e.height}`);
  if ((e.type === "video" || e.type === "audio") && e.duration) bits.push(fmtDuration(e.duration));
  if (e.type === "pdf" && e.pages) bits.push(`${e.pages} page${e.pages === 1 ? "" : "s"}`);
  if (e.type === "page" && e.title) bits.push(e.title);
  if (e.size !== null && e.size !== undefined) bits.push(fmtSize(e.size));
  if (e.type === "document") bits.push("no preview here");
  if (e.streams) bits.push("streams");
  return bits.join(" · ");
}

// What one feed item draws, decided from the entries the server placed on it.
//
// Tiles: pictures and video. One or two sit at half width, three at a third; past
// three, the third tile becomes "N more" and opens the list on that turn. PDFs get a
// row of their own — a portrait first page with the caption beside it, as the mockup
// draws it — rather than a cell in a grid of landscape tiles. Documents, pages and
// audio are one-line chips. A render still running is a card whatever its type,
// because there is no file yet to make a tile of.
//
// Audio as a chip is a choice made here: the mockup draws no audio, and a chip that
// opens the native player in the viewer is the least that plays it.
function mediaLayout(list) {
  const out = { tiles: [], more: 0, cols: 2, pdfs: [], chips: [], cards: [] };
  for (const e of list || []) {
    if (e.type === "link") continue;
    if (e.state === "rendering") out.cards.push(e);
    else if (e.type === "picture" || e.type === "video") out.tiles.push(e);
    else if (e.type === "pdf") out.pdfs.push(e);
    else out.chips.push(e);
  }
  if (out.tiles.length === 3) out.cols = 3;
  if (out.tiles.length > 3) {
    out.more = out.tiles.length - 2;
    out.tiles = out.tiles.slice(0, 2);
    out.cols = 3;
  }
  return out;
}

// The filter chips, in the mockup's order. PDFs count as documents (the mockup's
// "documents 2" is a deck and a PDF). Audio has its own, the designer's call: under
// "video" the word would say something false. Every chip but "all" is drawn only when
// the session has something of its kind, so the row grows only with what is there.
const MEDIA_FILTERS = [
  ["all", "all", () => true],
  ["pictures", "pictures", (e) => e.type === "picture"],
  ["video", "video", (e) => e.type === "video"],
  ["audio", "audio", (e) => e.type === "audio"],
  ["documents", "documents", (e) => e.type === "document" || e.type === "pdf"],
  ["pages", "pages", (e) => e.type === "page"],
  ["links", "links", (e) => e.type === "link"],
];

function filterCounts(items) {
  const out = {};
  for (const [key, , test] of MEDIA_FILTERS) out[key] = items.filter(test).length;
  return out;
}

// Rows for the list: newest first, grouped by turn, and a numbered sequence of pictures
// folded to a single row (designer, media list Read me, 2026-11-29). Thirty-one frames
// are one thing the session made, and listing them one by one buries the deck beside
// them; six unrelated pictures one call named are six things, and folding them read as
// five missing.

// A picture's sequence pattern: its name with its last run of digits replaced
// (frame-001.png and frame-031.png are both "frame-#.png"), or "" when the name has
// no digits to number it by.
function seqKey(name) {
  const s = String(name || "");
  const m = s.match(/^(.*\D|)(\d+)(\D*)$/);
  return m ? `${m[1]}#${m[3]}` : "";
}

// Its number in that sequence: the run of digits seqKey replaces.
function seqNum(name) {
  const m = String(name || "").match(/(\d+)(\D*)$/);
  return m ? parseInt(m[1], 10) : 0;
}

// A sequence is every picture in one item with the same pattern, wherever it sits in
// the item; four or more fold. The folded row sits where its newest member would, and
// holds its pictures by number, ascending, so its name reads lowest … highest. A gap in
// the numbering does not split it: the count says how many there are.
const FOLD_AT = 4;

function groupMedia(items) {
  const seqOf = (e) => (e.type === "picture" && e.state === "ok" && seqKey(e.name)
    ? `${e.item}\u0000${seqKey(e.name)}` : "");
  const size = new Map();
  for (const e of items) {
    const k = seqOf(e);
    if (k) size.set(k, (size.get(k) || 0) + 1);
  }
  const groups = [];
  for (const e of items) {
    let g = groups[groups.length - 1];
    if (!g || g.turn !== e.turn) {
      g = { turn: e.turn, ts: e.ts, jump: e.jump, item: e.item, rows: [], folds: new Map() };
      groups.push(g);
    }
    if (e.item < g.item) g.item = e.item;
    g.jump = g.jump && e.jump;
    const k = seqOf(e);
    if (k && size.get(k) >= FOLD_AT) {
      let row = g.folds.get(k);
      if (!row) { row = { run: [] }; g.folds.set(k, row); g.rows.push(row); }
      row.run.push(e);
    } else {
      g.rows.push({ entry: e });
    }
  }
  for (const g of groups) {
    for (const r of g.rows) if (r.run) r.run.sort((a, b) => seqNum(a.name) - seqNum(b.name));
    delete g.folds;
  }
  return groups;
}

// What the viewer can step through: things it can show. Documents open their sheet and
// links a tab, so stepping onto one would be a stop with nothing on it.
function viewable(e) {
  return e.state === "ok" &&
    (e.type === "picture" || e.type === "video" || e.type === "audio" || e.type === "pdf" || e.type === "page");
}

// ---- URLs ----

function mediaUrl(what, idx, sid, m, extra) {
  return `api/media/${what}?index=${idx}&sid=${encodeURIComponent(sid || "")}&m=${m}` + (extra || "");
}
function pageUrl(idx, sid, e) {
  return `api/media/doc/${idx}/${encodeURIComponent(sid || "")}/${e.m}/${encodeURIComponent(e.name)}`;
}

// ---- the feed ----

function mediaHost(el) {
  let host = el.querySelector(":scope > .rd-media");
  if (!host) {
    host = document.createElement("div");
    host.className = "rd-media";
    el.appendChild(host);
  }
  return host;
}

function renderItemMedia(el, idx, it) {
  const list = (it.media || []).filter((e) => e.type !== "link");
  const existing = el.querySelector(":scope > .rd-media");
  if (!list.length) { if (existing) existing.remove(); return; }
  const host = mediaHost(el);
  host.textContent = "";
  const sid = readStateFor(idx).sid;
  const lay = mediaLayout(list);
  const userTurn = it.kind === "user";

  if (lay.tiles.length) {
    const grid = document.createElement("div");
    grid.className = "mt-grid cols-" + lay.cols;
    for (const e of lay.tiles) grid.appendChild(mediaTile(idx, sid, e, userTurn));
    if (lay.more) {
      const more = document.createElement("button");
      more.type = "button";
      more.className = "mt-tile mt-more";
      more.innerHTML = `<span class="mt-frame"><span class="mt-more-n"></span><span class="mt-more-w">in media</span></span>`;
      more.querySelector(".mt-more-n").textContent = `${lay.more} more`;
      more.addEventListener("click", () => openMediaList(idx, it.turn));
      grid.appendChild(more);
    }
    host.appendChild(grid);
  }
  // PDFs and chips in the order the turn made them, as the mockup draws the deck's
  // chip above the notes PDF written after it.
  for (const e of list) {
    if (lay.pdfs.includes(e)) host.appendChild(pdfRow(idx, sid, e));
    else if (lay.chips.includes(e)) host.appendChild(mediaChip(idx, sid, e));
  }
  for (const e of lay.cards) host.appendChild(renderCard(e));
}

function caption(e, userTurn) {
  // The operator's own picture is captioned with the path it was sent as, small and
  // faint: it is the one fact the session read, and the name alone does not say where.
  const name = userTurn || e.caption === "path" ? (e.short || e.name) : e.name;
  return [name, fmtSize(e.size)].filter(Boolean).join(" · ");
}

function mediaTile(idx, sid, e, userTurn) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "mt-tile mt-" + e.type;
  const frame = document.createElement("span");
  frame.className = "mt-frame";
  const cap = document.createElement("span");
  cap.className = "mt-cap";
  cap.textContent = caption(e, userTurn);
  b.append(frame, cap);
  if (e.state === "missing") { missingTile(b, e); return b; }
  const img = document.createElement("img");
  img.alt = e.name;
  img.loading = "lazy";
  img.decoding = "async";
  img.src = mediaUrl("thumb", idx, sid, e.m);
  // Deleted or moved since the turn was written: the feed item has not changed, so
  // the 404 is the first anyone hears of it.
  img.addEventListener("error", () => missingTile(b, e));
  frame.appendChild(img);
  if (e.type === "video") {
    const play = document.createElement("span");
    play.className = "mt-play";
    play.setAttribute("aria-hidden", "true");
    frame.appendChild(play);
    if (e.duration) {
      const d = document.createElement("span");
      d.className = "mt-dur";
      d.textContent = fmtDuration(e.duration);
      frame.appendChild(d);
    }
  }
  if (e.streams) {
    const s = document.createElement("span");
    s.className = "mt-cap2";
    s.textContent = "streams, no download";
    b.appendChild(s);
  }
  b.addEventListener("click", () => openViewer(idx, e));
  return b;
}

function missingTile(b, e) {
  b.classList.add("mt-missing");
  b.disabled = true;
  const frame = b.querySelector(".mt-frame");
  frame.textContent = "";
  const n = document.createElement("span");
  n.className = "mt-miss-name";
  n.textContent = e.name;
  const w = document.createElement("span");
  w.className = "mt-miss-word";
  w.textContent = missingWords(e);
  frame.append(n, w);
  b.querySelector(".mt-cap").textContent = e.short || e.name;
}

function pdfRow(idx, sid, e) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "mt-pdf";
  b.innerHTML = `<span class="mt-page"></span><span class="mt-pdf-text"><span class="mt-name"></span><span class="mt-sub"></span></span>`;
  b.querySelector(".mt-name").textContent = e.name;
  b.querySelector(".mt-sub").textContent = mediaFacts(e);
  if (e.state === "missing") { b.disabled = true; b.classList.add("mt-missing"); return b; }
  const img = document.createElement("img");
  img.alt = "";
  img.loading = "lazy";
  img.src = mediaUrl("thumb", idx, sid, e.m);
  img.addEventListener("error", () => {
    img.remove();
    b.classList.add("mt-missing");
    b.querySelector(".mt-sub").textContent = missingWords(e);
    b.disabled = true;
  });
  b.querySelector(".mt-page").appendChild(img);
  b.addEventListener("click", () => openViewer(idx, e));
  return b;
}

function mediaChip(idx, sid, e) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "mt-chip";
  b.innerHTML = `<span class="mt-word"></span><span class="mt-name"></span><span class="mt-size"></span>`;
  b.querySelector(".mt-word").textContent = e.word;
  b.querySelector(".mt-name").textContent = e.name;
  b.querySelector(".mt-size").textContent = e.state === "missing" ? missingWords(e) : fmtSize(e.size);
  if (e.state === "missing") { b.disabled = true; return b; }
  b.addEventListener("click", () => (e.type === "document" ? openDocSheet(idx, e) : openViewer(idx, e)));
  return b;
}

function renderCard(e) {
  const c = document.createElement("div");
  c.className = "mt-card";
  const head = document.createElement("div");
  head.className = "mt-card-head";
  const word = document.createElement("span");
  const path = document.createElement("span");
  path.className = "mt-card-path";
  path.textContent = e.short || e.name;
  const note = document.createElement("div");
  note.className = "mt-card-note";
  // No percentage: the transcript has no progress to show, and a bar nobody can fill
  // honestly is worse than the word.
  word.className = "mt-rendering";
  word.textContent = "rendering";
  note.textContent = "Not written yet. It shows here when the file lands.";
  head.append(word, path);
  c.append(head, note);
  return c;
}

// ---- overlays and the back gesture ----
//
// The installed PWA has no back bar, so Android's back gesture is the only "back" it
// has. Each overlay pushes a history entry; the gesture pops it and closes the overlay,
// and every on-screen close goes through `history.back()` so the two paths are one.
const overlayStack = [];
let afterPop = null;

function pushOverlay(name, close) {
  overlayStack.push({ name, close });
  history.pushState({ overlay: name, depth: overlayStack.length }, "");
}
// One `popstate` can stand for several entries (`history.go(-2)`), so the state landed
// on says how many overlays remain, not the event count.
window.addEventListener("popstate", (ev) => {
  const depth = (ev.state && ev.state.depth) || 0;
  while (overlayStack.length > depth) overlayStack.pop().close();
  if (afterPop) { const run = afterPop; afterPop = null; run(); }
});
function closeOverlay(name) {
  const at = overlayStack.findIndex((o) => o.name === name);
  if (at < 0) return;
  history.go(-(overlayStack.length - at));
}
// Close every overlay, then run `then` on the feed underneath.
function closeAllOverlays(then) {
  if (!overlayStack.length) { then(); return; }
  afterPop = then;
  history.go(-overlayStack.length);
}

// ---- the session's media list ----

const mediaCache = { idx: null, sid: null, items: null, at: 0, count: -1 };
let mediaFilter = "all";
let mediaTurn = null;

async function loadMedia(idx, force) {
  const st = readStateFor(idx);
  const fresh = mediaCache.idx === idx && mediaCache.sid === st.sid &&
    mediaCache.count === st.mediaCount && Date.now() - mediaCache.at < 30000;
  if (fresh && !force && mediaCache.items) return mediaCache.items;
  const r = await req(`api/media?index=${idx}`, { cache: "no-store" });
  if (!r.ok) throw new Error(r.status);
  const d = await r.json();
  Object.assign(mediaCache, { idx, sid: d.session_id, items: d.items || [], at: Date.now(), count: st.mediaCount });
  if (!st.sid) st.sid = d.session_id;
  return mediaCache.items;
}

const MEDIA_COUNT_MS = 15000;
let mediaCountAt = { idx: null, at: 0, busy: false };

async function refreshMediaCount(idx) {
  if (document.body.dataset.view !== "session" || mediaCountAt.busy) return;
  if (mediaCountAt.idx === idx && Date.now() - mediaCountAt.at < MEDIA_COUNT_MS) return;
  mediaCountAt = { idx, at: Date.now(), busy: true };
  try {
    // A `since` past any seq asks for no items: the reply is the counters alone.
    const r = await req(`api/read?index=${idx}&since=${Number.MAX_SAFE_INTEGER}`, { cache: "no-store" });
    const d = await r.json();
    if (d.available) {
      const st = readStateFor(idx);
      st.mediaCount = d.media_count || 0;
      if (idx === activeIdx) updateMediaButton();
    }
  } catch (e) {
    // The count is a convenience; the next tick asks again.
  } finally {
    mediaCountAt.busy = false;
  }
}

function updateMediaButton() {
  const btn = document.getElementById("media-btn");
  if (!btn) return;
  const st = activeIdx === null ? null : readStateFor(activeIdx);
  const n = st ? st.mediaCount || 0 : 0;
  // Nothing made is drawn as nothing: a "media 0" would be a standing word for an
  // empty list.
  btn.hidden = !n;
  btn.querySelector(".media-n").textContent = String(n);
}

function openMediaList(idx, turn) {
  const panel = document.getElementById("media");
  mediaTurn = turn === undefined ? null : turn;
  mediaFilter = "all";
  if (panel.hidden) {
    panel.hidden = false;
    document.body.classList.add("media-open");
    document.getElementById("media-btn").classList.add("on");
    pushOverlay("media", hideMediaList);
  }
  renderMediaList(idx, true);
}

function hideMediaList() {
  document.getElementById("media").hidden = true;
  document.body.classList.remove("media-open");
  document.getElementById("media-btn").classList.remove("on");
}

async function renderMediaList(idx, force) {
  const body = document.getElementById("media-body");
  const sub = document.getElementById("media-sub");
  let items;
  try {
    items = await loadMedia(idx, force);
  } catch (e) {
    body.textContent = "Could not load this session's media.";
    return;
  }
  const w = windows.find((x) => x.index === idx);
  const scoped = mediaTurn === null ? items : items.filter((e) => e.turn === mediaTurn);
  const counts = filterCounts(scoped);
  sub.textContent = [w ? w.name : "", mediaTurn === null ? "" : `turn ${mediaTurn}`,
    `${scoped.length} item${scoped.length === 1 ? "" : "s"}, newest first`].filter(Boolean).join(" · ");

  const chips = document.getElementById("media-chips");
  chips.textContent = "";
  if (mediaTurn !== null) {
    const t = document.createElement("button");
    t.type = "button";
    t.className = "md-chip on";
    t.textContent = `turn ${mediaTurn} ✕`;
    t.setAttribute("aria-label", `showing turn ${mediaTurn} only — show every turn`);
    t.addEventListener("click", () => { mediaTurn = null; renderMediaList(idx); });
    chips.appendChild(t);
  }
  for (const [key, label] of MEDIA_FILTERS) {
    if (key !== "all" && !counts[key]) continue;
    const c = document.createElement("button");
    c.type = "button";
    c.className = "md-chip" + (mediaFilter === key ? " on" : "");
    c.setAttribute("aria-pressed", String(mediaFilter === key));
    c.innerHTML = `<span></span> <b></b>`;
    c.querySelector("span").textContent = label;
    c.querySelector("b").textContent = String(counts[key]);
    c.addEventListener("click", () => { mediaFilter = key; renderMediaList(idx); });
    chips.appendChild(c);
  }

  const test = (MEDIA_FILTERS.find((f) => f[0] === mediaFilter) || MEDIA_FILTERS[0])[2];
  const shown = scoped.filter(test);
  body.textContent = "";
  if (!shown.length) {
    const none = document.createElement("p");
    none.className = "md-none";
    none.textContent = "Nothing of this kind in this session.";
    body.appendChild(none);
    return;
  }
  const now = Date.now();
  for (const g of groupMedia(shown)) {
    const head = document.createElement("div");
    head.className = "md-group";
    const label = document.createElement("span");
    label.textContent = [`turn ${g.turn}`, fmtAgo(g.ts, now)].filter(Boolean).join(" · ");
    head.appendChild(label);
    if (g.jump) {
      const j = document.createElement("button");
      j.type = "button";
      j.className = "md-jump";
      j.textContent = "jump to turn";
      j.addEventListener("click", () => jumpToTurn(idx, g.turn, g.item));
      head.appendChild(j);
    }
    body.appendChild(head);
    for (const r of g.rows) body.appendChild(r.run ? runRow(idx, r.run) : listRow(idx, r.entry));
  }
}

function listIcon(idx, e) {
  const icon = document.createElement("span");
  icon.className = "md-icon";
  if (e.state !== "ok") return icon;              // an empty outline: there is no file
  if (e.type === "picture" || e.type === "video" || e.type === "pdf") {
    const img = document.createElement("img");
    img.alt = "";
    img.loading = "lazy";
    img.src = mediaUrl("thumb", idx, mediaCache.sid, e.m);
    img.addEventListener("error", () => img.remove());
    icon.appendChild(img);
    if (e.type === "video") {
      const p = document.createElement("span");
      p.className = "mt-play small";
      icon.appendChild(p);
    }
  } else {
    icon.classList.add("md-icon-word");
    icon.textContent = e.word;
  }
  return icon;
}

function listRow(idx, e) {
  const row = document.createElement(e.type === "link" ? "a" : "button");
  row.className = "md-row";
  if (e.type === "link") {
    row.href = e.short;
    row.target = "_blank";
    row.rel = "noopener noreferrer";
  } else {
    row.type = "button";
  }
  const text = document.createElement("span");
  text.className = "md-text";
  const name = document.createElement("span");
  name.className = "md-name";
  // Links are cut in the middle: two links into one app differ at their end.
  fillName(name, e.type === "link" ? e.short.replace(/^https?:\/\//, "") : e.name, 14);
  const facts = document.createElement("span");
  facts.className = "md-facts";
  facts.textContent = mediaFacts(e);
  text.append(name, facts);
  row.append(listIcon(idx, e), text);
  if (e.type !== "link") {
    if (e.state !== "ok") row.disabled = true;
    else row.addEventListener("click", () =>
      (e.type === "document" ? openDocSheet(idx, e) : openViewer(idx, e)));
  }
  return row;
}

function runRow(idx, run) {
  const first = run[0], last = run[run.length - 1];   // by number, ascending
  const row = document.createElement("button");
  row.type = "button";
  row.className = "md-row";
  const text = document.createElement("span");
  text.className = "md-text";
  const name = document.createElement("span");
  name.className = "md-name";
  name.textContent = `${first.name} … ${last.name}`;
  const facts = document.createElement("span");
  facts.className = "md-facts";
  const total = run.reduce((a, e) => a + (e.size || 0), 0);
  facts.textContent = `${run.length} pictures · ${fmtSize(total)}`;
  text.append(name, facts);
  // Two offset tiles behind the thumbnail, so the row reads as a set.
  const stack = document.createElement("span");
  stack.className = "md-stack";
  stack.appendChild(listIcon(idx, first));
  row.append(stack, text);
  row.addEventListener("click", () => openViewer(idx, first));
  return row;
}

function jumpToTurn(idx, turn, fromItem) {
  // Out of every overlay first: the feed is underneath them. On a desktop the list is
  // a panel beside the feed, not over it, so it stays open there.
  if (isDesktop && overlayStack.length === 1 && overlayStack[0].name === "media") {
    scrollToTurn(idx, turn, fromItem);
    return;
  }
  closeAllOverlays(() => scrollToTurn(idx, turn, fromItem));
}

async function scrollToTurn(idx, turn, fromItem) {
  if (!readMode) setReadMode(true);
  const st = readStateFor(idx);
  const loaded = () => st.order.find((id) => { const it = st.items.get(id); return it && it.turn === turn && !it.sidechain; });
  if (loaded() === undefined && fromItem) {
    // Older than the cold-open tail: ask for everything from that turn on.
    try {
      const r = await req(`api/read?index=${idx}&from=${fromItem}`, { cache: "no-store" });
      const d = await r.json();
      for (const it of d.items || []) {
        if (!st.items.has(it.id)) st.order.push(it.id);
        st.items.set(it.id, it);
      }
      st.order.sort((a, b) => a - b);
      renderRead(idx);
    } catch (e) { /* the scroll below lands on whatever is loaded */ }
  }
  const id = loaded();
  const node = id === undefined ? null : st.nodes.get(id);
  if (node) node.scrollIntoView({ block: "start" });
}

// ---- the viewer ----

const viewer = { idx: null, seq: [], at: 0, zoom: null };

async function openViewer(idx, e) {
  const el = document.getElementById("viewer");
  viewer.idx = idx;
  viewer.seq = [e];
  viewer.at = 0;
  if (el.hidden) {
    el.hidden = false;
    document.body.classList.add("viewer-open");
    pushOverlay("viewer", hideViewer);
  }
  showInViewer();
  // The sequence to step through is the whole session's, fetched behind the first
  // picture rather than before it, so a tap opens at once.
  try {
    const items = (await loadMedia(idx)).filter(viewable);
    const at = items.findIndex((x) => x.m === e.m);
    if (viewer.idx === idx && viewer.seq[viewer.at] && viewer.seq[viewer.at].m === e.m) {
      viewer.seq = at < 0 ? [e] : items;
      viewer.at = Math.max(0, at);
      // The list's entry carries what the feed's does not — a PDF's page count, a
      // picture's size — so a PDF is redrawn with every page once it is known.
      if (e.type === "pdf" && at >= 0 && items[at].pages && !e.pages) showInViewer();
      else updateViewerChrome();
    }
  } catch (err) { /* stepping stays off; the item itself is already showing */ }
}

function hideViewer() {
  const el = document.getElementById("viewer");
  el.hidden = true;
  document.body.classList.remove("viewer-open");
  // Stop a playing video rather than leaving it talking behind the feed.
  document.getElementById("viewer-stage").textContent = "";
  viewer.zoom = null;
}

function stepViewer(d) {
  const next = viewer.at + d;
  if (next < 0 || next >= viewer.seq.length) return;
  viewer.at = next;
  showInViewer();
}

function updateViewerChrome() {
  const e = viewer.seq[viewer.at];
  const sid = mediaCache.idx === viewer.idx ? mediaCache.sid : readStateFor(viewer.idx).sid;
  document.getElementById("viewer-name").textContent = e.name;
  document.getElementById("viewer-sub").textContent =
    [`turn ${e.turn}`, mediaFacts(e).replace(/^[^·]*·\s*/, "")].filter(Boolean).join(" · ");
  const n = viewer.seq.length;
  const pos = n > 1 ? `${viewer.at + 1} of ${n}` : "";
  document.getElementById("viewer-pos").textContent = e.type === "pdf" && !isDesktop ? pdfPos(e, 1) : pos;
  document.getElementById("viewer-deskpos").textContent =
    [pos, n > 1 ? "← → for the next one" : "", e.type === "video" ? "space plays" : ""].filter(Boolean).join(" · ");
  document.getElementById("viewer-prev").hidden = viewer.at === 0;
  document.getElementById("viewer-next").hidden = viewer.at >= n - 1;

  // The secondary action: save for what the phone can keep, "open in browser" for a
  // PDF (its own viewer, which can search and select), "open in a tab" for a page.
  const alt = document.getElementById("viewer-alt");
  const dalt = document.getElementById("viewer-desk-alt");
  const file = mediaUrl("file", viewer.idx, sid, e.m);
  for (const a of [alt, dalt]) {
    a.removeAttribute("download");
    a.target = "_blank";
    a.rel = "noopener";
    if (e.type === "pdf") { a.textContent = "open in browser"; a.href = file; }
    else if (e.type === "page") { a.textContent = "open in a tab"; a.href = pageUrl(viewer.idx, sid, e); }
    else { a.textContent = "save"; a.href = file + "&download=1"; a.setAttribute("download", e.name); a.removeAttribute("target"); }
  }
  const notice = document.getElementById("viewer-notice");
  notice.hidden = e.type !== "page";
  notice.textContent = "shown sandboxed — its scripts can't reach the console";
  const hint = document.getElementById("viewer-hint");
  hint.textContent = e.type === "picture" ? (n > 1 ? "pinch to zoom · swipe for the next one" : "pinch to zoom")
    : e.type === "video" ? "the phone's own player · turn it sideways for full screen" : "";
}

function pdfPos(e, page) {
  return e.pages ? `page ${page} of ${e.pages}` : "";
}

function showInViewer() {
  const e = viewer.seq[viewer.at];
  const stage = document.getElementById("viewer-stage");
  const sid = mediaCache.idx === viewer.idx && mediaCache.sid ? mediaCache.sid : readStateFor(viewer.idx).sid;
  stage.textContent = "";
  stage.className = "vw-stage vw-" + e.type;
  viewer.zoom = null;
  const file = mediaUrl("file", viewer.idx, sid, e.m);
  if (e.type === "picture") {
    const img = document.createElement("img");
    img.alt = e.name;
    img.src = file;
    img.draggable = false;
    stage.appendChild(img);
    viewer.zoom = { img, scale: 1, x: 0, y: 0 };
  } else if (e.type === "video" || e.type === "audio") {
    const v = document.createElement(e.type);
    v.controls = true;
    v.preload = "metadata";
    v.setAttribute("playsinline", "");
    v.src = file;
    stage.appendChild(v);
  } else if (e.type === "pdf" && isDesktop) {
    // On a desktop the browser's own PDF viewer is the better reader — search, select,
    // zoom — and nothing about a lightbox needs page images. The mockup draws the PDF
    // only on the phone; this is the desktop half of that choice.
    const f = document.createElement("iframe");
    f.src = file;
    f.title = e.name;
    stage.appendChild(f);
  } else if (e.type === "pdf") {
    renderPdfPages(stage, e, sid);
  } else if (e.type === "page") {
    const f = document.createElement("iframe");
    // Belt and braces with the server's CSP sandbox: either alone gives the page an
    // opaque origin.
    f.setAttribute("sandbox", "allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox");
    f.src = pageUrl(viewer.idx, sid, e);
    f.title = e.name;
    stage.appendChild(f);
  }
  updateViewerChrome();
}

function renderPdfPages(stage, e, sid) {
  const pages = e.pages || 1;
  const pos = document.getElementById("viewer-pos");
  // The topmost page at least half in view is the one being read.
  const visible = new Set();
  const seen = new IntersectionObserver((entries) => {
    for (const x of entries) {
      if (x.isIntersecting) visible.add(+x.target.dataset.page);
      else visible.delete(+x.target.dataset.page);
    }
    if (visible.size) pos.textContent = pdfPos(e, Math.min(...visible));
  }, { root: stage, threshold: 0.5 });
  for (let p = 1; p <= pages; p++) {
    const img = document.createElement("img");
    img.alt = `${e.name}, page ${p}`;
    img.loading = p <= 2 ? "eager" : "lazy";
    img.dataset.page = String(p);
    img.src = mediaUrl("page", viewer.idx, sid, e.m, `&p=${p}`);
    stage.appendChild(img);
    seen.observe(img);
  }
}

// Pinch to zoom, drag to pan when zoomed, swipe to step when not, double-tap to toggle.
// Pointer events rather than touch events, so the same code serves a mouse.
(function wireZoom() {
  const stage = document.getElementById("viewer-stage");
  if (!stage) return;
  const pts = new Map();
  let start = null, lastTap = 0;
  const apply = (z) => { z.img.style.transform = `translate(${z.x}px, ${z.y}px) scale(${z.scale})`; };
  const dist = () => { const [a, b] = [...pts.values()]; return Math.hypot(a.x - b.x, a.y - b.y); };
  stage.addEventListener("pointerdown", (ev) => {
    const z = viewer.zoom;
    if (!z) return;
    pts.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
    try { stage.setPointerCapture(ev.pointerId); } catch (e) { /* the pointer already ended */ }
    if (pts.size === 2) start = { pinch: dist(), scale: z.scale, x: z.x, y: z.y };
    else start = { x0: ev.clientX, y0: ev.clientY, x: z.x, y: z.y, scale: z.scale };
  });
  stage.addEventListener("pointermove", (ev) => {
    const z = viewer.zoom;
    if (!z || !pts.has(ev.pointerId) || !start) return;
    pts.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
    if (pts.size === 2 && start.pinch) {
      z.scale = Math.min(6, Math.max(1, start.scale * dist() / start.pinch));
      if (z.scale === 1) { z.x = 0; z.y = 0; }
    } else if (pts.size === 1 && start.x0 !== undefined) {
      const dx = ev.clientX - start.x0, dy = ev.clientY - start.y0;
      if (z.scale > 1) { z.x = start.x + dx; z.y = start.y + dy; }
      else { z.x = dx; z.y = 0; }               // follow the finger while swiping
    }
    apply(z);
  });
  const end = (ev) => {
    const z = viewer.zoom;
    if (!pts.has(ev.pointerId)) return;
    pts.delete(ev.pointerId);
    if (!z || !start) return;
    if (pts.size === 0 && start.x0 !== undefined && z.scale === 1) {
      const dx = ev.clientX - start.x0, dy = ev.clientY - start.y0;
      z.x = 0;
      apply(z);
      if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy)) { stepViewer(dx < 0 ? 1 : -1); start = null; return; }
      if (Math.abs(dx) < 8 && Math.abs(dy) < 8) {
        const now = Date.now();
        if (now - lastTap < 300) { z.scale = 2.5; apply(z); lastTap = 0; }
        else lastTap = now;
      }
    } else if (pts.size === 0 && start.x0 !== undefined && z.scale > 1 &&
               Math.abs(ev.clientX - start.x0) < 8 && Math.abs(ev.clientY - start.y0) < 8) {
      const now = Date.now();
      if (now - lastTap < 300) { z.scale = 1; z.x = 0; z.y = 0; apply(z); lastTap = 0; }
      else lastTap = now;
    }
    start = pts.size === 1 ? { x0: [...pts.values()][0].x, y0: [...pts.values()][0].y, x: z.x, y: z.y, scale: z.scale } : null;
  };
  stage.addEventListener("pointerup", end);
  stage.addEventListener("pointercancel", end);
})();

// The desktop lightbox's keys: Esc closes, the arrows step, space plays. Registered on
// `window` in the capture phase, which runs before any listener on `document` whatever
// the load order, so a key an overlay takes never also reaches the pane passthrough
// (app.js), which would send it to the session: Esc there interrupts a running turn.
window.addEventListener("keydown", (ev) => {
  if (document.getElementById("viewer").hidden) {
    if (ev.key === "Escape" && !document.getElementById("media").hidden &&
        !typingInField()) { ev.preventDefault(); ev.stopImmediatePropagation(); closeOverlay("media"); }
    if (ev.key === "Escape" && !document.getElementById("docsheet").hidden) {
      ev.preventDefault(); ev.stopImmediatePropagation(); closeOverlay("docsheet");
    }
    return;
  }
  if (ev.key === "Escape") { ev.preventDefault(); ev.stopImmediatePropagation(); closeOverlay("viewer"); return; }
  if (ev.key === "ArrowRight") { ev.preventDefault(); ev.stopImmediatePropagation(); stepViewer(1); return; }
  if (ev.key === "ArrowLeft") { ev.preventDefault(); ev.stopImmediatePropagation(); stepViewer(-1); return; }
  if (ev.key === " ") {
    const v = document.querySelector("#viewer-stage video, #viewer-stage audio");
    ev.preventDefault();
    ev.stopImmediatePropagation();
    if (v) { if (v.paused) v.play().catch(() => {}); else v.pause(); }
  }
}, true);

// ---- the document sheet ----

function openDocSheet(idx, e) {
  const sheet = document.getElementById("docsheet");
  const sid = mediaCache.idx === idx && mediaCache.sid ? mediaCache.sid : readStateFor(idx).sid;
  document.getElementById("doc-name").textContent = e.name;
  document.getElementById("doc-sub").textContent =
    [e.word, fmtSize(e.size), `written in turn ${e.turn}`].filter(Boolean).join(" · ");
  const go = document.getElementById("doc-open");
  go.href = mediaUrl("file", idx, sid, e.m, "&download=1");
  go.setAttribute("download", e.name);
  document.getElementById("doc-ask").onclick = () => {
    // Fills the composer and does not send: what reaches a live prompt is always
    // something the operator committed.
    closeOverlay("docsheet");
    els.msg.value = `Export ${e.name} as a PDF so I can read it here.`;
    autosize();
    updateHints();
    els.msg.focus();
  };
  if (sheet.hidden) {
    sheet.hidden = false;
    pushOverlay("docsheet", () => { sheet.hidden = true; });
  }
}

// ---- attach ----
//
// An upload lands in a tray above the input line and waits there. Its path reaches the
// session only on SEND, with the operator's text — the mockup's departure from the
// brief, which typed it on upload: nothing reaches a live prompt until he commits.

const tray = [];   // {id, file, name, size, loaded, state: "uploading"|"ready"|"failed", path, error, xhr, url, how}
let trayId = 0;

function trayBusy() {
  return tray.some((t) => t.state !== "ready");
}

function attachFiles(files, how) {
  for (const file of files) {
    let name = file.name || "";
    // A pasted screenshot arrives named "image.png"; the time it was taken says more.
    if (how === "pasted" && (!name || /^image\.\w+$/.test(name))) {
      const d = new Date();
      const ext = (file.type.split("/")[1] || "png").replace("jpeg", "jpg");
      name = `screenshot ${String(d.getHours()).padStart(2, "0")}-${String(d.getMinutes()).padStart(2, "0")}.${ext}`;
    }
    const t = { id: ++trayId, file, name: name || "upload", size: file.size, loaded: 0,
                state: "uploading", path: "", error: "", xhr: null, url: "", how };
    if (/^image\//.test(file.type)) t.url = URL.createObjectURL(file);
    tray.push(t);
    upload(t);
  }
  renderTray();
}

function upload(t) {
  // XMLHttpRequest, not fetch: fetch reports no upload progress, and the tray's bar is
  // the whole of what this state shows.
  const x = new XMLHttpRequest();
  t.xhr = x;
  x.open("POST", `api/upload?name=${encodeURIComponent(t.name)}`);
  x.upload.onprogress = (ev) => { t.loaded = ev.loaded; renderTray(); };
  x.onload = () => {
    let d = {};
    try { d = JSON.parse(x.responseText); } catch (e) { /* reported below */ }
    if (x.status === 200 && d.path) { t.state = "ready"; t.path = d.path; t.loaded = t.size; }
    else { t.state = "failed"; t.error = d.error || `the console answered ${x.status}`; }
    renderTray();
  };
  x.onerror = () => { t.state = "failed"; t.error = "the upload did not reach the console"; renderTray(); };
  x.send(t.file);
}

function removeFromTray(id) {
  const at = tray.findIndex((t) => t.id === id);
  if (at < 0) return;
  const [t] = tray.splice(at, 1);
  if (t.state === "uploading" && t.xhr) t.xhr.abort();
  if (t.url) URL.revokeObjectURL(t.url);
  renderTray();
}

function renderTray() {
  const host = document.getElementById("tray");
  host.textContent = "";
  host.hidden = !tray.length;
  for (const t of tray) {
    const row = document.createElement("div");
    row.className = "tray-item tray-" + t.state;
    const thumb = document.createElement("span");
    thumb.className = "tray-thumb";
    if (t.url) { const i = document.createElement("img"); i.alt = ""; i.src = t.url; thumb.appendChild(i); }
    const text = document.createElement("span");
    text.className = "tray-text";
    const name = document.createElement("span");
    name.className = "tray-name";
    name.textContent = t.name;
    const st = document.createElement("span");
    st.className = "tray-state";
    if (t.state === "uploading") {
      st.textContent = `uploading · ${fmtSize(t.loaded)} of ${fmtSize(t.size)}`;
    } else if (t.state === "ready") {
      const w = document.createElement("span");
      w.className = "tray-ready";
      w.textContent = "ready";
      st.append(w, [t.how === "pasted" ? " · pasted" : t.how === "dropped" ? " · dropped" : "",
        ` · ${fmtSize(t.size)}`].join(""));
    } else {
      const w = document.createElement("span");
      w.className = "tray-failed";
      w.textContent = "failed";
      st.append(w, ` — ${t.error}`);
    }
    text.append(name, st);
    if (t.state === "uploading") {
      const bar = document.createElement("span");
      bar.className = "tray-bar";
      const fill = document.createElement("span");
      fill.style.width = `${t.size ? Math.round(100 * t.loaded / t.size) : 0}%`;
      bar.appendChild(fill);
      text.appendChild(bar);
    }
    const x = document.createElement("button");
    x.type = "button";
    x.className = "tray-x";
    x.textContent = "✕";
    x.setAttribute("aria-label", `remove ${t.name}`);
    x.addEventListener("click", () => removeFromTray(t.id));
    row.append(thumb, text, x);
    host.appendChild(row);
  }
  syncSendState();
}

// SEND is disabled while anything in the tray is unfinished — uploading, or failed and
// not yet removed — so a message never goes without what the operator attached to it.
function syncSendState() {
  els.send.disabled = trayBusy();
  els.msg.placeholder = composerPlaceholder();
}

function composerPlaceholder() {
  const w = windows.find((x) => x.index === activeIdx);
  if (tray.length) return fitPlaceholder("Say something about it…");
  // The session's own suggested next prompt, as Claude Code shows it in its empty
  // input; SEND on an empty composer takes it into the field.
  const sug = currentSuggestion();
  if (sug) return fitPlaceholder(sug);
  const base = `Message ${w ? w.name : "the active expert"}…`;
  return fitPlaceholder(isDesktop ? `${base}  paste or drop a picture to attach it` : base);
}

// A placeholder is one line in a one-line box, and a textarea's placeholder neither
// takes `text-overflow` nor stops wrapping, so a long one is cut here, measured in the
// box's own font, and ends in "…" where it was cut.
let placeholderCanvas = null;
function fitPlaceholder(text) {
  const box = els.msg;
  const cs = getComputedStyle(box);
  const room = box.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - 2;
  if (!(room > 0)) return text;
  placeholderCanvas = placeholderCanvas || document.createElement("canvas");
  const ctx = placeholderCanvas.getContext("2d");
  ctx.font = `${cs.fontSize} ${cs.fontFamily}`;
  if (ctx.measureText(text).width <= room) return text;
  let lo = 0, hi = text.length;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (ctx.measureText(text.slice(0, mid).trimEnd() + "…").width <= room) lo = mid; else hi = mid - 1;
  }
  return text.slice(0, lo).trimEnd() + "…";
}
// Refit whenever the box changes size, not only on a window resize: a row opened from
// the roster shows the composer at a new width, and so do the keyboard and font loads.
if (typeof ResizeObserver === "function") {
  new ResizeObserver(() => { els.msg.placeholder = composerPlaceholder(); }).observe(els.msg);
} else {
  window.addEventListener("resize", () => { els.msg.placeholder = composerPlaceholder(); });
}

function takeTray() {
  const paths = tray.filter((t) => t.state === "ready").map((t) => t.path);
  for (const t of tray) if (t.url) URL.revokeObjectURL(t.url);
  tray.length = 0;
  renderTray();
  return paths;
}

// Attachments of a send that failed, back ahead of any added since. Their uploads are
// still on the box; only the thumbnail URLs `takeTray` revoked are made again.
function returnToTray(items) {
  for (const t of items) if (t.url) t.url = URL.createObjectURL(t.file);
  tray.unshift(...items);
  renderTray();
}

// The desktop layouts above hang off a body class, kept in step with app.js's own
// desktop test so the two cannot disagree about which surface this is.
function syncDesktopClass() {
  document.body.classList.toggle("desktop", isDesktop);
  // A desktop's header carries the wordmark, so its reference row is wider.
  if (typeof fitHeader === "function") fitHeader(true);
  const head = document.querySelector("header");
  if (head) document.body.style.setProperty("--md-top", `${head.getBoundingClientRect().bottom}px`);
  syncSendState();
}
syncDesktopClass();
DESKTOP_Q.addEventListener("change", syncDesktopClass);
window.addEventListener("resize", () => {
  const head = document.querySelector("header");
  if (head) document.body.style.setProperty("--md-top", `${head.getBoundingClientRect().bottom}px`);
});

(function wireAttach() {
  const btn = document.getElementById("attach-btn");
  const input = document.getElementById("attach-input");
  if (!btn || !input) return;
  btn.addEventListener("click", () => input.click());
  input.addEventListener("change", () => {
    if (input.files && input.files.length) attachFiles([...input.files], "picked");
    input.value = "";
  });
  document.getElementById("media-btn").addEventListener("click", () => {
    if (activeIdx === null) return;
    if (document.getElementById("media").hidden) openMediaList(activeIdx);
    else closeOverlay("media");
  });
  document.getElementById("media-x").addEventListener("click", () => closeOverlay("media"));
  document.getElementById("viewer-close").addEventListener("click", () => closeOverlay("viewer"));
  document.getElementById("viewer-desk-close").addEventListener("click", () => closeOverlay("viewer"));
  document.getElementById("viewer-prev").addEventListener("click", () => stepViewer(-1));
  document.getElementById("viewer-next").addEventListener("click", () => stepViewer(1));
  document.getElementById("viewer-turn").addEventListener("click", () => {
    const e = viewer.seq[viewer.at];
    if (e) jumpToTurn(viewer.idx, e.turn, e.item);
  });
  document.getElementById("doc-close").addEventListener("click", () => closeOverlay("docsheet"));
  document.getElementById("docsheet").addEventListener("click", (ev) => {
    if (ev.target.id === "docsheet") closeOverlay("docsheet");
  });
  // Its grip pulls the panel down to close it (sheet.js); a desktop centres the panel
  // and hides the grip, which turns the drag off with it.
  const dsPanel = document.querySelector("#docsheet .ds-panel");
  sheetSwipe(dsPanel, { grab: () => dsPanel.querySelector(".ds-grip"), onClose: () => closeOverlay("docsheet") });

  // Paste or drop anywhere on a session attaches. A paste carrying files is claimed
  // ahead of the pane passthrough's text paste; one carrying only text is left to it.
  document.addEventListener("paste", (ev) => {
    if (document.body.dataset.view !== "session" || activeIdx === null) return;
    const files = [...((ev.clipboardData && ev.clipboardData.files) || [])];
    if (!files.length) return;
    ev.preventDefault();
    ev.stopImmediatePropagation();
    attachFiles(files, "pasted");
  }, true);
  const drop = document.getElementById("drop");
  let depth = 0;
  const hasFiles = (ev) => ev.dataTransfer && [...ev.dataTransfer.types].includes("Files");
  document.addEventListener("dragenter", (ev) => {
    if (!hasFiles(ev) || document.body.dataset.view !== "session") return;
    depth++;
    const w = windows.find((x) => x.index === activeIdx);
    document.getElementById("drop-title").textContent =
      `Drop to attach to ${w ? w.name : "this session"}` + (w && w.cwd_label ? ` · ${w.cwd_label}` : "");
    drop.hidden = false;
  });
  document.addEventListener("dragleave", () => { if (--depth <= 0) { depth = 0; drop.hidden = true; } });
  document.addEventListener("dragover", (ev) => { if (hasFiles(ev)) ev.preventDefault(); });
  document.addEventListener("drop", (ev) => {
    if (!hasFiles(ev)) return;
    ev.preventDefault();
    depth = 0;
    drop.hidden = true;
    if (document.body.dataset.view === "session" && activeIdx !== null) {
      attachFiles([...ev.dataTransfer.files], "dropped");
    }
  });
})();
