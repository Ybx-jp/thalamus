"""A release go/no-go review: the release manager chairs, three teams report and bid blockers."""
from thalamus.meeting import Meeting, Phase, conduct

MANAGER, MEMBERS = "release", ("backend", "frontend", "docs")

AGENDA = (
    Phase("standup", "report", instructions="Say whether your part of v2.0 is ready, and what is risky."),
    Phase("briefing", "address", instructions="Say what the release freeze means for the teams."),
    Phase("cross-check", "exchange", rounds=2),
    Phase("blockers", "submit", visibility="blind",
          form='Each item: {"title": str, "severity": "high"|"low", "fix_eta_days": int}.'),
    Phase("verdict", "decide", form='{"summary": "...", "go": true|false, "waived": ["<blocker title>"]}'),
    Phase("reactions", "respond"),
)


def validate(phase: str, member: str, item: dict) -> str:
    if item.get("severity") not in ("high", "low"):
        return "severity must be high or low"
    if not isinstance(item.get("fix_eta_days"), int):
        return "fix_eta_days must be an integer"
    return "" if item.get("title") else "title is required"


def hold(ask, workers: int = 1):
    meeting = Meeting(id="v2-review", manager=MANAGER, members=MEMBERS, agenda=AGENDA, kind="release-review")
    return conduct(meeting, ask, validate=validate, workers=workers)
