// The Notifications section of the settings page: this device, and the others the console
// sends to. The server keeps the list and does the sending (`notify.py`); this asks the
// browser for permission and for a subscription, and draws what is so.
//
// What this device is comes from three places that can disagree: the browser's permission,
// the subscription it holds, and the server's list. `notifyState` is the one place they
// are reduced to a word, and everything drawn follows from that word.

const NOTIFY_DEVICE = "notify-device";   // the id this device was last turned on under
let notifyInfo = null;                   // GET api/notify, or null before the first answer
let notifyMine = "";                     // the id of the subscription this browser holds
let notifyBusy = "";                     // the action in flight, as the button's word
let notifySaid = null;                   // what the last action came to: {kind, ...}

function notifyState(f) {
  if (!f.secure) return "http";
  if (!f.supported) return "nopush";
  if (!f.info) return "unknown";
  if (!f.info.available) return "noserver";
  if (f.permission === "denied") return "blocked";
  const row = (f.info.devices || []).find((d) => d.id === (f.mine || f.stored));
  if (row && row.stopped) return "stopped";
  if (row && f.mine && f.permission === "granted") return "on";
  // The server still lists the device this browser was, and the browser has dropped the
  // subscription: nothing would arrive.
  if (row) return "stopped";
  return "off";
}

// "Pixel 9 Pro · Chrome" where the browser gives a model, "Android · Chrome" where not.
function notifyDeviceName(ua, model) {
  const browser = /\bEdgA?\//.test(ua) ? "Edge" : /\bFirefox\//.test(ua) ? "Firefox"
    : /\bOPR\//.test(ua) ? "Opera" : /\bChrome\//.test(ua) ? "Chrome"
    : /\bSafari\//.test(ua) || /\biPhone|\biPad/.test(ua) ? "Safari" : "a browser";
  const system = /\bAndroid\b/.test(ua) ? "Android" : /\biPhone\b/.test(ua) ? "iPhone"
    : /\biPad\b/.test(ua) ? "iPad" : /\bWindows\b/.test(ua) ? "Windows"
    : /\bMac OS X\b/.test(ua) ? "Mac" : /\bCrOS\b/.test(ua) ? "Chromebook"
    : /\bLinux\b/.test(ua) ? "Linux" : "Unknown system";
  return `${model || system} · ${browser}`;
}

// The steps to allow notifications again. A page cannot ask twice once it was refused.
function notifyUnblockSteps(installed) {
  return installed
    ? ["On your home screen, hold the console's icon and tap App info.",
       "Tap Notifications and turn them on.",
       "Come back here. This box then shows Turn on again."]
    : ["Tap the icon to the left of the page's address.",
       "Open Permissions, then Notifications, and allow them.",
       "Come back here. This box then shows Turn on again."];
}

// The push service's key, as the bytes `subscribe` takes.
function notifyKeyBytes(text) {
  const b64 = text.replace(/-/g, "+").replace(/_/g, "/");
  return Uint8Array.from(atob(b64 + "=".repeat((4 - (b64.length % 4)) % 4)), (c) => c.charCodeAt(0));
}

