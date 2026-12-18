"""A tap line whose `tool_name` is not a string must be skipped like any malformed line.

`_parse_line` checks that `tool_name` is truthy and then calls `.removeprefix` on it, so a
number or a list there raises AttributeError out of `load_events`, which does not catch.
`tests/test_eval.py` promises malformed lines are skipped, not fatal; one such line ends
`thalamus eval cost`, `eval sync` and every other reader of the tap.

**Control.** A well-formed tap line in the same file must load as one retrieval event,
so a reader that loads nothing at all cannot pass this case.

**Shown capable of going red.** Against 31e84d4 the hostile line raises out of
`load_events`, which is the witness pinned in expectations.json.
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
    return [json.dumps({**_GOOD, "tool_name": 7}), json.dumps({**_GOOD, "tool_name": ["x"]})]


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
                       witness=repr(control), site="tests/qe/cases/trace_tool_name_not_string.py")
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
    name="trace-tool-name-not-string-ends-load",
    tier=Tier.FAST,
    substrate=(),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="a tap line whose tool_name is not a string must be skipped, not end load_events",
    run=run,
    issue=625,
)
