import json
import os
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import run  # noqa: E402
from release_review import CHAIR, MEMBERS, REVIEW_AGENDA, hold, hold_retro  # noqa: E402
from thalamus.meeting import Meeting, Phase, Reply, conduct  # noqa: E402
from transports import HeadlessClaude, Scripted, field  # noqa: E402


def msgs(mins, **match):
    return [m for m in mins.messages if all(field(m, k) == v for k, v in match.items())]


def turn_records(mins, **match):
    return [t for t in mins.turns if all(field(t, k) == v for k, v in match.items())]


def boom(turn):
    raise RuntimeError("boom")


class ScriptedMeeting(unittest.TestCase):
    def setUp(self):
        self.ask = Scripted(run.TABLE)
        self.mins = hold(self.ask)

    def test_attendance_and_states(self):
        for member in MEMBERS:
            self.assertEqual(self.mins.attendance[member], "present")
        self.assertEqual(self.mins.ended, "")
        self.assertEqual(self.mins.states["readiness"], dict.fromkeys(MEMBERS, "answered"))
        self.assertEqual(self.mins.states["blockers"],
                         {"backend": "answered", "frontend": "invalid", "docs": "declined"})
        self.assertEqual(self.mins.states["verdict"], {CHAIR: "answered"})

    def test_exchange_rounds_and_stops(self):
        self.assertEqual(self.mins.rounds["questions"], 2)
        self.assertEqual(self.mins.rounds["recap"], 2)  # the chair said "another": false
        for phase in ("questions", "triage", "recap"):
            self.assertTrue(self.mins.stopped[phase])

    def test_request_is_answered_by_id(self):
        [req] = msgs(self.mins, phase="questions", kind="request")
        [ans] = msgs(self.mins, phase="questions", kind="answer")
        self.assertEqual((ans.sender, ans.re, ans.cites), ("backend", req.id, ("bench-212",)))
        [rec_req] = msgs(self.mins, phase="recap", kind="request")
        [rec_ans] = msgs(self.mins, phase="recap", kind="answer")
        self.assertEqual(rec_ans.re, rec_req.id)
        self.assertTrue(msgs(self.mins, phase="recap", kind="summary"))
        self.assertTrue(msgs(self.mins, phase="questions", kind="control"))

    def test_declined_turn(self):
        [dec] = msgs(self.mins, phase="blockers", kind="declined")
        self.assertEqual(dec.sender, "docs")
        self.assertIn("nothing blocks", dec.text or dec.body or str(dec))
        [rec] = turn_records(self.mins, phase="blockers", member="docs")
        self.assertEqual(field(rec, "state"), "answered")
        self.assertEqual(self.mins.states["blockers"]["docs"], "declined")

    def test_invalid_body_keeps_the_check(self):
        [bad] = msgs(self.mins, phase="blockers", sender="frontend")
        self.assertIn("severity", bad.check)
        self.assertEqual(bad.body["blockers"][0]["severity"], "urgent")
        [good] = msgs(self.mins, phase="blockers", sender="backend")
        self.assertEqual(good.check, "ok")
        self.assertEqual(msgs(self.mins, phase="verdict", sender=CHAIR)[0].body["go"], False)

    def test_dropped_items_are_noted_on_the_turn(self):
        [rec] = turn_records(self.mins, phase="readiness", member="backend")
        self.assertTrue(field(rec, "dropped"))  # unknown key "mood"
        [offer_turn] = turn_records(self.mins, phase="triage", member="docs", round=1)
        self.assertTrue(field(offer_turn, "dropped"))  # offer to "qa", not in the meeting
        self.assertEqual([m.to for m in msgs(self.mins, kind="offer")], ["frontend"])
        self.assertFalse(field(turn_records(self.mins, phase="readiness", member="docs")[0],
                               "dropped"))

    def test_visibility_in_render(self):
        self.assertIn("Migration done", self.mins.render("docs"))  # full
        self.assertNotIn("slow /export", self.mins.render("docs"))  # blind
        self.assertIn("slow /export", self.mins.render())  # the chair reads everything
        self.assertNotIn("Tail latency", self.mins.render("docs"))  # summarized
        self.assertIn("Risks: one data path", self.mins.render("docs"))
        self.assertIn("Tail latency", self.mins.render("backend"))  # their own words

    def test_addressed_offer_is_not_read_by_a_bystander(self):
        [offer] = msgs(self.mins, phase="triage", kind="offer")
        self.assertEqual((offer.sender, offer.to, offer.cites), ("docs", "frontend", ("doc-api",)))
        self.assertIn("retries", self.mins.render("frontend"))
        self.assertNotIn("retries", self.mins.render("backend"))

    def test_scripted_records_calls(self):
        self.assertIn(("docs", "blockers", "each", 0), self.ask.calls)
        self.assertIn((CHAIR, "questions", "control", 1), self.ask.calls)
        self.assertNotIn((CHAIR, "questions", "control", 2), self.ask.calls)  # last round

    def test_workers_do_not_change_the_record(self):
        again = hold(Scripted(run.TABLE), workers=3)
        self.assertEqual(again.states, self.mins.states)
        self.assertEqual(again.rounds, self.mins.rounds)


