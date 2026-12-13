"""The source token never reaches the page, through an app's session start.

Contract: docs/console-apps.md, "Connecting a source" and "Starting one from the app". An app in
`app.html`'s frame sends `session/start {request}`; the host page posts it to the console's
`/api/app/sessions`, which asks the source `POST sessions/plan` with the bearer token the console
holds and starts the session the source's spec describes. Nothing the page sees (its own requests and
the console's replies to them, headers and bodies) may carry that token, and the page never sends an
`Authorization` header of its own.

Controls: the app's frame ran, the plan reached the source (so the token's path was exercised), and the
console's own request to the source carries the token (so it is the token that is absent from the page,
not a token nothing sent). The tap is a real click in the frame; the host's activation check is read
from `navigator.userActivation`, which headless Chromium keeps true after a click.

**Driven red** by having the console echo its token (the `Authorization` header value) in the
`/api/app/sessions` reply body: the page's response log then contains it.
"""

from __future__ import annotations

import json
import time

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._app_rig import APP, apps_rig
from ._console_browser import browser, collapsed, frame_ran, open_app

SITE = "packages/thalamus-console/src/thalamus_console/server.py app_host (/api/app/sessions)"
_HTML = ('<!doctype html><title>qe app</title>'
         '<button id="go" style="width:200px;height:60px">go</button><script src="a.js"></script>')
_JS = ("window.__ran = true; window.__in = [];\n"
       "addEventListener('message', function (e) { window.__in.push(e.data); });\n"
       "document.getElementById('go').addEventListener('click', function () {\n"
       "  parent.postMessage({thalamus: 'session/start', id: 's1', request: {note: 1}}, '*'); });")


def run() -> Finding | None:
    pages: list[dict] = []
    with apps_rig() as r:
        r.source.files["index.html"] = ("text/html; charset=utf-8", _HTML)
        r.source.files["a.js"] = ("application/javascript", _JS)
        with browser(r.rig.base) as (page, _w):
            def on_response(resp):
                if resp.url.startswith(r.rig.base):
                    try:
                        body = resp.body()
                    except Exception:  # noqa: BLE001 - a redirect or an aborted body has none
                        body = b""
                    pages.append({"url": resp.url, "headers": dict(resp.headers), "body": body,
                                  "req_headers": dict(resp.request.headers), "req_body": resp.request.post_data or ""})
            page.on("response", on_response)
            app = open_app(page, r.rig.base, APP)
            if app is None or not frame_ran(app):
                return collapsed("the app did not load and run in app.html's frame, so no start was made",
                                 f"frames={[f.url for f in page.frames]}", SITE)
            time.sleep(0.5)
            page.evaluate("window.__tap = 1")
            app.locator("#go").click(timeout=3000)
            time.sleep(3.0)
            answered = app.evaluate("window.__in")
        plans = r.source.posts("sessions/plan")
    if not plans:
        return collapsed("the start never reached the source, so the token's path was not exercised",
                         f"app messages={json.dumps(answered)[:300]}", SITE)
    if not any(p.headers.get("Authorization") == f"Bearer {r.token}" for p in plans):
        return collapsed("control: the console's own request to the source did not carry the token",
                         f"headers={[dict(p.headers) for p in plans]}", SITE)
    tok = r.token.encode()
    for p in pages:
        blob = json.dumps({"h": p["headers"], "rh": p["req_headers"], "rb": p["req_body"]}).encode() + p["body"]
        if tok in blob:
            return Finding(FailureClass.BOUNDARY_LEAK, "the source token crossed to the page", witness=f"{p['url']} carries it", site=SITE)
        if any(k.lower() == "authorization" for k in p["req_headers"]):
            return Finding(FailureClass.BOUNDARY_LEAK, "the page sent an Authorization header to the console", witness=p["url"], site=SITE)
    return None


CASE = Case(
    name="browser-app-page-never-holds-the-source-token",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT),
    classes=(FailureClass.BOUNDARY_LEAK, FailureClass.COLLAPSED_SENTINEL),
    summary="through an app's session start, no request of the page or reply to it carries the token the console sends "
            "the app source, while the console's own request to the source does",
    run=run,
)
