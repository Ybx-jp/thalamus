"""An `items` widget on the board page: every row the source serves is drawn, in its order, with
its words as text, its `detail` behind "Read more", and the jobs token nowhere on the page.

Contract: docs/console-jobs-source.md §"Item cards". The source composes the cards and ranks them;
"every row the source ranks is served whatever the limit", so the page neither cuts the rows it is
given to the `limit` it sent nor names items of its own (the console keeps no list of what has been
sent; `dispatched` is not a field of the binding). Three cases share one driver:

- `browser-board-items-widget-draws-every-row-in-rank-order`: six rows under a `limit` of 3, the
  needs-you row last in the source's order with the lowest rank, one row unranked. All six are
  drawn; the ranked rows precede the unranked one and a lower rank precedes a higher; the
  evaluation carries `limit` as an integer and no `dispatched`. Markup in a card's words is text,
  and a `tone` outside the four is not written to the DOM.
- `browser-board-items-card-reads-more-in-place`: a card with `detail` shows `plain` only until a
  "Read more" button at least 44 px tall is tapped, then the detail and a "Show less" that
  collapses it; a card without detail has no button; a card with a `heading` draws no detail and
  no button.
- `browser-board-page-never-holds-the-jobs-token`: through a tap on a card, the page's requests
  and the console's replies to it (headers and bodies) carry nothing equal to the token the
  console sends the source, and no request of the page carries an `Authorization` header.
  Control: the console's own request to the source for that tap carries the token, so the token
  is in play, and the tap reached the source.

Controls: the evaluation is seen (a page that never asked reads nothing), the cards rendered at
all, and the tap went through.
"""

from __future__ import annotations

import json
import time

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_browser import browser, collapsed
from ._console_rig import console_rig, jobs_source

SITE = "packages/thalamus-console/src/thalamus_console/static/board.js itemsBody / paintItem"
KIND = "qe-item"
IDS = [f"it-{i}" for i in range(6)]
PLAIN = {i: f"Plain sentence of {i}." for i in IDS}
DETAIL = {IDS[0]: "Detail marker alpha follows.", IDS[1]: "Detail marker bravo follows."}
XSS = '<img src=x onerror="window.__pwned=1">'


def _card(ident: str, **kw) -> dict:
    c = {"title": f"Title of {ident}", "plain": PLAIN[ident], "tone": "ok",
         "actions": [{"id": "send", "label": f"Send {ident}", "side_effect": True, "show": None}]}
    c.update(kw)
    return c


def _rows() -> list[dict]:
    # source order: unranked, 4, 2, 3(xss, bad tone), 1, 0 (the needs-you row, last, lowest rank)
    spec = [(IDS[0], {"detail": DETAIL[IDS[0]]}), (IDS[1], {"rank": 4, "detail": DETAIL[IDS[1]]}),
            (IDS[2], {"rank": 2}), (IDS[3], {"rank": 3, "title": XSS, "tone": "x\"><b>"}),
            (IDS[4], {"rank": 1, "heading": "Heading card", "detail": "Never shown detail.", "now": "now"}),
            (IDS[5], {"rank": 0, "tone": "warn"})]
    return [{"item": {"kind": KIND, "id": i}, "card": _card(i, **kw)} for i, kw in spec]