class Absence(unittest.TestCase):
    def test_absent_member_is_told_and_skipped(self):
        table = {**run.TABLE, ("frontend", "questions", "exchange", 1):
                 Reply("timeout", reason="no answer in 600s")}
        ask = Scripted(table)
        mins = hold(ask)
        self.assertNotEqual(mins.attendance["frontend"], "present")
        self.assertEqual(mins.states["blockers"]["frontend"], "absent")
        self.assertTrue(msgs(mins, kind="absent"))
        self.assertNotIn(("frontend", "blockers", "each", 0), ask.calls)
        self.assertEqual(mins.attendance["backend"], "present")

    def test_exception_is_a_failed_turn(self):
        mins = hold(Scripted({**run.TABLE, ("docs", "readiness", "each"): boom}))
        [rec] = turn_records(mins, phase="readiness", member="docs")
        self.assertEqual(field(rec, "state"), "failed")
        self.assertEqual(mins.states["readiness"]["docs"], "failed")
        self.assertNotEqual(mins.attendance["docs"], "present")

    def test_absent_chair_ends_the_meeting(self):
        mins = hold(Scripted({**run.TABLE, (CHAIR, "risks", "summary"): boom}))
        self.assertTrue(mins.ended)
        self.assertNotEqual(mins.attendance[CHAIR], "present")


class Chairless(unittest.TestCase):
    def test_retro_without_a_chair(self):
        mins = hold_retro(Scripted(run.RETRO_TABLE))
        self.assertIsNone(mins.meeting.chair)
        self.assertEqual(mins.ended, "")
        self.assertEqual(mins.states["commitments"], dict.fromkeys(("backend", "frontend"),
                                                                   "answered"))
        self.assertTrue(mins.stopped["swap"])
        self.assertNotIn("skipped the load test", mins.render("frontend"))  # blind
        self.assertIn("skipped the load test", mins.render())  # no chair: everything

    def test_chairless_refusals(self):
        ask = Scripted({})
        for agenda in ((Phase("p", "chair", ask="x"),),
                       (Phase("p", "each", ask="x", visibility="summarized"),)):
            m = Meeting(id="m", members=("a",), agenda=agenda)
            with self.assertRaises(ValueError):
                conduct(m, ask)

    def test_every_legal_visibility_is_used(self):
        used = {(p.speakers, p.visibility) for p in REVIEW_AGENDA}
        legal = {("each", "full"), ("each", "summarized"), ("each", "blind"),
                 ("exchange", "full"), ("exchange", "addressed"), ("exchange", "summarized"),
                 ("chair", "full")}
        self.assertEqual(used, legal)


FAKE = """#!/usr/bin/env python3
import json, os, sys
keys = ("THALAMUS_SCOPE", "THALAMUS_ROOM", "THALAMUS_OCCASION")
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "env": {k: os.environ.get(k) for k in keys}}) + "\\n")
mode = os.environ.get("FAKE_MODE", "ok")
if mode == "fail":
    sys.stderr.write("boom")
    sys.exit(3)
if mode == "prose":
    print(json.dumps({"result": "no object here"}))
else:
    print(json.dumps({"result": 'Sure. {"text": "fine"}'}))
"""

