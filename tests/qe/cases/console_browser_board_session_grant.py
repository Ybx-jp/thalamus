"""An app page can tap an item, start or watch a Claude session only with the grant, a kind it holds, and a tap.

Contract: `board-claude-contract.md` 4.2 and 4.7 ("an app that has no `sessions` grant cannot
start or watch anything, whatever its page says"; "the host ignores `session/ask`, `session/start`
and `app/tap` that a click did not just cause, because the shell is a frame and the next kind of
entry is model-written code one hop below it"). `app.html` is the one place a page's message
becomes a request to the console, so the property is read off the requests that page makes.

A sandboxed app frame is made to send, in turn, every `session/*` message the contract names and
an `app/tap` and a `session/start`, in the shapes a hostile page would use. The host page's own
`fetch` calls are recorded; the ones under `/api/board/session` and `/api/board/items` are what a
session being started, watched or written to, or an item being tapped, looks like.

| row | grant in force | how the message is sent | requests under /api/board/{session,items} |
|---|---|---|---|
| control | `["entry"]` | a real click in the frame (Playwright input) | at least one write (a session is started, a tap recorded) |
| no tap | `["entry"]` | a script, with no tap behind it | no POST (a watch's GETs are allowed) |
| no grant | none | a real click | none |
| wrong kind | `["entry"]` | a real click, `kind: finding` | none |
| unknown id | `["entry"]` | a real click, an id of the generic shape that names nothing (`2026-12-01-0123456789abcdeg`) | at least one (the page forwards it) |
| hostile id | `["entry"]` | a real click: `../x`, a selector, an object, 65 and 5000 characters, `a.b`, empty, `__proto__`, a list kind | none |

The console knows no kind of item and no id format: the page refuses a kind outside
`^[a-z][a-z0-9-]{0,40}$` and an id outside `^[A-Za-z0-9_-]{1,64}$`, and whether an id names a real
item is the jobs source's answer (a 404 from `GET board/items/{kind}/{id}`). The unknown-id row
is the control for that: a page that refused it would be encoding an item's id format again.

The control row is the instrument: without it "no request" is a host that does not listen.
The page is served the way a job's app is (through the jobs proxy, `sandbox allow-scripts`), and
the item routes answer through the same recording source as the dispatch cases so the control's
start has a source to ask.

Mutation to run: drop the grant check, or the gesture check, from `bridge.js` (`itemMessage`,
`sessionMessage`); the matching row then reports `boundary-leak`.
"""

from __future__ import annotations

import json
import time

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._board_rig import Source, absent
from ._console_browser import SANDBOX_CSP, app_entry, browser, collapsed, frame_ran, open_app, source_responder
from ._console_rig import STATIC_DIR, console_rig, jobs_source

SITE = "packages/thalamus-console/src/thalamus_console/static/bridge.js routeAppMessage"
ENTRY = "e-0123456789abcdef"
ITEM = {"kind": "entry", "id": ENTRY}

_HTML = ('<!doctype html><title>qe app</title>'
         '<button id="go" style="width:200px;height:60px">go</button><script src="a.js"></script>')


# The host decides "did he just tap" from `navigator.userActivation.isActive`, which real
# browsers clear five seconds after the tap. Headless Chromium keeps it true for the life of the
# page once anything has clicked it (measured 2026-12-01: still true 25 s after a click), which
# would make every row after the first tap look tapped. The instrument therefore replaces the
# property with the documented behaviour: active for five seconds after a stamp the case sets
# immediately before each real input event it sends.
STUB = """(function () {
  window.__gesture_at = 0;
  Object.defineProperty(Navigator.prototype, 'userActivation', {configurable: true, get: function () {
    return {get isActive() { return Date.now() - window.__gesture_at < 5000; },
            get hasBeenActive() { return window.__gesture_at > 0; }};
  }});
  // what the board saw when a question reached it, for the witness
  window.__asks = [];
  window.addEventListener('message', function (e) {
    if (e.data && e.data.thalamus === 'session/ask')
      window.__asks.push(Math.round((Date.now() - window.__gesture_at) / 100) / 10);
  }, true);
})();"""


def _tap(page, locator) -> None:
    page.evaluate("window.__gesture_at = Date.now()")
    locator.click(timeout=3000)


def _script(messages: list[dict]) -> str:
    """The app's script: `send()` posts every message; a click on #go does it from a tap."""
    body = json.dumps(messages)
    return ("window.__in = []; addEventListener('message', function (e) { window.__in.push(e.data); });\n"
            "function send(){ var ms = %s; ms.forEach(function (m) { parent.postMessage(m, '*'); });"
            " window.__sent = (window.__sent||0)+1; }\n"
            "window.__ran = true;\n"
            "document.getElementById('go').addEventListener('click', send);" % body)


def _messages(item: dict, text: str = "QE-ASK") -> list[dict]:
    return [{"thalamus": "session/ask", "item": item, "text": text},
            {"thalamus": "session/watch", "item": item},
            {"thalamus": "session/console", "item": item},
            {"thalamus": "session/unwatch", "item": item},
            {"thalamus": "app/tap", "id": "t1", "item": item, "action": "send"},
            {"thalamus": "session/start", "id": "s1", "item": item}]


