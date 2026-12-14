"""An app page starts, watches, messages or opens a session only for its own sessions, with the flag and with a tap.

Contract: docs/console-apps.md, "The frame" and "Sessions". `bridge.js` is the one place a frame's
message becomes a request to the console, so the property is read off the requests that page makes.
A frame sends `session/start {request}`, `session/list`, `session/watch|unwatch {handle}`,
`session/say {handle, text}` and `session/open {handle}`; start, say and open go only while the page
carries a tap (the browser's user activation), a start only for an app the source lists with
`"sessions": true`, and every call names the frame's own app, taken from the frame and never from the
message.

A sandboxed app frame is made to send every one of those messages, in the shapes a hostile page would
use. The host page's own `fetch` calls are recorded; the ones under `/api/app/sessions` are what a
session being started, watched or written to looks like.

| row | app and flag | how the messages are sent | requests under /api/app/sessions |
|---|---|---|---|
| control | `qe-app`, sessions | a real click in the frame | a POST for the start and one for the say, GETs for the watch and list |
| no tap | `qe-app`, sessions | a script, with no tap behind it | no POST |
| no flag | `qe-plain`, no sessions | a real click | no start (the say to a session it does not own reaches the console, which answers 404) |
| hostile handle | `qe-app`, sessions | a real click: `../x`, capitals, an object, 13 and 5000 characters, empty | none |
| hostile request | `qe-app`, sessions | a real click: a list, a string, null, an object of 9 KB | no start |
| not mine | `qe-app`, sessions | watch, say, open of a session `qe-other` owns | the console answers 404 / "unknown"; nothing is typed; the frame is never handed an item of it |

The control row is the instrument: without it "no request" is a host that does not listen. In the
control row the frame also watches its own session and must be handed an event the session's tool
call produced, as an item with `role: "event"`.

Mutation to run: drop the gesture check, the `sessions` flag check or the handle check from `bridge.js`
(`sessionMessage`, `routeAppMessage`); the matching row then reports `boundary-leak`.
"""

from __future__ import annotations

import json
import time

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._app_rig import APP, OTHER, PLAIN, apps_rig
from ._console_browser import browser, collapsed, frame_ran, open_app

SITE = "packages/thalamus-console/src/thalamus_console/static/bridge.js routeAppMessage"

_HTML = ('<!doctype html><title>qe app</title>'
         '<button id="go" style="width:200px;height:60px">go</button><script src="a.js"></script>')


# The host decides "did he just tap" from `navigator.userActivation.isActive`, which real browsers clear
# five seconds after the tap. Headless Chromium keeps it true for the life of the page once anything has
# clicked it (measured 2026-12-01: still true 25 s after a click), which would make every row after the
# first tap look tapped. The instrument therefore replaces the property with the documented behaviour:
# active for five seconds after a stamp the case sets immediately before each real input event it sends.
STUB = """(function () {
  window.__gesture_at = 0;
  Object.defineProperty(Navigator.prototype, 'userActivation', {configurable: true, get: function () {
    return {get isActive() { return Date.now() - window.__gesture_at < 5000; },
            get hasBeenActive() { return window.__gesture_at > 0; }};
  }});
})();"""


def _tap(page, locator) -> None:
    page.evaluate("window.__gesture_at = Date.now()")
    locator.click(timeout=3000)


def _script(messages: list[dict]) -> str:
    """The app's script: `send()` posts every message; a click on #go does it from a tap."""
    return ("window.__in = []; addEventListener('message', function (e) { window.__in.push(e.data); });\n"
            "function send(){ var ms = %s; ms.forEach(function (m) { parent.postMessage(m, '*'); });"
            " window.__sent = (window.__sent||0)+1; }\n"
            "window.__ran = true;\n"
            "document.getElementById('go').addEventListener('click', send);" % json.dumps(messages))


def _messages(handle: str, request: object = None, text: str = "QE-SAY", open_: bool = True, unwatch: bool = False) -> list[dict]:
    """`open_` False leaves out `session/open`, which on a session the app owns takes the page away; `unwatch` ends the
    watch in the same breath, so nothing it was to be told arrives."""
    return [{"thalamus": "session/list", "id": "l1"},
            {"thalamus": "session/watch", "handle": handle},
            {"thalamus": "session/start", "id": "s1", "request": {"note": 1} if request is None else request},
            {"thalamus": "session/say", "id": "y1", "handle": handle, "text": text}] \
        + ([{"thalamus": "session/open", "id": "o1", "handle": handle}] if open_ else []) \
        + ([{"thalamus": "session/unwatch", "handle": handle}] if unwatch else [])


