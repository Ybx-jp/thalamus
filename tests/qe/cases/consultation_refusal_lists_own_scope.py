"""The unknown-expert refusal leaves the asker's own scope out of "Available:".

A scope may consult itself (docs/concepts.md, "Consultation"), and `refuse_reason`
accepts a self-consultation, but its "no expert manifest" refusal still filters the
asker's own scope out of the list it prints — a leftover from when self-consultation
was refused outright.

**Control.** A self-consultation by the same scope is accepted.
"""

from __future__ import annotations

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "src/thalamus/harness/consultation.py::refuse_reason"
_ASKER = "literature"
_QUESTION = "How should the recall ranking be designed?"


def run() -> Finding | None:
    from thalamus.harness.consultation import refuse_reason

    accepted = refuse_reason(_ASKER, _QUESTION, _ASKER)
    if accepted is not None:
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="control: a self-consultation was not accepted",
            witness=f"control refusal={accepted!r}",
            site=_SITE,
        )
    message = refuse_reason("literatur", _QUESTION, _ASKER) or ""
    listed = message.split("Available: ", 1)[-1].split(", ")
    if _ASKER in listed:
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="the refusal's Available list omits the asker's own scope, which is consultable",
        witness=f"asker={_ASKER} refusal={message!r}",
        site=_SITE,
    )


CASE = Case(
    name="consultation-refusal-lists-own-scope",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="the unknown-expert refusal lists every scope the asker may consult",
    run=run,
    issue=550,
)
