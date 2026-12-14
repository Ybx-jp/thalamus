"""A dead or absent app source never reads as a working app, and says nothing false.

`app_source.py`: 404 for no source configured, 502 for a source that does not answer; the
config's own contract is "Empty — the default — means no apps; nothing is invented".
`app.html#<app>` checks the source lists that app before it frames anything
(`apppage.js bootAppPage`). The failure is quiet: a page that frames an app the source never
listed, paints nothing at all, or paints the app's own screen over an unreachable source reads
as a working screen on dead data.

The source's contract version counts too (docs/console-apps.md, "Connecting a source"): the console
asks `GET version` whenever it lists the apps and refuses a source whose major is not 2, saying so on
the app page. A source that lists the app and serves its page but speaks another major is not a
working app either.

The case starts four real consoles and reads `app.html#qe-app`:

- **A**: a source that lists `qe-app` and serves its page. The control: the app's frame is
  there and the page's own notice is not, so "no frame" in B and C is the source, not the
  page.
- **B**: a source on a closed port. No frame, and the page says in words that the app is not
  listed or the source could not be reached, with a way back to the console.
- **C**: no source configured. The same.
- **D**: a source that lists `qe-app` and serves its page, and answers `GET version` with
  contract 1.4. The same as B: no frame, the page says the source could not be used and
  names the contract, with a way back.

A screen that paints nothing in B or C (empty `#main`) is a collapsed sentinel: it cannot be
told from a page still loading.

The page's one sentence names both causes ("lists no app named X, or could not be reached")
and the case holds it to that: a dead source, no source and a source that lists nothing read
alike on this page, so the case asserts that none of them frames an app, not that they differ.

**Driven red** by mutating a copy of `apppage.js` so `bootAppPage` frames the app whatever
`ensureAppList` returned: B and C then show a frame.
"""

from __future__ import annotations

import re
import tempfile
import time
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_browser import SANDBOX_CSP, browser, collapsed, finding, source_responder
from ._console_rig import console_rig, dead_port, app_source

SITE = "packages/thalamus-console/src/thalamus_console/static/apppage.js bootAppPage"
_NOTICE = re.compile(r"lists no app|could not be reached|names no app", re.I)
_D_WORDS = re.compile(r"contract", re.I)


def _read(base: str, page) -> tuple[str, int, bool]:
    page.goto(base + "/app.html#qe-app")
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if page.locator("#main iframe").count() or _NOTICE.search(page.inner_text("#main")):
            break
        time.sleep(0.15)
    time.sleep(0.4)
    return (page.inner_text("#main").strip(), page.locator("#main iframe").count(),
            page.locator("#main a[href]").count() > 0)


def run() -> Finding | None:
    seen: dict[str, tuple[str, int, bool]] = {}
    with tempfile.TemporaryDirectory(prefix="qe-dead-source-") as td:
        tokfile = Path(td) / "token"
        tokfile.write_text("qe-token\n")

        def read(label: str, extra: tuple[str, ...]) -> None:
            with console_rig(extra_args=extra) as rig:
                with browser(rig.base) as (page, _w):
                    seen[label] = _read(rig.base, page)

        resp = source_responder(app_html="<!doctype html><p>qe app</p>",
                                app_headers={"Content-Security-Policy": SANDBOX_CSP})
        with app_source(responder=resp) as src:
            read("A live source", ("--app-source", src.url, "--app-source-token-file", str(src.token_file)))
        read("B dead source", ("--app-source", f"http://127.0.0.1:{dead_port()}",
                               "--app-source-token-file", str(tokfile)))
        read("C no source", ())
        with app_source(responder=resp) as old:
            old.version = "1.4"
            read("D wrong contract", ("--app-source", old.url, "--app-source-token-file", str(old.token_file)))
            asked_apps = [r for r in old.requests if r.path.startswith("/v2/console/apps")]

    a, b, c, d = seen["A live source"], seen["B dead source"], seen["C no source"], seen["D wrong contract"]
    if a[1] != 1 or _NOTICE.search(a[0]):
        return collapsed("the control did not frame the app it lists, so a missing frame in B or C "
                         "says nothing about the source", f"A text={a[0]!r} frames={a[1]}", SITE)
    bad = []
    if asked_apps:
        bad.append(f"D asked the source of contract 1.4 for its apps anyway: {[r.path for r in asked_apps]}")
    if d[1] == 0 and d[0] and not _D_WORDS.search(d[0]):
        bad.append(f"D does not say the source's contract is not the console's: {d[0]!r}")
    for label, (text, frames, back) in (("B dead source", b), ("C no source", c), ("D wrong contract", d)):
        if frames:
            bad.append(f"{label} framed the app: {frames} iframe(s)")
        elif not text:
            return collapsed(f"app.html painted nothing for '{label}', so it cannot be told from a "
                             "page still loading", f"texts={seen}", SITE)
        elif not _NOTICE.search(text):
            bad.append(f"{label} does not say the app is unlisted or unreachable: {text!r}")
        elif not back:
            bad.append(f"{label} gives no way back to the console: {text!r}")
    if bad:
        return finding(FailureClass.COLLAPSED_SENTINEL,
                       "app.html renders a dead or absent app source as an app, as nothing, or without a way back",
                       "; ".join(bad), site=SITE)
    return None


CASE = Case(
    name="browser-app-page-dead-source-is-not-a-working-app",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT, Substrate.CONSOLE_UNBUILT_APP_SOURCE_API),
    classes=(FailureClass.COLLAPSED_SENTINEL,),
    summary="app.html against a dead port or with no source frames nothing and says the app is not "
            "listed or not reachable, with a way back; against a source listing the app it frames it",
    run=run,
)
