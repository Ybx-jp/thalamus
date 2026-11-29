"""A digest just over budget announces elided messages while keeping every line.

`_elide_middle` starts `tail_start` at `len(lines)` and only lowers it when a tail line
fails to fit. When every line after the head fits the tail budget the loop ends without
that break, so `elided = len(lines) - head_end` counts the whole tail as elided even
though it was all kept, and the marker tells the extractor part of the conversation is
missing when none is.

**Control.** A digest well over budget does drop lines, and its marker count must equal
the number of lines missing from the output.
"""

from __future__ import annotations

import json
import re

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "src/thalamus/harness/extraction.py::_elide_middle"


def _payload(*texts: str) -> bytes:
    return "\n".join(
        json.dumps({"type": "user", "message": {"role": "user", "content": t}}) for t in texts
    ).encode()


def _check(payload: bytes, shrink: int):
    from thalamus.harness import extraction

    full = extraction.render_digest(payload, peer_scope=lambda o: "").split("\n")
    out = extraction.render_digest(
        payload, budget=len("\n".join(full)) - shrink, peer_scope=lambda o: ""
    )
    marker = re.search(r"\[\.\.\. (\d+) messages elided", out)
    claimed = int(marker.group(1)) if marker else 0
    missing = sum(1 for line in full if line not in out.split("\n"))
    return claimed, missing


def run() -> Finding | None:
    claimed, missing = _check(_payload(*(f"{i}" * 40 for i in range(1, 9))), 200)
    if claimed != missing or missing == 0:
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="control: a real elision did not report its own count",
            witness=f"control claimed={claimed} missing={missing}",
            site=_SITE,
        )
    claimed, missing = _check(_payload("a" * 24, "b" * 24), 1)
    if claimed == missing:
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="the elision marker counts messages that are still in the digest",
        witness=f"claimed={claimed} missing={missing}",
        site=_SITE,
    )


CASE = Case(
    name="digest-elision-marker-counts-kept-lines",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="the digest's elision marker counts only messages actually dropped",
    run=run,
    issue=463,
)