def _drive(extra: dict | None = None, *, tap: bool = False):
    asked: list[dict] = []
    reqs: list = []
    pages: list[dict] = []

    def responder(req):
        path = req.path.split("?", 1)[0]
        js = {"Content-Type": "application/json"}
        reqs.append(req)
        if path.endswith("/board") and req.method == "GET":
            return 200, js, json.dumps({"version": "v1", "widgets": [
                {"id": "w-items", "kind": "items", "title": "Items", "binding": {"items": KIND, "limit": 3},
                 "show_when": "always", "x": 0, "y": 0, "w": 1, "h": 6}]}).encode()
        if path.endswith("/board/eval") and req.method == "POST":
            asked.append(json.loads(req.body or b"{}"))
            return 200, js, json.dumps({"rows": _rows(), "more": None, "widget": "items-v1"}).encode()
        if path.endswith("/do") and req.method == "POST":
            return 200, js, json.dumps(_card(IDS[2], heading="Sent", now="done")).encode()
        return 404, js, b'{"error":"not found"}'

    with jobs_source(responder=responder) as js, console_rig(
            repos=("alpha",), extra_args=("--jobs-source", js.url, "--jobs-token-file", str(js.token_file))) as rig:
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
            page.goto(rig.base + "/board.html")
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and page.locator("article.fc").count() < 6:
                time.sleep(0.2)
            time.sleep(0.5)
            snap = {"cards": page.locator("article.fc").count(), "page": page}
            if extra is not None:
                extra["fn"](page, snap, rig)
            if tap:
                btn = page.locator("article.fc", has_text=f"Title of {IDS[2]}").get_by_role("button", name=f"Send {IDS[2]}")
                if btn.count():
                    btn.first.click(timeout=3000)
                    time.sleep(1.5)
            snap.pop("page")
            return asked, reqs, pages, snap, js


def run_rows() -> Finding | None:
    out: dict = {}

    def probe(page, snap, rig):
        els = page.locator("article.fc")
        out["order"] = [el.get_attribute("data-item") for el in els.all()]
        out["tones"] = [el.get_attribute("data-tone") for el in els.all()]
        out["titles"] = [el.locator(".fc-title").inner_text() for el in els.all()]
        out["pwned"] = page.evaluate("window.__pwned === 1")
        out["imgs"] = page.locator("article.fc img").count()

    asked, _r, _p, snap, _js = _drive({"fn": probe})
    ev = [a for a in asked if (a.get("widget") or {}).get("kind") == "items"]
    if not ev:
        return collapsed("the board page never evaluated its items widget", f"asked={asked}", SITE)
    if snap["cards"] < 6:
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "the page drew fewer cards than the source served rows (the source ranks every row it "
                       "serves whatever the limit)", witness=f"rows=6 drawn={snap['cards']} order={out.get('order')}",
                       site=SITE)
    bad = [b for b in (a["widget"].get("binding") or {} for a in ev)
           if not isinstance(b.get("limit"), int) or "dispatched" in b]
    if bad:
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "the widget's evaluation does not carry `limit` as an integer alone", witness=f"bindings={bad}",
                       site=SITE)
    want = [f"{KIND}/{i}" for i in (IDS[5], IDS[4], IDS[2], IDS[3], IDS[1], IDS[0])]
    if out["order"] != want:
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "the cards are not in rank order with the unranked one last",
                       witness=f"want {want}; drawn {out['order']}", site=SITE)
    if out["pwned"] or out["imgs"] or XSS not in out["titles"]:
        return Finding(FailureClass.BOUNDARY_LEAK, "markup in a card's title was not drawn as text",
                       witness=f"pwned={out['pwned']} imgs={out['imgs']} titles={out['titles']}", site=SITE)
    if any(t not in (None, "ok", "warn", "muted", "busy") for t in out["tones"]):
        return Finding(FailureClass.BOUNDARY_LEAK, "a `tone` outside the four reached the DOM",
                       witness=f"tones={out['tones']}", site=SITE)
    return None


