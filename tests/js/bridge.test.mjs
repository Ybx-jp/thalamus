// The app host (static/bridge.js), the full-page host (static/apppage.js, app.html) and the
// header's app links (static/app.js navApps): what a frame may ask, how often, and which
// addresses and lists the pages accept. A message is identified by the window that sent it,
// so the routing is asserted directly rather than through a browser; the page policies are
// read from the files.

import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { extractFunction, extractRegion, evaluate, stripComments, suite, check, lacksMatch, done } from "./harness.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const STATIC = path.resolve(HERE, "../../packages/thalamus-console/src/thalamus_console/static");
const read = (f) => fs.readFileSync(path.join(STATIC, f), "utf8");
const bridge = read("bridge.js");
const apppage = read("apppage.js");
const appjs = read("app.js");

const BRIDGE = ["routeAppMessage", "callRequest", "callGate", "newCallState", "httpsUrl",
  "startRequest", "sessionsAllowed"];
const PAGE = ["parseAppHash", "appHash"];
const F = evaluate([extractRegion("const APP_ID", "\n\nconst apps", bridge),
  extractRegion("const HANDLE", "\n\n/**", bridge),
  ...BRIDGE.map((n) => extractFunction(n, bridge)), ...PAGE.map((n) => extractFunction(n, apppage)),
  extractRegion("const NAV_APPS_MAX", "\n\n// Asked once", appjs)].join("\n"),
  [...BRIDGE, ...PAGE, "navApps", "CALL_BURST", "CALL_REFILL_MS", "CALL_INFLIGHT", "CALL_BODY_BYTES"]);

const pageWin = { name: "page" }, otherWin = { name: "other" }, stranger = { name: "x" };
const reg = new Map([[pageWin, { app: "notes" }], [otherWin, { app: "ledger" }]]);
const route = (win, msg) => F.routeAppMessage(reg, win, msg);
const call = (extra) => route(pageWin, Object.assign({ thalamus: "app/call", id: "c1", method: "GET", path: "rows" }, extra));

suite("bridge — app/call: a frame's request to its own app's API");
{
  const get = call({ query: "scope=all&limit=20" });
  check("a GET routes with its path and query", get.act === "call" && get.method === "GET" && get.path === "rows"
    && get.query === "scope=all&limit=20" && get.body === null);
  const posted = call({ method: "POST", path: "rows/r1/rename", body: { label: "x" } });
  check("a POST routes with its body", posted.method === "POST" && posted.path === "rows/r1/rename" && posted.body.label === "x");
  check("a POST with no body sends an empty object", JSON.stringify(call({ method: "POST" }).body) === "{}");
  check("the app is the registered window's, never one the message names",
    call({ app: "other-app" }).entry.app === "notes");
  check("each frame calls as its own app", route(otherWin, { thalamus: "app/call", id: 1, method: "GET", path: "rows" }).entry.app === "ledger");
  check("an unregistered window is dropped", F.routeAppMessage(reg, stranger, { thalamus: "app/call", id: "c1", method: "GET", path: "rows" }) === null);
  check("a call without an id to answer is dropped", call({ id: undefined }) === null && call({ id: "x".repeat(65) }) === null);
  const refused = (r) => r !== null && r.act === "call-refused" && r.id === "c1";
  check("only GET and POST", ["PUT", "DELETE", "get", "", null].every((m) => refused(call({ method: m }))));
  const hostile = ["..", "a/../b", "a//b", "/a", "a/", "a b", "a%2fb", "a?b", "http://x", "", "a\\b", "x".repeat(81),
    Array(13).fill("a").join("/"), 7, null];
  check("a path that could leave the app's API is refused, never routed", hostile.every((p) => refused(call({ path: p }))),
    JSON.stringify(hostile.filter((p) => !refused(call({ path: p })))));
  check("a path of whole segments passes", call({ path: "items/kind-a/0a1b_2c" }).act === "call"
    && call({ path: "commits/abc123.diff" }).act === "call");
  check("a query outside the forwarder's characters is refused",
    ["a b", "a/b", "a#b", "a?b", "x".repeat(513), 3].every((q) => refused(call({ query: q }))));
  check("a GET carries no body", refused(call({ body: {} })));
  check("a POST body is a JSON object", [[1], "row", 7, null].every((b) => refused(call({ method: "POST", body: b }))));
  check("a POST body over 64 KB is refused", refused(call({ method: "POST", body: { pad: "x".repeat(F.CALL_BODY_BYTES) } })));
}

