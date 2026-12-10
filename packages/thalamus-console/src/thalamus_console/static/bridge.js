// The app host: how the console shows a page a jobs source serves, and the one way that page
// reaches anything. Loaded by every page that hosts an app frame (board.html, app.html) and by
// the pages that share its helpers (jobs.html), before their own scripts.
//
// An app's files come from the source through the console's proxy
// (`api/jobs/apps/<app>/files/...`) into <iframe sandbox="allow-scripts">: no
// allow-same-origin, so the frame runs in an opaque origin and can call nothing of the
// console's. It reaches the console only by postMessage, and the host identifies a message
// by the window that posted it (`registry`), never by anything the message says about itself.
//
// What a frame may ask (`routeAppMessage`):
// - `app/call {id, method, path, query?, body?}`: a request to the app's own API,
//   `apps/<app>/api/<path>` on the source. The host attaches nothing but what the proxy
//   attaches (the source's token, server-side) and answers `app/answer {id, ok, status,
//   data | error}`; a call out of shape is answered 400 with no request made. What the
//   call means is the app's and the source's.
// - `app/navigate {view}` (a full page only): the view it now shows, kept in the page's
//   address so a reload, a deep link and the back button land on it.
// - `app/link {url}`: an https link, opened in a new tab.
// - `session/watch|unwatch|console|ask {item, ...}` (a full frame only): a Claude session
//   for one of the app's items, under the app's `sessions` grant.
// - `app/tap {id, item, action, scope?, text?}`, `session/start {id, item, scope?, open?}` and
//   `session/open {id, item, binding}` (a full frame only, under the same grant): a tap on an
//   item's card, a session started for an item, and the console's window for one. Each goes
//   only while this page carries a tap's activation when the message arrives (`userJustActed`),
//   and is answered `app/answer` like a call.
// - `app/scopes {id}` (a full frame only): the scopes a session may be started in.
// - `app/ready`, `app/write`, `app/open`, `app/close`, `app/resize`, `app/run`: the board's
//   widget messages, handled by the page that hosts the frame (`hostMessage`'s hooks).
"use strict";

const APP_ID = /^[A-Za-z0-9._-]+$/;
// A path below the app's API, whole segments only: what the console's forwarder forwards
// (jobs_source._REST) with no `..`, no `//` and no leading slash.
const APP_PATH = /^(?!.*\.\.)(?!.*\/\/)[A-Za-z0-9._:-]{1,80}(\/[A-Za-z0-9._:-]{1,80}){0,11}$/;
const APP_QUERY = /^[A-Za-z0-9._:=&-]{0,512}$/;
// A view is the full page's hash after the app id: the same characters as a path.
const APP_VIEW = APP_PATH;
const CALL_BODY_BYTES = 65536;
// POSTs are a bucket of CALL_BURST refilled at one per CALL_REFILL_MS; reads are bounded by
// how many are in flight at once.
const CALL_BURST = 5;
const CALL_REFILL_MS = 500;
const CALL_INFLIGHT = 8;
const HOST_TIMEOUT_MS = 15000;

const apps = new Map();       // contentWindow -> {widgetId, app, mode, frame}
const callState = new Map();  // app id -> {tokens, at, inflight}
let appList = null;           // GET apps (lazy)

// ---------------------------------------------------------------- the console's own API

// A fresh AbortController per request: a signal is single-use.
async function hostFetch(url, opts) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), HOST_TIMEOUT_MS);
  try { return await fetch(url, Object.assign({}, opts, { signal: ctl.signal })); }
  finally { clearTimeout(timer); }
}

/** The parsed body, or an Error carrying the console's or source's own `error` sentence. */
async function hostBody(res) {
  let data = null;
  try { data = await res.json(); } catch (_) { data = null; }
  if (!res.ok) {
    const err = new Error((data && data.error) || ("HTTP " + res.status));
    err.status = res.status;
    throw err;
  }
  return data || {};
}

async function hostApi(path) { return hostBody(await hostFetch("api/" + path)); }
async function hostPost(path, body) {
  return hostBody(await hostFetch("api/" + path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}),
  }));
}

/** The source's apps, once per page; an unreachable source is no apps. */
async function ensureAppList() {
  if (appList) return appList;
  try { appList = (await hostApi("jobs/apps")).apps || []; }
  catch (_) { appList = []; }
  return appList;
}

/**
 * Did a person just act on this page or a frame inside it? A click or a key in a frame marks
 * every frame above it as activated (HTML's activation notification), and the mark lasts a few
 * seconds; a message a frame's script sends on its own carries none. So a question is sent,
 * and a session started, only when he has just tapped (contract 4.2).
 */
function userJustActed(nav) {
  return !!(nav && nav.userActivation && nav.userActivation.isActive);
}

