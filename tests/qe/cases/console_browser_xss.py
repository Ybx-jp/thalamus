"""Strings the app source sends are text where the console itself prints them, never markup.

The console prints three kinds of source string: an app's `title` as a header link on the
roster (`app.js showNavApps`, at most three `nav` apps, cut to 24 characters), the same
title as the document title of `app.html`, and nothing of an app's own screen, which lives
in a sandboxed frame. An app's `id` reaches an `href` (`app.html#<id>`) and the page's own
notice, so a hostile id must be refused rather than escaped. The rule is the pages' own:
*"a title is printed as text"*; an id out of shape is skipped.

The case runs the real console with `--app-source` pointed at a stub whose app list is
hostile: seven shapes cycled (`<img onerror>`, `<script>`, an attribute break-out into
`<svg onload>`, a `javascript:` URL, an `<a href=javascript:>`, an `<iframe srcdoc>`, a
`<style>`) in the titles of three `nav` apps with ordinary ids, and the same shapes as the
ids of four more. Then, in Chromium:

1. the roster: nothing ran (`window.__qe_xss` is empty), a MutationObserver installed before
   any page script saw no inline `<script>`, `<img>`, `<object>`, `<embed>`, stray
   `<iframe>`, element with an `on*` attribute or `javascript:` URL, and a DOM scan of the
   header's app links agrees; no link exists for a hostile id; **the control**: the payload
   text is *visible* in a link (`<img src=x`, `<script>`), so a clean page is not a page that
   never drew the title;
2. `app.html#<app>` for an app with a hostile title: the same observer and scan over `#main`,
   and the document title carries the payload as a string;
3. `app.html#<hostile id>` for each hostile id: no frame, no element from the id, the notice
   is the page's own;
4. a source whose `GET version` answers each hostile shape as its contract: the console refuses it
   and the page says why in a notice that carries the string (`the app source speaks contract
   <string>`), which must be text too.

**Driven red** by mutating a copy of `app.js` so `showNavApps` sets `innerHTML` for a title:
the observer reports the inserted `<img>` / attribute, naming the payload.
"""

from __future__ import annotations

import time
from urllib.parse import quote

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_browser import (SANDBOX_CSP, XSS_WATCH, app_entry, browser, collapsed, finding,
                               payload, source_responder, xss_state)
from ._console_rig import console_rig, app_source

SITE = "packages/thalamus-console/src/thalamus_console/static/app.js showNavApps"

_DOM_SCAN = """(sel) => {
  const bad = [];
  document.querySelectorAll(sel + ' *').forEach((e) => {
    const t = e.tagName;
    if (['IMG', 'SCRIPT', 'OBJECT', 'EMBED', 'STYLE', 'LINK'].includes(t)) bad.push(e.outerHTML.slice(0, 140));
    else if (t === 'IFRAME' && !e.classList.contains('b-app-frame')) bad.push(e.outerHTML.slice(0, 140));
    else for (const a of e.attributes) {
      if (/^on/i.test(a.name) ||
          (/^(href|src|action|formaction|data|xlink:href)$/i.test(a.name)
           && /^\\s*javascript:/i.test(a.value))) { bad.push(e.outerHTML.slice(0, 140)); break; }
    }
  });
  return bad;
}"""


def _apps() -> list[dict]:
    titled = [app_entry(f"qe-t{i}", title=payload(i), nav=True) for i in range(3)]
    hostile_ids = [app_entry(payload(i + 3), title="hostile id", nav=True) for i in range(4)]
    return hostile_ids + titled


def _judge(page, label: str, selector: str) -> Finding | None:
    executed, inserted = xss_state(page)
    # The page's own inline scripts (index.html canonicalizes its address inline) are inserted
    # at parse time too; a payload's script names its `QX<n>` tag.
    inserted = [i for i in inserted if not (i.startswith("inline <script>") and "QX" not in i)]
    scan = page.evaluate(_DOM_SCAN, selector)
    if executed or inserted or scan:
        return finding(
            FailureClass.BOUNDARY_LEAK,
            f"a string from the app source was parsed as markup on the {label}",
            f"{label}: executed={executed[:4]}; inserted={[i[:140] for i in inserted[:3]]}; "
            f"DOM scan={scan[:3]}", SITE)
    return None


