"""A meeting: agent sessions working through an agenda their application declares, in a room.

This module runs the agenda: it decides who speaks when and what each participant may
read, and records the minutes. It launches nothing and knows nothing about what a meeting
is for. The application supplies the agenda (phases, each saying who speaks and, in the
application's own words, what about), a transport (`ask(turn) -> Reply`), and optionally a
check per phase on the `body` a participant hands in. The contract is docs/meetings.md.

## What this module reads

A field is defined here only if this module reads it and acts on it. From an answer it
reads the keys in `READS` for the turn's step, and inside exchange items the keys in
`ITEM_READS`; everything else is noted on the turn as dropped. `body` is the
application's: it is kept with the message and handed to the phase's check, and nothing
in it is read here.

## The agenda

A phase's `speakers` is one of three:

- **each** — every present member, once;
- **chair** — the chair, once;
- **exchange** — Contract Net's distribution of information (Smith 1980, section V), in
  rounds: a participant requests information from the room, one whose memory holds it
  answers, citing what the answer rests on, and a participant may offer what it knows to
  another whose work it bears on. With a chair, the chair decides after each round but
  the last whether to hold another; without one, the exchange runs until a round in which
  nobody says anything, or its round limit.

Turns within a phase are simultaneous: no participant reads another's answer to the same
turn, whatever order the transport runs them in. What participants read of a phase once
its turns are over is its **visibility** (`ALLOWED` says where each is allowed): `full`,
`addressed` (Contract Net's routing: answers to their askers, offers to whom they name),
`summarized` (the chair's summary), or `blind` (only one's own). The chair reads
everything; what the chair says, a summary and an absence notice reach everyone.

## Transport

`ask(turn) -> Reply` puts one turn to one participant. A reply is `answered` (with the
participant's JSON object), `timeout` or `failed`; a participant that times out or fails
is absent from then on and everyone is told, and an absent chair ends the meeting.
`Turn.text` is the turn for a participant that keeps its context; `Turn.standalone` is
the same turn for one that keeps nothing, carrying everything it may read so far.

## Minutes

`conduct` returns the minutes as data and writes nothing; `keep` writes them under the
room, refusing an id the room already kept.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path

SPEAKERS = ("each", "chair", "exchange")
VISIBILITY = ("full", "addressed", "summarized", "blind")
ALLOWED = {"each": ("full", "summarized", "blind"), "chair": ("full",),
           "exchange": ("full", "addressed", "summarized")}
STATES = ("answered", "timeout", "failed")
ABSENT = ("timeout", "failed")
ROOM = "room"
NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
ROUND_CEILING = 10
CITE_CAP = 200          # one cited id's characters; an id, not prose, so not a speaker's limit

# The keys this module reads from an answer, by the turn's step, and from an exchange item.
# tests/test_meeting.py holds the parser to these lists: a key read that is not here fails.
READS = {
    "each": ("text", "cites", "body", "decline"),
    "chair": ("text", "cites", "body", "decline", "requests"),
    "exchange": ("answers", "offers", "requests"),
    "control": ("another", "reason", "answers", "offers", "requests"),
    "summary": ("text", "cites"),
}
ITEM_READS = {"answers": ("re", "text", "cites"), "offers": ("to", "text", "cites"),
              "requests": ("need", "eligibility")}


@dataclass(frozen=True)
class Limits:
    """How much one participant may say in one turn: characters in each text it gives (its
    text, each answer, offer, request, reason or decline) and records it may cite with each.
    Every turn states them, and whatever goes past them is cut and noted as dropped."""

    text: int = 2000
    cites: int = 12


@dataclass(frozen=True)
class Phase:
    """One phase of an agenda. `ask` is the application's own words for what the turn is
    about, put into the turn exactly as written. `limits` and `speaker_limits` (by
    participant) override the meeting's for this phase."""

    name: str
    speakers: str
    ask: str = ""
    visibility: str = "full"
    rounds: int = 1
    limits: Limits | None = None
    speaker_limits: Mapping[str, Limits] = field(default_factory=dict)


