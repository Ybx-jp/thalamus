"""The meeting protocol: a declared agenda, synchronous turns, visibility, absence."""

from __future__ import annotations

import dataclasses
import subprocess
import sys

import pytest

from thalamus import meeting as mt

BID_FORM = 'An item is {"job": "...", "change": "..."}.'
AGENDA = (mt.Phase("standup", "report"), mt.Phase("status", "address"),
          mt.Phase("exchange", "exchange", rounds=3),
          mt.Phase("bids", "submit", form=BID_FORM),
          mt.Phase("decision", "decide", form='Answer {"summary": "...", "adopted": [...]}.'),
          mt.Phase("close", "respond"))
MEETING = mt.Meeting(id="mtg-1", manager="boss", members=("ann", "bob"), agenda=AGENDA)


def with_phase(name: str, **kw) -> mt.Meeting:
    return dataclasses.replace(MEETING, agenda=tuple(dataclasses.replace(p, **kw) if p.name == name else p
                                                     for p in AGENDA))


def scripted(script: dict, seen: list | None = None):
    """An ask that answers from `script[(member, step, round)]` or `script[(member, step)]`
    (a dict, a Reply, a callable of the turn, or an exception to raise)."""
    def ask(turn: mt.Turn) -> mt.Reply:
        if seen is not None:
            seen.append(turn)
        got = script.get((turn.member, turn.step, turn.round), script.get((turn.member, turn.step), {}))
        if callable(got):
            got = got(turn)
        if isinstance(got, Exception):
            raise got
        if isinstance(got, mt.Reply):
            return got
        return mt.Reply(state="answered", parsed=got, ref=f"{turn.member}:{turn.step}:{turn.round}")
    return ask


FULL = {
    ("ann", "report"): {"report": "Roles review ran twice; all three findings rated not useful."},
    ("bob", "report"): {"report": "Logged two new projects in the experience library."},
    ("boss", "address"): {"status": "Search is paused until spring.", "updates": ["Paternity leave starts soon."],
                          "requests": [{"need": "How has the profile changed since October?", "eligibility": "bob"}]},
    ("ann", "exchange", 1): {"requests": [{"need": "Which new skills did the operator use?"}]},
    ("bob", "exchange", 1): {"answers": [{"re": "m5", "text": "Two agent-platform projects added.",
                                          "cites": ["scope:bob:session:1"]}],
                             "offers": [{"to": "ann", "text": "Profile now leans to eval tooling."}]},
    ("boss", "control", 1): {"another": True, "reason": "ann's request is open."},
    ("ann", "exchange", 2): {},
    ("bob", "exchange", 2): {"answers": [{"re": "m6", "text": "Gremlin and pytest-xdist.", "cites": ["x"]}]},
    ("boss", "control", 2): {"another": False, "reason": "Both requests are answered."},
    ("ann", "submit"): {"items": [{"job": "roles", "change": "report changes only"}, {"job": "nope"}]},
    ("bob", "submit"): {"items": [], "decline": "Nothing to change."},
    ("boss", "decide"): {"summary": "Adopted ann's bid.", "adopted": ["roles"]},
    ("ann", "respond"): {"response": None},
    ("bob", "respond"): {"response": "The library job should have been reviewed too."},
}


def validate(phase, member, item):
    return "" if item.get("change") else "an item needs a change"


def hold(meeting=MEETING, script=FULL, turns=None, **kw):
    return mt.conduct(meeting, scripted(script, turns), validate=validate, **kw)


def turn_of(turns, member, step, rnd=None):
    return next(t for t in turns if t.member == member and t.step == step and (rnd is None or t.round == rnd))


def test_a_meeting_runs_its_declared_agenda_in_order_and_keeps_its_minutes():
    turns: list = []
    mins = hold(turns=turns)
    assert [(t.member, t.phase, t.step, t.round) for t in turns] == [
        ("ann", "standup", "report", 0), ("bob", "standup", "report", 0), ("boss", "status", "address", 0),
        ("ann", "exchange", "exchange", 1), ("bob", "exchange", "exchange", 1), ("boss", "exchange", "control", 1),
        ("ann", "exchange", "exchange", 2), ("bob", "exchange", "exchange", 2), ("boss", "exchange", "control", 2),
        ("ann", "bids", "submit", 0), ("bob", "bids", "submit", 0), ("boss", "decision", "decide", 0),
        ("ann", "close", "respond", 0), ("bob", "close", "respond", 0)]
    assert mins.rounds == {"exchange": 2} and mins.stopped == {"exchange": "boss ended it: Both requests are answered."}
    assert mins.states == {"bids": {"ann": "submitted", "bob": "decline"}}
    assert [m.body["check"] for m in mins.of("submission")] == ["ok", "an item needs a change"]
    assert mins.decision() == {"summary": "Adopted ann's bid.", "adopted": ["roles"]}
    (response,) = mins.of("response")
    assert response.sender == "bob" and response.to == "boss"
    assert mins.turns[0]["ref"] == "ann:report:0"
    assert turn_of(turns, "ann", "report").text.startswith("You are ann, a member of boss's meeting")
    assert "BIDS. Submit to boss" in turn_of(turns, "ann", "submit").text and BID_FORM in turn_of(turns, "ann", "submit").text


