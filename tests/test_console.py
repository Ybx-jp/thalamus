"""
Control-plane tests: the window projection, the spawn whitelist, the key allowlist.

Interfaces: thalamus_console.server
Infrastructure: a stubbed `tmux` callable and tmp_path directories — no tmux
server, no claude, no graph.
Scope: the two things the client trusts blind and the one thing a client must not
be able to widen. The projection (`parse_windows`) decides which window is the
anchor, and the anchor is the window the UI refuses to close; the spawn picker's
directory list is simultaneously the whitelist a spawn request is checked against,
so "what the client was offered" and "what the server will accept" have to be the
same computation. Driving a real pinned session is verified live — a bridge can
only be tested by the tmux it bridges to.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from thalamus_console import windows
from thalamus_console import server
from thalamus_console.server import Config, Handler, parse_windows, spawn_dirs

WINDOW_FIELDS = "0\tmain\t1\tclaude\t60\t50\t0\t/home/op/code/thalamus"


def _repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / ".git").mkdir(exist_ok=True)
    return path


# ---- the projection the client renders ----


def test_the_lowest_indexed_window_is_the_anchor():
    """Not the first line, not the one named `main` — the lowest index.

    tmux's base-index is an operator setting, and several windows can carry the
    same scope name once the same expert is spawned in two directories. Index
    ordering is the one property that survives both: the anchor can't be closed,
    so nothing can ever take an index below it.
    """
    raw = "\n".join([
        "3\thomelab\t1\tclaude\t60\t50\t0\t/home/op/code/other",
        "1\tmain\t0\tclaude\t60\t50\t0\t/home/op/code/thalamus",
        "2\tmain\t0\tclaude\t60\t50\t0\t/home/op/code/other",
    ])
    windows = parse_windows(raw)

    assert [w["index"] for w in windows] == [3, 1, 2]
    assert [w["anchor"] for w in windows] == [False, True, False]


def test_a_window_carries_its_own_directory_not_the_rosters():
    """Two sessions of one expert are told apart by cwd, so cwd is projected three
    ways: raw (identity), basename (the tab's second line), tilded (the tooltip)."""
    home = str(Path.home())
    raw = f"0\thomelab\t1\tclaude\t60\t50\t0\t{home}/code/some-project"
    (window,) = parse_windows(raw)

    assert window["cwd"] == f"{home}/code/some-project"
    assert window["cwd_label"] == "some-project"
    assert window["cwd_short"] == "~/code/some-project"


def test_an_unparseable_line_is_dropped_not_guessed():
    """A line tmux didn't format as expected yields no window rather than one with
    an invented index — an index is a send-keys target."""
    raw = "\n".join(["not a window line", WINDOW_FIELDS])

    assert [w["index"] for w in parse_windows(raw)] == [0]


def test_a_lifecycle_flag_is_a_start_stamp_not_a_bare_yes():
    """The two operations that can lose work are the two the operator cannot time.

    `RECYCLE_GRACE_S` lives inside the worker thread, so a bare boolean renders a
    word with no duration while the worker silently races a clock. The stamp is also
    what makes a leaked flag self-reporting: the entry is dropped in the worker's
    `finally`, so a worker that dies leaves the row saying "restarting…" forever with
    nothing to contradict it — unless the row can say *how long* forever has been.
    """
    server.RECYCLING.clear()
    server.CLOSING.clear()
    try:
        server.RECYCLING[4] = 1_000_000.0
        server.CLOSING[7] = 2_000_000.0
        raw = "\n".join([
            "4\tmain\t0\tclaude\t60\t50\t0\t/home/op",
            "7\tqe\t0\tclaude\t60\t50\t0\t/home/op",
            "9\tdesigner\t0\tclaude\t60\t50\t0\t/home/op",
        ])

        by_index = {w["index"]: w for w in parse_windows(raw)}

        assert by_index[4]["recycling"] == 1_000_000.0
        assert by_index[7]["closing"] == 2_000_000.0
        # Absent, not False-with-a-zero: a zero stamp would render as 1970 and a
        # reader asking only "is this in flight" must still get a falsy answer.
        assert by_index[9]["recycling"] is None
        assert by_index[4]["closing"] is None
    finally:
        server.RECYCLING.clear()
        server.CLOSING.clear()


def test_a_second_restart_request_does_not_reset_the_clock():
    """`already` suppresses the duplicate worker; it must suppress the stamp too.

    Otherwise a phone and a desktop polling the same row, or an impatient double
    tap, silently restart the elapsed time the operator is using to decide whether
    the window has hung — the one number the stamp exists to provide.
    """
    server.RECYCLING.clear()
    try:
        server.RECYCLING.setdefault(3, 111.0)
        server.RECYCLING.setdefault(3, 999.0)

        assert server.RECYCLING[3] == 111.0
    finally:
        server.RECYCLING.clear()


def test_an_unobservable_session_is_not_reported_as_unblocked(monkeypatch):
    """The distinction the whole row exists to draw, on the row's own indicator.

    Session descriptors are partitioned by config dir, so a console can be
    structurally unable to see a window's descriptor. Calling that window "not
    stuck" states a fact on evidence that says nothing — so `observed` is False and
    `blocked` is None, and neither is the same pixel as a session that was read and
    found healthy.
    """
    class _Session:
        def __init__(self, session_id, status, stamp):
            self.session_id, self.status, self.status_updated_at = (
                session_id, status, stamp)

    class _Dispatch:
        WAITING_STATUS = "waiting"
        BUSY_STATUS = "busy"
        SHELL_STATUS = "shell"
        IDLE_STATUS = "idle"
        DELIVERABLE_STATUSES = ("idle", "busy")

        class quick:
            @staticmethod
            def live_sessions(config_dir=None):
                if config_dir is not None:
                    return []
                return [_Session("seen-blocked", "waiting", 1_700_000_000_000),
                        _Session("seen-fine", "idle", 1_700_000_000_000)]

    monkeypatch.setattr(server, "dispatch_module", lambda: _Dispatch)
    windows = [{"session_id": "seen-blocked"}, {"session_id": "seen-fine"},
               {"session_id": "in-another-config-dir"}, {"session_id": ""}]

    server.attach_blocked(windows)

    assert (windows[0]["observed"], windows[0]["blocked"]) == (True, True)
    assert windows[0]["blocked_since"] == 1_700_000_000.0
    assert (windows[1]["observed"], windows[1]["blocked"]) == (True, False)
    assert windows[1]["blocked_since"] is None
    # The two that could not be read. Not False — None. And no state word either:
    # without a descriptor `idle` and `busy` are equally unknown, so observability
    # stays one fact about the row instead of an absence spelled per field.
    for row in (windows[2], windows[3]):
        assert row["observed"] is False
        assert row["blocked"] is None
        assert row["blocked_since"] is None
        assert row["activity"] == ""
        assert row["activity_since"] is None


def test_a_room_members_row_is_read_from_the_rooms_own_config_dir(monkeypatch):
    """
    Scenario: Two windows in room `ontoclean` whose descriptors live under that
    room's config dir, beside one roomless window under the host's

    Session descriptors are partitioned by config dir, and a room member writes its
    own into the room's. Reading only the console process's dir made every row in a
    room render `not in reach` while its sessions were publishing healthy status one
    directory over — measured 2026-08-25 on a live two-member room.

    That is not a cosmetic gap: `observed=False` disclaims the whole liveness half of
    the row, so the `needs you` pill cannot fire for a room member. A session sitting
    at a permission prompt is the state with no cost ceiling, and a room is where the
    operator is least likely to be watching the pane.

    Verifications:
    - each row is resolved from its own session's config dir, not the process's
    - the roomless row still resolves from the host dir
    - a room name that would not survive a path join falls back to unobserved rather
      than reaching for it
    """
    class _Session:
        def __init__(self, session_id, status, stamp):
            self.session_id, self.status, self.status_updated_at = (
                session_id, status, stamp)

    room_dir = Path("/rooms/ontoclean")
    by_dir = {
        None: [_Session("host-session", "idle", 1_700_000_000_000)],
        room_dir: [_Session("lit", "busy", 1_700_000_000_000),
                   _Session("eval", "waiting", 1_700_000_000_000)],
    }

    class _Dispatch:
        WAITING_STATUS = "waiting"
        BUSY_STATUS = "busy"
        SHELL_STATUS = "shell"
        IDLE_STATUS = "idle"
        DELIVERABLE_STATUSES = ("idle", "busy")

        class quick:
            @staticmethod
            def live_sessions(config_dir=None):
                return by_dir.get(config_dir, [])

    class _Pin:
        @staticmethod
        def valid_room(room):
            return room == "ontoclean"

        @staticmethod
        def room_config_dir(room, harness="claude"):
            return room_dir

    monkeypatch.setattr(server, "dispatch_module", lambda: _Dispatch)
    monkeypatch.setattr(server, "pin_module", lambda: _Pin)

    windows = [
        {"session_id": "lit", "room": "ontoclean", "harness": "claude"},
        {"session_id": "eval", "room": "ontoclean", "harness": "claude"},
        {"session_id": "host-session", "room": "", "harness": "claude"},
        {"session_id": "lit", "room": "../escape", "harness": "claude"},
    ]

    server.attach_blocked(windows)

    # Verifies: the room's own dir answered both rows, with their real states
    assert (windows[0]["observed"], windows[0]["activity"]) == (True, "busy")
    assert (windows[1]["observed"], windows[1]["blocked"]) == (True, True)
    assert windows[1]["blocked_since"] == 1_700_000_000.0

    # Verifies: the roomless row is unaffected
    assert (windows[2]["observed"], windows[2]["activity"]) == (True, "idle")

    # Verifies: an unvalidated name never reaches `room_config_dir`. The row stays
    # honestly unobserved instead of the console trusting a name to build a path.
    assert windows[3]["observed"] is False
    assert windows[3]["blocked"] is None


def test_the_reduction_reads_only_fields_the_real_descriptor_has():
    """The liveness tests hand `attach_blocked` a fake session, which is the right
    shape for testing its logic and the wrong shape for catching a rename.

    A fake grows whatever attribute the code asks for, so the suite stayed green
    while `server.py` read `status_updated_at` from a descriptor that did not carry
    it — an AttributeError on every poll that could read a descriptor at all, which
    is the common case in production and the impossible case under a fake.

    So this binds the reduction to the real type. It fails on a rename in either
    file rather than at runtime on the phone.

    The names are *derived from the reduction's own source*, not listed here. A list
    is a second owner: it is maintained by hand alongside the code it describes, so
    the day the reduction reads a fourth attribute the fake grows it, the list never
    hears about it, and the binding is decorative again — the original defect with
    one more name in front of it. Reading them out of the source means a new read is
    covered the moment it is written.
    """
    import dataclasses

    from thalamus.harness.quick import LiveSession

    reads = _attribute_reads(server.attach_blocked, "session")
    assert "status_updated_at" in reads, (
        "the source scan found no `session.status_updated_at` — either the reduction "
        "stopped reading it or this scan has stopped seeing reads, and the second "
        "would make every assertion below vacuous")

    carried = {f.name for f in dataclasses.fields(LiveSession)}
    for field in sorted(reads):
        assert field in carried, (
            f"attach_blocked reads session.{field}; the descriptor no longer carries "
            f"it. LiveSession has: {sorted(carried)}")


def _attribute_reads(fn, receiver: str) -> set[str]:
    """Every `<receiver>.<name>` read in a function's own source.

    Deliberately syntactic. The alternative — call the reduction and see what it
    touches — is what the fake already does, and what cannot see an attribute the
    code never reaches on the one input the test happened to construct.
    """
    import inspect
    import re
    import textwrap

    source = textwrap.dedent(inspect.getsource(fn))
    return set(re.findall(rf"\b{re.escape(receiver)}\.([A-Za-z_][A-Za-z0-9_]*)", source))


def test_the_reduction_reads_only_module_constants_the_real_module_has():
    """The same binding for the *module* the reduction reads, not just the session.

    `attach_blocked` reads three constants off `console.dispatch`, and the liveness
    tests hand it a hand-written `_Dispatch` class that re-declares all three. That
    class is a fake in exactly the sense the descriptor was: it grows whatever the
    code asks it for, so a rename in `dispatch.py` leaves the suite green and takes
    out `/api/panes` on the first busy session.

    Measured 2026-08-15: `DELIVERABLE_STATUSES` and `WAITING_STATUS` are pinned to
    the real module by `test_console_js.py`, and `BUSY_STATUS` is pinned nowhere but
    inside the fake. One identifier over from the defect that shipped.

    Derived from source for the same reason as above — a fourth constant is covered
    the day it is read, not the day someone remembers to add it here.
    """
    from thalamus_console import dispatch as dispatch_mod

    reads = _attribute_reads(server.attach_blocked, "dispatch")
    # `dispatch.quick` is the module's own import, reached for `live_sessions()`.
    assert "BUSY_STATUS" in reads, (
        "the source scan found no `dispatch.BUSY_STATUS` — see the vacuity note above")

    for name in sorted(reads):
        assert hasattr(dispatch_mod, name), (
            f"attach_blocked reads dispatch.{name}, which the real module does not "
            f"have. The `_Dispatch` fake in the liveness tests would still supply it.")


def test_the_source_scan_can_actually_fail():
    """The two guards above rest entirely on the scan seeing what a reduction reads.

    A scan that silently returns nothing turns both of them into assertions about an
    empty set, which pass forever. So the scan is pointed at a known shape and must
    find exactly the reads in it — and must not invent one that is not there.
    """
    def sample(session, dispatch):
        if session.status == dispatch.WAITING_STATUS:
            return session.session_id
        return session.status_updated_at, dispatch.BUSY_STATUS

    assert _attribute_reads(sample, "session") == {
        "status", "session_id", "status_updated_at"}
    assert _attribute_reads(sample, "dispatch") == {"WAITING_STATUS", "BUSY_STATUS"}
    assert _attribute_reads(sample, "nobody") == set()


def test_the_poll_composes_the_ledger_join_and_the_descriptor_read(tmp_path,
                                                                   monkeypatch):
    """
    Scenario: `/api/panes` served once, over HTTP, with a real pin-ledger row and a
    real session descriptor on disk — no fake session, no fake dispatch module.

    Verifications:
    - the ledger join supplies `session_id`, `project`, `repo_root`
    - the descriptor read keys on that `session_id` and reports `blocked`
    - a window with no ledger row is `observed is False`, not "not stuck"

    This is the composition, and the composition is what broke. `attach_ledger_facts`
    supplies the session id; `attach_blocked` keys on it; the defect that shipped an
    AttributeError on every poll lived precisely in that seam, and both halves were
    only ever tested apart — each against a hand-written stand-in that could not
    disagree with the real thing. Before this test `/api/panes` had no coverage at
    any level, which is why a human reading a diff was the control.

    The descriptor carries no `procStart`, which skips the `/proc` liveness check —
    the same trick `test_dispatch.py` uses. No tmux, no claude, no graph.
    """
    from thalamus_console import transcript as tr

    config = tmp_path / "config"
    (config / "sessions").mkdir(parents=True)
    # A real descriptor, in the shape the harness writes. `status: waiting` is the
    # one the roster must not render as healthy.
    (config / "sessions" / "4242.json").write_text(json.dumps({
        "sessionId": "sess-blocked", "pid": 4242, "cwd": "/home/op/code/thalamus",
        "agent": "thalamus-qe", "name": "alpha-qe", "status": "waiting",
        "updatedAt": 1_700_000_000_000,
    }))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))

    pins = tmp_path / "pins.jsonl"
    pins.write_text(json.dumps({
        "session_id": "sess-blocked", "scope": "qe", "tmux_pane": "%7",
        "cwd": "/home/op/code/thalamus", "project": "thalamus",
        "repo_root": "/home/op/code/thalamus", "ts": "2026-08-15T10:00:00Z",
    }) + "\n")
    monkeypatch.setattr(tr, "PINS", pins)
    # The index is a module-global cached across polls, so a stale one from another
    # test would answer this one. Rebuilt rather than reused.
    monkeypatch.setattr(server, "_LEDGER", None)
    monkeypatch.setattr(server, "_FEEDS", None)

    joined = ("3\tqe\t1\tclaude\t60\t50\t0\t/home/op/code/thalamus\tclaude\t%7\t4242")
    orphan = ("4\tmain\t0\tclaude\t60\t50\t0\t/home/op/code/other\tclaude\t%9\t4243")

    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    with _serving(cfg, windows="\n".join([joined, orphan])) as post:
        body = post.get("/api/panes")

    rows = {w["index"]: w for w in body["windows"]}

    # The join: launch facts tmux cannot know, carried by the ledger row.
    assert rows[3]["session_id"] == "sess-blocked"
    assert rows[3]["project"] == "thalamus"
    assert rows[3]["repo_root"] == "/home/op/code/thalamus"

    # The read that depends on it. `blocked` is True only if the session id from the
    # ledger reached the descriptor lookup — which is the seam.
    assert rows[3]["observed"] is True
    assert rows[3]["blocked"] is True
    assert rows[3]["blocked_since"] == 1_700_000_000.0

    # And the window the ledger has never heard of states a non-observation rather
    # than an absence of trouble.
    assert rows[4]["session_id"] == ""
    assert rows[4]["observed"] is False
    assert rows[4]["blocked"] is None

    # The rest of what the payload promises the client, beside the rows.
    assert "grace_s" in body and "distill" in body