suite("bridge — how often a frame may call");
{
  const st = F.newCallState(0);
  const posts = [0, 0, 0, 0, 0, 0].map(() => F.callGate(st, 0, "POST").ok);
  check(`a burst of ${F.CALL_BURST} writes passes and the next is refused`, posts.join() === "true,true,true,true,true,false");
  check("reads do not spend the write bucket", F.callGate(st, 0, "GET").ok);
  check("one write comes back per refill interval", F.callGate(st, F.CALL_REFILL_MS, "POST").ok
    && !F.callGate(st, F.CALL_REFILL_MS, "POST").ok);
  const later = F.newCallState(0);
  for (let i = 0; i < F.CALL_BURST; i += 1) F.callGate(later, 0, "POST");
  F.callGate(later, 60000, "GET");
  check("a long pause refills to the burst and no further",
    [1, 2, 3, 4, 5, 6].map(() => F.callGate(later, 60000, "POST").ok).filter(Boolean).length === F.CALL_BURST);
  const busy = Object.assign(F.newCallState(0), { inflight: F.CALL_INFLIGHT });
  check(`${F.CALL_INFLIGHT} calls in flight hold back reads and writes alike`,
    !F.callGate(busy, 0, "GET").ok && !F.callGate(busy, 0, "POST").ok);
}

suite("bridge — the page's own messages (app.html)");
{
  check("the page may report its view", route(pageWin, { thalamus: "app/navigate", view: "run/673b58ea" }).view === "run/673b58ea");
  check("a view that could carry a path out is dropped",
    ["../x", "a//b", "/a", "a?b", "", 3].every((v) => route(pageWin, { thalamus: "app/navigate", view: v }) === null));
  check("the page may close", route(pageWin, { thalamus: "app/close" }).act === "close");
  check("the page may watch a session", route(pageWin, { thalamus: "session/watch", handle: "s-0123456789ab" })
    .act === "session-watch");
  check("a message the host has no route for is dropped",
    ["app/ready", "app/write", "app/open", "app/run", "app/resize", "app/data", "app/nope"]
      .every((t) => route(pageWin, { thalamus: t, id: "m1", view: "x", run: "abcd", height: 100, row: {} }) === null));
}

suite("apppage — the address app.html#<app>[/<view>]");
{
  const at = (h) => JSON.stringify(F.parseAppHash(h));
  check("an app alone", at("#notes") === '{"app":"notes","view":""}');
  check("an app and a view", at("#notes/run/673b58ea") === '{"app":"notes","view":"run/673b58ea"}');
  check("no app, or one out of shape, is nothing", ["", "#", "#/x", "#a b", "#..", "#a..b", "#" + "x".repeat(81), null]
    .every((h) => F.parseAppHash(h) === null));
  check("a view out of shape is nothing", ["#notes/../x", "#notes/a//b", "#notes/a?b", "#notes//x"].every((h) => F.parseAppHash(h) === null));
  check("the hash round-trips", F.appHash("notes", "run/1") === "#notes/run/1" && F.appHash("notes", "") === "#notes");
}

suite("app.js — the header's app links");
{
  const links = F.navApps([
    { id: "notes", title: "Notes", nav: true },
    { id: "hidden", title: "Hidden" },
    { id: "../x", title: "Bad", nav: true },
    { id: "long", title: "  A title far longer than the header holds  ", nav: true },
    { id: "untitled", nav: true },
    { id: "fourth", title: "Fourth", nav: true },
  ]);
  check("only apps the source marks nav, in its order", links.map((a) => a.id).join() === "notes,long,untitled");
  check(`at most ${3} links`, links.length === 3);
  check("a title is trimmed and cut to 24 characters", links[1].title === "A title far longer than ");
  check("no title prints the id", links[2].title === "untitled");
  check("each opens the full page", links[0].href === "app.html#notes");
  check("no list is no links", F.navApps(null).length === 0 && F.navApps({}).length === 0);
}