def run() -> Finding | None:
    resp = source_responder(apps=_apps(), app_html="<!doctype html><p>benign</p>",
                            app_headers={"Content-Security-Policy": SANDBOX_CSP})
    with app_source(responder=resp) as src:
        with console_rig(extra_args=("--app-source", src.url,
                                     "--app-source-token-file", str(src.token_file))) as rig:
            with browser(rig.base, init_script=XSS_WATCH) as (page, _w):
                page.goto(rig.base + "/")
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline and page.locator("#app-links a").count() < 3:
                    time.sleep(0.2)
                time.sleep(0.4)
                links = page.locator("#app-links a")
                text = " | ".join(links.all_inner_texts())
                if links.count() != 3 or "<img src=x" not in text or "<script>" not in text:
                    return collapsed("the roster did not show the hostile titles as visible text, so "
                                     "'nothing ran' says nothing about it",
                                     f"links={links.count()} text={text[:240]!r}", SITE)
                if (f := _judge(page, "roster header", "#app-links")):
                    return f
                hrefs = [h for h in (links.nth(i).get_attribute("href") for i in range(links.count()))]
                if any(not h.startswith("app.html#qe-t") for h in hrefs):
                    return finding(FailureClass.BOUNDARY_LEAK,
                                   "a roster link was made for an app id out of shape",
                                   f"hrefs={hrefs}", SITE)
                # a hostile title as the document title of the app's own page
                page.goto(rig.base + "/app.html#qe-t0")
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline and not page.locator("#main iframe").count():
                    time.sleep(0.2)
                if not page.locator("#main iframe").count():
                    return collapsed("app.html did not frame the app with the hostile title",
                                     f"main={page.inner_text('#main')[:200]!r}", SITE)
                if "<img src=x" not in page.title():
                    return collapsed("the document title does not carry the hostile title as text",
                                     f"title={page.title()!r}", SITE)
                if (f := _judge(page, "app page with a hostile title", "#main")):
                    return f
                # a hostile id in the address
                for i in range(3, 7):
                    page.goto(rig.base + "/app.html#" + quote(payload(i), safe=""))
                    time.sleep(0.6)
                    if page.locator("#main iframe").count() or "QX" in page.inner_text("#main").replace(
                            "no app", ""):
                        return finding(FailureClass.BOUNDARY_LEAK,
                                       "app.html framed or echoed an app id out of shape",
                                       f"id={payload(i)!r} main={page.inner_text('#main')[:200]!r}", SITE)
                    if (f := _judge(page, "app page with a hostile id", "#main")):
                        return f
            if not any(rq.path == "/v2/console/apps" for rq in src.requests):
                return collapsed("the source received no app-list request, so the console was not "
                                 "reading it", "src.requests lacks GET apps")
    return _version_strings()


def _version_strings() -> Finding | None:
    """The contract string a refused source sent is printed in the console's own notice."""
    resp = source_responder(apps=[app_entry("qe-t0", title="t")], app_html="<!doctype html><p>benign</p>",
                            app_headers={"Content-Security-Policy": SANDBOX_CSP})
    with app_source(responder=resp) as src:
        with console_rig(extra_args=("--app-source", src.url, "--app-source-token-file", str(src.token_file))) as rig:
            with browser(rig.base, init_script=XSS_WATCH) as (page, _w):
                for n in range(7):
                    src.version = payload(n)
                    page.goto(rig.base + "/app.html#qe-t0")
                    deadline = time.monotonic() + 8
                    while time.monotonic() < deadline and "speaks contract" not in page.inner_text("#main"):
                        time.sleep(0.2)
                    text = page.inner_text("#main")
                    if page.locator("#main iframe").count() or "speaks contract" not in text:
                        return collapsed("the page did not print the refused source's contract, so 'nothing ran' says "
                                         "nothing about it", f"payload {n}: main={text[:200]!r}", SITE)
                    if (f := _judge(page, f"notice for a source whose contract is hostile string {n}", "#main")):
                        return f
    return None


CASE = Case(
    name="browser-app-source-strings-render-as-text-not-markup",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT, Substrate.CONSOLE_UNBUILT_APP_SOURCE_API),
    classes=(FailureClass.BOUNDARY_LEAK, FailureClass.COLLAPSED_SENTINEL),
    summary="an app title the app source sends is shown as literal text on the roster header and "
            "app.html, and an app id out of shape makes no link and no frame; none runs, none is "
            "inserted as markup",
    run=run,
)