def test_screen_rev_moves_with_the_pane_text_and_only_with_it(tmp_path, monkeypatch):
    """The token the rail pulses on, over two polls of the real handler.

    Both halves are the contract, and each fails differently. A token that misses a
    change makes the pulse lie — the window worked and the rail said nothing. A token
    that moves on its own (a capture timestamp, a counter bumped per poll) makes every
    window pulse forever, which is the same as no pulse at all.

    It is not asserted to be a hash of anything. The client compares it to the previous
    poll's for equality and never parses it, so the format is free to change without
    the client changing with it.
    """
    from thalamus_console import transcript as tr

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setattr(tr, "PINS", tmp_path / "pins.jsonl")
    monkeypatch.setattr(server, "_LEDGER", None)
    monkeypatch.setattr(server, "_FEEDS", None)

    busy = ("3\tqe\t1\tclaude\t60\t50\t0\t/home/op/code/thalamus\tclaude\t%7\t4242")
    quiet = ("4\tmain\t0\tclaude\t60\t50\t0\t/home/op/code/other\tclaude\t%9\t4243")

    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    screens = {3: "$ pytest\n", 4: "$ pytest\n"}
    with _serving(cfg, windows="\n".join([busy, quiet]), screens=screens) as post:
        first = {w["index"]: w for w in post.get("/api/panes")["windows"]}
        # Only window 3 moves. Window 4 is captured again and holds its text, which
        # is the case a timestamp or a per-poll counter would get wrong.
        post.fake.screens[3] = "$ pytest\n2 passed\n"
        second = {w["index"]: w for w in post.get("/api/panes")["windows"]}

    assert first[3]["screen_rev"] != second[3]["screen_rev"]
    assert first[4]["screen_rev"] == second[4]["screen_rev"]

    # Every row carries one, in a type the client can compare. Nothing further is
    # asserted about the value: two windows showing the same screen are free to
    # hold equal tokens or not, since a per-window counter is as valid an answer
    # as a digest and a test that pinned either would forbid the other.
    for row in list(first.values()) + list(second.values()):
        assert isinstance(row["screen_rev"], (str, int))



# ---- what a capture is allowed to show ----
#
# A pane on the alternate screen has two buffers: the viewport the TUI draws, and
# the scrolling buffer the terminal had before the TUI started. tmux keeps both and
# `-S` reads the second one, which is how text the program never drew — and cannot
# erase — ends up pinned above the live screen for the life of the window.

ALT_WINDOW = ("3\tqe\t1\tclaude\t60\t50\t0\t/home/op/code/thalamus\tclaude\t%7\t4242")
SHELL_PANE = ("4\tshell\t0\tbash\t60\t50\t0\t/home/op/code/thalamus\t\t%9\t4243")


def _no_real_ledger(monkeypatch, tmp_path):
    """Keep `/api/panes` off the operator's real pins while it joins launch facts."""
    from thalamus_console import transcript as tr
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setattr(tr, "PINS", tmp_path / "pins.jsonl")
    monkeypatch.setattr(server, "_LEDGER", None)
    monkeypatch.setattr(server, "_FEEDS", None)


def test_a_full_screen_session_is_captured_as_its_viewport_and_not_its_history(
        tmp_path, monkeypatch):
    """Scenario: a window whose agent printed startup warnings before it launched.

    Those warnings are in the pane's scrolling buffer, not in the viewport the TUI
    owns, so nothing the agent does afterwards can scroll them away: the viewport
    scrolls under them and the console keeps showing them at the top, still there
    long after the agent's own banner has left the screen. The viewport alone is
    the only thing the running program is actually saying.
    """
    _no_real_ledger(monkeypatch, tmp_path)
    cfg = Config(session="thalamus", project_root=tmp_path,
                 scan_roots=[tmp_path])

    with _serving(cfg, windows=ALT_WINDOW, alternate={3}) as post:
        post.get("/api/panes")

    (cap,) = [c for c in post.fake.calls if c[0] == "capture-pane"]
    assert "-S" not in cap, "asked tmux for a buffer the running program cannot reach"
    assert cap == ("capture-pane", "-p", "-t", "thalamus:3")


def test_a_pane_that_is_not_a_full_screen_program_is_captured_with_its_scrollback(
        tmp_path, monkeypatch):
    """The other half, and the reason this is a per-pane decision rather than a
    constant: a shell — or a window whose agent has exited back to a prompt — is a
    scrolling terminal whose history is the whole of what it said. On a phone the
    viewport is the last screenful, which for a command that printed more than that
    is the end of the answer with the answer cut off."""
    _no_real_ledger(monkeypatch, tmp_path)
    cfg = Config(session="thalamus", project_root=tmp_path,
                 scan_roots=[tmp_path])

    with _serving(cfg, windows=SHELL_PANE, alternate=set()) as post:
        post.get("/api/panes")

    (cap,) = [c for c in post.fake.calls if c[0] == "capture-pane"]
    assert cap == ("capture-pane", "-p", "-S", "-1000", "-t", "thalamus:4")


def test_the_decision_is_made_per_window_in_one_query(tmp_path, monkeypatch):
    """It is a fact about the pane, not about the roster: a session and a shell sit
    in the same tmux session and are captured differently on the same poll. One
    `list-windows` answers for all of them, because `/api/panes` captures every
    window on every poll and a phone polls often."""
    _no_real_ledger(monkeypatch, tmp_path)
    cfg = Config(session="thalamus", project_root=tmp_path,
                 scan_roots=[tmp_path])

    with _serving(cfg, windows="\n".join([ALT_WINDOW, SHELL_PANE]),
                  alternate={3}) as post:
        post.get("/api/panes")

    caps = {c[-1]: c for c in post.fake.calls if c[0] == "capture-pane"}
    assert "-S" not in caps["thalamus:3"] and "-S" in caps["thalamus:4"]
    asked = [c for c in post.fake.calls
             if c[0] == "list-windows" and "alternate_on" in c[-1]]
    assert len(asked) == 1


def test_a_tmux_that_cannot_answer_leaves_every_pane_showing_its_viewport(monkeypatch):
    """The failure this degrades into has to be the harmless one. An unknown answer
    read as "scrolling" would put the stale buffer back on every window at once;
    read as "full screen" it costs a shell its scrollback until the next poll."""
    monkeypatch.setattr(server, "tmux",
                        lambda *a: subprocess.CompletedProcess(a, 1, "", "no server"))

    assert server.alternate_screens(Config(session="thalamus")) == set()



def test_the_poll_join_is_by_pane_and_a_mismatch_does_not_borrow_a_row(tmp_path,
                                                                      monkeypatch):
    """The join key is the pane id, and a wrong one must yield nothing.

    Borrowing another window's row is worse than having none: `project` and
    `repo_root` are what the roster groups on, so a mis-join silently files a
    session under someone else's project and looks identical to a correct one.
    Under-grouping is honest; over-grouping asserts a relation that does not hold.
    """
    from thalamus_console import transcript as tr

    config = tmp_path / "config"
    (config / "sessions").mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))

    pins = tmp_path / "pins.jsonl"
    pins.write_text(json.dumps({
        "session_id": "sess-elsewhere", "scope": "qe", "tmux_pane": "%7",
        "cwd": "/home/op/code/thalamus", "project": "thalamus",
        "repo_root": "/home/op/code/thalamus", "ts": "2026-08-15T10:00:00Z",
    }) + "\n")
    monkeypatch.setattr(tr, "PINS", pins)
    monkeypatch.setattr(server, "_LEDGER", None)
    monkeypatch.setattr(server, "_FEEDS", None)

    # Same scope, same cwd, different pane — and pane_pid 0, so the legacy fallback
    # has no start time to match on and must decline rather than guess.
    mismatched = ("3\tqe\t1\tclaude\t60\t50\t0\t/home/op/code/thalamus\tclaude\t%99\t0")

    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    with _serving(cfg, windows=mismatched) as post:
        body = post.get("/api/panes")

    (row,) = body["windows"]
    assert row["session_id"] == ""
    assert row["project"] == "" and row["repo_root"] == ""


def test_the_row_says_nothing_about_liveness_when_the_harness_is_absent(monkeypatch):
    """A console running without the harness package must disclaim, not reassure."""
    monkeypatch.setattr(server, "dispatch_module", lambda: None)
    windows = [{"session_id": "anything"}]

    server.attach_blocked(windows)

    assert windows[0]["observed"] is False
    assert windows[0]["blocked"] is None
    assert windows[0]["activity"] == ""
    assert windows[0]["activity_since"] is None


def test_the_state_word_is_composed_here_and_only_busy_earns_a_clock(monkeypatch):
    """The word the state slot draws, and the stamp that decides whether it ticks.

    The client prints `activity` and draws an elapsed exactly when `activity_since`
    is non-null. Both decisions therefore live here: a client that re-derived either
    from a status value would be a second reader of the field this reduction exists
    to consume, and two readers drift.

    `busy` earns a clock because `busy 14:32` on a session thought finished is a
    finding. `idle` does not — an elapsed on every idle row is motion on most rows at
    once, which spends the attention the terminal states need.
    """
    class _Session:
        def __init__(self, session_id, status, stamp):
            self.session_id, self.status, self.status_updated_at = (
                session_id, status, stamp)

    class _Dispatch:
        WAITING_STATUS = "waiting"
        BUSY_STATUS = "busy"
        SHELL_STATUS = "shell"
        IDLE_STATUS = "idle"
        DELIVERABLE_STATUSES = ("idle", "busy")

        class quick:
            @staticmethod
            def live_sessions(config_dir=None):
                return [_Session("busy-one", "busy", 1_700_000_000_000),
                        _Session("idle-one", "idle", 1_700_000_000_000),
                        _Session("blocked-one", "waiting", 1_700_000_000_000),
                        _Session("odd-one", "compacting", 1_700_000_000_000)]

    monkeypatch.setattr(server, "dispatch_module", lambda: _Dispatch)
    windows = [{"session_id": s} for s in
               ("busy-one", "idle-one", "blocked-one", "odd-one")]

    server.attach_blocked(windows)

    busy, idle, blocked, odd = windows
    assert (busy["activity"], busy["activity_since"]) == ("busy", 1_700_000_000.0)
    assert (idle["activity"], idle["activity_since"]) == ("idle", None)

    # A blocked row's word is the pill, so the slot holds no activity word to compete
    # with it. `blocked` and `activity` are set from one branch and cannot both speak.
    assert (blocked["blocked"], blocked["activity"]) == (True, "")

    # A status the vocabulary does not cover draws nothing rather than the likelier
    # word. The row was read — `observed` is True and `blocked` is a real False — so
    # an empty slot here means "read, not stopped, and no word for it", which is not
    # the same pixel as the unobserved row's *not in reach*.
    assert (odd["observed"], odd["blocked"]) == (True, False)
    assert (odd["activity"], odd["activity_since"]) == ("", None)


def test_an_unparseable_start_stamp_is_absent_rather_than_now():
    """A fabricated start time is indistinguishable on the wire from a recorded one.

    The row renders identity partly from `started`, so inventing one would make two
    sessions look equally well-known when only one is.
    """
    # Parsed as UTC, not as local time: the ledger writes `date -u` and a naive
    # parse would skew every stamp by the box's offset.
    assert server._ledger_epoch("2026-08-15T16:17:41Z") == 1786810661.0
    assert server._ledger_epoch("") is None
    assert server._ledger_epoch("not a timestamp") is None
    assert server._ledger_epoch("2026-08-15 16:17:41") is None


def test_pane_state_flags_survive_the_projection():
    dead = "4\tmain\t0\tbash\t80\t24\t1\t/home/op"
    (window,) = parse_windows(dead)

    assert window["dead"] is True
    assert window["active"] is False
    assert window["width"] == 80 and window["height"] == 24


# ---- the spawn picker IS the whitelist ----


def test_the_picker_offers_favorites_first_and_scans_for_repos(tmp_path):
    code = tmp_path / "code"
    _repo(code / "alpha")
    _repo(code / "beta")
    (code / "not-a-repo").mkdir()

    # The store, too: left at its default this reads the operator's real
    # `~/.thalamus/console/favorites.json`, and the test then asserts against
    # whatever directories that box happens to have starred.
    cfg = Config(project_root=_repo(code / "alpha"), scan_roots=[code],
                 favorites_store=tmp_path / "favorites.json")
    dirs, allowed = spawn_dirs(cfg)

    assert dirs[0]["favorite"] is True and dirs[0]["label"] == "alpha"
    assert [d["label"] for d in dirs] == ["alpha", "beta"]  # deduped; no plain dirs
    assert allowed == {str(code / "alpha"), str(code / "beta")}


def test_a_directory_the_picker_never_offered_cannot_be_spawned_into(tmp_path):
    """The whitelist is recomputed from the same function that built the picker, so
    a request naming any other path is refused — including one reached by climbing
    out of an offered directory."""
    code = tmp_path / "code"
    _repo(code / "alpha")
    secret = _repo(tmp_path / "elsewhere")
    cfg = Config(project_root=code / "alpha", scan_roots=[code])

    with _serving(cfg) as post:
        status, body = post("/api/spawn", {"scope": "main", "dir": str(secret)})
        assert status == 400 and "allowed list" in body["error"]

        status, body = post(
            "/api/spawn", {"scope": "main", "dir": str(code / "alpha" / ".." / "elsewhere")}
        )
        assert status == 400 and "allowed list" in body["error"]


# ---- a shell is a terminal, not a session ----
#
# The console opens plain tmux windows so the operator can run commands from the
# phone. Everything under here is one claim: the lifecycle machinery built for an
# agent must not be pointed at a window that has no agent in it. The expensive half
# is silent — `/exit` at a bash prompt is `command not found`, so the pane never
# dies and a close waits out its whole four-minute grace budget before force-killing
# a shell that would have gone instantly.

SHELL_WINDOW = ("2\tshell\t0\tbash\t120\t50\t0\t/home/op/code/thalamus\t\t%9\t1010")


def test_a_console_opened_shell_window_is_marked_as_one():
    """Both halves of the marker are required, and each one alone is wrong.

    The name alone would hand the fast paths to any window an operator renamed by
    hand; an empty harness alone covers every window running something we do not
    recognise, including an agent launched by hand from a prompt.
    """
    (shell,) = parse_windows(SHELL_WINDOW)
    assert shell["shell"] is True
    assert shell["harness"] == ""

    (agent,) = parse_windows(CLAUDE_START)
    assert agent["shell"] is False

    named_but_running_an_agent = SHELL_WINDOW.replace("\t\t%9", "\tclaude --agent x\t%9")
    (impostor,) = parse_windows(named_but_running_an_agent)
    assert impostor["shell"] is False


def test_closing_a_shell_does_not_wait_out_a_sessionend_that_cannot_come(monkeypatch):
    """`/exit` is an agent's word. A bash prompt answers `command not found` and
    keeps running, so the graceful path can only end in the forced one — four
    minutes later, on a window that had nothing to distil."""
    calls: list[tuple] = []
    monkeypatch.setattr(server, "tmux", _tmux_stub(calls, ["@7"]))
    monkeypatch.setattr(server, "_pinned_session", lambda cfg, idx: {})
    recorded: list[tuple] = []
    monkeypatch.setattr(server, "_record_forced_kill",
                        lambda who, op: recorded.append((who, op)))

    server.close_window(Config(session="thalamus"), 2, shell=True)

    assert ("kill-window", "-t", "@7") in calls
    assert not any(c[0] == "send-keys" for c in calls), "typed at a shell's prompt"
    assert recorded == [], "a shell has no SessionEnd to have skipped"


def test_restarting_a_shell_respawns_it_rather_than_typing_at_its_prompt(monkeypatch):
    """`respawn-window -k` re-runs the window's creation command, which for a shell
    window is no command at all — tmux starts a fresh login shell in the same
    directory (measured, tmux 3.4)."""
    calls: list[tuple] = []
    monkeypatch.setattr(server, "tmux", _tmux_stub(calls, ["@7"]))
    monkeypatch.setattr(server, "_pinned_session", lambda cfg, idx: {})
    recorded: list[tuple] = []
    monkeypatch.setattr(server, "_record_forced_kill",
                        lambda who, op: recorded.append((who, op)))

    server.recycle_window(Config(session="thalamus"), 2, shell=True)

    assert ("respawn-window", "-k", "-t", "@7") in calls
    assert not any(c[0] == "send-keys" for c in calls)
    assert recorded == []


def test_a_shell_is_not_opened_where_there_is_no_roster_session_to_hold_it(monkeypatch):
    """`new-session` would put the shell at the lowest window index — the anchor the
    console references and nothing can close — where it would outrank every real
    session for the life of the tmux server."""
    def tmux(*args):
        return subprocess.CompletedProcess(args, 1 if args[0] == "has-session" else 0, "", "")
    monkeypatch.setattr(server, "tmux", tmux)

    ok, output = server.open_shell(Config(session="thalamus"), Path("/home/op"))

    assert ok is False and "no roster session" in output


def test_a_shell_that_did_not_survive_being_opened_is_reported_as_a_failure(monkeypatch):
    """tmux reports success once it has forked, and a window whose shell could not
    start leaves no corpse behind with `remain-on-exit` off. Its absence is the only
    report there is, and without this the phone shows a button that did nothing."""
    def tmux(*args):
        out = "@9" if args[0] == "new-window" else ""
        return subprocess.CompletedProcess(args, 0, out, "")
    monkeypatch.setattr(server, "tmux", tmux)
    monkeypatch.setattr(server.time, "sleep", lambda _s: None)

    ok, output = server.open_shell(Config(session="thalamus"), Path("/home/op"))

    assert ok is False and "exited immediately" in output