def test_an_agenda_is_what_the_meeting_declares():
    short = dataclasses.replace(MEETING, agenda=(mt.Phase("asks", "exchange", rounds=1),
                                                 mt.Phase("call", "decide", form="Answer {}.",
                                                          instructions="Pick one thing to do next.")))
    turns: list = []
    script = {("ann", "exchange"): {"requests": [{"need": "x"}]}, ("boss", "decide"): {"summary": "Done."}}
    mins = hold(short, script, turns)
    assert [(t.member, t.step) for t in turns] == [("ann", "exchange"), ("bob", "exchange"), ("boss", "decide")]
    assert mins.stopped == {"asks": "the round limit (1)"}
    assert turn_of(turns, "boss", "decide").text.startswith("You are boss, chairing") and \
        "CALL. Pick one thing to do next. Answer {}." in turn_of(turns, "boss", "decide").text


def test_an_agenda_it_cannot_run_is_refused():
    for agenda, match in (((mt.Phase("x", "vote"),), "unknown kind"),
                          ((mt.Phase("x", "report", visibility="secret"),), "unknown visibility"),
                          ((mt.Phase("x", "submit"),), "must say what its answer contains"),
                          ((mt.Phase("x", "exchange", rounds=0),), "rounds must be"),
                          ((mt.Phase("x", "report"), mt.Phase("x", "report")), "repeat"),
                          ((), "no agenda")):
        with pytest.raises(ValueError, match=match):
            hold(dataclasses.replace(MEETING, agenda=agenda), {})
    with pytest.raises(ValueError, match="cannot also be a member"):
        hold(dataclasses.replace(MEETING, members=("boss",)), {})


def test_turns_are_synchronous_so_order_within_a_round_cannot_matter():
    turns: list = []
    hold(turns=turns)
    assert not [m for m in turn_of(turns, "bob", "exchange", 1).seen if m.round == 1]
    assert {m.sender for m in turn_of(turns, "ann", "exchange", 2).new} >= {"bob", "boss"}
    one = hold()
    many = hold(workers=4)
    assert [(m.sender, m.kind, m.text) for m in one.messages] == [(m.sender, m.kind, m.text) for m in many.messages]


def test_full_visibility_shows_every_member_everything_said():
    turns: list = []
    hold(turns=turns)
    seen = {(m.sender, m.kind) for m in turn_of(turns, "ann", "exchange", 2).seen}
    assert ("bob", "answer") in seen and ("bob", "offer") in seen and ("bob", "report") in seen


def test_blind_visibility_shows_a_member_only_what_it_said():
    turns: list = []
    mins = hold(turns=turns)                                     # bids are blind by default
    assert not [m for m in turn_of(turns, "bob", "respond").seen if m.kind == "submission"]
    assert len([m for m in turn_of(turns, "boss", "decide").seen if m.kind == "submission"]) == 2
    turns = []
    hold(with_phase("standup", visibility="blind"), turns=turns)
    assert [m.sender for m in turn_of(turns, "ann", "exchange", 1).seen if m.kind == "report"] == ["ann"]
    assert '"check": "ok"' in mins.render() and '"check": "ok"' not in mins.render("bob")


def test_addressed_visibility_routes_an_answer_to_its_asker_and_an_offer_to_its_addressee():
    turns: list = []
    script = {**FULL, ("ann", "exchange", 1): {"requests": [{"need": "Which skills?"}],
                                                "offers": [{"to": "bob", "text": "For bob only."}]}}
    mins = hold(with_phase("exchange", visibility="addressed"), script, turns)
    ann = {(m.sender, m.kind, m.text) for m in turn_of(turns, "ann", "exchange", 2).seen}
    bob = {(m.sender, m.kind, m.text) for m in turn_of(turns, "bob", "exchange", 2).seen}
    assert ("bob", "offer", "Profile now leans to eval tooling.") in ann
    assert ("bob", "answer", "Two agent-platform projects added.") not in ann     # answered boss, not ann
    assert ("ann", "request", "Which skills?") in bob and ("ann", "offer", "For bob only.") in bob
    assert ("ann", "offer", "For bob only.") in {(m.sender, m.kind, m.text) for m in mins.messages}


