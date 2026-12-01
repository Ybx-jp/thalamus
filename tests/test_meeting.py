"""The meeting protocol: agenda order, synchronous rounds, who sees what, absence."""

from __future__ import annotations

import subprocess
import sys

import pytest

from thalamus import meeting as mt

MEETING = mt.Meeting(id="mtg-1", manager="boss", members=("ann", "bob"),
                     bids='A bid is {"job": "...", "change": "..."}.',
                     decision='Answer {"summary": "...", "adopted": [...]}.')


def scripted(script: dict, seen: list | None = None):
    """An ask that answers from `script[(member, phase)]` (a dict, a callable of the turn,
    or an exception to raise), and records every turn it was put."""
    def ask(turn: mt.Turn) -> mt.Reply:
        if seen is not None:
            seen.append(turn)
        got = script.get((turn.member, turn.phase, turn.round), script.get((turn.member, turn.phase), {}))
        if callable(got):
            got = got(turn)
        if isinstance(got, Exception):
            raise got
        if isinstance(got, mt.Reply):
            return got
        return mt.Reply(state="answered", parsed=got, ref=f"{turn.member}:{turn.phase}:{turn.round}")
    return ask


FULL = {
    ("ann", "standup"): {"standup": "Roles review ran twice; all three findings rated not useful."},
    ("bob", "standup"): {"standup": "Logged two new projects in the experience library."},
    ("boss", "status"): {"status": "Search is paused until spring.", "updates": ["Paternity leave starts soon."],
                         "requests": [{"need": "How has the profile changed since October?", "eligibility": "bob"}]},
    ("ann", "exchange", 1): {"requests": [{"need": "Which new skills did the operator use?"}]},
    ("bob", "exchange", 1): {"answers": [{"re": "m5", "text": "Two agent-platform projects added.",
                                          "cites": ["scope:bob:session:1"]}],
                             "offers": [{"to": "ann", "text": "Profile now leans to eval tooling."}]},
    ("boss", "exchange", 1): {"another": True, "reason": "ann's request is open."},
    ("ann", "exchange", 2): {},
    ("bob", "exchange", 2): {"answers": [{"re": "m6", "text": "Gremlin and pytest-xdist.", "cites": ["x"]}]},
    ("boss", "exchange", 2): {"another": False, "reason": "Both requests are answered."},
    ("ann", "bids"): {"bids": [{"job": "roles", "change": "report changes only"}, {"job": "nope"}]},
    ("bob", "bids"): {"bids": [], "decline": "Nothing to change."},
    ("boss", "decision"): {"summary": "Adopted ann's bid.", "adopted": ["roles"]},
    ("ann", "close"): {"dissent": None},
    ("bob", "close"): {"dissent": "The library job should have been reviewed too."},
}


def validate(member, bid):
    return "" if bid.get("change") else "a bid needs a change"


def test_a_meeting_runs_every_phase_in_order_and_keeps_its_minutes():
    turns: list = []
    mins = mt.conduct(MEETING, scripted(FULL, turns), validate_bid=validate)
    assert [(t.member, t.phase, t.round) for t in turns] == [
        ("ann", "standup", 0), ("bob", "standup", 0), ("boss", "status", 0),
        ("ann", "exchange", 1), ("bob", "exchange", 1), ("boss", "exchange", 1),
        ("ann", "exchange", 2), ("bob", "exchange", 2), ("boss", "exchange", 2),
        ("ann", "bids", 0), ("bob", "bids", 0), ("boss", "decision", 0), ("ann", "close", 0), ("bob", "close", 0)]
    kinds = [(m.sender, m.kind) for m in mins.messages]
    assert ("bob", "answer") in kinds and ("bob", "offer") in kinds and ("boss", "control") in kinds
    assert mins.rounds == 2 and mins.stopped == "boss ended it: Both requests are answered."
    assert mins.bid_states == {"ann": "bid", "bob": "decline"}
    checks = [m.body["check"] for m in mins.of("bid")]
    assert checks == ["ok", "a bid needs a change"]
    assert mins.decision() == {"summary": "Adopted ann's bid.", "adopted": ["roles"]}
    (dissent,) = mins.of("dissent")
    assert dissent.sender == "bob" and dissent.to == "boss"
    assert mins.turns[0]["ref"] == "ann:standup:0"


def test_an_answer_must_name_an_open_request_and_an_offer_a_participant():
    script = {**FULL, ("bob", "exchange", 1): {
        "answers": [{"re": "m99", "text": "To nothing."}],
        "offers": [{"to": "stranger", "text": "To the room instead."}]}}
    mins = mt.conduct(MEETING, scripted(script), validate_bid=validate)
    assert not [m for m in mins.messages if m.re == "m99"]
    (offer,) = mins.of("offer")
    assert offer.to == mt.ROOM


def test_rounds_are_synchronous_so_order_within_a_round_cannot_matter():
    turns: list = []
    mt.conduct(MEETING, scripted(FULL, turns), validate_bid=validate)
    bob_round_1 = next(t for t in turns if (t.member, t.phase, t.round) == ("bob", "exchange", 1))
    assert not [m for m in bob_round_1.seen if m.round == 1]          # ann's round-1 request is not yet in it
    ann_round_2 = next(t for t in turns if (t.member, t.phase, t.round) == ("ann", "exchange", 2))
    assert {m.sender for m in ann_round_2.new} >= {"bob", "boss"}     # everything since ann's last turn