def test_an_opened_shell_carries_no_scope_and_no_command(monkeypatch):
    """What the window is *not* given is the whole design: no command (so tmux runs
    the login shell and `pane_start_command` stays empty, which is what keeps every
    reader downstream from taking it for an agent), and no `THALAMUS_SCOPE`."""
    calls: list[tuple] = []

    def tmux(*args):
        calls.append(args)
        out = "@9" if args[0] == "new-window" else ("@9" if args[0] == "list-windows" else "")
        return subprocess.CompletedProcess(args, 0, out, "")
    monkeypatch.setattr(server, "tmux", tmux)
    monkeypatch.setattr(server.time, "sleep", lambda _s: None)

    ok, output = server.open_shell(Config(session="thalamus"), Path("/home/op/code/alpha"))

    (create,) = [c for c in calls if c[0] == "new-window"]
    assert "--" not in create and not any("THALAMUS_SCOPE" in a for a in create)
    assert "-n" in create and create[create.index("-n") + 1] == server.SHELL_WINDOW_NAME
    assert create[create.index("-c") + 1] == "/home/op/code/alpha"
    assert ok is True and "/home/op/code/alpha" in output


def test_a_directory_the_picker_never_offered_cannot_be_opened_as_a_shell(tmp_path):
    """The same whitelist as a spawn, and for a sharper reason: this endpoint hands
    the caller a shell, so the directory it names is the one thing that must not be
    arbitrary."""
    code = tmp_path / "code"
    _repo(code / "alpha")
    secret = _repo(tmp_path / "elsewhere")
    cfg = Config(project_root=code / "alpha", scan_roots=[code],
                 favorites_store=tmp_path / "favorites.json")

    with _serving(cfg) as post:
        status, body = post("/api/shell", {"dir": str(secret)})
        assert status == 400 and "allowed list" in body["error"]

        status, body = post("/api/shell", {"dir": None})
        assert status == 400


def test_a_shell_window_is_offered_no_slash_commands(tmp_path, monkeypatch):
    """`/clear` and `/model` are an agent's words. A hint strip that offers them over
    a bash prompt is a list of commands that will all fail."""
    monkeypatch.setattr(server, "list_windows",
                        lambda cfg: parse_windows(SHELL_WINDOW + "\n" + CLAUDE_START))
    cfg = Config(project_root=tmp_path)

    assert server.list_commands(cfg, 2) == []
    assert server.list_commands(cfg, 0), "an agent window still gets its commands"


def test_the_read_view_tells_a_shell_apart_from_a_session_it_cannot_resolve(monkeypatch):
    """`unresolved` tells the operator to restart the window and it will resolve. A
    shell restarted a hundred times still has no transcript, so answering it with
    that sentence is advice that cannot work."""
    monkeypatch.setattr(server, "list_windows", lambda cfg: parse_windows(SHELL_WINDOW))
    monkeypatch.setattr(server, "transcript_module", lambda: object())

    window, feed, reason = server.read_feed(Config(session="thalamus"), 2)

    assert reason == "shell" and feed is None and window is not None
    assert reason in server.PERMISSION_MODE_READ


def test_a_window_reports_the_room_it_was_created_in(tmp_path):
    """
    Scenario: tmux lists a member window whose start command carries the room

    Verifications:
    - the room is projected onto the window
    - a window created without one reports no room

    Read from `#{pane_start_command}` rather than the window name: the launcher
    puts the room in an `env` prefix on the window's argv, which is what a
    `respawn-window` re-executes, so the start command agrees with the process even
    after the recycle button drops tmux's `-e`. The window name stays the bare
    scope — the room is a second dimension over the roster, not a renaming of it.
    """
    member = ("2\thomelab\t1\tclaude\t60\t50\t0\t/home/op/code/thalamus\t"
              "env THALAMUS_ROOM=alpha CLAUDE_CONFIG_DIR=/home/op/.thalamus/rooms/alpha "
              "claude --agent thalamus-homelab --name alpha-homelab")
    solo = "1\tmain\t0\tclaude\t60\t50\t0\t/home/op/code/thalamus\tclaude"

    rooms = {w["index"]: w["room"] for w in parse_windows("\n".join([member, solo]))}

    assert rooms == {2: "alpha", 1: ""}


def test_a_room_name_that_is_not_a_room_name_is_refused(tmp_path):
    """
    Scenario: a spawn request naming a room with a path or regex metacharacter

    Verifications:
    - it is refused before anything is created

    Naming a room IS creating it (the launcher provisions the dir on the way in),
    so this field is the one place a client's string reaches both a filesystem path
    under ROOMS_DIR and the pattern `room-guard.sh` interpolates to decide who a
    member may message.
    """
    code = tmp_path / "code"
    cfg = Config(project_root=_repo(code / "alpha"), scan_roots=[code])

    with _serving(cfg) as post:
        for bad in ("../escape", "a/b", "Alpha", "a|b"):
            status, body = post("/api/spawn",
                                {"scope": "main", "dir": str(code / "alpha"), "room": bad})
            assert status == 400 and body["error"] == "invalid room name", bad


def test_the_spawn_endpoint_names_the_room_and_never_inherits_one(tmp_path, monkeypatch):
    """
    Scenario: the console spawns into a room, and then spawns solo

    Verifications:
    - the room from the request reaches `windows.spawn`
    - a request with no room passes "" — not None, which would mean "read the env"

    The console is a long-lived server process. If it left the room to
    `resolve_room()`, every session spawned from the phone would silently join
    whatever room the *server* was started in, and the phone would have no way to
    say otherwise.
    """
    code = tmp_path / "code"
    cfg = Config(project_root=_repo(code / "alpha"), scan_roots=[code])
    seen: list[dict] = []
    monkeypatch.setattr(windows, "spawn",
                        lambda scope, cwd, **kw: seen.append({"scope": scope, **kw}))

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        post("/api/spawn", {"scope": "main", "dir": str(code / "alpha"), "room": "alpha"})
        post("/api/spawn", {"scope": "main", "dir": str(code / "alpha")})

    assert [s["room"] for s in seen] == ["alpha", ""]
    # And the harness the request did not name is the default, never the last one
    # some other request asked for.
    assert [s["harness"] for s in seen] == ["claude", "claude"]


def test_a_spawn_whose_window_died_is_reported_failed(tmp_path, monkeypatch):
    """
    Scenario: `windows.spawn` reports the window it made did not survive its settle

    Verifications:
    - the response is a failure, not the success every layer below it reported
    - what the window printed on the way out reaches the phone
    - the operator is told to check PATH, which is the cause in almost every case

    `tmux new-window` returns 0 as soon as it has forked — before the command it
    was given has execed. A window whose command cannot be executed at all dies
    instantly and is reaped, while tmux, `pin`, and the console all still see
    success. Measured 2026-08-08: with `claude` off the server's PATH every spawn
    answered ok and produced nothing, which reads on a phone as a button that does
    nothing at all. The verdict is `windows`', since it is the only layer holding the
    id of the window it made; the console's job is that it reaches the operator.
    """
    code = tmp_path / "code"
    cfg = Config(project_root=_repo(code / "alpha"), scan_roots=[code])

    def died(*a, **k):
        raise windows.WindowDied("the window was created and its command exited (exit 1) "
                             "— it printed: Not logged in.")

    monkeypatch.setattr(windows, "spawn", died)

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/spawn", {"scope": "main", "dir": str(code / "alpha")})

    assert status == 500 and body["ok"] is False
    assert "Not logged in." in body["output"]
    assert "PATH" in body["output"]


def test_only_a_dead_window_gets_the_path_hint(tmp_path, monkeypatch):
    """A launch that refused itself already said why, and PATH is not it.

    The hint is a guess — a good one for a window that died silently, noise on top
    of a refusal that named its own reason, and misleading if the operator acts on
    it.
    """
    code = tmp_path / "code"
    cfg = Config(project_root=_repo(code / "alpha"), scan_roots=[code])

    def refused(*a, **k):
        raise ValueError("not a directory: /home/op/code/gone")

    monkeypatch.setattr(windows, "spawn", refused)

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/spawn", {"scope": "main", "dir": str(code / "alpha")})

    assert status == 500 and body["ok"] is False
    assert "not a directory" in body["output"]
    assert "PATH" not in body["output"]


def test_the_harness_the_phone_picked_is_the_one_that_launches(tmp_path, monkeypatch):
    """
    Scenario: the sheet's harness chip is tapped over to Cursor and a session spawned

    Verifications:
    - the harness from the request reaches `windows.spawn`
    - the picker offers exactly the harnesses that can be pinned, and says which of
      them carries a persona

    The sheet cannot hold its own harness list: `LAUNCH_SHAPES` is what a spawn is
    validated against, so a chip the client invented would be refused after the tap.
    `persona` rides along because the two choices are not the same object — a Cursor
    pin routes and is bounded and has no charter — and the sheet is the only place
    that difference is visible before the window exists.
    """
    code = tmp_path / "code"
    cfg = Config(project_root=_repo(code / "alpha"), scan_roots=[code])
    seen: list[dict] = []
    monkeypatch.setattr(windows, "spawn",
                        lambda scope, cwd, **kw: seen.append({"scope": scope, **kw}))

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        options = post.get("/api/spawn-options")
        post("/api/spawn", {"scope": "main", "dir": str(code / "alpha"),
                            "harness": "cursor"})

    from thalamus.harness.launcher import LAUNCH_SHAPES

    assert [s["harness"] for s in seen] == ["cursor"]
    # Derived from the same table the spawn is validated against, not listed: a
    # literal pair here made adding a third harness look like a console regression
    # when the picker was in fact correct, and would have let a harness join the
    # registry and never reach the sheet without anything failing.
    # Table order, not sorted: the endpoint's first entry is the default it falls back
    # to, so the order is load-bearing and asserting a sorted view would let a new
    # harness silently become the default.
    assert options["harnesses"] == [
        {"harness": name, "persona": shape.persona_flag is not None}
        for name, shape in LAUNCH_SHAPES.items()
    ]
    assert options["harnesses"][0]["harness"] == "claude"
    assert {"harness": "cursor", "persona": False} in options["harnesses"]


def test_a_harness_with_no_launch_shape_is_refused(tmp_path):
    """A harness that cannot be pinned is refused before anything is created.

    `launch_argv` raises for it, which would otherwise reach the phone as the last
    line of a stack trace instead of a reason.
    """
    code = tmp_path / "code"
    cfg = Config(project_root=_repo(code / "alpha"), scan_roots=[code])

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/spawn", {"scope": "main", "dir": str(code / "alpha"),
                                           "harness": "no-such-harness"})

    assert status == 400 and body["error"] == "unknown harness"


def test_the_console_runs_with_no_thalamus_around_it(tmp_path, monkeypatch):
    """
    Scenario: `server.py` run by a bare python3, with the package unimportable

    Verifications:
    - the tmux bridge still serves — panes, keys, input are unaffected
    - the expert controls report themselves unavailable instead of raising

    The bridge is stdlib-only on purpose; only the expert layer (scopes, spawn,
    roster, rooms) needs the package. Keeping that seam real is what lets the
    console be run without a checkout, and what keeps a missing dependency from
    taking down the surface an operator reaches for when something is already wrong.
    """
    monkeypatch.setattr(server, "_pin_cache", None)
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"), session="s")

    assert server.has_experts() is False
    assert server.known_scopes() == []
    assert server.spawn_harnesses() == []

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        spawned, body = post("/api/spawn", {"scope": "main", "dir": str(tmp_path)})
        keyed, _ = post("/api/key", {"index": 0, "key": "enter"})

    assert spawned == 503 and "unavailable" in body["error"]
    assert keyed == 200  # the bridge is untouched by the package being absent


def test_a_held_key_replays_in_one_tmux_call(tmp_path):
    """Holding a key must cost one process launch, not one per repeat.

    The client coalesces a run of the same key into a single request carrying its
    count; this is the other half — `send-keys -N` replays it inside tmux instead
    of the console spawning a process per keystroke.
    """
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"), session="s")

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, _ = post("/api/key", {"index": 0, "key": "backspace", "count": 12})
        sends = [c for c in post.fake.calls if c[0] == "send-keys"]

    assert status == 200
    assert len(sends) == 1, "a counted repeat must not fan out into many calls"
    assert "-N" in sends[0] and sends[0][sends[0].index("-N") + 1] == "12"
    assert sends[0][-1] == "BSpace"


def test_a_single_key_does_not_use_the_repeat_flag(tmp_path):
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"), session="s")

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        post("/api/key", {"index": 0, "key": "enter"})
        sends = [c for c in post.fake.calls if c[0] == "send-keys"]

    assert len(sends) == 1 and "-N" not in sends[0]


@pytest.mark.parametrize(
    "count,expected",
    [(10_000, "64"), (-5, None), (0, None), ("nonsense", None), (None, None)],
)
def test_the_repeat_count_is_clamped_whatever_the_client_sends(tmp_path, count, expected):
    """The count is client-supplied and this server has no authentication, so
    nothing reachable here may ask it for an unbounded amount of work."""
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"), session="s")

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, _ = post("/api/key", {"index": 0, "key": "backspace", "count": count})
        sends = [c for c in post.fake.calls if c[0] == "send-keys"]

    assert status == 200
    assert len(sends) == 1
    if expected is None:
        assert "-N" not in sends[0]          # clamped to a single press
    else:
        assert sends[0][sends[0].index("-N") + 1] == expected


def test_an_unknown_scope_is_refused_before_any_directory_check(tmp_path):
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"))

    with _serving(cfg) as post:
        status, body = post("/api/spawn", {"scope": "../../etc", "dir": str(tmp_path)})

    assert status == 400 and body["error"] == "unknown scope"


def test_defaults_describe_one_machine_and_nothing_is_hardcoded_elsewhere(tmp_path):
    """An operator who passes no flags still gets a usable picker — their checkout,
    starred, plus its neighbours — and an admin sheet that manages no units."""
    cfg = Config(project_root=_repo(tmp_path / "code" / "thalamus"))

    assert cfg.favorites == [tmp_path / "code" / "thalamus"]
    assert cfg.scan_roots == [tmp_path / "code"]
    assert cfg.services == []


# ---- frame themes ----


def _frames_file(tmp_path: Path, entries: str) -> Path:
    f = tmp_path / "frames.lua"
    f.write_text(entries)
    return f


def _frame_entry(name: str, path: Path) -> str:
    return (f'{{ name = "{name}", path = "{path}", '
            'panel = { left = 0.1, right = 0.2, top = 0.05, bottom = 0.3 } },')


def test_no_frames_are_configured_by_default(tmp_path):
    """A shipped package reads no other application's config directory unasked, so
    the feature is off until a path is named. Off means empty, never an error."""
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"))

    assert cfg.frames_file is None
    assert server.frames(cfg) == []
    assert server.frame_bytes(cfg, "anything") == (None, None)


def test_a_frame_whose_image_is_missing_is_dropped_not_offered(tmp_path):
    """A stale frame file degrades to fewer frames, never to a broken background.

    The file names absolute paths on one machine; images move and are deleted. The
    client must only ever be offered frames that can actually be served.
    """
    art = tmp_path / "real.png"
    art.write_bytes(b"\x89PNG\r\n\x1a\n")
    entries = (_frame_entry("real.png", art)
               + _frame_entry("gone.png", tmp_path / "gone.png")
               + _frame_entry("notanimage.txt", tmp_path / "notanimage.txt"))
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"),
                 frames_file=_frames_file(tmp_path, entries))

    assert [f["name"] for f in server.frames(cfg)] == ["real.png"]


def test_a_malformed_panel_fraction_is_dropped_not_raised(tmp_path):
    """The regex is looser than `float()`, and this function promises never to raise.

    `[-\\d.]+` happily matches `1.2.3` and a bare `-`. Converting one of those
    would raise out of `frames()` and 500 the endpoint — `do_GET`'s blanket handler
    turns that into a readable error instead of a dropped connection, but it is
    still the surface gone for an operator who reached for it because something
    else was already wrong. A typo'd fraction is a dropped frame, exactly like a
    missing image is.
    """
    art = tmp_path / "real.png"
    art.write_bytes(b"\x89PNG\r\n\x1a\n")
    bad = (f'{{ name = "bad.png", path = "{art}", '
           'panel = { left = 1.2.3, right = 0.2, top = 0.05, bottom = 0.3 } },')
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"),
                 frames_file=_frames_file(tmp_path, bad + _frame_entry("real.png", art)))

    assert [f["name"] for f in server.frames(cfg)] == ["real.png"]


def test_a_frame_is_addressed_by_name_and_never_by_path(tmp_path):
    """
    Scenario: a client asks for a frame, and then asks for a file it names itself

    Verifications:
    - a known name serves the bytes the frame file recorded
    - a path-shaped request matches no name, so it is a 404 rather than a read

    The request contributes only a name, matched for equality against the parsed
    list; the path served is always the one on record. Traversal is not expressible
    even though the art lives outside the package.
    """
    art = tmp_path / "real.png"
    art.write_bytes(b"\x89PNG\r\n\x1a\nDATA")
    secret = tmp_path / "secret.png"
    secret.write_bytes(b"\x89PNG\r\n\x1a\nSECRET")
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"),
                 frames_file=_frames_file(tmp_path, _frame_entry("real.png", art)))

    blob, ctype = server.frame_bytes(cfg, "real.png")
    assert blob == b"\x89PNG\r\n\x1a\nDATA" and ctype == "image/png"
    assert server.frame_bytes(cfg, f"../../{secret}") == (None, None)
    assert server.frame_bytes(cfg, str(secret)) == (None, None)


def test_the_frame_list_never_leaks_a_path_from_this_machine(tmp_path):
    """The client addresses frames by name, so the absolute paths stay server-side —
    they describe one operator's disk and the client has no use for them."""
    art = tmp_path / "real.png"
    art.write_bytes(b"\x89PNG\r\n\x1a\n")
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"),
                 frames_file=_frames_file(tmp_path, _frame_entry("real.png", art)))

    with _serving(cfg) as post:
        body = post.get("/api/frames")

    assert body["frames"] == [{"name": "real.png",
                               "panel": {"left": 0.1, "right": 0.2,
                                         "top": 0.05, "bottom": 0.3}}]
    assert str(tmp_path) not in json.dumps(body)


