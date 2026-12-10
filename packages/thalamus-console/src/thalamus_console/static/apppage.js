// app.html: one app a jobs source serves, full page. The address names it,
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

async function bootAppPage() {
  const at = parseAppHash(location.hash);
  if (!at) return noApp("This address names no app.");
  const list = await ensureAppList();
  const meta = list.find((a) => a && a.id === at.app);
  if (!meta) return noApp(`The jobs source lists no app named ${at.app}, or could not be reached.`);
  if (typeof meta.title === "string" && meta.title) document.title = meta.title + " · Thalamus Console";
  const frame = appFrame(at.app, "page", at.view);
  document.getElementById("main").replaceChildren(frame);
  registerFrame(frame, null, at.app, "page");
  window.addEventListener("message", (ev) => hostMessage(ev, {
    close: () => { location.href = "./"; },
    navigate: (win, r) => { history.replaceState(null, "", appHash(at.app, r.view)); },
    run: (win, r) => { location.href = "jobs.html#/run/" + encodeURIComponent(r.run); },
  }));
  // replaceState fires no hashchange, so this is only an address he changed himself.
  window.addEventListener("hashchange", () => location.reload());
}

bootAppPage();
