"""One transcript record of an unexpected shape loses every record read after it.

`Feed.refresh` advances its offset past the whole chunk before ingesting, and skips
lines that are not JSON. A line that is JSON but not the shape `_ingest` expects (a
`user` record whose `message` is a string) raises out of `refresh` instead, so the
records after it in the same chunk are never ingested, and the next poll starts past
them.

**Control.** The well-formed record alone is drawn as prose.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "packages/thalamus-console/src/thalamus_console/transcript.py::Feed.refresh"
_GOOD = {"type": "assistant", "message": {"content": [{"type": "text", "text": "hello"}]}}


def _kinds(records: list) -> tuple[list, str]:
    from thalamus_console import transcript as tr

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "t.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in records))
        feed = tr.Feed(session_id="s", path=path)
        err = ""
        for _ in range(2):
            try:
                feed.refresh()
            except Exception as exc:  # noqa: BLE001
                err = err or type(exc).__name__
        return [i["kind"] for i in feed.items], err


def run() -> Finding | None:
    control, err = _kinds([_GOOD])
    if control != ["prose"]:
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="control: a well-formed record was not drawn",
            witness=f"control items={control} raised={err}",
            site=_SITE,
        )
    got, err = _kinds([{"type": "user", "message": "x"}, _GOOD])
    if got == ["prose"]:
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="a record after an odd-shaped one was never ingested",
        witness=f"items={got} raised={err}",
        site=_SITE,
    )


CASE = Case(
    name="console-feed-odd-record-loses-later-records",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="an odd-shaped transcript record does not lose the records after it",
    run=run,
    issue=541,
)