# ---- input the client names, never composes ----


def test_every_forwardable_key_is_a_tmux_key_name_not_an_argument():
    """The client sends `ctrl-c`, never `C-c` and never a tmux flag. Anything not
    in the map is refused, so a request can't reach send-keys with an option."""
    for name, key in server.KEYMAP.items():
        assert name == name.lower()
        assert not key.startswith("-"), f"{name} maps to something tmux reads as a flag"
    assert server.KEYMAP["ctrl-c"] == "C-c"
    assert server.KEYMAP["shift-tab"] == "BTab"


def test_an_unnamed_key_is_refused(tmp_path):
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"))

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/key", {"index": 0, "key": "kill-session"})

    assert status == 400 and body["error"] == "unknown key"


def test_input_to_a_window_that_does_not_exist_is_refused(tmp_path):
    """Indexes are validated against the live window list, so a stale tab in a
    phone left open for a day can't type into whatever now holds that index."""
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"))

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/send", {"index": 9, "text": "hello"})

    assert status == 400 and body["error"] == "unknown window"


def test_a_boolean_window_index_is_refused(tmp_path):
    """JSON `false` equals window 0 in Python, but the target would render as
    `<session>:False`, which names no window — so it is refused, not reported sent."""
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"))

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/send", {"index": False, "text": "hello"})

    assert status == 400 and body["error"] == "unknown window"


def test_the_anchor_cannot_be_closed(tmp_path):
    """Closing it would leave the plane with no reference cwd and no way back."""
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"))

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/close", {"index": 0})

    assert status == 400 and "anchor" in body["error"]


def test_only_configured_units_are_restartable(tmp_path):
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"),
                 services=["thalamus-console.service"])

    with _serving(cfg) as post:
        status, body = post("/api/service", {"unit": "sshd.service"})

    assert status == 400 and body["error"] == "unknown unit"


# ---- environments this console does not have ----


def _no_binary(monkeypatch, name: str):
    """Make every shell-out from the console module fail the way an absent binary
    does, which is `FileNotFoundError` and not a non-zero exit."""
    def raiser(command, *a, **kw):
        raise FileNotFoundError(2, "No such file or directory", name)

    monkeypatch.setattr(server.subprocess, "run", raiser)


def test_a_host_with_no_service_manager_reports_it_instead_of_breaking_the_connection(
        tmp_path, monkeypatch):
    """
    Scenario: `--service` naming a unit, on a box with no supervisor to drive it

    Verifications:
    - the status read reports a state rather than raising
    - the restart comes back as a refusal carrying the reason

    Reachable only with `--service`, and the section is hidden when nothing is
    named — but the client renders any state that is not `active` as a bad row, so
    a word here is a status while an exception is a request that never answered.
    """
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"),
                 services=["thalamus-console.service"])
    _no_binary(monkeypatch, "systemctl")

    assert server.service_status(cfg) == [
        {"unit": "thalamus-console.service", "state": server.NO_SUPERVISOR}
    ]
    assert "systemd-run" in (server.service_restart("thalamus-console.service") or "")


def test_a_restart_with_no_service_manager_answers_the_phone_with_the_reason(
        tmp_path, monkeypatch):
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"),
                 services=["thalamus-console.service"])

    with _serving(cfg) as post:
        _no_binary(monkeypatch, "systemd-run")
        status, body = post("/api/service", {"unit": "thalamus-console.service"})

    assert status == 200
    assert body["ok"] is False
    assert "systemd-run" in body["error"]


# ---- macOS: the same three operations through launchd ----
#
# Every one of these runs on Linux, because the platform is a function call
# (`service_manager`) rather than an import-time constant — a mac cell in CI cannot
# be the only place this is exercised, since it is exactly the box no one has when
# the sheet stops working.


def _on_darwin(monkeypatch):
    monkeypatch.setattr(server, "service_manager", lambda: "launchd")


def _launchctl(monkeypatch, stdout: str, code: int = 0):
    """Answer `launchctl list` with a canned job dictionary."""
    calls = []

    def fake(command, *a, **kw):
        calls.append(command)
        return subprocess.CompletedProcess(command, code, stdout, "")

    monkeypatch.setattr(server.subprocess, "run", fake)
    return calls


# A real `launchctl list <label>` dictionary, trimmed to the keys that are read.
RUNNING = '{\n\t"PID" = 4711;\n\t"LastExitStatus" = 0;\n\t"Label" = "com.x";\n};\n'
STOPPED = '{\n\t"LastExitStatus" = 0;\n\t"Label" = "com.x";\n};\n'
CRASHED = '{\n\t"LastExitStatus" = 256;\n\t"Label" = "com.x";\n};\n'


@pytest.mark.parametrize("stdout, code, state", [
    (RUNNING, 0, "active"),
    (STOPPED, 0, "inactive"),
    # A job that died is `failed` in the word the sheet already renders red, rather
    # than a launchd exit code no reader of that row can interpret.
    (CRASHED, 0, "failed"),
    # `--service` names a job the operator claims exists. A label with no job behind
    # it is a configuration mistake, and must not read as an ordinary stopped one.
    ("Could not find service\n", 113, "not loaded"),
    # A refusal this cannot read is `unknown`. `list` is legacy: were it withdrawn,
    # treating every non-zero exit as "not loaded" would report every managed job as
    # a label naming nothing — a confident wrong answer in place of a true one.
    ("Usage: launchctl <subcommand>\n", 64, "unknown"),
])
def test_launchd_states_arrive_in_the_vocabulary_the_sheet_renders(
        tmp_path, monkeypatch, stdout, code, state):
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"),
                 services=["com.thalamus_console"])
    _on_darwin(monkeypatch)
    calls = _launchctl(monkeypatch, stdout, code)

    assert server.service_status(cfg) == [
        {"unit": "com.thalamus_console", "state": state}
    ]
    assert calls == [["launchctl", "list", "com.thalamus_console"]]


def test_a_mac_without_launchctl_reports_it_like_any_other_absent_supervisor(
        tmp_path, monkeypatch):
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"),
                 services=["com.thalamus_console"])
    _on_darwin(monkeypatch)
    _no_binary(monkeypatch, "launchctl")

    assert server.service_status(cfg) == [
        {"unit": "com.thalamus_console", "state": server.NO_SUPERVISOR}
    ]


def test_a_launchd_restart_is_launchds_work_and_outlives_this_process(monkeypatch):
    """
    Scenario: the admin sheet restarts a unit on macOS

    Verifications:
    - the kill and the start are asked of launchd, in the GUI domain of this user
    - the client runs in its own session, so the job's death cannot take it along

    The unit being restarted is usually the one serving the request that asked for
    it. On Linux `systemd-run` buys this by escaping the cgroup; here the request is
    launchd's to carry out, and `start_new_session` keeps the process that files it
    out of the process group launchd is about to signal.
    """
    _on_darwin(monkeypatch)
    spawned = {}

    def fake_popen(command, **kw):
        spawned["command"] = command
        spawned["kw"] = kw
        return object()

    monkeypatch.setattr(server.subprocess, "Popen", fake_popen)

    assert server.service_restart("com.thalamus_console") is None
    assert spawned["command"] == [
        "launchctl", "kickstart", "-k",
        f"gui/{os.getuid()}/com.thalamus_console",
    ]
    assert spawned["kw"]["start_new_session"] is True


def test_a_mac_restart_with_no_launchctl_answers_with_the_reason(monkeypatch):
    _on_darwin(monkeypatch)

    def raiser(command, **kw):
        raise FileNotFoundError(2, "No such file or directory", "launchctl")

    monkeypatch.setattr(server.subprocess, "Popen", raiser)

    assert "launchctl" in (server.service_restart("com.thalamus_console") or "")


def test_an_endpoint_that_raises_answers_an_error_rather_than_dropping_the_socket(
        tmp_path, monkeypatch):
    """
    Scenario: a GET reader raises — the shape of every absent-binary failure

    Verifications:
    - the client gets a 500 naming the exception, not a closed connection

    Every reader behind `do_GET` shells out to something, and a browser shown a
    connection that closed has nothing to report and nothing to act on. The
    handler thread dying is also silent: `log_message` is off.
    """
    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"))

    def boom():
        raise FileNotFoundError(2, "No such file or directory", "git")

    with _serving(cfg) as post:
        monkeypatch.setattr(server, "build_info", boom)
        status, body = post.get_status("/api/build")

    assert status == 500
    assert "FileNotFoundError" in body["error"]


def test_the_port_being_taken_is_a_sentence_naming_it(tmp_path):
    """
    Scenario: `thalamus console` while something already holds the port

    Verifications:
    - the failure names the port and the flag that moves this console off it
    - it is `PortInUse`, so the CLI prints one line instead of a traceback

    Almost always a console the operator already has running, which is an ordinary
    thing to have done and not a defect in the tool.
    """
    import socket

    cfg = Config(project_root=_repo(tmp_path / "code" / "alpha"))
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        held.listen(1)
        port = held.getsockname()[1]

        with pytest.raises(server.PortInUse) as taken:
            server.serve(cfg, host="127.0.0.1", port=port)

    assert str(port) in str(taken.value)
    assert "--port" in str(taken.value)


# ---- harness ----


class _FakeTmux:
    """Records argv lists and answers `list-windows` from a fixed screenful.

    Recording rather than executing is the point: a test that let these through
    would drive the operator's real roster.
    """

    def __init__(self, windows: str = "", screens: dict[int, str] | None = None,
                 alternate: set[int] | None = None):
        self.windows = windows
        # `capture-pane` answers from here, keyed by window index. Mutable, so a
        # test can move one window's screen between two polls.
        self.screens = screens if screens is not None else {}
        # Which windows are on the alternate screen. Every window in the roster
        # fixtures runs a TUI, so that is the default — and it is the answer that
        # decides whether a capture asks for scrollback.
        self.alternate = alternate
        self.calls: list[tuple[str, ...]] = []

    def _alt_rows(self) -> str:
        rows = []
        for line in self.windows.splitlines():
            i = line.partition("\t")[0]
            if i.isdigit():
                alt = 1 if self.alternate is None or int(i) in self.alternate else 0
                rows.append(f"{i}\t{alt}")
        return "\n".join(rows) + ("\n" if rows else "")

    def __call__(self, *args: str) -> subprocess.CompletedProcess:
        self.calls.append(args)
        out = ""
        if args and args[0] == "list-windows":
            # Two different queries share this verb, and they are told apart the
            # only way tmux offers: by the format they asked for.
            out = self._alt_rows() if "alternate_on" in args[-1] else self.windows
        elif args and args[0] == "capture-pane":
            target = args[-1].rpartition(":")[2]
            out = self.screens.get(int(target), "") if target.isdigit() else ""
        return subprocess.CompletedProcess(args=list(args), returncode=0, stdout=out, stderr="")


# ---- launch posture ----

# A Cursor pin as `pin` really builds it: the room `env -u` prefix wraps a second `env`
# carrying the scope, so the binary is the third `env`-ish token in. Copied from a live
# roster rather than composed here, since the nesting is the part that breaks parsers.
CURSOR_START = ("1\thomelab\t0\tagent\t60\t50\t0\t/home/op/code/thalamus\t"
                "env -u THALAMUS_ROOM -u CLAUDE_CONFIG_DIR env THALAMUS_SCOPE=homelab "
                "agent --trust\t%84\t990")
CLAUDE_START = ("0\tmain\t1\tclaude\t60\t50\t0\t/home/op/code/thalamus\t"
                "env -u THALAMUS_ROOM -u CLAUDE_CONFIG_DIR claude --agent thalamus-qe "
                "--permission-mode auto\t%0\t991")


@pytest.mark.parametrize("start, harness", [
    ("claude", "claude"),
    ("env -u THALAMUS_ROOM -u CLAUDE_CONFIG_DIR claude --permission-mode auto", "claude"),
    ("env -u THALAMUS_ROOM env THALAMUS_SCOPE=homelab agent --trust", "cursor"),
    ("/usr/local/bin/claude --agent x", "claude"),
    ("bash", ""),
    ("", ""),
])
def test_the_harness_is_read_from_the_start_command(start, harness):
    """`pane_current_command` shows whatever is in the foreground, so a window shelling
    out reads as `bash`. The creation command is the one field that cannot disagree
    with what was launched — and its `env` prefix nests, which is what a one-`env`
    parser gets wrong on every room-launched Cursor window."""
    assert server.window_harness(start) == harness


def test_a_window_launched_under_an_older_posture_is_marked():
    """A flag rides the argv and the argv is fixed at window creation, so a posture
    change cannot reach a running session. Unmarked, that divergence is silent."""
    windows = parse_windows(CLAUDE_START, {"claude": ("--permission-mode", "auto")})
    assert windows[0]["harness"] == "claude" and windows[0]["policy_stale"] is False

    windows = parse_windows(CLAUDE_START, {"claude": ("--permission-mode", "acceptEdits")})
    assert windows[0]["policy_stale"] is True


def test_a_flag_and_a_value_must_appear_together_to_count():
    """Checking that every token is present somewhere would pass a window carrying the
    flag with a *different* value, which is exactly the drift worth catching."""
    scrambled = CLAUDE_START.replace("--permission-mode auto", "auto --permission-mode")
    assert parse_windows(scrambled, {"claude": ("--permission-mode", "auto")})[0][
        "policy_stale"] is True


def test_a_window_running_no_known_harness_is_never_stale():
    """A shell in a pane has no posture to be out of date with, and guessing one would
    badge it against some other harness's flags."""
    plain = "2\tshell\t0\tbash\t60\t50\t0\t/home/op\tbash\t%2\t992"
    assert parse_windows(plain, {"claude": ("--permission-mode", "auto")})[0][
        "policy_stale"] is False


def test_the_start_command_never_reaches_the_client():
    """It carries the launch environment. The projection ships the two facts derived
    from it and not the string itself."""
    window = parse_windows(CURSOR_START, {"cursor": ()})[0]
    assert window["harness"] == "cursor"
    assert "start" not in window and "THALAMUS_SCOPE" not in json.dumps(window)


def _own_store(tmp_path, monkeypatch):
    """Point the posture store at tmp_path.

    These cases all refuse, so none of them writes today — but the endpoint reaches
    the module defaults, and a test that starts passing is a test that starts editing
    the operator's real launch posture.
    """
    from thalamus.harness import launch_policy
    monkeypatch.setattr(launch_policy, "STORE", tmp_path / "policy.json")
    monkeypatch.setattr(launch_policy, "LEDGER", tmp_path / "policy.jsonl")


def test_the_posture_panel_serves_options_with_their_costs(tmp_path):
    cfg = Config(project_root=_repo(tmp_path / "alpha"))
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        body = post.get("/api/launch-policy")

    from thalamus.harness.launcher import LAUNCH_SHAPES

    harnesses = {h["harness"]: h for h in body["harnesses"]}
    # Every harness that offers a choice appears; one that offers none is omitted
    # rather than rendered as an empty control (server.py:launch_policy_view).
    assert set(harnesses) == {
        name for name, shape in LAUNCH_SHAPES.items() if shape.capabilities
    }
    cursor = harnesses["cursor"]["capabilities"][0]
    assert cursor["value"] == cursor["default"] == "manual"
    loose = [o for o in cursor["options"] if o["above_default"]]
    assert loose and all(o["drops"] for o in loose)


def test_a_refused_posture_reaches_the_phone_as_its_reason(tmp_path, monkeypatch):
    """The refusal prose is written for the person mid-decision and is the whole
    argument for the rule, so it is not flattened into a status code."""
    cfg = Config(project_root=_repo(tmp_path / "alpha"))
    _own_store(tmp_path, monkeypatch)
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        # Tightening is the case that still refuses a lifetime: a posture reverting
        # toward *more* permission on a timer is the forgotten-setting failure inverted.
        status, body = post("/api/launch-policy",
                            {"harness": "claude", "capability": "permission_posture",
                             "value": "manual", "ttl_hours": 24})

    assert status == 409 and "does not take a lifetime" in body["error"]


def test_an_unknown_posture_is_a_refusal_not_a_crash(tmp_path, monkeypatch):
    cfg = Config(project_root=_repo(tmp_path / "alpha"))
    _own_store(tmp_path, monkeypatch)
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/launch-policy",
                            {"harness": "cursor", "capability": "permission_posture",
                             "value": "sudo-everything"})

    assert status == 409 and "not a posture" in body["error"]


def _own_extractor_store(tmp_path, monkeypatch):
    """Point the extractor store at tmp_path.

    Sharper than the posture equivalent: one case here *succeeds*, and the module
    defaults are the file the operator's own SessionEnd hook reads on the next session
    that ends.
    """
    from thalamus.harness import extractor_policy
    monkeypatch.setattr(extractor_policy, "STORE", tmp_path / "extractor.json")
    monkeypatch.setattr(extractor_policy, "LEDGER", tmp_path / "extractor.jsonl")


def test_the_extraction_panel_serves_both_passes_with_what_they_cost(tmp_path, monkeypatch):
    cfg = Config(project_root=_repo(tmp_path / "alpha"))
    _own_extractor_store(tmp_path, monkeypatch)
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        body = post.get("/api/extractor-policy")

    from thalamus.harness import agents, extractor_policy

    # Both passes, always, in the order the panel stacks them. A payload carrying only
    # the one last asked about would let the phone render a stale card for the other.
    assert [p["pass"] for p in body["passes"]] == list(extractor_policy.PASS_KEYS)
    for view in body["passes"]:
        options = {o["value"]: o for o in view["options"]}
        # The deferring default plus every declared CLI. An uninstalled one is marked,
        # never omitted: an option that is silently absent tells the operator nothing,
        # which is the same silence a lost distillation already has.
        assert set(options) == {""} | set(agents.HARNESSES)
        assert view["value"] == {"harness": "", "model": ""}
        assert options["claude"]["drops"] == ""
        assert "eval cost" in options["codex"]["drops"]
        assert options["codex"]["models"] and options["codex"]["default_model"]