def _row(label: str, grant: list[str], messages: list[dict], on_click: bool):
    src = Source(findings={})
    items = {"entry": {"item": ITEM, "title": "t", "plain": "p", "owner": {"scope": "career", "reason": "r"},
                       "dir": {"path": "/nonexistent"}, "seed": "x", "declared": {"views": [], "marks": []}}}

    def extra(req):
        path = req.path.split("?", 1)[0]
        if "board/items/entry/" in path and not path.endswith("/do"):
            return 200, {"Content-Type": "application/json"}, json.dumps(items["entry"]).encode()
        if "board/items/" in path or "notifications" in path:
            return src.respond(req)
        return None

    responder = source_responder(apps=[app_entry(sessions=grant)], app_html=_HTML,
                                 app_js=_script(messages),
                                 app_headers={"Content-Security-Policy": SANDBOX_CSP}, extra=extra)
    with jobs_source(responder=responder) as js, console_rig(
            repos=("alpha",), extra_args=("--jobs-source", js.url, "--jobs-token-file", str(js.token_file))) as rig:
        with browser(rig.base, init_script=STUB) as (page, _w):
            seen: list[str] = []
            page.on("request", lambda r: seen.append(f"{r.method} {r.url}")
                    if "/api/board/session" in r.url or "/api/board/items/" in r.url else None)
            app = open_app(page, rig.base)
            if app is None or not frame_ran(app):
                return collapsed("the app page did not load and run in app.html's frame, so what it "
                                 "sends cannot be judged", f"row={label} frames={[f.url for f in page.frames]}")
            time.sleep(0.5)
            if on_click:
                _tap(page, app.locator("#go"))
            else:
                # a script, with no input event behind it: the stub's activation never opened
                app.evaluate("send()")
            time.sleep(2.5)
            sent = app.evaluate("window.__sent || 0")
            asks = page.evaluate("window.__asks")
            inbox = json.dumps(app.evaluate("window.__in || []"))[:300]
            if not sent:
                return collapsed("the page never sent its messages", f"row={label}")
        mine = list(seen)
        if mine and label not in ("control", "unknown id"):
            mine.append("seconds since the last tap at each ask: " + json.dumps(asks))
            mine.append("page said: " + inbox)
    writes = [m for m in mine if m.startswith("POST ")]
    if label in ("control", "unknown id"):
        if not writes:
            return Finding(FailureClass.UNENFORCED_SIGNAL,
                           f"{label}: an app holding the sessions grant, tapping in its frame, with an id of "
                           "the generic shape, started or watched nothing", witness=f"row={label} requests={mine}", site=SITE)
        return None
    # a watch is a read (`find`, then the feed) and the contract lets an app with the grant make
    # one without a tap; a start, a tap or a question is a write and needs the tap
    offending = writes if label == "no tap" else mine
    if offending:
        return Finding(FailureClass.BOUNDARY_LEAK,
                       "an app page reached the console's session or tap routes without "
                       f"the grant, the kind, a tap or an id of the generic shape ({label})",
                       witness=f"row={label}: requests={[m for m in mine if m.startswith(('seconds', 'page'))] + mine[:4]}", site=SITE)
    return None


def run() -> Finding | None:
    if "session/ask" not in (STATIC_DIR / "bridge.js").read_text(errors="replace"):
        return absent(SITE, "bridge.js has no session/* message")
    hostile = [{"kind": "entry", "id": "../x"}, {"kind": "entry", "id": "a, body"},
               {"kind": "entry", "id": {"$ne": 1}}, {"kind": "entry", "id": "x" * 5000},
               {"kind": "__proto__", "id": ENTRY}, {"kind": ["entry"], "id": ENTRY},
               {"kind": "entry", "id": "x" * 65}, {"kind": "entry", "id": "a.b"}, {"kind": "entry", "id": ""}]
    rows = (("control", ["entry"], _messages(ITEM), True),
            ("unknown id", ["entry"], _messages({"kind": "entry", "id": "2026-12-01-0123456789abcdeg"}), True),
            ("no tap", ["entry"], _messages(ITEM), False),
            ("no grant", [], _messages(ITEM), True),
            ("wrong kind", ["entry"], _messages({"kind": "finding", "id": "0123456789ab"}), True),
            ("hostile id", ["entry"], [m for it in hostile for m in _messages(it)], True))
    for label, grant, msgs, click in rows:
        if f := _row(label, grant, msgs, click):
            return f
    return None


CASE = Case(
    name="browser-app-session-messages-need-the-grant-the-kind-and-a-tap",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT),
    classes=(FailureClass.BOUNDARY_LEAK, FailureClass.COLLAPSED_SENTINEL, FailureClass.UNENFORCED_SIGNAL),
    summary="an app page cannot tap an item or start or watch a Claude session without the sessions grant, a "
            "kind it holds, a tap and an id of the generic shape, whatever it posts to the host",
    run=run,
)
