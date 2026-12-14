# Meetings

A meeting is a set of agent sessions working through an agenda, in a room. `thalamus.meeting`
runs the agenda: it decides who speaks when and what each participant may read, and it records
the minutes. It launches nothing and knows nothing about what a meeting is for. The application
supplies three things:

- **an agenda**: phases in order, each saying who speaks and, in the application's own words,
  what about;
- **a transport**: one function that puts a turn to one participant and returns the answer;
- **checks**, optionally: one per phase, run on what each participant hands in.

[`examples/meeting/`](../examples/meeting/) is a complete application: a release review with a
scripted transport and a headless one.

## A meeting

```python
from thalamus.meeting import Meeting, Phase, conduct, keep

meeting = Meeting(
    id="review-2026-12-14",
    members=("backend", "frontend", "docs"),
    chair="release",
    agenda=(
        Phase("readiness", "each",
              ask="Say whether your part is ready to ship and what you are unsure of."),
        Phase("questions", "exchange", rounds=3),
        Phase("blockers", "each", visibility="blind",
              ask='Give what blocks the release as body {"blockers": ["..."]}, or decline.'),
        Phase("verdict", "chair",
              ask='Decide, as body {"go": true or false, "why": "..."}.'),
    ),
)
minutes = conduct(meeting, ask, validate={"blockers": check_blockers, "verdict": check_verdict})
keep(minutes)
```

`Meeting(id, members, agenda, room="", chair=None, limits=Limits(), speaker_limits={})`:

| Field | Meaning |
|---|---|
| `id` | this meeting, `^[a-z0-9][a-z0-9-]*$`. It is the meeting's **occasion**: what tells this meeting's sessions apart from the room's other meetings. |
| `members` | the participants, by scope name. At least one, no repeats. |
| `agenda` | the phases, in order. Phase names do not repeat. |
| `room` | the room the meeting is held in, same pattern as `id`. Default: `id`. |
| `chair` | a scope that is not a member, or `None`. The chair takes the `chair` turns, reads everything, and decides whether an exchange holds another round. |
| `limits`, `speaker_limits` | how much a participant may say per turn: `limits` for everyone, `speaker_limits` for the participants it names (§How much each participant says) |

## The agenda

`Phase(name, speakers, ask="", visibility="full", rounds=1, limits=None, speaker_limits={})`

| `speakers` | Who takes a turn |
|---|---|
| `each` | every present member, once |
| `chair` | the chair, once |
| `exchange` | every present member, once a round, for up to `rounds` rounds (1 to 10) |

`ask` is the application's own words: what the turn is about and, when the phase has a check,
what `body` must contain. It is put into the turn exactly as written, so braces and JSON
examples are safe in it. It is required for `each` and `chair` and optional for `exchange`,
whose mechanics the module explains itself.

`visibility` is what the participants read of a phase once its turns are over:

| `visibility` | Members read | Allowed on |
|---|---|---|
| `full` | everything said | every phase |
| `addressed` | requests, offers to the room, and the answers and offers sent to them | `exchange` |
| `summarized` | what they said themselves, and the chair's summary of the rest | `each`, `exchange`; needs a chair |
| `blind` | only what they said themselves | `each` |

Within one phase, turns are simultaneous: no participant reads another's answer to the same
turn, whatever order the transport runs them in. The chair reads everything. What the chair
says, a summary, and a notice that someone is absent reach everyone.

### How much each participant says

`Limits(text=2000, cites=12)` is how much one participant may say in one turn: the characters
in each text it gives (its `text`, each answer, offer and request, a `reason` or a
`decline`) and the records it may cite with each. Every turn states its participant's
limits, and whatever goes past them is cut and noted as `dropped`.

Limits shape what kind of meeting it is: a presentation where the chair says a lot and the
members ask briefly, a review where the chair only decides, a standup where everyone says
the same amount. A turn takes the most specific limits that name it: the phase's
`speaker_limits` for that participant, then the phase's `limits`, then the meeting's
`speaker_limits` for that participant, then the meeting's `limits`.