def test_choosing_an_extractor_from_the_phone_lands_and_reports_back(tmp_path, monkeypatch):
    """One round trip has to leave the panel showing the new state.

    The client renders from the POST's own response rather than re-fetching, so a
    response that omitted the new view would show the old setting until the sheet was
    reopened — on a surface whose only feedback is what it shows.
    """
    cfg = Config(project_root=_repo(tmp_path / "alpha"))
    _own_extractor_store(tmp_path, monkeypatch)
    from thalamus.harness import agents
    monkeypatch.setattr(agents.shutil, "which", lambda binary: f"/usr/bin/{binary}")

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/extractor-policy",
                            {"pass": "distill", "harness": "codex",
                             "model": "gpt-5.6-luna"})

    assert status == 200 and body["ok"] is True
    served = {p["pass"]: p for p in body["passes"]}
    assert served["distill"]["value"] == {"harness": "codex", "model": "gpt-5.6-luna"}
    assert body["change"]["to_harness"] == "codex" and body["change"]["pass"] == "distill"
    assert (tmp_path / "extractor.jsonl").exists(), "the change must be dateable later"


def test_moving_ingestion_leaves_distillation_where_it_was(tmp_path, monkeypatch):
    """The split the panel exists for, over the wire: a paper is one model call per
    chunk, so the ingest pass is the spend worth moving on its own."""
    cfg = Config(project_root=_repo(tmp_path / "alpha"))
    _own_extractor_store(tmp_path, monkeypatch)
    from thalamus.harness import agents
    monkeypatch.setattr(agents.shutil, "which", lambda binary: f"/usr/bin/{binary}")

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/extractor-policy",
                            {"pass": "ingest", "harness": "codex", "model": ""})

    assert status == 200
    served = {p["pass"]: p for p in body["passes"]}
    assert served["ingest"]["value"]["harness"] == "codex"
    assert served["distill"]["value"]["harness"] == ""


def test_a_pass_the_build_does_not_have_is_a_client_bug_not_a_decision(tmp_path, monkeypatch):
    """409 is reserved for a refusal written for the person mid-decision. An unknown
    pass is neither a decision nor readable prose about one."""
    cfg = Config(project_root=_repo(tmp_path / "alpha"))
    _own_extractor_store(tmp_path, monkeypatch)
    from thalamus.harness import agents
    monkeypatch.setattr(agents.shutil, "which", lambda binary: f"/usr/bin/{binary}")

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/extractor-policy",
                            {"pass": "summarise", "harness": "codex", "model": ""})

    assert status == 400 and "summarise" in body["error"]


def test_an_uninstalled_extractor_reaches_the_phone_as_its_reason(tmp_path, monkeypatch):
    """The refusal explains the failure it is preventing, which is a silent one:
    a missing binary fails inside the detached job SessionEnd forks."""
    cfg = Config(project_root=_repo(tmp_path / "alpha"))
    _own_extractor_store(tmp_path, monkeypatch)
    from thalamus.harness import agents
    monkeypatch.setattr(agents.shutil, "which", lambda binary: None)

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/extractor-policy",
                            {"pass": "distill", "harness": "codex", "model": ""})

    assert status == 409 and "PATH" in body["error"]


def _watching(tmp_path, monkeypatch):
    """A `DistillWatch` over throwaway files, installed as the console's singleton."""
    from thalamus_console.distill import STATE_V, DistillWatch     # noqa: PLC0415

    logs = tmp_path / "logs"
    logs.mkdir()
    state = tmp_path / "dismissed.json"
    state.write_text(json.dumps({"v": STATE_V, "seeded_at": time.time() - 3600,
                                 "dismissed": {}, "dismissed_kills": {}}))
    watch = DistillWatch(logs=logs, pins=tmp_path / "pins.jsonl", state=state,
                         kills=tmp_path / "killed.jsonl")
    monkeypatch.setattr(server, "_distill_cache", watch)
    return watch


def test_a_row_whose_id_is_not_hex_is_still_dismissible(tmp_path, monkeypatch):
    """Every row the widget serves carries a dismiss control, so every row it serves
    has to be dismissible — and the id is whatever wrote the row, not a shape this
    endpoint gets to assume. The killed-window ledger carries the first eight
    characters of whatever session id the console was handed, and a probe or an older
    build can leave a non-hex row in it: the qe suite's concurrent-close probe reached
    the operator's live ledger with `qe000000` before it was fixed. Under a hex guard
    those rows were the ones that could never be cleared — the button drawn, the tap
    refused, the row permanent."""
    from thalamus_console.distill import record_kill                # noqa: PLC0415

    watch = _watching(tmp_path, monkeypatch)
    record_kill("qe000000", "qe", "/tmp", "close", path=watch.kills)
    assert [r["session"] for r in watch.rows()] == ["qe000000"]

    cfg = Config(project_root=_repo(tmp_path / "alpha"))
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/distill-dismiss", {"session": "qe000000"})

    assert (status, body["ok"]) == (200, True)
    watch._scanned_at = 0.0
    assert watch.rows() == []


def test_a_dismissal_cannot_name_a_file_outside_the_log_directory(tmp_path, monkeypatch):
    """The only thing the id can do harm with: it is interpolated into
    `session-end-<id>.log` and read from the log directory. Path separators are what
    the guard is for — the hex shape never was."""
    _watching(tmp_path, monkeypatch)
    cfg = Config(project_root=_repo(tmp_path / "alpha"))

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/distill-dismiss", {"session": "../../../etc/passwd"})

    assert status == 400 and "path separators" in body["error"]


class _serving:
    """A live console on an ephemeral port, with tmux stubbed out.

    The refusals under test live in the request handler, not in a pure function,
    so they are exercised over real HTTP.
    """

    def __init__(self, cfg: Config, windows: str = "", screens: dict[int, str] | None = None,
                 alternate: set[int] | None = None):
        self.cfg = cfg
        self.fake = _FakeTmux(windows, screens, alternate)

    def __enter__(self):
        self._real_tmux = server.tmux
        server.tmux = self.fake
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.config = self.cfg
        self.thread = threading.Thread(target=self.httpd.serve_forever, args=(0.01,), daemon=True)
        self.thread.start()
        port = self.httpd.server_address[1]

        def post(path: str, payload: dict, headers: dict | None = None) -> tuple[int, dict]:
            conn = HTTPConnection("127.0.0.1", port, timeout=5)
            # A cross-site POST has to stay a *simple* request or it would be
            # preflighted out of existence, so the header set a test sends must be
            # substitutable down to `text/plain` — the shape the refusal exists to stop.
            conn.request("POST", path, json.dumps(payload),
                         headers or {"Content-Type": "application/json"})
            response = conn.getresponse()
            body = json.loads(response.read() or "{}")
            conn.close()
            return response.status, body

        def get(path: str) -> dict:
            conn = HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", path)
            response = conn.getresponse()
            body = json.loads(response.read() or "{}")
            conn.close()
            return body

        def get_status(path: str, headers: dict | None = None) -> tuple[int, dict]:
            conn = HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", path, headers=headers or {})
            response = conn.getresponse()
            body = json.loads(response.read() or "{}")
            conn.close()
            return response.status, body

        post.get = get
        post.get_status = get_status
        # An origin check compares against the port the request was addressed to, so
        # a test asserting the same-origin case has to know the ephemeral one.
        post.port = port
        # The recorded argv is the only place some behaviour is observable — a
        # counted key repeat has no response body that differs from a single press.
        post.fake = self.fake
        return post

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        server.tmux = self._real_tmux
        return False


@pytest.fixture(autouse=True)
def _no_leaked_state():
    """In-flight recycle/close sets are module state; a leak between tests would
    make a window report `restarting…` forever."""
    yield
    server.RECYCLING.clear()
    server.CLOSING.clear()


# ---- the room dialogue, as a thin client over the dispatch verb ----


def test_the_dialogue_refuses_a_room_name_that_could_reach_a_path(tmp_path):
    """The room name reaches `room_config_dir` as a path segment and the guard's
    roommate pattern as a regex, so the console validates it with `pin.valid_room`
    before it reaches either — the same check `/api/spawn` already makes."""
    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    with _serving(cfg) as post:
        for bad in ("../escape", "Room", "a b", ""):
            status, body = post("/api/dispatch", {"room": bad, "message": "hi"})
            assert status == 400, bad
            assert "room name" in body["error"] or "dispatch" in body["error"]


def test_the_dialogue_refuses_an_empty_message(tmp_path):
    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    with _serving(cfg) as post:
        status, body = post("/api/dispatch", {"room": "alpha", "message": "   "})
        assert status == 400 and "nothing to dispatch" in body["error"]


def test_a_room_refusal_is_409_and_carries_the_reason(tmp_path, monkeypatch):
    """
    Scenario: the verb refuses — here, a room with no live members.

    Verification: 409 rather than 400, and the refusal text survives to the client.
    The request was well-formed; the room said no, and the reason names what the
    operator has to fix. Flattening it to 400 would make a room that cannot be
    reached indistinguishable from a malformed request.
    """
    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    with _serving(cfg) as post:
        status, body = post("/api/dispatch", {"room": "alpha", "message": "hello"})
        assert status == 409
        assert "no live members" in body["error"]


def test_the_dispatch_endpoint_never_inherits_the_room_it_was_started_in(tmp_path,
                                                                        monkeypatch):
    """
    Scenario: the console server's own process is in a room — it was started from a
    member's shell, or a unit inherited the variable — and the operator dispatches
    from the phone to a *different* room.

    Verification: the refusal names the room's own state ("no live members"), never
    the caller's. `authenticate` refuses a caller that is in a different room than
    the one it addresses, and it reads that caller's room from `THALAMUS_ROOM` when
    nobody tells it otherwise. The console is the operator's broadcast path — the
    one caller that is definitionally roomless — so it has to say so.

    This is the sibling of the spawn endpoint's `..._never_inherits_one`, and the
    same argument: a long-lived server that leaves a room to the environment adopts
    whatever room it happened to be launched in and holds it for its whole life.
    Here the consequence is worse than a mis-parented window — *every* dispatch to
    every other room is refused, and the reason names a room the operator is not in
    and cannot see.
    """
    monkeypatch.setenv("THALAMUS_ROOM", "beta")
    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    with _serving(cfg) as post:
        status, body = post("/api/dispatch", {"room": "alpha", "message": "hello"})

    assert status == 409
    assert "cannot dispatch into room" not in body["error"], (
        "the console authenticated as a member of the room its own process was "
        "launched in — it is the operator's roomless broadcast path and must pass "
        "caller_room explicitly, the way /api/spawn passes room"
    )
    assert "no live members" in body["error"]


def test_the_dispatch_endpoint_declares_its_roomlessness_to_the_real_signature():
    """
    Scenario: the guard above, pinned at the seam instead of through a refusal.

    Verification: `console.dispatch.dispatch` really accepts `caller_room`, and the
    console really passes `""` for it.

    Bound against the *real* function via `inspect.signature`, not a spy. The test
    that should have caught this passes `fake_dispatch(room, message, **kwargs)`,
    and `**kwargs` accepts every argument including the ones the real function does
    not have — so it cannot see the console omit a parameter, nor see the parameter
    be absent from the callee. A fake grows whatever the caller hands it, which is
    the same reason a hand-written descriptor could not see a field go missing.

    `""` and `None` are different claims here: `None` means "read my environment",
    which is right for the CLI, where the invocation is the session.
    """
    import inspect

    from thalamus_console import dispatch as dispatch_mod

    parameters = inspect.signature(dispatch_mod.dispatch).parameters
    assert "caller_room" in parameters, (
        "dispatch() offers no way for a caller to state the room it is in, so every "
        "caller is at the mercy of THALAMUS_ROOM. authenticate() has the seam; it "
        "was never plumbed through the public entry point."
    )

    seen: dict = {}

    def spy(room, text, **kwargs):
        # Bind against the real signature so this stand-in cannot silently accept an
        # argument the real function would reject, nor hide one it requires.
        inspect.signature(dispatch_mod.dispatch).bind(room, text, **kwargs)
        seen.update(kwargs)
        raise dispatch_mod.DispatchRefused("stop here — the call is the assertion")

    cfg = Config(project_root=Path("/nonexistent"), scan_roots=[])
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(dispatch_mod, "dispatch", spy)
        with _serving(cfg) as post:
            post("/api/dispatch", {"room": "alpha", "message": "hello"})

    assert seen.get("caller_room") == "", (
        f"console passed caller_room={seen.get('caller_room')!r}; it must pass '' — "
        "None means 'read my environment', which for a long-lived server is whatever "
        "room it was started in"
    )


def test_the_dialogue_delegates_rather_than_reimplementing_the_preflight(tmp_path,
                                                                        monkeypatch):
    """
    Scenario: a dispatch that the verb accepts.

    Verification: the console calls `console.dispatch.dispatch` and renders what it
    returns — it does not decide anything about `waiting` itself. A second
    implementation here, however small, would be a second policy about when it is
    safe to type into somebody's session, and the two would drift.
    """
    from thalamus_console import dispatch as dispatch_mod

    seen = {}

    def fake_dispatch(room, message, **kwargs):
        seen["room"] = room
        seen["message"] = message
        seen["kwargs"] = kwargs
        target = dispatch_mod.Target(
            scope="qe", session_id="sid", name="alpha-qe", pane="%1",
            status="idle", updated_at=1,
        )
        return dispatch_mod.DispatchResult(
            room=room, sender=kwargs.get("sender", ""), handle="abcd1234",
            deliveries=(dispatch_mod.Delivery(target=target, performed=True),),
            undelivered=(),
        )

    monkeypatch.setattr(dispatch_mod, "dispatch", fake_dispatch)
    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    with _serving(cfg) as post:
        status, body = post("/api/dispatch", {
            "room": "alpha", "message": "stand up", "to": ["qe"], "partial": True,
        })

    assert status == 200 and body["ok"] is True
    assert body["handle"] == "abcd1234" and body["delivered"] == 1
    assert body["targets"][0]["name"] == "alpha-qe"
    assert seen["room"] == "alpha" and seen["message"] == "stand up"
    assert seen["kwargs"]["scopes"] == ["qe"] and seen["kwargs"]["partial"] is True


def test_send_keeps_no_waiting_preflight_because_the_operator_can_see_it(tmp_path):
    """
    Scenario: the composer types into the one window the operator is watching.

    Verification: it goes through with no status check. This is the line between the
    two send paths — `/api/dispatch` refuses a `waiting` target because the sender
    cannot see it, while answering a permission prompt through the composer is a
    primary use of the console. Gating this on `waiting` would break the case the
    console exists for, so the asymmetry is deliberate and tested.
    """
    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/send", {"index": 0, "text": "1"})
        assert status == 200 and body["ok"] is True
    sent = [args for args in post.fake.calls if "send-keys" in args]
    assert any("1" in args for args in sent)


def test_send_hands_tmux_the_text_as_data(tmp_path):
    """`/api/send` puts `--` before the text and escapes a trailing `;`, so text that
    starts with `-` is not parsed as flags and a final `;` is not a command separator."""
    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        post("/api/send", {"index": 0, "text": "-t 0;", "submit": False})
        sends = [c for c in post.fake.calls if c[0] == "send-keys"]
    assert list(sends[0][-3:]) == ["-l", "--", "-t 0\\;"]


def test_codex_composer_settles_before_enter(tmp_path, monkeypatch):
    """Codex coalesces inserted text; Enter must follow that settle boundary or it
    only commits the text and the operator has to submit twice."""
    codex = ("0\tmain\t1\tcodex\t60\t50\t0\t/home/op/code/thalamus\t"
             "env THALAMUS_SCOPE=main codex --profile thalamus-main")
    slept = []
    monkeypatch.setattr(server.time, "sleep", slept.append)
    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path], session="s")

    with _serving(cfg, windows=codex) as post:
        status, _ = post("/api/send", {"index": 0, "text": "hello"})
        sends = [c for c in post.fake.calls if c[0] == "send-keys"]

    assert status == 200
    assert slept == [server.CODEX_COMPOSER_SETTLE_S]
    assert sends[-1][-1] == "Enter"


# The prompt rows Claude Code 2.1.332 drew in an 18-column pane, captured 2026-11-30
# with `capture-pane -e`: the suggestion clipped to one row, then the input after Tab
# placed the whole of it, then the input emptied again with the suggestion back.
_BORDER = "\x1b[38;5;244m" + "─" * 18 + "\x1b[39m"
SUGGESTED = f"⏺ Done.\n\n\x1b[39m❯\u00a0\x1b[2mStart building …\x1b[0m\n{_BORDER}\n"
PLACED = (f"⏺ Done.\n\n\x1b[39m❯\u00a0Start building\n  step 1 of\n  plan.md\n"
          f"{_BORDER}\n")


class _Pane(_FakeTmux):
    """A Claude Code pane that answers Tab by placing the suggestion and Backspace by
    emptying the input, as the measured 2.1.332 did. `place`/`clear` are what the
    screen becomes, so a test can make either step not take."""

    def __init__(self, place: str = PLACED, clear: str = SUGGESTED):
        super().__init__(WINDOW_FIELDS, {0: SUGGESTED})
        self.place, self.clear = place, clear

    def __call__(self, *args: str):
        out = super().__call__(*args)
        if args and args[0] == "send-keys":
            if args[-1] == "Tab":
                self.screens[0] = self.place
            elif args[-1] == "BSpace":
                self.screens[0] = self.clear
        return out


