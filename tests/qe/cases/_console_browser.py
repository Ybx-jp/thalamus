"""A real Chromium on a real console — the shared instrument of the browser arm.

Not a case. `console_browser_*` cases drive the console's own pages through Playwright
(sync API, headless Chromium) against the rig in `_console_rig`, and every one of them
needs the same four things this module keeps in one place:

- a 430x932 page, the viewport the design board is drawn at;
- a record of everything the page did that it should not have: `pageerror`s, console
  errors, failed same-origin requests and **every request to an origin other than the
  console's** (the console is a private-network tool; a foreign request is a leak
  whether or not the server meant it);
- a way to wait on the DOM that returns what it saw rather than raising, so a case can
  state a denominator ("0 rows rendered") instead of dying on a timeout;
- `finding()` to build a `Finding` whose `site` defaults to the console's static tree.

**Locating things.** Shipped surfaces are located by the ids and classes the existing
DOM walker (`.github/workflows/contrast-dom-driver.mjs`) already depends on (`.srow`,
`#msg`, `#send`, `#spawn-btn`). A source-served app is located by its frame's URL.
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from ..model import FailureClass, Finding

VIEWPORT = {"width": 430, "height": 932}
SITE = "packages/thalamus-console/src/thalamus_console/static/"


@dataclass
class Watch:
    """What a page did, collected while a case drives it."""

    origin: str
    page_errors: list[str] = field(default_factory=list)
    console_errors: list[str] = field(default_factory=list)
    foreign: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    requests: list[str] = field(default_factory=list)

    def clean(self) -> bool:
        return not (self.page_errors or self.console_errors or self.foreign)

    def describe(self) -> str:
        bits = []
        if self.page_errors:
            bits.append("pageerror: " + " | ".join(self.page_errors[:3]))
        if self.console_errors:
            bits.append("console.error: " + " | ".join(self.console_errors[:3]))
        if self.foreign:
            bits.append("foreign request: " + " | ".join(self.foreign[:3]))
        return "; ".join(bits)


def _origin(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}"


@contextlib.contextmanager
def browser(base: str, *, init_script: str | None = None,
            extra_origins: tuple[str, ...] = (), viewport: dict | None = None
            ) -> Iterator[tuple[object, Watch]]:
    """Yield `(page, watch)` for a fresh Chromium context. Closed on exit.

    `extra_origins` are origins a case itself serves (a stub source the page may reach
    through the console's proxy never needs listing — the browser only ever talks to the
    console; this is for a page that is *meant* to be handed another origin).
    """
    from playwright.sync_api import sync_playwright  # noqa: PLC0415

    watch = Watch(origin=_origin(base))
    allowed = {watch.origin, *extra_origins}
    with sync_playwright() as p:
        b = p.chromium.launch()
        try:
            ctx = b.new_context(viewport=viewport or VIEWPORT, service_workers="block")
            if init_script:
                ctx.add_init_script(init_script)
            page = ctx.new_page()
            page.on("pageerror", lambda e: watch.page_errors.append(str(e)[:300]))
            page.on("console", lambda m: m.type == "error"
                    and watch.console_errors.append(m.text[:300]))

            def on_request(r) -> None:
                u = r.url
                if u.startswith(("data:", "blob:", "about:")):
                    return
                watch.requests.append(u)
                if _origin(u) not in allowed:
                    watch.foreign.append(u)

            page.on("request", on_request)
            page.on("requestfailed", lambda r: watch.failed.append(
                f"{r.url} {r.failure}"))
            yield page, watch
        finally:
            b.close()


def wait_count(page, selector: str, at_least: int, timeout: float = 10.0) -> int:
    """Poll until `selector` matches at least `at_least` nodes; return the count seen."""
    deadline = time.monotonic() + timeout
    n = 0
    while time.monotonic() < deadline:
        n = page.locator(selector).count()
        if n >= at_least:
            return n
        time.sleep(0.1)
    return n


def wait_text(page, needle: str, timeout: float = 8.0) -> bool:
    """Is `needle` in the page's visible text within the timeout?"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if needle in page.inner_text("body"):
            return True
        time.sleep(0.1)
    return False


def finding(cls: FailureClass, summary: str, witness: str, site: str = SITE) -> Finding:
    return Finding(failure_class=cls, summary=summary, witness=witness, site=site)


def collapsed(summary: str, witness: str, site: str = "tests/qe/cases/_console_browser.py"
              ) -> Finding:
    """The case could not conclude. Never a pass, and named as the instrument's fault."""
    return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL, summary=summary,
                   witness=witness, site=site)


def add_windows(rig, names: tuple[str, ...]) -> None:
    """Extra tmux windows on the rig's private server, each a live `cat` that says hello.

    `-c` pins the cwd to the rig's root: a window created without it starts in the
    caller's directory, which is the operator's checkout.
    """
    for n in names:
        r = rig.tmux("new-window", "-d", "-t", rig.session + ":", "-n", n, "-c", str(rig.root),
                     f"sh -c 'echo HELLO-{n}; exec cat'")
        if r.returncode != 0:
            raise RuntimeError(f"could not add window {n}: {r.stderr}")


# ---------------------------------------------------------------------------
# A stub jobs source that serves apps.
#
# The console shows one app full page (`app.html#<app>`): it asks the source for the app
# list (`GET apps`), puts `apps/<app>/files/index.html` in a sandboxed frame and relays the
# frame's messages. A case chooses what the source says: an app list (ids, titles, grants),
# the page and script an app serves, and the headers they come with.
# ---------------------------------------------------------------------------

PREFIX = "/v1/console/"
APP = "qe-app"


