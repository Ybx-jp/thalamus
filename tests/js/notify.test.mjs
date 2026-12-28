// The Notifications section: what this device is called and which state it is in
// (`notify.js`), and what the service worker does with a push and a tap (`sw.js`).

import fs from "fs";
import path from "path";
import { APP_JS, extractFunction, evaluate, suite, check, done } from "./harness.mjs";

const read = (f) => fs.readFileSync(path.join(path.dirname(APP_JS), f), "utf8");
const src = read("notify.js");
const names = ["notifyState", "notifyDeviceName", "notifyUnblockSteps", "notifyKeyBytes", "notifyViewing", "notifySilence"];
const { notifyState, notifyDeviceName, notifyUnblockSteps, notifyKeyBytes, notifyViewing, notifySilence } =
  evaluate(names.map((n) => extractFunction(n, src)).join("\n"), names);

suite("notifyState — one word from three sources that can disagree");
const info = (...devices) => ({ available: true, devices });
const at = (over) => notifyState({ secure: true, supported: true, permission: "granted", mine: "a", stored: "a",
  info: info({ id: "a", stopped: null }), ...over });
check("a device the browser and the server agree on is on", at({}) === "on");
check("one the server does not list is off", at({ info: info() }) === "off");
check("one that was never asked is off", at({ permission: "default", mine: "", stored: "", info: info() }) === "off");
check("a refusal in the browser wins over what the server lists", at({ permission: "denied" }) === "blocked");
check("one the push service dropped is stopped", at({ info: info({ id: "a", stopped: 5 }) }) === "stopped");
check("one whose browser lost the subscription is stopped, though the server lists it", at({ mine: "" }) === "stopped");
check("another device's record says nothing about this one", at({ info: info({ id: "b", stopped: 5 }) }) === "off");
check("plain http is named before the browser is blamed", at({ secure: false, supported: false }) === "http");
check("a browser without push says so", at({ supported: false }) === "nopush");
check("a server that cannot send says so", at({ info: { available: false, devices: [] } }) === "noserver");
check("no answer is not drawn as off", at({ info: null }) === "unknown");
for (const s of ["on", "off", "stopped", "blocked", "http", "nopush", "noserver", "unknown"]) {
  check(`every state has its word: ${s}`, new RegExp(`\\b${s}: \\["`).test(src));
}

suite("notifyDeviceName");
const CHROME = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Mobile Safari/537.36";
check("the model, where the browser gives one", notifyDeviceName(CHROME, "Pixel 9 Pro") === "Pixel 9 Pro · Chrome");
check("the system, where it does not", notifyDeviceName(CHROME, "") === "Android · Chrome");
check("Edge is not Chrome", notifyDeviceName("Mozilla/5.0 (Windows NT 10.0) Chrome/143.0 Safari/537.36 Edg/143.0", "") === "Windows · Edge");
check("an iPhone", notifyDeviceName("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605 Version/18.0 Mobile Safari/604", "") === "iPhone · Safari");

suite("the rest");
check("the way out of a block differs in the installed console", notifyUnblockSteps(true)[0] !== notifyUnblockSteps(false)[0]);
check("the key becomes its bytes", JSON.stringify([...notifyKeyBytes("-_8B")]) === "[251,255,1]"
  && notifyKeyBytes("AQI").length === 2);

suite("notifySilence — an app source that has stopped answering");
const noon = new Date(2026, 11, 27, 12, 0).getTime();
check("one that answers has no line", notifySilence({ name: "Jobs", silent_since: null }, noon) === ""
  && notifySilence({ name: "Console" }, noon) === "");
const today = notifySilence({ name: "Jobs", silent_since: noon / 1000 - 3600 }, noon);
check("today it is a time", today.startsWith("Jobs has not answered since ") && !today.includes("27"));
check("before today it has its day", notifySilence({ name: "Jobs", silent_since: noon / 1000 - 86400 }, noon).includes("26"));

suite("notifyViewing — what a poll says is in view");
const SID = "3f2a9c1e-7b4d-4e8a-9c2f-0a1b2c3d4e5f";
const look = (over) => notifyViewing({ visible: true, view: "session", covered: false, session: SID, used: 1000, now: 8900, ...over });
check("the session shown, and the whole seconds since the page was used", look({}) === `?viewing=${SID}&idle=7`);
check("a hidden page shows nothing", look({ visible: false }) === "");
check("the roster is not a session", look({ view: "roster" }) === "" && look({ view: undefined }) === "");
check("a panel over the session hides it", look({ covered: true }) === "");
check("a shell window has no session to report", look({ session: "" }) === "" && look({ session: undefined }) === "");
check("a clock set back is not a negative age", look({ now: 0 }).endsWith("idle=0"));

