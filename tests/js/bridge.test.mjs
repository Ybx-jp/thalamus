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

const BRIDGE = ["routeAppMessage", "fullPage", "callRequest", "callGate", "newCallState", "httpsUrl",
  "sessionItem", "sessionContext", "tapRequest"];
const PAGE = ["parseAppHash", "appHash"];
const F = evaluate([extractRegion("const APP_ID", "\n\nconst apps", bridge),
  extractRegion("const SESSION_KIND", "\n\n/**", bridge),
  ...BRIDGE.map((n) => extractFunction(n, bridge)), ...PAGE.map((n) => extractFunction(n, apppage)),
  extractRegion("const NAV_APPS_MAX", "\n\n// Asked once", appjs)].join("\n"),
  [...BRIDGE, ...PAGE, "navApps", "CALL_BURST", "CALL_REFILL_MS", "CALL_INFLIGHT", "CALL_BODY_BYTES"]);

const tileWin = { name: "tile" }, fullWin = { name: "full" }, pageWin = { name: "page" }, stranger = { name: "x" };
const reg = new Map([[tileWin, { widgetId: "w1", app: "notes", mode: "tile" }],
                     [fullWin, { widgetId: "w1", app: "notes", mode: "full" }],
                     [pageWin, { widgetId: null, app: "notes", mode: "page" }]]);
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
  check("any frame may call, a tile included", route(tileWin, { thalamus: "app/call", id: 1, method: "GET", path: "rows" }).act === "call");
  check("an unregistered window is dropped", F.routeAppMessage(reg, stranger, { thalamus: "app/call", id: "c1", method: "GET", path: "rows" }) === null);
  check("a call without an id to answer is dropped", call({ id: undefined }) === null && call({ id: "x".repeat(65) }) === null);
  const refused = (r) => r !== null && r.act === "call-refused" && r.id === "c1";
  check("only GET and POST", ["PUT", "DELETE", "get", "", null].every((m) => refused(call({ method: m }))));
  const hostile = ["..", "a/../b", "a//b", "/a", "a/", "a b", "a%2fb", "a?b", "http://x", "", "a\\b", "x".repeat(81),
    Array(13).fill("a").join("/"), 7, null];
  check("a path that could leave the app's API is refused, never routed", hostile.every((p) => refused(call({ path: p }))),
    JSON.stringify(hostile.filter((p) => !refused(call({ path: p })))));
  check("a path of whole segments passes", call({ path: "board/items/kind-a/0a1b_2c" }).act === "call"
    && call({ path: "commits/abc123.diff" }).act === "call");
  check("a query outside the forwarder's characters is refused",
    ["a b", "a/b", "a%20b", "x".repeat(513), 3].every((q) => refused(call({ query: q }))));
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