/** The console's deep link to a session: the roster opens that window (app.js deepLinkTarget). */
function consoleLink(sessionId) { return "./?session=" + encodeURIComponent(sessionId); }

/** An https URL, or null: the only kind of link an app may ask the host to open, or a card links. */
function httpsUrl(v) {
  if (typeof v !== "string" || v.length > 2048) return null;
  let u;
  try { u = new URL(v); } catch (_) { return null; }
  return u.protocol === "https:" ? u.href : null;
}

// ---------------------------------------------------------------- routing (pure)

/** A frame shown as a whole page, the board's full-screen overlay or app.html's, not a tile. */
function fullPage(entry) { return entry.mode === "full" || entry.mode === "page"; }

/**
 * An `app/call` as {method, path, query, body}, or null when any part is outside its shape:
 * GET or POST only, a path of APP_PATH's shape, a query of the forwarder's characters, and for
 * a POST a JSON object of at most CALL_BODY_BYTES.
 */
function callRequest(data) {
  const method = data.method === "GET" || data.method === "POST" ? data.method : null;
  if (!method || typeof data.path !== "string" || !APP_PATH.test(data.path)) return null;
  const query = data.query == null ? "" : data.query;
  if (typeof query !== "string" || !APP_QUERY.test(query)) return null;
  if (method === "GET") return data.body === undefined ? { method, path: data.path, query, body: null } : null;
  const body = data.body === undefined ? {} : data.body;
  if (!body || typeof body !== "object" || Array.isArray(body)) return null;
  let bytes;
  try { bytes = new TextEncoder().encode(JSON.stringify(body)).length; } catch (_) { return null; }
  return bytes <= CALL_BODY_BYTES ? { method, path: data.path, query, body } : null;
}

/**
 * May this call go out now? `st` is the app's {tokens, at, inflight} (mutated when it may).
 * A POST spends one of CALL_BURST tokens, refilled one per CALL_REFILL_MS; any call waits on
 * fewer than CALL_INFLIGHT in flight. Returns {ok} or {ok: false, error}.
 */
function callGate(st, nowMs, method) {
  if (st.inflight >= CALL_INFLIGHT) return { ok: false, error: `${CALL_INFLIGHT} calls are already in flight` };
  if (method !== "POST") return { ok: true };
  const refill = Math.floor((nowMs - st.at) / CALL_REFILL_MS);
  if (refill > 0) {
    st.tokens = Math.min(CALL_BURST, st.tokens + refill);
    st.at = st.tokens === CALL_BURST ? nowMs : st.at + refill * CALL_REFILL_MS;
  }
  if (st.tokens < 1) return { ok: false, error: "too many writes; wait a moment" };
  st.tokens -= 1;
  return { ok: true };
}

/** A fresh gate state: a full bucket, nothing in flight. */
function newCallState(nowMs) { return { tokens: CALL_BURST, at: nowMs, inflight: 0 }; }

/**
 * What a message from an app frame asks for, or null to drop it. The frame is found by
 * `source` — the window that posted — and by nothing in the body: an app cannot name
 * another widget, because it is never asked who it is. A tile may open itself; only
 * a full page (the board's full-screen frame or app.html's) may close, navigate, or talk
 * about a session. Any frame may call its own app's API (`app/call`).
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
    case "app/close": return fullPage(entry) ? { entry, act: "close" } : null;
    case "app/navigate": {
      if (entry.mode !== "page") return null;
      return typeof data.view === "string" && APP_VIEW.test(data.view) ? { entry, act: "navigate", view: data.view } : null;
    }
    case "app/call": {
      // A call with an id it can be answered by is always answered: one out of shape
      // gets a refusal with no request made, so an app waiting on it does not hang.
      if (id === null) return null;
      const req = callRequest(data);
      return req ? Object.assign({ entry, act: "call", id }, req) : { entry, act: "call-refused", id };
    }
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
    case "app/tap": {
      if (!fullPage(entry) || id === null) return null;
      const tap = tapRequest(data);
      return tap ? Object.assign({ entry, act: "tap", id }, tap) : { entry, act: "refused", id };
    }
    case "app/scopes": return fullPage(entry) && id !== null ? { entry, act: "scopes", id } : null;
    case "session/start": {
      if (!fullPage(entry) || id === null) return null;
      const item = sessionItem(data.item);
      const scope = data.scope == null ? null : data.scope;
      if (!item || (scope !== null && !(typeof scope === "string" && SCOPE.test(scope)))) return { entry, act: "refused", id };
      return { entry, act: "session-start", id, item, scope, open: data.open === true };
    }
    case "session/open": {
      if (!fullPage(entry) || id === null) return null;
      const item = sessionItem(data.item);
      const ok = item && typeof data.binding === "string" && BINDING.test(data.binding);
      return ok ? { entry, act: "session-open", id, item, binding: data.binding } : { entry, act: "refused", id };
    }
    case "session/watch":
    case "session/unwatch":
    case "session/console":
    case "session/ask": {
      if (!fullPage(entry)) return null;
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
// The console's own shapes for a tap's action, a scope and a session binding
// (board_items.DO_ACTION, board_sessions.BINDING); the console checks them again.
const TAP_ACTION = /^[a-z][a-z0-9_-]{0,30}(:[0-9]{1,2})?$/;
const SCOPE = /^[a-z][a-z0-9-]{0,40}$/;
const BINDING = /^bs-[0-9a-f]{12}$/;
const POINT_ID = /^[A-Za-z0-9_-]{1,40}$/;

/** {kind, id} when both have a board item's shape, else null. */
function sessionItem(v) {
  if (!v || typeof v !== "object" || typeof v.kind !== "string" || typeof v.id !== "string") return null;
  return SESSION_KIND.test(v.kind) && SESSION_ID.test(v.id) ? { kind: v.kind, id: v.id } : null;
}

