"""The meeting protocol: a declared agenda, three speaker kinds, visibility, checks, absence."""

from __future__ import annotations

import dataclasses
import json
import subprocess
import sys

import pytest

from thalamus import meeting as mt

AGENDA = (
    mt.Phase("opening", "each", ask="Say what you found this week."),
    mt.Phase("questions", "exchange", visibility="addressed", rounds=3),
    mt.Phase("picks", "each", visibility="blind", ask='Name one item as body {"pick": "..."}, or decline.'),
    mt.Phase("verdict", "chair", ask='Decide, as body {"go": true or false}.'),
)
MEETING = mt.Meeting(id="mtg-1", members=("ann", "bob"), agenda=AGENDA, room="lab", chair="cy")


def pick_ok(member: str, body: dict) -> str:
    return "" if isinstance(body.get("pick"), str) else "pick must be text"


def verdict_ok(member: str, body: dict) -> str:
    return "" if isinstance(body.get("go"), bool) else "go must be true or false"


CHECKS = {"picks": pick_ok, "verdict": verdict_ok}


def scripted(script: dict, seen: list | None = None):
    """An ask that answers from `script[(member, phase)]`, `script[(member, step, round)]` or
    `script[(member, step)]`
    (a dict, a Reply, a callable of the turn, or an exception to raise)."""
    def ask(turn: mt.Turn) -> mt.Reply:
        if seen is not None:
            seen.append(turn)
        got = script.get((turn.member, turn.phase), script.get((turn.member, turn.step, turn.round),
                                                                script.get((turn.member, turn.step), {})))
        if callable(got):
            got = got(turn)
        if isinstance(got, Exception):
            raise got
        if isinstance(got, mt.Reply):
            return got
        return mt.Reply(state="answered", parsed=got, ref=f"{turn.member}:{turn.step}:{turn.round}")
    return ask


FULL = {
    ("ann", "opening"): {"text": "The parser drops dates before 1970.", "cites": ["scope:ann:claim:1"]},
    ("bob", "opening"): {"text": "Two flaky tests, both in the network layer."},
    ("ann", "exchange", 1): {"requests": [{"need": "Which network calls time out?", "eligibility": "bob"}]},
    ("bob", "exchange", 1): {"offers": [{"to": "ann", "text": "The date bug is in strptime use.", "cites": ["x"]}]},
    ("cy", "control", 1): {"another": True, "reason": "ann's request is open."},
    ("ann", "exchange", 2): {},
    ("bob", "exchange", 2): {"answers": [{"re": "m3", "text": "The DNS lookups.", "cites": ["scope:bob:claim:9"]}]},
    ("cy", "control", 2): {"another": False, "reason": "The request is answered."},
    ("ann", "picks"): {"body": {"pick": "fix dates"}},
    ("bob", "picks"): {"decline": "Nothing worth picking yet."},
    ("cy", "verdict"): {"text": "Ship after the date fix.", "body": {"go": True}},
}


def hold(meeting: mt.Meeting = MEETING, script: dict | None = None, turns: list | None = None, **kw) -> mt.Minutes:
    return mt.conduct(meeting, scripted(FULL if script is None else script, turns),
                      validate=kw.pop("validate", CHECKS), **kw)


def turn_of(turns: list, member: str, step: str, rnd: int | None = None) -> mt.Turn:
    return next(t for t in turns if t.member == member and t.step == step and (rnd is None or t.round == rnd))


def with_phase(meeting: mt.Meeting, name: str, **kw) -> mt.Meeting:
    return dataclasses.replace(meeting, agenda=tuple(dataclasses.replace(p, **kw) if p.name == name else p
                                                     for p in meeting.agenda))


def test_a_meeting_runs_its_agenda_and_keeps_the_minutes():
    turns: list = []
    mins = hold(turns=turns)
    assert [(t.member, t.step, t.round) for t in turns] == [
        ("ann", "each", 0), ("bob", "each", 0),
        ("ann", "exchange", 1), ("bob", "exchange", 1), ("cy", "control", 1),
        ("ann", "exchange", 2), ("bob", "exchange", 2), ("cy", "control", 2),
        ("ann", "each", 0), ("bob", "each", 0), ("cy", "chair", 0)]
    assert mins.rounds == {"questions": 2} and mins.stopped == {"questions": "cy ended it: The request is answered."}
    assert mins.states == {"opening": {"ann": "answered", "bob": "answered"},
                           "picks": {"ann": "answered", "bob": "declined"}, "verdict": {"cy": "answered"}}
    (answer,) = mins.of("answer")
    assert (answer.re, answer.to, answer.cites) == ("m3", "ann", ("scope:bob:claim:9",))
    (verdict,) = mins.of("said", "verdict")
    assert verdict.body == {"go": True} and verdict.check == "ok"
    (declined,) = mins.of("declined")
    assert (declined.sender, declined.text) == ("bob", "Nothing worth picking yet.")
    assert mins.attendance == {"cy": "present", "ann": "present", "bob": "present"} and not mins.ended
    json.dumps(mins.as_dict())


