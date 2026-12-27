"""A reader who opens a session can reach the items before the first one served.

A cold open of the read view sends the newest `COLD_OPEN_ITEMS` items
(`Handler`'s `/api/read` passes the constant to `Feed.since`). The server holds up to
`MAX_ITEMS`, and the page has to ask for the older ones when the reader scrolls to the
top of the feed; a page that asks only on a media or background-task jump leaves them
out of reach there. Issue #590; this case is its regression guard.

The oracle is what the read view holds. A real console serves a planted transcript of
`TURNS` items, fewer than `MAX_ITEMS`; the page's own scripts run in node over
`_page_dom.mjs`; the reader opens the session, scrolls to the top and presses every
control in the pane outside an item, until two tries in a row draw nothing new. Every
turn must have been drawn. A larger cold open, a page loaded on scroll, a sentinel or a
button in the pane all satisfy that, and nothing is asserted of items past `MAX_ITEMS`.

**Control.** In the same page, after the reader has failed, the page's own `jumpToCall`
to item 1 draws all `TURNS` turns: the server still holds them and this DOM shows them
once the page asks. Without that the case reports a collapsed control, not the defect.

**Driven red.** Point `QE_CONSOLE_SRC` at a copy of `packages/thalamus-console/src` whose
`app.js` does not load earlier items on scroll (the parent of the commit that fixed #590
is one): the reader reaches 60 of the 150 turns, oldest QE-TURN-091, and the control
draws all of them.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_browser import add_windows
from ._console_rig import console_rig
from .console_browser_read_continuity import _Transcript

_SITE = "packages/thalamus-console/src/thalamus_console/static/app.js::pollRead"
_PAGE = Path(__file__).with_name("_page_dom.mjs")
WINDOW = "qe-earlier"
TURNS = 150


def _collapsed(summary: str, witness: str) -> Finding:
    return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL, summary=summary,
                   witness=witness, site=_SITE)


def _drive() -> tuple[dict | None, str]:
    with console_rig() as rig:
        add_windows(rig, (WINDOW,))
        tr = _Transcript(rig, WINDOW)
        for n in range(1, TURNS + 1):
            (tr.user if n % 2 else tr.prose)(f"QE-TURN-{n:03d}")
        r = subprocess.run(["node", str(_PAGE), rig.base, WINDOW, r"QE-TURN-\d{3}"],
                           capture_output=True, text=True, timeout=120)
    try:
        return json.loads(r.stdout), ""
    except json.JSONDecodeError:
        return None, f"exit {r.returncode}: {r.stderr[-400:]}"


def run() -> Finding | None:
    try:
        seen, err = _drive()
    except Exception as e:  # noqa: BLE001 - a case must not raise
        return _collapsed("the console or the page driver did not run", f"{type(e).__name__}: {e}")
    if seen is None:
        return _collapsed("the page driver died before reporting", err)
    want = [f"QE-TURN-{n:03d}" for n in range(1, TURNS + 1)]
    cold, reached = seen["cold"], seen["reached"]
    if want[-1] not in cold:
        return _collapsed("the read view never drew the newest turn, so nothing can be said "
                          "about the earlier ones",
                          f"opened={seen['opened']} drawn={len(cold)} errors={seen['errors'][:3]}")
    if reached == want:
        return None
    if seen["jumped"] != want:
        return _collapsed("control: the page's own jump to item 1 did not draw every turn, so "
                          "a missing turn does not show the reader was refused it",
                          f"drew {len(seen['jumped'])} of {TURNS} errors={seen['errors'][:3]}")
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="scrolling to the top of a session's read view does not reach the items "
                "before the first one served",
        witness=f"cold open drew {len(cold)} of {TURNS} turns, oldest {cold[0]}; at the top of "
                f"the feed the reader reached {len(reached)}, oldest {reached[0]}; the page asked "
                f"for earlier items {len(seen['asked'])} times",
        site=_SITE,
    )


CASE = Case(
    name="console-read-view-reaches-earlier-items",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_NODE),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="every item the server holds can be reached by scrolling up in the read view",
    run=run,
    issue=590,
    fixed=True,
)