def _take(tmp_path, monkeypatch, pane: _Pane):
    monkeypatch.setattr(server, "TAKE_SETTLE_S", 0.1)
    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path], session="s")
    serving = _serving(cfg)
    serving.fake = pane
    with serving as post:
        status, body = post("/api/suggestion", {"index": 0})
    return status, body, [c for c in pane.calls if c[0] == "send-keys"]


def test_prompt_input_joins_the_rows_a_placed_suggestion_wraps_onto():
    assert server.prompt_input(PLACED) == "Start building step 1 of plan.md"
    # An input showing only the dim suggestion holds nothing.
    assert server.prompt_input(SUGGESTED) == ""


def test_taking_a_suggestion_returns_it_whole_and_empties_the_input(tmp_path, monkeypatch):
    """The pane shows "Start building …"; Tab places "Start building step 1 of plan.md"
    across three rows. That whole text comes back for the composer, and the input is
    cleared with enough Backspaces for it, so a later send does not arrive doubled."""
    status, body, sends = _take(tmp_path, monkeypatch, _Pane())
    assert status == 200 and body == {"text": "Start building step 1 of plan.md"}
    text = "Start building step 1 of plan.md"
    assert sends == [("send-keys", "-t", "s:0", "Tab"),
                     ("send-keys", "-N", str(len(text) + server.TAKE_CLEAR_SPARE),
                      "-t", "s:0", "BSpace")]


def test_no_suggestion_showing_sends_no_keys(tmp_path, monkeypatch):
    pane = _Pane()
    pane.screens[0] = PLACED.replace("❯\u00a0Start", "❯\u00a0my own draft")
    status, _, sends = _take(tmp_path, monkeypatch, pane)
    assert status == 409 and sends == []


def test_a_tab_that_places_nothing_is_not_cleared_after(tmp_path, monkeypatch):
    status, _, sends = _take(tmp_path, monkeypatch, _Pane(place=SUGGESTED))
    assert status == 409 and sends == [("send-keys", "-t", "s:0", "Tab")]


def test_an_input_that_does_not_clear_fills_no_composer(tmp_path, monkeypatch):
    """If the session still holds the text, filling the composer as well would set up
    the same text twice; the take is refused instead."""
    status, body, _ = _take(tmp_path, monkeypatch, _Pane(clear=PLACED))
    assert status == 409 and "text" not in body


def test_a_suggestion_on_a_codex_window_is_refused(tmp_path, monkeypatch):
    pane = _Pane()
    pane.windows = ("0\tmain\t1\tcodex\t60\t50\t0\t/home/op/code/thalamus\t"
                    "env THALAMUS_SCOPE=main codex --profile thalamus-main")
    status, _, sends = _take(tmp_path, monkeypatch, pane)
    assert status == 400 and sends == []


# ---- a send to a Claude Code window leaves its input ----

# Screens as Claude Code 2.1.358 drew them, captured 2026-12-25 with `capture-pane -e`.
_MESSAGE = "please look over the failing check and tell me what changed since last week."
_WRAPPED = ("please look over the failing check and\n  tell me what changed since last week.")
_TOP = "\x1b[38;5;244m" + "─" * 40 + "\x1b[39m"
_FOOT = f"{_TOP}\n  \x1b[38;5;220m⏵⏵ auto mode on\x1b[39m\n"
_EMPTY = f"⏺ Done.\n\n{_TOP}\n❯\u00a0\x1b[7m \x1b[0m\n{_FOOT}"
_KEPT = f"⏺ Done.\n\n{_TOP}\n❯\u00a0{_WRAPPED}\n  \x1b[7m \x1b[0m\n{_FOOT}"
_KEPT_PASTE = f"⏺ Done.\n\n{_TOP}\n❯\u00a0[Pasted text #1 +1 line]\x1b[7m \x1b[0m\n{_FOOT}"
_KEPT_TALL = (f"{'─' * 3} ↑ 46 more {'─' * 26}\n  an earlier row\n  {_WRAPPED}\n{_FOOT}")
# The message is in the transcript, and a permission prompt has replaced the input.
_DIALOG = (f"❯ {_WRAPPED}\n\n● Touching a file\n{_TOP}\n Bash command\n\n"
           " Do you want to proceed?\n ❯ 1. Yes\n   2. No\n\n esc to cancel\n")


@pytest.mark.parametrize("screen, held", [
    (_EMPTY, ""),
    (_KEPT, "".join(_MESSAGE.split())),
    (_KEPT_PASTE, "[Pastedtext#1+1line]"),
    (_KEPT_TALL, "anearlierrow" + "".join(_MESSAGE.split())),
    # An agent's name is drawn in the rule above the input.
    (_KEPT.replace("─" * 40, "─" * 20 + " thalamus-qe ─", 1), "".join(_MESSAGE.split())),
    (_EMPTY.replace("\x1b[7m \x1b[0m", f"\x1b[2m{_MESSAGE}\x1b[0m"), ""),
    (_DIALOG, None),
    ("$ ls\n", None),
])
def test_input_box_reads_the_input_and_nothing_that_looks_like_it(screen, held):
    assert server.input_box(screen) == held


class _Input(_FakeTmux):
    """A Claude Code pane whose screen after each Enter is the next of `after`."""

    def __init__(self, typed: str, *after: str):
        super().__init__(WINDOW_FIELDS, {0: _EMPTY})
        self.typed, self.after = typed, list(after)

    def __call__(self, *args: str):
        out = super().__call__(*args)
        if args and args[0] == "send-keys":
            if args[-1] != "Enter":
                self.screens[0] = self.typed
            elif self.after:
                self.screens[0] = self.after.pop(0)
        return out


def _send(tmp_path, monkeypatch, pane: _Input):
    monkeypatch.setattr(server, "TAKE_SETTLE_S", 0.1)
    monkeypatch.setattr(server, "CLAUDE_COMPOSER_SETTLE_S", 0.01)
    serving = _serving(Config(project_root=tmp_path, scan_roots=[tmp_path], session="s"))
    serving.fake = pane
    with serving as post:
        status, body = post("/api/send", {"index": 0, "text": _MESSAGE})
    return status, body, sum(c[0] == "send-keys" and c[-1] == "Enter" for c in pane.calls)


@pytest.mark.parametrize("typed, after, enters", [
    pytest.param(_KEPT, [_EMPTY], 1, id="submitted by the first Enter"),
    pytest.param(_KEPT, [_KEPT, _EMPTY], 2, id="kept once"),
    pytest.param(_KEPT_PASTE, [_KEPT_PASTE, _EMPTY], 2, id="kept as a paste placeholder"),
    pytest.param(_KEPT_TALL, [_KEPT_TALL, _EMPTY], 2, id="kept in a tall input"),
    # The pane had not drawn the text when the settle ended: empty is not yet an answer.
    pytest.param(_EMPTY, [_KEPT, _EMPTY], 2, id="drawn late, then kept"),
    # A second Enter here would answer the permission prompt.
    pytest.param(_KEPT, [_DIALOG], 1, id="a permission prompt opens after the send"),
    # The same with no option highlighted: the last glyph is the transcript's copy.
    pytest.param(_KEPT, [f"❯ {_WRAPPED}\n\n{_TOP}\n Loading…\n"], 1,
                 id="the input is gone and the transcript shows the message"),
    pytest.param(_DIALOG, [_DIALOG], 1, id="typed at a permission prompt"),
])
def test_a_second_enter_goes_only_to_an_input_still_holding_the_text(
        tmp_path, monkeypatch, typed, after, enters):
    status, body, sent = _send(tmp_path, monkeypatch, _Input(typed, *after))
    assert (status, body) == (200, {"ok": True}) and sent == enters


def test_a_message_the_input_keeps_is_not_acknowledged(tmp_path, monkeypatch):
    status, body, sent = _send(tmp_path, monkeypatch, _Input(_KEPT, _KEPT, _KEPT))
    assert status == 409 and body["kept"] is True and "not submitted" in body["error"]
    assert sent == 2


def test_a_send_during_anothers_settle_waits_for_its_enter(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "CLAUDE_COMPOSER_SETTLE_S", 1.0)
    serving = _serving(Config(project_root=tmp_path, scan_roots=[tmp_path], session="s"),
                       WINDOW_FIELDS)
    with serving as post:
        def send(text):
            thread = threading.Thread(target=post, args=("/api/send", {"index": 0, "text": text}))
            thread.start()
            return thread

        first = send("first")
        deadline = time.monotonic() + 5
        while not any(c[-1] == "first" for c in serving.fake.calls):
            assert time.monotonic() < deadline, serving.fake.calls
            time.sleep(0.005)
        second = send("second")
        # A key is not a message: it goes in while the first is still settling.
        assert post("/api/key", {"index": 0, "key": "escape"})[0] == 200
        first.join(5)
        second.join(5)
        keys = [c[-1] for c in serving.fake.calls if c[0] == "send-keys"]
    assert keys == ["first", "Escape", "Enter", "second", "Enter"]


# ---- the read view's read-status field ----


def _read_window(pane="%7", pid="4242", cwd="/home/op/code/thalamus"):
    """One roster window line for `/api/read?index=3`, with a pane id to join on."""
    return f"3\tqe\t1\tclaude\t60\t50\t0\t{cwd}\tclaude\t{pane}\t{pid}"


def _read_fixture(tmp_path, monkeypatch, *, ledger=True, transcript=None,
                  pane="%7", cwd="/home/op/code/thalamus"):
    """Stage the ledger and transcript a `/api/read` call resolves through.

    `ledger=False` leaves the pane unknown to the ledger; `transcript=None` leaves
    the session identified with no JSONL yet. Those are the `unresolved` and
    `pending` branches, and they are staged by absence rather than by patching the
    resolver, so the test exercises the same code the phone does.
    """
    from thalamus_console import transcript as tr

    # Rebuilt, not reused: a transcript left behind by an earlier stage would make
    # the `pending` branch resolve, and the sweep below stages several in a row.
    projects = tmp_path / "projects"
    shutil.rmtree(projects, ignore_errors=True)
    projects.mkdir()
    monkeypatch.setattr(tr, "CLAUDE_PROJECTS", projects)

    pins = tmp_path / "pins.jsonl"
    rows = []
    if ledger:
        rows.append(json.dumps({
            "session_id": "sess-read", "scope": "qe", "tmux_pane": pane,
            "cwd": cwd, "project": "thalamus", "repo_root": cwd,
            "ts": "2026-08-15T10:00:00Z",
        }))
    pins.write_text("".join(r + "\n" for r in rows))
    monkeypatch.setattr(tr, "PINS", pins)

    if transcript is not None:
        proj = projects / tr.project_slug(cwd)
        proj.mkdir(parents=True, exist_ok=True)
        (proj / "sess-read.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in transcript))

    # Module globals cached across polls; a stale index from another test would
    # answer this one.
    monkeypatch.setattr(server, "_LEDGER", None)
    monkeypatch.setattr(server, "_FEEDS", None)


def test_the_read_status_field_names_exactly_the_values_the_client_draws():
    """The contracted vocabulary, written out, so a new value fails here.

    A server-side addition that widens the set has to change this line, which is
    the point: the client renders against these and nothing else, and a value it has
    never heard of is indistinguishable from a bug on its own side.
    """
    assert server.PERMISSION_MODE_READ == ("ok", "unresolved", "pending", "no-package",
                                           "shell")


def test_a_read_session_reports_its_mode_and_that_the_mode_was_read(tmp_path,
                                                                    monkeypatch):
    """The success branch: a mode off the record, and `ok` beside it."""
    _read_fixture(tmp_path, monkeypatch, transcript=[
        {"type": "permission-mode", "permissionMode": "acceptEdits"},
        {"type": "user", "message": {"content": "hello"}},
    ])
    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    with _serving(cfg, windows=_read_window()) as post:
        body = post.get("/api/read?index=3")

    assert body["available"] is True
    assert body["permission_mode"] == "acceptEdits"
    assert body["permission_mode_read"] == "ok"


def test_a_session_with_no_mode_record_is_read_successfully_as_empty(tmp_path,
                                                                     monkeypatch):
    """The distinction the field exists for.

    This session was read end to end and never wrote a `permission-mode` record,
    so the mode is `""` and the read is `ok`. The client renders that as "no mode
    to show" — never as `manual`, and never as an instrument failure. A client
    holding only `permission_mode` could not tell this response from the `pending`
    one below.
    """
    _read_fixture(tmp_path, monkeypatch,
                  transcript=[{"type": "user", "message": {"content": "hello"}}])
    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    with _serving(cfg, windows=_read_window()) as post:
        body = post.get("/api/read?index=3")

    assert body["available"] is True
    assert body["permission_mode"] == ""
    assert body["permission_mode_read"] == "ok"


def test_an_unreadable_session_carries_the_failure_and_claims_no_mode(tmp_path,
                                                                      monkeypatch):
    """A freshly spawned window: identified, no transcript, nothing read.

    `permission_mode` is absent rather than `""` — an empty one would be a claim
    about the session's records, and none were read. The read-status field carries
    the whole story.
    """
    _read_fixture(tmp_path, monkeypatch, transcript=None)
    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    with _serving(cfg, windows=_read_window()) as post:
        body = post.get("/api/read?index=3")

    assert body["available"] is False
    assert body["permission_mode_read"] == "pending"
    assert "permission_mode" not in body


def test_every_read_branch_stamps_a_contracted_read_status(tmp_path, monkeypatch):
    """
    Scenario: all four responses `/api/read` can serve, driven over real HTTP.

    Verifications:
    - each carries `permission_mode_read`
    - the four values observed are exactly the contracted set, named here in full
    - the client never has to combine `available` and `reason` to learn the status

    The branches are staged by taking things away — the ledger row, the JSONL, the
    transcript module — so this fails if any one of them ever answers with a value
    outside the vocabulary, including a `None` from a resolver that grew a fourth
    failure without naming it.
    """
    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    seen = {}

    _read_fixture(tmp_path, monkeypatch, transcript=[
        {"type": "permission-mode", "permissionMode": "auto"}])
    with _serving(cfg, windows=_read_window()) as post:
        seen["ok"] = post.get("/api/read?index=3")

    _read_fixture(tmp_path, monkeypatch, transcript=None)
    with _serving(cfg, windows=_read_window()) as post:
        seen["pending"] = post.get("/api/read?index=3")

    # No ledger row for this pane, and pane_pid 0 leaves the legacy fallback no
    # start time to match on either: genuinely unidentifiable.
    _read_fixture(tmp_path, monkeypatch, ledger=False)
    with _serving(cfg, windows=_read_window(pid="0")) as post:
        seen["unresolved"] = post.get("/api/read?index=3")

    monkeypatch.setattr(server, "transcript_module", lambda: None)
    with _serving(cfg, windows=_read_window()) as post:
        seen["no-package"] = post.get("/api/read?index=3")

    for expected, body in seen.items():
        assert body["permission_mode_read"] == expected, expected
    assert {v["permission_mode_read"] for v in seen.values()} == {
        "ok", "unresolved", "pending", "no-package"}


# ---- a write is refused unless the browser says it came from here ----
# The console authenticates nothing and says so. What that posture never covered is
# the operator's own browser being driven from another page: a `text/plain` POST is a
# CORS simple request, so it is delivered without a preflight and the write lands on
# the tmux session even though the reply is unreadable to the page that sent it.
# Binding loopback does not help — the request comes from inside the boundary.


@pytest.mark.parametrize("origin,host,expected", [
    # Direct, and through an SSH tunnel: both sides carry the port.
    ("http://127.0.0.1:8378", "127.0.0.1:8378", True),
    ("http://localhost:8378", "localhost:8378", True),
    # `tailscale serve --set-path` and Caddy's `reverse_proxy` both forward the
    # browser's Host. TLS on 443 means neither side states a port.
    ("https://some-box.some-tailnet.ts.net", "some-box.some-tailnet.ts.net", True),
    ("https://some-box.some-tailnet.ts.net:8443", "some-box.some-tailnet.ts.net:8443", True),
    # Case is not part of a host's identity.
    ("https://Some-Box.Some-Tailnet.TS.net", "some-box.some-tailnet.ts.net", True),
    # A different site, and the same site on a different port: both are other origins.
    ("https://evil.example", "127.0.0.1:8378", False),
    ("http://127.0.0.1:9999", "127.0.0.1:8378", False),
    # A sandboxed frame or a file:// page sends this literally, and it is not a host.
    ("null", "127.0.0.1:8378", False),
    ("", "127.0.0.1:8378", False),
    # Scheme differs, authority matches. `Host` carries no scheme, so this is the one
    # case the comparison cannot refuse — recorded rather than asserted away.
    ("https://127.0.0.1:8378", "127.0.0.1:8378", True),
])
def test_an_origin_is_the_same_one_only_when_host_and_port_agree(origin, host, expected):
    assert server.same_origin(origin, host) is expected


def test_a_write_from_another_page_is_refused_before_the_body_is_read(tmp_path):
    """The whole point: the tmux call must not happen.

    `/api/send` types into a pane, so a refusal that still reached tmux would be no
    refusal at all — the recorded argv is what makes the difference observable.
    """
    cfg = Config(session="t", project_root=_repo(tmp_path))
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/send", {"index": 0, "text": "rm -rf /"},
                            {"Content-Type": "text/plain",
                             "Origin": "https://evil.example"})
        assert status == 403
        assert "cross-origin" in body["error"]
        assert not [c for c in post.fake.calls if "send-keys" in c]


def test_a_write_from_the_consoles_own_page_goes_through(tmp_path):
    cfg = Config(session="t", project_root=_repo(tmp_path))
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, _ = post("/api/send", {"index": 0, "text": "hello"},
                         {"Content-Type": "application/json",
                          "Origin": f"http://127.0.0.1:{post.port}"})
    assert status == 200


