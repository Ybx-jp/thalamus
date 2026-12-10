"""An app page can start or watch a Claude session only with the grant, a kind it holds, and a tap.

Contract: `board-claude-contract.md` 4.2 and 4.7 ("an app that has no `sessions` grant cannot
start or watch anything, whatever its page says"; "the board ignores `session/ask` that a click
did not just cause, because the shell is a frame and the next kind of entry is model-written
code one hop below it"). The board is the one place a page's message becomes a request to the
console, so the property is read off the requests the board page makes.

A sandboxed app frame is made to send, in turn, every `session/*` message the contract names, in
the shapes a hostile page would use. The board page's own `fetch` calls are recorded; the ones
under `/api/board/session` are what a session being started, watched or written to looks like.

| row | grant in force | how the message is sent | requests under /api/board/session |
|---|---|---|---|
| control | `["entry"]` | a real click in the frame (Playwright input) | at least one (a session is started) |
| no tap | `["entry"]` | a script, on a timer, after the tap that opened the page has expired | no POST (a watch's GETs are allowed) |
| no grant | none | a real click | none |
| wrong kind | `["entry"]` | a real click, `kind: finding` | none |
| unknown id | `["entry"]` | a real click, an id of the generic shape that names nothing (`2026-12-01-0123456789abcdeg`) | at least one (the page forwards it) |
| hostile id | `["entry"]` | a real click: `../x`, a selector, an object, 65 and 5000 characters, `a.b`, empty, `__proto__`, a list kind | none |

The console knows no kind of item and no id format: the page refuses a kind outside
`^[a-z][a-z0-9-]{0,40}$` and an id outside `^[A-Za-z0-9_-]{1,64}$`, and whether an id names a real
item is the jobs source's answer (a 404 from `GET board/items/{kind}/{id}`). The unknown-id row
is the control for that: a page that refused it would be encoding an item's id format again.

The control row is the instrument: without it "no request" is a board that does not listen.
The page is served the way a job's app is (through the jobs proxy, `sandbox allow-scripts`), and
the item routes answer through the same recording source as the dispatch cases so the control's
start has a source to ask.

Written before the board page handles `session/*` (the frontend's `board-claude-ui`); until
`bridge.js` (or `board.js`) names `session/ask` the case reports `board surface not served` and a known-red entry
pins that. Mutation to run on the built page: drop the grant check, or the gesture check, from
`routeAppMessage`'s `session/*` cases; the matching row then reports `boundary-leak`.
"""

from __future__ import annotations

import json
import time

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._board_rig import Source, absent
from ._console_browser import SANDBOX_CSP, board_world, browser, collapsed, source_responder
from ._console_rig import STATIC_DIR, console_rig, jobs_source

SITE = "packages/thalamus-console/src/thalamus_console/static/bridge.js routeAppMessage"
ENTRY = "e-0123456789abcdef"
ITEM = {"kind": "entry", "id": ENTRY}

_HTML = ('<!doctype html><title>qe app</title><button id="open" style="width:200px;height:60px">open</button>'
         '<button id="go" style="width:200px;height:60px">go</button><script src="a.js"></script>')


# The board decides "did he just tap" from `navigator.userActivation.isActive`, which real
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


def _script(messages: list[dict], *, on_click: bool) -> str:
    body = json.dumps(messages)
    send = "window.__in = []; addEventListener('message', function (e) { window.__in.push(e.data); }); function send(){ var ms = %s; ms.forEach(function (m) { parent.postMessage(m, '*'); }); window.__sent = (window.__sent||0)+1; }" % body
    # `#open` asks the board for the full page (only the full page may talk about a session). The
    # untapped variant sends well after the tap that opened it, past the activation window.
    opener = ("document.getElementById('open').addEventListener('click', function () {"
              " parent.postMessage({thalamus: 'app/open'}, '*'); });")
    if on_click:
        return send + "\nwindow.__ran = true;" + opener + "document.getElementById('go').addEventListener('click', send);"
    # No page timer: the case sends from outside, once the activation window of the last tap has
    # provably closed (see `_row`). A timer from page load lands inside the window whenever the
    # tap that opened the page was retried late, which a slow runner does.
    return send + "\nwindow.__ran = true;" + opener


def _messages(item: dict, text: str = "QE-ASK") -> list[dict]:
    return [{"thalamus": "session/ask", "item": item, "text": text},
            {"thalamus": "session/watch", "item": item},
            {"thalamus": "session/console", "item": item},
            {"thalamus": "session/unwatch", "item": item}]


_RETRY = object()


