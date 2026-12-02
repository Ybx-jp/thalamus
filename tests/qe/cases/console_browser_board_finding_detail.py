"""A finding card shows its one-sentence `plain`; the rest of the text (`detail`) opens in place.

Contract (the finding widget, second round): the source's card carries `plain`, one whole
sentence, and `detail`, the remaining whole sentences or null. The board shows `plain` and, when
`detail` is non-null, a "Read more" text button at least 44 px tall. Tapping it shows `detail`
in place and the button reads "Show less"; tapping that hides `detail` again. A card in a dispatch
state shows no `detail` and no such button.

The case serves the finding widget two cards with a `detail` and one without, sends one of the two
(so it is in a dispatch state), and measures the rendered DOM. Controls: the plain sentence of
every card is visible, so a missing detail is not a card that failed to render; the card without
`detail` shows no button, so a button on every card is not read as the feature.
"""

from __future__ import annotations

import json
import time

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._board_rig import Finding_, Source, absent, board_rig, surface_served
from ._console_browser import browser, collapsed

SITE = "packages/thalamus-console/src/thalamus_console/static/board.js paintFound"
SENT, OPEN, SHORT = "0123456789ab", "ba9876543210", "abcdef012345"
PLAIN = {SENT: "The sent card keeps its first sentence here.", OPEN: "The open card keeps its first sentence here.",
         SHORT: "The short card has only one sentence."}
DETAIL = {SENT: "Sent detail marker alpha follows. It is a second sentence.",
          OPEN: "Open detail marker bravo follows. It is a second sentence.", SHORT: None}


def card(fid: str) -> dict:
    return {"item": {"kind": "qe-finding", "id": fid}, "kind_label": "bug", "repo": "qe-rig/board-fixture",
            "title": f"Title of {fid}", "plain": PLAIN[fid], "detail": DETAIL[fid], "repro": "qe has a known-red test",
            "sendable": True, "owner": {"scope": "architect", "reason": "architect owns the fixture"}, "pr": None}


def run() -> Finding | None:
    orig = Source.respond

    def respond(self, req):
        path = req.path.split("?", 1)[0]
        js = {"Content-Type": "application/json"}
        if path.endswith("/board") and req.method == "GET":
            return 200, js, json.dumps({"version": "v1", "widgets": [
                {"id": "w-find", "kind": "finding", "title": "Findings", "binding": {}, "show_when": "always",
                 "x": 0, "y": 0, "w": 1, "h": 3}]}).encode()
        if path.endswith("/board/eval") and req.method == "POST":
            return 200, js, json.dumps({"cards": [card(OPEN), card(SHORT), card(SENT)], "more": None,
                                        "widget": "finding-v1"}).encode()
        return orig(self, req)

    Source.respond = respond
    problems: list[str] = []
    try:
        with board_rig([Finding_(SENT, 901)]) as b:
            if not surface_served(b):
                return absent(SITE, "the console serves no /api/board/dispatch")
            if b.send(SENT).status != 200 or not b.record(SENT):
                return collapsed("no dispatch record was made, so no card is in a dispatch state", "send failed", SITE)
            with browser(b.rig.base) as (page, _w):
                page.goto(b.rig.base + "/board.html")
                by = lambda fid: page.locator("[data-state]", has_text=f"Title of {fid}")  # noqa: E731
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline and not (by(OPEN).count() and by(SHORT).count() and by(SENT).count()):
                    time.sleep(0.2)
                time.sleep(1.0)
                if not (by(OPEN).count() and by(SHORT).count()):
                    return collapsed("the finding cards did not render", page.inner_text("body")[:300], SITE)
                op, short, sent = by(OPEN).first, by(SHORT).first, by(SENT).first
                for fid, el in ((OPEN, op), (SHORT, short)):
                    if PLAIN[fid] not in el.inner_text():
                        return collapsed("a card does not show its plain sentence", el.inner_text()[:200], SITE)

                def more(el):
                    return el.get_by_role("button", name="Read more")

                def less(el):
                    return el.get_by_role("button", name="Show less")

                marker = "detail marker bravo"
                if marker in op.inner_text():
                    problems.append("the open card shows its detail before Read more is tapped")
                if not more(op).count():
                    problems.append("the card with a detail has no 'Read more' button")
                else:
                    box = more(op).first.bounding_box() or {}
                    if (box.get("height") or 0) < 44 or (box.get("width") or 0) < 44:
                        problems.append(f"'Read more' target is {box.get('width')}x{box.get('height')} px, under 44")
                    more(op).first.click(timeout=3000)
                    time.sleep(0.4)
                    if marker not in op.inner_text():
                        problems.append("tapping 'Read more' did not show the detail in place")
                    if PLAIN[OPEN] not in op.inner_text():
                        problems.append("the plain sentence disappeared when the detail opened")
                    if not less(op).count():
                        problems.append("after opening, the button does not read 'Show less'")
                    else:
                        less(op).first.click(timeout=3000)
                        time.sleep(0.4)
                        if marker in op.inner_text():
                            problems.append("tapping 'Show less' left the detail showing")
                        if not more(op).count():
                            problems.append("after collapsing, the button does not read 'Read more' again")
                if more(short).count() or "Show less" in short.inner_text():
                    problems.append("a card with no detail has a Read more button")
                if sent.count() and ("detail marker alpha" in sent.inner_text() or more(sent).count()):
                    problems.append("a card in a dispatch state shows its detail or a Read more button")
    finally:
        Source.respond = orig
    if problems:
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "a finding card does not disclose its detail the way the contract says",
                       witness="; ".join(problems), site=SITE)
    return None


CASE = Case(
    name="browser-board-finding-card-reads-more-in-place",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL, FailureClass.UNENFORCED_SIGNAL),
    summary="a card with a detail shows only its plain sentence until 'Read more' (a 44 px target) is tapped, "
            "'Show less' collapses it, and a dispatch-state card shows no detail",
    run=run,
)
