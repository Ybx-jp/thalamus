"""The source token never reaches the page, through an app's tap on an item card.

Contract: docs/console-app-source.md. An app in `app.html`'s frame taps an item with
`app/tap`; the host page posts it to the console's `/api/app/items/<kind>/<id>/do`, which
records the tap and relays it to the source with the bearer token the console holds. Nothing
the page sees (its own requests and the console's replies to them, headers and bodies) may
carry that token, and the page never sends an `Authorization` header of its own.

Controls: the app's frame ran, the tap reached the source (so the token's path was
exercised), and the console's own request to the source carries the token (so it is the
token that is absent from the page, not a token nothing sent). The grant is
`sessions: ["qe-item"]` and the tap is a real click in the frame; the host's activation check
is read from `navigator.userActivation`, which headless Chromium keeps true after a click.

**Driven red** by having the console echo its token (`Authorization` header value) in the
`/do` reply body: the page's response log then contains it.
"""

from __future__ import annotations

import json
import time

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_browser import SANDBOX_CSP, app_entry, browser, collapsed, frame_ran, open_app, source_responder
from ._console_rig import console_rig, app_source

SITE = "packages/thalamus-console/src/thalamus_console/server.py app_host (/api/app/items .../do)"
KIND = "qe-item"
ITEM = {"kind": KIND, "id": "it-2"}
_HTML = ('<!doctype html><title>qe app</title>'
         '<button id="go" style="width:200px;height:60px">go</button><script src="a.js"></script>')
_JS = ("window.__ran = true; window.__in = [];\n"
       "addEventListener('message', function (e) { window.__in.push(e.data); });\n"
       "document.getElementById('go').addEventListener('click', function () {\n"
       f"  parent.postMessage({{thalamus: 'app/tap', id: 't1', item: {json.dumps(ITEM)}, action: 'send'}}, '*'); }});")


def run() -> Finding | None:
    reqs: list = []
    pages: list[dict] = []

    def extra(req):
        reqs.append(req)
        path = req.path.split("?", 1)[0]
        if path.endswith("/do") and req.method == "POST":
            return 200, {"Content-Type": "application/json"}, json.dumps(
                {"title": "Sent", "plain": "done"}).encode()
        return None

    resp = source_responder(apps=[app_entry(sessions=[KIND])], app_html=_HTML, app_js=_JS,
                            app_headers={"Content-Security-Policy": SANDBOX_CSP}, extra=extra)
    with app_source(responder=resp) as js, console_rig(
            repos=("alpha",), extra_args=("--app-source", js.url, "--app-source-token-file", str(js.token_file))) as rig:
        with browser(rig.base) as (page, _w):
            def on_response(r):
                if r.url.startswith(rig.base):
                    try:
                        body = r.body()
                    except Exception:  # noqa: BLE001 - a redirect or an aborted body has none
                        body = b""
                    pages.append({"url": r.url, "headers": dict(r.headers), "body": body,
                                  "req_headers": dict(r.request.headers), "req_body": r.request.post_data or ""})
            page.on("response", on_response)
            app = open_app(page, rig.base)
            if app is None or not frame_ran(app):
                return collapsed("the app did not load and run in app.html's frame, so no tap was made",
                                 f"frames={[f.url for f in page.frames]}", SITE)
            time.sleep(0.5)
            app.locator("#go").click(timeout=3000)
            time.sleep(2.0)
            answered = app.evaluate("window.__in")
    dos = [r for r in reqs if r.method == "POST" and r.path.split("?")[0].endswith("/do")]
    if not dos:
        return collapsed("the tap never reached the source, so the token's path was not exercised",
                         f"app messages={json.dumps(answered)[:300]}", SITE)
    if not any(r.headers.get("Authorization") == f"Bearer {js.token}" for r in dos):
        return collapsed("control: the console's own request to the source did not carry the token",
                         f"headers={[dict(r.headers) for r in dos]}", SITE)
    tok = js.token.encode()
    for p in pages:
        blob = json.dumps({"h": p["headers"], "rh": p["req_headers"], "rb": p["req_body"]}).encode() + p["body"]
        if tok in blob:
            return Finding(FailureClass.BOUNDARY_LEAK, "the source token crossed to the page",
                           witness=f"{p['url']} carries it", site=SITE)
        if any(k.lower() == "authorization" for k in p["req_headers"]):
            return Finding(FailureClass.BOUNDARY_LEAK, "the page sent an Authorization header to the console",
                           witness=f"{p['url']}", site=SITE)
    return None


CASE = Case(
    name="browser-app-page-never-holds-the-source-token",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT),
    classes=(FailureClass.BOUNDARY_LEAK, FailureClass.COLLAPSED_SENTINEL),
    summary="through an app's tap on an item card, no request of the page or reply to it carries the token the "
            "console sends the app source, while the console's own request to the source does",
    run=run,
)
