"""A meeting: a manager and the scopes that report to it, through an agenda it declares.

A meeting is how a manager and its reports exchange what each one's memory holds, so
that each sees more of the work than its own scope does. The point is the exchange: a
member that only answers the manager, and never hears another member, has held an
independent run with extra steps.

## The agenda

A meeting declares its agenda as phases, in order. Each phase has a name, one of six
kinds this module knows how to run, and what the participants see of it:

- **report** — every member, once: what it has been doing (a standup).
- **address** — the manager, once: its status and what has changed that the members
  should know, which each keeps in its distilled memory; it may open the exchange with
  requests.
- **exchange** — Contract Net's dynamic distribution of information (Smith 1980,
  §V), in rounds: a member announces a request for information to the room, a member
  that holds it answers, citing what the answer rests on, and a member may offer what
  it knows to one whose work it bears on. After each round the manager decides whether
  to hold another, up to the phase's `rounds`; a round in which no one said anything
  ends it without asking.
- **submit** — every member, once: items in the application's form (bids), or a
  decline. Each item is checked by the caller's `validate`.
- **decide** — the manager, once, in the application's form.
- **respond** — every member, once: what it makes of the decision, or nothing.
  Dissent is recorded, so a point a member carried cannot be dropped at the fan-in
  without a trace.

Every turn of every phase is synchronous: no participant sees another's reply to the
same turn, whatever order the transport runs them in. What a participant sees of a
phase once its turns are over is the phase's **visibility**:

- **full** — everything said, by everyone.
- **addressed** — Contract Net's routing: a request reaches the room, an answer reaches
  the member that asked, an offer reaches the member it names.
- **summarized** — the manager reads what was said and the room reads the manager's
  summary of it, one turn of the manager's per round.
- **blind** — each member sees only what it said itself (sealed bids).

The manager sees everything, and what the manager says reaches the room. A phase's
default visibility is its kind's (`DEFAULT_VISIBILITY`): blind for submit, full for the
rest.

## Transport

This module runs the agenda and keeps the minutes; it launches nothing. A transport
supplies one callable, `ask(turn) -> Reply`, which puts a turn to one participant and
returns what came back: a headless runner launching the member's session, or a console
delivering into a live window. `Turn.text` is the whole of what this module says on
the turn; a transport whose participant keeps no context between turns renders
`Turn.seen` instead of `Turn.new`, and a transport adds its own opening (what the
meeting is about) to a participant's first turn.

A reply is in one of four states: `answered`, `declined`, `timeout` or `failed`. A
participant that times out or fails is absent from then on, and the room is told; the
meeting goes on without it. A manager that is absent ends the meeting.

## Minutes

`conduct` returns the minutes as data: every message in order with who may read it,
every turn with its state and the transport's reference for it, who attended, each
submit phase's outcome per member, and why each exchange stopped. Writing them anywhere
is the caller's.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field

KINDS = ("report", "address", "exchange", "submit", "decide", "respond")
VISIBILITY = ("full", "addressed", "summarized", "blind")
DEFAULT_VISIBILITY = {"report": "full", "address": "full", "exchange": "full", "submit": "blind",
                      "decide": "full", "respond": "full"}
STATES = ("answered", "declined", "timeout", "failed")
ABSENT = ("timeout", "failed")
ROOM = "room"
ROUND_CEILING = 10
TEXT_CAP = 2000
CITES_CAP = 12


@dataclass(frozen=True)
class Phase:
    """One phase of an agenda. `instructions` replaces the kind's lead (what the turn asks
    for); the answer's shape stays the kind's, since this module reads it. `form` is what
    a submitted item or a decision contains, the application's, required for those two.
    `rounds` bounds an exchange."""

    name: str
    kind: str
    instructions: str = ""
    form: str = ""
    visibility: str = ""
    rounds: int = 1

    @property
    def seen(self) -> str:
        return self.visibility or DEFAULT_VISIBILITY.get(self.kind, "")


@dataclass(frozen=True)
class Meeting:
    """One meeting: who chairs it, who attends, and its agenda."""

    id: str
    manager: str
    members: tuple[str, ...]
    agenda: tuple[Phase, ...]
    kind: str = "retrospective"
    transport: str = ""


@dataclass(frozen=True)
class Message:
    """One thing said in the meeting. `audience` is who besides the manager may read it;
    None is everyone."""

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
    audience: tuple[str, ...] | None = None

    def visible_to(self, scope: str, manager: str) -> bool:
        return scope == manager or self.audience is None or scope in self.audience


@dataclass(frozen=True)
class Turn:
    """One turn put to one participant. `step` is what the turn asks for: its phase's kind,
    or, for the manager inside an exchange or a summarized phase, `control` or `summary`.
    `new` is what it may read that it has not seen; `seen` is everything it may read, in
    order, `new` included."""

    meeting: str
    phase: str
    kind: str
    step: str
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
Validate = Callable[[str, str, dict], str]


@dataclass
class Minutes:
    meeting: Meeting
    messages: list[Message] = field(default_factory=list)
    turns: list[dict] = field(default_factory=list)
    attendance: dict[str, str] = field(default_factory=dict)
    states: dict[str, dict[str, str]] = field(default_factory=dict)
    rounds: dict[str, int] = field(default_factory=dict)
    stopped: dict[str, str] = field(default_factory=dict)
    ended: str = ""

    def of(self, kind: str, phase: str | None = None) -> list[Message]:
        return [m for m in self.messages if m.kind == kind and (phase is None or m.phase == phase)]

    def decision(self) -> dict | None:
        found = self.of("decision")
        return found[-1].body if found else None

    def render(self, scope: str | None = None) -> str:
        """The minutes as text, as `scope` may read them (the manager's when None)."""
        viewer = scope or self.meeting.manager
        lines = [f"Meeting {self.meeting.id}, chaired by {self.meeting.manager}. Attendance: "
                 + ", ".join(f"{s} {a}" for s, a in self.attendance.items()) + "."]
        lines += [f"{p}: {self.rounds.get(p, 0)} round(s), stopped: {why}." for p, why in self.stopped.items()]
        if self.ended:
            lines.append(f"The meeting ended early: {self.ended}.")
        lines += [render_message(m) for m in self.messages if m.visible_to(viewer, self.meeting.manager)]
        return "\n\n".join(lines)

    def as_dict(self) -> dict:
        return {"meeting": asdict(self.meeting), "messages": [asdict(m) for m in self.messages],
                "turns": self.turns, "attendance": self.attendance, "states": self.states,
                "rounds": self.rounds, "stopped": self.stopped, "ended": self.ended}


def render_message(m: Message) -> str:
    """One message as a reader sees it: who said it, in which phase, and what it rests on."""
    head = (f"[{m.id}] {m.sender} · {m.phase} · {m.kind}" + (f" → {m.to}" if m.to != ROOM else "")
            + (f" · round {m.round}" if m.round else "") + (f" · answers {m.re}" if m.re else ""))
    if m.kind == "request":
        body = (f"task: send this information: {m.text}\n"
                f"eligibility: {(m.body or {}).get('eligibility') or 'anyone in the room who holds it'}\n"
                "bid: an answer, citing the memory records it rests on\n"
                f"expires: the end of round {m.round + 1}")
    elif m.kind in ("submission", "decision") and m.body is not None:
        body = (m.text + "\n" if m.text else "") + json.dumps(m.body, indent=1, ensure_ascii=False)
    else:
        body = m.text
    cites = f"\nrests on: {', '.join(m.cites)}" if m.cites else ""
    return f"{head}\n{body}{cites}"


# --- what each kind of turn asks, and the shape of its answer ---------------------------

_CITES = ('`cites` names the memory records (their ids) or job data the text rests on; say '
          'nothing you cannot support. Each list may be empty.')
_ITEMS = ('"answers": [{"re": "<request id>", "text": "...", "cites": ["..."]}], '
          '"requests": [{"need": "...", "eligibility": "who could know it"}]')

LEADS = {
    "report": ("Report on your work since the last meeting: what ran, what you made of it, and what "
               "you are watching. The facts are in your opening; say what you make of them, in a few "
               "sentences."),
    "address": ("You have heard the members. Give your own status, and tell the members what has "
                "changed that they should know: the operator's intent, events, shifted priorities. It "
                "is what each member should remember, not a direction for this meeting. You may ask "
                "the room for information you need."),
    "exchange": ("Other members may know things that bear on your work, and you may know things that "
                 "bear on theirs. Answer the open requests you can serve from your own memory or your "
                 "work's data; offer a member information it has not asked for when it bears on its "
                 "work; and announce requests for what you need."),
    "control": ("Decide whether to hold another round: hold one while a request is open that a member "
                "could answer, or when an answer raised a question worth asking. You may answer "
                "requests and announce your own."),
    "summary": ("The members do not read what was said here; they read your summary of it. Say what "
                "was asked, what was answered and by whom, what was offered, and what is still open, "
                "keeping the record ids each point rests on."),
    "submit": "Submit to {manager}, using what the meeting brought out, or decline.",
    "decide": "Decide. Everything submitted, with its check, is in the minutes.",
    "respond": ("{manager} has decided; the decision is above. If you disagree with what became of "
                "what you submitted, or of a point you raised, say so: it is recorded, and {manager} "
                "reads it at the next meeting."),
}

SHAPES = {
    "report": '{"report": "..."}',
    "address": ('{"status": "...", "updates": ["..."], "requests": [{"need": "...", "eligibility": "..."}]}'
                ' Each list may be empty.'),
    "exchange": '{' + _ITEMS + ', "offers": [{"to": "<scope>", "text": "...", "cites": ["..."]}]} ' + _CITES,
    "control": '{"another": true or false, "reason": "...", ' + _ITEMS + '} ' + _CITES,
    "summary": '{"summary": "...", "cites": ["..."]}',
    "submit": '{"items": [...], "decline": "<when you submit nothing: why>"}',
    "decide": "",
    "respond": '{"response": "..."}, or {"response": null} when you have nothing to add',
}


def _text(v, cap: int = TEXT_CAP) -> str:
    return str(v).strip()[:cap] if isinstance(v, (str, int, float)) else ""


def _cites(v) -> tuple[str, ...]:
    return tuple(_text(c, 200) for c in (v if isinstance(v, list) else []) if _text(c, 200))[:CITES_CAP]


def _items(parsed: dict, key: str) -> list[dict]:
    v = parsed.get(key)
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def check_agenda(meeting: Meeting) -> None:
    """Refuse an agenda this module cannot run, naming what is wrong."""
    if not meeting.members:
        raise ValueError(f"meeting {meeting.id} has no members")
    if meeting.manager in meeting.members:
        raise ValueError(f"{meeting.manager} chairs meeting {meeting.id} and cannot also be a member")
    if not meeting.agenda:
        raise ValueError(f"meeting {meeting.id} has no agenda")
    names = [p.name for p in meeting.agenda]
    if len(set(names)) != len(names):
        raise ValueError(f"meeting {meeting.id}: phase names repeat: {names}")
    for p in meeting.agenda:
        if p.kind not in KINDS:
            raise ValueError(f"phase {p.name}: unknown kind {p.kind!r}, one of {KINDS}")
        if p.seen not in VISIBILITY:
            raise ValueError(f"phase {p.name}: unknown visibility {p.visibility!r}, one of {VISIBILITY}")
        if p.kind in ("submit", "decide") and not p.form.strip():
            raise ValueError(f"phase {p.name}: a {p.kind} phase must say what its answer contains (form)")
        if not 1 <= p.rounds <= ROUND_CEILING:
            raise ValueError(f"phase {p.name}: rounds must be 1 to {ROUND_CEILING}")


class _Room:
    def __init__(self, meeting: Meeting, ask: Ask, workers: int):
        self.meeting, self.ask, self.workers = meeting, ask, max(1, workers)
        self.minutes = Minutes(meeting, attendance={s: "present" for s in (meeting.manager, *meeting.members)})
        self.read: dict[str, int] = {}
        self.mgr = meeting.manager

    def present(self) -> list[str]:
        return [m for m in self.meeting.members if self.minutes.attendance[m] == "present"]

    def say(self, phase: Phase, rnd: int, sender: str, kind: str, text: str, *, to: str = ROOM, re: str = "",
            cites: tuple[str, ...] = (), body: dict | None = None, audience: tuple[str, ...] | None = None) -> Message:
        m = Message(id=f"m{len(self.minutes.messages) + 1}", phase=phase.name, round=rnd, sender=sender, kind=kind,
                    text=text, to=to, re=re, cites=cites, body=body, audience=audience)
        self.minutes.messages.append(m)
        return m

    def audience(self, phase: Phase, sender: str, kind: str, to: str = ROOM,
                 asker: str = "") -> tuple[str, ...] | None:
        """Who besides the manager reads this message, by the phase's visibility."""
        if sender == self.mgr or kind in ("absent", "summary"):
            return None
        vis = phase.seen
        if vis == "full":
            return None
        if vis in ("blind", "summarized"):
            return (sender,)
        if kind == "answer":                     # addressed
            return (sender, asker) if asker else (sender,)
        if kind == "offer" and to != ROOM:
            return (sender, to)
        return None

    def instructions(self, phase: Phase, lead_kind: str, rnd: int = 0) -> str:
        own = lead_kind == phase.kind
        lead = (phase.instructions if phase.instructions and own else LEADS[lead_kind]).format(manager=self.mgr)
        if lead_kind == "control":
            title = f"Round {rnd} of {phase.name.upper()} has ended (at most {phase.rounds})"
        elif lead_kind == "summary":
            title = f"SUMMARY of {phase.name.upper()}" + (f", round {rnd}" if rnd else "")
        else:
            title = phase.name.upper() + (f", round {rnd} of at most {phase.rounds}" if phase.kind == "exchange" else "")
        form = f" {phase.form.strip()}" if phase.form.strip() and own else ""
        shape = SHAPES[lead_kind]
        return f"{title}. {lead}{form}" + (f" Answer with one JSON object: {shape}" if shape else "")

    def turn(self, who: str, phase: Phase, step: str, rnd: int) -> Turn:
        text = self.instructions(phase, step, rnd)
        visible = tuple(m for m in self.minutes.messages if m.visible_to(who, self.mgr))
        start = self.read.get(who, -1)
        first = start < 0
        new = tuple(m for m in visible if int(m.id[1:]) > start)
        intro = ""
        if first:
            others = [s for s in (self.mgr, *self.meeting.members) if s != who]
            intro = (f"You are {who}, {'chairing' if who == self.mgr else 'a member of'} {self.mgr}'s meeting "
                     f"(meeting {self.meeting.id}) with {', '.join(others)}.\n\n")
        said = ("\n\nSAID SINCE YOUR LAST TURN:\n\n" + "\n\n".join(render_message(m) for m in new)) if new else ""
        return Turn(meeting=self.meeting.id, phase=phase.name, kind=phase.kind, step=step, round=rnd, member=who,
                    role="manager" if who == self.mgr else "member", first=first,
                    text=intro + text + said, new=new, seen=visible)

    def put(self, phase: Phase, turns: list[Turn]) -> list[tuple[Turn, Reply, dict]]:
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
            self.minutes.turns.append({"phase": t.phase, "step": t.step, "round": t.round, "member": t.member,
                                       "state": r.state, "reason": r.reason, "ref": r.ref})
            if r.state in ABSENT:
                self.minutes.attendance[t.member] = f"absent ({r.state} at {t.phase}: {r.reason})"
                self.say(phase, t.round, t.member, "absent", f"{t.member} is absent from here on: its {t.phase} "
                         f"turn {r.state}" + (f" ({r.reason})" if r.reason else "") + ".")
            out.append((t, r, r.parsed if isinstance(r.parsed, dict) else {}))
        return out

    def manager_turn(self, phase: Phase, lead_kind: str, rnd: int = 0) -> dict | None:
        """One turn of the manager's; None when it is absent, which ends the meeting."""
        ((_t, r, p),) = self.put(phase, [self.turn(self.mgr, phase, lead_kind, rnd)])
        if r.state in ABSENT:
            self.minutes.ended = f"{self.mgr} could not take its {phase.name} turn ({r.state}: {r.reason})"
            return None
        return p

    def members_turn(self, phase: Phase, rnd: int = 0) -> list[tuple[Turn, Reply, dict]]:
        return [(t, r, p) for t, r, p in self.put(phase, [self.turn(m, phase, phase.kind, rnd) for m in self.present()])
                if r.state not in ABSENT]

    def exchange_items(self, phase: Phase, rnd: int, sender: str, parsed: dict) -> int:
        """Answers, offers and requests from one reply; returns how many were said."""
        participants = {self.mgr, *self.meeting.members}
        # A request is answerable by whoever may read it; in a summarized phase the room reads
        # the requests through the summary, which names them by id.
        requests = {m.id: m.sender for m in self.minutes.messages if m.kind == "request"
                    and (m.visible_to(sender, self.mgr) or (phase.seen == "summarized" and m.phase == phase.name))}
        said = 0
        for a in _items(parsed, "answers"):
            text, re = _text(a.get("text")), _text(a.get("re"), 20)
            if text and re in requests:
                self.say(phase, rnd, sender, "answer", text, re=re, cites=_cites(a.get("cites")), to=requests[re],
                         audience=self.audience(phase, sender, "answer", asker=requests[re]))
                said += 1
        for o in _items(parsed, "offers"):
            text, to = _text(o.get("text")), _text(o.get("to"), 80)
            if text:
                to = to if to in participants - {sender} else ROOM
                self.say(phase, rnd, sender, "offer", text, to=to, cites=_cites(o.get("cites")),
                         audience=self.audience(phase, sender, "offer", to=to))
                said += 1
        for q in _items(parsed, "requests"):
            need = _text(q.get("need"))
            if need:
                self.say(phase, rnd, sender, "request", need, body={"eligibility": _text(q.get("eligibility"), 300)},
                         audience=self.audience(phase, sender, "request"))
                said += 1
        return said

    def summarize(self, phase: Phase, rnd: int = 0) -> bool:
        """The manager's summary of a summarized phase (or exchange round), for the room;
        False when the manager is absent."""
        p = self.manager_turn(phase, "summary", rnd)
        if p is None:
            return False
        self.say(phase, rnd, self.mgr, "summary", _text(p.get("summary")) or "(no summary)",
                 cites=_cites(p.get("cites")))
        return True

    def exchange(self, phase: Phase) -> bool:
        """An exchange's rounds; False when the manager is absent."""
        mins = self.minutes
        for rnd in range(1, phase.rounds + 1):
            if not self.present():
                mins.stopped[phase.name] = "no member is present"
                return True
            mins.rounds[phase.name] = rnd
            said = sum(self.exchange_items(phase, rnd, t.member, p) for t, _r, p in self.members_turn(phase, rnd))
            if not said:
                mins.stopped[phase.name] = f"nothing was said in round {rnd}"
                return True
            if phase.seen == "summarized" and not self.summarize(phase, rnd):
                return False
            if rnd == phase.rounds:
                mins.stopped[phase.name] = f"the round limit ({phase.rounds})"
                return True
            p = self.manager_turn(phase, "control", rnd)
            if p is None:
                return False
            self.exchange_items(phase, rnd, self.mgr, p)
            reason = _text(p.get("reason"), 600)
            another = p.get("another") is True
            self.say(phase, rnd, self.mgr, "control", ("Another round. " if another else "The exchange ends. ") + reason)
            if not another:
                mins.stopped[phase.name] = f"{self.mgr} ended it: {reason}" if reason else f"{self.mgr} ended it"
                return True
        return True

    def submit(self, phase: Phase, validate: Validate | None) -> None:
        states = self.minutes.states.setdefault(phase.name, {})
        for t, _r, p in self.members_turn(phase):
            items = _items(p, "items")
            if not items:
                states[t.member] = "decline"
                self.say(phase, 0, t.member, "decline", _text(p.get("decline"), 600) or "(no reason given)",
                         to=self.mgr, audience=self.audience(phase, t.member, "decline"))
                continue
            ok = 0
            for item in items:
                problem = (validate(phase.name, t.member, item) if validate else "") or ""
                ok += not problem
                self.say(phase, 0, t.member, "submission", "", to=self.mgr, body={"item": item, "check": problem or "ok"},
                         audience=self.audience(phase, t.member, "submission"))
            states[t.member] = "submitted" if ok else "invalid"
        for m in self.meeting.members:
            states.setdefault(m, "absent")


def conduct(meeting: Meeting, ask: Ask, *, validate: Validate | None = None, workers: int = 1) -> Minutes:
    """Hold `meeting` through its agenda and return its minutes.

    `validate(phase, member, item)` returns why a submitted item is not valid, or "" when
    it is. `workers` is how many turns of one phase may run at once; it changes wall time
    only.
    """
    check_agenda(meeting)
    room = _Room(meeting, ask, workers)
    mins = room.minutes
    for phase in meeting.agenda:
        if phase.kind in ("report", "exchange", "submit", "respond") and not room.present():
            mins.stopped[phase.name] = "no member is present"
            continue
        if phase.kind == "report":
            for t, _r, p in room.members_turn(phase):
                room.say(phase, 0, t.member, "report", _text(p.get("report")) or "(nothing to report)",
                         audience=room.audience(phase, t.member, "report"))
        elif phase.kind == "address":
            p = room.manager_turn(phase, "address")
            if p is None:
                return mins
            room.say(phase, 0, room.mgr, "status", _text(p.get("status")) or "(no status)")
            for u in p.get("updates") or []:
                if _text(u):
                    room.say(phase, 0, room.mgr, "update", _text(u))
            room.exchange_items(phase, 0, room.mgr, {"requests": p.get("requests")})
        elif phase.kind == "exchange":
            if not room.exchange(phase):
                return mins
        elif phase.kind == "submit":
            room.submit(phase, validate)
        elif phase.kind == "decide":
            p = room.manager_turn(phase, "decide")
            if p is None:
                return mins
            room.say(phase, 0, room.mgr, "decision", _text(p.get("summary")), body=p)
        elif phase.kind == "respond":
            for t, _r, p in room.members_turn(phase):
                if _text(p.get("response")):
                    room.say(phase, 0, t.member, "response", _text(p.get("response")), to=room.mgr,
                             audience=room.audience(phase, t.member, "response"))
        if phase.kind in ("report", "submit", "respond") and phase.seen == "summarized" \
                and any(m.phase == phase.name and m.sender != room.mgr for m in mins.messages):
            if not room.summarize(phase):
                return mins
    return mins