// How the server names a device (`notify.device_id`): the hash of its address.
async function notifyIdOf(endpoint) {
  const sum = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(endpoint));
  return [...new Uint8Array(sum)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function notifySupported() {
  return "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

// `ready` never settles when the worker failed to install, so it is given a deadline.
function notifyWorker() {
  return Promise.race([
    navigator.serviceWorker.ready,
    new Promise((_, no) => setTimeout(() => no(new Error("The console's background worker did not start. Reload the page and try again.")), 8000)),
  ]);
}

function notifyDate(epoch) {
  return new Date(epoch * 1000).toLocaleDateString([], { month: "short", day: "numeric" });
}

// Since when an app source has not answered: the day as well, once it is not today.
function notifySilence(group, now) {
  if (!group.silent_since) return "";
  const at = new Date(group.silent_since * 1000);
  const time = at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const day = at.toDateString() === new Date(now).toDateString() ? ""
    : at.toLocaleDateString([], { month: "short", day: "numeric" }) + ", ";
  return `${group.name} has not answered since ${day}${time}. You can still change these.`;
}

async function loadNotify() {
  try {
    if (window.isSecureContext && notifySupported()) {
      const reg = await navigator.serviceWorker.getRegistration();
      const sub = reg && await reg.pushManager.getSubscription();
      notifyMine = sub ? await notifyIdOf(sub.endpoint) : "";
    }
    const r = await req("api/notify", { cache: "no-store" });
    if (!r.ok) throw new Error();
    notifyInfo = await r.json();
  } catch (e) {
    notifyInfo = null;
  }
  renderNotify();
}

async function notifyTurnOn() {
  const answer = await Notification.requestPermission();
  if (answer === "default") return { kind: "unanswered" };
  if (answer !== "granted") return null;
  const reg = await notifyWorker();
  const key = notifyInfo.key;
  const opts = { userVisibleOnly: true, applicationServerKey: notifyKeyBytes(key) };
  // Always a new subscription: an old one may belong to a key this console no longer has,
  // or be one the push service has already dropped.
  const old = await reg.pushManager.getSubscription();
  if (old) await old.unsubscribe();
  const sub = await reg.pushManager.subscribe(opts);
  let model = "";
  try {
    model = (await navigator.userAgentData.getHighEntropyValues(["model"])).model;
  } catch (e) { /* not every browser says */ }
  const was = notifyMine || localStorage.getItem(NOTIFY_DEVICE) || "";
  const { ok, data } = await postJson("api/notify/on",
    { subscription: sub.toJSON(), name: notifyDeviceName(navigator.userAgent, model), replaces: was });
  if (!ok) {
    await sub.unsubscribe();
    notifyMine = "";
    throw new Error(data.error || "The console did not answer.");
  }
  notifyMine = await notifyIdOf(sub.endpoint);
  localStorage.setItem(NOTIFY_DEVICE, notifyMine);
  notifyInfo = data;
  return null;
}

// Off, for this device or another. The server forgets it first: a subscription dropped
// here and still listed there would read as a device that stopped by itself.
async function notifyTurnOff(id) {
  const { ok, data } = await postJson("api/notify/off", { id });
  if (!ok) throw new Error(data.error || "The console did not answer.");
  notifyInfo = data;
  if (id === notifyMine) {
    const reg = await navigator.serviceWorker.getRegistration();
    const sub = reg && await reg.pushManager.getSubscription();
    if (sub) await sub.unsubscribe();
    notifyMine = "";
  }
  if (id === localStorage.getItem(NOTIFY_DEVICE)) localStorage.removeItem(NOTIFY_DEVICE);
  return null;
}

async function notifyTest() {
  const { ok, data } = await postJson("api/notify/test", { id: notifyMine });
  if (data.devices) notifyInfo = data;
  // Found stopped: the card now says so and what to do, so this adds only what became of the test.
  const me = (data.devices || []).find((d) => d.id === notifyMine);
  if (!ok && me && me.stopped) throw new Error("The test could not be sent.");
  if (!ok) throw new Error(`The test could not be sent. ${data.error || "The console did not answer."}`);
  return { kind: "sent", at: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) };
}

async function notifyChoose(id, on) {
  const { ok, data } = await postJson("api/notify/kind", { id, on });
  if (!ok) throw new Error(data.error || "The console did not answer.");
  notifyInfo = data;
  return null;
}

async function notifyDo(word, act) {
  if (notifyBusy) return;
  notifyBusy = word;
  notifySaid = null;
  renderNotify();
  try {
    notifySaid = await act();
  } catch (e) {
    notifySaid = { kind: "failed", of: word, text: (e && e.message) || "That did not work." };
  }
  notifyBusy = "";
  renderNotify();
}

function notifyEl(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text) n.textContent = text;
  return n;
}

function notifyButton(word, act, primary) {
  const b = notifyEl("button", "nt-btn" + (primary ? " primary" : ""), notifyBusy === word ? word + "…" : word);
  b.type = "button";
  b.disabled = !!notifyBusy;
  b.addEventListener("click", () => notifyDo(word, act));
  return b;
}

// One device: its name, the word for how it stands, and what follows.
function notifyCard(title, word, tone, under) {
  const card = notifyEl("div", "nt-card" + (tone === "bad" ? " bad" : ""));
  const head = notifyEl("div", "nt-head");
  head.appendChild(notifyEl("span", "admin-dot" + (tone ? " " + tone : "")));
  head.appendChild(notifyEl("span", "nt-name", title));
  head.appendChild(notifyEl("span", "nt-word" + (tone ? " " + tone : ""), word));
  card.appendChild(head);
  if (under) card.appendChild(notifyEl("div", "nt-under", under));
  return card;
}

// One kind of notification and its switch. The whole row is the control: on or off is the
// word, the knob's side and the fill, so it does not rest on colour.
function notifySwitch(kind) {
  const word = "kind:" + kind.id;
  const b = notifyEl("button", "nt-kind");
  b.type = "button";
  b.id = "nt-" + word;
  b.setAttribute("role", "switch");
  b.setAttribute("aria-checked", String(kind.on));
  b.setAttribute("aria-label", `${kind.name}. ${kind.line}`);
  b.disabled = !!notifyBusy;
  const words = notifyEl("span", "nt-kind-words");
  words.append(notifyEl("span", "nt-name", kind.name), notifyEl("span", "nt-line", kind.line));
  b.append(words, notifyEl("span", "nt-onoff", kind.on ? "on" : "off"), notifyEl("span", "nt-track"));
  b.addEventListener("click", async () => {
    await notifyDo(word, () => notifyChoose(kind.id, !kind.on));
    // The row was drawn anew: a keyboard stays on the switch it pressed.
    const again = document.getElementById(b.id);
    if (again) again.focus({ preventScroll: true });
  });
  return b;
}

