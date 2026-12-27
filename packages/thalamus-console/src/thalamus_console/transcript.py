"""The console's read view: a roster window, resolved to the session transcript
running in it, projected into a feed of prose and collapsed tool calls.

Why this exists next to `capture()`. The pane mirror shows a *rendering* of a
session — a fixed-width repaint of whatever the TUI last drew, with colours
stripped by tmux and no structure left to act on. Claude Code writes the thing
that rendering came from to `~/.claude/projects/<slug>/<session_id>.jsonl`, one
JSON record per line, and reading that instead is what lets the phone show
flowing prose with an `Edit src/foo.py` chip where a forty-line diff used to be.

Two properties of that file make this practical, both measured on this box
(2026-08-09):

  * It is append-only. Prefix bytes never change and the inode is stable across
    a run; mutable state (`mode`, `relocated`, `worktree-state`) is re-appended
    rather than rewritten, so one transcript can hold hundreds of `mode` rows
    under last-wins semantics. A reader can therefore hold a byte offset and
    only ever read forward.
  * It is written at *turn* granularity, not token granularity — silent for the
    whole duration of an assistant block, then a jump. That is a feature here,
    not a lag to engineer around: text lands as finished blocks instead of
    reflowing under the reader mid-sentence, which is the specific thing that
    makes the pane mirror hard to read on a phone while a session streams.

What it deliberately cannot do is replace the pane.
A pending permission prompt is never written to the transcript at all: nothing
is recorded while the dialog is on screen, and a rejection surfaces only
afterwards, as `tool_result` text. So a transcript reader sees a `tool_use` with
no result and cannot distinguish "still running" from "blocked, waiting on you",
which is the one state the roster console exists to surface. The read view is a
second view, and `capture()` stays the source of truth for acting.
"""

from __future__ import annotations

import calendar
import json
import os
import re
import time
from collections import deque
from datetime import datetime
from dataclasses import dataclass, field
from pathlib import Path

from thalamus.harness.extraction import asked_questions
from thalamus.harness.transcripts import CLAUDE_PROJECTS, peer_origin, tool_result_text

from thalamus_console import media as md
from thalamus_console.background import Background
from thalamus_console.background import counts_words as background_counts
from thalamus_console import voices
from thalamus_console.phrase import label as tool_label
from thalamus_console.prompt_cache import is_compaction, usage_of

PINS = Path.home() / ".thalamus" / "pins" / "pins.jsonl"

# How much of a feed we keep per session. This bounds server memory, and with it how
# far back a page can load: a page keeps what it already holds, so one left open can
# show more.
MAX_ITEMS = 400

# Tool results are shown collapsed; this is the size of what an expand reveals.
# Capped in both directions because one `Read` of a large file would otherwise
# outweigh the entire rest of the feed.
RESULT_CHAR_CAP = 2000
RESULT_LINE_CAP = 40

# The one-line trace of a result that rides along with the feed itself.
PREVIEW_CAP = 160

# What a prompt Claude Code queues opens with when it is not the operator's: another
# session's message, a background task's notice, a subagent's message (A0280,
# cites-as-live). The queue mirror keeps the last QUEUE_CAP entries.
HARNESS_PROMPT_TAGS = ("<cross-session-message", "<task-notification", "<agent-message")
QUEUE_CAP = 50

# Items delivered on a cold open. Older ones stay on the server until the reader
# scrolls up to them (`Feed.from_item`).
COLD_OPEN_ITEMS = 60

# Media found in one session, kept apart from the item deque so a render from 400 items
# ago is still in the session's media list after its turn has scrolled out of the feed.
MAX_MEDIA = 1000
# The tools whose success proves the file at their `file_path` was written.
WRITERS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
# The tools whose success proves the file existed: the writers, and a Read. An entry
# they produced is `made`, so once the file is gone it reads "no longer at this path";
# a path a command or a reply named reads "no file at this path", since nothing shows
# it was ever there. A pasted picture whose source the transcript names is the one
# other proof (`_image_sources`).
PROVERS = (*WRITERS, "Read")

# Paths one tool result may contribute. An `ls` of a frames directory names hundreds,
# and each is a stat; past this the rest of the listing is not media worth a tile.
MEDIA_PER_RESULT = 60

# What Claude Code writes in place of a picture pasted into its prompt, and the meta
# record it appends naming the file the picture came from (measured 2026-11-28 on
# Claude Code 2.1.332). The marker is dropped from the operator's text because the
# picture itself is drawn in its place.
# The work line's words: what a run's calls are counted as, by tool. An MCP tool is
# counted under its server's name and any other tool under its own name; neither is
# pluralised, since a name is not a noun the line can inflect.
KIND_WORDS = {"Read": ("read", "reads"), "Edit": ("edit", "edits"),
              "MultiEdit": ("edit", "edits"), "NotebookEdit": ("edit", "edits"),
              "Write": ("write", "writes"), "Bash": ("command", "commands"),
              "Grep": ("search", "searches"), "Glob": ("search", "searches"),
              "WebFetch": ("web call", "web calls"), "WebSearch": ("web call", "web calls"),
              "Agent": ("agent", "agents"), "Task": ("agent", "agents")}
# At most this many kinds are named on a closed line; the rest are counted as "N more".
# An open line names every kind.
LINE_KINDS = 3

IMAGE_MARKER = re.compile(r"\s*\[Image #\d+\]")
IMAGE_SOURCE = re.compile(r"^\[Image: source: (.+)\]$")

# Ledger rows are matched to a legacy pane by process start time. The hook fires
# ~1s after exec (measured: +1s on all four live windows), so the row lands just
# after the process; the slack absorbs a loaded box without reaching the next
# spawn in a burst.
LEGACY_SKEW_SECONDS = 30.0

# What Claude Code returns, as an error result, for a call its auto mode classifier
# refused, and for one the classifier gave no verdict on (A0313, cites-as-live). The
# first is a refusal and names its category in brackets; the second is not a judgment
# at all, and the session may issue the call again.
CLASSIFIER_DENIED = "Permission for this action was denied by the Claude Code auto mode classifier."
CLASSIFIER_REASON = re.compile(r"Reason: \[([^\]\n]+)\]")
CLASSIFIER_NO_VERDICT = "The server-side auto mode classifier gave no verdict for "
# A refused call's `call` fact is its command or its call line, cut here.
REFUSED_CALL_CAP = 600


def classifier_outcome(text: str) -> tuple[str, str] | None:
    """`("blocked", category)` for a classifier refusal, `("not_run", "")` for a call
    it gave no verdict on, None for any other error. The category is spelled exactly
    as Claude Code spells it."""
    lead = text.lstrip()
    if lead.startswith(CLASSIFIER_DENIED):
        m = CLASSIFIER_REASON.search(lead, len(CLASSIFIER_DENIED))
        return "blocked", m.group(1).strip() if m else ""
    if lead.startswith(CLASSIFIER_NO_VERDICT):
        return "not_run", ""
    return None


def project_slug(cwd: str) -> str:
    """The `~/.claude/projects` directory name for a working directory.

    Claude Code flattens the absolute path, rewriting `/`, `.` and `_` each to a
    single `-` and preserving case: `/home/op/.claude/plugins` becomes
    `-home-op--claude-plugins`. Verified against real directories.
    """
    out = []
    for ch in cwd:
        out.append("-" if ch in "/._" else ch)
    return "".join(out)


