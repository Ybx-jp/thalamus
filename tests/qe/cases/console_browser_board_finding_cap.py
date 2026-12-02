"""A card in a dispatch state is asked for by the board page, so the finding widget's cap cannot hide it.

Contract (the finding widget): the binding's `limit` (1..50, default 3) caps the cards not named in
`dispatched`; `dispatched` is an array of finding ids sent on evaluation, and every actionable id in
it is served on top of the limit. The source cannot know which findings the operator has sent, so the
console must name them: it reads the active dispatch records and sends their ids as `dispatched` with
every evaluation of a finding widget.

The case sends one finding from a real console (a dispatch record exists), opens the board with a
finding widget, and reads what the page asked the source to evaluate. Control: the page does evaluate
the widget (a request is seen), so an absent `dispatched` is the page's omission and not a page that
never asked. A page that sends no `dispatched` hides a needs-you card whenever the cap is full of
newer findings.
"""

from __future__ import annotations

import json
import time

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._board_rig import Finding_, Source, absent, board_rig, surface_served
from ._console_browser import browser, collapsed

SITE = "packages/thalamus-console/src/thalamus_console/static/board.js finding widget evaluation"
FID = "0123456789ab"


def run() -> Finding | None:
    asked: list[dict] = []
    orig = Source.respond

    def respond(self, req):
        path = req.path.split("?", 1)[0]
        js = {"Content-Type": "application/json"}
        if path.endswith("/board") and req.method == "GET":
            return 200, js, json.dumps({"version": "v1", "widgets": [
                {"id": "w-find", "kind": "finding", "title": "Findings", "binding": {}, "show_when": "always",
                 "x": 0, "y": 0, "w": 1, "h": 3}]}).encode()
        if path.endswith("/board/eval") and req.method == "POST":
            try:
                asked.append(json.loads(req.body or b"{}"))
            except ValueError:
                asked.append({})
            return 200, js, json.dumps({"cards": [], "more": None, "widget": "finding-v1"}).encode()
        return orig(self, req)

    Source.respond = respond
    try:
        with board_rig([Finding_(FID, 901)]) as b:
            if not surface_served(b):
                return absent(SITE, "the console serves no /api/board/dispatch")
            status = b.send(FID).status
            if status != 200 or not b.record(FID):
                return collapsed("no dispatch record was made, so there is no card in a dispatch state",
                                 f"send answered {status}", SITE)
            with browser(b.rig.base) as (page, _w):
                page.goto(b.rig.base + "/board.html")
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline and not asked:
                    time.sleep(0.2)
                time.sleep(1.0)
    finally:
        Source.respond = orig
    finds = [a for a in asked if (a.get("widget") or {}).get("kind") == "finding"]
    if not finds:
        return collapsed("the board page never evaluated its finding widget", f"asked={asked}", SITE)
    named = [(a["widget"].get("binding") or {}).get("dispatched") for a in finds]
    if not any(isinstance(n, list) and FID in n for n in named):
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "the board page did not name a finding with a dispatch record in the finding widget's "
                       "`dispatched` list, so the cap can hide its card",
                       witness=f"dispatch record for {FID} exists; finding-widget evaluations carried "
                               f"dispatched={named}", site=SITE)
    return None


CASE = Case(
    name="browser-board-finding-widget-names-its-dispatched-findings",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL, FailureClass.UNENFORCED_SIGNAL),
    summary="the board page sends the ids of the findings it has dispatched with the finding widget, so the "
            "widget's cap never hides a card in a dispatch state",
    run=run,
)