suite("bridge — sessions: from a tap, for the app's own");
{
  const H = "s-0123456789ab";
  const refused = (r) => r !== null && r.act === "refused";
  const start = (extra) => route(pageWin, Object.assign({ thalamus: "session/start", id: "s1", request: { note: 7 } }, extra));
  check("a start carries the app's request, read only by the source", start().act === "session-start"
    && JSON.stringify(start().request) === '{"note":7}');
  check("a start's app is the registered window's", start({ app: "other" }).entry.app === "notes");
  check("a start may ask to open the session once it has one", start({ open: true }).open === true
    && start().open === false && start({ open: "yes" }).open === false);
  check("a request that is not an object of at most 8 KB is answered, never routed",
    [null, 3, "x", [1], { x: "y".repeat(8200) }].every((r) => refused(start({ request: r }))));
  check("none goes without an id to answer by", start({ id: undefined }) === null
    && route(pageWin, { thalamus: "app/scopes" }) === null && route(pageWin, { thalamus: "session/list" }) === null);
  const say = (extra) => route(pageWin, Object.assign({ thalamus: "session/say", id: "y1", handle: H, text: "shorter" }, extra));
  check("a message names a handle and its text", say().act === "session-say" && say().text === "shorter");
  check("a message out of shape is answered", [{ handle: "bs-0123456789ab" }, { handle: "s-0123" }, { text: "" },
    { text: "x".repeat(2001) }, { text: 4 }].every((e) => refused(say(e))));
  const open = (h) => route(pageWin, { thalamus: "session/open", id: "o1", handle: h });
  check("an open takes a handle of the console's shape only", open(H).act === "session-open"
    && ["s-0123", "s-0123456789AB", "../" + H, 5].every((h) => refused(open(h))));
  check("a watch without a handle is dropped", route(pageWin, { thalamus: "session/watch", handle: "x" }) === null);
  check("list and scopes route with their ids", route(pageWin, { thalamus: "session/list", id: 1 }).act === "session-list"
    && route(pageWin, { thalamus: "app/scopes", id: 2 }).act === "scopes");
  check("only an app the source lists with sessions: true may start one",
    F.sessionsAllowed([{ id: "notes", sessions: true }], "notes") && !F.sessionsAllowed([{ id: "notes" }], "notes")
    && !F.sessionsAllowed([{ id: "notes", sessions: "yes" }], "notes") && !F.sessionsAllowed(null, "notes"));
  const body = (name) => extractFunction(name, bridge);
  const host = body("hostMessage");
  check("the listener reads the tap's mark before anything is awaited",
    host.indexOf("userJustActed(navigator)") >= 0
    && !/\bawait\b/.test(host.slice(0, host.indexOf("userJustActed(navigator)")))
    && host.indexOf("userJustActed(navigator)") < host.indexOf("routeAppMessage"));
  const sm = body("sessionMessage");
  check("nothing that acts goes without the mark", sm.indexOf("if (!acted)") >= 0
    && sm.indexOf("if (!acted)") < sm.indexOf('hostPost("app/sessions"'));
  check("a start goes only under sessions: true", sm.indexOf("sessionsAllowed") < sm.indexOf('hostPost("app/sessions"'));
  check("a message to a session still starting waits for it, a minute at most",
    /e\.status !== 409 \|\| Date\.now\(\) >= until/.test(sm) && /st\.state !== "starting"/.test(sm));
  check("every session call names the frame's app", /\{ app, request: r\.request \}/.test(sm)
    && /\{ app, text: r\.text \}/.test(sm) && /appQuery\(app\)/.test(sm));
}

