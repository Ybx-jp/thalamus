// The app host: how the console shows a page an app source serves, and the one way that page
// reaches anything. Loaded by app.html before its own script.
//
// An app's files come from the source through the console's proxy
// (`api/source/apps/<app>/files/...`) into <iframe sandbox="allow-scripts">: no
// allow-same-origin, so the frame runs in an opaque origin and can call nothing of the
// console's. It reaches the console only by postMessage, and the host identifies a message
// by the window that posted it (`registry`), never by anything the message says about itself.
//
// What a frame may ask (`routeAppMessage`) is docs/console-apps.md, "The frame" and "Sessions":
// - `app/call`, `app/navigate`, `app/close`, `app/link`, `app/scopes`: the app's own API and the
//   page around it.
// - `session/start {id, request}`: a session the source plans from `request`; `session/list`,
//   `session/watch|unwatch {handle}`, `session/say {id, handle, text}` and `session/open {id,
//   handle}` for the app's own sessions. start, say and open go only while this page carries a
//   tap's activation when the message arrives (`userJustActed`), and only for an app the source
//   lists with `"sessions": true`.
"use strict";

const APP_ID = /^[A-Za-z0-9._-]+$/;
// A path below the app's API, whole segments only: what the console's forwarder forwards
// (app_source._REST) with no `..`, no `//` and no leading slash.
const APP_PATH = /^(?!.*\.\.)(?!.*\/\/)[A-Za-z0-9._:-]{1,80}(\/[A-Za-z0-9._:-]{1,80}){0,11}$/;
const APP_QUERY = /^[A-Za-z0-9._:=&,%+-]{0,512}$/;
// A view is the full page's hash after the app id: the same characters as a path.
const APP_VIEW = APP_PATH;
const CALL_BODY_BYTES = 65536;
// POSTs are a bucket of CALL_BURST refilled at one per CALL_REFILL_MS; reads are bounded by
// how many are in flight at once.
const CALL_BURST = 5;
const CALL_REFILL_MS = 500;
const CALL_INFLIGHT = 8;
const HOST_TIMEOUT_MS = 15000;

const apps = new Map();       // contentWindow -> {app, frame}
const callState = new Map();  // app id -> {tokens, at, inflight}
let appList = null;           // GET apps (lazy)
let appListError = "";        // why GET apps failed, when it did

// ---------------------------------------------------------------- the console's own API

async function hostFetch(url, opts) { return netFetch(url, opts, HOST_TIMEOUT_MS); }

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

/**
 * The source's apps, asked for until it answers once. No answer is no apps for this call, with
 * the reason in `appListError`; the next call asks again.
 */
async function ensureAppList() {
  if (appList) return appList;
  try {
    appList = (await hostApi("source/apps")).apps || [];
    appListError = "";
  } catch (e) {
    appListError = (e && e.message) || "no answer";
    return [];
  }
  return appList;
}

/**
 * Did a person just act on this page or a frame inside it? A click or a key in a frame marks
 * every frame above it as activated (HTML's activation notification), and the mark lasts a few
 * seconds; a message a frame's script sends on its own carries none. So a session is started,
 * messaged or opened only when he has just tapped.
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
 * another frame, because it is never asked who it is.
 */
function routeAppMessage(registry, source, data) {
  const entry = registry.get(source);
  if (!entry) return null;
  if (!data || typeof data !== "object" || typeof data.thalamus !== "string") return null;
  const id = (typeof data.id === "string" && data.id.length <= 64) || Number.isFinite(data.id) ? data.id : null;
  const handle = typeof data.handle === "string" && HANDLE.test(data.handle) ? data.handle : null;
  switch (data.thalamus) {
    case "app/link": {
      const url = httpsUrl(data.url);
      return url ? { entry, act: "link", url } : null;
    }
    case "app/close": return { entry, act: "close" };
    case "app/navigate":
      return typeof data.view === "string" && APP_VIEW.test(data.view) ? { entry, act: "navigate", view: data.view } : null;
    case "app/call": {
      // A call with an id it can be answered by is always answered: one out of shape
      // gets a refusal with no request made, so an app waiting on it does not hang.
      if (id === null) return null;
      const req = callRequest(data);
      return req ? Object.assign({ entry, act: "call", id }, req) : { entry, act: "call-refused", id };
    }
    case "app/scopes": return id !== null ? { entry, act: "scopes", id } : null;
    case "session/list": return id !== null ? { entry, act: "session-list", id } : null;
    case "session/start": {
      if (id === null) return null;
      const request = startRequest(data.request);
      return request ? { entry, act: "session-start", id, request, open: data.open === true } : { entry, act: "refused", id };
    }
    case "session/say": {
      if (id === null) return null;
      const text = typeof data.text === "string" ? data.text.trim() : "";
      return handle && text && text.length <= SAY_MAX_CHARS ? { entry, act: "session-say", id, handle, text }
        : { entry, act: "refused", id };
    }
    case "session/open":
      if (id === null) return null;
      return handle ? { entry, act: "session-open", id, handle } : { entry, act: "refused", id };
    case "session/watch":
    case "session/unwatch":
      return handle ? { entry, act: data.thalamus === "session/watch" ? "session-watch" : "session-unwatch", handle } : null;
    default: return null;
  }
}