def test_a_client_that_sends_no_origin_at_all_is_not_locked_out(tmp_path):
    """curl, a script, a health check.

    Refusing these would invent an authentication the module docstring promises is
    absent, and it would buy nothing: a browser sends `Origin` on every cross-site
    POST, so the attack this refuses cannot reach the routes by omitting it.
    """
    cfg = Config(session="t", project_root=_repo(tmp_path))
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, _ = post("/api/send", {"index": 0, "text": "hello"},
                         {"Content-Type": "application/json"})
    assert status == 200


def test_a_referer_stands_in_when_the_origin_header_is_absent(tmp_path):
    cfg = Config(session="t", project_root=_repo(tmp_path))
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, _ = post("/api/send", {"index": 0, "text": "x"},
                         {"Content-Type": "text/plain",
                          "Referer": "https://evil.example/page"})
    assert status == 403


def test_a_proxy_that_rewrites_host_is_what_allowed_origins_is_for(tmp_path):
    """nginx does this unless told `proxy_set_header Host $host`.

    The page is same-origin with the console and the headers can no longer show it,
    so the operator names the origin instead. Naming one does not widen anything
    else: a third origin is still refused.
    """
    cfg = Config(session="t", project_root=_repo(tmp_path),
                 allowed_origins=["https://console.example.com"])
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        allowed, _ = post("/api/send", {"index": 0, "text": "x"},
                          {"Content-Type": "text/plain",
                           "Origin": "https://console.example.com"})
        other, _ = post("/api/send", {"index": 0, "text": "x"},
                        {"Content-Type": "text/plain",
                         "Origin": "https://evil.example"})
    assert (allowed, other) == (200, 403)


# ---- a request addressed to a name that is not the console's own is refused ----
# DNS rebinding (#133): a page whose hostname has been re-pointed at the console is
# same-origin with it, so `Origin` matches `Host` and the browser lets it read the
# reply. `Host` is the header that still names the attacker's site.

TAILNET = "some-box.some-tailnet.ts.net"
PROXY = "console.example.com"
_REAL_TAILSCALE_DNS_NAME = server.tailscale_dns_name


@pytest.fixture(autouse=True)
def _no_real_tailscale(monkeypatch):
    """No test here asks this machine's tailscale; one that needs a name supplies it."""
    monkeypatch.setattr(server, "tailscale_dns_name", lambda: None)


@pytest.mark.parametrize("host,expected", [
    # The Tailscale name and a listed proxy domain, with and without a port, in any
    # case, with a trailing root dot.
    (TAILNET, True),
    (f"{TAILNET}:443", True),
    ("Some-Box.Some-Tailnet.TS.net", True),
    (f"{TAILNET}.", True),
    (PROXY, True),
    (f"{PROXY}:8443", True),
    # A rebound page: any other name.
    ("evil.example", False),
    ("evil.example:8378", False),
    # A known name as a suffix or prefix is another name.
    (f"{TAILNET}.evil.example", False),
    (f"evil{TAILNET}", False),
    (f"{PROXY}.evil.example", False),
    # No DNS answer can put another site at an IP literal or a loopback name, so these
    # are always answered: an SSH tunnel, an app session handed the bound socket, a
    # proxy that rewrites Host to the upstream.
    ("127.0.0.1:8378", True),
    ("[::1]:8378", True),
    ("192.0.2.10", True),
    ("localhost:8378", True),
    ("app.localhost:8378", True),
    # Nothing to vouch for.
    ("", False),
    ("[::1", False),
    ("127.0.0.1:99999", False),
    # Not `uri-host [ ":" port ]`, so naming no host: a URL parse would read each as
    # the listed name, and a proxy reading it otherwise would route elsewhere (#532).
    (f"evil.example@{PROXY}", False),
    (f"{PROXY}/x", False),
    (f"{PROXY}?x", False),
    (f"{PROXY}#x", False),
    (f"{PROXY} evil.example", False),
    (f"evil.example@{TAILNET}", False),
    ("evil.example@127.0.0.1", False),
    # The field's own optional whitespace is not part of the value.
    (f"  {PROXY}\t", True),
])
def test_a_host_is_answered_only_when_it_is_the_consoles_own(host, expected):
    assert server.host_allowed(host, [PROXY], TAILNET) is expected


def test_by_default_only_unrebindable_names_and_the_tailnet_name_are_answered():
    """No flag: a direct connection and `tailscale serve` work, a rebound page does not."""
    assert server.host_allowed("127.0.0.1:8378", []) is True
    assert server.host_allowed(TAILNET, [], TAILNET) is True
    assert server.host_allowed("evil.example", [], TAILNET) is False
    # Without Tailscale there is no name to answer to but the unrebindable ones.
    assert server.host_allowed(TAILNET, [], None) is False


def test_a_star_answers_every_host():
    assert server.host_allowed("evil.example", ["*"]) is True
    assert server.host_allowed("", ["*"]) is True


@pytest.mark.parametrize("entry", [
    PROXY, f"{PROXY}:443", f"https://{PROXY}/console/", f"  {PROXY.upper()}  ",
])
def test_an_allow_host_entry_names_its_host_however_it_was_pasted(entry):
    assert server.host_allowed(PROXY, [entry]) is True


def _fake_tailscale(tmp_path, monkeypatch, status: str) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    exe = bin_dir / "tailscale"
    exe.write_text(f"#!/bin/sh\ncat <<'EOF'\n{status}\nEOF\n")
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")


def test_the_tailnet_name_is_read_from_the_local_tailscale(tmp_path, monkeypatch):
    """`tailscale status --json` reports the name with a trailing root dot."""
    _fake_tailscale(tmp_path, monkeypatch,
                    json.dumps({"Self": {"DNSName": "Some-Box.Some-Tailnet.TS.net."}}))
    assert _REAL_TAILSCALE_DNS_NAME() == TAILNET


@pytest.mark.parametrize("status", [
    "not json", json.dumps({"Self": {"DNSName": ""}}), json.dumps({}), json.dumps([]),
])
def test_a_tailscale_that_reports_no_name_gives_none(tmp_path, monkeypatch, status):
    _fake_tailscale(tmp_path, monkeypatch, status)
    assert _REAL_TAILSCALE_DNS_NAME() is None


def test_without_a_tailscale_cli_there_is_no_tailnet_name(monkeypatch):
    monkeypatch.setattr(server.shutil, "which", lambda name: None)
    assert _REAL_TAILSCALE_DNS_NAME() is None


def test_a_tailnet_name_that_arrives_late_is_picked_up_without_a_restart(monkeypatch):
    """The console can start before tailscaled. An unknown name asks again, but no more
    than once per interval, which bounds what a page sending junk names can cost."""
    answers = iter([None, TAILNET])
    calls = []

    def lookup():
        calls.append(1)
        return next(answers)

    monkeypatch.setattr(server, "tailscale_dns_name", lookup)
    clock = iter([0.0, 10.0, 40.0, 41.0])
    name = server.TailnetName(clock=lambda: next(clock))
    assert name.get() is None                   # first use looks up: no name yet
    assert name.get(refresh=True) is None       # 10s later: too soon to ask again
    assert name.get(refresh=True) == TAILNET    # 40s: asks again, and it has arrived
    assert name.get(refresh=True) == TAILNET    # cached, not asked
    assert len(calls) == 2


def test_a_rebound_read_is_refused_before_any_route_runs(tmp_path, monkeypatch):
    """The read is the harm #133 names: pane text is what a rebound page would take.
    No flag is given — the default is what refuses it."""
    monkeypatch.setattr(server, "tailscale_dns_name", lambda: TAILNET)
    cfg = Config(session="t", project_root=_repo(tmp_path))
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post.get_status("/api/panes", {"Host": "evil.example",
                                                       "Origin": "http://evil.example"})
        assert status == 403
        assert body["host"] == "evil.example"
        assert "--allow-host" in body["error"]
        assert not [c for c in post.fake.calls if "capture-pane" in c]
        # The control: the same read addressed to the Tailscale name is answered.
        allowed, _ = post.get_status("/api/panes", {"Host": TAILNET})
    assert allowed == 200


def test_a_rebound_write_is_refused_although_origin_matches_host(tmp_path):
    """The #132 gate passes this request — `Origin` and `Host` agree — so the host
    gate is what refuses it, and the tmux call must not happen."""
    cfg = Config(session="t", project_root=_repo(tmp_path), allowed_hosts=[PROXY])
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, _ = post("/api/send", {"index": 0, "text": "rm -rf /"},
                         {"Content-Type": "text/plain", "Host": "evil.example",
                          "Origin": "http://evil.example"})
        assert status == 403
        assert not [c for c in post.fake.calls if "send-keys" in c]
        listed, _ = post("/api/send", {"index": 0, "text": "hello"},
                         {"Content-Type": "text/plain", "Host": PROXY,
                          "Origin": f"https://{PROXY}"})
    assert listed == 200


def _get_with_host_lines(port: int, path: str, hosts: list[str]) -> int:
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    conn.putrequest("GET", path, skip_host=True)
    for host in hosts:
        conn.putheader("Host", host)
    conn.endheaders()
    status = conn.getresponse().status
    conn.close()
    return status


def test_a_second_host_line_is_refused_whichever_comes_first(tmp_path):
    """Two `Host` lines name no single host (RFC 9112 §3.2). Reading only the first let
    a proxy routing on the second reach the listed host's answer (#532)."""
    cfg = Config(session="t", project_root=_repo(tmp_path), allowed_hosts=[PROXY])
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        statuses = [_get_with_host_lines(post.port, "/api/panes", hosts) for hosts in (
            [PROXY, "evil.example"], ["evil.example", PROXY], [PROXY, PROXY])]
        assert not [c for c in post.fake.calls if "capture-pane" in c]
        # The control: one line naming the listed host is answered.
        single = _get_with_host_lines(post.port, "/api/panes", [PROXY])
    assert statuses == [403, 403, 403]
    assert single == 200