@dataclass(frozen=True)
class Meeting:
    """One meeting: its id (the occasion), who attends, its agenda, its room (default: the
    id), its chair, if any, and how much each participant may say per turn: `limits` for
    everyone, `speaker_limits` for named participants."""

    id: str
    members: tuple[str, ...]
    agenda: tuple[Phase, ...]
    room: str = ""
    chair: str | None = None
    limits: Limits = Limits()
    speaker_limits: Mapping[str, Limits] = field(default_factory=dict)

    @property
    def where(self) -> str:
        return self.room or self.id

    def limits_for(self, phase: Phase, who: str) -> Limits:
        """The most specific limits that name this turn: the phase's for this participant,
        the phase's, the meeting's for this participant, the meeting's."""
        return (phase.speaker_limits.get(who) or phase.limits or self.speaker_limits.get(who)
                or self.limits)


@dataclass(frozen=True)
class Message:
    """One thing said in the meeting. `audience` is who besides the chair may read it; None
    is everyone. `check` is the phase's check on `body`: "ok", why it failed, or "" when
    the phase has none."""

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
    check: str = ""
    audience: tuple[str, ...] | None = None

    def visible_to(self, reader: str, chair: str | None) -> bool:
        return reader == chair or self.audience is None or reader in self.audience


@dataclass(frozen=True)
class Turn:
    """One turn put to one participant. `step` is what the turn asks for: `each`, `chair`,
    `exchange`, or for the chair inside an exchange or a summarized phase, `control` or
    `summary`. `new` is what it may read that it has not seen; `seen` is everything it may
    read, in order, `new` included."""

    meeting: str
    room: str
    phase: str
    speakers: str
    step: str
    round: int
    member: str
    role: str
    first: bool
    text: str
    standalone: str
    new: tuple[Message, ...]
    seen: tuple[Message, ...]


@dataclass(frozen=True)
class Reply:
    """What a turn came back with. `parsed` is the participant's JSON object; a transport
    that could not read one returns `failed` with the reason. `ref` is the transport's own
    reference for the turn."""

    state: str
    parsed: dict | None = None
    reason: str = ""
    ref: str = ""


Ask = Callable[[Turn], Reply]
Check = Callable[[str, dict], str]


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

    def render(self, reader: str | None = None) -> str:
        """The minutes as text, as `reader` may read them; with none, as the chair would, or
        everything when there is no chair."""
        mt = self.meeting
        viewer = reader or mt.chair
        head = f"Meeting {mt.id} in room {mt.where}" + (f", chaired by {mt.chair}" if mt.chair else "")
        lines = [head + ". Attendance: " + ", ".join(f"{s} {a}" for s, a in self.attendance.items()) + "."]
        lines += [f"{p}: {self.rounds.get(p, 0)} round(s), stopped: {why}." for p, why in self.stopped.items()]
        if self.ended:
            lines.append(f"The meeting ended early: {self.ended}.")
        lines += [render_message(m) for m in self.messages if viewer is None or m.visible_to(viewer, mt.chair)]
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
        body = (f"needs: {m.text}\n"
                f"who could know it: {(m.body or {}).get('eligibility') or 'anyone who holds it'}\n"
                f"answer it with \"re\": \"{m.id}\", citing what the answer rests on")
    else:
        body = m.text
        if m.body is not None:
            body = (body + "\n" if body else "") + json.dumps(m.body, indent=1, ensure_ascii=False)
        if m.check:
            body += f"\ncheck: {m.check}"
    cites = f"\nrests on: {', '.join(m.cites)}" if m.cites else ""
    return f"{head}\n{body}{cites}"


# --- the protocol text: how to answer, never what about -----------------------------------

_CITES = ('`cites` names the memory records (their ids) or the data the text rests on; say nothing '
          'you cannot support. Every list may be empty.')
_ITEMS = ('"answers": [{"re": "<request id>", "text": "...", "cites": ["..."]}], '
          '"offers": [{"to": "<participant or room>", "text": "...", "cites": ["..."]}], '
          '"requests": [{"need": "...", "eligibility": "who could know it"}]')