// The console's own shapes for a handle, and the limits docs/console-apps.md gives; the console
// checks them again (app_sessions.HANDLE, MAX_REQUEST, MAX_SAY).
const HANDLE = /^s-[0-9a-f]{12}$/;
const SAY_MAX_CHARS = 2000;
const REQUEST_MAX_BYTES = 8192;

/** A `session/start` request: any JSON object of at most 8 KB, or null. Only the source reads it. */
function startRequest(v) {
  if (!v || typeof v !== "object" || Array.isArray(v)) return null;
  let bytes;
  try { bytes = new TextEncoder().encode(JSON.stringify(v)).length; } catch (_) { return null; }
  return bytes <= REQUEST_MAX_BYTES ? v : null;
}

/** Does the source list `app` with `"sessions": true`? No listing, no sessions. */
function sessionsAllowed(appList, app) {
  const a = (Array.isArray(appList) ? appList : []).find((x) => x && x.id === app);
  return !!(a && a.sessions === true);
}

// ---------------------------------------------------------------- frames

// `allow-scripts` and nothing else: no allow-same-origin (the frame would share this page's
// origin and could call the console's API directly), no allow-popups, no
// allow-top-navigation, no allow-forms.
//
// The view goes twice: in the hash, which only the page can read, and as `?view=`, so a source
// whose app is several pages can answer with the one the view is on.
function appFrame(app, view) {
  const hash = view ? "?view=" + encodeURIComponent(view) + "#" + view : "";
  const f = document.createElement("iframe");
  f.className = "b-app-frame";
  f.setAttribute("sandbox", "allow-scripts");
  f.setAttribute("referrerpolicy", "no-referrer");
  f.src = "api/source/apps/" + encodeURIComponent(app) + "/files/index.html" + hash;
  f.title = app;
  f.dataset.app = app;
  return f;
}

function registerFrame(frame, app) {
  if (frame.contentWindow) apps.set(frame.contentWindow, { app, frame });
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
  const url = "api/source/apps/" + encodeURIComponent(app) + "/api/" + r.path + (r.query ? "?" + r.query : "");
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
  if (r.act === "link") { window.open(r.url, "_blank", "noopener,noreferrer"); return; }
  if (r.act.startsWith("session-")) return sessionMessage(win, r, acted);
  const fn = hooks && hooks[r.act];
  if (fn) return fn(win, r);
}

function post(win, msg) { try { win.postMessage(msg, "*"); } catch (_) { /* frame gone */ } }

// ------------------------------------------- the app's sessions (docs/console-apps.md, "Sessions")
//
// The page asks the console on a frame's behalf, always naming the frame's app, so the console
// answers only for that app's sessions; a frame never calls the console itself.

const WATCH_POLL_MS = 1500;
const watches = new Map();   // "<app> <handle>" -> {app, handle, wins, cursor, items, last, timer, busy}

function appQuery(app) { return "app=" + encodeURIComponent(app); }

