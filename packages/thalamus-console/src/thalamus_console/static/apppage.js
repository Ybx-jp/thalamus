// app.html: one app an app source serves, full page. The address names it,
// app.html#<app>[/<view>]; the page checks the source lists that app, puts its frame over the
// whole viewport, and from then on only relays (bridge.js). The app draws everything,
// including its way back, which is `app/close` (back to the roster) or the system's back.
"use strict";

/** {app, view} from the page's hash, or null when the app id or the view is out of shape. */
function parseAppHash(hash) {
  const s = typeof hash === "string" ? hash.replace(/^#/, "") : "";
  const cut = s.indexOf("/");
  const app = cut < 0 ? s : s.slice(0, cut);
  const view = cut < 0 ? "" : s.slice(cut + 1);
  if (!app || app.length > 80 || !APP_ID.test(app) || app.indexOf("..") >= 0) return null;
  if (view && !APP_VIEW.test(view)) return null;
  return { app, view };
}

/** The hash for an app and the view it reports. */
function appHash(app, view) { return "#" + app + (view ? "/" + view : ""); }

function noApp(text) {
  const main = document.getElementById("main");
  const p = document.createElement("p");
  p.className = "ap-none";
  p.append(text, document.createElement("br"));
  const back = document.createElement("a");
  back.href = "./";
  back.textContent = "Back to the console";
  p.append(back);
  main.replaceChildren(p);
}

// How long the page says "Opening…" before it says the connection is what it waits for, and
// how long after a failed ask for the app list it asks again.
const SLOW_MS = 4000;
const LIST_RETRY_MS = 2000;

/** The cover over the frame: `text` on it, or off for good once the app has drawn. */
function waitCover() {
  const el = document.getElementById("wait"), words = document.getElementById("wait-text");
  const slow = setTimeout(() => { words.textContent = "Still connecting…"; }, SLOW_MS);
  return {
    say(text) { clearTimeout(slow); words.textContent = text; },
    off() { clearTimeout(slow); el.hidden = true; },
  };
}

async function bootAppPage() {
  const at = parseAppHash(location.hash);
  const cover = waitCover();
  if (!at) { cover.off(); return noApp("This address names no app."); }
  // The frame opens at once and the list is read beside it: a source serves no file of an app
  // it does not list, so waiting for the list first would only add a round trip.
  let spoke = false, loaded = false, listed = false;
  const frame = appFrame(at.app, at.view);
  // `load` also fires for the browser's own error page, so it lifts the cover only once the
  // console is known to answer.
  frame.addEventListener("load", () => { loaded = true; if (listed) cover.off(); });
  window.addEventListener("message", (ev) => {
    if (ev.source === frame.contentWindow) { spoke = true; cover.off(); }
    hostMessage(ev, {
      close: () => { location.href = "./"; },
      navigate: (win, r) => { history.replaceState(null, "", appHash(at.app, r.view)); },
    });
  });
  // replaceState fires no hashchange, so this is only an address he changed himself.
  window.addEventListener("hashchange", () => location.reload());
  document.getElementById("main").replaceChildren(frame);
  registerFrame(frame, at.app);

  let list = await ensureAppList();
  let failed = false;
  while (appListError) {
    failed = true;
    if (!spoke) cover.say(`The app source could not be reached (${appListError}). Trying again…`);
    await new Promise((resolve) => setTimeout(resolve, LIST_RETRY_MS));
    list = await ensureAppList();
  }
  const meta = list.find((a) => a && a.id === at.app);
  if (!meta) {
    cover.off();
    apps.delete(frame.contentWindow);
    return noApp(`The app source lists no app named ${at.app}.`);
  }
  if (typeof meta.title === "string" && meta.title) document.title = meta.title + " · Thalamus Console";
  listed = true;
  if (spoke) return;
  // A frame that opened while nothing answered holds an error page: open it again.
  if (failed) frame.src = String(frame.src);
  else if (loaded) cover.off();
}

bootAppPage();