/** An `app/tap` as {item, body}, or null when any part is outside its shape. */
function tapRequest(data) {
  const item = sessionItem(data.item);
  if (!item || typeof data.action !== "string" || !TAP_ACTION.test(data.action)) return null;
  const body = { action: data.action };
  if (data.scope != null) {
    if (typeof data.scope !== "string" || !SCOPE.test(data.scope)) return null;
    body.scope = data.scope;
  }
  if (data.text != null) {
    if (typeof data.text !== "string" || data.text.length > ASK_MAX_CHARS) return null;
    body.text = data.text;
  }
  return { item, body };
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

// ---------------------------------------------------------------- frames

// `allow-scripts` and nothing else: no allow-same-origin (the frame would share this page's
// origin and could call the console's API directly), no allow-popups, no
// allow-top-navigation, no allow-forms.
function appFrame(app, mode, view) {
  const hash = mode === "tile" ? "#tile" : view ? "#" + view : "";
  const f = document.createElement("iframe");
  f.className = "b-app-frame";
  f.setAttribute("sandbox", "allow-scripts");
  f.setAttribute("referrerpolicy", "no-referrer");
  f.src = "api/jobs/apps/" + encodeURIComponent(app) + "/files/index.html" + hash;
  f.title = app + (mode === "tile" ? " tile" : "");
  f.dataset.app = app;
  return f;
}

function registerFrame(frame, widgetId, app, mode) {
  if (frame.contentWindow) apps.set(frame.contentWindow, { widgetId, app, mode, frame });
}

// ---------------------------------------------------------------- an app's own API

async function appCall(win, r) {
  const app = r.entry.app;
  const now = Date.now();
  if (!callState.has(app)) callState.set(app, newCallState(now));
  const st = callState.get(app);
  const gate = callGate(st, now, r.method);
  if (!gate.ok) return post(win, { thalamus: "app/answer", id: r.id, ok: false, status: 429, error: gate.error });
  st.inflight += 1;
  const url = "api/jobs/apps/" + encodeURIComponent(app) + "/api/" + r.path + (r.query ? "?" + r.query : "");
  const opts = r.method === "POST"
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(r.body) } : {};
  try {
    const res = await hostFetch(url, opts);
    let data = null;
    try { data = await res.json(); } catch (_) { data = null; }
    if (res.ok) post(win, { thalamus: "app/answer", id: r.id, ok: true, status: res.status, data });
    else post(win, { thalamus: "app/answer", id: r.id, ok: false, status: res.status,
                     error: (data && typeof data.error === "string" && data.error) || ("HTTP " + res.status) });
  } catch (e) {
    post(win, { thalamus: "app/answer", id: r.id, ok: false, status: 0,
                error: e && e.name === "AbortError" ? "The source did not answer in time." : "The console could not be reached." });
  } finally {
    st.inflight -= 1;
  }
}

/** An `app/answer`: `data` when ok (status 2xx), else `error`. */
function answer(win, id, status, data, error) {
  const ok = status >= 200 && status < 300;
  post(win, ok ? { thalamus: "app/answer", id, ok, status, data }
               : { thalamus: "app/answer", id, ok, status, error: error || ("HTTP " + status) });
}

async function appScopes(win, r) {
  try {
    const o = await hostApi("spawn-options");
    answer(win, r.id, 200, { scopes: Array.isArray(o.scopes) ? o.scopes.map(String) : [] });
  } catch (e) {
    answer(win, r.id, e.status || 0, null, e.message || String(e));
  }
}

const OPEN_WAIT_MS = 10000;

/**
 * Where `binding`'s session is: its id once the console knows it, waiting up to `waitMs`. The
 * console answers only when the binding was started for `item`.
 */