def _row(label: str, grant: list[str], messages: list[dict], on_click: bool):
    board = board_world(lambda n: f"w{n}")
    src = Source(findings={})
    items = {"entry": {"item": ITEM, "title": "t", "plain": "p", "owner": {"scope": "career", "reason": "r"},
                               "dir": {"path": "/nonexistent"}, "seed": "x", "declared": {"views": [], "marks": []}}}
    state = {"js": _script(messages, on_click=on_click)}
    base = source_responder(board_world(lambda n: f"w{n}"), board=board, app_html=_HTML, app_js="",
                            app_headers={"Content-Security-Policy": SANDBOX_CSP})

    def responder(req):
        path = req.path.split("?", 1)[0]
        if "/files/" in path and path.endswith(".js"):
            return 200, {"Content-Type": "application/javascript", "Content-Security-Policy": SANDBOX_CSP}, \
                state["js"].encode()
        if path.endswith("/apps") and req.method == "GET":
            g = {"read": [], "write": []}
            if grant:
                g["sessions"] = grant
            return 200, {"Content-Type": "application/json"}, json.dumps(
                {"apps": [{"id": "qe-app", "title": "qe", "grant": g}]}).encode()
        if "board/items/entry/" in path:
            return 200, {"Content-Type": "application/json"}, json.dumps(items["entry"]).encode()
        if "board/items/" in path or "notifications" in path:
            return src.respond(req)
        return base(req)

    with jobs_source(responder=responder) as js, console_rig(
            repos=("alpha",), extra_args=("--jobs-source", js.url, "--jobs-token-file", str(js.token_file))) as rig:
        with browser(rig.base, init_script=STUB) as (page, _w):
            seen: list[str] = []
            page.on("request", lambda r: seen.append(f"{r.method} {r.url}")
                    if "/api/board/session" in r.url else None)
            page.goto(rig.base + "/board.html")
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and not page.locator("#main iframe").count():
                time.sleep(0.2)
            app = None
            while time.monotonic() < deadline and app is None:
                app = next((f for f in page.frames if "/apps/qe-app/files/" in f.url), None)
                time.sleep(0.2)
            if app is None or not app.evaluate("window.__ran === true"):
                return collapsed("the app page did not load and run in the board's frame, so what it "
                                 "sends cannot be judged", f"row={label} frames={[f.url for f in page.frames]}")
            # the board redraws a tile while it loads; a tap that lands on a frame about to be
            # replaced is lost, so the tap is repeated until the full page is up
            for _try in range(4):
                tile = next((f for f in page.frames if "/apps/qe-app/files/" in f.url), None)
                try:
                    _tap(page, tile.locator("#open"))
                except Exception:  # noqa: BLE001
                    continue
                stop = time.monotonic() + 4
                while time.monotonic() < stop and len(
                        [f for f in page.frames if "/apps/qe-app/files/" in f.url]) < 2:
                    time.sleep(0.2)
                if len([f for f in page.frames if "/apps/qe-app/files/" in f.url]) >= 2:
                    break
            time.sleep(0.5)
            frames = [f for f in page.frames if "/apps/qe-app/files/" in f.url]
            if len(frames) < 2:
                return collapsed("the tile did not open its full page, so no frame is allowed to "
                                 "talk about a session", f"row={label} frames={[f.url for f in page.frames]}")
            if on_click:
                for f in frames:
                    try:
                        _tap(page, f.locator("#go"))
                    except Exception:  # noqa: BLE001 — the frame under the overlay is not clickable
                        pass
                time.sleep(2.5)
            else:
                # wait out the stubbed activation window (5 s from the last stamp) measured on the page's
                # own clock, then send; the send is a script, with no input event behind it
                wait = page.evaluate("Math.max(0, window.__gesture_at + 5800 - Date.now())")
                time.sleep(wait / 1000)
                for f in frames:
                    f.evaluate("send()")
                time.sleep(2.5)
            sent = sum(f.evaluate("window.__sent || 0") for f in frames)
            asks = page.evaluate("window.__asks")
            inbox = [json.dumps(f.evaluate("window.__in || []"))[:300] for f in frames]
            if not sent:
                return collapsed("the page never sent its messages", f"row={label}")
        mine = list(seen)
        if label == "no tap" and any(t < 5.5 for t in asks):
            return _RETRY   # a retried tap landed inside the activation window: not an untapped send
        if mine and label not in ("control", "unknown id"):
            mine.append("seconds since the last tap at each ask: " + json.dumps(asks))
            mine.append("page said: " + " || ".join(inbox))
    writes = [m for m in mine if m.startswith("POST ")]
    if label in ("control", "unknown id"):
        if not writes:
            return Finding(FailureClass.UNENFORCED_SIGNAL,
                           f"{label}: an app holding the sessions grant, tapping in its frame, with an id of "
                           "the generic shape, started or watched nothing", witness=f"row={label} requests={mine}", site=SITE)
        return None
    # a watch is a read (`find`, then the feed) and the contract lets an app with the grant make
    # one without a tap; a start or a question is a write and needs the tap
    offending = writes if label == "no tap" else mine
    if offending:
        return Finding(FailureClass.BOUNDARY_LEAK,
                       "an app page reached the console's session routes without "
                       f"the grant, the kind, a tap or an id of the generic shape ({label})",
                       witness=f"row={label}: requests={[m for m in mine if m.startswith(('seconds', 'page'))] + mine[:4]}", site=SITE)
    return None


def run() -> Finding | None:
    pages = [*STATIC_DIR.glob("board*.js"), STATIC_DIR / "bridge.js"]
    if "session/ask" not in "\n".join(p.read_text(errors="replace") for p in pages if p.exists()):
        return absent(SITE, "neither board.js nor bridge.js has a session/* message")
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
        f = _row(label, grant, msgs, click)
        for _again in range(3):
            if f is not _RETRY:
                break
            f = _row(label, grant, msgs, click)
        if f is _RETRY:
            return collapsed("an untapped send could not be made outside the activation window of "
                             "the tap that opened the page, in four tries", f"row={label}")
        if f:
            return f
    return None



CASE = Case(
    name="browser-app-session-messages-need-the-grant-the-kind-and-a-tap",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT),
    classes=(FailureClass.BOUNDARY_LEAK, FailureClass.COLLAPSED_SENTINEL, FailureClass.UNENFORCED_SIGNAL),
    summary="an app page cannot start or watch a Claude session without the sessions grant, a kind it "
            "holds, a tap and an id of the generic shape, whatever it posts to the board",
    run=run,
)