ASK = "Say how it went."


def small_meeting(**kw):
    return Meeting(id="t-1", room="room-t", members=("a", "b"), **kw, agenda=(
        Phase("p1", "each", ask=ASK),
        Phase("p2", "each", ask="Say it again.", visibility="blind"),
    ))


class HeadlessClaudeTest(unittest.TestCase):
    def run_meeting(self, mode="ok", **kw):
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d, "claude")
            exe.write_text(FAKE)
            exe.chmod(0o755)
            log = Path(d, "log")
            patch = {"FAKE_LOG": str(log), "FAKE_MODE": mode,
                     "PATH": d + os.pathsep + os.environ["PATH"]}
            tr = HeadlessClaude(**kw)
            with mock.patch.dict(os.environ, patch):
                mins = conduct(small_meeting(), tr)
            calls = [json.loads(x) for x in log.read_text().splitlines()]
        return tr, mins, calls

    def test_sessions_argv_env_and_extract(self):
        briefs = []

        def brief(member, room, task, about):
            briefs.append((member, room, about))
            return {"text": f"BRIEF-FOR-{member}", "served": [f"rec-{member}"]}

        tr, mins, calls = self.run_meeting(brief=brief, about=("release",))
        self.assertEqual(len(calls), 4)
        by = {s: [c for c in calls if c["env"]["THALAMUS_SCOPE"] == s] for s in ("a", "b")}
        sids = {}
        for scope, (first, later) in by.items():
            self.assertEqual(first["env"], {"THALAMUS_SCOPE": scope, "THALAMUS_ROOM": "room-t",
                                            "THALAMUS_OCCASION": "t-1"})
            self.assertEqual(later["env"], first["env"])
            a1, a2 = first["argv"], later["argv"]
            self.assertEqual(a1[0], "-p")
            self.assertIn("json", a1[a1.index("--output-format") + 1])
            self.assertNotIn("--resume", a1)
            sids[scope] = a1[a1.index("--session-id") + 1]
            self.assertEqual(a2[a2.index("--resume") + 1], sids[scope])
            self.assertNotIn("--session-id", a2)
            p1, p2 = a1[a1.index("--") + 1], a2[a2.index("--") + 1]
            self.assertEqual(a1.index("--") + 2, len(a1))  # the prompt is last, after `--`
            self.assertEqual(a2.index("--") + 2, len(a2))
            self.assertIn(ASK, p1)
            self.assertIn(f"BRIEF-FOR-{scope}", p1)
            self.assertNotIn("BRIEF-FOR", p2)
            self.assertIn("Say it again.", p2)
        self.assertNotEqual(sids["a"], sids["b"])
        self.assertEqual(sorted(briefs), [("a", "room-t", ("release",)),
                                          ("b", "room-t", ("release",))])
        self.assertEqual(tr.served, {"a": ["rec-a"], "b": ["rec-b"]})
        self.assertEqual(tr.close(), [
            shlex.join(["thalamus", "extract", "--session", sids[s], "--scope", s,
                        "--room", "room-t", "--occasion", "t-1", "--write"])
            for s in ("a", "b")])
        self.assertEqual(mins.states["p1"], {"a": "answered", "b": "answered"})
        self.assertEqual([m.text for m in msgs(mins, phase="p1")], ["fine", "fine"])
        self.assertEqual(sorted(field(t, "ref") for t in turn_records(mins, phase="p1")),
                         sorted(sids.values()))

    def test_nonzero_exit_is_failed_and_absent(self):
        _, mins, calls = self.run_meeting("fail")
        self.assertEqual(len(calls), 2)  # nobody is asked again
        self.assertEqual(mins.states["p1"], {"a": "failed", "b": "failed"})
        self.assertEqual(mins.states["p2"], {"a": "absent", "b": "absent"})
        self.assertTrue(field(turn_records(mins, phase="p1", member="a")[0], "reason"))

    def test_answer_without_json_is_failed(self):
        _, mins, _ = self.run_meeting("prose")
        self.assertEqual(mins.states["p1"]["a"], "failed")


if __name__ == "__main__":
    unittest.main()
