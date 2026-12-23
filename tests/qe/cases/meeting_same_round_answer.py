"""An exchange answer may name only a request its answerer's turn carried.

Turns within a phase are simultaneous (docs/meetings.md, §The agenda), and an answer to a
request the participant cannot read is dropped (§Turns and answers). `_Room.items` checks
`re` against every request in the minutes when the round's answers are processed, so a
request another member made in the same round, which the answerer never read, is accepted.

**Control.** An answer naming a request from an earlier round is accepted, so the probe
tells a refused same-round answer from an exchange that accepts no answer at all.
"""

from __future__ import annotations

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "src/thalamus/meeting/__init__.py::_Room.requests_readable"


def _hold(answer_round: int) -> tuple[list[str], list[tuple[str, str]], list[str]]:
    from thalamus import meeting as mt

    m = mt.Meeting(id="m", members=("ann", "bob"), agenda=(mt.Phase("x", "exchange", rounds=2),))
    carried: list[str] = []

    def ask(t):
        if t.member == "ann" and t.round == 1:
            return mt.Reply("answered", parsed={"requests": [{"need": "Which calls time out?"}]})
        if t.member == "bob" and t.round == answer_round:
            carried[:] = [x.id for x in t.seen]
            return mt.Reply("answered", parsed={"answers": [{"re": "m1", "text": "The DNS lookups."}]})
        if t.member == "bob" and t.round == 1:
            return mt.Reply("answered", parsed={"offers": [{"to": "ann", "text": "note"}]})
        return mt.Reply("answered", parsed={})

    mins = mt.conduct(m, ask)
    dropped = [d for t in mins.turns if t["member"] == "bob" for d in t["dropped"]]
    return carried, [(a.sender, a.re) for a in mins.of("answer")], dropped


def run() -> Finding | None:
    try:
        _, control, _ = _hold(answer_round=2)
        carried, answers, dropped = _hold(answer_round=1)
    except Exception as e:  # noqa: BLE001 - a case must not raise
        return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL, summary="the meeting raised",
                       witness=f"{type(e).__name__}: {e}", site=_SITE)
    if control != [("bob", "m1")]:
        return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL,
                       summary="control: an answer to an earlier round's request was not accepted",
                       witness=f"answers={control!r}", site=_SITE)
    if "m1" in carried or not answers:
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="an exchange accepted an answer to a request said in the same round",
        witness=f"bob's turn carried {carried!r}; answers accepted {answers!r}; dropped {dropped!r}",
        site=_SITE,
    )


CASE = Case(
    name="meeting-answer-to-same-round-request-accepted",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="an exchange answer names only a request its answerer's turn carried",
    run=run,
    issue=642,
)