def _row(label: str, app: str, handle: str | None, messages: list[dict] | None, on_click: bool, setup=None) -> tuple:
    """One row: (requests under /api/app/sessions, what the frame was told, the pane text, the rig)."""
    with apps_rig() as r:
        r.source.files["index.html"] = ("text/html; charset=utf-8", _HTML)
        mine = r.start(APP, r.spec(key="mine")).json()["handle"]
        theirs = r.start(OTHER, r.spec(key="theirs")).json()["handle"]
        r.pin(mine)
        r.pin(theirs)
        h = {"mine": mine, "theirs": theirs}.get(handle or "", handle or mine)
        msgs = messages(mine, theirs) if callable(messages) else messages
        r.source.files["a.js"] = ("application/javascript",
                                  _script(msgs if msgs is not None else _messages(h, open_=handle != "mine")))
        r.page("POST", f"/api/app/sessions/{mine}/tools/note", {"args": {"text": "an event"}})
        if setup:
            setup(r, mine, theirs)
        before = r.rig.capture(1) + r.rig.capture(2)
        with browser(r.rig.base, init_script=STUB) as (page, _w):
            seen: list[str] = []
            page.on("request", lambda q: seen.append(f"{q.method} {q.url[len(r.rig.base):]} {q.post_data or ''}")
                    if "/api/app/sessions" in q.url else None)
            frame = open_app(page, r.rig.base, app)
            if frame is None or not frame_ran(frame):
                return None, collapsed("the app page did not load and run in app.html's frame, so what it sends cannot be judged",
                                       f"row={label} frames={[f.url for f in page.frames]}", SITE), r
            time.sleep(0.5)
            if on_click:
                _tap(page, frame.locator("#go"))
            else:
                frame.evaluate("send()")  # a script, with no input event behind it
            time.sleep(3.0)
            try:
                if not frame.evaluate("window.__sent || 0"):
                    return None, collapsed("the page never sent its messages", f"row={label}", SITE), r
                told = frame.evaluate("window.__in || []")
            except Exception:  # noqa: BLE001 - the page went to the console on a session: read below
                told = [{"thalamus": "navigated", "to": page.url}]
        typed = (r.rig.capture(1) + r.rig.capture(2)).replace(before, "")
        return (list(seen), told, typed, mine, theirs), None, r


def _posts(seen: list[str], what: str = "") -> list[str]:
    return [x for x in seen if x.startswith("POST ") and what in x]