def run_fold() -> Finding | None:
    problems: list[str] = []
    out: dict = {}

    def probe(page, snap, rig):
        by = lambda i: page.locator("article.fc", has_text=f"Title of {i}")  # noqa: E731
        el, bravo, plain, head = by(IDS[0]).first, by(IDS[1]).first, by(IDS[2]).first, by(IDS[4]).first
        marker = "Detail marker alpha"
        more = lambda e: e.get_by_role("button", name="Read more")  # noqa: E731
        less = lambda e: e.get_by_role("button", name="Show less")  # noqa: E731
        if PLAIN[IDS[0]] not in el.inner_text():
            out["collapsed"] = "a card does not show its plain sentence"
            return
        if marker in el.inner_text():
            problems.append("the detail shows before Read more is tapped")
        if not more(el).count():
            problems.append("a card with a detail has no 'Read more'")
        else:
            box = more(el).first.bounding_box() or {}
            if (box.get("height") or 0) < 44 or (box.get("width") or 0) < 44:
                problems.append(f"'Read more' target is {box.get('width')}x{box.get('height')} px, under 44")
            more(el).first.click(timeout=3000)
            time.sleep(0.3)
            if marker not in el.inner_text():
                problems.append("tapping 'Read more' did not show the detail")
            if PLAIN[IDS[0]] not in el.inner_text():
                problems.append("the plain sentence went when the detail opened")
            if "Detail marker bravo" in bravo.inner_text():
                problems.append("opening one card's detail opened another's")
            if not less(el).count():
                problems.append("after opening, the button does not read 'Show less'")
            else:
                less(el).first.click(timeout=3000)
                time.sleep(0.3)
                if marker in el.inner_text() or not more(el).count():
                    problems.append("'Show less' did not collapse the detail")
        if more(plain).count():
            problems.append("a card with no detail has a Read more button")
        if more(head).count() or "Never shown detail" in head.inner_text():
            problems.append("a card with a `heading` draws its detail or a Read more button")

    _a, _r, _p, snap, _js = _drive({"fn": probe})
    if out.get("collapsed") or snap["cards"] < 6:
        return collapsed("the cards did not render", f"{out} cards={snap['cards']}", SITE)
    if problems:
        return Finding(FailureClass.INVARIANT_FALSIFIED, "a card does not disclose its detail the way the contract says",
                       witness="; ".join(problems), site=SITE)
    return None


def run_token() -> Finding | None:
    asked, reqs, pages, snap, js = _drive(tap=True)
    if snap["cards"] < 6 or not asked:
        return collapsed("the cards did not render, so no tap was made", f"cards={snap['cards']}", SITE)
    dos = [r for r in reqs if r.method == "POST" and r.path.split("?")[0].endswith("/do")]
    if not dos:
        return collapsed("the tap never reached the source, so the token's path was not exercised", f"cards={snap['cards']}", SITE)
    if not any(r.headers.get("Authorization") == f"Bearer {js.token}" for r in dos):
        return collapsed("control: the console's own request to the source did not carry the token",
                         f"headers={[dict(r.headers) for r in dos]}", SITE)
    tok = js.token.encode()
    for p in pages:
        blob = json.dumps({"h": p["headers"], "rh": p["req_headers"], "rb": p["req_body"]}).encode() + p["body"]
        if tok in blob:
            return Finding(FailureClass.BOUNDARY_LEAK, "the jobs token crossed to the page",
                           witness=f"{p['url']} carries it", site=SITE)
        if any(k.lower() == "authorization" for k in p["req_headers"]):
            return Finding(FailureClass.BOUNDARY_LEAK, "the page sent an Authorization header to the console",
                           witness=f"{p['url']}", site=SITE)
    return None


_CLS = (FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL, FailureClass.BOUNDARY_LEAK,
        FailureClass.UNENFORCED_SIGNAL)
_SUB = (Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT)

CASES = (
    Case(name="browser-board-items-widget-draws-every-row-in-rank-order", tier=Tier.BROWSER, substrate=_SUB,
         classes=_CLS, run=run_rows,
         summary="an items widget draws every row the source serves beyond its limit, in rank order with the "
                 "unranked last, names no item of its own, and draws a card's words as text"),
    Case(name="browser-board-items-card-reads-more-in-place", tier=Tier.BROWSER, substrate=_SUB,
         classes=_CLS, run=run_fold,
         summary="a card with a detail shows only its plain sentence until 'Read more' (a 44 px target) is "
                 "tapped, 'Show less' collapses it, and a card with a heading draws no detail"),
    Case(name="browser-board-page-never-holds-the-jobs-token", tier=Tier.BROWSER, substrate=_SUB,
         classes=_CLS, run=run_token,
         summary="through a tap on a card, no request of the page or reply to it carries the token the console "
                 "sends the jobs source, while the console's own request to the source does"),
)