PROTOCOL = {
    "each": ('Answer with one JSON object: {"text": "...", "cites": ["..."], "body": {...}}, giving a body '
             'only when the question above asks for one; or {"decline": "<why>"} to decline. ' + _CITES),
    "chair": ('Answer with one JSON object: {"text": "...", "cites": ["..."], "body": {...}, "requests": '
              '[{"need": "...", "eligibility": "who could know it"}]}, giving a body only when the question '
              'above asks for one and requests only for information you want the room to supply; or '
              '{"decline": "<why>"} to decline. ' + _CITES),
    "exchange": ("The participants may know things that bear on each other's work. Answer the open requests "
                 "you can serve from your own memory, offer a participant information it has not asked for "
                 "when it bears on its work, and request what you need. Answer with one JSON object: {"
                 + _ITEMS + "}. " + _CITES),
    "control": ("Decide whether to hold another round: hold one while a request is open that someone could "
                "answer, or when an answer raised a question worth asking. You may also answer, offer and "
                'request. Answer with one JSON object: {"another": true or false, "reason": "...", '
                + _ITEMS + "}. " + _CITES),
    "summary": ("The members do not read what was said here; they read your summary of it. Say what was "
                "said, asked, answered and by whom, offered, and what is still open, keeping the message ids "
                'each point rests on. Answer with one JSON object: {"text": "...", "cites": ["..."]}.'),
}


def _cut(v, cap: int, what: str, dropped: list[str]) -> str:
    if v is None:
        return ""
    if not isinstance(v, (str, int, float)) or isinstance(v, bool):
        dropped.append(f"{what}: not text")
        return ""
    s = str(v).strip()
    if len(s) > cap:
        dropped.append(f"{what}: cut at {cap} characters")
    return s[:cap]


def _cites(v, cap: int, what: str, dropped: list[str]) -> tuple[str, ...]:
    if v is None:
        return ()
    if not isinstance(v, list):
        dropped.append(f"{what}: not a list")
        return ()
    out = [c for i, x in enumerate(v) if (c := _cut(x, CITE_CAP, f"{what}[{i}]", dropped))]
    if len(out) > cap:
        dropped.append(f"{what}: cut at {cap} entries")
    return tuple(out[:cap])


def _stated(lim: Limits) -> str:
    """The limits as the turn states them, so a participant writes to fit them."""
    return (f" Keep each text within {lim.text} characters and cite at most {lim.cites} records with "
            "each; anything longer is cut.")


def _unknown(parsed: Mapping, allowed: tuple[str, ...], where: str, dropped: list[str]) -> None:
    for k in parsed:
        if k not in allowed:
            dropped.append(f"{where}unknown key {k!r}")


def _list(parsed: Mapping, key: str, dropped: list[str]) -> list[dict]:
    v = parsed.get(key)
    if v is None:
        return []
    if not isinstance(v, list):
        dropped.append(f"{key}: not a list")
        return []
    out = []
    for i, x in enumerate(v):
        if isinstance(x, dict):
            _unknown(x, ITEM_READS[key], f"{key}[{i}]: ", dropped)
            out.append(x)
        else:
            dropped.append(f"{key}[{i}]: not an object")
    return out


