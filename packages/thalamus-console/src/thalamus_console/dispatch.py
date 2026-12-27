"""Dispatch — delivering a message to live room members without approving anything.

Delivery to a live pinned session is `tmux send-keys`, which is the only substrate
available: the console is a stdlib HTTP server with no messaging socket, and a room
member has no inbox. The measured behaviour against a real interactive session is what
the whole module is built around:

| target status | text | the following Enter |
|---|---|---|
| `idle` | lands in the composer | submits it |
| `busy` | lands in the composer | **queues** — order preserved, next turn |
| `waiting` | **discarded** | **actuates the highlighted default** |

The third row is the reason dispatch exists as its own verb rather than as a loop over
`tmux send-keys`. A `waiting` window is sitting on a permission prompt or a trust
dialog, so a blind send **throws away the message and approves a tool call the sender
knows nothing about** — and the first message to a freshly spawned member is the most
likely to hit one. The console's `/api/send` is exactly that blind path; nothing here
routes through it.

> **Dispatch establishes readiness per target before writing to any of them, delivers
> only on a state measured to accept a send, and refuses the rest naming them.** Never
> a bare Enter into a window holding a dialog.

The table was measured again on Cursor and every row held, including the
third: a message sent into a pane showing `Run this command?` never reached the model
and the Enter ran the command. So the hazard is the harness-independent one, and the
refusal is too — but the *evidence* for it is not. Claude Code publishes a `status`
the session writes about itself; Cursor publishes nothing, so the evidence there is a
descriptor our own hooks bracket around the interval a modal can occupy
(`console/readiness.py`), with the visible screen kept only as a positive-only
falsifier over the calls that bracket does not cover. Both answer the same question
with different authority, which is why `Target.harness` is on the row.

## Pre-flight is over the whole fan-out, not per target

Delivering to the reachable members and skipping the rest looks like the tolerant
choice and quietly corrupts the protocol. A Contract Net announcement admits three
replies — a bid, a **decline**, and silence past expiration, which is a *timeout* and a
third state distinct from both. A member that never received the
announcement is silent, so a partial fan-out makes silence ambiguous: it can no longer
separate *this expert judged itself ineligible* from *this expert was never asked*.

So the default is all-or-nothing — every target is pre-flighted before any of them is
written to, and one undeliverable target refuses the dispatch naming it. `--partial`
proceeds anyway and records the undelivered targets on the row, which is what keeps the
later reading of a silence honest rather than merely permitted.

## What is trusted, and what is cross-checked

Two rosters have to agree. The **descriptor roster** is `sessions/*.json` in the room's
own config dir, which is what makes enumerating it *be* enumerating live membership;
liveness is `pid` + `procStart` against `/proc`, already implemented in
`quick.live_sessions`. The **pin ledger** supplies the tmux pane a session owns, which
is the one handle unique per window and stable across the respawn a console recycle
performs. Where the descriptor roster and the live pane list disagree, dispatch refuses
rather than guesses.

A Cursor member has neither: the harness registers no session anywhere, and its
`sessionStart` hook deliberately writes no pane (claiming one unconditionally would
hand the console's read view to a headless probe). So its roster is the control plane
itself — `panes.room_panes` recovers room, scope and address from the window's own
start command, which `rooms._with_room` put there and which survives `respawn-window`.
There is no second roster to cross-check against, because the pane *is* the roster
entry and the address at once; what takes the cross-check's place is that a member
publishing no readiness we authored is refused, on the same principle.

## What confirms a delivery

A successful `send-keys` says tmux took the keys, not that the session took the message,
so after the send `confirm` watches each target for a bounded interval. The target's
**transcript decides**: a record written after the send that carries the message. The
**descriptor** is the weaker signal, an `idle` target whose status or `updatedAt` moved.
A target that shows neither is reported `unconfirmed`, and one that was `busy` and never
moved is reported `stale-busy`. Never `capture-pane`, which truncates to the visible
height and would report a long reply as no reply.

## The rows are not collaboration

Dispatch rows land in `~/.thalamus/guards/` in the guard row shape but under
`guard: "dispatch"`, so a reader filtering on `guard == "room-boundary"` excludes
them from the realized edge set by construction rather than by remembering to. A broadcast is the **stimulus**, not the collaboration, and folding operator
sends into the edge set would let a room pass its own manipulation check on operator
action alone.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path

from thalamus_console import panes as panes_mod
from thalamus.harness import pin, quick
from thalamus_console import readiness, rooms
from thalamus_console.tmux import argv as tmux_argv
from thalamus_console.tmux import literal_text_args
from thalamus_console.transcript import HARNESS_PROMPT_TAGS

GUARDS_DIR = Path.home() / ".thalamus" / "guards"
PINS_FILE = Path.home() / ".thalamus" / "pins" / "pins.jsonl"

# Distinct from `room-boundary` so that filter keeps these out of the realized edge
# set. The name is the mechanism, not a label on one.
DISPATCH_GUARD = "dispatch"
GUARD_VERSION = 1

# The delivery substrate, recorded per row so a later channel is distinguishable from
# this one rather than silently pooled with it.
VIA_TMUX = "tmux-send-keys"

# Statuses the measurement covers. `waiting` is absent deliberately: it is not a status
# dispatch handles cautiously, it is one it refuses.
IDLE_STATUS = "idle"
BUSY_STATUS = "busy"
DELIVERABLE_STATUSES = (IDLE_STATUS, BUSY_STATUS)
WAITING_STATUS = "waiting"
SHELL_STATUS = "shell"
# The turn is over and a background shell or monitor is still running
# (A0365, cites-as-live). Not deliverable: a send into it has not been measured.

# What a send was seen to do, one per performed delivery. Only the first says the
# session holds the message; no value says "queued", because nothing observed here does.
CONFIRMED_TRANSCRIPT = "transcript"
CONFIRMED_DESCRIPTOR = "descriptor"
UNCONFIRMED = "unconfirmed"
STALE_BUSY = "stale-busy"
# Typed without the Enter, on request: there is no submission to confirm.
NOT_SUBMITTED = "not-submitted"

# How long one fan-out waits for its targets to show the message, shared by all of them.
CONFIRM_WAIT_S = 3.0
CONFIRM_POLL_S = 0.05


class DispatchRefused(RuntimeError):
    """The dispatch declined before sending anything. The message is the reason."""


# Who established the sender on a row, which is the difference between a boundary
# decision and a self-report. `process` means the sending session's own environment
# named it and a mismatch was refused; `operator` means a roomless caller asserted it.
SENDER_PROCESS = "process"
SENDER_OPERATOR = "operator"


def authenticate(room: str, sender: str = "", *, operator: bool = False,
                 caller_room: str | None = None,
                 caller_scope: str | None = None) -> tuple[str, str]:
    """Establish who is dispatching, from the process rather than the argument.

    Without this the sender is a claim by the caller: `--sender` is a free string, and
    nothing else in this module asserts the calling process is in the room it is
    addressing. Both halves of that matter and they fail differently.

    **A member could dispatch into any room whose name it knew.** The config root
    partitions what a member can *read* — `chats/`, `projects/`, the discovery roster —
    and a shell command reaches any room by name, so the room was isolated in the
    direction nobody was walking and open in the direction the collaboration lives.

    **And an unauthenticated sender cannot carry evidence.** A peer that parses but is
    not in the roster is already refused, on the grounds that the prefix alone is not
    membership; a sender nobody established is weaker provenance than the peer that
    refusal already declines. So the row records *how* the sender was established, and
    a reader that ever counts these rows has the field it would need to be honest.

    A roomless caller is the operator — the console server is long-lived and in no
    room, and that is the broadcast path. A caller inside the room it names speaks for
    itself and may not claim another scope. A caller inside a *different* room is
    refused, unless it says explicitly that it is acting as the operator.
    """
    caller_room = pin.resolve_room() if caller_room is None else caller_room
    caller_scope = pin.resolve_pin() if caller_scope is None else caller_scope

    if caller_room and caller_room != room and not operator:
        raise DispatchRefused(
            f"this session is in room `{caller_room}` and cannot dispatch into room "
            f"`{room}` — a room's peer channel is the one direction its config root "
            "does not bound, so it is bounded here. Reach outside the room the way "
            "every cross-scope exchange is reached: mint a consultation ticket. If "
            "you are the operator driving this by hand, pass --operator."
        )
    if caller_room == room and caller_room:
        if sender and sender != caller_scope:
            raise DispatchRefused(
                f"refusing to dispatch as `{sender}` from a session pinned to "
                f"`{caller_scope}` — inside a room the sender is established by the "
                "process, not asserted by the caller, because a row nobody established "
                "cannot be told apart from one that was"
            )
        return caller_scope, SENDER_PROCESS
    return sender or caller_scope, SENDER_OPERATOR


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _tmux(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(tmux_argv(*args), capture_output=True, text=True, timeout=5)


def live_panes() -> set[str]:
    """Every pane id tmux currently has, across all sessions."""
    result = _tmux("list-panes", "-a", "-F", "#{pane_id}")
    if result.returncode != 0:
        return set()
    return {line.strip() for line in result.stdout.split() if line.strip()}


def ledger_panes(pins_file: Path | None = None) -> dict[str, str]:
    """session_id → the tmux pane it claimed, newest row winning.

    `event` rows are skipped. They share this ledger and carry none of the launch
    facts, and a reader that let one overwrite the row that does is the defect that
    once reported a correctly-launched fork as having met no obligation.
    """
    path = pins_file or PINS_FILE
    if not path.is_file():
        return {}
    panes: dict[str, str] = {}
    with path.open(errors="ignore") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict) or row.get("event"):
                continue
            session_id = str(row.get("session_id") or "")
            pane = str(row.get("tmux_pane") or "")
            if session_id and pane:
                panes[session_id] = pane
    return panes


def ledger_scopes(pins_file: Path | None = None) -> dict[str, str]:
    """session_id → the scope it was launched under, newest row winning.

    The descriptor cannot answer this for every member. `LiveSession.scope` is derived
    from the launch agent, and a room's `main` has no manifest and so no `--agent` to
    derive from — it comes back empty, which the scope filter then reads as "not the
    member you named". The result was a member that an unfiltered pre-flight returned
    and `--to main` could not reach, so a caller could not tell an absent member from
    an unnameable one.

    The pin ledger does know: the launcher records the scope it launched under, `main`
    included. It is the same rows `ledger_panes` reads, and it stays a separate pass
    for the same reason that one does — a member with a scope and no pane is a
    different refusal from a member with a pane and no scope.
    """
    path = pins_file or PINS_FILE
    if not path.is_file():
        return {}
    scopes: dict[str, str] = {}
    with path.open(errors="ignore") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict) or row.get("event"):
                continue
            session_id = str(row.get("session_id") or "")
            scope = str(row.get("scope") or "")
            if session_id and scope:
                scopes[session_id] = scope
    return scopes


@dataclass(frozen=True)
class Target:
    """One room member, pre-flighted. `refusal` empty means deliverable."""

    scope: str
    session_id: str
    name: str
    pane: str
    status: str
    updated_at: int
    refusal: str = ""
    # Which roster answered for this member. Recorded because the two are not equally
    # strong: a Claude Code target's status is the session's own report, a Cursor
    # target's is a reading of its screen, and a row that pooled them would let the
    # weaker evidence be quoted with the stronger one's authority.
    harness: str = "claude"

    @property
    def deliverable(self) -> bool:
        return not self.refusal

    def note(self) -> str:
        if self.deliverable:
            return f"{self.name or self.scope:24} {self.status:8} pane {self.pane}"
        return f"{self.name or self.scope:24} {self.status or '?':8} REFUSED — {self.refusal}"


def preflight(
    room: str,
    scopes: list[str] | None = None,
    *,
    config_dir: Path | None = None,
    pins_file: Path | None = None,
    panes: set[str] | None = None,
    room_panes: list | None = None,
    status_fn=None,
) -> list[Target]:
    """Every addressable member of `room`, each with its verdict already decided.

    Reads before it writes anything, which is the property the whole verb rests on:
    the status that must not be written to is knowable without writing to it.

    Two rosters are consulted and their results merged, because a room may hold
    members of both harnesses and a dispatch that saw only one would announce to half
    a room while reporting a full fan-out — the precise failure `--partial` exists to
    make legible. Which roster answered is carried on the target rather than resolved
    away.
    """
    return sorted(
        [
            *_claude_targets(room, scopes, config_dir=config_dir,
                             pins_file=pins_file, panes=panes),
            *_cursor_targets(room, scopes, pins_file=pins_file,
                             room_panes=room_panes, status_fn=status_fn),
        ],
        key=lambda target: (target.scope or target.session_id, target.harness),
    )


def _ledger_session(room: str, scope: str, pins_file: Path | None = None) -> str:
    """The newest session id the pin ledger has for one member of a room.

    Best-effort, and only ever cosmetic: a Cursor session id is minted by the harness
    and reaches us through its own `sessionStart` hook, so it is knowable *after* the
    member starts but is not what the member is addressed by. The address is the pane.
    Two same-scope members in one room share a lookup key and the newer wins, which is
    why nothing downstream may key on this.
    """
    path = pins_file or PINS_FILE
    if not path.is_file():
        return ""
    found = ""
    with path.open(errors="ignore") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict) or row.get("event"):
                continue
            if row.get("room") == room and row.get("scope") == scope:
                found = str(row.get("session_id") or "") or found
    return found


def _cursor_targets(
    room: str,
    scopes: list[str] | None = None,
    *,
    pins_file: Path | None = None,
    room_panes: list | None = None,
    status_fn=None,
) -> list[Target]:
    """Room members on a harness that registers nothing — addressed by their panes.

    There is no descriptor to disagree with the pane list here, so the cross-check the
    Claude Code roster performs has nothing to perform: the pane *is* both the roster
    entry and the address. What replaces it is the readiness read, which is the part
    that can be wrong — so an unreadable screen is refused exactly like a pane the two
    Claude Code rosters disagree about.
    """
    status_of = status_fn or readiness.pane_status
    found = room_panes if room_panes is not None else panes_mod.room_panes(room)
    wanted = set(scopes) if scopes else None

    targets = []
    for pane in found:
        if pane.harness != "cursor":
            continue
        if wanted is not None and pane.scope not in wanted:
            continue
        status = status_of(pane)
        refusal = ""
        if status == panes_mod.WAITING:
            refusal = (
                "is holding an approval dialog — a send would be discarded and the "
                "Enter would actuate the highlighted default, approving a tool call "
                "this dispatch cannot see (measured)"
            )
        elif status != panes_mod.DELIVERABLE:
            refusal = (
                "published no readiness this pre-flight can act on — `room.peer_readiness` "
                "is unestablished for it, which is what an unarmed hook suite or a "
                "screen we cannot read looks like from here; refusing rather than "
                "assuming a member nothing reports modals for is safe to type into"
            )
        targets.append(
            Target(
                scope=pane.scope,
                session_id=_ledger_session(room, pane.scope, pins_file),
                name=rooms.room_member_name(room, pane.scope),
                pane=pane.pane_id,
                status=status,
                updated_at=0,
                refusal=refusal,
                harness="cursor",
            )
        )
    return targets


def _claude_targets(
    room: str,
    scopes: list[str] | None = None,
    *,
    config_dir: Path | None = None,
    pins_file: Path | None = None,
    panes: set[str] | None = None,
) -> list[Target]:
    """Room members the harness registered, cross-checked against the pin ledger."""
    root = config_dir or pin.room_config_dir(room)
    sessions = quick.live_sessions(root)

    known_panes = ledger_panes(pins_file)
    known_scopes = ledger_scopes(pins_file)

    # The descriptor's derived scope first, the ledger's recorded scope where the
    # descriptor has none. Filtering happens after the reconciliation, not before it:
    # a filter over the descriptor alone cannot name a member launched without an
    # agent, and that member is `main`, which is in every room.
    def scope_of(session) -> str:
        return session.scope or known_scopes.get(session.session_id, "")

    if scopes:
        wanted = set(scopes)
        sessions = [s for s in sessions if scope_of(s) in wanted]

    live = live_panes() if panes is None else panes

    targets = []
    for session in sorted(sessions, key=lambda s: scope_of(s) or s.session_id):
        pane = known_panes.get(session.session_id, "")
        refusal = ""
        if not pane:
            # The descriptor roster has a member the pin ledger cannot place. Guessing
            # a pane here would send a stranger's window the room's message.
            refusal = (
                "live in the room but absent from the pin ledger, so no pane can be "
                "resolved for it — relaunch it through `thalamus spawn --room`"
            )
        elif pane not in live:
            refusal = (
                f"pin ledger claims pane {pane}, which tmux does not have — the "
                "rosters disagree, so the target is ambiguous"
            )
        elif session.status == WAITING_STATUS:
            refusal = (
                "is `waiting` — a send would be discarded and the Enter would actuate "
                "the highlighted default, approving a prompt this dispatch cannot see"
            )
        elif session.status not in DELIVERABLE_STATUSES:
            refusal = (
                f"reports status `{session.status or 'unknown'}`, which is outside the "
                "measured set; refusing rather than assuming it behaves like `idle`"
            )
        targets.append(
            Target(
                scope=scope_of(session),
                session_id=session.session_id,
                name=session.name,
                pane=pane,
                status=session.status,
                updated_at=session.updated_at,
                refusal=refusal,
            )
        )
    return targets


def announcement(
    task: str, eligibility: str, bid: str, expires: str, *, sender: str = ""
) -> str:
    """A Contract Net task announcement — the four mandatory slots, all required.

    Task abstraction, eligibility specification, bid specification and expiration are
    Smith's four (1980), and the extra three are what turn a broadcast into *focused
    addressing*: a member reads the eligibility slot and discards the rest without
    paying to process it. A slot left blank is refused rather than defaulted, because
    the format's whole economy is that a member can stop reading early.

    The decline line is part of the format, not politeness. An expert with no
    protocol-legal way to say *this is not mine* is an expert under exactly the
    pressure Instruction Decay Rate scores.
    """
    missing = [
        label
        for label, value in (
            ("task", task), ("eligibility", eligibility),
            ("bid", bid), ("expires", expires),
        )
        if not value.strip()
    ]
    if missing:
        raise DispatchRefused(
            f"announcement is missing {', '.join(missing)} — Contract Net's four slots "
            "are mandatory, and a member that cannot read eligibility must process the "
            "whole message to discover it does not apply"
        )
    lines = [
        "<task-announcement>",
        f"from: {sender or 'unknown'}",
        f"task: {task}",
        f"eligibility: {eligibility}",
        f"bid: {bid}",
        f"expires: {expires}",
        "",
        "Reply with a bid or a decline. A decline is a protocol-legal reply and "
        "carries information — it records that this expert judged itself ineligible. "
        "Silence past expiration is a timeout, which is a different state from both.",
        "</task-announcement>",
    ]
    return "\n".join(lines)


def dispatch_id(room: str, sender: str, text: str, targets: list[Target]) -> str:
    """A stable handle for one fan-out, derived from what it was."""
    material = "|".join(
        [room, sender, text, _now(), *(target.session_id for target in targets)]
    )
    return hashlib.sha256(material.encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Delivery:
    """What happened to one target, after the send."""

    target: Target
    performed: bool
    updated_delta: int = 0
    """`updatedAt` movement seen by the end of the confirmation wait, in milliseconds.
    Zero means no movement was seen, and says nothing about why."""

    confirmation: str = ""
    """One of the confirmation values above; empty when nothing was sent."""

    error: str = ""


def _send(pane: str, text: str, submit: bool = True) -> str:
    """Literal text, then Enter as a separate call. Returns "" or an error."""
    # `-l` sends the text literally: without it tmux interprets the payload as key
    # names, so a message containing the word `Enter` would submit itself early.
    typed = _tmux("send-keys", "-t", pane, *literal_text_args(text))
    if typed.returncode != 0:
        return typed.stderr.strip() or "send-keys refused the text"
    if submit:
        entered = _tmux("send-keys", "-t", pane, "Enter")
        if entered.returncode != 0:
            return entered.stderr.strip() or "send-keys refused the Enter"
    return ""


def _fold(text: str) -> str:
    return " ".join(text.split())


def _carries(record: dict, message: str) -> bool:
    """Whether one transcript record is the session taking `message` as a prompt.

    A prompt taken at once is a `user` record. One taken mid-turn is a `queue-operation`
    enqueue, then a `queued_command` attachment or a `user` record when the turn reaches
    it. Tool results are `user` records too and carry no `text` block, and what a peer
    or a background task put in the prompt slot opens with its own tag.
    """
    kind = record.get("type")
    content: object = None
    if record.get("isSidechain") or record.get("isMeta"):
        return False
    if kind == "queue-operation" and record.get("operation") == "enqueue":
        content = record.get("content")
    elif kind == "user":
        content = (record.get("message") or {}).get("content")
    elif kind == "attachment":
        attachment = record.get("attachment") or {}
        if attachment.get("type") == "queued_command":
            content = attachment.get("prompt")
    if isinstance(content, list):
        content = " ".join(
            str(block.get("text") or "") for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        )
    if not isinstance(content, str) or content.lstrip().startswith(HARNESS_PROMPT_TAGS):
        return False
    return message in _fold(content)


@dataclass
class _Watch:
    """One target between its send and its confirmation.

    Built before the send, because `offset` is what makes an earlier copy of the same
    message no evidence of this one.
    """

    target: Target
    projects_dir: Path
    path: Path | None = field(init=False)
    offset: int = field(init=False, default=0)
    in_transcript: bool = field(init=False, default=False)
    status_moved: bool = field(init=False, default=False)
    updated_delta: int = field(init=False, default=0)

    def __post_init__(self) -> None:
        self.path = quick.find_transcript(self.target.session_id, self.projects_dir)
        if self.path is not None:
            self.offset = self.path.stat().st_size

    def read_transcript(self, message: str) -> None:
        # Looked for again while absent: a session has no transcript until its first turn.
        self.path = self.path or quick.find_transcript(
            self.target.session_id, self.projects_dir)
        if self.path is None:
            return
        try:
            with self.path.open("rb") as handle:
                handle.seek(self.offset)
                # Whole lines only: a poll can land inside a write.
                chunk, newline, _ = handle.read().rpartition(b"\n")
        except OSError:
            return
        self.offset += len(chunk) + len(newline)
        for line in chunk.splitlines():
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict) and _carries(record, message):
                self.in_transcript = True

    def read_descriptor(self, session: quick.LiveSession) -> None:
        self.updated_delta = max(self.updated_delta,
                                 session.updated_at - self.target.updated_at)
        self.status_moved |= session.status != self.target.status

    @property
    def confirmation(self) -> str:
        if self.in_transcript:
            return CONFIRMED_TRANSCRIPT
        moved = self.status_moved or self.updated_delta > 0
        if self.target.status == IDLE_STATUS:
            return CONFIRMED_DESCRIPTOR if moved else UNCONFIRMED
        # A busy session moves its descriptor when the turn it was already in ends, so
        # movement there is not evidence about this message.
        return UNCONFIRMED if moved else STALE_BUSY


def confirm(watches: list[_Watch], text: str, config_dir: Path,
            wait: float = CONFIRM_WAIT_S) -> None:
    """Watch every sent target until its transcript shows the message, or `wait` ends.

    One deadline for the whole fan-out, so a room of silent members costs one wait. The
    descriptor alone does not end the wait early, because the transcript outranks it.
    The bound is generous against what a real session takes: on Claude Code 2.1.358 the
    message was in the transcript within 0.21 s of the send in six sends of six, idle
    and busy, and in the two busy ones the descriptor did not move in the 5 s watched
    (A0358, cites-as-live).
    """
    message = _fold(text)
    deadline = time.monotonic() + wait
    while True:
        sessions = {s.session_id: s for s in quick.live_sessions(config_dir)}
        for watch in watches:
            if not watch.in_transcript:
                watch.read_transcript(message)
            session = sessions.get(watch.target.session_id)
            if session is not None:
                watch.read_descriptor(session)
        if all(watch.in_transcript for watch in watches) or time.monotonic() >= deadline:
            return
        time.sleep(CONFIRM_POLL_S)


def _row(
    room: str,
    sender: str,
    handle: str,
    fanout: int,
    delivery: Delivery,
    undelivered: list[str],
    authority: str = SENDER_OPERATOR,
) -> dict:
    return {
        "ts": _now(),
        "session_id": delivery.target.session_id,
        "scope": sender,
        "room": room,
        "cwd": "",
        "guard": DISPATCH_GUARD,
        "guard_version": GUARD_VERSION,
        "verdict": "pass" if delivery.performed else "refused",
        "branch": "dispatch",
        "target": delivery.target.name or delivery.target.scope,
        "dispatch_id": handle,
        "fanout": fanout,
        "via": VIA_TMUX,
        "harness": delivery.target.harness,
        # How the sender was established, never whether it is plausible. A reader that
        # pools these rows with `room-boundary` ones needs this to stay honest, and a
        # reader that does not still learns which broadcasts were the operator's.
        "sender_authority": authority,
        "sender": sender,
        "preflight_status": delivery.target.status,
        "performed": delivery.performed,
        "refusal": delivery.target.refusal or delivery.error,
        "updated_delta": delivery.updated_delta,
        "confirmation": delivery.confirmation,
        # Carried on every row of a partial fan-out so a later reader can tell an
        # expert's silence from an expert that was never asked. Without it a partial
        # broadcast's timeouts are uninterpretable.
        "undelivered": sorted(undelivered),
    }


def _append_rows(rows: list[dict], guards_dir: Path | None = None) -> Path:
    directory = guards_dir or GUARDS_DIR
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{datetime.now(timezone.utc).strftime('%Y-%m')}.jsonl"
    with path.open("a") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + "\n")
    return path


def _confirmation_note(delivery: Delivery) -> str:
    moved = (f"updatedAt +{delivery.updated_delta}ms" if delivery.updated_delta
             else "updatedAt unmoved")
    if delivery.confirmation == CONFIRMED_TRANSCRIPT:
        return "confirmed — the message is in its transcript"
    if delivery.confirmation == CONFIRMED_DESCRIPTOR:
        return f"descriptor moved ({moved}), message not in its transcript"
    if delivery.confirmation == STALE_BUSY:
        return f"stale-busy — {moved}, message not in its transcript"
    if delivery.confirmation == NOT_SUBMITTED:
        return "typed, not submitted"
    if delivery.target.harness != "claude":
        return f"unconfirmed — {delivery.target.harness} publishes nothing to confirm against"
    return f"unconfirmed — {moved}, message not in its transcript"


@dataclass(frozen=True)
class DispatchResult:
    room: str
    sender: str
    handle: str
    deliveries: tuple[Delivery, ...]
    undelivered: tuple[str, ...]
    dry_run: bool = False

    @property
    def performed(self) -> int:
        return sum(1 for delivery in self.deliveries if delivery.performed)

    @property
    def unconfirmed(self) -> tuple[str, ...]:
        """Targets that were sent to and showed no sign of taking the message."""
        return tuple(
            delivery.target.name or delivery.target.scope
            for delivery in self.deliveries
            if delivery.confirmation in (UNCONFIRMED, STALE_BUSY)
        )

    def note(self) -> str:
        lines = [
            f"dispatch {self.handle} — room `{self.room}`, sender `{self.sender}`, "
            f"{self.performed}/{len(self.deliveries)} sent"
            + (" (dry run, nothing sent)" if self.dry_run else "")
        ]
        for delivery in self.deliveries:
            if delivery.performed:
                lines.append(
                    f"  → {delivery.target.name or delivery.target.scope:24} "
                    f"{delivery.target.status:8} pane {delivery.target.pane}"
                    f"  {_confirmation_note(delivery)}"
                )
            else:
                reason = delivery.target.refusal or delivery.error
                lines.append(
                    f"  ✗ {delivery.target.name or delivery.target.scope:24} {reason}"
                )
        if self.unconfirmed:
            lines.append(
                f"  {len(self.unconfirmed)} target(s) may not have taken this: "
                f"{', '.join(self.unconfirmed)} — look at the pane before sending again, "
                "the text may still be in the input box"
            )
        if self.undelivered:
            lines.append(
                f"  {len(self.undelivered)} target(s) never received this: "
                f"{', '.join(self.undelivered)} — their silence is not a decline and "
                "must not be read as a timeout"
            )
        return "\n".join(lines)


def dispatch(
    room: str,
    text: str,
    *,
    sender: str = "",
    operator: bool = False,
    caller_room: str | None = None,
    scopes: list[str] | None = None,
    partial: bool = False,
    dry_run: bool = False,
    submit: bool = True,
    config_dir: Path | None = None,
    pins_file: Path | None = None,
    guards_dir: Path | None = None,
    panes: set[str] | None = None,
    room_panes: list | None = None,
    status_fn=None,
    sender_fn=None,
    confirm_wait: float = CONFIRM_WAIT_S,
) -> DispatchResult:
    """Pre-flight every member, then deliver — or refuse the whole fan-out.

    Each performed delivery carries what `confirm` saw of it within `confirm_wait`
    seconds. An unconfirmed one is still `performed`: the keys were typed, and calling
    it undelivered would invite a second copy.

    `dry_run` runs the pre-flight and writes no rows, which is the mode to answer
    *would this land?* without the send that answers it destructively.

    `caller_room` is who is asking, and it must be passed by any caller that is not
    itself the session doing the asking. `None` reads the calling process's own room,
    which is right for the CLI — there the invocation *is* the session. It is wrong
    for a long-lived server, which would otherwise authenticate for its whole life as
    whatever room its shell happened to be in, and refuse every other room with a
    message naming a room the operator is not in. Such a caller passes `""`, which
    says roomless deliberately rather than by omission.
    """
    if not text.strip():
        raise DispatchRefused("nothing to dispatch — an empty message still costs "
                              "every recipient a turn")
    # Before the roster is even read: who is asking is a precondition for the fan-out
    # meaning anything, and it is cheaper to refuse than to pre-flight.
    sender, authority = authenticate(room, sender, operator=operator,
                                     caller_room=caller_room)
    targets = preflight(
        room, scopes, config_dir=config_dir, pins_file=pins_file, panes=panes,
        room_panes=room_panes, status_fn=status_fn,
    )
    if not targets:
        raise DispatchRefused(
            f"room `{room}` has no live members to dispatch to — a room whose members "
            "have exited is not a room that can be announced to"
        )

    blocked = [target for target in targets if not target.deliverable]
    if blocked and not partial:
        detail = "; ".join(
            f"`{target.name or target.scope}` {target.refusal}" for target in blocked
        )
        raise DispatchRefused(
            f"refusing the whole fan-out: {len(blocked)} of {len(targets)} target(s) "
            f"cannot be delivered to — {detail}. A partial announcement makes a "
            "member's silence ambiguous between a decline and never having been "
            "asked; re-run with --partial to accept that and record who missed it."
        )

    undelivered = [target.name or target.scope for target in blocked]
    send = sender_fn or _send
    root = config_dir or pin.room_config_dir(room)

    deliveries: list[Delivery] = []
    watches: dict[int, _Watch] = {}
    for target in targets:
        if not target.deliverable:
            deliveries.append(Delivery(target=target, performed=False))
            continue
        if dry_run:
            deliveries.append(Delivery(target=target, performed=False,
                                       error="dry run"))
            continue
        # Claude Code only, because only it publishes a descriptor and a transcript
        # `confirm` can read. A Cursor target stays unconfirmed.
        watch = (_Watch(target, root / "projects")
                 if submit and target.harness == "claude" else None)
        error = send(target.pane, text, submit)
        if watch is not None and not error:
            watches[len(deliveries)] = watch
        confirmation = "" if error else UNCONFIRMED if submit else NOT_SUBMITTED
        deliveries.append(Delivery(target=target, performed=not error, error=error,
                                   confirmation=confirmation))

    # After the last send, not between them: one member's silence must not hold the
    # message back from the next.
    if watches:
        confirm(list(watches.values()), text, root, confirm_wait)
    for at, watch in watches.items():
        deliveries[at] = replace(deliveries[at], confirmation=watch.confirmation,
                                 updated_delta=watch.updated_delta)

    handle = dispatch_id(room, sender, text, targets)
    result = DispatchResult(
        room=room, sender=sender, handle=handle,
        deliveries=tuple(deliveries), undelivered=tuple(undelivered),
        dry_run=dry_run,
    )
    if not dry_run:
        _append_rows(
            [
                _row(room, sender, handle, len(targets), delivery, undelivered,
                     authority)
                for delivery in deliveries
            ],
            guards_dir,
        )
    return result