suite("bridge — the full page (app.html) beside the board's frames");
{
  check("the full page may report its view", route(pageWin, { thalamus: "app/navigate", view: "run/673b58ea" }).view === "run/673b58ea");
  check("a tile or the board's overlay may not", route(tileWin, { thalamus: "app/navigate", view: "x" }) === null
    && route(fullWin, { thalamus: "app/navigate", view: "x" }) === null);
  check("a view that could carry a path out is dropped",
    ["../x", "a//b", "/a", "a?b", "", 3].every((v) => route(pageWin, { thalamus: "app/navigate", view: v }) === null));
  check("the full page may close", route(pageWin, { thalamus: "app/close" }).act === "close");
  check("the full page may talk about a session", route(pageWin, { thalamus: "session/watch", item: { kind: "note", id: "n1" } })
    .act === "session-watch");
  check("the full page may not open itself again", route(pageWin, { thalamus: "app/open" }) === null);
  check("fullPage is the overlay and the page, not a tile", F.fullPage({ mode: "full" }) && F.fullPage({ mode: "page" })
    && !F.fullPage({ mode: "tile" }));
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

suite("bridge — taps, sessions and scopes: a full page, from a tap, under the grant");
{
  const item = { kind: "kind-a", id: "i_1" };
  const tap = (win, extra) => route(win, Object.assign({ thalamus: "app/tap", id: "t1", item, action: "approve" }, extra));
  const t = tap(pageWin, { scope: "main", text: "yes" });
  check("a tap routes with its item and the body the console's /do takes", t.act === "tap" && t.item.kind === "kind-a"
    && JSON.stringify(t.body) === JSON.stringify({ action: "approve", scope: "main", text: "yes" }));
  check("a tap's app is the registered window's", tap(pageWin, { app: "other" }).entry.app === "notes");
  check("the board's full-screen frame may tap too", tap(fullWin).act === "tap");
  check("a tile may not tap, start, open or ask for scopes", tap(tileWin) === null
    && route(tileWin, { thalamus: "session/start", id: "s", item }) === null
    && route(tileWin, { thalamus: "session/open", id: "s", item, binding: "bs-0123456789ab" }) === null
    && route(tileWin, { thalamus: "app/scopes", id: "s" }) === null);
  check("none goes without an id to answer by", tap(pageWin, { id: undefined }) === null
    && route(pageWin, { thalamus: "app/scopes" }) === null && route(pageWin, { thalamus: "session/start", item }) === null);
  const refused = (r) => r !== null && r.act === "refused";
  check("a tap out of shape is answered, never routed", [
    { action: "Approve" }, { action: "a/b" }, { action: "x".repeat(32) }, { item: { kind: "../k", id: "1" } },
    { item: { kind: "k", id: "a/b" } }, { scope: "../main" }, { scope: 3 }, { text: "x".repeat(2001) }, { text: 4 },
  ].every((e) => refused(tap(pageWin, e))));
  check("an action may carry a reply's index", tap(pageWin, { action: "pick:12" }).act === "tap");
  const start = route(pageWin, { thalamus: "session/start", id: "s1", item, scope: "qe", open: true });
  check("a start routes with its scope and whether to open it", start.act === "session-start" && start.scope === "qe" && start.open);
  check("a start without a scope takes the item's owner", route(pageWin, { thalamus: "session/start", id: "s1", item }).scope === null);
  check("a start with a scope or item out of shape is answered",
    refused(route(pageWin, { thalamus: "session/start", id: "s1", item, scope: "Q E" }))
    && refused(route(pageWin, { thalamus: "session/start", id: "s1", item: { kind: "k" } })));
  const open = (b) => route(pageWin, { thalamus: "session/open", id: "o1", item, binding: b });
  check("an open takes a binding of the console's shape only", open("bs-0123456789ab").act === "session-open"
    && ["bs-0123", "bs-0123456789AB", "../bs-0123456789ab", 5].every((b) => refused(open(b))));
  check("scopes routes from a full page", route(pageWin, { thalamus: "app/scopes", id: 2 }).act === "scopes");
  const body = (name) => extractFunction(name, bridge);
  const host = body("hostMessage");
  check("the listener reads the tap's mark before anything is awaited",
    host.indexOf("userJustActed(navigator)") >= 0
    && !/\bawait\b/.test(host.slice(0, host.indexOf("userJustActed(navigator)")))
    && host.indexOf("userJustActed(navigator)") < host.indexOf("routeAppMessage"));
  const im = body("itemMessage");
  check("nothing is sent without the mark or the grant",
    im.indexOf("if (!acted)") >= 0 && im.indexOf("if (!acted)") < im.indexOf("hostPost")
    && im.indexOf("sessionGranted") < im.indexOf("hostPost"));
  check("a tap goes through the console's /do, which records it", /hostPost\("board\/items\/" \+ at \+ "\/do"/.test(im));
  check("a session starts as the app's own, never the board's", /via: "app:" \+ r\.entry\.app/.test(im));
}

suite("app.html — the page policy");
{
  const html = read("app.html");
  check("frame-src 'self' and script-src 'self'",
    /http-equiv="Content-Security-Policy"[\s\S]*?frame-src 'self'/.test(html) && /script-src 'self';/.test(html));
  check("no inline script", !/<script>(?!<\/script>)/.test(html) && !/<script(?![^>]*\bsrc=)[^>]*>/.test(html));
  check("bridge.js loads before apppage.js", html.indexOf('src="bridge.js"') >= 0
    && html.indexOf('src="bridge.js"') < html.indexOf('src="apppage.js"'));
  lacksMatch("nothing grants allow-same-origin", stripComments(bridge) + stripComments(apppage), /allow-same-origin/);
  const sw = read("sw.js");
  check("the service worker's shell lists the host's files", ["app.html", "apppage.js", "apppage.css", "bridge.js"]
    .every((f) => sw.includes(`"${f}"`)));
}

done();
