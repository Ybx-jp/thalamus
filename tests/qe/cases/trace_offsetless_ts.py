"""A tap line whose `ts` carries no UTC offset must not end `load_events` for every line.

Regression guard for #627. `_parse_line` accepted any string `datetime.fromisoformat`
parses, so `2026-12-01T00:00:01` became a naive datetime beside the hooks' aware `...Z`
ones, and `load_events`'s final sort raised TypeError comparing them. `tests/test_eval.py`
promises malformed lines are skipped, not fatal. `_parse_line` now treats a ts with no
offset as malformed and skips it; this case passes when the well-formed line still loads.

**Control.** A well-formed tap line in the same file must load as one retrieval event,
so a reader that loads nothing at all cannot pass this case.

**Shown red.** Against 77cc06c, the fix's parent, the case fails with
`load_events raised TypeError: can't compare offset-naive and offset-aware datetimes`.
To repeat it, remove the `ts.tzinfo is None` check in `_parse_line`.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Tier

_GOOD = {"ts": "2026-12-01T00:00:00Z", "session_id": "s",
         "tool_name": "mcp__thalamus__memory_recall",
         "tool_input": {"query": "q"}, "tool_response": "No matching memories found."}
_SITE = "src/thalamus/eval/traces.py (load_events / _parse_line)"


def _hostile() -> list[str]:
    return [json.dumps({**_GOOD, "ts": "2026-12-01T00:00:01"})]


def _load(lines: list[str]):
    from thalamus.eval.traces import load_events

    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "2026-12.jsonl").write_text("\n".join(lines) + "\n")
        return load_events(Path(tmp))


def run() -> Finding | None:
    try:
        control = _load([json.dumps(_GOOD)])
    except Exception as exc:  # noqa: BLE001
        control = exc
    if not isinstance(control, list) or [e.tool for e in control] != ["memory_recall"]:
        return Finding(FailureClass.COLLAPSED_SENTINEL,
                       "a well-formed tap line did not load as one retrieval event",
                       witness=repr(control), site="tests/qe/cases/trace_offsetless_ts.py")
    try:
        events = _load([json.dumps(_GOOD), *_hostile()])
    except Exception as exc:  # noqa: BLE001 - the point is that nothing escapes
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "one malformed tap line raises out of load_events instead of being "
                       "skipped, so every eval command reading the tap dies on it",
                       witness=f"load_events raised {type(exc).__name__}: {str(exc)[:80]}",
                       site=_SITE)
    if [e.tool for e in events][:1] != ["memory_recall"]:
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "the well-formed line was lost beside the malformed one",
                       witness=repr(events), site=_SITE)
    return None


CASE = Case(
    name="trace-offsetless-ts-ends-load",
    tier=Tier.FAST,
    substrate=(),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="a tap line whose ts has no UTC offset must not end load_events",
    run=run,
    issue=627,
    fixed=True,
)