// What to notify about: one set for every device, so it shows while any device is on.
function renderNotifyKinds(box, devices) {
  const groups = (notifyInfo && notifyInfo.groups) || [];
  if (!groups.length || !devices.some((d) => !d.stopped)) return;
  box.appendChild(notifyEl("h4", "nt-others", "What to notify you about"));
  box.appendChild(notifyEl("p", "nt-hint", "One set of choices for every device you turn on."));
  for (const g of groups) {
    box.appendChild(notifyEl("div", "nt-group", g.name));
    const silence = notifySilence(g, Date.now());
    if (silence) box.appendChild(notifyEl("p", "nt-hint", silence));
    const card = notifyEl("div", "nt-card nt-kinds");
    for (const k of g.kinds) {
      card.appendChild(notifySwitch(k));
      if (notifySaid && notifySaid.kind === "failed" && notifySaid.of === "kind:" + k.id) {
        card.appendChild(notifyEl("p", "nt-text bad", notifySaid.text));
      }
    }
    box.appendChild(card);
  }
}

const NOTIFY_WORDS = {
  on: ["on", "ok"], off: ["off", ""], stopped: ["stopped", "bad"], blocked: ["blocked", "bad"],
  http: ["not available", ""], nopush: ["not available", ""], noserver: ["not available", ""],
  unknown: ["no answer", ""],
};

function renderNotify() {
  const box = document.getElementById("admin-notify");
  if (!box) return;
  const state = notifyState({
    secure: window.isSecureContext, supported: notifySupported(), info: notifyInfo,
    permission: notifySupported() ? Notification.permission : "",
    mine: notifyMine, stored: localStorage.getItem(NOTIFY_DEVICE) || "",
  });
  const myId = notifyMine || localStorage.getItem(NOTIFY_DEVICE) || "";
  const devices = (notifyInfo && notifyInfo.devices) || [];
  const me = devices.find((d) => d.id === myId);
  const [word, tone] = NOTIFY_WORDS[state];
  const card = notifyCard("This device", word, tone, me && me.name);
  const say = (text, cls) => card.appendChild(notifyEl("p", cls || "nt-text", text));
  const row = (...buttons) => {
    const r = notifyEl("div", "nt-actions");
    buttons.forEach((b) => r.appendChild(b));
    card.appendChild(r);
  };

  if (state === "http") {
    say("This page was opened at an address that starts with http://, and browsers only allow notifications on https:// pages.");
    say("Open the console at its https:// address and turn them on there. If it has none yet, “Reaching it from your phone” in the console's docs sets one up.");
  } else if (state === "nopush") {
    say("This browser cannot receive notifications from web pages.");
    say("Open the console in Chrome, Edge or Firefox. On an iPhone or iPad, add it to the Home Screen and open it from there.");
  } else if (state === "noserver") {
    say(notifyInfo.reason);
  } else if (state === "unknown") {
    say("The console did not answer. If it was just updated, restart it.");
  } else if (state === "blocked") {
    say("Notifications from the console are blocked on this device. The console is not allowed to ask again, so you have to allow them yourself:");
    const steps = notifyEl("ol", "nt-steps");
    for (const s of notifyUnblockSteps(window.matchMedia("(display-mode: standalone)").matches)) steps.appendChild(notifyEl("li", "", s));
    card.appendChild(steps);
    say("Nothing to reload: the page checks when you come back.", "nt-hint");
  } else if (state === "stopped") {
    say(me.stopped ? `This device stopped getting notifications on ${notifyDate(me.stopped)}. Turn them on again to get them here.`
      : "This device no longer gets notifications. Turn them on again to get them here.");
    row(notifyButton("Turn on again", notifyTurnOn, true));
  } else if (state === "on") {
    say("Your notifications come here, even with the console closed.");
    row(notifyButton("Send a test", notifyTest), notifyButton("Turn off", () => notifyTurnOff(notifyMine)));
  } else {
    say("Get a notification when a session stops to wait for you, even with the console closed. Tap it to open that session.");
    row(notifyButton("Turn on", notifyTurnOn, true));
    say("Your browser will ask for permission. Choose Allow.", "nt-hint");
  }

  const said = notifySaid || {};
  if (said.kind === "unanswered" && state === "off") {
    say("The question was closed without an answer. Tap Turn on to ask again.");
  } else if (said.kind === "failed" && !said.of.startsWith("kind:")) {
    say(said.text, "nt-text bad");
  } else if (said.kind === "sent" && state === "on") {
    const after = notifyEl("div", "nt-after");
    after.appendChild(notifyEl("p", "nt-sent", `✓ Test sent at ${said.at}`));
    after.appendChild(notifyEl("p", "nt-text", "It should show on this device within a few seconds."));
    after.appendChild(notifyEl("p", "nt-q", "If Chrome says “Possible spam” instead"));
    after.appendChild(notifyEl("p", "nt-text", "Do this in the notification itself: show it, then choose to always trust this site. Do not choose Unsubscribe."));
    after.appendChild(notifyEl("p", "nt-q", "If nothing came, or it comes late"));
    after.appendChild(notifyEl("p", "nt-text", "Check that Do Not Disturb is off, then send another test."));
    if (/\bAndroid\b/.test(navigator.userAgent)) {
      after.appendChild(notifyEl("p", "nt-text", "On Android, also set your browser's battery use to Unrestricted, in the phone's settings for that app. Otherwise notifications can come more than an hour late while the phone sleeps."));
    }
    card.appendChild(after);
  }

  box.textContent = "";
  box.appendChild(card);
  const others = devices.filter((d) => d.id !== myId);
  if (others.length) box.appendChild(notifyEl("h4", "nt-others", "Your other devices"));
  for (const d of others) {
    const c = notifyCard(d.name, d.stopped ? "stopped" : "on", d.stopped ? "bad" : "ok",
      d.stopped ? "" : `Turned on ${notifyDate(d.since)}`);
    if (d.stopped) c.appendChild(notifyEl("p", "nt-text", `Stopped getting notifications on ${notifyDate(d.stopped)}. To start again, open the console on it and turn them on.`));
    const r = notifyEl("div", "nt-actions");
    const b = notifyButton(d.stopped ? "Remove" : "Turn off", () => notifyTurnOff(d.id));
    b.setAttribute("aria-label", `${b.textContent}: ${d.name}`);
    r.appendChild(b);
    c.appendChild(r);
    box.appendChild(c);
  }
  renderNotifyKinds(box, devices);
}