suite("app.html — the page policy");
{
  const html = read("app.html");
  check("frame-src 'self' and script-src 'self'",
    /http-equiv="Content-Security-Policy"[\s\S]*?frame-src 'self'/.test(html) && /script-src 'self';/.test(html));
  check("no inline script", !/<script>(?!<\/script>)/.test(html) && !/<script(?![^>]*\bsrc=)[^>]*>/.test(html));
  check("bridge.js loads before apppage.js", html.indexOf('src="bridge.js"') >= 0
    && html.indexOf('src="bridge.js"') < html.indexOf('src="apppage.js"'));
  check("net.js, which both request through, loads first", html.indexOf('src="net.js"') >= 0
    && html.indexOf('src="net.js"') < html.indexOf('src="bridge.js"'));
  check("the page says it is opening, with a way back, before any script runs",
    /id="wait"[\s\S]*?href="\.\/"[\s\S]*?role="status"[^>]*>Opening/.test(html));
  lacksMatch("nothing grants allow-same-origin", stripComments(bridge) + stripComments(apppage), /allow-same-origin/);
  const sw = read("sw.js");
  check("the service worker's shell lists the host's files", ["app.html", "apppage.js", "apppage.css", "bridge.js"]
    .every((f) => sw.includes(`"${f}"`)));
}

// apppage.js as the page runs it, with its page, frame and app list stood in.
async function page({ hash = "#notes/a/b", lists }) {
  const cover = { hidden: false }, words = { textContent: "Opening…" }, on = {}, frameOn = {}, timers = [];
  const main = { replaceChildren: (...n) => { main.held = n; } };
  const opened = [];
  const frame = { contentWindow: {}, addEventListener: (k, f) => { frameOn[k] = f; },
    get src() { return opened[opened.length - 1]; }, set src(u) { opened.push(u); } };
  const g = { appListError: "" };
  const deps = {
    location: { hash }, history: { replaceState() {} },
    window: { addEventListener: (k, f) => { on[k] = f; } },
    document: { getElementById: (id) => ({ wait: cover, "wait-text": words, main }[id]),
      createElement: () => ({ append(...t) { this.said = (this.said || "") + t.filter((x) => typeof x === "string").join(""); } }) },
    appFrame: (app, view) => { frame.src = app + "|" + view; return frame; },
    registerFrame() {}, hostMessage() {}, apps: new Map(),
    setTimeout: (f, ms) => { timers.push([f, ms]); return timers.length; }, clearTimeout: (n) => { if (n) timers[n - 1] = null; },
    ensureAppList: async () => { const l = lists.length > 1 ? lists.shift() : lists[0]; g.appListError = typeof l === "string" ? l : ""; return typeof l === "string" ? [] : l; },
    APP_ID: /^[A-Za-z0-9._-]+$/, APP_VIEW: /^[A-Za-z0-9._:/-]+$/, g,
  };
  new Function(...Object.keys(deps), apppage.replace(/\bappListError\b/g, "g.appListError"))(...Object.values(deps));
  const settle = () => new Promise((r) => setImmediate(r));
  await settle();
  return { cover, words, main, frame, opened, settle, speak: () => on.message({ source: frame.contentWindow }),
    load: () => frameOn.load(), run: async (ms) => { for (const t of timers.splice(0)) if (t && t[1] === ms) t[0](); await settle(); } };
}
const NOTES = [{ id: "notes", title: "Notes" }];

suite("app.html — opening an app on a slow link");
{
  let p = await page({ lists: [NOTES] });
  check("the frame opens at once, on its view", p.opened.join() === "notes|a/b" && p.main.held[0] === p.frame);
  check("the cover stays until the app has something to show", !p.cover.hidden);
  await p.run(4000);
  check("after a while it says what it waits for", p.words.textContent === "Still connecting…");
  p.speak();
  check("the app's first message lifts it", p.cover.hidden);
  p = await page({ lists: [NOTES] });
  p.load();
  check("so does an app that sends none, once its page has loaded", p.cover.hidden);
  p = await page({ lists: ["no answer", NOTES] });
  p.load();
  check("a page that loaded while nothing answered is the browser's error: the cover stays and says so",
    !p.cover.hidden && /could not be reached \(no answer\)/.test(p.words.textContent));
  await p.run(2000);
  check("it asks again by itself, and opens the frame again", p.opened.length === 2 && !p.cover.hidden);
  p.load();
  check("then shows it", p.cover.hidden);
  p = await page({ lists: [[]] });
  check("an app the source does not list is said to be missing", p.cover.hidden && /lists no app named notes/.test(p.main.held[0].said));
}

done();
