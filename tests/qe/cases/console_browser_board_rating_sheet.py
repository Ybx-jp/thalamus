"""Tapping a row in the board's rating inbox opens the finding's sheet, with its rating controls.

The board page loads `surface.js` and `board.js` as classic scripts in one global scope.
`surface.js` declares `findingSheet(item, ratings, opts, onClose)`; a second top-level
`function findingSheet(label, body, foot)` in `board.js` replaces it, so the row's tap calls
the wrong function and the sheet reads "[object Object][object Object]" with no way to rate.

The case serves the board a single inbox widget with one finding and a rating set of three
verdicts, taps the row, and reads the sheet. Control: the row itself shows the finding's
headline before the tap, so a missing sheet is not a missing finding.
"""

from __future__ import annotations

import time

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_browser import board_world, browser, collapsed, source_responder
from ._console_rig import console_rig, jobs_source

SITE = "packages/thalamus-console/src/thalamus_console/static/board.js findingSheet"
HEADLINE = "A path that climbs out of the repository passes the reference check"
VERDICTS = [{"id": "useful", "words": "Useful", "ask": "What made it useful?", "reasons": []},
            {"id": "not_useful", "words": "Not useful", "ask": "What was wrong?", "reasons": []},
            {"id": "unsure", "words": "Not sure", "ask": "What is unclear?", "reasons": []}]
RATINGS = {"finding": {"verdicts": VERDICTS, "writing": {"words": "About the writing", "reasons": []},
                       "note": {"placeholder": "A note", "max": 1000}, "saved": "Saved"}}
ITEM = {"id": "f1", "kind": "finding", "meta": "qe dive · bug · still open", "headline": HEADLINE,
        "why": "A citation outside the tree is reported as fine.", "code": None,
        "source": {"text": "run r1", "url": None, "run": "r1"}, "rating": None}


def run() -> Finding | None:
    world = board_world(lambda n: f"w{n}")
    world["widgets"] = [{"id": "w-inbox", "kind": "inbox", "title": "Rate what jobs found", "binding": {},
                         "show_when": "always", "x": 0, "y": 0, "w": 1, "h": 3}]
    world["evals"]["inbox"] = {"title": "Rate what jobs found", "items": [ITEM], "ratings": RATINGS, "more": None}
    with jobs_source(responder=source_responder(world, board=world)) as js, console_rig(
            repos=("alpha",), extra_args=("--jobs-source", js.url, "--jobs-token-file", str(js.token_file))) as rig:
        with browser(rig.base) as (page, watch):
            page.goto(rig.base + "/board.html")
            row = page.locator(".f-open")
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and not row.count():
                time.sleep(0.2)
            if not row.count() or HEADLINE not in row.first.inner_text():
                return collapsed("the inbox row did not render the finding, so its sheet cannot be judged",
                                 f"rows={row.count()} errors={watch.describe()}", SITE)
            row.first.click(timeout=3000)
            time.sleep(1.0)
            sheet = page.locator(".f-sheet")
            opened = sheet.count()
            text = sheet.first.inner_text() if opened else page.inner_text("body")
            buttons = page.locator(".f-sheet .f-rating button").count() if opened else 0
            words = [w["words"] for w in VERDICTS if w["words"] in text]
    problems = []
    if not opened:
        problems.append("no sheet opened")
    if "[object Object]" in text:
        problems.append("the sheet reads '[object Object]'")
    if HEADLINE not in text:
        problems.append("the sheet does not show the finding's headline")
    if len(words) < 3 or buttons < 3:
        problems.append(f"rating buttons: {buttons} in the sheet, verdict words shown: {words}")
    if problems:
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "tapping a rating-inbox row did not open the finding's sheet with its three rating buttons",
                       witness="; ".join(problems) + f" | sheet text: {text[:200]!r} | page errors: {watch.describe()}",
                       site=SITE)
    return None


CASE = Case(
    name="browser-board-inbox-row-opens-the-finding-sheet-with-rating-buttons",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="a tap on a rating-inbox row opens the sheet with the finding's headline and its three "
            "rating buttons, not an object dump",
    run=run,
)