```python
Meeting(..., chair="lead", limits=Limits(text=1200),
        agenda=(Phase("talk", "chair", ask="Present the design.", limits=Limits(text=8000, cites=40)),
                Phase("questions", "exchange", rounds=2),
                Phase("verdict", "chair", ask="Decide.", speaker_limits={"lead": Limits(text=600)})))
```

Each turn re-sends what was said since the participant's last turn, and the chair's
summary and decision read everything, so the limits are also what bounds how large every
later prompt grows.

### The exchange

An exchange is Contract Net's distribution of information (Smith 1980): a participant asks the
room for what it needs, one whose memory holds the answer supplies it, and a participant may
offer what it knows to another whose work it bears on. In each round, every present member may:

- **answer** an open request it can read: `{"re": "<request id>", "text": "...", "cites": [...]}`;
- **offer** information nobody asked for: `{"to": "<participant>" or "room", "text": "...", "cites": [...]}`;
- **request** information: `{"need": "...", "eligibility": "who could know it"}`.

A request stays open until the meeting ends, and anyone who can read it may answer it. In a
`summarized` exchange, members answer a request by the id the chair's summary names.

The exchange ends at the first of:

- a round in which nobody said anything;
- the round limit;
- no member present;
- with a chair, the chair's answer `"another": false`. After every round except the last, the
  chair takes a turn: `another`, a `reason`, and any answers, offers or requests of its own. In
  a `summarized` exchange the chair also summarizes each round, before its `control` turn.

Rounds count from 1, and a `summary` or `control` turn carries the number of the round it
follows. A request is a message: its id (`m3`) is what an answer names in `re`, its `text` is
the need, and its `body` holds `eligibility`. A `chair` turn may announce requests too, which a
later exchange can answer. In a `summarized` `each` phase, the chair summarizes once after the
members' turns (a `summary` turn in round 0) if any member answered.

## Turns and answers

The transport receives a `Turn`:

| Field | Meaning |
|---|---|
| `meeting`, `room` | the meeting's id and its room |
| `phase`, `speakers`, `round` | where the meeting is (`round` is 0 outside an exchange) |
| `step` | what the turn asks for: `each`, `chair`, `exchange`, `control` (the chair, between exchange rounds) or `summary` |
| `member`, `role` | who the turn is for, and `chair` or `member` |
| `first` | true on the participant's first turn of this meeting, whatever `workers` is: a participant has at most one turn at a time |
| `text` | the turn as one prompt for a participant that keeps its context: on the first turn, who it is, the meeting, the room and the others; then the phase, the application's `ask`, the JSON shape to answer with, and what was said since its last turn |
| `standalone` | the same turn for a participant that keeps nothing between turns: everything it may read so far instead of only what is new |
| `new`, `seen` | the messages behind `text` and `standalone`, as tuples of `Message` (§Minutes) |

A transport puts its own opening before the first turn: what the meeting is about and what the
participant should know (see §Sessions).

The answer is one JSON object. These are the only keys the module reads; anything else is noted
as dropped:

| `step` | Keys |
|---|---|
| `each`, `chair` | `text`, `cites`, `body`, or `decline`; a `chair` turn may add `requests` |
| `exchange` | `answers`, `offers`, `requests` |
| `control` | `another`, `reason`, `answers`, `offers`, `requests` |
| `summary` | `text`, `cites` |

- `cites` lists the memory records (by id) or data the text rests on.
- `body` is any JSON object, and it belongs to the application. The module reads nothing in it.
  It keeps the body with the message and hands it to the phase's check:
  `validate[phase](member, body)` returns `""` when the body is fine, or why it is not. The
  message's `check` is then `"ok"` or the reason (and `""` in a phase with no check). The sender
  reads it along with everyone else who may read the message. A checked phase answered without a
  body gets the check `"no body"`, and a check that raises fails the body with what it raised.
- `decline` is a reason. An `each` or `chair` answer that has a decline and no `text` or `body`
  is a `declined` message with that reason. An answer with none of them is declined with no
  reason.
- What became of each participant in an `each` or `chair` phase is in `minutes.states`:
  `answered`, `invalid` (its body failed the check), `declined`, `timeout`, `failed` or `absent`
  (absent before the phase began). A turn record's own `state` is the transport's: `answered`,
  `timeout` or `failed`.