def test_a_bid_is_seen_by_its_member_and_the_manager_and_no_one_else():
    turns: list = []
    mt.conduct(MEETING, scripted(FULL, turns), validate_bid=validate)
    bob_close = next(t for t in turns if (t.member, t.phase) == ("bob", "close"))
    assert not [m for m in bob_close.seen if m.kind == "bid"]
    decision = next(t for t in turns if t.phase == "decision")
    assert len([m for m in decision.seen if m.kind == "bid"]) == 2
    assert "BIDS" in next(t for t in turns if (t.member, t.phase) == ("ann", "bids")).text


def test_the_round_limit_holds_whatever_the_manager_asks():
    script = {**FULL, ("boss", "exchange"): {"another": True, "reason": "more"},
              ("ann", "exchange"): {"offers": [{"to": "bob", "text": "again"}]}}
    script = {k: v for k, v in script.items() if k[1] != "exchange" or len(k) == 2}
    mins = mt.conduct(mt.Meeting(**{**MEETING.__dict__, "max_rounds": 2}), scripted(script), validate_bid=validate)
    assert mins.rounds == 2 and mins.stopped == "the round limit (2)"


def test_a_round_in_which_no_one_says_anything_ends_the_exchange_without_asking_the_manager():
    script = {k: v for k, v in FULL.items() if k[1] != "exchange"}
    turns: list = []
    mins = mt.conduct(MEETING, scripted(script, turns), validate_bid=validate)
    assert mins.rounds == 1 and mins.stopped == "nothing was said in round 1"
    assert not [t for t in turns if (t.member, t.phase) == ("boss", "exchange")]


def test_the_manager_ends_the_exchange_with_its_reason():
    script = {**FULL, ("boss", "exchange", 1): {"another": False, "reason": "enough"}}
    mins = mt.conduct(MEETING, scripted(script), validate_bid=validate)
    assert mins.rounds == 1 and mins.stopped == "boss ended it: enough"


def test_an_absent_member_is_named_to_the_room_and_not_asked_again():
    script = {**FULL, ("ann", "standup"): mt.Reply(state="timeout", reason="killed_timeout")}
    turns: list = []
    mins = mt.conduct(MEETING, scripted(script, turns), validate_bid=validate)
    assert [t.phase for t in turns if t.member == "ann"] == ["standup"]
    assert mins.attendance["ann"].startswith("absent (timeout at standup")
    status = next(t for t in turns if t.phase == "status")
    assert any(m.kind == "absent" and m.sender == "ann" for m in status.new)
    assert mins.decision() is not None


def test_a_transport_that_raises_fails_the_turn_not_the_meeting():
    script = {**FULL, ("bob", "standup"): RuntimeError("no result event")}
    mins = mt.conduct(MEETING, scripted(script), validate_bid=validate)
    assert "RuntimeError: no result event" in mins.attendance["bob"]
    assert mins.decision() is not None


def test_an_answer_that_is_not_an_object_fails_the_turn():
    script = {**FULL, ("bob", "standup"): mt.Reply(state="answered", parsed=None, text="hello")}
    mins = mt.conduct(MEETING, scripted(script), validate_bid=validate)
    assert mins.attendance["bob"].startswith("absent (failed at standup: no JSON object")


def test_a_manager_without_a_status_ends_the_meeting():
    script = {**FULL, ("boss", "status"): mt.Reply(state="failed", reason="budget")}
    mins = mt.conduct(MEETING, scripted(script), validate_bid=validate)
    assert mins.stopped == "boss could not give its status (failed: budget)"
    assert mins.decision() is None and not mins.of("bid")


def test_running_a_phase_in_parallel_changes_nothing_but_wall_time():
    one = mt.conduct(MEETING, scripted(FULL), validate_bid=validate)
    many = mt.conduct(MEETING, scripted(FULL), validate_bid=validate, workers=4)
    assert [(m.sender, m.kind, m.text) for m in one.messages] == [(m.sender, m.kind, m.text) for m in many.messages]


def test_a_meeting_must_say_what_a_bid_and_a_decision_are():
    with pytest.raises(ValueError, match="bid and a decision"):
        mt.conduct(mt.Meeting(id="x", manager="boss", members=("ann",), bids="", decision="d"), scripted({}))
    with pytest.raises(ValueError, match="cannot also be a member"):
        mt.conduct(mt.Meeting(id="x", manager="boss", members=("boss",), bids="b", decision="d"), scripted({}))


def test_the_minutes_render_as_each_participant_may_see_them():
    mins = mt.conduct(MEETING, scripted(FULL), validate_bid=validate)
    assert '"check": "ok"' in mins.render() and '"check": "ok"' not in mins.render("bob")
    assert "task: send this information: How has the profile changed" in mins.render("bob")
    assert mins.as_dict()["bid_states"] == {"ann": "bid", "bob": "decline"}


def test_importing_the_meeting_loads_no_graph_client():
    out = subprocess.run([sys.executable, "-c", "import sys, thalamus.meeting; "
                          "print(sorted(m for m in sys.modules if m.startswith(('thalamus.substrate', 'gremlin'))))"],
                         capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"