def transcript_path(session_id: str, cwd: str) -> Path | None:
    """Locate a session's transcript file.

    The slug is a fast path, not the contract. A session that enters a worktree
    mid-run appends a `relocated` record but keeps writing to the directory
    derived from its *starting* cwd, and the ledger stores that starting cwd — so
    the slug is normally right. The glob is the fallback that keeps this working
    if the flattening rule ever changes or the recorded cwd disagrees, since the
    filename is the session id and that is unambiguous on its own.
    """
    if not session_id:
        return None
    if cwd:
        direct = CLAUDE_PROJECTS / project_slug(cwd) / f"{session_id}.jsonl"
        if direct.is_file():
            return direct
    if not CLAUDE_PROJECTS.is_dir():
        return None
    for found in CLAUDE_PROJECTS.glob(f"*/{session_id}.jsonl"):
        return found
    return None


class LedgerIndex:
    """`pins.jsonl`, tailed, indexed by the pane each session was launched into.

    The ledger is append-only and already ~170KB, so it is read forward from a
    saved offset rather than re-parsed on every poll. Last row wins per pane:
    when a console recycle respawns a window the pane id is preserved, so the
    replacement session simply appends a fresher row under the same key.
    """

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or PINS
        self._offset = 0
        self._buffer = b""
        self._by_pane: dict[str, dict] = {}
        self._rows: list[dict] = []

    def refresh(self) -> None:
        try:
            size = self.path.stat().st_size
        except OSError:
            return
        if size < self._offset:  # truncated or replaced; start over
            self._offset, self._buffer, self._by_pane, self._rows = 0, b"", {}, []
        if size == self._offset:
            return
        try:
            with self.path.open("rb") as fh:
                fh.seek(self._offset)
                chunk = fh.read()
                self._offset = fh.tell()
        except OSError:
            return
        # Carried as bytes and decoded per complete line: a poll can end inside a
        # multi-byte character of a row still being appended.
        lines = (self._buffer + chunk).split(b"\n")
        self._buffer = lines.pop()
        for raw in lines:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict) or not row.get("session_id"):
                continue
            # `event` rows (engaged/…) carry no launch facts and must not
            # overwrite the row that does.
            if row.get("event"):
                continue
            pane = row.get("tmux_pane") or ""
            if pane:
                self._by_pane[pane] = row
            self._rows.append(row)

    def by_pane(self, pane_id: str) -> dict | None:
        return self._by_pane.get(pane_id) if pane_id else None

    def legacy_match(self, scope: str, cwd: str, started_at: float) -> dict | None:
        """Resolve a session started before the hook recorded pane ids.

        Deliberately narrow: the row must sit within a launch-sized window of the
        process start, and it must be the only one that does. An unbounded
        "newest row at or after start" would be wrong in the common case rather
        than the rare one — every *later* session sharing this scope and cwd also
        satisfies it, so a window would drift onto its successor's transcript the
        moment a second one launched.

        The cost of the narrow rule is that a legacy session which has since run
        `/clear` (a new session id, a new file, minted mid-process) resolves to
        nothing. That is the right trade: this path only serves windows that
        predate the pane id in the ledger, it stops serving them the moment they
        are recycled, and showing the wrong session's transcript is worse than
        showing none.

        Only rows with no pane id are candidates. A row that names a pane is not a
        legacy row: it belongs to that pane, which `by_pane` resolves, and handing
        it to a window with no row of its own would show a live neighbour's session
        under the wrong window.
        """
        if not started_at:
            return None
        hits = [
            row for row in self._rows
            if not row.get("tmux_pane")
            and row.get("scope") == scope
            and row.get("cwd") == cwd
            and abs(_row_epoch(row) - started_at) <= LEGACY_SKEW_SECONDS
        ]
        return hits[0] if len(hits) == 1 else None


def _row_epoch(row: dict) -> float:
    """Ledger timestamps are UTC. `timegm`, not `mktime` — the latter reads the
    struct as local time and would skew every comparison by the box's offset,
    silently and by a different amount either side of a DST boundary."""
    ts = row.get("ts") or ""
    try:
        return calendar.timegm(time.strptime(ts, "%Y-%m-%dT%H:%M:%SZ"))
    except (ValueError, TypeError):
        return 0.0


def pane_started_at(pane_pid: int) -> float:
    """Process start, as epoch seconds. The `/proc/<pid>` directory is created
    with the process, so its mtime is the start time to within a second — enough
    for a join with a ±30s window, and it needs no boot-time arithmetic."""
    try:
        return os.stat(f"/proc/{pane_pid}").st_mtime
    except OSError:
        return 0.0


def resolve(pane_id: str, scope: str, cwd: str, pane_pid: int,
            ledger: LedgerIndex) -> tuple[str, Path | None, str] | None:
    """(session_id, transcript path, launch cwd) for the session in a window.

    The cwd returned is the ledger's — where the session *started*, which is both
    what names its transcript directory and what its tool paths are relative to.
    The pane's current directory can differ (a worktree entered mid-run) and is
    only ever an input to the fallback match.

    Two failures live here and they are not the same failure. `None` means the
    window could not be identified at all — no ledger row, or a fallback that
    refused because two windows share a scope and a directory. A row with a `None`
    path means the opposite: the session is known, and it simply has not written a
    transcript yet. Claude Code creates the JSONL on the first turn, so every
    freshly spawned window sits in that state until someone types into it.
    Collapsing the two told the operator a brand-new window was ambiguous, which
    is both wrong and alarming — the console knows exactly which session it is.
    """
    ledger.refresh()
    row = ledger.by_pane(pane_id)
    if row is None and pane_pid:
        row = ledger.legacy_match(scope, cwd, pane_started_at(pane_pid))
    if row is None:
        return None
    session_id = row.get("session_id") or ""
    launch_cwd = row.get("cwd") or ""
    return session_id, transcript_path(session_id, launch_cwd), launch_cwd


def _fold(text: object) -> str:
    return " ".join(str(text).split())


def _description(block: dict) -> str:
    """The `description` a call's input carries, or "" when it carries none."""
    inp = block.get("input")
    desc = inp.get("description") if isinstance(inp, dict) else None
    return desc.strip() if isinstance(desc, str) else ""


def call_line(block: dict) -> str:
    """A tool call as the read view's row says it: the name and the whole input.

    The same shape as `extraction.tool_use_line`, which clips at 300 characters for
    the extractor's digest. The read view cuts nothing (mockup "Console activity — the
    work line", v2: long lines wrap), so this keeps every character and folds only
    whitespace, newlines included, to single spaces; the call's details sheet shows the
    input as written.
    """
    name = block.get("name", "?")
    tool_input = block.get("input") or {}
    for key in ("file_path", "notebook_path", "path", "pattern", "url"):
        if tool_input.get(key):
            return f"{name} {_fold(tool_input[key])}"
    if tool_input.get("command"):
        return f"{name} $ {_fold(tool_input['command'])}"
    if tool_input.get("description"):
        return f"{name} — {_fold(tool_input['description'])}"
    asked = asked_questions(tool_input)
    if asked:
        more = f" (+{len(asked) - 1} more)" if len(asked) > 1 else ""
        return f"{name} — {_fold(asked[0]['question'])}{more}"
    return f"{name} {_fold(json.dumps(tool_input, default=str))}"


def shorten(summary: str, cwd: str) -> str:
    """Drop the working directory from a tool summary.

    Every path in a session rooted at one repo starts with the same 25 characters,
    and the Bash tool prefixes commands with a `cd` to that same directory. On a
    phone that prefix is most of the visible width of the line while carrying none
    of the information — the whole point of the chip is which file, which command.
    """
    if not cwd:
        return summary
    # Only where a path starts. After any other character the same text is the inside
    # of a longer path (`/mnt/backup/repo/a.py`, `"$DEST"/repo/a.py`) or another
    # machine's (`host:/repo/a.py`), and cutting it there names a different file.
    return re.sub(
        rf"""(?<![^\s"'`=(<>,;|&\[{{])(?<![\w}})./]["']){re.escape(cwd)}/""",
        "", summary.replace(f"cd {cwd}; ", ""))


