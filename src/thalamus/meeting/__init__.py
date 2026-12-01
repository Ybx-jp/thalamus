"""A meeting: a manager and the scopes that report to it, held over Contract Net.

A meeting is how a manager and its reports exchange what each one's memory holds, so
that each sees more of the work than its own scope does. The point is the exchange: a
member that only answers the manager, and never hears another member, has held an
independent run with extra steps.

## The agenda

Phases run in this order, and every phase is a set of turns, one per participant:

1. **standup** — each member reports on its work since the last meeting: what ran,
   what it made of it, what it is watching.
2. **status** — the manager gives its own status and tells the members what has
   changed that they should know: the operator's intent, events, priorities. This is
   not aimed at this meeting's bids. It lands in each member's distilled memory, and
   keeps the members aligned over time through recall. The manager may open the
   exchange with requests of its own.
3. **exchange** — Contract Net's dynamic distribution of information (Smith 1980,
   §V): a member announces a request for information to the whole room, a member that
   holds it answers, and a member may offer what it knows to a member whose work it
   bears on. Rounds are synchronous: in a round every member sees what was said up to
   the end of the round before, so the order members are asked in within a round
   cannot matter. After each round the manager decides whether to hold another, up to
   the meeting's `max_rounds`, which only this module enforces; a round in which no one
   said anything ends the exchange without asking.
4. **bids** — each member bids changes to its own work, or declines. A bid is checked
   by the caller's `validate_bid`, and goes to the manager alone.
5. **decision** — the manager decides, with every bid and its check before it.
6. **close** — each member hears the decision and may dissent. Dissent is recorded, so
   a point a member carried cannot be dropped at the fan-in without a trace.

What a bid and a decision contain is the application's (`Meeting.bids`,
`Meeting.decision`); every other phase's form is this module's.

## Transport

This module runs the agenda and keeps the minutes; it launches nothing. A transport
supplies one callable, `ask(turn) -> Reply`, which puts a turn to one participant and
returns what came back: a headless runner launching the member's session per turn, or a
console delivering into a live window. `Turn.text` is the whole of what this module
says on the turn; a transport whose participant keeps no context between turns renders
`Turn.seen` instead of `Turn.new`, and a transport adds its own opening (what the
meeting is about) to a participant's first turn.

A reply is in one of four states: `answered`, `declined`, `timeout` or `failed`. A
participant that times out or fails is absent from then on, and the room is told; the
meeting goes on without it. A manager that is absent ends the meeting.

## Minutes

`conduct` returns the minutes as data: every message in order, every turn with its
state and the transport's reference for it, who attended, and why the exchange
stopped. Writing them anywhere is the caller's.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field

PHASES = ("standup", "status", "exchange", "bids", "decision", "close")
STATES = ("answered", "declined", "timeout", "failed")
ABSENT = ("timeout", "failed")
ROOM = "room"
MAX_ROUNDS = 3
TEXT_CAP = 2000
CITES_CAP = 12


@dataclass(frozen=True)
class Meeting:
    """One meeting: who chairs it, who attends, and the application's two forms."""

    id: str
    manager: str
    members: tuple[str, ...]
    bids: str
    decision: str
    max_rounds: int = MAX_ROUNDS
    kind: str = "retrospective"
    transport: str = ""


@dataclass(frozen=True)
class Message:
    """One thing said in the meeting. `to` is who it is for (`room`, or a participant);
    everything said is in the minutes every participant reads, except a bid, which is
    between its member and the manager."""

    id: str
    phase: str
    round: int
    sender: str
    kind: str
    text: str
    to: str = ROOM
    re: str = ""
    cites: tuple[str, ...] = ()
    body: dict | None = None

    def visible_to(self, scope: str, manager: str) -> bool:
        if self.kind == "bid":
            return scope in (self.sender, manager)
        return True


@dataclass(frozen=True)
class Turn:
    """One turn put to one participant. `new` is what was said that it has not seen;
    `seen` is everything it may see, in order, `new` included."""

    meeting: str
    phase: str
    round: int
    member: str
    role: str
    first: bool
    text: str
    new: tuple[Message, ...]
    seen: tuple[Message, ...]


@dataclass(frozen=True)
class Reply:
    """What a turn came back with. `parsed` is the JSON object the participant answered
    with; a transport that could not read one returns `failed` with the reason."""

    state: str
    parsed: dict | None = None
    text: str = ""
    reason: str = ""
    ref: str = ""


Ask = Callable[[Turn], Reply]
ValidateBid = Callable[[str, dict], str]