def test_turns_in_one_phase_are_simultaneous():
    turns: list = []
    hold(turns=turns)
    bob_opening = turn_of(turns, "bob", "each", 0)
    assert not any(m.sender == "ann" for m in bob_opening.seen)


def test_the_first_turn_introduces_and_later_turns_carry_only_what_is_new():
    turns: list = []
    hold(turns=turns)
    first, later = turn_of(turns, "ann", "each", 0), turn_of(turns, "ann", "exchange", 1)
    assert first.first and "You are ann, a member of meeting mtg-1 in room lab" in first.text
    assert "cy chairs" in first.text and first.room == "lab" and first.role == "member"
    assert not later.first and "You are ann" not in later.text and "You are ann" in later.standalone
    assert "SAID SINCE YOUR LAST TURN" in later.text and "Two flaky tests" in later.text
    last = turn_of(turns, "ann", "exchange", 2)
    assert "Two flaky tests" not in last.text and "Two flaky tests" in last.standalone


def test_ask_is_put_into_the_turn_exactly_as_written():
    meeting = with_phase(MEETING, "opening", ask='Answer about {this} and {"json": 1}.')
    turns: list = []
    hold(meeting, turns=turns)
    assert 'Answer about {this} and {"json": 1}.' in turn_of(turns, "ann", "each", 0).text


def test_blind_answers_reach_only_their_sender_and_the_chair():
    turns: list = []
    mins = hold(turns=turns)
    (pick,) = mins.of("said", "picks")
    assert pick.audience == ("ann",)
    assert pick.id in {m.id for m in turn_of(turns, "cy", "chair").seen}
    assert "fix dates" not in mins.render("bob") and "fix dates" in mins.render("ann")
    assert "fix dates" in mins.render()


def test_addressed_routes_answers_to_their_asker_and_offers_to_whom_they_name():
    mins = hold()
    (offer,) = mins.of("offer")
    (answer,) = mins.of("answer")
    (request,) = mins.of("request")
    assert offer.audience == ("bob", "ann") and answer.audience == ("bob", "ann") and request.audience is None


def test_a_summarized_each_phase_is_read_through_the_chairs_summary():
    meeting = with_phase(MEETING, "opening", visibility="summarized")
    script = {**FULL, ("cy", "summary", 0): {"text": "Dates and flaky tests.", "cites": ["m1", "m2"]}}
    turns: list = []
    mins = hold(meeting, script, turns)
    (summary,) = mins.of("summary")
    assert summary.audience is None and summary.cites == ("m1", "m2")
    seen = turn_of(turns, "ann", "exchange", 1).seen
    assert "Two flaky tests" not in " ".join(m.text for m in seen) and summary in seen


def test_a_chairless_exchange_runs_to_a_silent_round_or_its_limit():
    agenda = (mt.Phase("talk", "exchange", rounds=3),)
    meeting = mt.Meeting(id="open", members=("ann", "bob"), agenda=agenda)
    loud = {("ann", "exchange"): {"requests": [{"need": "anything?"}]}}
    mins = mt.conduct(meeting, scripted(loud))
    assert mins.stopped == {"talk": "the round limit (3)"} and mins.rounds == {"talk": 3}
    quiet = {("ann", "exchange", 1): {"requests": [{"need": "anything?"}]}}
    mins = mt.conduct(meeting, scripted(quiet))
    assert mins.stopped == {"talk": "nothing was said in round 2"}
    assert mins.attendance == {"ann": "present", "bob": "present"}
    assert "chaired" not in mins.render() and "anything?" in mins.render()


def test_a_chair_turn_may_open_requests_a_later_exchange_answers():
    agenda = (mt.Phase("brief", "chair", ask="Brief the room."), mt.Phase("talk", "exchange"))
    meeting = mt.Meeting(id="m2", members=("ann",), agenda=agenda, chair="cy")
    script = {("cy", "chair"): {"text": "Hello.", "requests": [{"need": "Status of X?"}]},
              ("ann", "exchange"): {"answers": [{"re": "m2", "text": "X is done."}]}}
    mins = mt.conduct(meeting, scripted(script))
    (answer,) = mins.of("answer")
    assert answer.to == "cy" and answer.text == "X is done."


def test_a_check_marks_an_answer_invalid_and_its_sender_reads_why():
    script = {**FULL, ("ann", "picks"): {"body": {"pick": 3}}, ("cy", "verdict"): {"text": "No body."}}
    mins = hold(script=script)
    assert mins.states["picks"]["ann"] == "invalid" and mins.states["verdict"]["cy"] == "invalid"
    (pick,) = mins.of("said", "picks")
    assert pick.check == "pick must be text"
    assert mins.of("said", "verdict")[0].check == "no body"
    assert "check: pick must be text" in mins.render("ann")


