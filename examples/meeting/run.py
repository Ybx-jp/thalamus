"""Hold the release review with the scripted transport and print the minutes."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from release_review import hold  # noqa: E402
from transports import Scripted  # noqa: E402

TABLE = {
    ("backend", "standup"): {"report": "Migration done; one slow query on /export."},
    ("frontend", "standup"): {"report": "Ready, but the export button depends on /export."},
    ("docs", "standup"): {"report": "Changelog drafted; API page lags."},
    ("release", "briefing"): {"status": "Freeze Friday.", "updates": ["No new features after freeze."],
                              "requests": [{"need": "Is /export fast enough?", "eligibility": "backend"}]},
    ("backend", "cross-check", 1): lambda t: {"answers": [{"re": m.id, "text": "p95 is 4s; target is 1s.",
                                                           "cites": ["bench-212"]}
                                                          for m in t.new if m.kind == "request"]},
    ("release", "cross-check", 1): {"another": False, "reason": "answered"},
    ("backend", "blockers"): {"items": [{"title": "slow /export", "severity": "high", "fix_eta_days": 2}]},
    ("frontend", "blockers"): {"items": [{"title": "export button", "severity": "urgent", "fix_eta_days": 1}]},
    ("release", "verdict"): {"summary": "No go until /export is fixed.", "go": False, "waived": []},
    ("docs", "reactions"): {"response": "Docs can ship late; not a blocker."},
}

if __name__ == "__main__":
    print(hold(Scripted(TABLE)).render())