@dataclass
class Minutes:
    meeting: Meeting
    messages: list[Message] = field(default_factory=list)
    turns: list[dict] = field(default_factory=list)
    attendance: dict[str, str] = field(default_factory=dict)
    bid_states: dict[str, str] = field(default_factory=dict)
    rounds: int = 0
    stopped: str = ""

    def of(self, kind: str) -> list[Message]:
        return [m for m in self.messages if m.kind == kind]

    def decision(self) -> dict | None:
        found = self.of("decision")
        return found[-1].body if found else None

    def render(self, scope: str | None = None) -> str:
        """The minutes as text, as `scope` may see them (the manager's view when None)."""
        viewer = scope or self.meeting.manager
        lines = [f"Meeting {self.meeting.id}, chaired by {self.meeting.manager}. Attendance: "
                 + ", ".join(f"{s} {a}" for s, a in self.attendance.items()) + "."]
        if self.stopped:
            lines.append(f"The exchange ran {self.rounds} round(s) and stopped: {self.stopped}.")
        lines += [render_message(m) for m in self.messages if m.visible_to(viewer, self.meeting.manager)]
        return "\n\n".join(lines)

    def as_dict(self) -> dict:
        return {"meeting": asdict(self.meeting), "messages": [asdict(m) for m in self.messages],
                "turns": self.turns, "attendance": self.attendance, "bid_states": self.bid_states,
                "rounds": self.rounds, "stopped": self.stopped}


def render_message(m: Message) -> str:
    """One message as a reader sees it: who said it, what kind, and what it rests on."""
    head = f"[{m.id}] {m.sender} · {m.kind}" + (f" → {m.to}" if m.to != ROOM else "") \
        + (f" · round {m.round}" if m.round else "") + (f" · answers {m.re}" if m.re else "")
    if m.kind == "request":
        body = (f"task: send this information: {m.text}\n"
                f"eligibility: {(m.body or {}).get('eligibility') or 'anyone in the room who holds it'}\n"
                "bid: an answer, citing the memory records it rests on\n"
                f"expires: the end of round {m.round + 1}")
    elif m.kind in ("bid", "decision") and m.body is not None:
        body = (m.text + "\n" if m.text else "") + json.dumps(m.body, indent=1, ensure_ascii=False)
    else:
        body = m.text
    cites = f"\nrests on: {', '.join(m.cites)}" if m.cites else ""
    return f"{head}\n{body}{cites}"


# --- what each phase asks -----------------------------------------------------------------

_LISTS = ('Each list may be empty. `cites` names the memory records (their ids) or job data the '
          'text rests on; say nothing you cannot support.')

INSTRUCTIONS = {
    "standup": (
        "STANDUP. Report on your work since the last meeting: what ran, what you made of it, and "
        "what you are watching. The facts are in your opening; say what you make of them, in a few "
        'sentences. Answer with one JSON object: {"standup": "..."}'),
    "status": (
        "STATUS. You have heard every member's standup. Give your own status, and tell the members "
        "what has changed that they should know: the operator's intent, events, shifted priorities. "
        "This is not about this meeting's bids; it is what each member should remember. You may "
        "open the exchange by asking the room for information you need. Answer with one JSON object: "
        '{"status": "...", "updates": ["..."], "requests": [{"need": "...", "eligibility": "who could know it"}]} '
        + _LISTS),
    "exchange": (
        "EXCHANGE, round {round} of at most {max_rounds}. Other members may know things that bear on "
        "your work, and you may know things that bear on theirs. Answer the open requests you can "
        "serve from your own memory or your work's data; offer a member information it has not asked "
        "for when it bears on its work; and announce requests for what you need. Answer with one JSON "
        'object: {{"answers": [{{"re": "<request id>", "text": "...", "cites": ["..."]}}], '
        '"offers": [{{"to": "<scope>", "text": "...", "cites": ["..."]}}], '
        '"requests": [{{"need": "...", "eligibility": "who could know it"}}]}} ' + _LISTS),
    "control": (
        "Round {round} of the exchange has ended (at most {max_rounds}). Decide whether to hold "
        "another: hold one when a request is open that a member could answer, or when an answer "
        "raised a question worth asking. You may answer requests and announce your own. Answer with "
        'one JSON object: {{"another": true or false, "reason": "...", '
        '"answers": [{{"re": "<request id>", "text": "...", "cites": ["..."]}}], '
        '"requests": [{{"need": "...", "eligibility": "who could know it"}}]}} ' + _LISTS),
    "bids": (
        "BIDS. Bid changes to your own work, using what the meeting brought out, or decline. A bid "
        "goes to {manager} alone. {form} Answer with one JSON object: "
        '{{"bids": [...], "decline": "<when you bid nothing: why>"}}'),
    "decision": "DECISION. Every bid and its check is in the minutes. {form}",
    "close": (
        "CLOSE. {manager} has decided; the decision is above. If you disagree with what became of "
        "your bid, or of a point you raised, say so: dissent is recorded, and the manager reads it "
        'at the next meeting. Answer with one JSON object: {{"dissent": "..."}}, or '
        '{{"dissent": null}} when you have none.'),
}


