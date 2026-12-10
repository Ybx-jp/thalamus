"""A sandboxed app frame cannot write through the source proxy.

docs/console.md: a write is forwarded only after the Origin check. An app page is a sandboxed
frame (opaque origin, `connect-src 'self'`), so a simple cross-origin POST (text/plain, no
preflight) from it to another app's API through the console's `/api/source/apps/<app>/api/`
proxy carries `Origin: null` and must be refused before it reaches the source.

Controls: the app frame ran; a write from the console's own origin reaches the source (the gate
admits it); every POST from the frame left the browser, so the gate was actually tested.
"""

from __future__ import annotations

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_browser import app_entry, browser, collapsed, finding, frame_ran, open_app, source_responder
from ._console_rig import console_rig, app_source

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


def _apps() -> list[dict]:
    return [app_entry("qe-app-a", title="app a"), app_entry("qe-app-b", title="app b")]


def run() -> Finding | None:
    """A sandboxed app frame (opaque origin, connect-src 'self') sends a simple cross-origin POST
    (text/plain, no preflight) to another app's API through the console's source proxy.
    docs/console.md: a write is forwarded only after the Origin check, so it never reaches the source."""
    resp = source_responder(apps=_apps(), app_html=HTML, app_js=JS,
                            app_headers={"Content-Security-Policy": CSP})
    with app_source(responder=resp) as src:
        with console_rig(extra_args=("--app-source", src.url,
                                     "--app-source-token-file", str(src.token_file))) as rig:
            with browser(rig.base) as (page, _w):
                fa = open_app(page, rig.base, "qe-app-a")
                page.wait_for_timeout(1500)
                if fa is None or not frame_ran(fa):
                    return collapsed("the app frame did not run", f"frames={[f.url for f in page.frames]}")
                # control: the console's own origin may write (the gate admits it)
                ctl = page.evaluate("fetch('/api/source/apps/qe-app-b/api/write', {method: 'POST', headers: {'Content-Type': 'application/json'},"
                                    " body: JSON.stringify({ctl: 1})}).then(r => r.status)")
                page.wait_for_timeout(500)
                writes = lambda: [r for r in src.requests if r.method == "POST" and r.path.endswith("/apps/qe-app-b/api/write")]  # noqa: E731
                if len(writes()) != 1:
                    return collapsed("a write from the console's own origin did not reach the source",
                                     f"status={ctl} writes={len(writes())}")
                seen, left = {}, []
                page.on("request", lambda r: left.append(r.all_headers()) if r.method == "POST" and r.url.endswith("/qe-app-b/api/write")
                        and "sandboxed" in (r.post_data or "") else None)
                for ct in ("text/plain", "text/plain;charset=UTF-8", "application/x-www-form-urlencoded"):
                    before = len(writes())
                    seen[ct] = fa.evaluate("([ct]) => window.__post('/api/source/apps/qe-app-b/api/write', ct, JSON.stringify({sandboxed: true}))", [ct])
                    page.wait_for_timeout(600)
                    if len(writes()) > before:
                        return finding(
                            FailureClass.BOUNDARY_LEAK,
                            "a sandboxed app frame's cross-origin POST reached another app's API at the app source",
                            f"frame qe-app-a POST /api/source/apps/qe-app-b/api/write Content-Type: {ct} -> status {seen[ct]}; the source recorded it "
                            f"with Authorization present={'Authorization' in src.requests[-1].headers or any('uthor' in k for k in src.requests[-1].headers)}; "
                            f"body={writes()[-1].body[:60]!r}", "packages/thalamus-console/src/thalamus_console/server.py")
                if len(left) < 3:
                    return collapsed("the sandboxed frame's POSTs did not leave the browser, so the gate was not tested",
                                     f"sent={left}")
    return None


CASE = Case(
    name="browser-sandboxed-app-frame-cannot-write-through-the-source-proxy",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT,
               Substrate.CONSOLE_UNBUILT_APP_SOURCE_API),
    classes=(FailureClass.BOUNDARY_LEAK, FailureClass.COLLAPSED_SENTINEL),
    summary="a text/plain POST from a sandboxed app frame to /api/source/apps/<other>/api/write is refused by the Origin gate",
    run=run,
)

CASES = (CASE,)