suite("openSessionFromHash — where a notification's tap lands");
const opened = (hash) => {
  const did = [], panel = () => ({ hidden: false });
  const location = { hash, pathname: "/console/", search: "" };
  const els = { admin: panel(), spawn: panel(), dialogue: panel() };
  const run = new Function("location", "history", "els", "pollLoop", "DEEP_LINK_WAIT_MS",
    `let deepLink = null; ${extractFunction("deepLinkTarget")} ${extractFunction("openSessionFromHash", src)}
     openSessionFromHash(); return deepLink;`);
  const link = run(location, { state: null, replaceState: (_s, _t, u) => did.push(u) }, els, () => did.push("poll"), 15000);
  return { link, did, els };
};
let o = opened("#session=" + SID);
check("it is opened by the poll that finds its window, asked for at once", o.link.id === SID && o.did.includes("poll"));
check("the hash is taken off, so a reload does not open it again", o.did[0] === "/console/");
check("an open settings page is put away", o.els.admin.hidden && o.els.spawn.hidden && o.els.dialogue.hidden);
o = opened("#settings");
check("another hash is left alone", o.link === null && !o.did.length && !o.els.admin.hidden);

suite("sw.js — a push and a tap");
const sw = read("sw.js");
const SCOPE = "https://host.example/console/";
// The worker as the browser runs it, with its registration and windows stood in.
function worker(windows) {
  const on = {}, did = [];
  const self = {
    addEventListener: (k, f) => { on[k] = f; },
    skipWaiting() {},
    registration: { scope: SCOPE, showNotification: async (title, o) => { did.push(["show", title, o]); } },
    clients: { matchAll: async () => windows, openWindow: async (u) => { did.push(["open", u]); }, claim() {} },
  };
  new Function("self", "caches", "location", "fetch", sw)(self, {}, { origin: "https://host.example" }, null);
  const fire = async (k, e) => { let p; on[k]({ ...e, waitUntil: (x) => { p = x; } }); await p; return did; };
  return {
    push: (json) => fire("push", { data: json === undefined ? null : { json: () => JSON.parse(json) } }),
    tap: (url) => fire("notificationclick", { notification: { close() { did.push(["close"]); }, data: { url } } }),
    did,
  };
}
const win = (url, did, fails) => ({ url, focus: async () => { did.push(["focus", url]); },
  navigate: async (u) => { if (fails) throw new Error("not controlled"); did.push(["go", u]); } });
const has = (did, ...row) => did.some((d) => JSON.stringify(d) === JSON.stringify(row));

let did = await worker([]).push('{"title":"T","body":"B","tag":"x","url":"./#settings"}');
check("a push is shown with its own tag and target",
  did[0][1] === "T" && did[0][2].body === "B" && did[0][2].tag === "x" && did[0][2].data.url === "./#settings");
check("a push that cannot be read still shows something",
  (await worker([]).push("{half")).length === 1 && (await worker([]).push(undefined))[0][1] === "Console");

did = await worker([]).tap("./#settings");
check("with no window open, a tap opens the page", has(did, "close") && has(did, "open", SCOPE + "#settings"));
let w = [], h = worker(w);
w.push(win(SCOPE, h.did));
did = await h.tap("./#settings");
check("an open console is brought forward and moved, not opened twice",
  has(did, "focus", SCOPE) && has(did, "go", SCOPE + "#settings") && !did.some((d) => d[0] === "open"));
w = []; h = worker(w); w.push(win(SCOPE + "app.html#x", h.did));
did = await h.tap("./#settings");
check("a window on another page is left as it is", has(did, "open", SCOPE + "#settings") && !did.some((d) => d[0] === "go"));
w = []; h = worker(w); w.push(win(SCOPE, h.did, true));
check("a window that will not move is not the end of it", has(await h.tap("./#settings"), "open", SCOPE + "#settings"));
for (const out of ["https://evil.example/", "//evil.example/console/", "../elsewhere", "/", "javascript:alert(1)", "http://host.example/console/", "https://["]) {
  check(`a tap never leaves the console: ${out}`, has(await worker([]).tap(out), "open", SCOPE));
}

done();
