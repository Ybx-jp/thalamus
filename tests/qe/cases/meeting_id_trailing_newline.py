"""A meeting id or room must match `^[a-z0-9][a-z0-9-]*$` whole, a trailing newline included.

docs/meetings.md, §Agendas the module refuses: `conduct` raises `ValueError` when `id` or
`room` does not match the pattern. `check_agenda` tests it with `re.match`, whose `$` also
matches before a final newline, so `"review\\n"` is held and `keep` names the minutes file
and its room directory with the newline.

**Control.** An id with an inner newline is refused, so the probe tells the trailing-newline
gap from a check that refuses nothing.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "src/thalamus/meeting/__init__.py::check_agenda"


def _hold(mid: str, room: str) -> str | None:
    """The kept minutes' path relative to the root, or None when the meeting was refused."""
    from thalamus import meeting as mt

    m = mt.Meeting(id=mid, room=room, members=("ann",), agenda=(mt.Phase("o", "each", ask="Say hi."),))
    try:
        mins = mt.conduct(m, lambda t: mt.Reply("answered", parsed={"text": "hi"}))
    except ValueError:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        return str(mt.keep(mins, tmp).relative_to(Path(tmp)))


def run() -> Finding | None:
    try:
        control = _hold("re\nview", "lab")
        got = [(f, p) for f, p in (("id", _hold("review\n", "lab")), ("room", _hold("review", "lab\n")))
               if p is not None]
    except Exception as e:  # noqa: BLE001 - a case must not raise
        return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL, summary="the meeting raised",
                       witness=f"{type(e).__name__}: {e}", site=_SITE)
    if control is not None:
        return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL,
                       summary="control: an id with an inner newline was not refused",
                       witness=f"kept {control!r}", site=_SITE)
    if not got:
        return None
    return Finding(
        failure_class=FailureClass.DOC_CODE_DRIFT,
        summary="a meeting id or room ending in a newline is held and kept",
        witness="; ".join(f"{f} with a trailing newline kept at {p!r}" for f, p in got),
        site=_SITE,
    )


CASE = Case(
    name="meeting-id-trailing-newline-accepted",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.DOC_CODE_DRIFT, FailureClass.COLLAPSED_SENTINEL),
    summary="a meeting id or room with a trailing newline is refused",
    run=run,
    issue=644,
)