async function sessionWhere(binding, item, waitMs) {
  const until = Date.now() + waitMs;
  const q = "?kind=" + encodeURIComponent(item.kind) + "&id=" + encodeURIComponent(item.id);
  for (;;) {
    const st = await hostApi("board/session/" + encodeURIComponent(binding) + "/where" + q);
    if (st && typeof st.session_id === "string" && st.session_id) return st.session_id;
    if (Date.now() >= until) return null;
    await new Promise((res) => setTimeout(res, 1000));
  }
}

/**
 * A tap on an item's card, a session started for an item, or the console's window for one.
 * Each changes something outside the frame, so each goes only from a tap (`acted`, read when
 * the message arrived) and only under the app's `sessions` grant for the item's kind. A tap
 * goes through the console's /do, which records it before relaying it to the source.
 */
async function itemMessage(win, r, acted) {
  if (!acted) return answer(win, r.id, 403, null, "Not sent: this goes only when you tap.");
  if (!sessionGranted(await ensureAppList(), r.entry.app, r.item.kind)) {
    return answer(win, r.id, 403, null, "This page has no sessions grant for " + r.item.kind + ".");
  }
  const at = encodeURIComponent(r.item.kind) + "/" + encodeURIComponent(r.item.id);
  try {
    if (r.act === "tap") return answer(win, r.id, 200, await hostPost("board/items/" + at + "/do", r.body));
    if (r.act === "session-start") {
      const body = { item: r.item, via: "app:" + r.entry.app };
      if (r.scope) body.scope = r.scope;
      const st = await hostPost("board/session", body);
      answer(win, r.id, 200, { binding: st.binding || null, state: st.state || null });
      if (r.open && st.binding) {
        const sid = await sessionWhere(st.binding, r.item, OPEN_WAIT_MS);
        location.href = sid ? consoleLink(sid) : "./";
      }
      return;
    }
    const sid = await sessionWhere(r.binding, r.item, 0);
    if (!sid) return answer(win, r.id, 409, null, "That session is not running.");
    answer(win, r.id, 200, { session_id: sid });
    location.href = consoleLink(sid);
  } catch (e) {
    answer(win, r.id, e.status || 0, null, e.message || String(e));
  }
}

/**
 * The one message listener's body, for a page that hosts frames. The host's own acts (a call,
 * a link, a session) are handled here; the rest go to `hooks[act](win, r)` when the page
 * offers one, and are dropped when it does not.
 */
async function hostMessage(ev, hooks) {
  // Read before anything is awaited: the mark a tap leaves lasts a few seconds.
  const acted = userJustActed(navigator);
  const r = routeAppMessage(apps, ev.source, ev.data);
  if (!r) return;
  const win = ev.source;
  if (r.act === "call") return appCall(win, r);
  if (r.act === "call-refused") {
    return post(win, { thalamus: "app/answer", id: r.id, ok: false, status: 400,
                       error: "The call is out of shape: GET or POST, a path of whole segments, a JSON object body of at most 64 KB." });
  }
  if (r.act === "refused") return answer(win, r.id, 400, null, "The message is out of shape.");
  if (r.act === "scopes") return appScopes(win, r);
  if (r.act === "tap" || r.act === "session-start" || r.act === "session-open") return itemMessage(win, r, acted);
  if (r.act === "link") { window.open(r.url, "_blank", "noopener,noreferrer"); return; }
  if (r.act.startsWith("session-")) return sessionMessage(win, r, acted);
  const fn = hooks && hooks[r.act];
  if (fn) return fn(win, r);
}

function pruneApps() {
  for (const [win, e] of apps) if (!e.frame.isConnected) apps.delete(win);
}

function post(win, msg) { try { win.postMessage(msg, "*"); } catch (_) { /* frame gone */ } }

// ------------------------------------------- a board item's session (contract 2-4)
//
// An app's full page asks about the session for one of its items; the hosting page asks the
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

async function sessionMessage(win, r, acted) {
  const app = r.entry.app;
  const list = await ensureAppList();
  if (!sessionGranted(list, app, r.item.kind)) {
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
    // Leaving the app for the console goes from a tap, as session/open does.
    if (acted && w.find && w.find.live && w.find.session_id) location.href = consoleLink(w.find.session_id);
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
      const st = await hostPost("board/session", { item: r.item, via: "app:" + app });
      w.binding = st.binding || w.binding;
      w.started = Date.now();
      tellWatchers(w, stateMsg(w));
      await untilLive(w);
    }
    const body = { text: r.text };
    if (r.context) body.context = r.context;
    await hostPost("board/session/" + encodeURIComponent(w.binding) + "/say", body);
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
  const f = await hostApi("board/session?kind=" + encodeURIComponent(w.item.kind) + "&id=" + encodeURIComponent(w.item.id));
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
      const feed = await hostApi("board/session/" + encodeURIComponent(w.binding) + "/feed"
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