- Text is cut at the participant's `limits.text` characters, and `cites` at its `limits.cites`
  entries of 200 characters each (§How much each participant says). Whatever is cut
  or refused is noted on that turn's record in `dropped`, a list of sentences such as
  `"answers[0]: m99 is not a request bob can read"`. This covers an answer to a request the
  participant cannot read, an offer to someone not in the meeting, a malformed item and an
  unknown key.

## Transport

```python
def ask(turn: Turn) -> Reply: ...
```

`Reply(state, parsed=None, reason="", ref="")`:

- `answered`: `parsed` is the participant's JSON object. A transport that cannot find one returns
  `failed`, with the reason; an `answered` reply without an object is recorded as `failed` ("no
  JSON object in the answer"), and so is any other state.
- `timeout` or `failed`: the participant is absent from then on, and everyone is told. A chair
  absent from any of its turns ends the meeting, and `minutes.ended` says why.

`ref` is the transport's own reference for the turn, such as a session id; the minutes keep it.
An exception raised by `ask` is recorded as `failed`.

`conduct(meeting, ask, validate=None, workers=1)` calls `ask` from up to `workers` threads at
once within a phase, so a transport used with `workers > 1` must be safe to call concurrently.

### Sessions

A transport that runs each participant as an agent session follows these rules, so that the
sessions carry memory in and out and the graph knows they met:

1. **One session per participant per meeting.** `turn.first` starts it and later turns resume
   it. All of a participant's turns in one meeting are one session.
2. **Its environment** sets `THALAMUS_SCOPE` to the member, `THALAMUS_ROOM` to the room and
   `THALAMUS_OCCASION` to the meeting's id. `THALAMUS_SCOPE` gives the session that scope's
   memory and hooks. `THALAMUS_ROOM` also arms the room's message guard, so the session can
   message only its room-mates. A transport that launches the Thalamus memory server with an
   environment of its own sets `THALAMUS_SCOPE` and `THALAMUS_ROOM` there too, because the
   server reads the room from its own environment (§Rooms).
3. **Memory in.** Before the first turn, run `thalamus brief --scope <member> --task "<one
   sentence>" --about <term> --about <term> … --room <room> --outline`. It prints one JSON
   object: `text`, `served` (the ids of what it served) and `terms`. Put `text` in the
   opening, and keep `served` with the application's record of the meeting. `--outline`
   opens the brief with a map of what the member's memory holds (how many sessions,
   decisions, problems, solutions and open threads, and how many sessions in this room over
   how many meetings) and when a lookup pays, so a participant knows there is something to
   look up.
4. **Memory out.** After `conduct` returns, the application distils every session that started,
   including those of participants who went absent, once each, with `thalamus extract --session
   <id> --scope <member> --room <room> --occasion <meeting id> --write`; see the
   [CLI reference](cli.md) for its other flags. Left out, `--room` and `--occasion` default to
   `$THALAMUS_ROOM` and `$THALAMUS_OCCASION`.

## Rooms

A room is a named set of sessions that witnessed the same conversation. A session joins one in
either of two ways: it takes part in a meeting held in the room, or it is launched into the room
from the [console](console.md), where the room's members are tmux windows. Either
way the session is stamped with the room's name, and the graph treats both alike:

- **Correlated witnesses.** Claims that sessions stamped with the same room agree on are flagged
  as possibly one conversation, not counted as independent. Sessions that also carry an occasion
  are grouped by room and occasion together, so a room that meets every week does not flag a
  claim merely because it was repeated in a later meeting.
- **Room recall.** `thalamus brief --room <room>` adds a section ahead of the recalled items:
  at most three of this member's own earlier sessions in this room that match the run's task
  and `--about` terms, each shown with what it concluded that matches. A session that matches none of them is not
  served. They are served like every other brief item, and labelled as the room's earlier
  conclusions. The section is capped because a room reading its own conclusions back
  reinforces them.