def _text(v, cap: int = TEXT_CAP) -> str:
    return str(v).strip()[:cap] if isinstance(v, (str, int, float)) else ""


def _cites(v) -> tuple[str, ...]:
    return tuple(_text(c, 200) for c in (v if isinstance(v, list) else []) if _text(c, 200))[:CITES_CAP]


def _items(parsed: dict, key: str) -> list[dict]:
    v = parsed.get(key)
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


class _Room:
    def __init__(self, meeting: Meeting, ask: Ask, workers: int):
        self.meeting, self.ask, self.workers = meeting, ask, max(1, workers)
        self.minutes = Minutes(meeting, attendance={s: "present" for s in (meeting.manager, *meeting.members)})
        self.read: dict[str, int] = {}

    def present(self) -> list[str]:
        return [m for m in self.meeting.members if self.minutes.attendance[m] == "present"]

    def say(self, phase: str, rnd: int, sender: str, kind: str, text: str, **kw) -> Message:
        m = Message(id=f"m{len(self.minutes.messages) + 1}", phase=phase, round=rnd, sender=sender, kind=kind,
                    text=text, **kw)
        self.minutes.messages.append(m)
        return m

    def turn(self, who: str, phase: str, rnd: int, instructions: str) -> Turn:
        mgr = self.meeting.manager
        visible = tuple(m for m in self.minutes.messages if m.visible_to(who, mgr))
        start = self.read.get(who, -1)
        first = start < 0
        new = tuple(m for m in visible if int(m.id[1:]) > start)
        intro = ""
        if first:
            others = [s for s in (mgr, *self.meeting.members) if s != who]
            intro = (f"You are {who}, {'chairing' if who == mgr else 'a member of'} {mgr}'s meeting "
                     f"(meeting {self.meeting.id}) with {', '.join(others)}.\n\n")
        said = ("\n\nSAID SINCE YOUR LAST TURN:\n\n" + "\n\n".join(render_message(m) for m in new)) if new else ""
        return Turn(meeting=self.meeting.id, phase=phase, round=rnd, member=who,
                    role="manager" if who == mgr else "member", first=first,
                    text=intro + instructions + said, new=new, seen=visible)

    def put(self, turns: list[Turn]) -> list[tuple[Turn, Reply, dict]]:
        """Ask every turn; none sees another's reply, whatever order they run in."""
        mark = len(self.minutes.messages)

        def one(t: Turn) -> Reply:
            try:
                r = self.ask(t)
            except Exception as e:   # a transport's failure is the turn's state, not the meeting's
                r = Reply(state="failed", reason=f"{type(e).__name__}: {e}"[:400])
            if r.state not in STATES:
                r = Reply(state="failed", reason=f"the transport returned state {r.state!r}", ref=r.ref)
            if r.state in ("answered", "declined") and not isinstance(r.parsed, dict):
                r = Reply(state="failed", reason=r.reason or "no JSON object in the answer", text=r.text, ref=r.ref)
            return r

        if self.workers > 1 and len(turns) > 1:
            with ThreadPoolExecutor(max_workers=min(self.workers, len(turns))) as pool:
                replies = list(pool.map(one, turns))
        else:
            replies = [one(t) for t in turns]
        out = []
        for t, r in zip(turns, replies):
            self.read[t.member] = mark
            self.minutes.turns.append({"phase": t.phase, "round": t.round, "member": t.member,
                                       "state": r.state, "reason": r.reason, "ref": r.ref})
            if r.state in ABSENT:
                self.minutes.attendance[t.member] = f"absent ({r.state} at {t.phase}: {r.reason})"
                self.say(t.phase, t.round, t.member, "absent",
                         f"{t.member} is absent from here on: its {t.phase} turn {r.state}"
                         + (f" ({r.reason})" if r.reason else "") + ".")
            out.append((t, r, r.parsed if isinstance(r.parsed, dict) else {}))
        return out

    def exchange_items(self, phase: str, rnd: int, sender: str, parsed: dict) -> int:
        """Answers, offers and requests from one reply; returns how many were said."""
        participants = {self.meeting.manager, *self.meeting.members}
        requests = {m.id for m in self.minutes.messages if m.kind == "request"}
        said = 0
        for a in _items(parsed, "answers"):
            text, re = _text(a.get("text")), _text(a.get("re"), 20)
            if text and re in requests:
                self.say(phase, rnd, sender, "answer", text, re=re, cites=_cites(a.get("cites")))
                said += 1
        for o in _items(parsed, "offers"):
            text, to = _text(o.get("text")), _text(o.get("to"), 80)
            if text:
                self.say(phase, rnd, sender, "offer", text, to=to if to in participants - {sender} else ROOM,
                         cites=_cites(o.get("cites")))
                said += 1
        for q in _items(parsed, "requests"):
            need = _text(q.get("need"))
            if need:
                self.say(phase, rnd, sender, "request", need, body={"eligibility": _text(q.get("eligibility"), 300)})
                said += 1
        return said


