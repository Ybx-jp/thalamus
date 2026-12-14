"""Release go/no-go reviews held with thalamus.meeting.

`review` has a chair and uses every speaker kind and every visibility each allows.
`retro` has no chair.
"""

from thalamus.meeting import Meeting, Phase, conduct

CHAIR, MEMBERS = "release", ("backend", "frontend", "docs")
RETRO_MEMBERS = ("backend", "frontend")

SEVERITIES = ("high", "low")


def check_blockers(member: str, body: dict) -> str:
    items = body.get("blockers")
    if not isinstance(items, list):
        return "blockers must be a list"
    for item in items:
        if not isinstance(item, dict) or not item.get("title"):
            return "every blocker needs a title"
        if item.get("severity") not in SEVERITIES:
            return "severity must be high or low"
    return ""


def check_verdict(member: str, body: dict) -> str:
    if not isinstance(body.get("go"), bool):
        return "go must be true or false"
    return "" if body.get("why") else "why is required"


def check_actions(member: str, body: dict) -> str:
    actions = body.get("actions")
    ok = isinstance(actions, list) and all(isinstance(a, str) and a for a in actions)
    return "" if ok else "actions must be a list of non-empty strings"


# Every legal (speakers, visibility) pair appears once.
REVIEW_AGENDA = (
    Phase("readiness", "each", visibility="full",
          ask="Say whether your part of v2.0 is ready to ship and what you are unsure of."),
    Phase("risks", "each", visibility="summarized",
          ask="Name your biggest risk in one sentence."),
    Phase("questions", "exchange", rounds=2),
    Phase("triage", "exchange", visibility="addressed", rounds=2),
    Phase("recap", "exchange", visibility="summarized", rounds=3),
    Phase("blockers", "each", visibility="blind",
          ask='Give what blocks the release as body {"blockers": [{"title": "...", '
              '"severity": "high" or "low"}]}, or decline.'),
    Phase("verdict", "chair",
          ask='Decide, as body {"go": true or false, "why": "..."}.'),
)

RETRO_AGENDA = (
    Phase("went-well", "each", ask="What went well in this release?"),
    Phase("notes", "each", visibility="blind", ask="What would you tell no one yet?"),
    Phase("swap", "exchange", visibility="addressed", rounds=2),
    Phase("commitments", "each",
          ask='Give your actions as body {"actions": ["..."]}.'),
)


def hold(ask, workers: int = 1, meeting_id: str = "v2-review", room: str = ""):
    meeting = Meeting(id=meeting_id, members=MEMBERS, agenda=REVIEW_AGENDA,
                      chair=CHAIR, room=room)
    validate = {"blockers": check_blockers, "verdict": check_verdict}
    return conduct(meeting, ask, validate=validate, workers=workers)


def hold_retro(ask, workers: int = 1, meeting_id: str = "v2-retro"):
    meeting = Meeting(id=meeting_id, members=RETRO_MEMBERS, agenda=RETRO_AGENDA)
    return conduct(meeting, ask, validate={"commitments": check_actions}, workers=workers)