def _cap_result(text: str) -> tuple[str, bool]:
    """Trim a tool result for display, preserving line structure.

    Deliberately not `extraction._clip`, which collapses all whitespace to single
    spaces — correct for a one-line summary, destructive for the diffs, file
    contents and command output this is showing.
    """
    truncated = False
    lines = text.split("\n")
    if len(lines) > RESULT_LINE_CAP:
        lines = lines[:RESULT_LINE_CAP]
        truncated = True
    out = "\n".join(lines)
    if len(out) > RESULT_CHAR_CAP:
        out = out[:RESULT_CHAR_CAP]
        truncated = True
    return out, truncated


_SHAPE_ERRORS = (AttributeError, TypeError, KeyError, IndexError, ValueError)
"""What a reader raises on a record whose fields are not the types it reads them as."""


@dataclass
class Feed:
    """One session's transcript, tailed and projected into display items.

    Items are assigned a stable `id` and a `seq` that bumps whenever the item
    changes, so the client can ask for everything after the last `seq` it saw and
    still receive a *late* update to an old item — which is the normal case here,
    since a tool call is emitted pending and only resolves when its result lands
    in a later record.
    """

    session_id: str
    path: Path
    cwd: str = ""
    offset: int = 0
    buffer: bytes = b""
    seq: int = 0
    next_id: int = 1
    mode: str = ""
    permission_mode: str = ""
    agent: str = ""
    items: deque = field(default_factory=lambda: deque(maxlen=MAX_ITEMS))
    _by_tool_id: dict = field(default_factory=dict)
    # The operator's turns, counted on the main thread. Every item carries the turn it
    # belongs to, which is what the media list groups by and jumps back to.
    turn: int = 0
    # Every media entry, oldest first, and where each one's bytes come from. The public
    # dict is what the wire carries — the same object sits in its host item's `media`,
    # so a state change is one write — and the source stays server-side.
    media: deque = field(default_factory=lambda: deque(maxlen=MAX_MEDIA))
    _sources: dict = field(default_factory=dict)
    next_media: int = 1
    # Tool calls on the main thread since the last prose, whose media moves under that
    # prose when it lands; named outputs not yet on disk; pasted pictures waiting for
    # the meta record that names their file; paths already drawn this turn.
    _floating: list = field(default_factory=list)
    _rendering: list = field(default_factory=list)
    _awaiting_source: list = field(default_factory=list)
    _turn_paths: set = field(default_factory=set)
    _inputs: dict = field(default_factory=dict)
    _record_offset: int = 0
    _record_ts: str = ""
    # The work line. A run is the main thread's tool calls (and thinking) between two
    # things the reader reads: prose, an operator turn, or a question. Each call and
    # thinking item carries its run's id; `runs` holds what the line says about it.
    runs: dict = field(default_factory=dict)
    next_run: int = 1
    _run: int | None = None
    # Where each call's input sits in the transcript, read back only when the reader
    # opens that call: (byte offset of its record, index of its block).
    _call_input: dict = field(default_factory=dict)
    # The newest record time seen, and the time of the last thing the reader reads
    # (an operator turn, prose, a question's answer): a run's time counts from it.
    _latest: float | None = None
    _mark: float | None = None
    # Claude Code's prompt queue, mirrored from its `queue-operation` records, every
    # entry in order (A0280, cites-as-live): `queued` is the operator's still waiting.
    _queue: list = field(default_factory=list)
    # A subagent's report card by the agent's id, and the run time its own notice
    # reported before the card arrived: the notice folds into the card whichever
    # lands first.
    _reports: dict = field(default_factory=dict)
    _agent_ran: dict = field(default_factory=dict)
    # A background agent's id and its Agent call's description, read when the call's
    # result says it launched: the report it hands back names the agent, not the call.
    _agent_titles: dict = field(default_factory=dict)
    # The notice the last compaction boundary drew, waiting for its summary.
    _compaction: dict | None = None
    # The same notice, waiting for Claude Code's own line about it until the next turn.
    _compaction_said: dict | None = None
    # What is still running in the background (the read view's strip), and a tail on
    # each running subagent's own transcript for the strip row's second line.
    _bg: Background | None = None
    _subtails: dict = field(default_factory=dict)
    # The newest main-thread call's usage, the lifetime of the newest one that wrote to
    # the cache, and whether a compaction came after it: what tells a turn that read
    # its whole context in fresh because the cache had expired (designer, frame 15d).
    _usage: dict | None = None
    _usage_ttl: int | None = None
    _usage_compacted: bool = False

    def _now(self) -> float | None:
        """The current record's timestamp as epoch seconds, or None without one."""
        return _epoch(self._record_ts)

    def _end_run(self, mark: bool = False) -> None:
        self._run = None
        if mark:
            self._mark = self._latest

    @property
    def mark(self) -> float | None:
        """When the last thing the reader reads was written (epoch seconds)."""
        return self._mark

    @property
    def queued(self) -> list[dict]:
        """The operator's prompts Claude Code holds while a turn runs, oldest first."""
        return [{"text": e["text"], "since": e["since"]} for e in self._queue if e["human"]]

    def _queue_op(self, record: dict) -> None:
        mirror_queue(self._queue, record, self._now())

    def last_main(self) -> dict | None:
        """The newest item on the main thread."""
        for item in reversed(self.items):
            if not item.get("sidechain"):
                return item

    @property
    def tasks(self) -> Background:
        """This session's background tasks, fed by `refresh` with every main-thread
        record (`background.py`)."""
        if self._bg is None:
            self._bg = Background(
                lambda tid: (self._by_tool_id.get(tid) or {}).get("id"))
        return self._bg

    def background(self, phrase_of=lambda summary: None) -> list[dict]:
        """The strip's rows (`/api/read`'s `background`), each agent's with its second
        line, `sub`, when its own transcript says something (designer, frame 13b).

        `sub` is the agent's own background work while it has any ("waiting on 2
        shells of its own"), or else its newest call the way a call row says it: the
        tool's name and the call's description or its cached phrase
        (`phrase_of(summary)`). A subagent's calls are never sent to be phrased
        (phrase.py), so a call with neither gives no `sub`: the tool's name alone tells
        the reader nothing. Nor does an agent whose transcript is not on disk.
        """
        rows = self.tasks.running()
        live = {r["id"] for r in rows if r["kind"] == "agent"}
        for gone in set(self._subtails) - live:
            del self._subtails[gone]
        for row in rows:
            if row["kind"] != "agent":
                continue
            tail = self._subtails.get(row["id"])
            if tail is None:
                path = self.path.with_suffix("") / "subagents" / f"agent-{row['id']}.jsonl"
                tail = self._subtails[row["id"]] = SubagentTail(path)
            sub = tail.sub(self.cwd, phrase_of)
            if sub:
                row["sub"] = sub
        return rows
        return None

    def _join_run(self, item: dict) -> None:
        """File a main-thread call or thinking item under the open run, opening one
        if none is."""
        if item.get("sidechain"):
            return
        if self._run is None:
            self._run = self.next_run
            self.next_run += 1
            self.runs[self._run] = {"id": self._run, "items": [], "seq": self.seq,
                                    "anchor": self._mark}
            # Bounded with the items: a run whose items have all scrolled out of the
            # deque is never drawn again.
            if len(self.runs) > MAX_ITEMS:
                for rid in sorted(self.runs)[: len(self.runs) - MAX_ITEMS]:
                    del self.runs[rid]
        item["run"] = self._run
        self.runs[self._run]["items"].append(item)
        self.runs[self._run]["seq"] = self.seq

    def run_line(self, rid: int) -> dict | None:
        """What a run's line says, composed here so the client only prints it.

        `all_parts` are (count, word) pairs for every kind, in the order the kinds
        first appear, which an open line prints; `parts` are the first LINE_KINDS of
        them and `more` counts the calls of every other kind, which a closed line
        prints; `failed` counts calls that ended in an error. `start` is when the
        thing before the run
        was read (the prompt, the prose, the answer), or its first call's start when
        that is unknown; `end` is its last call's end (epoch seconds, None while a call
        is open); `open` is the id of the call open now, if any. Thinking is listed but
        never counted.
        """
        run = self.runs.get(rid)
        if run is None:
            return None
        tools = [it for it in run["items"] if it["kind"] == "tool"]
        # A call auto mode refused or gave no verdict on never ran: it is counted apart,
        # as "1 blocked" or "1 not run", and under neither its kind nor failed.
        calls = [it for it in tools if "out_of" not in it]
        counts: dict = {}
        for it in calls:
            word = kind_word(it["name"])
            counts[word] = counts.get(word, 0) + 1
        all_parts = [[n, word[1] if n != 1 else word[0]] for word, n in counts.items()]
        more = sum(n for n, _ in all_parts[LINE_KINDS:])
        starts = [it["start"] for it in calls if it.get("start") is not None]
        open_ = [it for it in calls if it["status"] == "pending"]
        ends = [it["end"] for it in calls if it.get("end") is not None]
        return {
            "id": rid,
            "calls": len(calls),
            "parts": all_parts[:LINE_KINDS],
            "all_parts": all_parts,
            "more": more,
            "failed": sum(1 for it in calls if it["status"] == "error"),
            "blocked": sum(1 for it in tools if it["status"] == "blocked"),
            "not_run": sum(1 for it in tools if it["status"] == "not_run"),
            "start": run.get("anchor") if run.get("anchor") is not None
                     else (min(starts) if starts else None),
            "end": None if open_ else (max(ends) if ends else None),
            "open": open_[-1]["id"] if open_ else None,
            "trailing": rid == self._last_run(),
        }

    def _last_run(self) -> int | None:
        """The run nothing readable has followed yet: the one a working session is in."""
        for item in reversed(self.items):
            if item.get("sidechain"):
                continue
            return item.get("run") or item.get("out_of")
        return None

    def call_input(self, item_id: int) -> tuple[str, str] | None:
        """A call's full input, read back from its own line, and the label it goes
        under: `command` for a shell command, `input` for anything else."""
        loc = self._call_input.get(item_id)
        if loc is None:
            return None
        offset, i = loc
        try:
            with self.path.open("rb") as fh:
                fh.seek(offset)
                record = json.loads(fh.readline().decode("utf-8", errors="replace"))
            block = record["message"]["content"][i]
            data = block.get("input") or {}
        except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
            return None
        if block.get("name") == "Bash" and isinstance(data.get("command"), str):
            return "command", data["command"]
        return "input", json.dumps(data, indent=2, ensure_ascii=False)

    def _emit(self, item: dict) -> dict:
        self.seq += 1
        item["id"] = self.next_id
        item["seq"] = self.seq
        self.next_id += 1
        self.items.append(item)
        return item

    def _touch(self, item: dict) -> None:
        self.seq += 1
        item["seq"] = self.seq

    def refresh(self) -> None:
        """Read every complete record appended since the last call.

        Read as bytes so each record's byte offset is known: a picture the transcript
        holds inline is served by re-reading its one line from that offset, instead of
        keeping hundreds of kilobytes of base64 per picture in memory for a feed that
        mostly never opens them.
        """
        self._check_rendering()
        try:
            size = self.path.stat().st_size
        except OSError:
            return
        if size < self.offset:
            self.offset, self.buffer = 0, b""
            self.items.clear()
            self._by_tool_id.clear()
            self._inputs.clear()
            self.media.clear()
            self._sources.clear()
            self._floating, self._rendering, self._awaiting_source = [], [], []
            self._turn_paths = set()
            self.turn = 0
            self._queue = []
            self._bg = None
            self._subtails = {}
            self._usage, self._usage_ttl, self._usage_compacted = None, None, False
        if size == self.offset:
            return
        try:
            with self.path.open("rb") as fh:
                fh.seek(self.offset)
                chunk = fh.read()
        except OSError:
            return
        pos = self.offset - len(self.buffer)
        self.offset += len(chunk)
        lines = (self.buffer + chunk).split(b"\n")
        # A record can in principle be observed mid-write; the trailing fragment
        # is carried rather than parsed.
        self.buffer = lines.pop()
        for raw in lines:
            at = pos
            pos += len(raw) + 1
            if not raw.strip():
                continue
            try:
                record = json.loads(raw.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            self._record_offset = at
            self._record_ts = (record.get("timestamp") or "") if isinstance(record, dict) else ""
            now = self._now()
            if now is not None and (self._latest is None or now > self._latest):
                self._latest = now
            # The offset is already past the whole chunk, so a record that raises
            # here would take every record after it in the chunk with it, for the
            # life of the feed. Valid JSON in a shape the readers do not expect (a
            # `message` that is a string, a `content` that is not a list) is skipped
            # the way a line that is not JSON is.
            try:
                self._ingest(record)
            except _SHAPE_ERRORS:
                pass
            if isinstance(record, dict) and not record.get("isSidechain"):
                try:
                    self.tasks.ingest(record, now)
                except _SHAPE_ERRORS:
                    pass

    def _ingest(self, record: dict) -> None:
        if not isinstance(record, dict):
            return
        kind = record.get("type")

        # State records. Unlike the pane mirror, the transcript actually carries
        # the permission mode, so the read view can show it instead of leaving
        # the operator to read it off a footer that may have scrolled.
        if kind == "mode":
            self.mode = record.get("mode") or self.mode
            return
        if kind == "permission-mode":
            self.permission_mode = record.get("permissionMode") or self.permission_mode
            return
        if kind == "agent-setting":
            self.agent = record.get("agentSetting") or self.agent
            return
        if kind == "attachment":
            self._queued_command(record)
            return
        if kind == "queue-operation":
            self._queue_op(record)
            return
        if is_compaction(record):
            self._usage_compacted = True
            self._end_run()
            self._compaction = self._emit({
                **voices.compaction(record.get("compactMetadata") or {}),
                "kind": "notice", "summary": "", "summary_lines": 0,
                "sidechain": False, "turn": self.turn})
            self._compaction_said = self._compaction
            return
        if kind == "system" and record.get("subtype") == "informational" \
                and not record.get("isSidechain"):
            self._compaction_line(record.get("content"))
            return
        if kind not in ("user", "assistant"):
            return
        if kind == "assistant" and not record.get("isSidechain"):
            self._compaction_said = None
            self._cache_reread(record)

        sidechain = bool(record.get("isSidechain"))
        message = record.get("message") or {}
        content = message.get("content")

        if kind == "user" and record.get("isCompactSummary"):
            # The summary a compaction writes is not his turn: it fills the notice its
            # boundary drew, and draws one itself when no boundary came first.
            if not sidechain:
                self._compacted(content)
            return
        if kind == "user":
            # A bare string is the operator typing; a list is tool results coming
            # back, or the operator typing with a picture pasted in. Meta records are
            # the harness talking to itself — except the one that names a pasted
            # picture's file, which is the only place that path is written.
            origin = peer_origin(record)
            if origin is not None and not sidechain:
                # Another session's message, or a subagent's report, starts a turn the
                # way the operator's does: a session driven entirely by peers would
                # otherwise file every file it made under "turn 0". It is drawn as
                # what it is, never as his prompt.
                self._new_turn()
                self._peer(origin, content if isinstance(content, str) else "")
                return
            if isinstance(content, str):
                text = content.strip()
                if text and not record.get("isMeta"):
                    if sidechain or not self._not_his(text, new_turn=True):
                        self._operator_turn(text, [], sidechain)
                return
            if isinstance(content, list):
                if record.get("isMeta"):
                    self._image_sources(content)
                    return
                texts, images, results = [], [], False
                for i, block in enumerate(content):
                    if not isinstance(block, dict):
                        continue
                    btype = block.get("type")
                    if btype == "tool_result":
                        results = True
                        self._resolve_tool(block, i)
                        self._agent_launched(record, block)
                    elif btype == "text":
                        texts.append(block.get("text") or "")
                    elif btype == "image":
                        images.append(i)
                # A list carrying tool results is the harness returning them, whatever
                # else rides along; only a list without one is the operator typing.
                if not results:
                    text = IMAGE_MARKER.sub("", "\n".join(texts)).strip()
                    if text or images:
                        self._operator_turn(text, images, sidechain)
            return

        if not isinstance(content, list):
            return
        for index, block in enumerate(content):
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                text = (block.get("text") or "").strip()
                if text:
                    if not sidechain:
                        self._end_run(mark=True)
                    item = self._emit({"kind": "prose", "text": text, "sidechain": sidechain,
                                       "turn": self.turn})
                    self._prose_media(item, text)
            elif btype == "thinking":
                text = (block.get("thinking") or "").strip()
                if text:
                    item = self._emit({"kind": "thinking", "text": text,
                                       "sidechain": sidechain, "turn": self.turn})
                    self._join_run(item)
            elif btype == "tool_use":
                # A question to the operator is the one tool call the reader must
                # act on rather than watch, so it travels with its options instead
                # of being collapsed to a chip like the rest. The dialog itself is
                # a TUI modal and writes nothing while it is up — but the question
                # was written here the moment it was asked, so the read view can
                # show it in full for the whole time the session sits blocked.
                ask = asked_questions(block.get("input") or {})
                if ask and not sidechain:
                    # A question is never folded into a line: it ends the run before
                    # it, and work after it starts a new one.
                    self._end_run()
                item = self._emit({
                    "kind": "tool",
                    "name": block.get("name") or "?",
                    "summary": shorten(call_line(block), self.cwd),
                    # The call's own account of itself, which every Bash and Agent
                    # call writes; the read view's row shows it as written.
                    "description": _description(block),
                    "status": "pending",
                    "ask": ask,
                    "result": "",
                    "truncated": False,
                    "sidechain": sidechain,
                    "turn": self.turn,
                    "start": self._now(),
                    "end": None,
                })
                if ask:
                    if not sidechain:
                        self._end_run()
                else:
                    self._join_run(item)
                self._call_input[item["id"]] = (self._record_offset, index)
                if len(self._call_input) > MAX_ITEMS * 2:
                    floor = self.items[0]["id"] if self.items else 0
                    self._call_input = {k: v for k, v in self._call_input.items()
                                        if k >= floor}
                tool_id = block.get("id")
                if tool_id:
                    self._by_tool_id[tool_id] = item
                self._tool_use_media(item, block)

    def _resolve_tool(self, block: dict, index: int = 0) -> None:
        item = self._by_tool_id.get(block.get("tool_use_id"))
        if item is None:
            return
        full = tool_result_text(block)
        text, truncated = _cap_result(full)
        item["result"] = text
        item["truncated"] = truncated
        item["status"] = "error" if block.get("is_error") else "done"
        item["end"] = self._now()
        outcome = classifier_outcome(full) if block.get("is_error") else None
        if outcome is not None:
            self._refused(item, *outcome)
        if item.get("ask") and not item.get("sidechain"):
            self._mark = self._latest      # the answer: the next run counts from it
        self._tool_result_media(item, block, index, full)
        self._touch(item)
        run = self.runs.get(item.get("run") or item.get("out_of"))
        if run is not None:
            run["seq"] = self.seq

    def _refused(self, item: dict, status: str, reason: str) -> None:
        """A call auto mode refused, or gave no verdict on (designer, frames 14, 14b).

        It is neither done nor failed: the call never ran. It leaves its work line, which
        counts it apart (`run_line`), and is drawn as a notice row under that line from
        the words `voices.refusal` composes. None of the harness's own text travels: not
        its instructions to the model, not the tool_use_id, so the result is dropped.
        """
        item["status"] = status
        item["result"], item["truncated"] = "", False
        given = self.call_input(item["id"])
        call = given[1] if given and given[0] == "command" else item.get("summary", "")
        item["alert"] = {**voices.refusal(status, reason),
                         "call": call[:REFUSED_CALL_CAP]}
        rid = item.pop("run", None)
        if rid is not None:
            item["out_of"] = rid

    def _cache_reread(self, record: dict) -> None:
        """A notice under the turn whose call found the cache expired (frame 15d).

        Measured from usage, never predicted: the gap since the previous call outran
        that call's cache lifetime, no compaction came between, and less than half of
        the previous context was read from the cache. The number is what this call read
        in fresh. Some of the context can still come from the cache after an expiry —
        the system prompt and tools are shared with other sessions and stay warm
        through their traffic (A0312, cites-as-live) — so the sentence never says "all".
        """
        u = usage_of(record)
        if u is None:
            return
        prev, ttl, compacted = self._usage, self._usage_ttl, self._usage_compacted
        if prev is not None and u["id"] == prev["id"]:
            return
        if u["ttl"] is not None:
            self._usage_ttl = u["ttl"]
        self._usage, self._usage_compacted = u, False
        if prev is None or compacted or ttl is None:
            return
        if u["at"] - prev["at"] > ttl and u["read"] < prev["tokens"] / 2:
            self._end_run()
            self._emit({**voices.reread(u["fresh"]), "kind": "notice",
                        "sidechain": False, "turn": self.turn})

    # ---- media ----
    #
    # Where a media entry is drawn is decided here and not in the client: the client
    # draws `item["media"]` under the item and nothing else. A file a tool call made is
    # drawn under the prose that follows it in the same turn — the reply that says
    # "here is the title card" — and stays under the tool call only while no prose has
    # followed, which is exactly the case of a render still running.

    def _add_media(self, host: dict, path: Path | None, *, inline: tuple | None = None,
                   name: str = "", state: str = "", kind: tuple[str, str] | None = None,
                   caption_path: bool = False) -> dict | None:
        key = str(path) if path is not None else None
        if key is not None and key in self._turn_paths:
            return None
        kind = kind or (md.kind_of(key) if key else None)
        if kind is None:
            return None
        size = md.file_size(path) if path is not None else None
        if not state:
            state = "ok" if (size is not None or inline is not None) else "missing"
        entry = {
            "m": self.next_media,
            "type": kind[0],
            "word": kind[1],
            "name": name or (path.name if path is not None else "picture"),
            "short": md.tildify(shorten(key, self.cwd)) if key else "",
            "size": size,
            "state": state,
            "turn": self.turn,
            "item": host["id"],
            "ts": self._record_ts,
        }
        if caption_path:
            entry["caption"] = "path"
        if path is not None and size is not None:
            _facts(entry, path, size)
        self.next_media += 1
        self._keep(entry, {"path": key, "inline": inline})
        host.setdefault("media", []).append(entry)
        if key is not None:
            self._turn_paths.add(key)
        return entry

    def _keep(self, entry: dict, source: dict) -> None:
        if len(self.media) == self.media.maxlen:
            self._sources.pop(self.media[0]["m"], None)
        self.media.append(entry)
        self._sources[entry["m"]] = source

    def _drop(self, host: dict, entry: dict) -> None:
        if entry in host.get("media", []):
            host["media"].remove(entry)
        if entry in self.media:
            self.media.remove(entry)
        self._sources.pop(entry["m"], None)
        if entry in self._rendering:
            self._rendering.remove(entry)

    def _add_link(self, host: dict, url: str) -> None:
        if url in self._turn_paths:
            return
        self._turn_paths.add(url)
        entry = {"m": self.next_media, "type": "link", "word": "link", "name": url,
                 "short": url, "size": None, "state": "ok", "turn": self.turn,
                 "item": host["id"], "ts": self._record_ts}
        self.next_media += 1
        # Listed, never drawn: the prose already carries the link, linkified.
        self._keep(entry, {"path": None, "inline": None, "url": url})

    def source(self, m: int) -> dict | None:
        """Where media entry `m`'s bytes come from: `path`, `inline` or `url`."""
        return self._sources.get(m)

    def entry(self, m: int) -> dict | None:
        for e in self.media:
            if e["m"] == m:
                return e
        return None

    def inline_bytes(self, m: int) -> tuple[bytes, str] | None:
        """A picture the transcript holds as base64, read back from its own line."""
        import base64

        src = self._sources.get(m) or {}
        loc = src.get("inline")
        if not loc:
            return None
        offset, i, j = loc
        try:
            with self.path.open("rb") as fh:
                fh.seek(offset)
                record = json.loads(fh.readline().decode("utf-8", errors="replace"))
            # A typed turn's pictures are in its message; a mid-turn message's are in
            # the queued_command attachment's prompt.
            content = (record["message"]["content"] if "message" in record
                       else record["attachment"]["prompt"])
            block = content[i]
            if j >= 0:
                block = block["content"][j]
            source = block["source"]
            return base64.b64decode(source["data"]), source.get("media_type") or "image/png"
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            return None

    def has_item(self, item_id: int) -> bool:
        """Is this item still in the feed — can the media list jump back to it?"""
        return bool(self.items) and item_id >= self.items[0]["id"]

    def _new_turn(self) -> None:
        # The mark is the newest record time, not this one's: a mid-turn prompt's
        # attachment carries the time it was queued, and its `remove` the time it went in.
        self._end_run(mark=True)
        self._compaction_said = None
        self.turn += 1
        self._turn_paths = set()
        self._floating = []

    def _queued_command(self, record: dict) -> None:
        """The operator's message sent while a turn was running.

        Claude Code absorbs it into the running turn and records it only as a
        `queued_command` attachment, never as a `user` record, so without this the read
        view drops everything typed mid-turn, pictures included. Only the operator's
        own (`origin.kind == "human"`): peer messages and task notifications ride the
        same attachment and are not the operator talking.
        """
        att = record.get("attachment")
        if not isinstance(att, dict) or att.get("type") != "queued_command":
            return
        origin = att.get("origin") or {}
        prompt = att.get("prompt")
        sidechain = bool(record.get("isSidechain"))
        if origin.get("kind") != "human":
            # Absorbed into the running turn, so it ends the run it lands in and does
            # not start a turn of its own.
            if sidechain or not isinstance(prompt, str):
                return
            if origin.get("kind") == "peer":
                self._end_run()
                self._peer(origin, prompt)
            else:
                self._not_his(prompt.strip(), new_turn=False)
            return
        if isinstance(prompt, str):
            text = IMAGE_MARKER.sub("", prompt).strip()
            if text:
                self._operator_turn(text, [], sidechain)
            return
        if not isinstance(prompt, list):
            return
        texts, images = [], []
        for i, block in enumerate(prompt):
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                texts.append(block.get("text") or "")
            elif block.get("type") == "image":
                images.append(i)
        text = IMAGE_MARKER.sub("", "\n".join(texts)).strip()
        if text or images:
            self._operator_turn(text, images, sidechain)

    def _not_his(self, text: str, *, new_turn: bool) -> bool:
        """Draw `text` as what it is when the harness wrote it into his slot.

        True when it was one of those kinds (and is now drawn, or deliberately not):
        a task's notice, a peer's message in its tagged form, or a slash or `!`
        command and its output. A command is his and is drawn as his turn, in mono.
        """
        lead = text.lstrip()
        if lead.startswith("<task-notification>"):
            if new_turn:
                self._new_turn()
            else:
                self._end_run()
            for n in voices.notices(text):
                self._notice(n)
            return True
        if lead.startswith(("<agent-message", "<cross-session-message",
                            "Another Claude session sent a message:")):
            if new_turn:
                self._new_turn()
            else:
                self._end_run()
            self._peer({}, text)
            return True
        said = voices.command(text)
        if said is not None:
            self._operator_turn(said, [], False, cmd=True)
            return True
        out = voices.output(text)
        if out is not None:
            if out:
                self._end_run()
                self._emit({"kind": "output", "text": out, "lines": out.count("\n") + 1,
                            "sidechain": False, "turn": self.turn})
            return True
        return False

    def _agent_launched(self, record: dict, block: dict) -> None:
        launched = record.get("toolUseResult")
        if not isinstance(launched, dict) or not isinstance(launched.get("agentId"), str):
            return
        call = self._by_tool_id.get(block.get("tool_use_id")) or {}
        title = launched.get("description") or call.get("description") or ""
        if isinstance(title, str) and title:
            self._agent_titles[launched["agentId"]] = title
            _cap(self._agent_titles)

    def _compacted(self, content: object) -> None:
        if isinstance(content, list):
            content = "\n".join(b.get("text", "") for b in content
                                if isinstance(b, dict) and b.get("type") == "text")
        summary = voices.compaction_summary(content if isinstance(content, str) else "")
        item = self._compaction
        if item is None:
            self._end_run()
            item = self._emit({**voices.compaction({}), "kind": "notice",
                               "sidechain": False, "turn": self.turn})
        item["summary"] = summary
        item["summary_lines"] = summary.count("\n") + 1 if summary else 0
        self._touch(item)
        self._compaction = None
        self._compaction_said = item

    def _compaction_line(self, content: object) -> None:
        """Claude Code's own line for the compaction just drawn, written after the
        boundary and its summary and before the next turn: it becomes the notice's
        description, and its settings tip joins the facts line. Any other
        `informational` record is not drawn."""
        item = self._compaction_said
        line = voices.compaction_line(content)
        if item is None or line is None:
            return
        said, tip = line
        item["text"] = said or item["text"]
        if tip:
            item["facts"] = " · ".join(f for f in (item.get("facts"), tip) if f)
        self._touch(item)
        self._compaction_said = None

    def _notice(self, n: dict) -> None:
        if "agent" in n:
            report = self._reports.get(n["agent"])
            if report is None:
                self._agent_ran[n["agent"]] = n["ran"]
                _cap(self._agent_ran)
            elif n["ran"] is not None:
                report["ran"] = n["ran"]
                self._touch(report)
            return
        self._emit({"kind": "notice", **n, "sidechain": False, "turn": self.turn})

    def _peer(self, origin: dict, raw: str) -> None:
        """A subagent's report card, or another session's message card."""
        handback = origin.get("handback") or (not origin and "<agent-message" in raw)
        if handback:
            text = origin.get("handbackReportText") or voices.handback_text(raw)
            agent = origin.get("senderTaskId") or origin.get("from") or ""
            if not agent:
                m = re.search(r'<agent-message\b[^>]*\bfrom="([^"]*)"', raw)
                agent = m.group(1) if m else ""
            item = self._emit({
                "kind": "report", "text": text, "lines": text.count("\n") + 1,
                # The Agent call's own description names the work; a report whose
                # call is out of reach is headed "report" alone.
                "title": self._agent_titles.get(agent, ""),
                "ran": self._agent_ran.pop(agent, None),
                "sidechain": False, "turn": self.turn})
            if agent:
                self._reports[agent] = item
                _cap(self._reports)
            return
        body = origin.get("body")
        text = body.strip() if isinstance(body, str) and body.strip() else voices.message_body(raw)
        pid = origin.get("verifiedPeerPid")
        self._emit({"kind": "message", "text": text, "lines": text.count("\n") + 1,
                    # The server names the sender's roster window from its pid.
                    "from_pid": pid if isinstance(pid, int) else None,
                    "from_name": origin.get("name") or voices.message_sender(raw),
                    "sidechain": False, "turn": self.turn})

    def _operator_turn(self, text: str, images: list[int], sidechain: bool,
                       cmd: bool = False) -> None:
        if not sidechain:
            self._new_turn()
        # A paste is his and stays under his rule, drawn as an inset; his own words
        # are the turn's text.
        words, parts = voices.pastes(text)
        item = self._emit({"kind": "user", "text": words, "sidechain": sidechain,
                           "turn": self.turn})
        if parts:
            item["parts"] = parts
        if cmd:
            item["cmd"] = True
        self._awaiting_source = []
        for n, i in enumerate(images):
            entry = self._add_media(item, None, inline=(self._record_offset, i, -1),
                                    name=f"picture {n + 1}", kind=("picture", "picture"),
                                    caption_path=True)
            if entry is not None:
                self._awaiting_source.append(entry)
        # A path typed as text — a PDF attached from the console, which Claude Code does
        # not attach the way it does a picture — is drawn as what it is, under the turn
        # that sent it.
        for p in md.paths_in(words, self.cwd):
            if md.file_size(p) is not None:
                self._add_media(item, p, caption_path=True)

    def _image_sources(self, content: list) -> None:
        """Upgrade a pasted picture to the file it came from, so the caption can say
        which file and the viewer serves the original rather than the transcript's
        copy of it."""
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "text":
                continue
            m = IMAGE_SOURCE.match((block.get("text") or "").strip())
            if not m or not self._awaiting_source:
                continue
            entry = self._awaiting_source.pop(0)
            path = Path(m.group(1).strip())
            size = md.file_size(path)
            if size is None or entry["m"] not in self._sources:
                continue
            self._sources[entry["m"]]["path"] = str(path)
            self._turn_paths.add(str(path))
            entry["name"] = path.name
            entry["short"] = md.tildify(shorten(str(path), self.cwd))
            entry["size"] = size
            entry["made"] = True
            host = self._item_by_id(entry["item"])
            if host is not None:
                self._touch(host)

    def _item_by_id(self, item_id: int) -> dict | None:
        for item in reversed(self.items):
            if item["id"] == item_id:
                return item
        return None

    def _tool_use_media(self, item: dict, block: dict) -> None:
        inp = block.get("input") or {}
        if not isinstance(inp, dict):
            return
        name = item["name"]
        if len(self._inputs) > MAX_ITEMS * 2:
            floor = self.items[0]["id"] if self.items else 0
            self._inputs = {k: v for k, v in self._inputs.items()
                            if (k[1] if isinstance(k, tuple) else k) >= floor}
        if isinstance(inp.get("file_path"), str):
            self._inputs[item["id"]] = inp["file_path"]
        if name in WRITERS and isinstance(
                inp.get("file_path"), str):
            p = md.resolve(inp["file_path"], self.cwd)
            # Not on disk yet is the normal state of a write that has not run; the
            # result settles it either way.
            self._add_media(item, p, state="ok" if md.file_size(p) is not None else "pending")
        elif name == "Bash" and isinstance(inp.get("command"), str):
            cmd = inp["command"]
            self._inputs[("cmd", item["id"])] = cmd
            for p in md.output_paths(cmd, self.cwd):
                # Renders make pictures, video, sound and PDFs. A page or a deck named
                # by a producer is its input far more often than its output — a
                # screenshot script names the page it opens.
                if (md.kind_of(str(p)) or ("",))[0] not in md.RENDERED:
                    continue
                if md.file_size(p) is None:
                    entry = self._add_media(item, p, state="rendering")
                    if entry is not None:
                        self._rendering.append(entry)
                else:
                    # Already there: re-rendered in place, or written by an earlier
                    # run. Either way this call is what the turn made.
                    self._add_media(item, p)
        if not item["sidechain"] and item not in self._floating:
            self._floating.append(item)

    def _tool_result_media(self, item: dict, block: dict, index: int, full: str) -> None:
        for entry in list(item.get("media") or []):
            if entry["state"] == "pending":
                src = self._sources.get(entry["m"]) or {}
                size = md.file_size(Path(src["path"])) if src.get("path") else None
                if size is None:
                    self._drop(item, entry)
                    continue
                entry["state"], entry["size"] = "ok", size
                _facts(entry, Path(src["path"]), size)
            elif entry["state"] == "rendering" and not md.BACKGROUND_RE.search(full):
                self._settle_render(entry, final=True)
        content = block.get("content")
        images: list[int] = []
        if isinstance(content, list):
            images = [j for j, b in enumerate(content)
                      if isinstance(b, dict) and b.get("type") == "image"]
        if images and item["name"] == "Read":
            fp = self._inputs.get(item["id"])
            read_path = md.resolve(fp, self.cwd) if isinstance(fp, str) else None
            if read_path is not None and md.kind_of(str(read_path)) and \
                    md.file_size(read_path) is not None:
                # The file itself is the better copy of what was read: full size, and
                # it carries a name.
                self._add_media(item, read_path)
                images = []
        elif item["name"] == "Read":
            fp = self._inputs.get(item["id"])
            if isinstance(fp, str):
                p = md.resolve(fp, self.cwd)
                if md.kind_of(str(p)) and md.file_size(p) is not None:
                    self._add_media(item, p)
        # A picture a tool returned has no file name: it is named for the tool that
        # returned it, as the call row names it ("picture from claude-in-chrome"),
        # and its size and dimensions are read from its own bytes.
        label = tool_label(item["name"])
        for n, j in enumerate(images):
            entry = self._add_media(
                item, None, inline=(self._record_offset, index, j),
                name=(f"picture {n + 1} from {label}" if len(images) > 1
                      else f"picture from {label}"),
                kind=("picture", "picture"))
            if entry is not None:
                md.inline_facts(entry, content[j] if isinstance(content, list) else None)
        # Only a producer's output. A listing — `ls`, `wc`, `grep` over a static
        # directory — names every picture in it, and a feed that drew those would draw
        # the repository rather than what the session made.
        if item["name"] == "Bash" and full and md.PRODUCER_RE.search(
                self._inputs.get(("cmd", item["id"]), "")):
            added = 0
            for p in md.paths_in(full, self.cwd):
                if added >= MEDIA_PER_RESULT:
                    break
                if md.file_size(p) is not None and self._add_media(item, p) is not None:
                    added += 1
        if item["name"] in PROVERS and not block.get("is_error"):
            for entry in item.get("media") or []:
                if entry["state"] == "ok" and entry["m"] in self._sources and \
                        self._sources[entry["m"]].get("path"):
                    entry["made"] = True
        if item.get("media") and not item["sidechain"] and item not in self._floating:
            self._floating.append(item)

    def _prose_media(self, item: dict, text: str) -> None:
        if not item["sidechain"]:
            moved = []
            for tool in self._floating:
                if tool.get("media"):
                    moved.extend(tool["media"])
                    tool["media"] = []
                    self._touch(tool)
            self._floating = []
            for entry in moved:
                entry["item"] = item["id"]
            if moved:
                item["media"] = moved
        for p in md.paths_in(text, self.cwd):
            if md.file_size(p) is not None:
                self._add_media(item, p)
        for url in md.urls_in(text):
            self._add_link(item, url)

    def _settle_render(self, entry: dict, final: bool) -> bool:
        """Re-check a named output. True when the entry stopped rendering."""
        src = self._sources.get(entry["m"]) or {}
        size = md.file_size(Path(src["path"])) if src.get("path") else None
        if size is not None:
            entry["state"], entry["size"] = "ok", size
            _facts(entry, Path(src["path"]), size)
        elif final:
            # Ended without its file. Nothing in the transcript says the render wrote
            # one, so this is the same "no file at this path" as any other path the
            # console cannot see — not a claim about how the render went.
            entry["state"] = "missing"
        else:
            return False
        if entry in self._rendering:
            self._rendering.remove(entry)
        host = self._item_by_id(entry["item"])
        if host is not None:
            self._touch(host)
        return True

    def _check_rendering(self) -> None:
        """A render moved to the background resolves its tool call at once, and its
        file lands later with nothing written to the transcript to say so. An output
        still missing is therefore re-checked on every refresh — one stat for each that
        is outstanding."""
        for entry in list(self._rendering):
            self._settle_render(entry, final=False)

    def from_item(self, item_id: int, before: int | None = None) -> list[dict]:
        """The items from `item_id` up to, not including, `before`; to the newest when
        `before` is not given. The page asks for this when the reader scrolls to the top
        of what it holds, and to jump to a turn or call older than that. `before` keeps
        a page of history to that page: without it each one would resend everything
        after it as well."""
        return [item for item in self.items
                if item["id"] >= item_id and (before is None or item["id"] < before)]

    def since(self, seq: int, limit: int = 0) -> list[dict]:
        """Items changed since `seq`, newest-biased.

        `limit` bounds a *cold* open, where `seq` is 0 and every item qualifies.
        Measured on a real session: 276 items serialise to 278KB, nearly all of
        it tool-result bodies that the reader has not asked to see — an
        unreasonable payload for a phone on a tailnet. Taking the tail rather
        than the head is what makes truncation safe: the newest items are always
        delivered, so the client never stalls behind a backlog it will not be
        shown.
        """
        out = [item for item in self.items if item["seq"] > seq]
        if limit and len(out) > limit:
            out = out[-limit:]
        return out

    def body(self, item_id: int) -> str | None:
        """The retained result text for one tool item, fetched on expand."""
        for item in self.items:
            if item["id"] == item_id:
                return item.get("result") or ""
        return None


class SubagentTail:
    """A running subagent's own transcript, tailed for the strip row's second line.

    Read from the end it reached, so each poll costs only what the agent wrote since;
    every record of a subagent's file is its own (`isSidechain` throughout), so none is
    skipped. A missing file is no line, and is looked for again on the next poll.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self.offset = 0
        self.buffer = b""
        self.tasks = Background()

    def refresh(self) -> None:
        try:
            size = self.path.stat().st_size
            if size < self.offset:
                self.offset, self.buffer, self.tasks = 0, b"", Background()
            if size == self.offset:
                return
            with self.path.open("rb") as fh:
                fh.seek(self.offset)
                chunk = fh.read()
        except OSError:
            return
        self.offset += len(chunk)
        lines = (self.buffer + chunk).split(b"\n")
        self.buffer = lines.pop()
        for raw in lines:
            try:
                record = json.loads(raw.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict):
                self.tasks.ingest(record, _epoch(record.get("timestamp") or ""))

    def sub(self, cwd: str, phrase_of) -> str:
        self.refresh()
        own = self.tasks.running()
        if own:
            return f"waiting on {background_counts(own)} of its own"
        call = self.tasks.newest_call
        if call is None:
            return ""
        block = {"name": call["name"], "input": call["input"]}
        said = _description(block) or phrase_of(shorten(call_line(block), cwd)) or ""
        # A tool's name alone says nothing about the work (designer, drift review of
        # 13b: "Not known: no second line"), so an undescribed, unphrased call has none.
        return f"{tool_label(call['name'])}: {said}" if said else ""


def mirror_queue(queue: list, record: dict, now: float | None) -> None:
    """Apply one Claude Code `queue-operation` record to a mirror of its prompt queue
    (A0280, cites-as-live).

    Claude Code writes `enqueue` for every prompt it is given, taken at once or not,
    then `dequeue` when a prompt is taken at a turn's end, `remove` with the prompt's
    text when it is absorbed mid-turn (the `queued_command` attachment follows), and
    `popAll` when the queue is pulled back into the input. Peer messages, task notices
    and agent messages go through the same queue and open with their tags; they are
    mirrored, so the order holds, but marked as not the operator's.
    """
    op = record.get("operation")
    text = record.get("content")
    if op == "enqueue":
        text = text if isinstance(text, str) else ""
        queue.append({"text": text.strip(), "since": now,
                      "human": bool(text.strip()) and
                      not text.lstrip().startswith(HARNESS_PROMPT_TAGS)})
        del queue[:-QUEUE_CAP]
    elif op == "dequeue":
        if queue:
            queue.pop(0)
    elif op == "remove":
        want = text.strip() if isinstance(text, str) else None
        at = next((i for i, e in enumerate(queue) if e["text"] == want), 0)
        if queue:
            del queue[at]
    elif op == "popAll":
        queue.clear()


def _cap(held: dict, keep: int = 200) -> None:
    """Drop the oldest entries past `keep`: these maps live as long as the feed."""
    while len(held) > keep:
        held.pop(next(iter(held)))


def _epoch(ts: str) -> float | None:
    """An ISO-8601 transcript timestamp as epoch seconds, or None."""
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def kind_word(tool: str) -> tuple[str, str]:
    """What a call is counted as on the work line, singular and plural.

    A tool with no word of its own is counted by its row label (`SendMessage` is
    "send message", two are "send messages"); an MCP call by its server.
    """
    if tool in KIND_WORDS:
        return KIND_WORDS[tool]
    if tool.startswith("mcp__"):
        server = tool.split("__")[1] if tool.count("__") >= 2 else tool[5:]
        return server, server
    one = tool_label(tool)
    return one, one + ("es" if one.endswith(("s", "sh", "ch", "x")) else "s")


def _facts(entry: dict, path: Path, size: int) -> None:
    """What a tile states beyond its name and size, set once the file is on disk.

    A video's length is its badge: one ffprobe, cached by path, size and mtime, so a
    cold open re-reading a session pays it once per file. `streams` is the server's
    call, not the client's, so the threshold lives in one place.
    """
    if entry["type"] == "video":
        duration = md.details(path, "video").get("duration")
        if duration:
            entry["duration"] = duration
    if size >= md.STREAM_BYTES and entry["type"] in ("video", "audio"):
        entry["streams"] = True


def wire(items: list[dict]) -> list[dict]:
    """The over-the-wire shape: result bodies replaced by a one-line preview.

    The body stays on the server and is fetched only when the reader expands a
    call, which is what keeps a feed of mostly-collapsed tool calls cheap.
    Collapsing whitespace is correct *here* — a preview is a single line by
    construction — and wrong for the body, which is why they are separate.
    """
    out = []
    for item in items:
        if item["kind"] != "tool":
            out.append(item)
            continue
        result = item.get("result") or ""
        shown = dict(item)
        shown.pop("result", None)
        shown["preview"] = " ".join(result.split())[:PREVIEW_CAP]
        shown["has_body"] = bool(result)
        if not shown.get("ask"):
            shown.pop("ask", None)   # every other tool call would carry an empty list
        out.append(shown)
    return out


class FeedStore:
    """Live feeds, one per session id, kept across polls so each poll reads only
    the bytes appended since the last one.

    Bounded and least-recently-used: a long-lived console would otherwise
    accumulate a parsed feed for every session ever viewed, and the roster is only
    ever a handful of windows wide. Evicting costs a re-read of that session's
    transcript on next view, which is the cheap direction to be wrong in.
    """

    def __init__(self, cap: int = 8) -> None:
        self._feeds: dict[str, Feed] = {}
        self._cap = cap

    def get(self, session_id: str, path: Path, cwd: str = "") -> Feed:
        feed = self._feeds.pop(session_id, None)
        if feed is None or feed.path != path:
            feed = Feed(session_id=session_id, path=path, cwd=cwd)
        self._feeds[session_id] = feed  # reinserted → most recently used last
        while len(self._feeds) > self._cap:
            self._feeds.pop(next(iter(self._feeds)))
        feed.refresh()
        return feed