def test_a_check_that_raises_fails_the_body_not_the_meeting():
    mins = hold(validate={"picks": lambda m, b: 1 / 0})
    assert mins.states["picks"]["ann"] == "invalid" and "ZeroDivisionError" in mins.of("said", "picks")[0].check
    assert mins.states["verdict"]["cy"] == "answered"


def test_a_decline_keeps_its_whole_reason_and_an_empty_answer_is_declined():
    long = "x" * 1500
    mins = hold(script={**FULL, ("bob", "picks"): {"decline": long}, ("ann", "picks"): {}})
    by = {m.sender: m.text for m in mins.of("declined")}
    assert by == {"bob": long, "ann": "(no answer and no reason)"}


def test_what_is_cut_or_refused_is_noted_on_the_turn():
    script = {**FULL,
              ("ann", "opening"): {"text": "y" * 2500, "mood": "fine", "body": [1]},
              ("bob", "exchange", 1): {"answers": [{"re": "m99", "text": "?"}, "junk"],
                                       "offers": [{"to": "zed", "text": "hi"}]}}
    mins = hold(script=script)
    by = {(t["member"], t["phase"], t["round"]): t["dropped"] for t in mins.turns}
    assert by[("ann", "opening", 0)] == ["unknown key 'mood'", "text: cut at 2000 characters", "body: not an object"]
    assert by[("bob", "questions", 1)] == ["answers[1]: not an object",
                                          "answers[0]: m99 is not a request bob can read",
                                          "offers[0]: 'zed' is not another participant of this meeting"]
    assert len(mins.of("said", "opening")[0].text) == 2000
    assert by[("cy", "verdict", 0)] == []


def test_the_parser_reads_only_the_keys_it_declares():
    read: dict[str, set] = {}

    class Watched(dict):
        step = ""

        def get(self, key, default=None):
            read.setdefault(self.step, set()).add(key)
            return super().get(key, default)

        def __getitem__(self, key):
            read.setdefault(self.step, set()).add(key)
            return super().__getitem__(key)

    def ask(turn):
        base = FULL.get((turn.member, turn.phase), FULL.get((turn.member, turn.step, turn.round),
                                                            FULL.get((turn.member, turn.step), {})))
        if turn.step == "summary":
            base = {"text": "s"}
        w = Watched(base)
        w.step = turn.step
        return mt.Reply(state="answered", parsed=w)

    meeting = with_phase(MEETING, "opening", visibility="summarized")
    mt.conduct(meeting, ask, validate=CHECKS)
    assert set(read) == {"each", "exchange", "control", "chair", "summary"}
    for step, keys in read.items():
        assert keys <= set(mt.READS[step]), (step, keys - set(mt.READS[step]))


def test_an_absent_member_is_named_to_the_room_and_not_asked_again():
    turns: list = []
    mins = hold(script={**FULL, ("ann", "opening"): mt.Reply(state="timeout", reason="killed")}, turns=turns)
    assert [t.step for t in turns if t.member == "ann"] == ["each"]
    assert mins.attendance["ann"] == "absent (timeout at opening: killed)"
    assert any(m.kind == "absent" and m.sender == "ann" for m in turn_of(turns, "bob", "exchange", 1).new)
    assert mins.states["opening"]["ann"] == "timeout" and mins.states["picks"]["ann"] == "absent"


def test_a_transport_that_raises_or_answers_no_object_fails_the_turn_not_the_meeting():
    mins = hold(script={**FULL, ("bob", "opening"): RuntimeError("no result event")})
    assert "RuntimeError: no result event" in mins.attendance["bob"] and mins.states["verdict"]["cy"] == "answered"
    mins = hold(script={**FULL, ("bob", "opening"): mt.Reply(state="answered", parsed=None)})
    assert mins.attendance["bob"].startswith("absent (failed at opening: no JSON object")
    mins = hold(script={**FULL, ("bob", "opening"): mt.Reply(state="declined")})
    assert "the transport returned state 'declined'" in mins.attendance["bob"]


def test_an_absent_chair_ends_the_meeting():
    mins = hold(script={**FULL, ("cy", "control", 1): mt.Reply(state="failed", reason="budget")})
    assert mins.ended == "cy could not take its questions turn (failed: budget)"
    assert "picks" not in mins.states


def test_workers_change_wall_time_only():
    assert hold(workers=4).as_dict() == hold().as_dict()