def conduct(meeting: Meeting, ask: Ask, *, validate_bid: ValidateBid | None = None,
            workers: int = 1) -> Minutes:
    """Hold `meeting` through every phase and return its minutes.

    `validate_bid(member, bid)` returns why a bid is not valid, or "" when it is.
    `workers` is how many turns of one phase may run at once; it changes wall time only.
    """
    if not meeting.members:
        raise ValueError(f"meeting {meeting.id} has no members")
    if meeting.manager in meeting.members:
        raise ValueError(f"{meeting.manager} chairs meeting {meeting.id} and cannot also be a member")
    if not meeting.bids.strip() or not meeting.decision.strip():
        raise ValueError(f"meeting {meeting.id} must say what a bid and a decision are")
    rounds = max(1, int(meeting.max_rounds))
    room = _Room(meeting, ask, workers)
    mgr, mins = meeting.manager, room.minutes

    # 1. standup
    for t, r, p in room.put([room.turn(m, "standup", 0, INSTRUCTIONS["standup"]) for m in room.present()]):
        if r.state in ("answered", "declined"):
            room.say("standup", 0, t.member, "standup", _text(p.get("standup")) or "(nothing to report)")

    # 2. status
    ((t, r, p),) = room.put([room.turn(mgr, "status", 0, INSTRUCTIONS["status"])])
    if r.state in ABSENT:
        mins.stopped = f"{mgr} could not give its status ({r.state}: {r.reason})"
        return mins
    room.say("status", 0, mgr, "status", _text(p.get("status")) or "(no status)")
    for u in p.get("updates") or []:
        if _text(u):
            room.say("status", 0, mgr, "update", _text(u))
    room.exchange_items("status", 0, mgr, {"requests": p.get("requests")})

    # 3. exchange
    for rnd in range(1, rounds + 1):
        if not room.present():
            mins.stopped = "no member is present"
            break
        mins.rounds = rnd
        text = INSTRUCTIONS["exchange"].format(round=rnd, max_rounds=rounds)
        said = sum(room.exchange_items("exchange", rnd, t.member, p)
                   for t, r, p in room.put([room.turn(m, "exchange", rnd, text) for m in room.present()])
                   if r.state in ("answered", "declined"))
        if not said:
            mins.stopped = f"nothing was said in round {rnd}"
            break
        if rnd == rounds:
            mins.stopped = f"the round limit ({rounds})"
            break
        ((t, r, p),) = room.put([room.turn(mgr, "exchange", rnd,
                                        INSTRUCTIONS["control"].format(round=rnd, max_rounds=rounds))])
        if r.state in ABSENT:
            mins.stopped = f"{mgr} could not decide on another round ({r.state}: {r.reason})"
            return mins
        room.exchange_items("exchange", rnd, mgr, p)
        reason = _text(p.get("reason"), 600)
        room.say("exchange", rnd, mgr, "control",
                 ("Another round. " if p.get("another") is True else "The exchange ends. ") + reason)
        if p.get("another") is not True:
            mins.stopped = f"{mgr} ended it: {reason}" if reason else f"{mgr} ended it"
            break

    # 4. bids
    text = INSTRUCTIONS["bids"].format(manager=mgr, form=meeting.bids.strip())
    for t, r, p in room.put([room.turn(m, "bids", 0, text) for m in room.present()]):
        if r.state in ABSENT:
            mins.bid_states[t.member] = r.state
            continue
        bids = _items(p, "bids")
        if not bids:
            decline = _text(p.get("decline"), 600)
            mins.bid_states[t.member] = "decline"
            room.say("bids", 0, t.member, "decline", decline or "(no reason given)", to=mgr)
            continue
        ok = 0
        for b in bids:
            problem = (validate_bid(t.member, b) if validate_bid else "") or ""
            ok += not problem
            room.say("bids", 0, t.member, "bid", "", to=mgr, body={"bid": b, "check": problem or "ok"})
        mins.bid_states[t.member] = "bid" if ok else "invalid"

    # 5. decision
    text = INSTRUCTIONS["decision"].format(form=meeting.decision.strip())
    ((t, r, p),) = room.put([room.turn(mgr, "decision", 0, text)])
    if r.state in ABSENT:
        return mins
    room.say("decision", 0, mgr, "decision", _text(p.get("summary")), body=p)

    # 6. close
    for t, r, p in room.put([room.turn(m, "close", 0, INSTRUCTIONS["close"].format(manager=mgr))
                          for m in room.present()]):
        if r.state in ("answered", "declined") and _text(p.get("dissent")):
            room.say("close", 0, t.member, "dissent", _text(p.get("dissent")), to=mgr)
    return mins