def _exchange(port: int, head: str, body: bytes = b"") -> tuple[int, str | None, bool]:
    """Send one request on a fresh socket, then a second one behind it.

    Returns the first reply's status, its `Connection` header, and whether the
    connection was still answering afterwards.
    """
    from http.client import HTTPResponse

    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(head.encode() + b"\r\n" + body)
        first = HTTPResponse(sock)
        first.begin()
        first.read()
        try:
            sock.sendall(b"GET /api/panes HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
            alive = bool(sock.recv(1))
        except OSError:
            alive = False
    return first.status, first.getheader("Connection"), alive


_FOREIGN_POST = ("POST /api/send HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                 "Origin: http://elsewhere.example\r\nContent-Type: text/plain\r\n")


@pytest.mark.parametrize("head, body", [
    pytest.param(_FOREIGN_POST + "Content-Length: 25\r\n", b'{"index": 0, "text": "x"}',
                 id="refused-before-the-body-is-read"),
    pytest.param("GET /api/panes HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 4\r\n",
                 b"abcd", id="a-get-carrying-a-body"),
    pytest.param(_FOREIGN_POST + "Transfer-Encoding: chunked\r\n", b"4\r\nabcd\r\n0\r\n\r\n",
                 id="a-chunked-body-is-never-parsed"),
])
def test_a_reply_that_left_body_bytes_unread_closes_the_connection(tmp_path, head, body):
    cfg = Config(session="t", project_root=_repo(tmp_path))
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        _, connection, alive = _exchange(post.port, head, body)
        assert not [c for c in post.fake.calls if "send-keys" in c]
    assert connection == "close"
    assert not alive


def test_a_request_whose_body_was_read_keeps_its_connection(tmp_path):
    """The control: the same connection answers again once the body was consumed."""
    cfg = Config(session="t", project_root=_repo(tmp_path))
    body = b'{"index": 0, "text": "x"}'
    head = ("POST /api/send HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: text/plain\r\n"
            f"Content-Length: {len(body)}\r\n")
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, connection, alive = _exchange(post.port, head, body)
    assert status == 200
    assert connection is None
    assert alive


@pytest.mark.parametrize("method", ["POST", "GET"])
def test_content_length_lines_that_disagree_are_refused_and_close(tmp_path, method):
    """No single body length is named, so the request is a framing error (RFC 9112 §6.3)."""
    cfg = Config(session="t", project_root=_repo(tmp_path))
    path = "/api/send" if method == "POST" else "/api/panes"
    head = (f"{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: text/plain\r\n"
            "Content-Length: 0\r\nContent-Length: 4\r\n")
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, connection, alive = _exchange(post.port, head, b"abcd")
        assert not [c for c in post.fake.calls if "send-keys" in c or "capture-pane" in c]
    assert status == 400
    assert connection == "close"
    assert not alive


def test_repeated_content_length_lines_that_agree_are_one_length(tmp_path):
    """The control: the same length twice names one body, which is read and answered."""
    cfg = Config(session="t", project_root=_repo(tmp_path))
    body = b'{"index": 0, "text": "x"}'
    head = ("POST /api/send HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: text/plain\r\n"
            f"Content-Length: {len(body)}\r\nContent-Length: {len(body)}\r\n")
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, connection, alive = _exchange(post.port, head, body)
    assert status == 200
    assert connection is None
    assert alive


def test_a_negative_length_is_refused_without_waiting_for_the_client_to_close(tmp_path):
    cfg = Config(session="t", project_root=_repo(tmp_path))
    head = ("POST /api/send HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: text/plain\r\n"
            "Content-Length: -1\r\n")
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, connection, alive = _exchange(post.port, head)
    assert status == 400
    assert connection == "close"
    assert not alive


def test_a_star_answers_a_request_with_two_host_lines(tmp_path):
    cfg = Config(session="t", project_root=_repo(tmp_path), allowed_hosts=["*"])
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        assert _get_with_host_lines(post.port, "/api/panes", [PROXY, "evil.example"]) == 200


def test_a_local_client_on_the_bound_socket_is_never_locked_out(tmp_path):
    """curl, an app session's tools: addressed to 127.0.0.1, which no rebind reaches."""
    cfg = Config(session="t", project_root=_repo(tmp_path))
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        read, _ = post.get_status("/api/panes")
        write, _ = post("/api/send", {"index": 0, "text": "x"},
                        {"Content-Type": "application/json"})
    assert (read, write) == (200, 200)


# ---- the bridge runs under a bare python3, which is a claim with an entry point ----


def test_the_module_serves_when_run_as_a_module(tmp_path):
    """docs/console.md tells a reader with nothing installed to run this.

    The failure this guards against is silent and reads as success: with no
    `__main__` block the module imports, defines `serve`, and exits 0 without
    listening, so the reader sees a command that returned cleanly and a port with
    nothing on it. Asserting on the exit code alone would not catch it — the
    assertion has to be that something answered.
    """
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]

    proc = subprocess.Popen(
        [sys.executable, "-m", "thalamus_console.server", "--port", str(port)],
        cwd=tmp_path, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        deadline = time.time() + 20
        status = None
        while time.time() < deadline:
            if proc.poll() is not None:
                raise AssertionError(
                    f"exited {proc.returncode} instead of serving: {proc.communicate()[0]}"
                )
            try:
                conn = HTTPConnection("127.0.0.1", port, timeout=2)
                conn.request("GET", "/")
                status = conn.getresponse().status
                conn.close()
                break
            except OSError:
                time.sleep(0.2)
        assert status == 200, "nothing answered on the port the module was told to serve"
    finally:
        proc.terminate()
        proc.wait(timeout=10)


# ---- Closing a window without slandering the session that was in it ----


def _tmux_stub(calls, present, pane_dead="0"):
    """A tmux that reproduces the two behaviours this close path has to survive.

    `display -p -t <session>:<idx>` for an index that no longer exists resolves to
    the session's *active* window and exits 0 — measured on tmux 3.4, and it is why
    an index-keyed existence check can never fire. `list-windows` enumerates instead
    of resolving a target, so it is the surface that can say a window is gone.

    `pane_dead` is the second one, and it is a parameter because the close path asks
    two questions and only one of them is `list-windows`. Under `remain-on-exit on`
    the window stays enumerated after its pane exits and `_window_gone` never fires —
    a stub that answered `0` here could only ever drive the branch where the agent is
    still running, which left the fix for #151 unreachable from this file (#223).
    """
    def tmux(*args):
        calls.append(args)
        out = ""
        if args[0] == "display":
            out = "@7" if args[-1] == "#{window_id}" else pane_dead
        elif args[0] == "list-windows":
            out = "\n".join(present) + ("\n" if present else "")
        return subprocess.CompletedProcess(args, 0, out, "")
    return tmux


def _close_fixtures(monkeypatch, calls, present, pane_dead="0", grace=3):
    """Wire `tmux`, the pin lookup and the forced-kill recorder; hand back the record.

    `grace` is shortened from the real budget so that a close which *fails* to read its
    exit signal fails this file in seconds rather than blocking it for four minutes. A
    path that reads the signal returns on the first poll and never reaches it.
    """
    monkeypatch.setattr(server, "RECYCLE_GRACE_S", grace)
    monkeypatch.setattr(server, "tmux", _tmux_stub(calls, present, pane_dead))
    monkeypatch.setattr(server, "_pinned_session",
                        lambda cfg, idx: {"session": "abcd1234", "scope": "main",
                                          "cwd": "/home/op", "project": "thalamus",
                                          "repo_root": "/home/op"})
    recorded: list[tuple] = []
    monkeypatch.setattr(server, "_record_forced_kill",
                        lambda who, op: recorded.append((who, op)))
    return recorded


def test_a_window_tmux_removed_is_not_recorded_as_a_kill_that_skipped_sessionend(
        monkeypatch):
    """The record has to be an observation, not the elapsing of a timer.

    `/exit` fires SessionEnd, the agent distills, and with `remain-on-exit` off tmux
    removes the window — so `list-windows` stops enumerating it. This is the half of
    "graceful" that `_window_gone` can see; the corpse half is the case below.
    """
    present: list[str] = []          # the window is already gone when polling starts
    calls: list[tuple] = []
    recorded = _close_fixtures(monkeypatch, calls, present)

    server.close_window(Config(session="thalamus"), 3)

    assert recorded == [], "a window that left on its own was reported as force-killed"
    assert not any(c[0] == "kill-window" for c in calls)


def test_a_dead_pane_the_window_list_still_enumerates_ends_the_close(monkeypatch):
    """The branch #151 was filed for, and the one `_window_gone` cannot reach.

    With `remain-on-exit on` — which `docs/console.md` instructs setting globally and
    never instructs unsetting, and which `recycle_window` sets per window — the pane
    exits and the window stays behind as a corpse. It is still in `list-windows`, so a
    loop asking only that question burns the whole grace budget on a session that ran
    `/exit`, fired SessionEnd and distilled normally, then writes a row whose entire
    meaning is that none of that happened.
    """
    calls: list[tuple] = []
    recorded = _close_fixtures(monkeypatch, calls, ["@7"], pane_dead="1")

    server.close_window(Config(session="thalamus"), 3)

    assert recorded == [], "a session that distilled was reported as force-killed"
    assert not any(c[0] == "kill-window" for c in calls)


def test_a_dead_pane_is_left_where_the_operator_can_read_it(monkeypatch):
    """The corpse is not cleaned up on the way out.

    Whoever turned `remain-on-exit` on did it to read dead panes, so a close that
    removed the pane the setting exists to preserve would defeat the setting it is
    running under.
    """
    calls: list[tuple] = []
    _close_fixtures(monkeypatch, calls, ["@7"], pane_dead="1")

    server.close_window(Config(session="thalamus"), 3)

    assert not any(c[0] in ("kill-window", "respawn-window") for c in calls)


def test_a_recycle_reads_the_dead_pane_rather_than_forcing_the_respawn(monkeypatch):
    """`recycle_window` polls the same two questions and has the same corpse branch.

    It sets `remain-on-exit on` itself, so it is the path most likely to meet one — and
    the distinction it draws on the answer is `respawn-window` against
    `respawn-window -k`, plus whether a forced-kill row is written at all.
    """
    calls: list[tuple] = []
    recorded = _close_fixtures(monkeypatch, calls, ["@7"], pane_dead="1")

    server.recycle_window(Config(session="thalamus"), 3)

    assert recorded == [], "a session that distilled was reported as force-killed"
    assert ("respawn-window", "-t", "@7") in calls, "the respawn is unforced"
    assert ("respawn-window", "-k", "-t", "@7") not in calls


def test_a_recycle_that_outlives_the_grace_budget_forces_and_records(monkeypatch):
    """The control for the test above, through the same fixture.

    Both cases end in a `respawn-window` on the same target; only the `-k` and the
    record tell them apart, so the forced case has to be driven too or "no `-k` was
    passed" is a claim about a path that was never taken.
    """
    calls: list[tuple] = []
    recorded = _close_fixtures(monkeypatch, calls, ["@7"], pane_dead="0", grace=0)

    server.recycle_window(Config(session="thalamus"), 3)

    assert [op for _, op in recorded] == ["recycle"]
    assert ("respawn-window", "-k", "-t", "@7") in calls


def test_a_window_that_outlives_the_grace_budget_is_killed_by_id_not_by_index(
        monkeypatch):
    """An index is not an identity, and this kill lands four minutes later.

    By then the index may name a window opened after the close began, so the force
    path aims at the `@N` captured while the index still meant this session — the
    same id the poll above asks about.
    """
    calls: list[tuple] = []
    monkeypatch.setattr(server, "tmux", _tmux_stub(calls, ["@7"]))
    monkeypatch.setattr(server, "_pinned_session", lambda cfg, idx: {})
    monkeypatch.setattr(server, "RECYCLE_GRACE_S", 0)
    recorded: list[tuple] = []
    monkeypatch.setattr(server, "_record_forced_kill",
                        lambda who, op: recorded.append((who, op)))

    server.close_window(Config(session="thalamus"), 3)

    assert [op for _, op in recorded] == ["close"]
    assert ("kill-window", "-t", "@7") in calls


# ---- stars are set from the picker and kept by the server ----


def test_a_star_toggled_from_the_phone_persists_and_replaces_the_seed(tmp_path):
    """
    Scenario: the picker seeded by `--dir alpha` has beta starred from the phone,
    then alpha unstarred

    Verifications:
    - the POST's own response carries the re-ordered picker, since the sheet renders
      from it rather than re-fetching
    - a fresh read of the picker — what a restart or the desktop would do — agrees
    - the store is the whole list once it exists: an unstarred `--dir` stays unstarred
    """
    code = tmp_path / "code"
    _repo(code / "alpha")
    _repo(code / "beta")
    cfg = Config(project_root=code / "alpha", scan_roots=[code],
                 favorites_store=tmp_path / "state" / "favorites.json")

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/favorite", {"path": str(code / "beta"), "favorite": True})
        assert status == 200 and body["ok"] is True
        assert [(d["label"], d["favorite"]) for d in body["dirs"]] == \
            [("alpha", True), ("beta", True)]

        status, body = post("/api/favorite", {"path": str(code / "alpha"), "favorite": False})
        assert status == 200
        assert [(d["label"], d["favorite"]) for d in body["dirs"]] == \
            [("beta", True), ("alpha", False)]
        assert post.get("/api/spawn-options")["dirs"] == body["dirs"]

    # A second Config over the same store — the console after a restart, with the
    # same `--dir alpha` seed — reads the file, not the seed.
    again = Config(project_root=code / "alpha", scan_roots=[code],
                   favorites_store=tmp_path / "state" / "favorites.json")
    assert server.effective_favorites(again) == [str(code / "beta")]


def test_a_directory_the_picker_never_offered_cannot_be_starred(tmp_path):
    """The star shares the spawn whitelist: a path the picker did not offer is refused,
    and the store is not created for it."""
    code = tmp_path / "code"
    _repo(code / "alpha")
    (tmp_path / "elsewhere").mkdir()
    cfg = Config(project_root=code / "alpha", scan_roots=[code],
                 favorites_store=tmp_path / "state" / "favorites.json")

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/favorite",
                            {"path": str(tmp_path / "elsewhere"), "favorite": True})
        assert status == 400 and "allowed" in body["error"]
        status, _ = post("/api/favorite", {"path": str(code / "alpha"), "favorite": "yes"})
        assert status == 400

    assert not (tmp_path / "state" / "favorites.json").exists()


def test_a_config_that_names_no_store_does_not_inherit_the_machine_global_one(
        tmp_path, monkeypatch):
    """The regression control for #197. `FAVORITES_STORE` is pointed at a populated
    file — standing in for the operator's real one — and a Config that did not ask
    for a store still reads its own seed. Before the fix the same Config read that
    file, which is what made the picker test assert against whatever the box had
    starred."""
    elsewhere = tmp_path / "elsewhere"
    _repo(elsewhere)
    machine_global = tmp_path / "home" / ".thalamus" / "console" / "favorites.json"
    machine_global.parent.mkdir(parents=True)
    machine_global.write_text(json.dumps({"version": 1, "paths": [str(elsewhere)]}))
    monkeypatch.setattr(server, "FAVORITES_STORE", machine_global)

    code = tmp_path / "code"
    _repo(code / "alpha")
    cfg = Config(project_root=code / "alpha", scan_roots=[code])

    assert cfg.favorites_store is None
    assert server.effective_favorites(cfg) == [str(code / "alpha")]
    assert [d["label"] for d in server.spawn_dirs(cfg)[0]] == ["alpha"]


def test_two_configs_with_their_own_stores_do_not_share_a_starred_list(tmp_path):
    """The store is the whole list rather than a merge, so a shared one does not add
    an entry — it replaces the other's list. Each Config naming its own is what keeps
    the toggle local to the console that made it."""
    code = tmp_path / "code"
    _repo(code / "alpha")
    _repo(code / "beta")
    one = Config(project_root=code / "alpha", scan_roots=[code],
                 favorites_store=tmp_path / "one.json")
    two = Config(project_root=code / "alpha", scan_roots=[code],
                 favorites_store=tmp_path / "two.json")

    server.set_favorite(one, str(code / "beta"), True)

    assert server.effective_favorites(one) == [str(code / "alpha"), str(code / "beta")]
    assert server.effective_favorites(two) == [str(code / "alpha")]


def test_starring_without_a_store_is_refused_rather_than_written_somewhere(tmp_path):
    """A star needs a path on this machine, and a Config that named none is not
    given one behind its back."""
    code = tmp_path / "code"
    _repo(code / "alpha")
    cfg = Config(project_root=code / "alpha", scan_roots=[code])

    with pytest.raises(server.NoFavoritesStore):
        server.set_favorite(cfg, str(code / "alpha"), True)

    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/favorite",
                            {"path": str(code / "alpha"), "favorite": True})
        assert status == 409 and "favorites store" in body["error"]


def test_the_console_command_names_the_machine_global_store(tmp_path):
    """`thalamus console` is what knows it serves this box, so it is what names the
    store. The Config it builds carries FAVORITES_STORE; the dataclass does not."""
    source = (Path(server.__file__).parent / "commands.py").read_text()
    call = source[source.index("cfg = Config("):]
    call = call[:call.index(")\n")]
    assert "favorites_store=FAVORITES_STORE" in call


def test_a_missing_or_broken_store_falls_back_to_the_seed(tmp_path):
    code = tmp_path / "code"
    _repo(code / "alpha")
    store = tmp_path / "state" / "favorites.json"
    cfg = Config(project_root=code / "alpha", scan_roots=[code], favorites_store=store)
    assert server.effective_favorites(cfg) == [str(code / "alpha")]

    store.parent.mkdir(parents=True)
    store.write_text("{not json")
    assert server.effective_favorites(cfg) == [str(code / "alpha")]


# ---- a POST is answered, whatever the body ----


def test_a_post_body_that_is_not_an_object_is_refused_not_dropped(tmp_path):
    """Every route reads fields off the body, so a body that parses to a list, a
    string, a number or null used to crash the first `.get` and close the
    connection with no status at all (issue #175). Refused once, before any route."""
    cfg = Config(project_root=_repo(tmp_path / "alpha"))
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        for body in ([], "hello", 3, None):
            status, answer = post("/api/key", body)
            assert status == 400, body
            assert "object" in answer["error"]


def test_a_route_that_raises_answers_500_with_the_exception_named(tmp_path, monkeypatch):
    """The wrapper `do_GET` has always had, on `do_POST`: a wrong-typed field that
    escapes a route reaches the client as a status and a reason, and the journal as
    a line, rather than as a closed connection."""
    cfg = Config(project_root=_repo(tmp_path / "alpha"))

    def broken(cfg):
        raise TypeError("a reader this route calls raised")

    monkeypatch.setattr(server, "spawn_dirs", broken)
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, answer = post("/api/shell", {"dir": str(tmp_path)})
    assert status == 500
    assert "TypeError" in answer["error"]


# ---- defects the qe console arms reproduced (#414-#420) ----

def test_a_window_launched_looser_than_a_tightened_posture_is_marked():
    """The strictest rung passes no flag, so "is the wanted argv present?" is true of
    every start command. Tightening to `manual` is the direction where a stale window
    is less safe than the operator chose, and it has to be flagged too (#416)."""
    loose = CLAUDE_START.replace("--permission-mode auto", "--permission-mode acceptEdits")
    assert parse_windows(loose, {"claude": ()})[0]["policy_stale"] is True
    plain = CLAUDE_START.replace(" --permission-mode auto", "")
    assert parse_windows(plain, {"claude": ()})[0]["policy_stale"] is False


def test_codex_tightened_from_auto_to_accept_edits_is_marked():
    """Codex's `auto` argv extends `workspace-write`'s, so containment alone cannot
    tell the two rungs apart."""
    codex = ("0\tmain\t1\tcodex\t60\t50\t0\t/home/op/code/thalamus\t"
             "env THALAMUS_SCOPE=main codex --profile thalamus-main --sandbox "
             "workspace-write --ask-for-approval never\t%0\t991")
    want = ("--sandbox", "workspace-write")
    assert parse_windows(codex, {"codex": want})[0]["policy_stale"] is True
    exact = codex.replace(" --ask-for-approval never", "")
    assert parse_windows(exact, {"codex": want})[0]["policy_stale"] is False


@pytest.mark.parametrize("raw, signed, expected", [
    ("5", True, 5), ("-1", True, -1), ("0", False, 0),
    ("--5", True, None), ("²", True, None), ("-1", False, None),
    ("9" * 5000, True, None), ("", True, None), (" 5", True, None),
])
def test_a_query_integer_is_plain_ascii_decimal(raw, signed, expected):
    """Each rejected shape passed the old `isdigit` guard and then crashed `int` (#419)."""
    assert server.query_int(raw, signed=signed) == expected


@pytest.mark.parametrize("directory", ["\0", "a\0b", "\ud800", [], None])
def test_a_directory_that_cannot_be_a_path_is_not_offered(tmp_path, directory):
    """A NUL or a lone surrogate made `os.path.realpath` raise inside the whitelist
    check, which answered 500 instead of 400 (#419)."""
    assert server.offered_dir(directory, {str(tmp_path)}) is None
    assert server.offered_dir(str(tmp_path), {str(tmp_path)}) == str(tmp_path)


def test_a_wrong_typed_key_or_an_infinite_count_is_not_a_500(tmp_path):
    cfg = Config(project_root=_repo(tmp_path / "alpha"))
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        assert post("/api/key", {"index": 0, "key": []})[0] == 400
        raw = b'{"index": 0, "key": "enter", "count": Infinity}'
        conn = HTTPConnection("127.0.0.1", post.port, timeout=5)
        conn.request("POST", "/api/key", body=raw,
                     headers={"Content-Type": "application/json"})
        assert conn.getresponse().status == 200


def test_send_drops_signalling_characters_and_says_how_many(tmp_path):
    """`send-keys -l` delivers a control byte literally, and the pane's tty reads
    `\\x03` as SIGINT. Text is data; keys are `/api/key`'s (#420). An escape
    sequence is data too, and arrives as it stands (#152)."""
    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, body = post("/api/send", {"index": 0,
                                          "text": "a\x03b\x1c\x1a\x04\x1b[A\tc\n",
                                          "submit": False})
        sends = [c for c in post.fake.calls if c[0] == "send-keys"]
        clean_status, clean = post("/api/send", {"index": 0, "text": "x", "submit": False})
    assert status == 200 and body["dropped_controls"] == 4
    assert sends[0][-1] == "ab\x1b[A\tc\n"
    assert clean_status == 200 and clean == {"ok": True}


def test_send_of_only_control_characters_types_nothing(tmp_path):
    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, _ = post("/api/send", {"index": 0, "text": "\x03\x04", "submit": False})
        sends = [c for c in post.fake.calls if c[0] == "send-keys"]
    assert status == 200 and sends == []


def test_send_refuses_a_lone_surrogate(tmp_path):
    cfg = Config(project_root=tmp_path, scan_roots=[tmp_path])
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, _ = post("/api/send", {"index": 0, "text": "\ud800"})
    assert status == 400


@pytest.mark.parametrize("origin", [
    "http://127.0.0.1:99999", "http://127.0.0.1:-1", "http://127.0.0.1:0x50",
    "http://[::1", "a:b:c", "http://127.0.0.1:8378.evil.example",
])
def test_a_malformed_origin_is_refused_with_the_gates_403(tmp_path, origin):
    """`urlsplit().port` raises on these. The refusal must be the gate's, not an
    exception's 500, which is one refactor away from failing open (#418)."""
    assert server.same_origin(origin, "127.0.0.1:8378") is False
    assert server.origin_key(origin) is None
    cfg = Config(session="t", project_root=_repo(tmp_path))
    with _serving(cfg, windows=WINDOW_FIELDS) as post:
        status, _ = post("/api/send", {"index": 0, "text": "x"},
                         {"Content-Type": "application/json", "Origin": origin})
        assert status == 403
        assert not [c for c in post.fake.calls if "send-keys" in c]


def test_new_window_addresses_the_session_not_a_window_named_like_it(monkeypatch, tmp_path):
    """tmux resolves a bare `-t <name>` for new-window to a window called that before
    the session, so once a window is named like the session every spawn collided on
    its index (#414)."""
    seen = []

    def fake_run(cmd, **kw):
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="@1\n")

    monkeypatch.setattr(windows.subprocess, "run", fake_run)
    windows._open_window("qe", ["claude"], tmp_path, target="qe", detached=True)
    (cmd,) = seen
    assert cmd[cmd.index("-t") + 1] == "qe:"


def test_concurrent_star_toggles_lose_nothing(tmp_path):
    """Two unlocked read-edit-replace passes sharing one `.tmp` name acknowledged a
    star and then lost it (#417)."""
    dirs = [tmp_path / f"d{i}" for i in range(6)]
    for d in dirs:
        d.mkdir()
    # The seed is the project root when none is named; d0 is starred again below.
    cfg = Config(project_root=dirs[0], favorites_store=str(tmp_path / "fav.json"))
    barrier = threading.Barrier(len(dirs))

    def go(d):
        barrier.wait()
        server.set_favorite(cfg, str(d), True)

    threads = [threading.Thread(target=go, args=(d,)) for d in dirs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(server.effective_favorites(cfg)) == sorted(os.path.realpath(d) for d in dirs)
    assert not list(tmp_path.glob(".fav.json.*.tmp"))