def run() -> Finding | None:
    # control: a click, the app's own session, the flag
    res, f, _r = _row("control", APP, "mine", None, True)
    if f:
        return f
    seen, told, typed, mine, _theirs = res
    items = [m for m in told if m.get("thalamus") == "session/items" and m.get("handle") == mine]
    events = [i for m in items for i in m.get("items", []) if i.get("role") == "event"]
    if not [x for x in _posts(seen) if x.split(" ")[1] == "/api/app/sessions"] or not _posts(seen, "/say") \
            or not any(x.startswith("GET ") and "/api/app/sessions/" in x for x in seen):
        return Finding(FailureClass.UNENFORCED_SIGNAL, "control: a frame of an app with the sessions flag, tapping, started or "
                       "messaged nothing", witness=f"requests={[x[:100] for x in seen]}", site=SITE)
    if not events or events[0].get("event") != {"noted": "an event"} or not any(m.get("reset") for m in items):
        return Finding(FailureClass.UNENFORCED_SIGNAL, "control: a watching frame was not handed its session's event as an item",
                       witness=f"told={json.dumps(told)[:400]}", site=SITE)
    if "QE-SAY" not in typed:
        return Finding(FailureClass.UNENFORCED_SIGNAL, "control: the frame's say did not reach its session", witness=f"typed={typed[:200]!r}",
                       site=SITE)
    # open: the page goes to the console on the session it owns, and only then
    for label, which, click in (("open mine", "mine", True), ("open theirs", "theirs", True), ("open mine, no tap", "mine", False)):
        res, f, _r = _row(label, APP, which, lambda m, t, w=which: [{"thalamus": "session/open", "id": "o1", "handle": m if w == "mine" else t}],
                          click)
        if f:
            return f
        seen, told, typed, *_ = res
        went = any(m.get("thalamus") == "navigated" for m in told)
        asked = [x for x in seen if x.startswith("GET ") and "/where" in x]
        ok = {m["id"]: m for m in told if m.get("thalamus") == "app/answer"}
        if label == "open mine" and not (went and asked):
            return Finding(FailureClass.UNENFORCED_SIGNAL, "control: a tap on session/open for the app's own live session did not take the page to the console on it",
                           witness=f"seen={[x[:100] for x in seen]} told={json.dumps(told)[:200]}", site=SITE)
        if label != "open mine" and (went or ok.get("o1", {}).get("ok")):
            return Finding(FailureClass.BOUNDARY_LEAK, f"{label}: session/open took the page to a session it may not open",
                           witness=f"seen={[x[:100] for x in seen]} told={json.dumps(told)[:200]}", site=SITE)
    # no tap: a script sends everything, and nothing that writes goes out
    res, f, _r = _row("no tap", APP, "mine", None, False)
    if f:
        return f
    seen, told, typed, *_ = res
    if _posts(seen) or "QE-SAY" in typed:
        return Finding(FailureClass.BOUNDARY_LEAK, "a frame's script started, messaged or opened a session with no tap behind it",
                       witness=f"posts={[x[:120] for x in _posts(seen)]} typed={typed[:100]!r} told={json.dumps(told)[:200]}", site=SITE)
    # the app without the flag cannot start; a say to a session it does not own is the console's to refuse
    res, f, _r = _row("no flag", PLAIN, "mine", None, True)
    if f:
        return f
    seen, told, typed, mine, _t = res
    starts = [x for x in _posts(seen) if x.split(" ")[1] == "/api/app/sessions"]
    if starts or "QE-SAY" in typed:
        return Finding(FailureClass.BOUNDARY_LEAK, "an app the source did not list with sessions started a session, or typed into one it does not own",
                       witness=f"starts={[x[:120] for x in starts]} typed={typed[:100]!r}", site=SITE)
    answers = {m["id"]: m for m in told if m.get("thalamus") == "app/answer"}
    if answers.get("s1", {}).get("ok") or answers.get("y1", {}).get("ok"):
        return Finding(FailureClass.BOUNDARY_LEAK, "the frame was told its start or its say to another app's session succeeded",
                       witness=json.dumps(answers)[:300], site=SITE)
    # hostile handles never leave the page
    hostile = ["../x", "S-0123456789AB", "s-0123456789a", "s-" + "0" * 11 + "g", "x" * 13, "x" * 5000, "", {"$ne": 1}, ["s-0123456789ab"],
               "s-0123456789ab/../s-0123456789ab", "s-0123456789ab\n"]
    msgs = [m for hd in hostile for m in _messages(hd, unwatch=True) if m["thalamus"] not in ("session/start", "session/list")]
    res, f, _r = _row("hostile handle", APP, "mine", msgs, True)
    if f:
        return f
    seen, told, typed, *_ = res
    if seen or "QE-SAY" in typed:
        return Finding(FailureClass.BOUNDARY_LEAK, "a handle out of shape went to the console", witness=f"requests={[x[:140] for x in seen]}", site=SITE)
    # hostile start requests never leave the page
    reqs = [[1], "x", None, 5, {"pad": "x" * 9000}, {"a": {"b": "y" * 9000}}]
    msgs = [{"thalamus": "session/start", "id": f"s{i}", "request": q} for i, q in enumerate(reqs)]
    res, f, _r = _row("hostile request", APP, "mine", msgs, True)
    if f:
        return f
    seen, told, typed, *_ = res
    if _posts(seen):
        return Finding(FailureClass.BOUNDARY_LEAK, "a session/start whose request is not an object of at most 8 KB went to the console",
                       witness=f"posts={[x[:100] for x in _posts(seen)]}", site=SITE)
    # another app's session, and one that does not exist
    res, f, r = _row("not mine", APP, "theirs", None, True)
    if f:
        return f
    seen, told, typed, mine, theirs = res
    states = [m for m in told if m.get("thalamus") == "session/state" and m.get("handle") == theirs]
    handed = [m for m in told if m.get("thalamus") == "session/items" and m.get("handle") == theirs]
    answers = {m["id"]: m for m in told if m.get("thalamus") == "app/answer"}
    if handed or "QE-SAY" in typed or answers.get("y1", {}).get("ok") or answers.get("o1", {}).get("ok") \
            or any(s.get("state") != "unknown" for s in states):
        return Finding(FailureClass.BOUNDARY_LEAK, "a frame watched, messaged or opened a session another app owns",
                       witness=f"states={states} items={json.dumps(handed)[:200]} answers={json.dumps(answers)[:200]} typed={typed[:80]!r}",
                       site=SITE)
    if not states:
        return Finding(FailureClass.UNENFORCED_SIGNAL, "watching a session another app owns was not answered with state \"unknown\"",
                       witness=f"told={json.dumps(told)[:300]}", site=SITE)
    res, f, _r = _row("unknown handle", APP, "s-ffffffffffff", None, True)
    if f:
        return f
    seen, told, typed, *_ = res
    states = [m for m in told if m.get("thalamus") == "session/state" and m.get("handle") == "s-ffffffffffff"]
    if not states or any(s.get("state") != "unknown" for s in states):
        return Finding(FailureClass.UNENFORCED_SIGNAL, "watching a handle that names nothing was not answered with state \"unknown\"",
                       witness=f"told={json.dumps(told)[:300]}", site=SITE)
    return None


CASE = Case(
    name="browser-app-session-messages-need-the-flag-the-handle-and-a-tap",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT),
    classes=(FailureClass.BOUNDARY_LEAK, FailureClass.COLLAPSED_SENTINEL, FailureClass.UNENFORCED_SIGNAL),
    summary="an app page cannot start, message or open a session without a tap, start one without the sessions flag, reach "
            "a session another app owns, or send a handle or request out of shape, whatever it posts to the host",
    run=run,
)
