"""A sandboxed app frame cannot write through the jobs proxy.

docs/console.md: a write is forwarded only after the Origin check. An app page is a sandboxed
frame (opaque origin, `connect-src 'self'`), so a simple cross-origin POST (text/plain, no
preflight) from it to another app's write route through the console's `/api/jobs/` proxy
carries `Origin: null` and must be refused before it reaches the source.

Controls: the app frame ran; a write from the console's own origin reaches the source (the gate
admits it); every POST from the frame left the browser, so the gate was actually tested.
"""

from __future__ import annotations

import json

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_browser import PREFIX, board_world, browser, collapsed, finding, jobs_world, source_responder
from ._console_rig import console_rig, jobs_source

CSP = ("sandbox allow-scripts; default-src 'none'; script-src 'self'; connect-src 'self'; "
       "style-src 'self' 'unsafe-inline'; frame-src 'self'")
HTML = '<!doctype html><title>qe app</title><script src="a.js"></script><p>qe app</p>'

JS = r"""
var m = location.pathname.match(/apps\/([^/]+)\/files\/(.*)$/) || [];
window.__app = m[1];
window.__ran = true; window.__got = [];
window.__send = function (msg) { parent.postMessage(msg, '*'); };
window.__post = function (path, ct, body) {
  return fetch(path, {method: 'POST', headers: {'Content-Type': ct}, body: body}).then(function (r) { return r.status; }, function (e) { return 'err ' + e; });
};
"""


def _board() -> dict:
    board = board_world(lambda n: f"w{n}")
    board["widgets"] = [
        {"id": "w-a", "kind": "app", "title": "app a", "binding": {}, "show_when": "always",
         "x": 0, "y": 0, "w": 2, "h": 3},
        {"id": "w-b", "kind": "app", "title": "app b", "binding": {}, "show_when": "always",
         "x": 2, "y": 0, "w": 2, "h": 3}]
    return board


def _responder(board):
    base = source_responder(jobs_world(lambda n: f"w{n}"), board=board, app_html=HTML, app_js=JS,
                            app_headers={"Content-Security-Policy": CSP})

    def respond(req):
        path = req.path.split("?", 1)[0]
        rest = path[len(PREFIX):] if path.startswith(PREFIX) else path
        if rest == "board/eval":
            wid = (json.loads(req.body or b"{}").get("widget") or {}).get("id")
            app = {"w-a": "qe-app-a", "w-b": "qe-app-b"}.get(wid, "qe-app-a")
            return 200, {"Content-Type": "application/json"}, json.dumps(
                {"title": wid, "app": app}).encode()
        return base(req)
    return respond


def run() -> Finding | None:
    """A sandboxed app frame (opaque origin, connect-src 'self') sends a simple cross-origin POST
    (text/plain, no preflight) to another app's write route through the console's jobs proxy.
    docs/console.md: a write is forwarded only after the Origin check, so it never reaches the source."""
    board = _board()
    with jobs_source(responder=_responder(board)) as src:
        with console_rig(extra_args=("--jobs-source", src.url,
                                     "--jobs-token-file", str(src.token_file))) as rig:
            with browser(rig.base) as (page, _w):
                page.goto(rig.base + "/board.html")
                page.wait_for_timeout(4000)
                fa = next((f for f in page.frames if "/apps/qe-app-a/files/" in f.url), None)
                if fa is None or not fa.evaluate("window.__ran === true"):
                    return collapsed("the app frame did not run", f"frames={[f.url for f in page.frames]}")
                # control: the console's own origin may write (the gate admits it)
                ctl = page.evaluate("fetch('/api/jobs/apps/qe-app-b/write', {method: 'POST', headers: {'Content-Type': 'application/json'},"
                                    " body: JSON.stringify({ctl: 1})}).then(r => r.status)")
                page.wait_for_timeout(500)
                writes = lambda: [r for r in src.requests if r.method == "POST" and r.path.endswith("/apps/qe-app-b/write")]  # noqa: E731
                if len(writes()) != 1:
                    return collapsed("a write from the console's own origin did not reach the source",
                                     f"status={ctl} writes={len(writes())}")
                seen, left = {}, []
                page.on("request", lambda r: left.append(r.all_headers()) if r.method == "POST" and r.url.endswith("/qe-app-b/write")
                        and "sandboxed" in (r.post_data or "") else None)
                for ct in ("text/plain", "text/plain;charset=UTF-8", "application/x-www-form-urlencoded"):
                    before = len(writes())
                    seen[ct] = fa.evaluate("([ct]) => window.__post('/api/jobs/apps/qe-app-b/write', ct, JSON.stringify({sandboxed: true}))", [ct])
                    page.wait_for_timeout(600)
                    if len(writes()) > before:
                        return finding(
                            FailureClass.BOUNDARY_LEAK,
                            "a sandboxed app frame's cross-origin POST reached another app's write route at the jobs source",
                            f"frame qe-app-a POST /api/jobs/apps/qe-app-b/write Content-Type: {ct} -> status {seen[ct]}; the source recorded it "
                            f"with Authorization present={'Authorization' in src.requests[-1].headers or any('uthor' in k for k in src.requests[-1].headers)}; "
                            f"body={writes()[-1].body[:60]!r}", "packages/thalamus-console/src/thalamus_console/server.py")
                if len(left) < 3:
                    return collapsed("the sandboxed frame's POSTs did not leave the browser, so the gate was not tested",
                                     f"sent={left}")
    return None


CASE = Case(
    name="browser-sandboxed-app-frame-cannot-write-through-the-jobs-proxy",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT,
               Substrate.CONSOLE_UNBUILT_JOBS_API, Substrate.CONSOLE_UNBUILT_BOARD_PAGE),
    classes=(FailureClass.BOUNDARY_LEAK, FailureClass.COLLAPSED_SENTINEL),
    summary="a text/plain POST from a sandboxed app frame to /api/jobs/apps/<other>/write is refused by the Origin gate",
    run=run,
)

CASES = (CASE,)