def payload(n: int) -> str:
    """The n-th hostile string. Each names `QX<n>` so a witness says which field ran."""
    tag = f"QX{n}"
    push = f"window.__qe_xss.push('{tag}')"
    return (
        f"<img src=x onerror=\"{push}\">{tag}",
        f"<script>{push}</script>{tag}",
        f"\"><svg onload=\"{push}\">{tag}",
        f"javascript:{push};{tag}",
        f"<a href=\"javascript:{push}\">{tag}</a>",
        f"<iframe srcdoc=\"<script>parent.{push}</script>\"></iframe>{tag}",
        f"</div><style>body{{display:none}}</style>{tag}",
    )[n % 7]


SANDBOX_CSP = ("sandbox allow-scripts; default-src 'none'; script-src 'self' "
               "'wasm-unsafe-eval' blob:; worker-src blob:; connect-src 'self'; "
               "style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'")


def app_entry(app: str = APP, *, title: str = "qe", sessions: list[str] | None = None,
              **extra) -> dict:
    """One row of the source's app list; `sessions` is the grant's list of item kinds."""
    grant: dict = {"read": [], "write": []}
    if sessions:
        grant["sessions"] = sessions
    return {"id": app, "title": title, "grant": grant, **extra}


def source_responder(*, apps: list[dict] | None = None, app_html: str = "",
                     app_headers: dict | None = None, app_js: str = "", extra=None):
    """A `JobsSource` responder for the three things the console forwards.

    `GET apps` answers the list (one plain app, `APP`, unless `apps` says otherwise); an
    app's files are `apps/<app>/files/<path>`: `*.js` answers `app_js`, anything else
    `app_html`, both with `app_headers` (an app's script must be a file, not inline, under
    the documented `script-src 'self'` policy). `extra(req)` is asked first and answers
    anything else (an app's API, an item route) or returns None.
    """
    import json as _json
    from urllib.parse import urlsplit as _split

    def respond(req):
        if extra is not None:
            got = extra(req)
            if got is not None:
                return got
        path = _split(req.path).path
        rest = path[len(PREFIX):] if path.startswith(PREFIX) else path
        jh = {"Content-Type": "application/json"}
        if rest == "apps" and req.method == "GET":
            return 200, jh, _json.dumps({"apps": apps if apps is not None
                                         else [app_entry()]}).encode()
        if rest.startswith("apps/") and "/files/" in rest and rest.endswith(".js"):
            return 200, {"Content-Type": "application/javascript", **(app_headers or {})}, \
                app_js.encode()
        if rest.startswith("apps/") and "/files/" in rest:
            return 200, {"Content-Type": "text/html; charset=utf-8", **(app_headers or {})}, \
                app_html.encode()
        return 404, jh, _json.dumps({"error": "no such thing: " + rest}).encode()

    return respond


def open_app(page, base: str, app: str = APP, *, timeout: float = 10.0):
    """Open `app.html#<app>` and return the app's frame, or None when none loaded."""
    page.goto(base + "/app.html#" + app)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        f = next((f for f in page.frames if f"/apps/{app}/files/" in f.url), None)
        if f is not None:
            with contextlib.suppress(Exception):
                f.wait_for_load_state("load", timeout=5000)
            return f
        page.wait_for_timeout(200)  # not time.sleep: the sync API sees new frames only while it runs
    return None


def frame_ran(frame, timeout: float = 5.0) -> bool:
    """Has the app's script set `window.__ran` (polled: the frame's script runs after it loads)?"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if frame.evaluate("window.__ran === true"):
                return True
        except Exception:  # noqa: BLE001 - the frame is between documents
            pass
        time.sleep(0.2)
    return False


# Installed before any page script. Records what a string must never cause: running a
# payload (`__qe_xss`), and inserting an inline script, an image, a stray frame, an
# embed, or any element carrying an `on*` attribute or a `javascript:` URL
# (`__qe_ins`). An element a later repaint removes is still recorded.
XSS_WATCH = r"""
window.__qe_xss = [];
window.__qe_ins = [];
(function () {
  function sus(el) {
    if (!el || el.nodeType !== 1) return null;
    var t = el.tagName;
    if (t === 'SCRIPT' && !el.getAttribute('src')) return 'inline <script>';
    if (t === 'IMG' || t === 'OBJECT' || t === 'EMBED') return '<' + t.toLowerCase() + '>';
    if (t === 'IFRAME' && !(el.classList && el.classList.contains('b-app-frame')))
      return '<iframe>';
    for (var i = 0; i < el.attributes.length; i++) {
      var n = el.attributes[i].name.toLowerCase(), v = el.attributes[i].value;
      if (n.indexOf('on') === 0) return 'attribute ' + n;
      if ((n === 'href' || n === 'src') && /^\s*javascript:/i.test(v)) return n + '=javascript:';
    }
    return null;
  }
  function visit(el) {
    var why = sus(el);
    if (why) window.__qe_ins.push(why + ' in ' + el.outerHTML.slice(0, 120));
    if (el.children) for (var k = 0; k < el.children.length; k++) visit(el.children[k]);
  }
  new MutationObserver(function (muts) {
    muts.forEach(function (m) {
      m.addedNodes.forEach(visit);
      if (m.type === 'attributes') {
        var why = sus(m.target);
        if (why) window.__qe_ins.push(why + ' in ' + m.target.outerHTML.slice(0, 120));
      }
    });
  }).observe(document, {childList: true, subtree: true, attributes: true});
})();
"""


def xss_state(page) -> tuple[list, list]:
    """(payloads that executed, markup the observer saw inserted)."""
    return (page.evaluate("window.__qe_xss || []"), page.evaluate("window.__qe_ins || []"))