- **Room recall during a session.** When the memory server's environment has `THALAMUS_ROOM`,
  each `memory_recall` puts up to two of the scope's sessions from that room ahead of its usual
  results, each shown with its claims that match the query and labelled as the room's. They are
  the best-scoring room sessions among those the query already matched, under the same scoring
  and match floor, so a query that matches nothing from the room gets nothing extra. They come
  on top of the recall's `limit`, and the usual results leave them out so nothing appears twice.
  They are recorded as returned, like every recalled item. `THALAMUS_ROOM_RECALL=off` in the server's environment turns this off
  and leaves the room's other effects in place, so a run can be compared with and without it.
  This applies to every room, whether the session joined it through a meeting or through the
  console.
- **Room queries.** `memory_query` runs a traversal exactly as written, so the room changes
  nothing in its results. It makes the room selectable instead. The tool's description names
  the session's room when there is one, and its schema lists Session's `room` and `occasion`
  properties. `g.V().has('Session', 'room', '<room>')` then selects the room's earlier
  sessions, and the scope's confinement keeps them to the session's own.
- **Minutes.** `keep(minutes, root=None)` writes `minutes.as_dict()` to
  `<root>/<room>/minutes/<id>.json`, with `root` defaulting to `~/.thalamus/rooms`, and returns
  the path. It refuses an id the room has already kept (`FileExistsError`). `conduct` itself
  writes nothing. The minutes are the meeting's record, not memory, and no brief serves them. A claim leads back to them: its session carries the room and
  the occasion, which name the file. The session's own transcript already holds the exact
  messages that member read.

## Minutes

`conduct` returns a `Minutes`:

| Field | Meaning |
|---|---|
| `meeting` | the `Meeting` |
| `messages` | everything said, in order (below) |
| `turns` | one dict per turn: `phase`, `step`, `round`, `member`, `state`, `reason`, `ref`, `dropped` |
| `attendance` | each participant, the chair included: `present`, or `absent (<state> at <phase>: <reason>)` |
| `states` | for each `each` phase, each member's outcome, and for each `chair` phase, the chair's (§Turns and answers) |
| `rounds`, `stopped` | for each exchange, the last round it held (a silent round included) and why it stopped, in words for a reader |
| `ended` | why the meeting ended early, or `""` |

A message is a `Message` with the attributes `id` (`m1`, `m2`, …), `phase`, `round`,
`sender`, `kind`, `text`, `to` (a participant, or `"room"`), `re`, `cites`, `body`, `check`
and `audience`, which is who besides the chair may read it (`None`: everyone). Its `kind` is
one of `said`, `declined`, `request`, `answer`, `offer`, `control`, `summary` or `absent`.
`minutes.of(kind, phase=None)` lists the messages of a kind.

`minutes.render(reader)` is the minutes as text, bodies and checks included, as `reader` may
read them; with no reader, as the chair would, or everything when there is no chair.
`minutes.as_dict()` is the JSON that `keep` writes.

## Agendas the module refuses

`conduct` raises `ValueError` naming the problem before any turn is taken when:

- `id` or `room` does not match the pattern;
- there are no members, a member repeats, or the chair is also a member;
- the agenda is empty, or a phase name repeats;
- `speakers` or `visibility` is unknown, or the visibility is not allowed on that phase;
- a `chair` phase or a `summarized` phase has no chair;
- an `each` or `chair` phase has no `ask`;
- `rounds` is outside 1 to 10;
- `speaker_limits` names someone who is not in the meeting, or a limit allows fewer than 1
  character of text or fewer than 0 cites;
- `validate` names a phase that is not in the agenda, or one that is an `exchange`.

## Prior work

The exchange is an instance of the information-distribution mode of Contract Net (Smith, "The
Contract Net Protocol", IEEE Transactions on Computers, 1980). Declaring the agenda as data
follows the standardized operating procedures of MetaGPT (Hong et al., arXiv 2308.00352), except
that the procedure here belongs to the application, and the module carries none of its own.
`full` visibility is a blackboard (as in arXiv 2507.01701), but the agenda chooses who speaks
rather than the board's contents, because each turn is a paid session and the order has to be
replayable.

The brief's outline describes memory to the agent rather than showing it examples, after the
finding that documentation of a tool supports zero-shot tool use as well as or better than
few-shot demonstrations (Hsieh et al., arXiv 2308.00675). That work measured whether a model
used a tool correctly, not whether it chose to use one; whether an outline of what memory
holds raises how often a participant looks something up is not measured.
