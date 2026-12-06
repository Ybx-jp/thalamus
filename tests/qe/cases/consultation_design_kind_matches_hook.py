"""A ticket's stored `kind` disagrees with the conditioning hook on the same text.

`consultation._DESIGN_RE` is documented as "the same lexical design-intent classifier
`conditioning.sh` fires on at UserPromptSubmit", but the two regexes differ: "let's
build ..." fires the hook's design reminder and is stamped `general` at mint, while
"Which schema ..." is stamped `design` and the hook stays silent.

**Control.** "Design a new eval metric" reads as design to both.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "src/thalamus/harness/consultation.py::question_kind"
_HOOK = Path(__file__).resolve().parents[3] / "src/thalamus/harness/hooks/claude-code/conditioning.sh"
_PROMPTS = ("let's build a retry queue for ingestion", "Which schema does the trace table use?")
_CONTROL = "Design a new eval metric for waste"


def _hook(prompt: str, session: str, home: str) -> str:
    payload = json.dumps(
        {"hook_event_name": "UserPromptSubmit", "session_id": session, "prompt": prompt}
    )
    out = subprocess.run(
        ["bash", str(_HOOK)], input=payload, capture_output=True, text=True,
        env={**os.environ, "HOME": home}, timeout=20,
    ).stdout
    return "design" if "reads as design work" in out else "general"


def run() -> Finding | None:
    from thalamus.harness.consultation import question_kind

    with tempfile.TemporaryDirectory() as home:
        if _hook(_CONTROL, "qe-control", home) != "design" or question_kind(_CONTROL) != "design":
            return Finding(
                failure_class=FailureClass.COLLAPSED_SENTINEL,
                summary="control: a plain design prompt did not read as design to both",
                witness=f"control prompt={_CONTROL!r}",
                site=_SITE,
            )
        drift = [
            f"{p!r}: hook={h} question_kind={question_kind(p)}"
            for i, p in enumerate(_PROMPTS)
            if (h := _hook(p, f"qe-{i}", home)) != question_kind(p)
        ]
    if not drift:
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="question_kind and the conditioning hook classify the same text differently",
        witness="; ".join(drift),
        site=_SITE,
    )


CASE = Case(
    name="consultation-design-kind-matches-hook",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="a ticket's design kind is the conditioning hook's design classification",
    run=run,
    issue=548,
)