def check_agenda(meeting: Meeting, validate: Mapping[str, Check] | None = None) -> None:
    """Refuse a meeting this module cannot hold, naming what is wrong."""
    mid = meeting.id
    if not NAME.match(mid):
        raise ValueError(f"meeting id {mid!r} must match {NAME.pattern}")
    if not NAME.match(meeting.where):
        raise ValueError(f"meeting {mid}: room {meeting.where!r} must match {NAME.pattern}")
    if not meeting.members:
        raise ValueError(f"meeting {mid} has no members")
    if len(set(meeting.members)) != len(meeting.members):
        raise ValueError(f"meeting {mid}: members repeat: {list(meeting.members)}")
    if ROOM in meeting.members or meeting.chair == ROOM:
        raise ValueError(f"meeting {mid}: {ROOM!r} names the whole room and cannot be a participant")
    if meeting.chair is not None and meeting.chair in meeting.members:
        raise ValueError(f"{meeting.chair} chairs meeting {mid} and cannot also be a member")
    if not meeting.agenda:
        raise ValueError(f"meeting {mid} has no agenda")
    names = [p.name for p in meeting.agenda]
    if len(set(names)) != len(names):
        raise ValueError(f"meeting {mid}: phase names repeat: {names}")
    for p in meeting.agenda:
        if p.speakers not in SPEAKERS:
            raise ValueError(f"phase {p.name}: unknown speakers {p.speakers!r}, one of {SPEAKERS}")
        if p.visibility not in VISIBILITY:
            raise ValueError(f"phase {p.name}: unknown visibility {p.visibility!r}, one of {VISIBILITY}")
        if p.visibility not in ALLOWED[p.speakers]:
            raise ValueError(f"phase {p.name}: visibility {p.visibility!r} is not allowed on a {p.speakers} "
                             f"phase, only {ALLOWED[p.speakers]}")
        if meeting.chair is None and (p.speakers == "chair" or p.visibility == "summarized"):
            raise ValueError(f"phase {p.name}: a {p.speakers if p.speakers == 'chair' else 'summarized'} "
                             f"phase needs a chair, and meeting {mid} has none")
        if p.speakers in ("each", "chair") and not p.ask.strip():
            raise ValueError(f"phase {p.name}: an {p.speakers} phase must say what it asks (ask)")
        if not 1 <= p.rounds <= ROUND_CEILING:
            raise ValueError(f"phase {p.name}: rounds must be 1 to {ROUND_CEILING}")
    people = {*meeting.members, *([meeting.chair] if meeting.chair else [])}
    for where, limits, named in (("the meeting", meeting.limits, meeting.speaker_limits),
                                 *((f"phase {p.name}", p.limits, p.speaker_limits) for p in meeting.agenda)):
        for who in named:
            if who not in people:
                raise ValueError(f"{where}: speaker_limits names {who!r}, who is not in meeting {mid}")
        for lim in (limits, *named.values()):
            if lim is not None and (lim.text < 1 or lim.cites < 0):
                raise ValueError(f"{where}: limits need text of at least 1 character and cites of at least 0")
    by_name = {p.name: p for p in meeting.agenda}
    for name in validate or {}:
        if name not in by_name:
            raise ValueError(f"validate names phase {name!r}, which is not in the agenda")
        if by_name[name].speakers == "exchange":
            raise ValueError(f"validate names phase {name!r}, an exchange, which has no body to check")