async function sessionMessage(win, r, acted) {
  const app = r.entry.app;
  if (r.act === "session-watch") return watch(win, app, r.handle);
  if (r.act === "session-unwatch") {
    const w = watches.get(app + " " + r.handle);
    if (w) {
      w.wins.delete(win);
      if (!w.wins.size) { clearTimeout(w.timer); watches.delete(app + " " + r.handle); }
    }
    return;
  }
  try {
    if (r.act === "session-list") return answer(win, r.id, 200, await hostApi("app/sessions?" + appQuery(app)));
    if (!acted) return answer(win, r.id, 403, null, "Not sent: this goes only when you tap.");
    if (r.act === "session-start") {
      if (!sessionsAllowed(await ensureAppList(), app)) {
        return answer(win, r.id, 403, null, "The app source does not let this app start sessions.");
      }
      const st = await hostPost("app/sessions", { app, request: r.request });
      answer(win, r.id, 200, st);
      // The tap that started it is spent by the time the session has an id, so `open` rides the
      // start rather than following it.
      if (r.open && st.handle) {
        const sid = await sessionId(app, st.handle, OPEN_WAIT_MS);
        if (sid) location.href = consoleLink(sid);
      }
      return;
    }
    if (r.act === "session-say") {
      // A session that is still starting takes the message once it is live (within START_WAIT_MS),
      // so a tap that starts and asks at once does not lose the question.
      const until = Date.now() + START_WAIT_MS;
      for (;;) {
        try {
          return answer(win, r.id, 200, await hostPost("app/sessions/" + r.handle + "/say", { app, text: r.text }));
        } catch (e) {
          if (e.status !== 409 || Date.now() >= until) throw e;
          const st = await hostApi("app/sessions/" + r.handle + "?" + appQuery(app));
          if (st.state !== "starting") throw e;
          await new Promise((res) => setTimeout(res, 1000));
        }
      }
    }
    if (r.act === "session-open") {
      const sid = await sessionId(app, r.handle, 0);
      if (!sid) return answer(win, r.id, 409, null, "That session is not running.");
      answer(win, r.id, 200, {});
      location.href = consoleLink(sid);
    }
  } catch (e) {
    answer(win, r.id, e.status || 0, null, e.message || String(e));
  }
}

const OPEN_WAIT_MS = 20000;
const START_WAIT_MS = 60000;

/** The Claude session id behind `handle`, once the console knows it, waiting up to `waitMs`. */
async function sessionId(app, handle, waitMs) {
  const until = Date.now() + waitMs;
  for (;;) {
    const st = await hostApi("app/sessions/" + handle + "/where?" + appQuery(app));
    if (st && typeof st.session_id === "string" && st.session_id) return st.session_id;
    if (Date.now() >= until) return null;
    await new Promise((res) => setTimeout(res, 1000));
  }
}

function watch(win, app, handle) {
  const key = app + " " + handle;
  let w = watches.get(key);
  if (!w) {
    w = { key, app, handle, wins: new Set(), cursor: "", items: [], last: null, timer: 0, busy: false };
    watches.set(key, w);
  }
  const fresh = !w.wins.has(win);
  w.wins.add(win);
  if (fresh && w.last) {
    post(win, stateMsg(w));
    post(win, { thalamus: "session/items", handle, items: w.items, reset: true });
  }
  return pollWatch(w);
}

function stateMsg(w) {
  const s = w.last || {};
  return { thalamus: "session/state", handle: w.handle, state: s.state || "starting",
           working: s.working === true, scope: s.scope || null };
}

function tellWatchers(w, msg) { for (const win of w.wins) post(win, msg); }

// Single-flight, and only while some frame is watching. The first answer goes to every watcher
// as a reset list; after that, only what is new.
async function pollWatch(w) {
  clearTimeout(w.timer);
  for (const win of w.wins) if (!apps.has(win)) w.wins.delete(win);
  if (!w.wins.size) { watches.delete(w.key); return; }
  if (w.busy) return;
  w.busy = true;
  const first = w.last === null;
  try {
    const st = await hostApi("app/sessions/" + w.handle + "?" + appQuery(w.app)
      + (w.cursor ? "&since=" + encodeURIComponent(w.cursor) : ""));
    const changed = !w.last || w.last.state !== st.state || w.last.working !== st.working;
    w.last = st;
    if (typeof st.cursor === "string") w.cursor = st.cursor;
    const fresh = Array.isArray(st.items) ? st.items.filter((x) => x && typeof x === "object") : [];
    w.items = w.items.concat(fresh);
    if (first) {
      tellWatchers(w, stateMsg(w));
      tellWatchers(w, { thalamus: "session/items", handle: w.handle, items: w.items, reset: true });
    } else {
      if (changed) tellWatchers(w, stateMsg(w));
      if (fresh.length) tellWatchers(w, { thalamus: "session/items", handle: w.handle, items: fresh });
    }
  } catch (e) {
    if (e && e.status === 404) {
      // Unknown, or another app's: say so once and stop watching it.
      tellWatchers(w, { thalamus: "session/state", handle: w.handle, state: "unknown", working: false, scope: null });
      watches.delete(w.key);
      w.busy = false;
      return;
    }
    // Anything else is retried; the app keeps what it has.
  } finally {
    w.busy = false;
  }
  if (w.last && w.last.state === "ended") { watches.delete(w.key); return; }
  if (watches.get(w.key) === w && w.wins.size) w.timer = setTimeout(() => pollWatch(w), WATCH_POLL_MS);
}
