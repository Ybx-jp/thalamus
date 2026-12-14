"""
The example meeting application (examples/meeting/) against the meeting module.

Interfaces: examples/meeting/ run as its own unittest suite, and thalamus.meeting.keep.
Infrastructure: the example's fake `claude` on PATH in a temp dir; no model, no graph.
Scope: an application written from docs/meetings.md alone holds its meetings on the
module: all three speaker kinds, every visibility where it is allowed, a check, a chairless
meeting, and a headless transport that follows the participant session rules. Kept
minutes land under the room and refuse a second write of the same id.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from thalamus import meeting as mt

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "meeting"


def test_the_example_application_passes_its_own_tests():
    out = subprocess.run([sys.executable, "-m", "unittest", "-q"], cwd=EXAMPLE, capture_output=True, text=True,
                         timeout=120)
    assert out.returncode == 0, out.stderr[-3000:]


def test_kept_minutes_land_under_the_room_and_are_never_overwritten(tmp_path):
    meeting = mt.Meeting(id="week-1", members=("ann",), agenda=(mt.Phase("say", "each", ask="Say one thing."),),
                         room="lab")
    minutes = mt.conduct(meeting, lambda t: mt.Reply(state="answered", parsed={"text": "hello"}))
    path = mt.keep(minutes, tmp_path)
    assert path == tmp_path / "lab" / "minutes" / "week-1.json"
    assert json.loads(path.read_text())["messages"][0]["text"] == "hello"
    with pytest.raises(FileExistsError):
        mt.keep(minutes, tmp_path)