class _Room:
    def __init__(self, meeting: Meeting, ask: Ask, validate: Mapping[str, Check], workers: int):
        self.meeting, self.ask, self.validate, self.workers = meeting, ask, validate, max(1, workers)
        self.chair = meeting.chair
        people = (*([meeting.chair] if meeting.chair else []), *meeting.members)
        self.minutes = Minutes(meeting, attendance={s: "present" for s in people})
        self.read: dict[str, int] = {}

    def present(self) -> list[str]:
        return [m for m in self.meeting.members if self.minutes.attendance[m] == "present"]

    def say(self, phase: Phase, rnd: int, sender: str, kind: str, text: str, **kw) -> Message:
        m = Message(id=f"m{len(self.minutes.messages) + 1}", phase=phase.name, round=rnd, sender=sender,
                    kind=kind, text=text, **kw)
        self.minutes.messages.append(m)
        return m

    def audience(self, phase: Phase, sender: str, kind: str, to: str = ROOM,
                 asker: str = "") -> tuple[str, ...] | None:
        """Who besides the chair reads this message, by the phase's visibility."""
        if sender == self.chair or kind in ("absent", "summary", "control"):
            return None
        vis = phase.visibility
        if vis == "full":
            return None
        if vis in ("blind", "summarized"):
            return (sender,)
        if kind == "answer":                     # addressed
            return (sender, asker) if asker and asker != sender else (sender,)
        if kind == "offer" and to != ROOM:
            return (sender, to)
        return None

    def prompt(self, phase: Phase, step: str, rnd: int, who: str) -> str:
        """The phase, what it asks, and how to answer, within `who`'s limits."""
        if step == "control":
            title = f"Round {rnd} of {phase.name.upper()} has ended (at most {phase.rounds})"
        elif step == "summary":
            title = f"SUMMARY of {phase.name.upper()}" + (f", round {rnd}" if rnd else "")
        else:
            title = phase.name.upper() + (f", round {rnd} of at most {phase.rounds}"
                                          if phase.speakers == "exchange" else "")
        ask = phase.ask.strip() if step == phase.speakers and phase.ask.strip() else ""
        return (f"{title}.\n\n" + (f"{ask}\n\n" if ask else "") + PROTOCOL[step]
                + _stated(self.meeting.limits_for(phase, who)))

    def turn(self, who: str, phase: Phase, step: str, rnd: int) -> Turn:
        mt = self.meeting
        visible = tuple(m for m in self.minutes.messages if m.visible_to(who, self.chair))
        start = self.read.get(who, -1)
        first = start < 0
        new = tuple(m for m in visible if int(m.id[1:]) > start)
        others = [s for s in self.minutes.attendance if s != who]
        role = "chair" if who == self.chair else "member"
        intro = (f"You are {who}, {'chairing' if role == 'chair' else 'a member of'} meeting {mt.id} in room "
                 f"{mt.where}, with {', '.join(others) or 'no one else'}"
                 + (f"; {self.chair} chairs" if self.chair and role == "member" else "") + ".\n\n")
        body = self.prompt(phase, step, rnd, who)
        said = ("\n\nSAID SINCE YOUR LAST TURN:\n\n" + "\n\n".join(render_message(m) for m in new)) if new else ""
        whole = ("\n\nEVERYTHING YOU MAY READ SO FAR:\n\n" + "\n\n".join(render_message(m) for m in visible)
                 if visible else "")
        return Turn(meeting=mt.id, room=mt.where, phase=phase.name, speakers=phase.speakers, step=step,
                    round=rnd, member=who, role=role, first=first, text=(intro if first else "") + body + said,
                    standalone=intro + body + whole, new=new, seen=visible)

    def put(self, phase: Phase, turns: list[Turn]) -> list[tuple[Turn, Reply, dict, dict]]:
        """Ask every turn; none sees another's reply, whatever order they run in. Returns,
        per turn, the turn, its reply, the parsed answer and the turn's record."""
        mark = len(self.minutes.messages)

        def one(t: Turn) -> Reply:
            try:
                r = self.ask(t)
            except Exception as e:   # a transport's failure is the turn's state, not the meeting's
                r = Reply(state="failed", reason=f"{type(e).__name__}: {e}"[:400])
            if r.state not in STATES:
                r = Reply(state="failed", reason=f"the transport returned state {r.state!r}", ref=r.ref)
            if r.state == "answered" and not isinstance(r.parsed, dict):
                r = Reply(state="failed", reason=r.reason or "no JSON object in the answer", ref=r.ref)
            return r

        if self.workers > 1 and len(turns) > 1:
            with ThreadPoolExecutor(max_workers=min(self.workers, len(turns))) as pool:
                replies = list(pool.map(one, turns))
        else:
            replies = [one(t) for t in turns]
        out = []
        for t, r in zip(turns, replies):
            self.read[t.member] = mark
            record = {"phase": t.phase, "step": t.step, "round": t.round, "member": t.member,
                      "state": r.state, "reason": r.reason, "ref": r.ref, "dropped": []}
            self.minutes.turns.append(record)
            if r.state in ABSENT:
                self.minutes.attendance[t.member] = f"absent ({r.state} at {t.phase}: {r.reason})"
                self.say(phase, t.round, t.member, "absent", f"{t.member} is absent from here on: its {t.phase} "
                         f"turn {r.state}" + (f" ({r.reason})" if r.reason else "") + ".")
            out.append((t, r, r.parsed if isinstance(r.parsed, dict) else {}, record))
        return out

    def chair_turn(self, phase: Phase, step: str, rnd: int = 0) -> tuple[dict, dict] | None:
        """One turn of the chair's; None when it is absent, which ends the meeting."""
        assert self.chair is not None
        ((_t, r, p, rec),) = self.put(phase, [self.turn(self.chair, phase, step, rnd)])
        if r.state in ABSENT:
            self.minutes.ended = f"{self.chair} could not take its {phase.name} turn ({r.state}: {r.reason})"
            return None
        return p, rec

    def members_turn(self, phase: Phase, rnd: int = 0) -> list[tuple[Turn, Reply, dict, dict]]:
        return [x for x in self.put(phase, [self.turn(m, phase, phase.speakers, rnd) for m in self.present()])
                if x[1].state not in ABSENT]

    def requests_readable(self, phase: Phase, reader: str) -> dict[str, str]:
        """Request id -> who asked, for every request `reader` may answer. In a summarized
        phase the room reads that phase's requests through the summary, which names them."""
        return {m.id: m.sender for m in self.minutes.messages if m.kind == "request"
                and (m.visible_to(reader, self.chair) or (phase.visibility == "summarized" and m.phase == phase.name))}

    def items(self, phase: Phase, rnd: int, sender: str, parsed: Mapping, dropped: list[str],
              keys: tuple[str, ...] = ("answers", "offers", "requests")) -> int:
        """The exchange items in one answer; returns how many were said."""
        lim = self.meeting.limits_for(phase, sender)
        participants = set(self.minutes.attendance)
        said = 0
        if "answers" in keys:
            requests = self.requests_readable(phase, sender)
            for i, a in enumerate(_list(parsed, "answers", dropped)):
                text = _cut(a.get("text"), lim.text, f"answers[{i}].text", dropped)
                re_ = _cut(a.get("re"), 40, f"answers[{i}].re", dropped)
                if re_ not in requests:
                    dropped.append(f"answers[{i}]: {re_ or '(no re)'} is not a request {sender} can read")
                    continue
                if not text:
                    dropped.append(f"answers[{i}]: no text")
                    continue
                self.say(phase, rnd, sender, "answer", text, re=re_, to=requests[re_],
                         cites=_cites(a.get("cites"), lim.cites, f"answers[{i}].cites", dropped),
                         audience=self.audience(phase, sender, "answer", asker=requests[re_]))
                said += 1
        if "offers" in keys:
            for i, o in enumerate(_list(parsed, "offers", dropped)):
                text = _cut(o.get("text"), lim.text, f"offers[{i}].text", dropped)
                to = _cut(o.get("to"), 80, f"offers[{i}].to", dropped) or ROOM
                if to != ROOM and to not in participants - {sender}:
                    dropped.append(f"offers[{i}]: {to!r} is not another participant of this meeting")
                    continue
                if not text:
                    dropped.append(f"offers[{i}]: no text")
                    continue
                self.say(phase, rnd, sender, "offer", text, to=to,
                         cites=_cites(o.get("cites"), lim.cites, f"offers[{i}].cites", dropped),
                         audience=self.audience(phase, sender, "offer", to=to))
                said += 1
        if "requests" in keys:
            for i, q in enumerate(_list(parsed, "requests", dropped)):
                need = _cut(q.get("need"), lim.text, f"requests[{i}].need", dropped)
                if not need:
                    dropped.append(f"requests[{i}]: no need")
                    continue
                self.say(phase, rnd, sender, "request", need,
                         body={"eligibility": _cut(q.get("eligibility"), 300, f"requests[{i}].eligibility",
                                                   dropped)},
                         audience=self.audience(phase, sender, "request"))
                said += 1
        return said

    def statement(self, phase: Phase, sender: str, parsed: Mapping, record: dict) -> str:
        """An `each` or `chair` answer, said; returns the participant's state for the phase."""
        lim = self.meeting.limits_for(phase, sender)
        dropped: list[str] = record["dropped"]
        step = phase.speakers
        _unknown(parsed, READS[step], "", dropped)
        text = _cut(parsed.get("text"), lim.text, "text", dropped)
        cites = _cites(parsed.get("cites"), lim.cites, "cites", dropped)
        body = parsed.get("body")
        if body is not None and not isinstance(body, dict):
            dropped.append("body: not an object")
            body = None
        decline = _cut(parsed.get("decline"), lim.text, "decline", dropped)
        audience = self.audience(phase, sender, "said")
        if not text and body is None:
            self.say(phase, 0, sender, "declined", decline or "(no answer and no reason)", audience=audience)
            if step == "chair":
                self.items(phase, 0, sender, parsed, dropped, keys=("requests",))
            return "declined"
        if decline:
            dropped.append("decline: ignored, the answer has a text or a body")
        check = ""
        if phase.name in self.validate:
            if body is None:
                check = "no body"
            else:
                try:
                    check = self.validate[phase.name](sender, body) or "ok"
                except Exception as e:   # a check that raises fails the body, not the meeting
                    check = f"the check raised {type(e).__name__}: {e}"[:400]
        self.say(phase, 0, sender, "said", text, cites=cites, body=body, check=check, audience=audience)
        if step == "chair":
            self.items(phase, 0, sender, parsed, dropped, keys=("requests",))
        return "invalid" if check not in ("", "ok") else "answered"

    def summarize(self, phase: Phase, rnd: int = 0) -> bool:
        """The chair's summary of a summarized phase (or exchange round), for the room; False
        when the chair is absent."""
        got = self.chair_turn(phase, "summary", rnd)
        if got is None:
            return False
        p, rec = got
        _unknown(p, READS["summary"], "", rec["dropped"])
        lim = self.meeting.limits_for(phase, self.chair or "")
        self.say(phase, rnd, self.chair or "", "summary", _cut(p.get("text"), lim.text, "text", rec["dropped"])
                 or "(no summary)", cites=_cites(p.get("cites"), lim.cites, "cites", rec["dropped"]))
        return True

    def each(self, phase: Phase) -> bool:
        states = self.minutes.states.setdefault(phase.name, {})
        for t, r, p, rec in self.put(phase, [self.turn(m, phase, "each", 0) for m in self.present()]):
            states[t.member] = r.state if r.state in ABSENT else self.statement(phase, t.member, p, rec)
        for m in self.meeting.members:
            states.setdefault(m, "absent")
        if phase.visibility == "summarized" and any(m.phase == phase.name and m.kind in ("said", "declined")
                                                    for m in self.minutes.messages):
            return self.summarize(phase)
        return True

    def chair_phase(self, phase: Phase) -> bool:
        got = self.chair_turn(phase, "chair")
        states = self.minutes.states.setdefault(phase.name, {})
        if got is None:
            states[self.chair or ""] = self.minutes.turns[-1]["state"]
            return False
        p, rec = got
        states[self.chair or ""] = self.statement(phase, self.chair or "", p, rec)
        return True

    def exchange(self, phase: Phase) -> bool:
        """An exchange's rounds; False when the chair is absent."""
        mins = self.minutes
        for rnd in range(1, phase.rounds + 1):
            if not self.present():
                mins.stopped[phase.name] = "no member is present"
                return True
            mins.rounds[phase.name] = rnd
            said = 0
            for t, _r, p, rec in self.members_turn(phase, rnd):
                _unknown(p, READS["exchange"], "", rec["dropped"])
                said += self.items(phase, rnd, t.member, p, rec["dropped"])
            if not said:
                mins.stopped[phase.name] = f"nothing was said in round {rnd}"
                return True
            if phase.visibility == "summarized" and not self.summarize(phase, rnd):
                return False
            if rnd == phase.rounds:
                mins.stopped[phase.name] = f"the round limit ({phase.rounds})"
                return True
            if self.chair is None:
                continue
            got = self.chair_turn(phase, "control", rnd)
            if got is None:
                return False
            p, rec = got
            _unknown(p, READS["control"], "", rec["dropped"])
            self.items(phase, rnd, self.chair, p, rec["dropped"])
            reason = _cut(p.get("reason"), self.meeting.limits_for(phase, self.chair).text, "reason", rec["dropped"])
            another = p.get("another") is True
            self.say(phase, rnd, self.chair, "control",
                     ("Another round. " if another else "The exchange ends. ") + reason)
            if not another:
                mins.stopped[phase.name] = f"{self.chair} ended it" + (f": {reason}" if reason else "")
                return True
        return True


