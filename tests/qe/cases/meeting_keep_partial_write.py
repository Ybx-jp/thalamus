"""`keep` writes the minutes whole or not at all.

`keep` refuses an id the room has already kept (docs/meetings.md, §Rooms). It opens the
file with mode `x` and then streams `json.dump` into it, so a dump that fails part way
(a value JSON cannot encode, an interrupt) leaves a truncated file, and the next `keep`
of the same minutes is refused as though they had been kept.

**Control.** Minutes that encode are kept and read back as JSON, so the probe tells a
partial write from a `keep` that writes nothing.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "src/thalamus/meeting/__init__.py::keep"


def _keep(body: dict) -> tuple[str, str]:
    """(what the first keep did, what the file then holds)."""
    from thalamus import meeting as mt

    m = mt.Meeting(id="k", members=("ann",), agenda=(mt.Phase("o", "each", ask="Say hi."),))
    mins = mt.conduct(m, lambda t: mt.Reply("answered", parsed={"text": "hi", "body": body}))
    with tempfile.TemporaryDirectory() as tmp:
        try:
            mt.keep(mins, tmp)
            first = "kept"
        except TypeError:
            first = "TypeError"
        path = Path(tmp) / "k" / "minutes" / "k.json"
        if not path.exists():
            return first, "no file"
        raw = path.read_text(encoding="utf-8")
        try:
            json.loads(raw)
            return first, "json"
        except ValueError:
            return first, f"unparseable, ending {raw[-24:]!r}"


def run() -> Finding | None:
    try:
        control = _keep({"tags": ["a"]})
        got = _keep({"tags": {"a"}})
    except Exception as e:  # noqa: BLE001 - a case must not raise
        return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL, summary="keep raised",
                       witness=f"{type(e).__name__}: {e}", site=_SITE)
    if control != ("kept", "json"):
        return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL,
                       summary="control: encodable minutes were not kept as JSON",
                       witness=f"control={control!r}", site=_SITE)
    if got[1] in ("no file", "json"):
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="a failed keep leaves a truncated minutes file that blocks the id",
        witness=f"first keep: {got[0]}; file left: {got[1]}",
        site=_SITE,
    )


CASE = Case(
    name="meeting-keep-failed-write-leaves-truncated-minutes",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="keep writes the minutes whole or not at all",
    run=run,
    issue=646,
)