// ---- which session is in view ----
// A session waiting in front of the operator is not also sent to their phone, so each poll
// says which session this page is showing and how long since somebody used the page. What
// that is worth is the server's to decide (`waits.py`).
function notifyViewing(f) {
  if (!f.visible || f.view !== "session" || f.covered || !f.session) return "";
  return `?viewing=${encodeURIComponent(f.session)}&idle=${Math.max(0, Math.floor((f.now - f.used) / 1000))}`;
}

let notifyUsed = Date.now();
let notifyPointer = "";
// Not `scroll`: the page scrolls itself when a session writes. A pointer counts only when
// it moved on the screen, since a browser also reports a still one that the page moved under.
for (const kind of ["pointerdown", "keydown", "wheel", "touchmove"]) {
  window.addEventListener(kind, () => { notifyUsed = Date.now(); }, { capture: true, passive: true });
}
window.addEventListener("pointermove", (e) => {
  const at = `${e.screenX},${e.screenY}`;
  if (notifyPointer && at !== notifyPointer) notifyUsed = Date.now();
  notifyPointer = at;
}, { capture: true, passive: true });
document.addEventListener("visibilitychange", () => { if (!document.hidden) notifyUsed = Date.now(); });

function notifyViewingNow() {
  const w = windows.find((x) => x.index === activeIdx);
  return notifyViewing({
    visible: !document.hidden, view: document.body.dataset.view, session: w && w.session_id,
    covered: !els.admin.hidden || !els.spawn.hidden || !els.dialogue.hidden,
    used: notifyUsed, now: Date.now(),
  });
}

// ---- where a tap lands ----
// `#session=<id>` opens that session, on the same wait for its window as `?session=`. A
// hash, because a console already open then moves without reloading.
function openSessionFromHash() {
  const to = deepLinkTarget("?" + location.hash.slice(1), Date.now(), DEEP_LINK_WAIT_MS);
  if (!to) return;
  history.replaceState(history.state, "", location.pathname + location.search);
  deepLink = to;
  for (const panel of [els.admin, els.spawn, els.dialogue]) panel.hidden = true;
  pollLoop();
}
window.addEventListener("hashchange", openSessionFromHash);
openSessionFromHash();

// `#settings` opens the settings page: where the test notification's tap goes. The hash is
// taken off at once, so closing the page and reloading does not open it again.
function openSettingsFromHash() {
  if (location.hash !== "#settings") return;
  history.replaceState(history.state, "", location.pathname + location.search);
  if (els.admin.hidden) document.getElementById("admin-btn").click();
  els.admin.scrollTop = 0;
}
window.addEventListener("hashchange", openSettingsFromHash);
openSettingsFromHash();

// The way back from the browser's or the phone's own settings, where a block is lifted.
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && !els.admin.hidden && !notifyBusy) loadNotify();
});