def keep(minutes: Minutes, root: Path | str | None = None) -> Path:
    """Write the minutes to `<root>/<room>/minutes/<id>.json` (root: ~/.thalamus/rooms) and
    return the path. An id the room has already kept is refused (FileExistsError): kept
    minutes are a record, and a second meeting under the same id would overwrite one."""
    base = Path(root) if root else Path.home() / ".thalamus" / "rooms"
    path = base / minutes.meeting.where / "minutes" / f"{minutes.meeting.id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as f:
        json.dump(minutes.as_dict(), f, indent=1, ensure_ascii=False)
    return path


def conduct(meeting: Meeting, ask: Ask, *, validate: Mapping[str, Check] | None = None,
            workers: int = 1) -> Minutes:
    """Hold `meeting` through its agenda and return its minutes.

    `validate` maps a phase name to its check, `check(member, body)`, which returns why
    the body is not valid, or "" when it is. `workers` is how many turns of one phase may
    run at once; it changes wall time only, and `ask` must then be safe to call from
    several threads.
    """
    check_agenda(meeting, validate)
    room = _Room(meeting, ask, dict(validate or {}), workers)
    for phase in meeting.agenda:
        if phase.speakers == "chair":
            ok = room.chair_phase(phase)
        elif not room.present():
            if phase.speakers == "exchange":
                room.minutes.stopped[phase.name] = "no member is present"
            else:
                room.minutes.states[phase.name] = {m: "absent" for m in meeting.members}
            continue
        elif phase.speakers == "each":
            ok = room.each(phase)
        else:
            ok = room.exchange(phase)
        if not ok:
            break
    return room.minutes
