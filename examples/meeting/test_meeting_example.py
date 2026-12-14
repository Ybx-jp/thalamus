import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import run  # noqa: E402
from release_review import hold  # noqa: E402
from thalamus.meeting import Meeting, Phase, conduct  # noqa: E402
from transports import HeadlessClaude, Scripted  # noqa: E402


class ScriptedMeeting(unittest.TestCase):
    def setUp(self):
        self.ask = Scripted(run.TABLE)
        self.mins = hold(self.ask)

    def test_decision_and_attendance(self):
        self.assertEqual(self.mins.decision()["go"], False)
        self.assertEqual(set(self.mins.attendance.values()), {"present"})

    def test_exchange_answer_routed_and_stopped(self):
        [ans] = self.mins.of("answer")
        self.assertEqual((ans.sender, ans.cites, ans.to), ("backend", ("bench-212",), "release"))
        self.assertIn("ended it", self.mins.stopped["cross-check"])

    def test_validate_marks_invalid_and_blind(self):
        self.assertEqual(self.mins.states["blockers"],
                         {"backend": "submitted", "frontend": "invalid", "docs": "decline"})
        seen = self.mins.render("docs")
        self.assertNotIn("slow /export", seen)
        self.assertIn("slow /export", self.mins.render())

    def test_scripted_records_calls(self):
        self.assertIn(("docs", "reactions", "respond", 0), self.ask.calls)


FAKE = """#!/usr/bin/env python3
import json, os, sys
open(os.environ["FAKE_LOG"], "a").write(json.dumps({"argv": sys.argv[1:], "env": {
    k: os.environ.get(k) for k in ("MEETING_ID", "MEETING_MEMBER")}}) + "\\n")
print(json.dumps({"result": 'Sure. {"report": "all good"}'}))
"""


class HeadlessClaudeTest(unittest.TestCase):
    def test_first_turn_starts_later_turn_resumes(self):
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d, "claude")
            exe.write_text(FAKE)
            exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
            log = Path(d, "log")
            os.environ["FAKE_LOG"], old = str(log), os.environ["PATH"]
            os.environ["PATH"] = d + os.pathsep + old
            try:
                m = Meeting("t", "boss", ("a",), (Phase("s1", "report"), Phase("s2", "report")))
                mins = conduct(m, HeadlessClaude("t"))
            finally:
                os.environ["PATH"] = old
            calls = [json.loads(x) for x in log.read_text().splitlines()]
        self.assertEqual(len(calls), 2)
        a1, a2 = (c["argv"] for c in calls)
        self.assertIn("--session-id", a1)
        self.assertEqual(a2[a2.index("--resume") + 1], a1[a1.index("--session-id") + 1])
        self.assertEqual(calls[0]["env"], {"MEETING_ID": "t", "MEETING_MEMBER": "a"})
        self.assertEqual([x.text for x in mins.of("report")], ["all good", "all good"])


if __name__ == "__main__":
    unittest.main()