def test_summarized_visibility_gives_the_room_the_managers_summary_instead():
    turns: list = []
    script = {**FULL, ("boss", "summary", 1): {"summary": "bob says the profile now leans to eval tooling; "
                                                          "ann asked which skills (m6).", "cites": ["scope:bob:session:1"]},
              ("boss", "summary", 2): {"summary": "bob answered m6."}}
    mins = hold(with_phase("exchange", visibility="summarized"), script, turns)
    ann2 = turn_of(turns, "ann", "exchange", 2)
    assert [m.kind for m in ann2.new if m.sender == "bob"] == []
    assert any(m.kind == "summary" and "eval tooling" in m.text for m in ann2.new)
    assert [t.step for t in turns if t.member == "boss" and t.phase == "exchange"] == [
        "summary", "control", "summary", "control"]
    assert len(turn_of(turns, "boss", "summary", 1).new) >= 3          # the manager reads the round itself
    assert any(m.kind == "answer" and m.re == "m6" for m in mins.messages)   # answered from the summary's id
    assert "SUMMARY of EXCHANGE, round 1." in turn_of(turns, "boss", "summary", 1).text


def test_the_round_limit_holds_whatever_the_manager_asks():
    script = {("ann", "exchange"): {"offers": [{"to": "bob", "text": "again"}]},
              ("boss", "control"): {"another": True, "reason": "more"}, **{k: v for k, v in FULL.items()
                                                                          if k[1] not in ("exchange", "control")}}
    mins = hold(with_phase("exchange", rounds=2), script)
    assert mins.rounds == {"exchange": 2} and mins.stopped == {"exchange": "the round limit (2)"}


def test_a_round_in_which_no_one_says_anything_ends_the_exchange_without_asking_the_manager():
    turns: list = []
    mins = hold(script={k: v for k, v in FULL.items() if k[1] not in ("exchange", "control")}, turns=turns)
    assert mins.stopped == {"exchange": "nothing was said in round 1"}
    assert not [t for t in turns if t.step == "control"]


def test_an_answer_must_name_a_request_it_may_read_and_an_offer_a_participant():
    script = {**FULL, ("bob", "exchange", 1): {"answers": [{"re": "m99", "text": "To nothing."}],
                                                "offers": [{"to": "stranger", "text": "To the room instead."}]}}
    mins = hold(script=script)
    assert not [m for m in mins.messages if m.re == "m99"]
    (offer,) = mins.of("offer")
    assert offer.to == mt.ROOM


def test_an_absent_member_is_named_to_the_room_and_not_asked_again():
    turns: list = []
    mins = hold(script={**FULL, ("ann", "report"): mt.Reply(state="timeout", reason="killed_timeout")}, turns=turns)
    assert [t.step for t in turns if t.member == "ann"] == ["report"]
    assert mins.attendance["ann"].startswith("absent (timeout at standup")
    assert any(m.kind == "absent" and m.sender == "ann" for m in turn_of(turns, "boss", "address").new)
    assert mins.states["bids"]["ann"] == "absent" and mins.decision() is not None


def test_a_transport_that_raises_or_answers_no_object_fails_the_turn_not_the_meeting():
    mins = hold(script={**FULL, ("bob", "report"): RuntimeError("no result event")})
    assert "RuntimeError: no result event" in mins.attendance["bob"] and mins.decision() is not None
    mins = hold(script={**FULL, ("bob", "report"): mt.Reply(state="answered", parsed=None, text="hello")})
    assert mins.attendance["bob"].startswith("absent (failed at standup: no JSON object")


def test_an_absent_manager_ends_the_meeting():
    mins = hold(script={**FULL, ("boss", "address"): mt.Reply(state="failed", reason="budget")})
    assert mins.ended == "boss could not take its status turn (failed: budget)"
    assert mins.decision() is None and not mins.of("submission")


def test_the_minutes_render_as_each_participant_may_read_them():
    mins = hold()
    assert "task: send this information: How has the profile changed" in mins.render("bob")
    assert mins.as_dict()["states"] == {"bids": {"ann": "submitted", "bob": "decline"}}


def test_importing_the_meeting_loads_no_graph_client():
    out = subprocess.run([sys.executable, "-c", "import sys, thalamus.meeting; "
                          "print(sorted(m for m in sys.modules if m.startswith(('thalamus.substrate', 'gremlin'))))"],
                         capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"