@pytest.mark.parametrize("change, problem", [
    ({"id": "Bad Id"}, "must match"),
    ({"room": "a/b"}, "room 'a/b' must match"),
    ({"members": ()}, "has no members"),
    ({"members": ("ann", "ann")}, "members repeat"),
    ({"members": ("ann", "cy")}, "cy chairs meeting mtg-1 and cannot also be a member"),
    ({"members": ("room",)}, "names the whole room"),
    ({"agenda": ()}, "has no agenda"),
    ({"agenda": (mt.Phase("a", "each", ask="x"), mt.Phase("a", "each", ask="y"))}, "phase names repeat"),
    ({"agenda": (mt.Phase("a", "report", ask="x"),)}, "unknown speakers"),
    ({"agenda": (mt.Phase("a", "each", ask="x", visibility="secret"),)}, "unknown visibility"),
    ({"agenda": (mt.Phase("a", "each", ask="x", visibility="addressed"),)}, "is not allowed on a each phase"),
    ({"agenda": (mt.Phase("a", "exchange", visibility="blind"),)}, "is not allowed on a exchange phase"),
    ({"agenda": (mt.Phase("a", "chair", ask="x", visibility="blind"),)}, "is not allowed on a chair phase"),
    ({"chair": None, "agenda": (mt.Phase("a", "chair", ask="x"),)}, "a chair phase needs a chair"),
    ({"chair": None, "agenda": (mt.Phase("a", "each", ask="x", visibility="summarized"),)},
     "a summarized phase needs a chair"),
    ({"agenda": (mt.Phase("a", "each"),)}, "must say what it asks"),
    ({"agenda": (mt.Phase("a", "exchange", rounds=11),)}, "rounds must be 1 to 10"),
])
def test_a_meeting_the_module_cannot_hold_is_refused_before_any_turn(change, problem):
    asked: list = []
    with pytest.raises(ValueError, match=problem):
        mt.conduct(dataclasses.replace(MEETING, **change), lambda t: asked.append(t), validate={})
    assert asked == []


def test_a_check_must_name_a_phase_that_has_a_body():
    with pytest.raises(ValueError, match="not in the agenda"):
        hold(validate={"nope": pick_ok})
    with pytest.raises(ValueError, match="an exchange, which has no body"):
        hold(validate={"questions": pick_ok})


def test_importing_the_meeting_loads_no_graph_client():
    out = subprocess.run([sys.executable, "-c", "import sys, thalamus.meeting; "
                          "print(sorted(m for m in sys.modules if m.startswith(('thalamus.substrate', 'gremlin'))))"],
                         capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


def test_every_turn_states_its_speakers_limits_and_the_most_specific_one_wins():
    meeting = dataclasses.replace(
        MEETING, limits=mt.Limits(text=1500, cites=8), speaker_limits={"cy": mt.Limits(text=6000, cites=30)},
        agenda=tuple(dataclasses.replace(p, speaker_limits={"bob": mt.Limits(text=300, cites=2)})
                     if p.name == "picks" else p for p in AGENDA))
    turns: list = []
    hold(meeting, turns=turns)
    said = {(t.member, t.phase): t.text for t in turns}
    assert "within 1500 characters and cite at most 8 records" in said[("ann", "opening")]
    assert "within 300 characters and cite at most 2 records" in said[("bob", "picks")]
    assert "within 1500 characters" in said[("ann", "picks")]
    assert "within 6000 characters and cite at most 30 records" in said[("cy", "verdict")]
    plain: list = []
    hold(turns=plain)
    assert all("within 2000 characters and cite at most 12 records" in t.text for t in plain)


def test_a_speakers_limits_are_what_its_text_is_cut_at():
    meeting = dataclasses.replace(MEETING, speaker_limits={"ann": mt.Limits(text=10, cites=1)})
    script = {**FULL, ("ann", "opening"): {"text": "y" * 50, "cites": ["a", "b", "c"]}}
    mins = hold(meeting, script)
    (opening,) = [m for m in mins.of("said", "opening") if m.sender == "ann"]
    assert opening.text == "y" * 10 and opening.cites == ("a",)
    by = {(t["member"], t["phase"]): t["dropped"] for t in mins.turns}
    assert by[("ann", "opening")] == ["text: cut at 10 characters", "cites: cut at 1 entries"]
    (bob,) = [m for m in mins.of("said", "opening") if m.sender == "bob"]
    assert bob.text == FULL[("bob", "opening")]["text"]


@pytest.mark.parametrize("change, problem", [
    ({"speaker_limits": {"zed": mt.Limits()}}, "speaker_limits names 'zed'"),
    ({"limits": mt.Limits(text=0)}, "limits need text of at least 1"),
    ({"agenda": (mt.Phase("a", "each", ask="x", limits=mt.Limits(cites=-1)),)}, "phase a: limits need"),
])
def test_limits_that_name_no_one_or_nothing_are_refused(change, problem):
    with pytest.raises(ValueError, match=problem):
        mt.conduct(dataclasses.replace(MEETING, **change), lambda t: None, validate={})
