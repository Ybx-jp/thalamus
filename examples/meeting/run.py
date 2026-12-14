"""Hold the release review and the retro with the scripted transport and print the minutes."""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from release_review import hold, hold_retro  # noqa: E402
from transports import Scripted, field  # noqa: E402


def answer_requests(text, cites):
    """Answer every request in what the participant has not yet read."""
    return lambda t: {"answers": [{"re": field(m, "id"), "text": text, "cites": cites}
                                  for m in t.new if field(m, "kind") == "request"]}


def summarize_requests(t):
    ids = [f"{field(m, 'id')}: {field(m, 'text')}" for m in t.new if field(m, "kind") == "request"]
    return {"text": "Open requests, answer by id. " + "; ".join(ids)}


def answer_named_request(t):
    for m in t.new:
        if field(m, "kind") == "summary":
            found = re.findall(r"\bm\d+\b", field(m, "text") or "")
            if found:
                return {"answers": [{"re": found[0], "text": "Backend lead owns it."}]}
    return {}


TABLE = {
    ("backend", "readiness", "each"): {"text": "Migration done; /export is slow.", "mood": "tense"},
    ("frontend", "readiness", "each"): {"text": "Ready; the export button needs /export."},
    ("docs", "readiness", "each"): {"text": "Changelog drafted; API page lags.",
                                    "cites": ["doc-changelog"]},
    ("backend", "risks", "each"): {"text": "Tail latency on /export."},
    ("frontend", "risks", "each"): {"text": "Button has no loading state."},
    ("docs", "risks", "each"): {"text": "API page is a draft."},
    ("release", "risks", "summary"): {"text": "Risks: one data path, one UI gap, one doc gap."},
    ("frontend", "questions", "exchange", 1): {
        "requests": [{"need": "Is /export fast enough?", "eligibility": "backend"}]},
    ("release", "questions", "control", 1): {"another": True, "reason": "a request is open"},
    ("backend", "questions", "exchange", 2): answer_requests("p95 is 4s; target is 1s.",
                                                              ["bench-212"]),
    ("docs", "triage", "exchange", 1): {"offers": [
        {"to": "frontend", "text": "The API page documents /export retries.", "cites": ["doc-api"]},
        {"to": "qa", "text": "Nobody of that name is in the meeting."}]},
    ("release", "triage", "control", 1): {"another": True, "reason": "let them settle"},
    ("backend", "recap", "exchange", 1): {
        "requests": [{"need": "Who owns the /export fix?", "eligibility": "frontend"}]},
    ("release", "recap", "summary", 1): summarize_requests,
    ("release", "recap", "control", 1): {"another": True, "reason": "a request is open"},
    ("frontend", "recap", "exchange", 2): answer_named_request,
    ("release", "recap", "control", 2): {"another": False, "reason": "answered"},
    ("backend", "blockers", "each"): {
        "text": "slow /export blocks the release.",
        "body": {"blockers": [{"title": "slow /export", "severity": "high"}]}},
    ("frontend", "blockers", "each"): {
        "text": "export button blocks.",
        "body": {"blockers": [{"title": "export button", "severity": "urgent"}]}},
    ("docs", "blockers", "each"): {"decline": "nothing blocks on docs"},
    ("release", "verdict", "chair"): {
        "text": "No go until /export is fixed.",
        "body": {"go": False, "why": "/export p95 is 4s against a 1s target."}},
}

RETRO_TABLE = {
    ("backend", "went-well", "each"): {"text": "The migration was clean."},
    ("frontend", "went-well", "each"): {"text": "Design handoff was early."},
    ("backend", "notes", "each"): {"text": "I skipped the load test."},
    ("frontend", "notes", "each"): {"text": "I merged late on Thursday."},
    ("backend", "swap", "exchange", 1): {"offers": [
        {"to": "frontend", "text": "Run the load test before merging.", "cites": ["bench-212"]}]},
    ("backend", "commitments", "each"): {"text": "Load test in CI.",
                                         "body": {"actions": ["add load test to CI"]}},
    ("frontend", "commitments", "each"): {"text": "Freeze Wednesday.",
                                          "body": {"actions": ["freeze merges on Wednesday"]}},
}

if __name__ == "__main__":
    minutes = hold(Scripted(TABLE))
    print(minutes.render())
    print(hold_retro(Scripted(RETRO_TABLE)).render())
    if "--keep" in sys.argv:
        from thalamus.meeting import keep

        print(keep(minutes))
