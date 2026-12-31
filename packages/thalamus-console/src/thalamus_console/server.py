"""The console — a tiny tmux bridge, so the roster is drivable from a phone.

A pinned session is an OS process in a tmux window ("the process is the
pin"), which makes tmux the one place all of them are addressable. This server
reads each window's live screen with `tmux capture-pane` and sends input with
`tmux send-keys`, always targeting windows *by index* so the session's active
window — and any terminal attached to it — is never disturbed. The browser client
in `static/` is a PWA over the same JSON: tabs for windows, a composer, terminal
keycaps, and an admin sheet that can restart a pinned process or spawn a new one.

Two properties are load-bearing:

- **Every tmux call is an argv list, never a shell string.** Pane text and typed
  input are data, so nothing captured or composed can become a command.
- **It binds loopback by default.** There is no authentication here and none is
  pretended; reaching it from a phone is a job for whatever already authenticates
  your network (a VPN/overlay network, an authenticating reverse proxy, an SSH
  tunnel).

The bridge itself is stdlib-only, unlike thalamus-measure's FastAPI pulse: one of
its jobs is restarting the service unit that hosts it, so the
fewer moving parts between a tap and a tmux call, the better. The expert layer —
the scope list, spawn, roster sync — is the one part that needs the rest of the
package, so those imports are deferred to the call that uses them. Run this
module with a bare `python3` and you get the tmux bridge and the whole client;
the expert controls report themselves unavailable instead of failing to import.
Notifications (`notify.py`) are deferred the same way: they need `cryptography`.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import gzip
import hashlib
import io
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs, quote, unquote, urlsplit

# Imported at module scope, unlike this module's other Thalamus imports: these two
# names are re-exported below, and `panes` reaches nothing but the standard library.
from thalamus_console import app_routes, app_sessions, panes
from thalamus_console.background import counts_words as background_counts
from thalamus_console.background import outlived
from thalamus_console.prompt_cache import CacheClocks
from thalamus_console.tmux import argv as tmux_argv
from thalamus_console.tmux import literal_text_args, typeable
from thalamus_console.tmux import socket_name as tmux_socket
from thalamus_console.notify_source import SourceKinds
from thalamus_console.waits import Waits

STATIC_DIR = Path(__file__).with_name("static")
DEFAULT_PORT = 8378

# When this process started. The console is normally an editable install served out
# of a checkout, which puts two clocks between a commit and the phone: `static/` is
# read from disk per request and tracks the working tree instantly, while the Python
# is loaded once and tracks it only as far as this timestamp. `build_info` below
# reads both so the surface can say which one is behind.
STARTED_AT = time.time()


class PortInUse(RuntimeError):
    """The console's port is held by something else.

    Its own class so the CLI can print the sentence and exit rather than showing a
    traceback for the one environment difference that is not a defect: an operator
    who already has a console running, which on this port is the usual reason.
    """

# Defaults for a console running without the rest of Thalamus importable. `pin` owns
# the real ones; these only have to be sane enough to bridge a tmux session.
FALLBACK_SESSION = "thalamus"

# The expert layer — scopes, spawn, roster sync, rooms — is the only part of this
# module that needs the package. It is imported on use, not at module scope, so the
# bridge runs under a bare `python3` with no yaml and no pydantic installed. Import
# failure is a fact about this deployment, not an error: it means the expert controls
# are unavailable, which the client renders as their absence.
_PIN_UNSET = object()
_pin_cache: object = _PIN_UNSET


def pin_module():
    """`thalamus.harness.pin`, or None if this console has no package around it."""
    global _pin_cache
    if _pin_cache is _PIN_UNSET:
        try:
            from thalamus.harness import pin
        except Exception:  # noqa: BLE001 — any import failure means "not available"
            _pin_cache = None
        else:
            _pin_cache = pin
    return _pin_cache


def has_experts() -> bool:
    """Whether the expert controls (scope list, spawn, roster, rooms) can work."""
    return pin_module() is not None


_dispatch_cache: object = _PIN_UNSET


def dispatch_module():
    """`thalamus_console.dispatch`, or None when the package is absent.

    Deferred for the same reason as the expert layer. Kept as its own accessor rather
    than reached through `pin_module()` because the console is a *thin client* over
    the verb: every refusal, the whole-fan-out pre-flight and the row writing live in
    `console/dispatch.py`, and a second implementation here — even a small one — would
    be a second policy about when it is safe to type into somebody's session.
    """
    global _dispatch_cache
    if _dispatch_cache is _PIN_UNSET:
        try:
            from thalamus_console import dispatch
        except Exception:  # noqa: BLE001 — any import failure means "not available"
            _dispatch_cache = None
        else:
            _dispatch_cache = dispatch
    return _dispatch_cache


_windows_cache: object = _PIN_UNSET
_rooms_cache: object = _PIN_UNSET


def windows_module():
    """`thalamus_console.windows` — spawn and roster — or None when the package is absent."""
    global _windows_cache
    if _windows_cache is _PIN_UNSET:
        try:
            from thalamus_console import windows
        except Exception:  # noqa: BLE001 — any import failure means "not available"
            _windows_cache = None
        else:
            _windows_cache = windows
    return _windows_cache


def rooms_module():
    """`thalamus_console.rooms` — making and listing rooms — or None when absent."""
    global _rooms_cache
    if _rooms_cache is _PIN_UNSET:
        try:
            from thalamus_console import rooms
        except Exception:  # noqa: BLE001 — any import failure means "not available"
            _rooms_cache = None
        else:
            _rooms_cache = rooms
    return _rooms_cache


_read_cache: object = _PIN_UNSET


def transcript_module():
    """`.transcript`, or None if this console has no package around it.

    Deferred for the same reason the expert layer is: the read view reuses the
    harness's transcript parsing, so importing it at module scope would drag the
    package into a bridge that is documented to run under a bare `python3`. A
    console without it keeps the pane mirror and reports the read view
    unavailable, which the client renders as the absence of the toggle.
    """
    global _read_cache
    if _read_cache is _PIN_UNSET:
        try:
            from . import transcript
        except Exception:  # noqa: BLE001 — any import failure means "not available"
            _read_cache = None
        else:
            _read_cache = transcript
    return _read_cache


# One ledger index and one feed store for the process, both stateful across polls
# so a poll reads only the bytes appended since the last one. ThreadingHTTPServer
# serves requests concurrently and a phone plus a desktop on the same window is the
# normal case, so every touch of that shared state is serialized.
READ_LOCK = threading.Lock()
_LEDGER = None
_FEEDS = None

# Which process numbered the read view's items. A feed is parsed afresh by each
# process, and a parser that changed between them numbers the same transcript
# differently, so an item id and a `since` mark mean something only to the process
# that issued them. Every /api/read response carries this; a page holding items from
# another value drops them and cold-opens, as it does for a new session id (#473).
READ_EPOCH = f"{os.getpid()}-{time.time_ns()}"

# The read view's call rows in plain words (`phrase.py`): one cache and one worker for
# the process, built on first use. A poll queues unphrased calls from this many of the
# feed's newest items; one further back is queued when the reader loads it.
_PHRASER = None
PHRASE_SCAN = 200


def phraser():
    global _PHRASER
    if _PHRASER is None:
        from . import media, phrase
        off = os.environ.get(phrase.ENV, "").strip().lower() == "off"
        _PHRASER = phrase.Phraser(
            store=None if off else media.STATE_DIR / "phrases.jsonl",
            events=None if off else media.STATE_DIR / "phrase-events.jsonl")
    return _PHRASER


def _sender_windows(cfg: Config) -> list[dict]:
    return list_windows(cfg)


def _name_senders(cfg: Config, wired: list[dict]) -> list[dict]:
    """Name each message's sender by its roster window, from the pid Claude Code
    verified for it: the window whose pane runs that process. Resolved at serve time,
    since windows come and go; a sender outside the roster keeps the name it gave.

    Copies the items it names rather than writing into the feed's own, which are shared
    by every poll.
    """
    if not any(it.get("kind") == "message" for it in wired):
        return wired
    by_pid = {w.get("pane_pid"): w for w in _sender_windows(cfg) if w.get("pane_pid")}
    out = []
    for it in wired:
        if it.get("kind") == "message":
            w = by_pid.get(it.get("from_pid")) if it.get("from_pid") else None
            it = {**it, "from_window": w["name"] if w else "",
                  "from_index": w["index"] if w else None}
        out.append(it)
    return out


def _phrase_items(wired: list[dict], held: list[dict], since_version: int) -> dict:
    """Give each served call its label and phrase; return the phrases that arrived for
    calls the client already holds, by item id, newer than `since_version`. `held` is
    every item the server keeps, since the reader may have loaded any of them.

    A call whose input carries a `description` is phrased by it, verbatim, and never
    queued. Any other call with no phrase yet is served with an empty one, so its row
    is the tool's name alone until the model's arrives, and is queued for the model.
    A call a subagent made is never queued: the one worker every window shares is spent
    on the main thread. The phrase is a field the server composes, like the work line's
    words: the client prints it.
    """
    from .phrase import label
    ph = phraser()

    def wanted(it: dict) -> bool:
        return (it.get("kind") == "tool" and not it.get("description")
                and not it.get("sidechain"))

    # Queued in feed order, oldest first, so the phraser's newest-first batches start
    # at the bottom of the feed, where the reader is.
    for it in held[-PHRASE_SCAN:]:
        if wanted(it) and ph.lookup(it.get("summary") or "")[0] is None:
            ph.want(it["name"], it.get("summary") or "")
    sent = set()
    for it in wired:
        if it.get("kind") != "tool":
            continue
        sent.add(it["id"])
        phrase = it.get("description") or ph.lookup(it.get("summary") or "")[0]
        if phrase is None:
            if wanted(it):
                ph.want(it["name"], it.get("summary") or "")
            phrase = ""
        it["label"] = label(it["name"])
        it["phrase"] = phrase
    later = {}
    for it in held:
        if it.get("kind") != "tool" or it.get("description") or it["id"] in sent:
            continue
        phrase, version = ph.lookup(it.get("summary") or "")
        if phrase is not None and version > since_version:
            later[it["id"]] = phrase
    return later


# A session's page runs its own scripts — a storyboard that pages through frames needs
# them — under an opaque origin: no `allow-same-origin`, so nothing it runs can read the
# console's cookies, storage or API as the console. Sent as a response header (the CSP
# `sandbox` directive) rather than relying on the viewer's iframe attribute alone, so a
# page opened in a tab of its own is sandboxed the same way.
PAGE_SANDBOX = "sandbox allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox"
FILE_CHUNK = 256 * 1024
# How long the media list may spend probing lengths, sizes and page counts before it
# answers with sizes alone for the rest. Each probe is cached, so this is paid once.
MEDIA_DETAIL_BUDGET_S = 2.0
# How long Claude Code needs between a bracketed paste of a picture's path and the Enter
# that submits it. Measured on 2.1.332, 2026-11-28: with no pause the Enter is
# swallowed and the prompt sits unsent with the picture attached; 0.3 s and 0.6 s both
# submit, a 10 MB 4000x3000 JPEG included. Twice the shortest gap that worked.
PASTE_SETTLE_S = 0.6


def _ledger_epoch(ts: str) -> float | None:
    """The ledger's `ts` — ISO-8601 UTC, second resolution — as epoch seconds.

    The ledger keeps the ISO string: sixteen readers parse that file and changing
    its format on them buys nothing. The wire speaks one time idiom, so the
    conversion happens at the boundary. An unparseable stamp is None, not now():
    a fabricated start time reads as a fact and would be one more absence drawn as
    a value.
    """
    if not ts:
        return None
    try:
        parsed = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None
    return parsed.replace(tzinfo=timezone.utc).timestamp()


def attach_ledger_facts(windows: list[dict]) -> None:
    """Join each window to its pin-ledger row, in place.

    tmux knows a pane's cwd and nothing else about the agent inside it — not the
    repository that cwd sits in, not the project name that repository answers to,
    not when the session started. All three are launch facts, and the pin ledger is
    the only place they are recorded, which is why a console that reads tmux alone
    renders three windows named `main` in one checkout byte-identically.

    Absent is served as absent. A window whose row predates these fields gets `""`
    and None rather than a value inferred from the cwd — inferring from the cwd is
    exactly what these fields exist to stop doing, and a guess here would be
    indistinguishable on the wire from a recorded fact.
    """
    tr = transcript_module()
    if tr is None:
        for w in windows:
            w.update(session_id="", project="", repo_root="", started=None)
        return
    global _LEDGER, _FEEDS
    with READ_LOCK:
        if _LEDGER is None:
            _LEDGER, _FEEDS = tr.LedgerIndex(), tr.FeedStore()
        _LEDGER.refresh()
        for w in windows:
            row = _LEDGER.by_pane(w.get("pane_id", ""))
            if row is None and w.get("pane_pid"):
                # Same fallback the read view uses, and it refuses rather than
                # guesses when two windows share a scope and a directory.
                row = _LEDGER.legacy_match(w.get("name", ""), w.get("cwd", ""),
                                           tr.pane_started_at(w["pane_pid"]))
            row = row or {}
            w["session_id"] = row.get("session_id") or ""
            w["project"] = row.get("project") or ""
            w["repo_root"] = row.get("repo_root") or ""
            w["started"] = _ledger_epoch(row.get("ts") or "")


def _pinned_session(cfg: Config, idx: int) -> dict:
    """The identity of the session in a window, from the pin ledger.

    Read *before* the destructive act, while the window is still alive: afterwards
    the pane is gone and there is nothing left to join against. Everything a
    killed-window record needs to name itself, because that record outlives its
    window by construction — it is written as the window is destroyed.
    """
    window = next((w for w in list_windows(cfg) if w["index"] == idx), None)
    if window is None:
        return {}
    rows = [dict(window)]
    attach_ledger_facts(rows)
    return {"session": rows[0]["session_id"], "scope": window.get("name", ""),
            "cwd": window.get("cwd", ""), "project": rows[0]["project"],
            "repo_root": rows[0]["repo_root"]}


def _window_id(cfg: Config, idx: int) -> str:
    """The window's `@N` id, captured while the index still names it.

    An index is not an identity, and `display` does not treat it as one: measured on
    tmux 3.4, `display -p -t <session>:<idx>` for an index that no longer exists
    resolves to the session's *active* window and exits 0. Anything polling an index
    to learn whether its window is gone therefore reads a different window's state
    forever. A `@N` is minted once and never reassigned, so it is what a poll asks
    about and what a kill is aimed at.
    """
    r = tmux("display", "-p", "-t", f"{cfg.session}:{idx}", "#{window_id}")
    return r.stdout.strip() if r.returncode == 0 else ""


def _window_gone(cfg: Config, wid: str) -> bool:
    """Has this window id left the session's window list?

    `list-windows` enumerates rather than resolves a target, so it has no lenient
    fallback to land in — which is exactly what makes it, and not `display`, the
    thing that can answer this question. An unknown id (the capture failed) is
    reported as present: waiting out the grace budget costs time, while a wrong
    "gone" would return from a close that never happened.
    """
    if not wid:
        return False
    r = tmux("list-windows", "-t", cfg.session, "-F", "#{window_id}")
    if r.returncode != 0:
        return True          # the session itself is gone, and so is the window
    return wid not in r.stdout.split()


def _record_forced_kill(who: dict, op: str) -> None:
    """Say that this window died without distilling, because nothing else can.

    SessionEnd is what launches `thalamus extract`, and both force paths skip it —
    so no log is created, and the log scan that reports distillation state has
    nothing to find. The console is the only witness to a distillation that never
    started, and it is the only witness because it is the thing that prevented it.
    """
    watch = distill_watch()
    if watch is None or not who:
        return
    try:
        from .distill import record_kill
        record_kill(who["session"], who["scope"], who["cwd"], op,
                    path=watch.kills, project=who["project"],
                    repo_root=who["repo_root"])
    except Exception:  # noqa: BLE001 — never let bookkeeping break a teardown
        pass


#: session_id -> its rollout path, so the console's poll does not re-glob the codex
#: sessions tree once per codex row per refresh. A rollout's path is fixed for the
#: life of the session, so a hit never goes stale; a miss is not cached, because the
#: file a session has not written yet is one a later poll must be able to find.
_CODEX_ROLLOUTS: dict[str, Path] = {}


def _attach_codex_activity(windows: list[dict]) -> None:
    """Fill the liveness half of every codex row from its rollout, in place.

    Codex is the harness that publishes no session descriptor, which is why these rows
    read `not in reach` on a console that only knows how to look for one. Its rollout
    carries the same fact in a different place: `task_started` and `task_complete` are
    written by codex from inside its own event loop, one pair per turn, so the last
    boundary in the file is what the session is doing.

    Only `activity` is filled. `blocked` stays None — see `attach_blocked` on why that
    is *not known* rather than *not blocked*, and on why the record's own shape keeps
    the gap from reading as reassurance.

    A row is left untouched — and so keeps `observed=False` — whenever the rollout does
    not answer: no package to read it with, no session id, no file yet (codex's
    SessionStart fires at the first submitted turn, so a spawned-but-unused window has
    written nothing), or a tail holding no turn boundary. Absence is never rendered as
    rest.
    """
    codex_rows = [w for w in windows if w.get("harness") == "codex"]
    if not codex_rows:
        return
    try:
        from thalamus.harness import codex_transcripts
    except ImportError:
        return  # no package around this console: the rows stay unobserved
    for w in codex_rows:
        session_id = w.get("session_id") or ""
        if not session_id:
            continue
        path = _CODEX_ROLLOUTS.get(session_id)
        if path is None or not path.is_file():
            try:
                path = codex_transcripts.rollout_path(session_id)
            except OSError:
                path = None
            if path is None:
                continue
            _CODEX_ROLLOUTS[session_id] = path
        try:
            status, since = codex_transcripts.live_status(path)
        except OSError:
            continue
        if not status:
            continue  # the tail reached no boundary: we could not find out
        w["observed"] = True
        w["activity"] = status
        if status == codex_transcripts.CODEX_BUSY and since is not None:
            # The same rule the descriptor path follows: only `busy` carries a clock,
            # because an elapsed on every idle row is motion on most rows at once.
            w["activity_since"] = since.timestamp()


def _live_descriptors(dispatch, room: str, harness: str) -> dict:
    """Session descriptors visible from the config dir a window's own session runs in.

    Session descriptors are partitioned by config dir, and a room member writes its
    own into the room's. Reading only this process's dir is what made every row in a
    room render `not in reach` — measured 2026-08-25 on a two-member room whose
    sessions were publishing healthy `busy`/`idle` status the whole time, one
    directory over.

    Widening the console's read is **not** widening the boundary the partition
    exists for. That boundary is agent-to-agent: `quick.live_sessions` defaults to the
    caller's own dir so a session inside a room discovers its room-mates and nobody
    else, and the fork/target path (`quick.py`) still gets exactly that. The console
    is not a session — it already spawns into rooms, lists them, and prints which room
    a window is in — and `dispatch` already reads a room's dir from outside to address
    one. What the operator may see of his own sessions is a different axis from what a
    room member may reach.

    Per-call rather than cached: a descriptor's status is the thing being read, and
    the room set changes under a long-lived server. `live_sessions` is a directory
    glob over a handful of small files, and the poll already globs more than this.
    """
    if not room:
        return _descriptors_at(dispatch, None)
    pin = pin_module()
    if pin is None or not pin.valid_room(room):
        # An unvalidated name reaches a path join. Falling back to the host dir keeps
        # the row honestly unobserved rather than trusting the name.
        return _descriptors_at(dispatch, None)
    return _descriptors_at(dispatch, pin.room_config_dir(room, harness))


def _descriptors_at(dispatch, config_dir) -> dict:
    try:
        return {s.session_id: s for s in dispatch.quick.live_sessions(config_dir)}
    except Exception:  # noqa: BLE001 — an unreadable sessions dir is "we cannot know"
        return {}


def attach_blocked(windows: list[dict]) -> None:
    """Mark the windows whose session is stopped waiting on a human, in place.

    A session sitting at a permission prompt is the one state the system cannot
    leave without the operator, and it is the state with no cost ceiling: two
    literature threads record windows dispatched 2026-08-01 that stopped at a prompt
    and were still stopped thirteen days later. Measured on this box 2026-08-15, a
    live session had been blocked for 6 h 38 m with nothing on any console surface
    saying so.

    The status is *read*, never derived here. `dispatch` owns what the words mean —
    the constants are imported rather than spelled — and the harness's own session
    descriptor owns the value. This function joins the two to a window and reduces
    them to a tri-state, two stamps and one display word, which is deliberately all
    that reaches the wire: the client is told *that* a session needs a human, and
    handed the word to draw for one that does not, never the status field it would
    need in order to decide either for itself. One owner computes, the client renders.

    `activity` is that word — `idle`, `busy`, or empty when the status is neither. A
    session whose turn ended with a background shell or monitor still running reports
    `shell`, and its word is `idle` (A0365, cites-as-live). It
    travels under a display name rather than as `status` because the row's whole job
    is to print it: a field named for the policy value invites a second reading of
    the thing this function exists to reduce. `activity_since` carries the transition
    stamp only where a clock earns its place, so *which* states are worth timing is
    decided here and the client draws the elapsed exactly when the stamp is present.

    Whether the session could be observed at all is **one fact per row**, `observed`,
    and it is the field a reader keys on. Session descriptors are partitioned by
    config dir: a session launched into a collaboration writes its descriptor under
    that collaboration's dir. Each row is therefore looked up in **its own** session's
    config dir, resolved from the `room` the window already carries
    (`_live_descriptors`), not in this process's. Reading only this process's dir made
    every row in a room unobservable, which cost the `needs you` indicator on exactly
    the sessions least watched — measured 2026-08-15 as 7 of 9 windows resolving from
    the host dir and the complementary 2 of 9 only from inside the collaboration, and
    again 2026-08-25 on a two-member room publishing healthy status one directory over
    while the console drew `not in reach` on both.

    Reporting an unobserved window as "not stuck" would state a fact on exactly the
    evidence that says nothing at all — the failure this row exists to remove,
    reintroduced by the indicator meant to remove it. So `observed=False` disclaims
    the whole liveness half of the row rather than one pill inside it: nothing here
    knows anything about that session's state, and the row's confident half is what
    the pin ledger supplies (name, project, `started`).

    `activity` is empty on every unobserved row, and `blocked` is None there too.
    Observability travels as one fact about the row rather than as an absence repeated
    across each field: they are one lookup written from a single branch and cannot
    disagree, so `observed` is the one to branch on. A client that had to reconcile
    them would be a client computing state.

    **`blocked` is None on an observed codex row, and that is not a contradiction.**
    The two halves come from different evidence and only Claude Code publishes both.
    Its descriptor carries `status`, which its runtime writes from inside its own event
    loop and which names `waiting` directly. Codex publishes no descriptor at all, so a
    codex row's activity is read from the turn boundaries in its own rollout
    (`codex_transcripts.live_status`) — a first-party record of when a turn began and
    ended, and silent on whether an approval prompt is up inside one. So `blocked` on
    such a row means *not known*, never *not blocked*, and only a truthy `blocked` is
    ever a claim.

    What keeps that gap from being a false reassurance is the shape of the record
    rather than a promise: an approval prompt can only be up *mid-turn*, and mid-turn
    is exactly when the last boundary is a `task_started` — so a codex session holding
    one renders `busy`, and the elapsed beside it is the finding. It cannot render
    `idle`, because `idle` requires a `task_complete` that a held prompt has not
    reached. The row understates a stuck session as a long-running one; it never
    reports it as resting.
    """
    for w in windows:
        w["observed"] = False
        w["blocked"] = None
        w["blocked_since"] = None
        w["activity"] = ""
        w["activity_since"] = None
    dispatch = dispatch_module()
    if dispatch is None:
        return
    _attach_codex_activity(windows)
    for w in windows:
        if w["observed"]:
            continue  # already answered from the rollout: codex writes no descriptor
        session = _live_descriptors(dispatch, w.get("room") or "",
                                    w.get("harness") or "claude").get(
            w.get("session_id") or "")
        if session is None:
            continue  # no descriptor in reach: the row stays unobserved
        w["observed"] = True
        w["blocked"] = session.status == dispatch.WAITING_STATUS
        if w["blocked"]:
            # Milliseconds on the descriptor, epoch seconds on the wire — the same
            # idiom `started` and the lifecycle stamps already speak.
            w["blocked_since"] = (session.status_updated_at / 1000) or None
        elif session.status in dispatch.DELIVERABLE_STATUSES:
            w["activity"] = session.status
            if session.status == dispatch.BUSY_STATUS:
                # Only `busy` is worth a clock. `busy 14:32` on a session you thought
                # had finished is a finding; an elapsed on every idle row is motion on
                # most rows at once, which costs the loud channel what it is worth.
                w["activity_since"] = (session.status_updated_at / 1000) or None
        elif session.status == dispatch.SHELL_STATUS:
            w["activity"] = dispatch.IDLE_STATUS


# The vocabulary of `permission_mode_read`, the read-status field `/api/read`
# stamps on every response. `ok` means the console read this session; the other
# three name which read failed, and are exactly the failures `read_feed` reports.
#
# It is a separate field from `permission_mode` because "this session has written
# no permission-mode record" and "we could not read this session" are different
# facts. `permission_mode` is `""` for the first and absent for the second, and a
# client with only that field would have to read absence as a mode to tell them
# apart — the one thing it must never do.
PERMISSION_MODE_READ = ("ok", "unresolved", "pending", "no-package", "shell")


def read_feed(cfg: Config, idx: int):
    """(window, feed, reason) for a roster window.

    `reason` is None when a feed came back, and otherwise names which failure it
    was: `unresolved` (cannot tell which session is here), `pending` (we know
    exactly which session, it has not written its first turn), `no-package`
    (this console has no transcript parser at all), or `shell` (this window is a
    terminal, so there is no session and never will be). They read very differently
    to whoever is holding the phone, and each is a value of `PERMISSION_MODE_READ`.

    `shell` is separated from `unresolved` because the two ask for opposite things.
    `unresolved` tells the operator to restart the window and it will resolve; a
    shell restarted a hundred times still has no transcript, so answering it with
    that sentence is advice that cannot work.
    """
    tr = transcript_module()
    window = next((w for w in list_windows(cfg) if w["index"] == idx), None)
    if tr is None or window is None:
        return window, None, "no-package" if window is not None else "unresolved"
    if window["shell"]:
        return window, None, "shell"
    global _LEDGER, _FEEDS
    with READ_LOCK:
        if _LEDGER is None or _FEEDS is None:
            _LEDGER, _FEEDS = tr.LedgerIndex(), tr.FeedStore()
        # The window name is the scope: the roster names a window for the expert
        # pinned in it, and the fallback route needs that to join the ledger.
        got = tr.resolve(window.get("pane_id", ""), window.get("name", ""),
                         window.get("cwd", ""), window.get("pane_pid", 0), _LEDGER)
        if got is None:
            return window, None, "unresolved"
        session_id, path, launch_cwd = got
        if path is None:
            return window, None, "pending"
        return window, _FEEDS.get(session_id, path, launch_cwd), None

# The prompt cache's clock (`prompt_cache.py`), one reader per transcript for the
# process, and each session's transcript path once found: the roster asks for every
# live session's on every poll, and a glob over the projects directory per row per
# poll is the cost the memo removes.
_CLOCKS = CacheClocks()
_CACHE_PATHS: dict[str, Path] = {}


def _cache_row(w: dict) -> bool:
    """Whether a window can carry the cache's clock at all: a live Claude Code session,
    the one harness whose transcript carries usage, whose status could be observed."""
    return not (w.get("shell") or w.get("dead")) and bool(w.get("observed")) \
        and (w.get("harness") or "claude") == "claude"


def _cache_shown(w: dict, path: Path | None = None) -> bool:
    """Whether a window's row may carry the cache's clock (designer, frames 15, 16).

    Only once the turn is over — idle, or stopped waiting on the operator — since every
    call a running turn makes refreshes the cache. Not on a row whose liveness could not
    be observed: a turn might be refreshing that one. Read off the reduction
    `attach_blocked` already made, so the two cannot disagree.

    A `busy` session is running a turn or waiting on a background agent, and its status
    does not say which; the transcript at `path` does (A0365, cites-as-live). A busy row
    with no transcript to read shows no clock. The caller holds `READ_LOCK`.
    """
    if not _cache_row(w):
        return False
    if w.get("blocked"):
        return True
    dispatch = dispatch_module()
    if dispatch is None or not w.get("activity"):
        return False
    return w["activity"] != dispatch.BUSY_STATUS or _CLOCKS.waiting_on_agents(path)


def cache_for(w: dict) -> dict | None:
    """`{"expires_at", "ttl", "tokens"}` for a window that went through
    `attach_blocked` and carries its `session_id`, or None when it shows no clock.
    The client works out the minutes left against its own clock at draw time."""
    if not _cache_row(w):
        return None
    tr = transcript_module()
    sid = w.get("session_id") or ""
    path = _CACHE_PATHS.get(sid)
    if path is None and sid and tr is not None:
        path = tr.transcript_path(sid, w.get("cwd") or "")
        if path is not None:
            _CACHE_PATHS[sid] = path
    with READ_LOCK:
        return _cache_or_none(w, path)


def _cache_or_none(w: dict, path: Path | None) -> dict | None:
    """`cache_for` inside a request that already holds `READ_LOCK`."""
    return _CLOCKS.state(path) if _cache_shown(w, path) else None


def attach_cache(windows: list[dict]) -> None:
    """Each window's `cache`, in place (frame 16): the same reader the read view's
    cache line uses. Depends on `attach_ledger_facts` and `attach_blocked`."""
    for w in windows:
        try:
            w["cache"] = cache_for(w)
        except Exception:  # noqa: BLE001 — a clock read must never fail the roster
            w["cache"] = None


# One watcher for the process. `.distill` is stdlib-only, but it is still reached
# through an accessor like the rest of the package: a console run as a bare script
# has no package to do a relative import from, and a missing widget is a better
# failure than a missing console.
_DISTILL_UNSET = object()
_distill_cache: object = _DISTILL_UNSET


def distill_watch():
    """The `DistillWatch` singleton, or None if this console has no package."""
    global _distill_cache
    if _distill_cache is _DISTILL_UNSET:
        try:
            from .distill import DistillWatch
        except Exception:  # noqa: BLE001 — any import failure means "not available"
            _distill_cache = None
        else:
            _distill_cache = DistillWatch()
    return _distill_cache


def distill_rows() -> list[dict]:
    watch = distill_watch()
    return watch.rows() if watch is not None else []


# Graceful-exit budget before force-respawning a window. SessionEnd runs
# `thalamus extract` (distillation), which can take a while; killing early loses it.
RECYCLE_GRACE_S = 240

# On-demand spawn is serialized. Two spawns arriving while the roster session does
# not exist would both find it missing and both try to create it; serializing is
# cheaper than reasoning about which one won.
SPAWN_LOCK = threading.Lock()

# The name every console-opened shell window carries, and — with the harness field
# empty — the whole of how a shell row is told from an agent row. A shell is
# deliberately not a session: it is created with no command (tmux runs the login
# shell), no `THALAMUS_SCOPE`, and no pin, so nothing downstream reads it as an
# agent. That leaves the window *name* as the only durable marker, and it is one
# that survives a respawn because tmux keeps the name across `respawn-window`.
SHELL_WINDOW_NAME = "shell"

# What opening a shell reports when there is no roster session to open it in. The
# console does NOT create the session here, and that is deliberate: `new-session`
# would put the shell at the lowest window index, which is the anchor — the window
# roster sync references and nothing can close (`windows.spawn` documents the same
# hazard). A shell anchor would outrank every real session for the life of the tmux
# server.
NO_ROSTER_SESSION = (
    "there is no roster session to open a shell in. Bring one up first — "
    "roster sync in ⚙, or spawn a session from this sheet."
)

# Appended when a spawned window died without saying anything the operator can act
# on. The overwhelmingly likely cause is that the window's command could not be
# executed at all, and the overwhelmingly likely reason for THAT is PATH: a pane
# inherits the PATH of the client that created it (this server), so a console started
# without ~/.local/bin on PATH cannot find the CLI every expert window runs — and a
# command that never execs prints nothing to quote. Systemd user units get no login
# shell, and at boot the user manager's PATH is barer than the one a desktop login
# later imports — so this bites after a reboot and not before.
SPAWN_FAILED_HINT = (
    "if nothing above says why, the likeliest cause is that the command could not be "
    "executed at all. Check that the harness binary is on this server's PATH; a "
    "systemd user unit started at boot does not inherit ~/.local/bin unless the unit "
    "sets PATH itself."
)

# What every expert control reports when the console is running without the package.
EXPERTS_UNAVAILABLE = (
    "this console is running without Thalamus importable, so the expert controls "
    "(spawn, roster sync, rooms) are unavailable. The tmux bridge is unaffected."
)

# send-keys accepts these named keys (the client sends the left value — it names a
# key, it never hands us a tmux argument).
KEYMAP = {
    "enter": "Enter", "escape": "Escape", "up": "Up", "down": "Down",
    "pageup": "PageUp", "pagedown": "PageDown", "tab": "Tab",
    # Shift+Tab (CSI Z) — Claude Code's permission-mode cycle (normal → auto-accept
    # edits → plan).
    "shift-tab": "BTab",
    # The editing keys a real terminal has, for desktop keystroke passthrough.
    "left": "Left", "right": "Right", "home": "Home", "end": "End",
    "backspace": "BSpace", "delete": "DC", "space": "Space",
}
# Ctrl-<letter>, generated rather than hand-listed.
KEYMAP.update({f"ctrl-{c}": f"C-{c}" for c in "abcdefghijklmnopqrstuvwxyz"})

# Ceiling on the repeat count one `/api/key` request may carry. Matches the client's
# own cap; enforced here because the client is not the only thing that can post.
KEY_REPEAT_CAP = 64

# Slash commands built into the claude CLI itself (not discoverable on disk).
BUILTIN_COMMANDS = [
    ("clear", "Start a fresh session (fires SessionEnd → thalamus extract)"),
    ("compact", "Compact the conversation, keeping a summary"),
    ("model", "Switch model"),
    ("resume", "Resume a previous session"),
    ("status", "Show session status"),
    ("cost", "Show token/cost usage for this session"),
    ("config", "Open settings"),
    ("permissions", "View or update tool permissions"),
    ("agents", "Manage agent definitions"),
    ("mcp", "Show MCP server status"),
    ("memory", "Edit memory files"),
    ("init", "Generate a CLAUDE.md for the repo"),
    ("help", "List available commands"),
]

STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/markdown.js": ("markdown.js", "application/javascript; charset=utf-8"),
    # The bottom-sheet drag.
    "/sheet.js": ("sheet.js", "application/javascript; charset=utf-8"),
    # Every request the pages make goes through it (`netFetch`).
    "/net.js": ("net.js", "application/javascript; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/media.js": ("media.js", "application/javascript; charset=utf-8"),
    "/notify.js": ("notify.js", "application/javascript; charset=utf-8"),
    "/work.js": ("work.js", "application/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/sw.js": ("sw.js", "application/javascript; charset=utf-8"),
    # The app host: one app full page (app.html), and the frame bridge it loads first. A
    # page of its own rather than a view inside the roster's shell: it reads the app
    # source, not tmux, and shares nothing with the roster's poll but the tokens in
    # style.css.
    "/app.html": ("app.html", "text/html; charset=utf-8"),
    "/apppage.js": ("apppage.js", "application/javascript; charset=utf-8"),
    "/apppage.css": ("apppage.css", "text/css; charset=utf-8"),
    "/bridge.js": ("bridge.js", "application/javascript; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    # The home-screen icons. A new icon takes a new file name: Chrome treats an icon
    # URL as immutable (Chrome 144 on), so an installed app's icon is updated only
    # when the manifest names a different URL.
    "/bud-192.png": ("bud-192.png", "image/png"),
    "/bud-512.png": ("bud-512.png", "image/png"),
    "/bud-maskable-512.png": ("bud-maskable-512.png", "image/png"),
    "/apple-touch-icon-180.png": ("apple-touch-icon-180.png", "image/png"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
    "/favicon-32.png": ("favicon-32.png", "image/png"),
    "/favicon-16.png": ("favicon-16.png", "image/png"),
    # IBM Plex, subset to what this surface draws. Self-hosted rather than fetched
    # from a CDN: the client must work with no route off the tailnet, and the service
    # worker caches the shell for exactly that case.
    "/plex-mono-400.woff2": ("plex-mono-400.woff2", "font/woff2"),
    "/plex-mono-600.woff2": ("plex-mono-600.woff2", "font/woff2"),
    "/plex-sans-400.woff2": ("plex-sans-400.woff2", "font/woff2"),
    "/plex-sans-600.woff2": ("plex-sans-600.woff2", "font/woff2"),
    # The OFL requires the licence travel with the fonts.
    "/PLEX-OFL.txt": ("PLEX-OFL.txt", "text/plain; charset=utf-8"),
}


def shell_version() -> str:
    """A digest of the files the console's pages are made of, for the service worker's VERSION.

    Read from disk at each request for the worker, as the files themselves are, so a checkout
    that moves under a running console serves a worker that knows it did
    (A0382, cites-as-live).
    """
    digest = hashlib.sha256()
    for name in sorted({name for name, _ in STATIC.values()}):
        path = STATIC_DIR / name
        digest.update(name.encode() + b"\0" + (path.read_bytes() if path.is_file() else b"") + b"\0")
    return digest.hexdigest()[:16]


# A reply is compressed when it is text and long enough for it to matter. The page's own
# files and an app's are read over a phone's link, and shrink to about a quarter.
GZIP_MIN = 1024
GZIP_TYPES = ("text/", "application/json", "application/javascript", "application/manifest+json", "image/svg+xml")


def accepts_gzip(header: str) -> bool:
    """Does an `Accept-Encoding` header take gzip? `gzip;q=0` is a refusal (RFC 9110 §12.5.3)."""
    for part in header.split(","):
        name, _, params = part.partition(";")
        if name.strip().lower() == "gzip":
            return not re.fullmatch(r"\s*q\s*=\s*0(\.0*)?\s*", params.strip() or "q=1")
    return False


@dataclass
class Config:
    """Everything about one operator's machine, in one object.

    Nothing here is hardcoded elsewhere in the module: the console is the same program
    on every box, and this is the whole of what differs between them. A path this object
    did not receive is a path it does not have — `thalamus console` names the
    machine-global favorites store, and a Config built without one reads its own seed
    (A0151, cites-as-live).
    """

    # Both default from `pin` when the package is importable, and to a bare tmux
    # session in the checkout-less case — resolved in __post_init__ rather than here,
    # because a dataclass default is evaluated at class-definition time and would
    # drag the import back to module scope.
    session: str = ""
    project_root: Path | str = ""
    # Directory picker for on-demand spawn. `favorites` are shown first, starred;
    # `scan_roots` are globbed one level deep for git repos.
    favorites: list[Path] = field(default_factory=list)
    scan_roots: list[Path] = field(default_factory=list)
    # Where a star toggled in the picker is kept. `favorites` above is the seed from
    # the command line; once this file exists it is the whole list, so a star set
    # from the phone outlives a restart and a `--dir` the operator has since
    # unstarred does not come back with the next boot.
    #
    # None — the default — means no store, and the picker is then the seed alone:
    # starring answers 409 rather than writing somewhere nobody named. Opt-in for
    # the reason `frames_file` is, and a stronger one. A path defaulted in here is a
    # path on *this* box, so a Config that did not ask for one would inherit `$HOME`
    # and share one operator's starred list with every other Config in the process —
    # and since the store is the whole list rather than a merge, a star toggled in
    # one replaces the list in the others. `thalamus console` names FAVORITES_STORE
    # at its own call site, which is where a machine-global path belongs.
    favorites_store: Path | None = None
    # systemd --user units the admin sheet may restart. Empty (the default) hides
    # the section entirely — the console never invents units it might not own.
    services: list[str] = field(default_factory=list)
    # Frame-theme definitions (see `frames`). None — the default — means no frame
    # themes: the feature is opt-in because it names image paths on this machine.
    frames_file: Path | None = None
    # How often the console fetches the checkout's remote, in seconds. Nothing about
    # the working tree changes — a fetch moves remote-tracking refs only — but it is
    # what makes "N commits behind" a fact rather than a report on whenever somebody
    # last happened to fetch. 0 disables the thread and the count then means only
    # that much.
    fetch_interval_s: float = 600.0
    # Origins accepted on a write besides the request's own `Host` (see
    # `same_origin`). Empty — the default — is right for every deployment in
    # docs/console.md, all of which reach the console at the host the browser
    # addressed. It exists for the proxy that rewrites `Host` to the upstream, where
    # same-origin is true of the page and unprovable from the headers.
    allowed_origins: list[str] = field(default_factory=list)
    # Hostnames a request may be addressed to besides an IP address, `localhost` and
    # this machine's Tailscale name (see `host_allowed`): a proxy's domain. `*`
    # answers every host.
    allowed_hosts: list[str] = field(default_factory=list)
    # This machine's Tailscale name, looked up on first use. Runtime state rather than
    # configuration, carried here because the config is what every handler can reach.
    tailnet: TailnetName = field(default_factory=lambda: TailnetName(), repr=False,
                                 compare=False)
    # The app source (`app_source.py`): the base URL of the program that serves
    # the console's apps, and a file holding its bearer token. Empty — the
    # default — means no apps; nothing is invented.
    app_source: str = ""
    app_source_token_file: Path | None = None
    # Where the notification key and the subscribed devices are kept (`notify.py`).
    # None — the default — means this console sends none and its page says so. Opt-in
    # for the reason `favorites_store` is.
    notify_dir: Path | None = None
    # The background check for waiting sessions (`waits.py`), once `serve` has started it.
    # Runtime state, here for the reason `tailnet` is.
    waits: Waits | None = field(default=None, repr=False, compare=False)
    # The app source's own kinds of notification (`notify_source.py`), likewise.
    notify_source: SourceKinds | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        pin, windows = pin_module(), windows_module()
        if not self.session:
            self.session = windows.ROSTER_SESSION if windows else FALLBACK_SESSION
        if not self.project_root:
            checkout = None
            if pin:
                from thalamus.contract.paths import CHECKOUT as checkout
            self.project_root = checkout or Path.cwd()
        self.project_root = Path(self.project_root).expanduser().resolve()
        if not self.favorites:
            self.favorites = [self.project_root]
        if not self.scan_roots:
            self.scan_roots = [self.project_root.parent]
        self.favorites = [Path(p).expanduser() for p in self.favorites]
        self.scan_roots = [Path(p).expanduser() for p in self.scan_roots]
        if self.favorites_store:
            self.favorites_store = Path(self.favorites_store).expanduser()
        if self.frames_file:
            self.frames_file = Path(self.frames_file).expanduser()
        if self.app_source_token_file:
            self.app_source_token_file = Path(self.app_source_token_file).expanduser()
        if self.notify_dir:
            self.notify_dir = Path(self.notify_dir).expanduser()


# ---- Frame themes ----
# A desktop client can render the pane inside a panel drawn in a background image —
# the same look a terminal emulator paints as GPU background art. That art never
# crosses the wire from the emulator, so what is ported is the *data*: a frame file
# holds {name, path, panel fractions} and this server reads it. The file is a
# contract, not a dependency on any particular emulator — anything that emits the
# shape works, and hand-authoring it is supported.
#
# There is no default location and no art in this package. `--frames PATH` opts in;
# without it `frames()` is empty, the deskbar says so, and nothing is offered. A
# shipping package has no business reading another application's config directory
# unasked.
_FRAME_RE = re.compile(
    r'\{\s*name\s*=\s*"(?P<name>[^"]+)"\s*,\s*path\s*=\s*"(?P<path>[^"]+)"\s*,\s*'
    r'panel\s*=\s*\{\s*left\s*=\s*(?P<left>[-\d.]+)\s*,\s*right\s*=\s*(?P<right>[-\d.]+)\s*,\s*'
    r'top\s*=\s*(?P<top>[-\d.]+)\s*,\s*bottom\s*=\s*(?P<bottom>[-\d.]+)',
    re.S,
)
IMAGE_TYPES = {".png": "image/png", ".gif": "image/gif", ".jpg": "image/jpeg",
               ".jpeg": "image/jpeg", ".webp": "image/webp"}

# Parsed frames, keyed by (path, mtime) so an edit is picked up without a restart.
_FRAMES_CACHE: tuple[tuple[str, float] | None, list[dict]] = (None, [])
_FRAMES_LOCK = threading.Lock()


def frames(cfg: Config) -> list[dict]:
    """Parse the frame file → [{name, path, panel}], cached by mtime.

    Every degradation is silent and total: no file configured, no file on disk, an
    unreadable file, an entry whose image is missing or whose extension isn't an
    image — each just means fewer frames, never an exception and never a broken
    background. A frame theme is decoration; it must not be able to take down the
    surface an operator reaches for when something else is already wrong.
    """
    global _FRAMES_CACHE
    if not cfg.frames_file:
        return []
    path = str(cfg.frames_file)
    try:
        key = (path, os.path.getmtime(path))
    except OSError:
        return []
    with _FRAMES_LOCK:
        cached_key, cached_frames = _FRAMES_CACHE
        if cached_key == key:
            return cached_frames
        try:
            raw = Path(path).read_text()
        except OSError:
            return []
        out = []
        for m in _FRAME_RE.finditer(raw):
            image = m.group("path")
            if os.path.splitext(image)[1].lower() not in IMAGE_TYPES:
                continue
            if not os.path.isfile(image):
                continue
            # `[-\d.]+` matches things float() will not take — `1.2.3`, a bare `-`,
            # `..` — so a typo'd fraction would raise out of here, out of do_GET
            # (which has no blanket handler) and 500 the endpoint. That is exactly
            # the "never an exception" this function's docstring promises, so a
            # malformed entry is dropped like a missing image is.
            try:
                panel = {k: float(m.group(k)) for k in ("left", "right", "top", "bottom")}
            except ValueError:
                continue
            out.append({
                "name": m.group("name"),
                "path": image,
                "panel": panel,
            })
        _FRAMES_CACHE = (key, out)
        return out


def frame_bytes(cfg: Config, name: str) -> tuple[bytes | None, str | None]:
    """Image bytes + content type for a frame, or (None, None).

    The request contributes a *name*, matched for equality against the parsed list;
    the path served is the one the frame file recorded. No request-supplied string
    ever becomes a path component, so traversal is not expressible even though these
    files live outside the package.

    The trust boundary is therefore the frame file, not the request: whoever writes
    it can name any absolute path with an image extension, and this will serve it.
    That is the same trust already given to `--dir`, and it is why there is no
    default frame file.
    """
    for f in frames(cfg):
        if f["name"] == name:
            try:
                return (Path(f["path"]).read_bytes(),
                        IMAGE_TYPES[os.path.splitext(f["path"])[1].lower()])
            except OSError:
                return None, None
    return None, None


# Window indexes with a restart in flight, and windows being closed (graceful
# /exit → distill → window removed), each mapped to the epoch second the operation
# started. Exposed in /api/panes so the client can show "restarting…" /
# "distilling…" before the tab changes under the operator.
#
# The stamp rather than bare membership, for two reasons. The RECYCLE_GRACE_S
# deadline lives inside the worker thread, so without it the client renders a word
# with no duration while the worker silently races a clock the operator cannot see.
# And the entry is dropped in the worker's `finally`, so a worker that dies takes
# the row's exit with it: bare membership leaves "restarting…" on screen forever
# with nothing to contradict it, while a stamp makes a leaked flag self-reporting.
#
# A float is truthy for every value time.time() returns, so a reader that only asks
# whether an operation is in flight keeps working unchanged.
RECYCLING: dict[int, float] = {}
RECYCLING_LOCK = threading.Lock()
CLOSING: dict[int, float] = {}
CLOSING_LOCK = threading.Lock()

# Codex batches rapidly inserted characters before committing them to its composer.
# Enter in the same instant can finish that batch instead of submitting it, leaving
# the operator to press Enter a second time. Claude Code's boundary is longer
# (`CLAUDE_COMPOSER_SETTLE_S`); a shell or a Cursor pane is typed into with no pause.
CODEX_COMPOSER_SETTLE_S = 0.08


def tmux(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(tmux_argv(*args), capture_output=True, text=True, timeout=5)


def type_text(target: str, text: str) -> str:
    """Put `text` into a pane as data. Returns "" once it is there, or why it is not.

    tmux refuses a `send-keys` whose arguments exceed its message size (about 16 KB on
    3.4, `command too long`), and past the kernel's own argument limit tmux never starts.
    Either way nothing was typed, so the text goes again through a tmux buffer, which has
    neither limit. A caller that gets an error back must not press Enter: the prompt may
    not hold the text. (A0359, cites-as-live)
    """
    text = typeable(text)
    if not text:
        return ""
    try:
        typed = tmux("send-keys", "-t", target, *literal_text_args(text))
    except OSError as exc:
        if exc.errno != errno.E2BIG:
            return f"tmux did not run: {exc.strerror}"
    except subprocess.TimeoutExpired:
        return "tmux did not answer"
    else:
        if typed.returncode == 0:
            return ""
        refusal = typed.stderr.strip() or "send-keys refused the text"
        if "too long" not in refusal:
            return refusal
    return _paste_text(target, text)


def _paste_text(target: str, text: str) -> str:
    """`type_text` for a text too long for one tmux command: load it, paste it, wait.

    The paste is bracketed where the pane's program asked for that (`-p`) and keeps its
    newlines as typed text does (`-r`). The buffer has a name of its own, for the reason
    `_attach` gives, and is deleted whether or not the paste happened.
    """
    buf = f"thalamus-send-{uuid.uuid4().hex}"
    delivered = False
    try:
        # A file, readable by this user alone and gone when the block ends.
        with tempfile.NamedTemporaryFile(prefix="thalamus-send-") as f:
            f.write(text.encode())
            f.flush()
            loaded = tmux("load-buffer", "-b", buf, f.name)
        if loaded.returncode != 0:
            return loaded.stderr.strip() or "load-buffer refused the text"
        pasted = tmux("paste-buffer", "-p", "-r", "-d", "-b", buf, "-t", target)
        if pasted.returncode != 0:
            return pasted.stderr.strip() or "paste-buffer refused the text"
        delivered = True
    except OSError as exc:
        return f"the text could not be handed to tmux: {exc.strerror}"
    except subprocess.TimeoutExpired:
        return "tmux did not answer"
    finally:
        if not delivered:
            with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                tmux("delete-buffer", "-b", buf)
    time.sleep(PASTE_SETTLE_S)
    return ""


def _upload_path(path: str) -> Path | None:
    from thalamus_console import media as md
    return md.is_upload(path)


def _attach(target: str, files: list[Path], text: str, claude: bool) -> None:
    """Put attachments into a prompt after the operator's text, before the Enter.

    A picture's path goes in as a *bracketed paste*, which is what makes Claude Code
    attach it: measured on 2.1.332 (2026-11-28), the same path typed with `send-keys
    -l` stays text and the model never sees the picture, while `paste-buffer -p`
    replaces it with `[Image #N]` and the turn carries the image block. Anything else —
    a PDF, a video — is typed as a path: pasted or typed, a PDF's path stays text
    (measured the same day), and the session reads it when asked to. Other harnesses
    get the typed path for everything, since the paste behaviour was measured on Claude
    Code alone. (A0277, cites-as-live)
    """
    from thalamus_console import media as md

    pasted = False
    for n, path in enumerate(files):
        sep = " " if (text or n) else ""
        kind = md.kind_of(str(path))
        if claude and kind and kind[0] == "picture":
            if sep:
                tmux("send-keys", "-t", target, *literal_text_args(sep))
            # A named buffer, deleted by the paste (`-d`), so the operator's own tmux
            # paste buffer is never touched. The name is fresh per paste: every POST
            # runs on its own thread, and two sends sharing a name overwrite each
            # other's buffer before either pastes.
            buf = f"thalamus-attach-{uuid.uuid4().hex}"
            tmux("set-buffer", "-b", buf, "--", str(path))
            tmux("paste-buffer", "-p", "-d", "-b", buf, "-t", target)
            pasted = True
        else:
            # The trailing space keeps the path apart from whatever is typed after an
            # attachment staged without a submit. It is not what makes the Enter
            # submit: `submit_prompt` is.
            tmux("send-keys", "-t", target, *literal_text_args(sep + str(path) + " "))
    if pasted:
        time.sleep(PASTE_SETTLE_S)


def _tildify(path: str) -> str:
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


def window_path(cfg: Config, idx: int | None = None) -> str:
    """A window's cwd, by index.

    Falls back to the anchor's (the lowest index) when the index is unknown or
    unspecified — windows don't share one cwd, so anything reading "the project"
    has to say which window it means.
    """
    r = tmux("list-windows", "-t", cfg.session, "-F",
             "#{window_index}\t#{pane_current_path}")
    if r.returncode != 0:
        return ""
    paths: dict[int, str] = {}
    for line in r.stdout.splitlines():
        i, _, p = line.partition("\t")
        try:
            paths[int(i)] = p.strip()
        except ValueError:
            continue
    if not paths:
        return ""
    return paths.get(idx) or paths[min(paths)]


def parse_windows(raw: str, expected: dict[str, tuple[str, ...]] | None = None) -> list[dict]:
    """The tab-separated `list-windows` output, as the JSON the client consumes.

    Split out from the tmux call so the projection the frontend trusts blind is
    testable without a tmux server.

    The anchor — the lowest-indexed window — is the one on-demand spawn must never
    close: it is the console's reference cwd for roster sync and slash-command
    scanning, and it keeps the console from going empty. Lowest index is robust to
    tmux's base-index setting and can't be confused with a second window that
    happens to share the anchor's name, since new windows take higher indexes.
    """
    with RECYCLING_LOCK:
        recycling = dict(RECYCLING)
    with CLOSING_LOCK:
        closing = dict(CLOSING)
    out = []
    indexes: list[int] = []
    for line in raw.splitlines():
        parts = (line.split("\t") + [""] * 11)[:11]
        idx, name, active, cmd, width, height, dead, cwd, start, pane_id, pane_pid = parts
        try:
            index = int(idx)
        except ValueError:
            continue
        indexes.append(index)
        room = re.search(r"THALAMUS_ROOM=(\S+)", start)
        harness = window_harness(start)
        want = (expected or {}).get(harness)
        out.append({
            "index": index, "name": name,
            # The read view's join key. A window *index* renumbers when a window
            # closes and is shared by name/scope/cwd with its neighbours, so it
            # identifies a window only for as long as nobody touches the roster;
            # the pane id is stable for the window's life and survives the
            # respawn a recycle performs. pid is the fallback route's only input,
            # for sessions launched before the ledger recorded pane ids.
            "pane_id": pane_id,
            "pane_pid": int(pane_pid) if pane_pid.isdigit() else 0,
            "active": active == "1", "command": cmd,
            "width": int(width or 0), "height": int(height or 0),
            "dead": dead == "1",
            # The epoch second the operation started, or None. Truthy exactly when
            # the operation is in flight, so a reader asking only that is unaffected;
            # a reader that wants the duration subtracts. Nothing here computes an
            # elapsed number or a fraction: the deadline is knowable but the finish
            # is not, and a progress figure nobody can compute must not be drawn.
            "recycling": recycling.get(index), "closing": closing.get(index),
            # Scope alone doesn't identify a session: the same expert can be
            # spawned in several directories. cwd is what tells `architect in
            # thalamus` from `architect in some-other-repo`.
            "cwd": cwd, "cwd_label": os.path.basename(cwd.rstrip("/")) or cwd,
            "cwd_short": _tildify(cwd),
            # Which collaboration this window is in, read from the command it was
            # created with. The launcher puts the room in an `env` prefix on that
            # argv (so it survives the respawn a recycle runs), which makes the
            # start command the one field that cannot disagree with the process —
            # the window *name* stays the bare scope.
            "room": room.group(1) if room else "",
            # Which harness this window runs, from the same start command and for the
            # same reason: `pane_current_command` shows whatever is in the foreground,
            # so a window shelling out reads as `bash` for as long as that lasts.
            "harness": harness,
            # A plain terminal, opened from the sheet for typing shell commands from
            # the phone. Reduced here rather than left to the client, because it
            # changes what the lifecycle buttons *do*: a shell has no SessionEnd to
            # fire, so `/exit` at its prompt is a `command not found` and a close
            # that waits for one burns the whole grace budget before force-killing.
            # Both halves of the pair are required — the name alone would let a
            # window someone renamed by hand claim the fast paths.
            "shell": name == SHELL_WINDOW_NAME and not harness,
            # A launch flag rides the argv, and the argv is fixed when the window is
            # created — `respawn-window` re-executes the *creation* command. So a posture
            # change cannot reach a running session, and without this the divergence is
            # silent. The restart button already beside it is the fix.
            "policy_stale": bool(
                harness and want is not None
                and _posture_stale(harness, start.split(), want)
            ),
        })
    anchor_idx = min(indexes, default=None)
    for w in out:
        w["anchor"] = w["index"] == anchor_idx
    return out


def list_windows(cfg: Config) -> list[dict]:
    r = tmux("list-windows", "-t", cfg.session, "-F",
             "#{window_index}\t#{window_name}\t#{window_active}\t#{pane_current_command}"
             "\t#{window_width}\t#{window_height}\t#{pane_dead}\t#{pane_current_path}"
             "\t#{pane_start_command}\t#{pane_id}\t#{pane_pid}")
    return parse_windows(r.stdout, policy_expected()) if r.returncode == 0 else []


def read_skill_meta(skill_dir: str) -> tuple[str, str] | None:
    """Name + description from a SKILL.md frontmatter block. Best-effort."""
    path = os.path.join(skill_dir, "SKILL.md")
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            head = f.read(4096)
    except OSError:
        return None
    name = os.path.basename(skill_dir)
    desc = ""
    if head.startswith("---"):
        for line in head.splitlines()[1:]:
            if line.strip() == "---":
                break
            if line.startswith("name:"):
                name = line.split(":", 1)[1].strip()
            elif line.startswith("description:"):
                desc = line.split(":", 1)[1].strip().strip('"')
    return (name, desc)


def list_commands(cfg: Config, idx: int | None = None) -> list[dict]:
    """Slash commands a pinned session understands: CLI built-ins + user skills +
    the project skills of THAT window's cwd. Windows sit in different directories,
    so the hint strip is per-window, not global.

    A shell window gets none: `/clear` and `/model` are an agent's words, and a strip
    that offers them over a bash prompt is a list of commands that will all fail.
    """
    if idx is not None and any(w["index"] == idx and w["shell"]
                               for w in list_windows(cfg)):
        return []
    cmds = dict(BUILTIN_COMMANDS)
    project = window_path(cfg, idx)
    roots = [os.path.expanduser("~/.claude/skills")]
    if project:
        roots.append(os.path.join(project, ".claude", "skills"))
    for root in roots:
        if not os.path.isdir(root):
            continue
        for entry in sorted(os.listdir(root)):
            meta = read_skill_meta(os.path.join(root, entry))
            if meta:
                cmds[meta[0]] = meta[1]
    return [{"name": n, "description": (d[:140] + "…") if len(d) > 140 else d}
            for n, d in sorted(cmds.items())]


def alternate_screens(cfg: Config) -> set[int]:
    """Window indexes whose active pane is on the alternate screen.

    One call for the whole session rather than one per window: `/api/panes`
    captures every window on every poll, and a phone polls often.
    """
    r = tmux("list-windows", "-t", cfg.session, "-F",
             "#{window_index}\t#{alternate_on}")
    if r.returncode != 0:
        return set()
    out = set()
    for line in r.stdout.splitlines():
        i, _, alt = line.partition("\t")
        if i.strip().isdigit() and alt.strip() == "1":
            out.add(int(i.strip()))
    return out


def _observed(window: dict, session_id: str) -> dict:
    """`window` with `session_id` and what `attach_blocked` reads for it."""
    row = {**window, "session_id": session_id}
    try:
        attach_blocked([row])
    except Exception:  # noqa: BLE001 - a status read must never fail the read view
        row.update(observed=False, blocked=None, activity="")
    return row


def _window_working(window: dict, session_id: str) -> bool:
    """Whether session `session_id`, running in `window`, says it is busy or blocked
    on the operator.

    Read from its own descriptor through `attach_blocked`; a window whose status is out
    of reach is not called working, so a line never says "working" on no evidence.

    The session id is an argument because `attach_blocked` keys the descriptor on it
    and a `list_windows` row does not carry one: it is a ledger fact. The read view
    already holds the id `read_feed` resolved, so it is handed over rather than joined
    again, and a row without it would read as unobserved on every call.
    """
    row = _observed(window, session_id)
    dispatch = dispatch_module()
    busy = dispatch.BUSY_STATUS if dispatch is not None else None
    return bool(row.get("blocked")) or (busy is not None and row.get("activity") == busy)


def capture_styled(cfg: Config, idx: int) -> str:
    """One window's viewport with its SGR attributes kept (`-e`), for reading what
    only styling distinguishes on screen."""
    r = tmux("capture-pane", "-p", "-e", "-t", f"{cfg.session}:{idx}")
    return r.stdout if r.returncode == 0 else ""


def capture(cfg: Config, idx: int, scrollback: bool = False) -> str:
    """One window's screen, as text.

    `scrollback` is the whole of what a caller decides here, and it is decided by
    whether the pane is on the alternate screen — *not* by what is running in it.

    A pane that is NOT on the alternate screen is a scrolling terminal: a shell,
    or a window whose agent has exited back to a prompt. Its history is what it
    said, so `-S -1000` is the reading.

    A pane that IS on the alternate screen — every TUI, `claude` and `htop`
    alike — draws a viewport that owns the whole screen, and its history is a
    *different* buffer: whatever the terminal printed before the TUI started.
    tmux keeps that buffer and `-S` reads it, so asking for scrollback here
    prepends text the program never drew and cannot erase. Pre-launch permission
    warnings are the common case, and they outlive everything: the viewport
    scrolls under them, the TUI's own header scrolls out of it, and the warnings
    stay at the top of the console because they were never in the viewport to
    scroll. The viewport alone is the only honest answer.
    """
    args = ["capture-pane", "-p"]
    if scrollback:
        args += ["-S", "-1000"]
    r = tmux(*args, "-t", f"{cfg.session}:{idx}")
    return r.stdout if r.returncode == 0 else ""


_SGR = re.compile(r"\x1b\[([0-9;:]*)m")
_ESCAPE = re.compile(r"\x1b\[[0-9;:?]*[A-Za-z]")
PROMPT_GLYPH = "\u276f"   # ❯, Claude Code's input prompt


def _dim_runs(raw: str) -> tuple[str, bool]:
    """The text of `raw` with its escapes removed, and whether every non-blank
    character in it was drawn dim (SGR 2). Extended colour parameters (38/48/58 with
    5 or 2) are skipped so their numbers are not read as attributes."""
    dim, out, all_dim, pos = False, [], True, 0
    for m in _ESCAPE.finditer(raw):
        chunk = raw[pos:m.start()]
        out.append(chunk)
        if chunk.strip() and not dim:
            all_dim = False
        pos = m.end()
        sgr = _SGR.fullmatch(m.group(0))
        if not sgr:
            continue
        params = [p for p in sgr.group(1).replace(":", ";").split(";")] or [""]
        k = 0
        while k < len(params):
            p = params[k]
            if p in ("", "0"):
                dim = False
            elif p == "2":
                dim = True
            elif p == "22":
                dim = False
            elif p in ("38", "48", "58"):
                k += 2 if k + 1 < len(params) and params[k + 1] == "5" else 4
            k += 1
    chunk = raw[pos:]
    out.append(chunk)
    if chunk.strip() and not dim:
        all_dim = False
    return "".join(out), all_dim


def prompt_suggestion(screen: str) -> str:
    """The suggested next prompt a Claude Code pane shows in its empty input, or "".

    Claude Code draws it greyed out after the `❯` prompt (A0279, cites-as-live), and
    neither the transcript nor the session descriptor carried it on this box, so it is
    read off the screen, and read strictly: everything after the glyph must be dim. Text the operator has
    typed is drawn at normal intensity, and one such character means the input holds
    a draft, not a suggestion. A suggestion too long for its row is clipped there and
    ends in "…" (A0287, cites-as-live), so what this returns can be cut short;
    `take_suggestion` gets the whole text. Wholly dim rows below the glyph's row are joined on, though 2.1.332
    drew none (2026-11-30). `screen` is a capture taken with `-e`, so the attributes
    survive.
    """
    lines = screen.split("\n")
    at = None
    for i in range(len(lines) - 1, -1, -1):
        text, _ = _dim_runs(lines[i])
        if text.lstrip().startswith(PROMPT_GLYPH):
            at = i
            break
    if at is None:
        return ""
    raw = lines[at]
    cut = raw.index(PROMPT_GLYPH) + len(PROMPT_GLYPH)
    text, all_dim = _dim_runs(raw[cut:])
    if not all_dim or not text.strip():
        return ""
    parts = [text]
    for raw in lines[at + 1:]:
        more, more_dim = _dim_runs(raw)
        if not more.strip() or not more_dim or set(more.strip()) <= set("─━-"):
            break
        parts.append(more)
    return " ".join(" ".join(parts).replace("\u00a0", " ").split())


def prompt_input(screen: str) -> str:
    """The text a Claude Code pane's input holds, or "" when it is empty or holds only
    a suggestion.

    Typed or placed text is drawn at normal intensity after the `\u276f` glyph and wraps
    onto indented rows below it, down to the input's lower border; the rows are joined
    with single spaces. `screen` is a capture taken with `-e`.
    """
    lines = screen.split("\n")
    at = next((i for i in range(len(lines) - 1, -1, -1)
               if _dim_runs(lines[i])[0].lstrip().startswith(PROMPT_GLYPH)), None)
    if at is None:
        return ""
    raw = lines[at]
    text, all_dim = _dim_runs(raw[raw.index(PROMPT_GLYPH) + len(PROMPT_GLYPH):])
    if all_dim or not text.strip():
        return ""
    parts = [text]
    for raw in lines[at + 1:]:
        more, _ = _dim_runs(raw)
        if not more.strip() or set(more.strip()) <= set("\u2500\u2501-"):
            break
        parts.append(more)
    return " ".join(" ".join(parts).replace("\u00a0", " ").split())


# How long the input gets to show what Tab placed, and to empty after the clear.
# Tab filled it within 40 ms on 2.1.332 (2026-11-30); the margin is for a loaded box.
TAKE_SETTLE_S = 1.0
# Backspaces sent beyond the text's length, for whitespace the join above collapsed.
# Extra ones on an empty input change nothing on screen (measured the same day).
TAKE_CLEAR_SPARE = 8


def take_suggestion(cfg: Config, idx: int, target: str,
                    win: dict | None) -> tuple[int, dict]:
    """The whole suggestion a Claude Code pane shows, with the pane's input left empty.

    The text `prompt_suggestion` reads can be cut short: Claude Code clips a suggestion
    to one row and ends it with "\u2026". Tab places the whole suggestion in the input
    (A0287, cites-as-live), so this presses Tab, reads the input back with
    `prompt_input`, and deletes it again with Backspace, which empties a wrapped input
    where Ctrl-U clears only the row the cursor is on. The text goes back to the
    operator's composer and is sent from there like anything typed; the clear is what
    keeps it from arriving twice. Refused when the input shows no suggestion, since
    Tab on anything else is not a take, and when the clear does not empty the input,
    so the composer is never filled while the pane still holds the same text.
    """
    # The same test `/api/read` applies before it offers a suggestion at all.
    if not win or (win.get("harness") or "claude") != "claude":
        return 400, {"error": "only a Claude Code window shows a suggestion"}
    if not prompt_suggestion(capture_styled(cfg, idx)):
        return 409, {"error": "the session shows no suggestion"}
    tmux("send-keys", "-t", target, "Tab")
    text = _settled(lambda: prompt_input(capture_styled(cfg, idx)), bool)
    if not text:
        return 409, {"error": "Tab did not place the suggestion"}
    tmux("send-keys", "-N", str(len(text) + TAKE_CLEAR_SPARE), "-t", target, "BSpace")
    if _settled(lambda: prompt_input(capture_styled(cfg, idx)), lambda s: not s):
        return 409, {"error": "the session's input did not clear"}
    return 200, {"text": text}


def _settled(read, done):
    """`read()` polled until `done` holds of it or TAKE_SETTLE_S passes; the last read."""
    deadline = time.monotonic() + TAKE_SETTLE_S
    value = read()
    while not done(value) and time.monotonic() < deadline:
        time.sleep(0.05)
        value = read()
    return value


# How long a Claude Code pane gets to read the typed text before the Enter is sent.
# Measured on 2.1.358, 2026-12-24, with the process stopped 0.15 s at a time: 0.08 s left
# 4 of 8 sends unsubmitted, 0.3 s none.
CLAUDE_COMPOSER_SETTLE_S = 0.3
# How much of the end of a sent text is looked for in the input, whitespace aside. A tall
# input shows only its last rows, so the whole text cannot be required.
SENT_TAIL = 40
_RULE = "\u2500" * 3
# What the input draws for a long paste or an attached picture, whitespace removed.
_PLACEHOLDER = re.compile(r"\[(?:Pastedtext|Image)#\d+[^\]]*\]$")


def input_box(screen: str) -> str | None:
    """What a Claude Code pane's input holds, whitespace removed, or None when no input is
    drawn. An empty input, or one showing only a dim suggestion, holds "".

    Stricter than `prompt_input`, because `submit_prompt` presses Enter on the answer.
    The last `\u276f` on a screen can be the highlighted option of a permission prompt or
    the transcript's copy of a message just sent. The input alone has a `\u2500` rule on
    the row above its text and another on the row below; its first row starts with the
    glyph (`!` in shell mode), or the rule above says `\u2191 N more` when the input is too
    tall to show its start. `screen` is a capture taken with `-e`.
    """
    lines = screen.split("\n")
    drawn = [_dim_runs(line)[0] for line in lines]
    rules = [i for i, text in enumerate(drawn) if text.startswith(_RULE)]
    if len(rules) < 2:
        return None
    top, bottom = rules[-2:]
    held = lines[top + 1:bottom]
    if not held:
        return None
    if drawn[top + 1].startswith(PROMPT_GLYPH):
        # The glyph is not dim, so it goes before asking whether the text is.
        held[0] = held[0].partition(PROMPT_GLYPH)[2]
    elif not drawn[top + 1].startswith("!") and "\u2191" not in drawn[top]:
        return None
    rows = [_dim_runs(row) for row in held]
    if all(dim for _, dim in rows):
        return ""
    return "".join("".join(text for text, _ in rows).split())


_TYPING: dict[str, threading.Lock] = {}
_TYPING_LOCK = threading.Lock()


def typing_into(target: str) -> threading.Lock:
    """The lock held from a message's first key to its last Enter, one per window.

    A message waits between its text and its Enter, and requests are served on threads:
    without this, a second message sent inside that wait is typed onto the end of the
    first and both go in as one (A0366, cites-as-live). `/api/key` does not take it, so
    Ctrl-C and Escape never wait for a send.
    """
    with _TYPING_LOCK:
        return _TYPING.setdefault(target, threading.Lock())


def submit_prompt(cfg: Config, idx: int, target: str, typed: str) -> bool:
    """Press Enter on text just typed into a Claude Code pane, and say whether the text
    left the input.

    Claude Code takes a long enough read as a paste, and an Enter inside a paste is a
    newline: when the typed text and the Enter arrive in one read, the message stays in
    the input unsubmitted (A0363, cites-as-live). So the Enter waits
    `CLAUDE_COMPOSER_SETTLE_S`, and the input is then read back. A second Enter is sent
    only while the input still holds the end of `typed`, or the placeholder Claude Code
    draws for a long paste or a picture. A pane showing no input (a permission prompt, a
    picker) gets the one Enter and no more, because there a second would answer whatever
    came next (A0362, cites-as-live).
    """
    tail = "".join(typeable(typed).split())[-SENT_TAIL:]

    def read() -> str | None:
        return input_box(capture_styled(cfg, idx))

    def holds(box: str | None) -> bool:
        return bool(box and tail and (box.endswith(tail) or _PLACEHOLDER.search(box)))

    time.sleep(CLAUDE_COMPOSER_SETTLE_S)
    before = read()
    tmux("send-keys", "-t", target, "Enter")
    if before is None:
        return True
    # An input that has not drawn the text yet belongs to a pane slower than the settle,
    # which is the one that keeps the message: an empty input there is not an answer.
    if not holds(before) and not holds(_settled(read, holds)):
        return True
    if not holds(_settled(read, lambda box: not holds(box))):
        return True
    tmux("send-keys", "-t", target, "Enter")
    return not holds(_settled(read, lambda box: not holds(box)))


def screen_rev(text: str) -> str:
    """An opaque change token for one window's screen.

    The only promise is the one the rail's pulse needs: the value differs when
    the pane text differs, and holds when it holds. Nothing about its format is
    promised, so the client compares it to the previous poll's for equality and
    never parses it — a hash, a byte count and a counter are all valid answers,
    and swapping one for another must not be a client change.

    Derived from the capture the poll already holds, so it costs a digest over
    text that has been read anyway, not a second trip to tmux. A failed capture
    is the empty string, which is a stable token: no text is not a change.
    """
    return hashlib.blake2b(text.encode("utf-8", "surrogatepass"),
                           digest_size=8).hexdigest()


# ---- Admin actions ----


def recycle_window(cfg: Config, idx: int, shell: bool = False) -> None:
    """Restart the pinned claude process in a window — the MCP/hook re-arm.

    The MCP server arms per *process*, so a server or env
    change needs a fresh agent; a hook edit reaches a running Claude Code window
    without one (A0257, cites-as-live). Graceful path: `remain-on-exit on` (the window
    survives the exit), Escape + C-u (dismiss any dialog, clear the composer),
    `/exit` (fires SessionEnd — a command on both harnesses), wait for pane death,
    then `tmux respawn-window` — which re-runs the window's CREATION command
    (`claude --agent thalamus-<scope>`, or `env THALAMUS_SCOPE=<scope> agent` for a
    Cursor window; either way the pin rides that argv).

    What survives that is the ARGV, not the environment. `-e` on `new-window` sets
    only the initial process env and is never stored in the session env, so a
    respawn re-executes the creation command with those variables gone (measured,
    tmux 3.4; `new-session -e` does survive, because that one populates the session
    env). The pin is unaffected because it rides the argv — `--agent
    thalamus-<scope>` — and `resolve_pin` prefers the picked agent over
    THALAMUS_SCOPE anyway. Anything whose only channel is `-e` is lost here, which
    is why `pin` wraps a room member's command in an `env` prefix rather than
    trusting `-e`.

    If the session won't die within the grace budget, force with
    `respawn-window -k`, which skips distillation. Runs in a background thread.
    """
    # Identify the session while it is still alive; after the respawn the pane holds
    # a different one and there is nothing left to name. The window id is captured
    # for the same reason and one more: every command below outlives the index, and
    # an index freed here is handed to the next window that opens.
    who = _pinned_session(cfg, idx)
    wid = _window_id(cfg, idx)
    target = wid or f"{cfg.session}:{idx}"
    try:
        if shell:
            # Nothing to distil and no command to quit, so the graceful half of this
            # function has nothing to do: `respawn-window -k` kills the shell and
            # re-runs the window's creation command, which for a shell window is no
            # command at all — tmux starts a fresh login shell in the same directory
            # (measured, tmux 3.4). No forced-kill record: that record means "SessionEnd
            # never ran", and here there was never one to run.
            tmux("respawn-window", "-k", "-t", target)
            return
        tmux("set", "-w", "-t", target, "remain-on-exit", "on")
        tmux("send-keys", "-t", target, "Escape")
        time.sleep(0.3)
        tmux("send-keys", "-t", target, "C-u")
        tmux("send-keys", "-t", target, "-l", "/exit")
        tmux("send-keys", "-t", target, "Enter")
        deadline = time.time() + RECYCLE_GRACE_S
        dead = False
        while time.time() < deadline:
            if _window_gone(cfg, wid):
                return  # window vanished entirely; roster sync recreates it
            r = tmux("display", "-p", "-t", target, "#{pane_dead}")
            if r.stdout.strip() == "1":
                dead = True
                break
            time.sleep(1)
        if not dead:
            # Forced: SessionEnd never ran, so this session's distillation never
            # started and the window is about to come back looking healthy.
            _record_forced_kill(who, "recycle")
        tmux("respawn-window", *([] if dead else ["-k"]), "-t", target)
        tmux("set", "-w", "-u", "-t", target, "remain-on-exit")
    finally:
        with RECYCLING_LOCK:
            RECYCLING.pop(idx, None)


def close_window(cfg: Config, idx: int, shell: bool = False) -> None:
    """Graceful close: `/exit` fires SessionEnd, then the agent exits. Force
    `kill-window` only if it outlives the grace budget — that path skips SessionEnd,
    the same tradeoff as a recycle timeout.

    **A finished agent shows up as one of two different things, and the loop below has
    to ask both questions.** With `remain-on-exit` off, tmux removes the window when
    the pane exits, so the window leaves `list-windows` and `_window_gone` sees it.
    With it on, the pane exits and the window stays behind as a corpse — still
    enumerated, `#{pane_dead}` 1 — so `_window_gone` never fires. That setting is not
    exotic: `docs/console.md` instructs turning it on globally
    (`set -wg remain-on-exit on`) to diagnose a spawn that never execed, and never
    instructs turning it back off, and `recycle_window` sets it per-window on a path
    that does not unset it if it raises. `recycle_window` polls both. A loop here that
    polled only `_window_gone` would burn the whole budget on a session that ran
    `/exit`, fired SessionEnd and distilled normally, and then write a forced-kill
    record — whose entire meaning is "SessionEnd never ran, nothing will ever distil
    this session" — about a session that did (issue #151).

    The corpse is left where it is rather than killed. The operator who turned
    `remain-on-exit` on did it to read dead panes, and a close that removed the pane
    it was set to preserve would defeat the setting it is running under; the window
    list reports it as `dead` (:891) either way.

    `/exit` is a command on both harnesses (measured on Cursor 2026.08.11-e8db854),
    so this path is harness-neutral — but what SessionEnd *does* is not. Claude Code
    distills there; Cursor's hook only logs a pointer, because Cursor is not
    documented to flush its transcript first, and the sweep distills later
    (`harness/cursor_transcripts.py`). So a forced close costs a Claude Code session
    its distillation and costs a Cursor session only its ledger row, which the pin
    ledger then covers for scope."""
    who = _pinned_session(cfg, idx)
    wid = _window_id(cfg, idx)
    target = wid or f"{cfg.session}:{idx}"
    try:
        if shell:
            # Closing a terminal is `kill-window`, and it is instant. The grace budget
            # below exists to let SessionEnd distil; a shell has no SessionEnd, so
            # waiting four minutes for a prompt to answer a word it does not know
            # would be the whole cost of the wait and none of the benefit.
            tmux("kill-window", "-t", target)
            return
        tmux("send-keys", "-t", target, "Escape")
        time.sleep(0.3)
        tmux("send-keys", "-t", target, "C-u")
        tmux("send-keys", "-t", target, "-l", "/exit")
        tmux("send-keys", "-t", target, "Enter")
        deadline = time.time() + RECYCLE_GRACE_S
        while time.time() < deadline:
            if _window_gone(cfg, wid):
                return  # window already gone: claude exited and tmux closed it
            r = tmux("display", "-p", "-t", target, "#{pane_dead}")
            if r.stdout.strip() == "1":
                return  # the agent exited; remain-on-exit is keeping the corpse
            time.sleep(1)
        # Hung past the grace budget. The kill skips SessionEnd, so nothing will
        # ever write a distillation log for this session — and a scan over logs
        # cannot report a log that was never created.
        _record_forced_kill(who, "close")
        tmux("kill-window", "-t", target)
    finally:
        with CLOSING_LOCK:
            CLOSING.pop(idx, None)


def _run_capturing(fn, *args, **kwargs) -> tuple[bool, str, Exception | None]:
    """Call a `harness.pin` entry point and hand its console output to the client.

    pin's launchers report by printing and by raising, and the operator is holding
    a phone — both halves have to reach the admin log or a failed spawn reads as
    nothing happening at all. The exception comes back alongside its message so a
    caller can tell *which* failure it was without reading the prose.
    """
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            fn(*args, **kwargs)
    except Exception as e:  # noqa: BLE001 — the message is the product here
        return False, (buf.getvalue() + f"\n{type(e).__name__}: {e}").strip(), e
    return True, buf.getvalue().strip() or "done.", None


def roster_sync(cfg: Config) -> tuple[bool, str]:
    """Recreate the session and its `main` anchor if either is gone (e.g. the anchor
    after an uncaught exit). Idempotent, so a running anchor is left alone.

    `windows.ensure_anchor` is roomless by construction and holds the window it opens
    to its settle deadline, so a window that was created and died reports here as a
    failure rather than as a sync that worked and produced nothing — the state in
    which the client draws its no-session screen and tells the operator to run the
    sync they just ran.
    """
    windows = windows_module()
    if windows is None:
        return False, EXPERTS_UNAVAILABLE
    ok, output, error = _run_capturing(windows.ensure_anchor, cfg.project_root,
                                       session=cfg.session)
    if isinstance(error, windows.WindowDied):
        return False, "\n\n".join(x for x in (output, SPAWN_FAILED_HINT) if x)
    return ok, output


def do_spawn(cfg: Config, scope: str, directory: Path, room: str = "",
             harness: str = "claude", extra_env: dict[str, str] | None = None,
             kickoff: str = "") -> tuple[bool, str]:
    """Open one on-demand pinned window. `console/windows.py` owns the mechanics: derived
    agent write, detached create, window-size pin, room provisioning.

    `room` is always passed explicitly, never left to the environment: this server
    is a long-lived process, and letting it fall through to `resolve_room()` would
    put every spawn in whatever room the *server* happened to be started in.

    A clean return from `tmux new-window` is NOT evidence that a window exists, so
    `windows.spawn` holds the new window to its harness's settle deadline and raises
    `windows.WindowDied` if it does not survive. Measured 2026-08-08: with `claude` off
    the server's PATH every spawn answered `{"ok": true}` and produced nothing, which
    reads on the phone as a button that does nothing. Only a death is a failure here
    — a window that is still alive at the deadline is reported started, and one that
    dies after it is visible only in the window list.
    """
    windows = windows_module()
    if windows is None:
        return False, EXPERTS_UNAVAILABLE
    with SPAWN_LOCK:
        ok, output, error = _run_capturing(windows.spawn, scope, directory,
                                           session=cfg.session, room=room,
                                           harness=harness, extra_env=extra_env,
                                           kickoff=kickoff)
        if ok:
            return True, output
        # The PATH hint belongs to exactly one failure. A window that died is
        # overwhelmingly a window whose command could not be executed; a scope that
        # does not exist or a directory that is not one has already said so itself.
        if isinstance(error, windows.WindowDied):
            return False, "\n\n".join(x for x in (output, SPAWN_FAILED_HINT) if x)
        return False, output


def open_shell(cfg: Config, directory: Path) -> tuple[bool, str]:
    """Open one plain-shell window — a terminal, not a session.

    The whole point is what this does *not* do. No harness, no scope, no persona, no
    room, no pin ledger row: the window is created with no command at all, so tmux
    starts the operator's login shell, and `pane_start_command` stays empty — which is
    what keeps `harness_of` from reading it as an agent and every downstream reader
    from treating it as one. It needs nothing from the expert layer either, so a
    console running as a bare tmux bridge (no package importable) can still open one.

    A clean return from `new-window` is not evidence a shell is running, for the same
    reason it is not evidence of an agent: tmux reports success once it has forked. A
    shell whose window has already vanished is the phone's worst failure — a button
    that does nothing — so the window is confirmed to still exist before this reports
    success.
    """
    if tmux("has-session", "-t", cfg.session).returncode != 0:
        return False, NO_ROSTER_SESSION
    r = tmux("new-window", "-d", "-t", f"{cfg.session}:", "-P", "-F", "#{window_id}",
             "-n", SHELL_WINDOW_NAME, "-c", str(directory))
    if r.returncode != 0:
        return False, (r.stderr or r.stdout).strip() or "tmux would not open the window"
    wid = r.stdout.strip()
    # Long enough for a shell that cannot exec to be gone, short enough that the sheet
    # still feels like a button. With `remain-on-exit` off (the default) such a window
    # leaves no corpse to read, so its absence is the only report there is.
    time.sleep(0.4)
    if _window_gone(cfg, wid):
        return False, ("the shell exited immediately. Check that this box's login "
                       "shell starts cleanly in " + str(directory) + ".")
    return True, f"Opened a shell in {directory}"


def known_scopes() -> list[str]:
    """Spawnable scopes: `main` plus every expert manifest in the checkout.

    Empty without the package — the client hides the spawn sheet rather than
    offering a picker whose every choice would fail.
    """
    if not has_experts():
        return []
    from thalamus.contract.manifest import available_scopes
    from thalamus.contract.ontology import MAIN_SCOPE
    return [MAIN_SCOPE, *available_scopes()]


def spawn_harnesses() -> list[dict]:
    """The harnesses a window can be pinned on, and what a pin means on each.

    `persona` is the difference the operator is picking between, not a detail: a
    Claude Code pin fuses persona, MCP arming and routing onto `--agent` and a codex
    pin carries the first two on `--profile`, while a Cursor pin routes and is bounded
    with no carrier for a charter at all (`harness/launcher.py`). Offering all three as
    the same object would make the sheet claim the last is something it is not, so the
    flag rides the payload and the client says so at the point of choosing.

    First entry is the default the endpoint falls back to. Empty without the
    package, like every other expert-layer option — the client then offers the one
    harness it can name rather than a picker whose choices it cannot check.
    """
    if not has_experts():
        return []
    from thalamus.harness.launcher import LAUNCH_SHAPES
    return [{"harness": s.harness, "persona": s.persona_flag is not None}
            for s in LAUNCH_SHAPES.values()]


def launch_policy_view() -> list[dict]:
    """Every harness's postures and current selection, for the gear panel.

    Empty without the package, like every other expert-layer option: a panel that
    cannot read the registry must offer nothing rather than a control whose effect it
    cannot name.
    """
    if not has_experts():
        return []
    from thalamus.harness.launch_policy import describe
    from thalamus.harness.launcher import LAUNCH_SHAPES
    return [
        {"harness": harness, "capabilities": describe(harness)}
        for harness in LAUNCH_SHAPES
        # A harness with nothing configurable is omitted rather than rendered as an
        # empty card, which would read as "no posture" instead of "no choice here".
        if describe(harness)
    ]


def policy_expected() -> dict[str, tuple[str, ...]]:
    """What the *current* policy would contribute to a launch, per harness.

    Asked of the launcher rather than re-derived here, so the staleness badge and the
    next launch cannot disagree about what the posture is.
    """
    if not has_experts():
        return {}
    from thalamus.harness.launch_policy import effective
    from thalamus.harness.launcher import LAUNCH_SHAPES, capability_argv
    return {h: tuple(capability_argv(h, effective(h))) for h in LAUNCH_SHAPES}


_extractor_policy_cache: object = _PIN_UNSET


def extractor_policy_module():
    """`thalamus.harness.extractor_policy`, or None when the package is absent.

    Deliberately *not* behind `has_experts()`, unlike the launch-posture panel. That
    one reads the expert launch registry and has nothing to say without it; this one
    reads `harness/agents.py`, which is core — a console on a box with no roster still
    distills, and the CLI that pays for the pass is still worth choosing.
    """
    global _extractor_policy_cache
    if _extractor_policy_cache is _PIN_UNSET:
        try:
            from thalamus.harness import extractor_policy
        except Exception:  # noqa: BLE001 — any import failure means "not available"
            _extractor_policy_cache = None
        else:
            _extractor_policy_cache = extractor_policy
    return _extractor_policy_cache


def extractor_policy_view() -> list[dict]:
    """Every extraction pass, which CLI and model runs it, and what the alternatives cost.

    A list rather than one object because the passes are two independent budgets — a
    payload carrying only the one the operator last asked about would let the panel
    render a stale card for the other.
    """
    module = extractor_policy_module()
    return module.describe_all() if module else []


# Reading a harness off a start command is the control plane's own question, and it is
# now dispatch's too — a Cursor room member is addressed by the pane its start command
# created. It lives with the rest of that reading in `console/panes.py`; re-exported
# here because this module's callers and its tests know it by this name.
HARNESS_BINARIES = panes.HARNESS_BINARIES
window_harness = panes.harness_of


def _posture_ladders() -> dict[str, tuple[tuple[str, ...], ...]]:
    """Every rung's argv, per harness, from the launcher's own capability table."""
    try:
        from thalamus.harness.launcher import LAUNCH_SHAPES
    except Exception:  # noqa: BLE001 — no launcher, no ladder to read a window against
        return {}
    return {h: tuple(tuple(o.argv) for c in shape.capabilities for o in c.options)
            for h, shape in LAUNCH_SHAPES.items()}


def _posture_stale(harness: str, tokens: list[str], want: tuple[str, ...]) -> bool:
    """Was this window started at a posture rung other than the one now wanted?

    The rung is read off the start command: the longest rung whose argv appears there
    as a contiguous run. Asking only "is the wanted argv present?" is not enough. The
    strictest rung of every ladder passes no flag, so its empty argv is contained in
    every start command, and a window launched looser than a posture since tightened
    to it would never be flagged; on codex, whose `auto` argv extends
    `workspace-write`'s, the same question misses a tightening between those two. A
    harness with no ladder falls back to that question, since there is nothing else to
    read.
    """
    ladder = _posture_ladders().get(harness)
    if not ladder:
        return not _contains_run(tokens, want)
    launched = max((argv for argv in ladder if _contains_run(tokens, argv)), key=len,
                   default=())
    return launched != want


def _contains_run(tokens: list[str], want: tuple[str, ...]) -> bool:
    """Does `want` appear as a contiguous run in `tokens`?

    Contiguous rather than "every token present": `--permission-mode` and `auto` both
    appearing somewhere does not mean they appear together, and a flag paired with the
    wrong value is exactly the drift worth catching.
    """
    if not want:
        return True
    span = len(want)
    return any(tuple(tokens[i:i + span]) == want for i in range(len(tokens) - span + 1))


# Stars set from the picker. Beside the extractor policy's store under the same
# root, and the same shape: a version and the fact, nothing derived.
FAVORITES_STORE = Path.home() / ".thalamus" / "console" / "favorites.json"
FAVORITES_VERSION = 1
# Serialises `set_favorite`. In-process is enough: the console is the store's only writer.
FAVORITES_LOCK = threading.Lock()


class NoFavoritesStore(RuntimeError):
    """A star was toggled on a Config that names no store to keep it in."""


def effective_favorites(cfg: Config) -> list[str]:
    """The starred directories, as resolved paths: the store when it exists, else
    the `--dir` seed. The store is whole rather than merged with the seed — a merge
    would make an unstarred `--dir` reappear on every restart, which is the one
    thing a star toggled from the phone has to survive.

    A Config that names no store reads the seed and nothing else, which is what
    keeps two Configs in one process from sharing one starred list
    (A0151, cites-as-live)."""
    paths = None
    if cfg.favorites_store:
        try:
            raw = json.loads(Path(cfg.favorites_store).read_text())
            paths = raw.get("paths") if isinstance(raw, dict) else None
        except (OSError, ValueError):
            paths = None
    if not isinstance(paths, list):
        paths = [str(p) for p in cfg.favorites]
    return [os.path.realpath(os.path.expanduser(str(p))) for p in paths
            if isinstance(p, str)]


def set_favorite(cfg: Config, path: str, favorite: bool) -> None:
    """Star or unstar one directory and persist the whole list. Written whole and
    replaced, so a poll that reads mid-write sees the old file, never half of one.

    Raises `NoFavoritesStore` when the Config names none. Picking a path here would
    be picking one on this machine, which is the caller's to name.
    """
    if not cfg.favorites_store:
        raise NoFavoritesStore(
            "this console has no favorites store, so a star cannot be kept — "
            "start it with `thalamus console`, which names one")
    real = os.path.realpath(path)
    store = Path(cfg.favorites_store)
    # One writer at a time, and a temp name no other writer shares: the server runs
    # each POST on its own thread, and two unlocked read-edit-replace passes each
    # write back what they read, so one star is acknowledged and then lost.
    with FAVORITES_LOCK:
        current = [p for p in effective_favorites(cfg) if p != real]
        if favorite:
            current.append(real)
        store.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=store.parent, prefix=f".{store.name}.",
                                   suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as handle:
                handle.write(json.dumps({"version": FAVORITES_VERSION,
                                         "paths": current}, indent=2) + "\n")
            os.replace(tmp, store)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


def spawn_dirs(cfg: Config) -> tuple[list[dict], set[str]]:
    """The directory picker: favorites first, then git repos one level under each
    scan root. Deduped by resolved path; the label defaults to the basename.

    Returns (dirs, allowed) — `allowed` is the whitelist a spawn request must fall
    inside, so the client can never spawn an arbitrary path. A star is toggled on
    that same list, so a directory reaches the store only by being offered first;
    unstarring one that sits under no scan root drops it from the picker, and the
    way back is `--dir`.
    """
    seen: set[str] = set()
    dirs: list[dict] = []

    def add(path: Path | str, favorite: bool) -> None:
        real = os.path.realpath(os.path.expanduser(str(path)))
        if real in seen or not os.path.isdir(real):
            return
        seen.add(real)
        dirs.append({"label": os.path.basename(real) or real,
                     "path": real, "favorite": favorite})

    for fav in effective_favorites(cfg):
        add(fav, True)
    for root in cfg.scan_roots:
        try:
            entries = sorted(os.listdir(root))
        except OSError:
            continue
        for entry in entries:
            p = Path(root) / entry
            if (p / ".git").exists():
                add(p, False)
    return dirs, seen


# ---- Service management: two supervisors, one vocabulary ----
#
# The console drives the units it was given (`--service`) through whatever
# supervises processes on this box — systemd on Linux, launchd on macOS. The
# translation happens *here*. The sheet renders `active` as a good row and every
# other word as a bad one, so a client that had to know which supervisor produced a
# word would be a second policy about one fact; launchd's answers are reduced into
# systemd's vocabulary on the way out, and the client is unchanged by this file.

# What the Services section reports on a host with no supervisor the console can
# drive. Reachable only with `--service`, since nothing named means no section at
# all — so this reads as a status rather than as the section having failed to load.
NO_SUPERVISOR = "no service manager"

NO_SUPERVISOR_DETAIL = (
    "this host has no service manager the console can drive — no `systemd-run` on "
    "Linux, no `launchctl` on macOS. Start `--service` units by whatever supervises "
    "them here."
)


def service_manager() -> str:
    """Which supervisor drives `--service` units: `"launchd"` or `"systemd"`.

    Keyed on the platform, not on which binary is on PATH. A Linux container without
    systemd is not a launchd box — it is a box whose restarts refuse — and that
    refusal already has a route: every call below reports an absent binary as
    `FileNotFoundError`, which is one answer for all the ways a supervisor can be
    missing.
    """
    return "launchd" if sys.platform == "darwin" else "systemd"


def _launchd_state(unit: str) -> str:
    """One launchd job's state, in systemd's words.

    `launchctl list <label>` answers in the caller's own domain — the domain the
    documented LaunchAgent is loaded into — and prints a job dictionary whose two
    load-bearing keys are `PID`, present only while it runs, and `LastExitStatus`.
    A loaded job that is not running either stopped cleanly or died, which are
    `inactive` and `failed` to a reader of the sheet, and nothing on this side tells
    them apart but that exit status.

    A label the domain does not carry is `not loaded`, deliberately not `inactive`:
    `--service` names a job the operator claims exists, so a label with no job behind
    it is a configuration mistake, and `inactive` would spell it as an ordinary
    stopped service. That verdict is read off the refusal rather than assumed from a
    non-zero exit, because `list` is a legacy subcommand: the day it stops existing,
    every managed job would otherwise be reported as a label naming nothing, which is
    a confident wrong answer where `unknown` is the true one.
    """
    r = subprocess.run(["launchctl", "list", unit], capture_output=True, text=True)
    if r.returncode != 0:
        refusal = (r.stderr + r.stdout).lower()
        return "not loaded" if "could not find" in refusal else "unknown"
    if re.search(r'^\s*"PID"\s*=\s*\d+;', r.stdout, re.M):
        return "active"
    exited = re.search(r'^\s*"LastExitStatus"\s*=\s*(-?\d+);', r.stdout, re.M)
    return "failed" if exited and exited.group(1) != "0" else "inactive"


def service_status(cfg: Config) -> list[dict]:
    launchd = service_manager() == "launchd"
    out = []
    for unit in cfg.services:
        try:
            if launchd:
                state = _launchd_state(unit)
            else:
                r = subprocess.run(["systemctl", "--user", "is-active", unit],
                                   capture_output=True, text=True)
                state = r.stdout.strip() or "unknown"
        except FileNotFoundError:
            out.append({"unit": unit, "state": NO_SUPERVISOR})
            continue
        out.append({"unit": unit, "state": state})
    return out


def service_restart(unit: str) -> str | None:
    """Restart a managed unit. Returns an error sentence, or None on success."""
    try:
        if service_manager() == "launchd":
            # `kickstart -k` hands launchd the kill and the start, so the work
            # outlives this process — the property `systemd-run` buys on the other
            # platform, where the transient unit escapes the cgroup of the service
            # being restarted. `start_new_session` is the rest of it: the unit being
            # restarted is usually the one serving this request, and a client left in
            # the dying job's process group can be signalled along with it before the
            # request reaches launchd. `gui/<uid>` is the domain a LaunchAgent in
            # `~/Library/LaunchAgents` loads into, which is what docs/console.md
            # tells the operator to write.
            subprocess.Popen(
                ["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{unit}"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True)
        else:
            # systemd-run: the transient unit escapes this service's cgroup, so the
            # restart survives even when the unit being restarted is the one serving
            # this request.
            subprocess.run(["systemd-run", "--user", "--collect", "--",
                            "systemctl", "--user", "restart", unit],
                           capture_output=True, text=True)
    except FileNotFoundError:
        return NO_SUPERVISOR_DETAIL
    return None


CGROUP_PATH = Path("/proc/self/cgroup")


def _self_launchd_label() -> str | None:
    """The launchd job this process runs under, read from its own environment.

    launchd stamps `XPC_SERVICE_NAME` with the job's label on every process it
    starts. Two answers are refused, for the reason the cgroup side refuses a
    `.scope` leaf: a console started from a shell inherits the *terminal's* XPC
    name — an `application.` label — and restarting that closes the terminal the
    operator is sitting in, while `0` is what launchd leaves on a process it did not
    start as a job at all.
    """
    label = os.environ.get("XPC_SERVICE_NAME", "").strip()
    if not label or label == "0" or label.startswith("application."):
        return None
    return label


def self_unit() -> str | None:
    """The unit this process is running under, or None.

    The console is told which units it may restart (`--service`), but not which of
    them is itself, and a deploy has to reload the one hosting it. Under launchd the
    job stamps its own label into the environment; under systemd it is read from the
    cgroup, where only the *leaf* counts: `user@1000.service` is an ancestor of
    everything a user runs, so scanning rightwards for any `*.service` would name the
    user manager for a console started from a terminal, and restarting that ends the
    login session. A leaf that is a `.scope` — a terminal, a tmux pane — is not a
    unit anyone should restart, and returns None so the deploy says what to restart
    by hand instead.
    """
    if service_manager() == "launchd":
        return _self_launchd_label()
    try:
        text = CGROUP_PATH.read_text().strip()
    except OSError:
        return None
    if not text:
        return None
    leaf = text.splitlines()[-1].rsplit("/", 1)[-1]
    return leaf if leaf.endswith(".service") else None


# ---- What this process is serving ----
#
# Merging a PR changes a remote. It does not change this box, and nothing about a
# console rendered on a phone says which commit it came from — the failure it
# produces is a merged change that appears not to have happened. These read the
# two clocks that decide what is on the surface and name the gap.


def _git_run(cwd: Path | str, *args: str) -> subprocess.CompletedProcess | None:
    """`git <args>` in `cwd`. None when git is not installed or cannot be run."""
    try:
        return subprocess.run(("git", *args), cwd=str(cwd), capture_output=True,
                              text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None


def _git(cwd: Path | str, *args: str) -> str | None:
    """Stripped stdout of a successful `git <args>`, else None."""
    r = _git_run(cwd, *args)
    return r.stdout.strip() if r and r.returncode == 0 else None


SOURCE_PATH = "packages/thalamus-console/src/thalamus_console/server.py"


def checkout_root(here: Path | None = None) -> Path | None:
    """The git checkout this module is being imported from, if it is in one.

    Deliberately derived from `__file__` rather than from `Config.project_root`:
    the root roster sync runs against is a separate setting and may point somewhere
    else entirely, while the question here is which tree produced the code now
    answering the request. None under a wheel install — there is no tree to be
    behind, and the running code is the only code there is.

    The toplevel must hold this file at `SOURCE_PATH`. A wheel installed into a
    virtualenv inside some other repository — a user's project with `.venv`
    gitignored — sits in that repository's work tree, and git names it as the
    toplevel; taken at its word, deploy would pull and sync the user's project
    (A0241, cites-as-live).
    """
    here = (here or Path(__file__)).resolve()
    top = _git(here.parent, "rev-parse", "--show-toplevel")
    if not top:
        return None
    root = Path(top)
    return root if (root / SOURCE_PATH).resolve() == here else None


def loaded_code_mtime() -> float:
    """Newest mtime among the package files this process has already imported.

    Exactly the files whose contents are frozen in memory. A module not yet
    imported will be read fresh when it is, so a newer mtime there is not
    staleness; one of *these* newer than `STARTED_AT` means the running server no
    longer matches the tree it is served from, and an endpoint the client was built
    against may simply not exist here.
    """
    newest = 0.0
    for name, mod in list(sys.modules.items()):
        if not name.startswith("thalamus"):
            continue
        path = getattr(mod, "__file__", None)
        if not path or not path.endswith(".py"):
            continue
        try:
            newest = max(newest, os.stat(path).st_mtime)
        except OSError:
            continue
    return newest


BUILD_TTL_S = 5.0
_BUILD_CACHE: dict = {"at": 0.0, "info": None}
_BUILD_LOCK = threading.Lock()


def build_info(force: bool = False) -> dict:
    """What this process is serving, and whether anything about it is out of date.

    Cached briefly: it costs five `git` calls and several clients may be polling
    it, but it must not be cached long enough to still say "current" after a
    deploy the operator is watching.
    """
    with _BUILD_LOCK:
        cached = _BUILD_CACHE["info"]
        if not force and cached and time.time() - float(_BUILD_CACHE["at"]) < BUILD_TTL_S:
            return cached
    info = _read_build()
    with _BUILD_LOCK:
        _BUILD_CACHE.update(at=time.time(), info=info)
    return info


def _read_build() -> dict:
    process_stale = loaded_code_mtime() > STARTED_AT
    root = checkout_root()
    info: dict = {"started": STARTED_AT, "process_stale": process_stale,
                  "root": str(root) if root else None, "vcs": root is not None}
    reasons: list[str] = []
    if process_stale:
        reasons.append("this process is running code older than the checkout")

    if root is not None:
        branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
        upstream = _git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
        committed = _git(root, "log", "-1", "--format=%ct")
        ahead = behind = 0
        if upstream:
            counts = _git(root, "rev-list", "--left-right", "--count", f"HEAD...{upstream}")
            parts = (counts or "").split()
            if len(parts) == 2 and all(p.isdigit() for p in parts):
                ahead, behind = int(parts[0]), int(parts[1])
        info.update(
            branch=branch, sha=_git(root, "rev-parse", "--short", "HEAD"),
            subject=_git(root, "log", "-1", "--format=%s"),
            committed=int(committed) if committed and committed.isdigit() else None,
            # `-uno`: dirty means tracked files modified, which is the condition that
            # blocks a fast-forward. Untracked build output and editor state do not,
            # and counting them would leave the tree reading as dirty forever.
            dirty=bool(_git(root, "status", "--porcelain", "-uno")),
            upstream=upstream, ahead=ahead, behind=behind,
            fetched=_last_fetch(root),
        )
        if behind:
            reasons.append(f"the checkout is {behind} commit{'' if behind == 1 else 's'} "
                           f"behind {upstream}")

    info["stale"] = bool(reasons)
    info["reason"] = "; ".join(reasons)
    return info


def _last_fetch(root: Path) -> float | None:
    """When the checkout last heard from its remote, for reading `behind` honestly."""
    path = _git(root, "rev-parse", "--git-path", "FETCH_HEAD")
    if not path:
        return None
    try:
        return (root / path).stat().st_mtime
    except OSError:
        return None


UV_SYNC_TIMEOUT_S = 300
UV_SYNC_OUTPUT_CHARS = 2000


def running_prefix() -> Path:
    """The environment this process was started from."""
    return Path(sys.prefix)


def sync_environment(root: Path) -> dict:
    """`uv sync --inexact --frozen` the checkout's `.venv`, when that is what is running.

    `synced` is True after a sync that succeeded, False when this process does not
    run out of `<root>/.venv` — a console installed anywhere else is not this
    checkout's to rewrite — and absent alongside `error` when the sync could not run
    or failed. `--frozen` installs exactly what the pulled lockfile says without
    re-resolving it; `--inexact` keeps the dev extras the shared checkout's `.venv`
    carries, which a plain `uv sync` would remove.
    """
    env = root / ".venv"
    try:
        ours = running_prefix().resolve() == env.resolve()
    except OSError:
        ours = False
    if not ours:
        return {"synced": False}
    uv = shutil.which("uv")
    if uv is None:
        return {"error": "`uv` is not on this console's PATH, so the environment "
                         "could not be synced"}
    try:
        r = subprocess.run((uv, "sync", "--inexact", "--frozen"), cwd=str(root),
                           capture_output=True, text=True, timeout=UV_SYNC_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return {"error": f"`uv sync` did not finish within {UV_SYNC_TIMEOUT_S}s"}
    except (OSError, subprocess.SubprocessError) as e:
        return {"error": f"`uv sync` could not be run: {e}"}
    if r.returncode != 0:
        detail = (r.stderr or r.stdout).strip()[-UV_SYNC_OUTPUT_CHARS:]
        return {"error": f"`uv sync` exited {r.returncode}", "output": detail}
    return {"synced": True}


def deploy(cfg: Config) -> dict:
    """Fast-forward the checkout this code is served from, sync its environment, and
    say what to reload.

    The three moves of a deploy have to go together: the pull is what updates
    `static/`, the sync is what installs a dependency or workspace package the merge
    added, and the restart is what updates the Python. Doing any one alone is the
    state where the phone shows a client and a server built against different
    commits — or a unit that restarts into an environment missing its own command.
    This does the pull and the sync and names the unit in `restarting`; the caller
    performs the restart, because it is the caller that has a response to deliver
    first and the restart kills the process that would deliver it.

    It refuses rather than improvises. A dirty tree, a detached HEAD, a branch with
    no upstream, or a history that will not fast-forward all stop here carrying
    git's own message — nothing is stashed, discarded or merged, and the only move
    made is the one `git pull --ff-only` would have made.

    The sync runs after every fast-forward, moved or not, so a checkout pulled by
    hand without one is repaired by the next deploy; a sync of an environment
    already current is a no-op. A sync that fails stops the restart — restarting
    into a half-synced environment is the failure the sync exists to prevent — and
    the result says the checkout has moved and the unit was left running
    (A0238, cites-as-live).
    """
    root = checkout_root()
    if root is None:
        return {"ok": False, "error": "this console is not running from a git checkout"}
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if not branch or branch == "HEAD":
        return {"ok": False, "error": f"{root} is on a detached HEAD; check out a branch"}
    upstream = _git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if not upstream:
        return {"ok": False, "error": f"branch `{branch}` has no upstream to pull from"}
    dirty = _git(root, "status", "--porcelain", "-uno")
    if dirty:
        return {"ok": False, "output": dirty,
                "error": f"{root} has uncommitted changes to tracked files — "
                         "commit or restore them first"}

    fetched = _git_run(root, "fetch", "--quiet", "--prune")
    if fetched is None or fetched.returncode != 0:
        detail = (fetched.stderr or fetched.stdout).strip() if fetched else "git not runnable"
        return {"ok": False, "error": f"could not reach the remote: {detail}"}
    before = _git(root, "rev-parse", "--short", "HEAD")
    ff = _git_run(root, "merge", "--ff-only", upstream)
    if ff is None or ff.returncode != 0:
        detail = (ff.stderr or ff.stdout).strip() if ff else "git not runnable"
        return {"ok": False, "output": detail,
                "error": f"`{branch}` will not fast-forward onto {upstream}"}
    after = _git(root, "rev-parse", "--short", "HEAD")

    sync = sync_environment(root)
    if "error" in sync:
        return {"ok": False, "output": sync.get("output", ""),
                "moved": after != before, "from": before, "to": after,
                "error": f"the checkout is at {after}, but {sync['error']}; the unit "
                         "was not restarted. Run `uv sync --inexact --frozen` in "
                         f"{root} and deploy again"}

    info = build_info(force=True)
    unit = self_unit()
    moved = after != before
    # Restarting when nothing moved would blip the console for no reason; not
    # restarting when the process is already behind the tree would leave the half
    # this cannot fix any other way. `--service` stays the whitelist it is for the
    # admin sheet: a console never restarts a unit it was not told it owns, its own
    # included.
    restarting = None
    if (moved or info.get("process_stale")) and unit and unit in cfg.services:
        restarting = unit
    return {"ok": True, "moved": moved, "from": before, "to": after, "branch": branch,
            "upstream": upstream, "unit": unit, "restarting": restarting,
            "synced": sync["synced"]}


def _fetch_loop(interval_s: float) -> None:
    """Keep `behind` truthful without anyone having to ask.

    A fetch moves remote-tracking refs and touches nothing else — no working tree,
    no branch, no index. Without it the console can only compare the checkout
    against whenever somebody last fetched by hand, which is the state in which a
    merged PR sits invisible for a day.
    """
    first = True
    while True:
        # A short first delay rather than the full interval: at boot the network
        # may not be up yet, and the answer should still be current within a minute.
        time.sleep(30 if first else interval_s)
        first = False
        root = checkout_root()
        if root is None:
            return
        _git_run(root, "fetch", "--quiet", "--prune")
        with contextlib.suppress(Exception):
            build_info(force=True)


# ---- Where a request came from ----
# The console has no authentication, and that is deliberate: it is fronted by
# something that already authenticates (see docs/console.md). What that reasoning
# does not cover is a request the operator's *own* browser is tricked into sending.
# A page on any other origin can POST here cross-site — `_body()` reads JSON whatever
# the declared content type, so `text/plain` makes it a CORS *simple* request that is
# delivered without a preflight — and while the reply is unreadable to that page, the
# write has already landed on the tmux session. Loopback binding is no defence: the
# request originates inside the boundary, carrying whatever the proxy granted.
#
# So the one thing checked on a state-changing request is where the browser says it
# came from, per OWASP's CSRF Prevention Cheat Sheet ("Verifying Origin With Standard
# Headers"): compare the request's `Origin` against its `Host`. Both are set by the
# browser and neither is settable from script.
#
# `Host` is the right thing to compare against because the deployments this repo
# recommends preserve it. Measured against this console's own published surface:
# `tailscale serve --set-path` forwards `Host: <machine>.<tailnet>.ts.net` with a
# matching `Origin`, and Caddy's `reverse_proxy` preserves `Host` by default. nginx
# does not unless told (`proxy_set_header Host $host`), which is what
# `--allow-origin` is for.

DEFAULT_PORTS = {"http": "80", "https": "443"}


def same_origin(origin: str, host_header: str) -> bool:
    """Does `origin` name the same host:port the request was addressed to?

    `Host` carries no scheme, so its port is compared only when it states one — a
    TLS-terminating proxy on 443 sends a bare hostname, and the origin's own default
    port is then the only port either side could mean.
    """
    scheme, hostname, port = _authority(origin) or ("", None, None)
    if not scheme or not hostname:
        return False  # "null" (sandboxed frame, file://) and anything unparseable
    origin_port = str(port) if port else DEFAULT_PORTS.get(scheme)
    # `Host` is authority-only, and urlsplit needs a scheme to read one as authority.
    _, target_host, target_port = _authority(f"//{host_header}") or ("", None, None)
    if not target_host or target_host.lower() != hostname.lower():
        return False
    return target_port is None or str(target_port) == origin_port


def _authority(url: str) -> tuple[str, str | None, int | None] | None:
    """(scheme, hostname, port) of `url`, or None when it does not parse.

    `urlsplit` raises `ValueError` on a bad port, an unterminated IPv6 literal and
    similar, and reading `.port` raises on more. Both are folded into None here, so
    the origin gate refuses an unparseable header as a refusal rather than reaching
    it through an exception — one refactor of the exception path from failing open.
    """
    try:
        parts = urlsplit(url)
        return parts.scheme, parts.hostname, parts.port
    except ValueError:
        return None


def offered_dir(directory: object, allowed: set[str]) -> str | None:
    """`directory` resolved, if it is one the picker offered; else None.

    A NUL or a lone surrogate passes `isinstance(str)` and then makes
    `os.path.realpath` raise, so both are refused before the path is resolved.
    """
    if not isinstance(directory, str) or "\0" in directory or not _encodable(directory):
        return None
    real = os.path.realpath(directory)
    return real if real in allowed else None


def _encodable(text: str) -> bool:
    """Can `text` reach an argv or a path? A lone surrogate cannot be encoded."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


_QUERY_INT = re.compile(r"-?[0-9]{1,9}")
_QUERY_UINT = re.compile(r"[0-9]{1,9}")


_SESSION_ID = re.compile(r"[0-9a-f-]{8,64}")


def query_int(raw: str, *, signed: bool = True) -> int | None:
    """A query parameter as an int, or None unless it is plain ASCII decimal.

    `str.isdigit` admits superscripts and other digits `int` rejects, `lstrip("-")`
    admits `--5`, and `int` refuses more than 4300 digits; each of those reached
    `int` behind a guard that had passed it. Nine digits bound every index a tmux
    server or a transcript holds.
    """
    pattern = _QUERY_INT if signed else _QUERY_UINT
    return int(raw) if pattern.fullmatch(raw) else None


def origin_key(origin: str) -> str | None:
    """`scheme://host:port` with the default port spelled out, or None if unparseable.

    Two origins are the same one when these agree. This is the comparison for
    `--allow-origin`, where both sides are full origins and the scheme is known on
    each — unlike the `Host` comparison above, which has a scheme on one side only.
    """
    parts = _authority(origin)
    if parts is None:
        return None
    scheme, hostname, raw_port = parts
    port = str(raw_port) if raw_port else DEFAULT_PORTS.get(scheme)
    if not hostname or not port:
        return None
    return f"{scheme}://{hostname.lower()}:{port}"


# A page that reaches the console by DNS rebinding is same-origin with it: its
# hostname now resolves to the console's address, so the browser lets it read every
# reply, and the `Origin` check above passes because `Origin` and `Host` both carry
# that hostname. The one header that gives it away is `Host`, which names a host the
# console was never meant to answer to. So every request, a read included, must be
# addressed to a name the console knows is its own:
#
# - an IP address, `localhost`, or a name under `.localhost`. No DNS answer can put
#   another site's page at one of those, so none can be the rebound one. That covers
#   a direct connection, an SSH tunnel, the app sessions (handed the bound socket,
#   not a public name) and a proxy that rewrites `Host` to `127.0.0.1`.
# - this machine's Tailscale name, as the local `tailscale` reports it. That is what
#   `tailscale serve` forwards, so the deployment docs/console.md recommends first
#   needs no flag, and no website can make the local daemon report its name as ours.
# - a name given with `--allow-host`, for every other proxy (a Caddy domain).
#
# `--allow-host '*'` answers every host, the escape hatch for a setup none of these
# fit. Vite's dev server draws the same lines for the same attack and also refuses
# by default (`server.allowedHosts`, https://vite.dev/config/server-options).

ANY_HOST = "*"

# `Host` is `uri-host [ ":" port ]` (RFC 9112 §3.2, RFC 3986 §3.2.2): an IP literal in
# brackets or a reg-name, then an optional port. Userinfo, a path, a query and spaces
# are not part of it. `urlsplit` would read `evil.example@listed` and `listed/x` as
# naming `listed`, so a field outside this shape is refused before it is parsed, and a
# client or proxy that reads it another way never gets the listed host's answer.
_HOST_FIELD = re.compile(
    r"(?:\[[0-9A-Za-z:.%_~-]+\]|[A-Za-z0-9._~!$&'()*+,;=%-]*)(?::[0-9]*)?")


def host_allowed(host_header: str, allowed: list[str], tailnet_name: str | None = None) -> bool:
    """May a request addressed to `host_header` be answered?

    `allowed` is `--allow-host`; `tailnet_name` is this machine's Tailscale name, or
    None when there is none. The port plays no part: a rebinding page reaches the
    console on the console's own port, so the port never tells the two apart. A value
    that is not `uri-host [ ":" port ]` names no host and is refused.
    """
    if ANY_HOST in allowed:
        return True
    host_header = host_header.strip(" \t")  # the field's optional whitespace, RFC 9110 §5.5
    if not _HOST_FIELD.fullmatch(host_header):
        return False
    _, hostname, _ = _authority(f"//{host_header}") or ("", None, None)
    if not hostname:
        return False  # absent, empty, or unparseable: nothing to vouch for
    hostname = hostname.lower().rstrip(".")
    if hostname == "localhost" or hostname.endswith(".localhost"):
        return True
    try:
        ipaddress.ip_address(hostname)
        return True
    except ValueError:
        pass
    if tailnet_name and hostname == tailnet_name:
        return True
    return hostname in {allowed_hostname(name) for name in allowed}


def allowed_hostname(entry: str) -> str:
    """The hostname an `--allow-host` entry names, lower-cased.

    `name`, `name:port` and a pasted `https://name/` all mean the host, so an operator
    who copies the address bar is not silently left with a list that matches nothing.
    """
    entry = entry.strip()
    _, hostname, _ = _authority(entry if "//" in entry else f"//{entry}") or ("", None, None)
    return (hostname or entry).lower().rstrip(".")


def tailscale_dns_name() -> str | None:
    """This machine's MagicDNS name from the local `tailscale`, or None.

    None when the CLI is absent, the daemon does not answer within two seconds, or
    MagicDNS gives the machine no name.
    """
    exe = shutil.which("tailscale")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "status", "--json"], capture_output=True, text=True,
                             timeout=2, check=False).stdout
        name = json.loads(out).get("Self", {}).get("DNSName", "")
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
        return None
    return name.lower().rstrip(".") or None


class TailnetName:
    """This machine's Tailscale name, looked up lazily and again when it may have changed.

    A request addressed to a name outside every list asks again, at most once per
    `REFRESH_S`: the console may have started before `tailscaled`, and a name that
    arrives later must not need a restart. The interval bounds what a page sending
    unknown names can cost to one subprocess per interval.
    """

    REFRESH_S = 30.0

    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._name: str | None = None
        self._looked_at: float | None = None

    def get(self, refresh: bool = False) -> str | None:
        with self._lock:
            now = self._clock()
            stale = self._looked_at is None or (
                refresh and now - self._looked_at >= self.REFRESH_S)
            if stale:
                self._name = tailscale_dns_name()
                self._looked_at = now
            return self._name


class ConsoleServer(ThreadingHTTPServer):
    """The server object that carries this console's `Config` to every handler."""

    config: Config


def _answered(verb: str):
    """Answer a route's unhandled exception with a 500 rather than a dropped connection.

    Every reader and writer below shells out to something — tmux, git, systemd — or
    reads a body it did not write, and the environment differences and wrong-typed
    fields that make one of them raise are not defects in the console. Unwrapped,
    the exception kills the handler thread and the browser sees a connection that
    closed, which is the least diagnosable failure the surface has (issue #175). The
    message goes to stderr as well: `log_message` is silenced, so without it a
    journal would hold nothing at all.
    """
    def wrap(route):
        def method(self):
            self._responded = False
            self._body_read = 0
            try:
                if self._lengths_disagree():
                    self._send(400, {"error": "Content-Length lines disagree"})
                else:
                    route(self)
            except Exception as exc:  # noqa: BLE001 — the message is the product here
                print(f"! {verb} {self.path}: {type(exc).__name__}: {exc}", file=sys.stderr)
                if not self._responded:
                    with contextlib.suppress(Exception):
                        self._send(500, {"error": f"{type(exc).__name__}: {exc}"})
            if self._unread_body():
                self.close_connection = True
        method.__name__ = route.__name__
        method.__doc__ = route.__doc__
        return method
    return wrap


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    @property
    def cfg(self) -> Config:
        return cast("ConsoleServer", self.server).config

    def log_message(self, format: str, *args: Any) -> None:  # quiet
        pass

    def _unread_body(self) -> bool:
        """Did this request carry body bytes the handler has not read?

        On a kept-alive connection the next request is parsed from where this one's
        bytes stopped being read, so a body left in the socket would be read as the
        start of the next request. A chunked body is never parsed here, so any
        `Transfer-Encoding` counts as unread, as does a length that is not a number.
        """
        headers = getattr(self, "headers", None)
        if headers is None:
            return False
        if headers.get("Transfer-Encoding") or self._lengths_disagree():
            return True
        raw = headers.get("Content-Length")
        if raw is None:
            return False
        try:
            length = int(raw)
        except ValueError:
            return True
        return length != getattr(self, "_body_read", 0)

    def _lengths_disagree(self) -> bool:
        """Does the request carry `Content-Length` lines that name different lengths?

        Such a request has no single body length, and RFC 9112 §6.3 makes it an
        unrecoverable framing error: it is refused, and its connection closed.
        """
        headers = getattr(self, "headers", None)
        values = headers.get_all("Content-Length") if headers is not None else None
        return len({v.strip() for v in values or ()}) > 1

    def end_headers(self) -> None:
        # Every reply passes through here, including a refusal sent before the body
        # was read: such a reply closes the connection instead of keeping it alive.
        if not self.close_connection and self._unread_body():
            self.send_header("Connection", "close")
        super().end_headers()

    def _send(self, code, body, ctype="application/json", cache=None, headers=None):
        self._responded = True
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        text = ctype.startswith(GZIP_TYPES) and len(body) >= GZIP_MIN
        packed = text and accepts_gzip(self.headers.get("Accept-Encoding", ""))
        if packed:
            body = gzip.compress(body, compresslevel=5, mtime=0)
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        if packed:
            self.send_header("Content-Encoding", "gzip")
        if text:
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache or
                         ("no-store" if ctype.startswith("application/json") else "no-cache"))
        # A dict, or a list of (key, value) lines when one header must be sent twice:
        # the source proxy sends its own Content-Security-Policy beside the source's.
        for key, value in (headers.items() if isinstance(headers, dict) else headers or ()):
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        if n < 0:
            raise ValueError(f"negative Content-Length {n}")
        raw = self.rfile.read(n) if n else b""
        self._body_read = len(raw)
        return json.loads(raw or "{}")

    def _origin_ok(self) -> bool:
        """Is this write coming from the console's own page?

        A non-browser client — curl, a script, a test — sends neither header and is
        allowed through: this closes the browser vector, it does not invent an
        authentication the module docstring promises is absent. Browsers send
        `Origin` on every cross-site POST, so nothing this is meant to stop can reach
        the routes by leaving it off.
        """
        claimed = self.headers.get("Origin") or self.headers.get("Referer")
        if not claimed:
            return True
        if same_origin(claimed, self.headers.get("Host", "")):
            return True
        key = origin_key(claimed)
        return key is not None and any(key == origin_key(allowed)
                                       for allowed in self.cfg.allowed_origins)

    def _host_ok(self) -> bool:
        """Was this request addressed to a host the console answers to (`host_allowed`)?

        Tailscale is asked only for a name nothing else accounts for, and asked again
        before that name is refused, in case the machine's name arrived after the first
        lookup. A request with more than one `Host` line names no single host (RFC 9112
        §3.2), and a proxy reading the other line would route on a name never checked
        here, so it is refused unless every host is answered.
        """
        lines, allowed = self.headers.get_all("Host") or [""], self.cfg.allowed_hosts
        if len(lines) > 1:
            return ANY_HOST in allowed
        host = lines[0]
        return (host_allowed(host, allowed)
                or host_allowed(host, allowed, self.cfg.tailnet.get())
                or host_allowed(host, allowed, self.cfg.tailnet.get(refresh=True)))

    def _refuse_host(self) -> None:
        # The host is echoed so a proxy that forwards a name nobody listed says which
        # name to add, rather than the console simply going dark.
        self._send(403, {"error": "request addressed to a host this console does not "
                                  "answer to; add it with --allow-host",
                         "host": self.headers.get("Host", "")})

    def _app_session(self, method: str, path: str, query: str, data: dict) -> None:
        """App sessions, for the app host page and a session's tools (`app_routes.py`): the routes are
        pure, this builds the host."""
        status, obj = app_routes.handle(method, path, query, data,
                                          app_host(self.cfg, own_url(self.server.server_address)))
        self._send(status, obj)

    def _source_calls(self, method: str, path: str, query: str, data: dict) -> None:
        """The app source's calls, with its token (`app_routes.source_handle`)."""
        token = ""
        if self.cfg.app_source_token_file:
            try:
                token = Path(self.cfg.app_source_token_file).expanduser().read_text().strip()
            except OSError:
                token = ""
        status, obj = app_routes.source_handle(method, path, query, data, self.headers.get("Authorization", ""),
                                                token, app_host(self.cfg, own_url(self.server.server_address)))
        self._send(status, obj)

    def _source(self, path: str, query: str, body: bytes | None = None) -> None:
        """Forward to the app source (`app_source.forward`) and relay its reply."""
        from thalamus_console import app_source

        method, rest = "POST" if body is not None else "GET", path[len("/api/source/"):]
        if not app_source.proxied(method, rest):
            return self._send(404, {"error": "the console forwards only an app's list, files and API"},
                              headers=list(app_source.FORCED_HEADERS))
        if rest == "apps" and self.cfg.app_source:
            wrong = app_source.version_error(self.cfg.app_source, self.cfg.app_source_token_file)
            if wrong:
                return self._send(502, {"error": wrong}, headers=list(app_source.FORCED_HEADERS))
        reply = app_source.forward(self.cfg.app_source, self.cfg.app_source_token_file, method, rest, query, body)
        self._send(reply.status, reply.body, reply.headers.get("Content-Type", "application/json"),
                   cache=reply.headers.get("Cache-Control"),
                   headers=app_source.relay_headers(reply.headers))

    # ---- media ----
    #
    # A media entry is addressed by (window, session, id) and never by path: the id is
    # one `transcript.Feed` minted when it found the file in this session's transcript,
    # so the transcript is the allowlist and no request can name a file the session did
    # not. The session id rides along so a URL held across a restart cannot resolve
    # against whichever session the window holds now.

    def _media_entry(self, q: dict):
        """(feed, entry, source) for a media request, or None once an error is sent."""
        index = query_int(q.get("index", [""])[0])
        m = query_int(q.get("m", [""])[0], signed=False)
        sid = q.get("sid", [""])[0]
        if index is None or m is None:
            self._send(400, {"error": "index and m required"})
            return None
        _, feed, reason = read_feed(self.cfg, index)
        if feed is None:
            self._send(404, {"error": reason or "unresolved"})
            return None
        with READ_LOCK:
            if sid and sid != feed.session_id:
                self._send(404, {"error": "that session is no longer in this window"})
                return None
            entry, src = feed.entry(m), feed.source(m)
        if entry is None or src is None:
            self._send(404, {"error": "no such media"})
            return None
        return feed, entry, src

    def _media_list(self, q: dict):
        """Every media entry in one session, newest first, with what a list row states.

        File state is read now rather than taken from the feed, which recorded it when
        the turn was written: a file deleted since then is "no longer at this path"
        here even though the feed item that drew it has not changed.
        """
        from thalamus_console import media as md

        index = query_int(q.get("index", [""])[0])
        if index is None:
            return self._send(400, {"error": "index required"})
        _, feed, reason = read_feed(self.cfg, index)
        if feed is None:
            return self._send(404, {"error": reason or "unresolved"})
        with READ_LOCK:
            rows = [(dict(e), dict(feed.source(e["m"]) or {}), feed.has_item(e["item"]))
                    for e in reversed(feed.media)]
            sid = feed.session_id
        out = []
        budget = time.monotonic() + MEDIA_DETAIL_BUDGET_S
        for entry, src, jump in rows:
            entry["jump"] = jump
            path = src.get("path")
            if path and entry["state"] in ("ok", "missing"):
                p = Path(path)
                size = md.file_size(p)
                entry["state"] = "ok" if size is not None else "missing"
                entry["size"] = size
                # Lengths, dimensions and page counts cost a probe each; past the
                # budget a row states its size alone rather than holding the list.
                if size is not None and time.monotonic() < budget:
                    entry.update(md.details(p, entry["type"]))
            out.append(entry)
        return self._send(200, {"session_id": sid, "items": out})

    def _media_bytes(self, what: str, q: dict):
        from thalamus_console import media as md

        got = self._media_entry(q)
        if got is None:
            return None
        feed, entry, src = got
        if src.get("url"):
            return self._send(404, {"error": "a link is opened, not served"})
        path = Path(src["path"]) if src.get("path") else None
        if path is not None and not path.is_file():
            return self._send(404, {"error": "no longer at this path"})
        if path is None:
            if what == "page":
                return self._send(404, {"error": "no such page"})
            with READ_LOCK:
                blob = feed.inline_bytes(entry["m"])
            if blob is None:
                return self._send(404, {"error": "no longer in the transcript"})
            return self._send(200, blob[0], blob[1], cache="private, max-age=86400")
        if what == "thumb":
            thumb = md.thumbnail(path, entry["type"])
            if thumb is not None:
                return self._send_file(thumb, "image/jpeg", cache="private, max-age=300")
            if entry["type"] != "picture":
                # The file is there and nothing could draw it — a codec ffmpeg lacks, a
                # PDF poppler refuses. A 404 here would read to the client as the file
                # being gone, so the answer is an empty picture: the tile stays a tile.
                return self._send(200, md.BLANK_PNG, "image/png", cache="private, max-age=60")
        elif what == "page":
            page = query_int(q.get("p", ["1"])[0], signed=False) or 1
            img = md.pdf_page(path, page) if entry["type"] == "pdf" else None
            if img is None:
                return self._send(404, {"error": "no such page"})
            return self._send_file(img, "image/jpeg", cache="private, max-age=300")
        headers = {}
        if md.needs_sandbox(str(path)):
            headers["Content-Security-Policy"] = PAGE_SANDBOX
        if q.get("download", [""])[0] == "1":
            # RFC 6266 `filename*`: the name is the session's, so it may be anything.
            headers["Content-Disposition"] = (
                "attachment; filename*=UTF-8''" + quote(path.name, safe=""))
        return self._send_file(path, md.content_type(str(path)), headers=headers)

    def _media_doc(self, rest: str):
        """A session's HTML page, or a file beneath its directory that the page loads.

        Path-shaped rather than a query, so the page's relative URLs resolve: a page at
        `.../doc/<index>/<sid>/<m>/contact-sheet.html` asking for `frames/001.png`
        arrives here as that path. Always sent under the sandbox CSP, so the page has an
        opaque origin in the viewer's iframe and in a tab of its own alike.
        """
        from thalamus_console import media as md

        parts = rest.split("/", 3)
        if len(parts) < 4:
            return self._send(404, {"error": "not found"})
        index, sid, m, rel = parts
        got = self._media_entry({"index": [index], "sid": [sid], "m": [m]})
        if got is None:
            return None
        _, entry, src = got
        if entry["type"] != "page" or not src.get("path"):
            return self._send(404, {"error": "not a page"})
        page = Path(src["path"])
        rel = unquote(rel)
        target = page if rel == page.name else md.page_asset(page, rel)
        if target is None or not target.is_file():
            return self._send(404, {"error": "not found"})
        headers = {"Content-Security-Policy": PAGE_SANDBOX} if md.needs_sandbox(str(target)) \
            else {}
        return self._send_file(target, md.content_type(str(target)), headers=headers)

    def _send_file(self, path: Path, ctype: str, headers=None, cache: str = "no-cache"):
        """Stream a file, honouring one byte range (RFC 9110 §14).

        Streamed in chunks rather than read whole, since a capture can be gigabytes.
        Video seeking on a phone is a stream of range requests that the browser
        abandons mid-body as the reader scrubs; a peer closing the socket is the
        expected end of most of them, not an error.
        """
        from thalamus_console import media as md

        try:
            st = path.stat()
        except OSError:
            return self._send(404, {"error": "no longer at this path"})
        size = st.st_size
        etag = f'"{size:x}-{st.st_mtime_ns:x}"'
        rng = self.headers.get("Range")
        if not rng and self.headers.get("If-None-Match") == etag:
            self._responded = True
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        span = md.byte_range(rng, size) if rng else None
        if span == "unsatisfiable":
            return self._send(416, {"error": "range not satisfiable"},
                              headers={"Content-Range": f"bytes */{size}"})
        start, end = span if isinstance(span, tuple) else (0, size - 1)
        length = max(0, end - start + 1)
        self._responded = True
        self.send_response(206 if isinstance(span, tuple) else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        if isinstance(span, tuple):
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        try:
            with path.open("rb") as fh:
                fh.seek(start)
                left = length
                while left > 0:
                    chunk = fh.read(min(FILE_CHUNK, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        return None

    def _upload(self, query: str):
        """Save a file the operator attached, and say where it went.

        A raw body, not a form: the client sends the `File` as it is, so there is no
        multipart to parse and nothing to buffer. The path comes back to the client,
        which hands it to `/api/send` on SEND — nothing reaches a session here.
        """
        from thalamus_console import media as md

        q = parse_qs(query)
        name = q.get("name", [""])[0]
        try:
            n = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self.close_connection = True
            return self._send(411, {"error": "a length is required"})
        if n < 0 or n > md.UPLOAD_CAP:
            self.close_connection = True
            return self._send(413, {"error": f"over the {md.UPLOAD_CAP >> 20} MB limit"})
        try:
            target = md.upload_target(name)
        except OSError as exc:
            self.close_connection = True
            return self._send(500, {"error": f"could not save the upload: {exc.strerror}"})
        tmp = target.with_name(f".{target.name}.part")
        try:
            with tmp.open("wb") as fh:
                left = n
                while left > 0:
                    chunk = self.rfile.read(min(FILE_CHUNK, left))
                    if not chunk:
                        break
                    fh.write(chunk)
                    left -= len(chunk)
            self._body_read = n - left
            if left:
                tmp.unlink(missing_ok=True)
                target.unlink(missing_ok=True)
                self.close_connection = True
                return self._send(400, {"error": "the upload ended early"})
            os.replace(tmp, target)
        except OSError as exc:
            tmp.unlink(missing_ok=True)
            target.unlink(missing_ok=True)
            return self._send(500, {"error": f"could not save the upload: {exc.strerror}"})
        return self._send(200, {"path": str(target), "name": target.name, "size": n,
                                "short": md.tildify(str(target))})

    @_answered("GET")
    def do_GET(self):
        if not self._host_ok():
            return self._refuse_host()
        self._route_get()

    def _route_get(self):
        path, _, query = self.path.partition("?")
        if path == "/api/commands":
            # ?index=N scopes project skills to that window's cwd; absent → anchor.
            idx = query_int(parse_qs(query).get("index", [""])[0])
            return self._send(200, {"commands": list_commands(self.cfg, idx)})
        if path == "/api/panes":
            # The page says which session it is showing and how long since it was used,
            # on the poll it runs anyway: what keeps a wait in view from being notified.
            waits = self.cfg.waits
            if waits is not None:
                q = parse_qs(query)
                idle = query_int(q.get("idle", [""])[0], signed=False)
                viewed = q.get("viewing", [""])[0]
                if idle is not None and _SESSION_ID.fullmatch(viewed):
                    waits.viewing(viewed, idle)
            windows = list_windows(self.cfg)
            alternate = alternate_screens(self.cfg)
            for w in windows:
                text = capture(self.cfg, w["index"],
                               scrollback=w["index"] not in alternate)
                w["lines"] = text
                w["screen_rev"] = screen_rev(text)
            # The launch facts tmux cannot know: which project and repository this
            # session belongs to, and when it started. Without them the roster is a
            # list that cannot group and cannot tell its own rows apart.
            attach_ledger_facts(windows)
            # Depends on the join above: the descriptor is keyed by session id, and
            # the session id is a ledger fact.
            attach_blocked(windows)
            # The prompt cache's clock per row, from the reduction just made.
            attach_cache(windows)
            # Distillation outlives the window that triggered it, so it rides the
            # poll the client already runs rather than getting a loop of its own.
            #
            # `grace_s` is the deadline the recycle and close workers race. It rides
            # the same payload because the client renders elapsed time against it,
            # and a client holding its own copy would be a second statement of a
            # policy the server owns — wrong the first time this is tuned.
            #
            # `tmux_socket` rides it for the same reason: the empty-roster screen
            # prints a command the operator is meant to paste, and the server is the
            # only side that knows which tmux server this console drives.
            return self._send(200, {"session": self.cfg.session, "windows": windows,
                                    "distill": distill_rows(),
                                    "tmux_socket": tmux_socket(),
                                    "grace_s": RECYCLE_GRACE_S,
                                    # Whether there is an app source to list apps; the
                                    # header's app words follow it.
                                    "apps": bool(self.cfg.app_source)})
        if path == "/api/read":
            # The read view: this window's session as prose and collapsed tool
            # calls, read from the transcript rather than the pane. `since` is the
            # highest seq the client already holds; 0 means a cold open, which is
            # the only case that gets truncated to a tail.
            q = parse_qs(query)
            index = query_int(q.get("index", [""])[0])
            if index is None:
                return self._send(400, {"error": "index required"})
            since = query_int(q.get("since", ["0"])[0], signed=False) or 0
            # `permission_mode_read` rides every response this endpoint can serve,
            # including the ones that already carry `reason`. The client should
            # never have to combine `available` and `reason` to learn whether the
            # instrument worked — one field, always present, four values.
            tr = transcript_module()
            if tr is None:
                return self._send(200, {"available": False, "reason": "no-package",
                                        "permission_mode_read": "no-package",
                                        "epoch": READ_EPOCH})
            window, feed, reason = read_feed(self.cfg, index)
            if window is None:
                return self._send(404, {"error": "no such window"})
            if feed is None:
                # `unresolved` is a refusal: resolution declines to guess when a
                # pre-ledger session shares a scope and cwd with another window,
                # and it fixes itself on recycle. `pending` is not a failure at
                # all — the session is identified and has not written its first
                # turn, which is where every freshly spawned window starts.
                #
                # No `permission_mode` here, deliberately. An empty one would say
                # "no record exists", which is a claim about the session; what we
                # have is a failure to read it, and that is what the field says.
                return self._send(200, {"available": False, "reason": reason,
                                        "permission_mode_read": reason,
                                        "epoch": READ_EPOCH})
            # `from` asks for the items from one id on, regardless of `since`, and
            # `before` ends them short of another: the items older than the ones the
            # page holds, for a scroll to the top or a jump to an older turn.
            start = query_int(q.get("from", [""])[0], signed=False)
            before = query_int(q.get("before", [""])[0], signed=False)
            with READ_LOCK:
                items = (feed.from_item(start, before) if start
                         else feed.since(since, tr.COLD_OPEN_ITEMS if not since else 0))
                # The work lines for every run these items belong to, and always the
                # trailing one: whether it is still working can change with no item
                # changing, when the session goes idle between polls.
                rids = {it.get("run") or it.get("out_of") for it in items
                        if it.get("run") or it.get("out_of")}
                trailing = feed._last_run()
                if trailing:
                    rids.add(trailing)
                working = _window_working(window, feed.session_id)
                runs = []
                live_run = None
                for rid in sorted(rids):
                    line = feed.run_line(rid)
                    if line is None:
                        continue
                    # Working is the session's own word for itself, never a guess from
                    # a quiet transcript: the trailing run is live while a call is open
                    # or the session reports itself busy or blocked.
                    line["live"] = bool(line.pop("trailing") and
                                        (line["open"] is not None or working))
                    if line["live"]:
                        live_run = line["id"]
                    runs.append(line)
                # Calls in plain words. `pv` is the phrase version the client last
                # saw; read before the scan, so a phrase landing during it is sent
                # now or next time, never neither.
                pv = query_int(q.get("pv", ["0"])[0], signed=False) or 0
                phrase_version = phraser().version
                wired = _name_senders(self.cfg, tr.wire(items))
                phrases = _phrase_items(wired, list(feed.items), pv)
                # What is still running in the background, for the strip (designer,
                # frames 13–13c): reduced here, drawn as given. The whole transcript
                # feeds it, not the cold-open tail, so a monitor armed hours ago is
                # still listed.
                background = feed.background(lambda s: phraser().lookup(s)[0])
                background = outlived(background,
                                      tr.pane_started_at(window.get("pane_pid", 0)))
                # The stretch after a prompt (or prose, or an answer) before any call
                # comes back: a working session whose newest main-thread item is in no
                # run holds a live line under it, timed from that item. Not under a
                # question still open: that session is waiting on the reader.
                last = feed.last_main()
                waiting = None
                if (working and last is not None and last.get("run") is None
                        and last.get("out_of") is None and not (last["kind"] == "tool" and last.get("status") == "pending")):
                    waiting = {"after": last["id"], "start": feed.mark}
                return self._send(200, {
                    "available": True,
                    "session_id": feed.session_id,
                    "seq": feed.seq,
                    "items": wired,
                    "phrases": phrases,
                    "phrase_version": phrase_version,
                    "runs": runs,
                    # The one run whose line may say "working". A run the next items
                    # end is not resent, since none of its own items changed, so the
                    # page closes any other run it still holds as live (#474).
                    "live_run": live_run,
                    "epoch": READ_EPOCH,
                    "waiting": waiting,
                    # The operator's prompts Claude Code holds until the turn takes
                    # them: text and the epoch second each was queued.
                    "queued": feed.queued,
                    # Background tasks launched and not yet ended, agents then shells
                    # then monitors, and the folded strip's counts in words.
                    "background": background,
                    "background_words": background_counts(background),
                    # The prompt cache's clock once the turn is over, from the reader
                    # the roster uses (designer, frames 15–15c); None while it runs.
                    "cache": _cache_or_none(_observed(window, feed.session_id), feed.path),
                    # The header's "media N". Links are counted: the list holds them.
                    "media_count": len(feed.media),
                    "mode": feed.mode,
                    # `""` means the transcript carries no permission-mode record,
                    # and the parse covers the whole file — absence of a record,
                    # not absence of a read. `permission_mode_read` is what
                    # separates the two, so it is stamped even on success.
                    "permission_mode": feed.permission_mode,
                    "permission_mode_read": "ok",
                    "agent": feed.agent,
                    # The suggested next prompt the pane shows greyed out, for the
                    # composer's placeholder; "" when there is none or a draft is in
                    # the input. Claude Code only: no other harness draws one. Not
                    # before the first turn either: a fresh session's input shows an
                    # example command (`Try "…"`) in the same dim, which is not a
                    # next prompt and must not be offered as one.
                    "suggestion": (prompt_suggestion(capture_styled(self.cfg, index))
                                   if (window.get("harness") or "claude") == "claude"
                                   and feed.turn else ""),
                })
        if path == "/api/read/body":
            # A tool result, fetched only when the reader expands that call.
            q = parse_qs(query)
            index = query_int(q.get("index", [""])[0])
            item = query_int(q.get("item", [""])[0], signed=False)
            if index is None or item is None:
                return self._send(400, {"error": "index and item required"})
            _, feed, reason = read_feed(self.cfg, index)
            if feed is None:
                return self._send(404, {"error": reason or "unresolved"})
            with READ_LOCK:
                body = feed.body(item)
                given = feed.call_input(item)
            if body is None:
                return self._send(404, {"error": "no such item"})
            # The call's full input rides along for the call's details; the label says
            # what it is (`command` for a shell command).
            label, text = given or ("input", "")
            return self._send(200, {"body": body, "input": text, "input_label": label})
        if path == "/api/media":
            return self._media_list(parse_qs(query))
        if path in ("/api/media/file", "/api/media/thumb", "/api/media/page"):
            return self._media_bytes(path.rsplit("/", 1)[-1], parse_qs(query))
        if path.startswith("/api/media/doc/"):
            return self._media_doc(path[len("/api/media/doc/"):])
        if path == "/api/admin":
            with RECYCLING_LOCK:
                recycling = sorted(RECYCLING)
            return self._send(200, {"services": service_status(self.cfg),
                                    "recycling": recycling,
                                    "build": build_info()})
        if path == "/api/build":
            # Its own endpoint as well as a field on /api/admin: the staleness
            # banner has to be answerable without opening the admin sheet, which is
            # the place an operator goes only once he already suspects something.
            return self._send(200, build_info())
        if path == "/api/launch-policy":
            return self._send(200, {"harnesses": launch_policy_view()})
        if path == "/api/extractor-policy":
            return self._send(200, {"passes": extractor_policy_view()})
        if path == "/api/cursor-sweep":
            from thalamus_console import sweep
            return self._send(200, sweep.status())
        if path == "/api/notify":
            from thalamus_console import notify
            return self._send(200, notify.view(self.cfg.notify_dir, notify_groups(self.cfg)))
        if path == "/api/spawn-options":
            rooms = rooms_module()
            dirs, _ = spawn_dirs(self.cfg)
            return self._send(200, {"scopes": known_scopes(), "dirs": dirs,
                                    "rooms": rooms.rooms() if rooms else [],
                                    "harnesses": spawn_harnesses(),
                                    # Advertised rather than assumed by the client.
                                    # `static/` is served off disk and the Python is
                                    # whatever the last restart loaded, so a client
                                    # newer than its server is the normal state for a
                                    # while after every edit — and a shell chip whose
                                    # POST would 404 is a button that does nothing.
                                    "shell": True,
                                    "experts": has_experts()})
        if path.startswith("/api/source/"):
            return self._source(path, query)
        if app_routes.handles(path):
            return self._app_session("GET", path, query, {})
        if app_routes.source_handles(path):
            return self._source_calls("GET", path, query, {})
        if path == "/api/frames":
            # Absolute paths stay server-side; the client addresses a frame by name.
            return self._send(200, {"frames": [{"name": f["name"], "panel": f["panel"]}
                                               for f in frames(self.cfg)]})
        if path.startswith("/frame/"):
            blob, ctype = frame_bytes(self.cfg, unquote(path[len("/frame/"):]))
            if blob is None:
                return self._send(404, {"error": "unknown frame"})
            # Multi-MB art, addressed by name; let the browser keep it rather than
            # refetching on every theme toggle.
            return self._send(200, blob, ctype, cache="public, max-age=86400")
        if path in STATIC:
            fname, ctype = STATIC[path]
            fpath = STATIC_DIR / fname
            if fpath.exists():
                body = fpath.read_bytes()
                if fname == "sw.js":
                    body = body.replace(b"console-unversioned", f"console-{shell_version()}".encode())
                return self._send(200, body, ctype)
            return self._send(404, {"error": "not found"})
        return self._send(404, {"error": "not found"})

    @_answered("POST")
    def do_POST(self):
        # The routes stay in this method rather than moving behind the wrapper the
        # way `_route_get` did: tests/qe reads `do_POST` by name to check that the
        # origin gate precedes every route and that every route survives a
        # malformed body, and a body moved elsewhere reads to it as no routes at all.
        path = self.path.split("?", 1)[0]
        if not self._host_ok():
            return self._refuse_host()
        if not self._origin_ok():
            # Refused before the body is read; `end_headers` closes the connection
            # behind the reply, since the unread body is still in the socket.
            return self._send(403, {"error": "cross-origin request refused"})
        if path == "/api/upload":
            # Before the JSON parse: this body is the file itself.
            return self._upload(self.path.partition("?")[2])
        try:
            data = self._body()
        except Exception:
            return self._send(400, {"error": "bad json"})
        # Every route below reads fields off the body, so a body that parses to
        # anything but an object is refused here once rather than crashing each
        # route's first `.get`.
        if not isinstance(data, dict):
            return self._send(400, {"error": "body must be a JSON object"})

        if path.startswith("/api/source/"):
            # Past the Origin gate above, like every write here: a write to an app's API
            # is one the operator's own page asked for, and nothing else's.
            return self._source(path, "", json.dumps(data).encode())

        if app_routes.handles(path):
            return self._app_session("POST", path, "", data)

        if app_routes.source_handles(path):
            return self._source_calls("POST", path, self.path.partition("?")[2], data)

        if path == "/api/roster":
            ok, output = roster_sync(self.cfg)
            return self._send(200 if ok else 500, {"ok": ok, "output": output})

        if path == "/api/service":
            unit = data.get("unit")
            if unit not in self.cfg.services:
                return self._send(400, {"error": "unknown unit"})
            error = service_restart(unit)
            if error:
                return self._send(200, {"ok": False, "error": error})
            return self._send(200, {"ok": True})

        if path == "/api/deploy":
            # A refusal is a 200 carrying the reason. Every way this stops is a fact
            # about the checkout the operator has to read and act on — a dirty tree,
            # a branch that will not fast-forward — and a status code the client
            # renders as "request failed" throws that away.
            result = deploy(self.cfg)
            # Answer *before* restarting. The unit being restarted is the one
            # serving this request, so the process dies with the socket: restarting
            # first leaves the client unable to tell a deploy in progress from a box
            # that fell over. `wfile` is unbuffered here (`wbufsize = 0`), so the
            # body is on the wire by the time this returns.
            self._send(200, result)
            if result.get("restarting"):
                service_restart(result["restarting"])
            return

        if path == "/api/distill-dismiss":
            # Clears one error row. Not a window operation — the window whose
            # session this was is long gone — so it returns before the handler
            # below starts insisting on a live window index.
            session = data.get("session")
            watch = distill_watch()
            if watch is None:
                return self._send(503, {"error": "no distillation watcher on this "
                                                 "console — see /api/panes"})
            # Bounded and free of path separators, not hex-shaped. The id is
            # whatever wrote the row: the killed-window ledger carries the first
            # eight characters of whatever session id the console was handed, and a
            # probe or an older build can put a non-hex one there. A guard that
            # insists on hex makes exactly those rows the ones that can never be
            # cleared — the button is drawn, the tap 400s, and the row stays for
            # good — so what is checked is the only thing that can do harm: the
            # value is interpolated into `session-end-<id>.log`, and must not be
            # able to name a file outside the log directory.
            if (not isinstance(session, str) or not session or len(session) > 64
                    or not re.fullmatch(r"[A-Za-z0-9._-]+", session)):
                return self._send(400, {"error": "session must be a short id with "
                                                 "no path separators"})
            return self._send(200, {"ok": watch.dismiss(session)})

        if path == "/api/spawn":
            scope = data.get("scope")
            directory = data.get("dir")
            room = data.get("room") or ""
            # Defaulted rather than required: the sheet names the chip that was
            # tapped, but this endpoint is also driven by hand over the tailnet, and
            # a client older than the harness row sends nothing at all. A request
            # that names no harness gets the one whose pin carries everything.
            harness = data.get("harness") or "claude"
            pin = pin_module()
            if pin is None:
                return self._send(503, {"error": EXPERTS_UNAVAILABLE})
            if scope not in known_scopes():
                return self._send(400, {"error": "unknown scope"})
            from thalamus.harness.launcher import LAUNCH_SHAPES
            if harness not in LAUNCH_SHAPES:
                return self._send(400, {"error": "unknown harness"})
            # Validated rather than matched against the existing list: naming a new
            # room IS how one is created, and `rooms.ensure_room` builds it. The
            # charset check is the security-relevant half — the name reaches a path
            # and the guard's roommate pattern.
            if room and not pin.valid_room(room):
                return self._send(400, {"error": "invalid room name"})
            # The directory must be one the picker offered — recomputed here, never
            # trusted from the request.
            _, allowed = spawn_dirs(self.cfg)
            if offered_dir(directory, allowed) is None:
                return self._send(400, {"error": "directory not in the allowed list"})
            ok, output = do_spawn(self.cfg, scope, Path(os.path.realpath(directory)),
                                  room, harness)
            return self._send(200 if ok else 500, {"ok": ok, "output": output})

        if path == "/api/shell":
            # Deliberately not behind `pin_module()`, unlike every neighbour on this
            # path: a shell is tmux and nothing else, so the bridge can open one on a
            # box where the package does not import.
            directory = data.get("dir")
            # Same whitelist as a spawn, recomputed here rather than trusted from the
            # request: this endpoint hands the caller a shell, so the directory it
            # names is the one thing that must not be arbitrary.
            _, allowed = spawn_dirs(self.cfg)
            if offered_dir(directory, allowed) is None:
                return self._send(400, {"error": "directory not in the allowed list"})
            ok, output = open_shell(self.cfg, Path(os.path.realpath(directory)))
            return self._send(200 if ok else 500, {"ok": ok, "output": output})

        if path == "/api/favorite":
            directory = data.get("path")
            favorite = data.get("favorite")
            # Same whitelist as a spawn, recomputed here: a star names a directory
            # the picker offered, never one the request made up.
            _, allowed = spawn_dirs(self.cfg)
            if offered_dir(directory, allowed) is None:
                return self._send(400, {"error": "directory not in the allowed list"})
            if not isinstance(favorite, bool):
                return self._send(400, {"error": "favorite must be true or false"})
            try:
                set_favorite(self.cfg, directory, favorite)
            except NoFavoritesStore as e:
                return self._send(409, {"error": str(e)})
            # The picker renders from this response rather than re-fetching, so it
            # carries the list the next GET would.
            dirs, _ = spawn_dirs(self.cfg)
            return self._send(200, {"ok": True, "dirs": dirs})

        if path == "/api/dispatch":
            # Addressed to a *room*, so it is deliberately above the window-index gate
            # below: a dispatch fans out to members the operator is not looking at,
            # which is the entire difference from /api/send.
            room = data.get("room") or ""
            message = data.get("message") or ""
            pin = pin_module()
            dispatch = dispatch_module()
            if pin is None or dispatch is None:
                return self._send(503, {"error": EXPERTS_UNAVAILABLE})
            if not isinstance(room, str) or not pin.valid_room(room):
                return self._send(400, {"error": "invalid room name"})
            if not isinstance(message, str) or not message.strip():
                return self._send(400, {"error": "nothing to dispatch"})
            scopes = data.get("to")
            if scopes is not None and (
                not isinstance(scopes, list)
                or not all(isinstance(s, str) for s in scopes)
            ):
                return self._send(400, {"error": "`to` must be a list of scopes"})
            try:
                result = dispatch.dispatch(
                    room,
                    message,
                    sender=str(data.get("sender") or "console"),
                    # `""`, never omitted: the server is long-lived and belongs to no
                    # room, and the room is named per request. Omitting this reads the
                    # *server process's* environment, so a console started from inside
                    # a member's shell would authenticate as that member for its whole
                    # life and refuse every other room — naming, in the refusal, a room
                    # the operator is not in and cannot see. The same reasoning already
                    # makes `do_spawn` pass `room=""` and `ensure_anchor` roomless.
                    caller_room="",
                    scopes=scopes or None,
                    partial=bool(data.get("partial")),
                    dry_run=bool(data.get("dryRun")),
                )
            except dispatch.DispatchRefused as e:
                # 409, not 400: the request was well-formed and the room said no. The
                # client renders the reason, which names the target that refused.
                return self._send(409, {"error": str(e)})
            return self._send(200, {
                "ok": result.performed > 0,
                "handle": result.handle,
                "delivered": result.performed,
                "targets": [
                    {
                        "scope": delivery.target.scope,
                        "name": delivery.target.name,
                        "status": delivery.target.status,
                        "performed": delivery.performed,
                        "confirmation": delivery.confirmation,
                        "refusal": delivery.target.refusal or delivery.error,
                    }
                    for delivery in result.deliveries
                ],
                "undelivered": list(result.undelivered),
                "note": result.note(),
            })

        if path == "/api/cursor-sweep":
            if not has_experts():
                return self._send(503, {"error": "the expert layer is not importable"})
            from thalamus_console import sweep
            started, message = sweep.start()
            # 409 rather than 500: a sweep already running is the request being refused
            # on state, not the server failing, and the phone shows the sentence either
            # way.
            return self._send(200 if started else 409,
                              {"ok": started, "message": message, **sweep.status()})

        if path == "/api/launch-policy":
            if not has_experts():
                return self._send(503, {"error": "the expert layer is not importable"})
            from thalamus.harness.launch_policy import PolicyRefused, select
            try:
                ttl = data.get("ttl_hours")
                row = select(
                    str(data.get("harness", "")),
                    str(data.get("capability", "")),
                    str(data.get("value", "")),
                    ttl_hours=int(ttl) if ttl is not None else None,
                    actor="console",
                )
            except (TypeError, ValueError) as exc:
                # `PolicyRefused` subclasses ValueError, and its message is written for
                # the person who is mid-decision — it is the reason for the rule, so it
                # goes to the panel verbatim rather than becoming a bare 400.
                code = 409 if isinstance(exc, PolicyRefused) else 400
                return self._send(code, {"error": str(exc)})
            return self._send(200, {"ok": True, "change": row,
                                    "harnesses": launch_policy_view()})

        if path in ("/api/notify/on", "/api/notify/off", "/api/notify/test",
                    "/api/notify/kind"):
            # Read first: a body that is not an object fails here, before anything acts.
            ident = data.get("id")
            from thalamus_console import notify
            where = self.cfg.notify_dir
            why = notify.unavailable(where)
            if why or not where:
                return self._send(503, {"error": why})
            try:
                if path == "/api/notify/on":
                    notify.turn_on(where, data.get("subscription"), data.get("name"),
                                   data.get("replaces"))
                    if self.cfg.notify_source is not None:
                        self.cfg.notify_source.device_on()
                elif path == "/api/notify/off":
                    notify.turn_off(where, ident)
                elif path == "/api/notify/kind":
                    notify.choose(where, ident, data.get("on"), notify_groups(self.cfg))
                else:
                    notify.send_test(where, ident)
            except notify.Refused as exc:
                # Written for the page, which shows it as it stands. The view rides
                # along because a refused test may have found the device stopped.
                return self._send(409, {"error": str(exc), **notify.view(where, notify_groups(self.cfg))})
            return self._send(200, {"ok": True, **notify.view(where, notify_groups(self.cfg))})

        if path == "/api/extractor-policy":
            module = extractor_policy_module()
            if module is None:
                return self._send(503, {"error": "the thalamus package is not importable"})
            try:
                row = module.select(
                    str(data.get("harness", "")),
                    str(data.get("model", "")),
                    pass_=str(data.get("pass", module.DEFAULT_PASS)),
                    actor="console",
                )
            except (TypeError, ValueError) as exc:
                # `ExtractorRefused` and `UnknownPass` both subclass ValueError, and
                # the first is written for the person mid-decision — the reason for the
                # rule is the rule's whole argument, so it goes to the panel verbatim.
                # An unknown pass is a client bug, not a decision, and is a 400.
                code = 409 if isinstance(exc, module.ExtractorRefused) else 400
                return self._send(code, {"error": str(exc)})
            return self._send(200, {"ok": True, "change": row,
                                    "passes": extractor_policy_view()})

        windows = list_windows(self.cfg)
        idx = data.get("index")
        # `type() is int`, not isinstance: a JSON `true` is a bool, which isinstance
        # admits and `True == 1` would match to window 1, while the target below would
        # render as `<session>:True` and name no window at all.
        if type(idx) is not int or not any(w["index"] == idx for w in windows):
            return self._send(400, {"error": "unknown window"})
        target = f"{self.cfg.session}:{idx}"

        if path == "/api/recycle":
            with RECYCLING_LOCK:
                already = idx in RECYCLING
                # setdefault, not assignment: a second request for a restart already
                # in flight must not reset the clock the operator is reading.
                RECYCLING.setdefault(idx, time.time())
            if not already:
                win = next((w for w in windows if w["index"] == idx), None)
                threading.Thread(target=recycle_window, args=(self.cfg, idx),
                                 kwargs={"shell": bool(win and win["shell"])},
                                 daemon=True).start()
            return self._send(200, {"ok": True, "already": already})

        if path == "/api/close":
            win = next((w for w in windows if w["index"] == idx), None)
            if win and win.get("anchor"):
                return self._send(400, {"error": "the anchor window can't be closed"})
            with CLOSING_LOCK:
                already = idx in CLOSING
                CLOSING.setdefault(idx, time.time())
            if not already:
                threading.Thread(target=close_window, args=(self.cfg, idx),
                                 kwargs={"shell": bool(win and win["shell"])},
                                 daemon=True).start()
            return self._send(200, {"ok": True, "already": already})

        if path == "/api/suggestion":
            # SEND on an empty read-view composer: the session's suggestion, whole, for
            # the composer, with the session's own input left empty.
            win = next((w for w in windows if w["index"] == idx), None)
            with typing_into(target):
                reply = take_suggestion(self.cfg, idx, target, win)
            return self._send(*reply)

        if path == "/api/send":
            # No `waiting` pre-flight here, and that is not an oversight — it is the
            # line between the two send paths. `/api/dispatch` refuses a `waiting`
            # target because the sender cannot see it, so the Enter would actuate a
            # highlighted default nobody read. This endpoint types into the one window
            # the operator is watching live, where *answering* a permission prompt is a
            # primary use of the composer and the terminal keys beside it. Gating it on
            # `waiting` would break exactly the case the console exists for.
            text = data.get("text", "")
            if not isinstance(text, str):
                return self._send(400, {"error": "text must be a string"})
            # A lone surrogate cannot be encoded into tmux's argv at all.
            if not _encodable(text):
                return self._send(400, {"error": "text holds a character that cannot "
                                                 "be encoded (a lone surrogate)"})
            # The composer's text is data: `literal_text_args` drops the characters
            # the pane's tty would turn into a signal, and the reply counts them when
            # there are any, so a client can say so. Keys, Ctrl-C included, are
            # `/api/key`'s.
            attach = data.get("attach", [])
            if not isinstance(attach, list) or not all(isinstance(a, str) for a in attach):
                return self._send(400, {"error": "attach must be a list of paths"})
            found = [_upload_path(a) for a in attach]
            files = [f for f in found if f is not None]
            if len(files) != len(found):
                return self._send(400, {"error": "attach names a file that is not an upload"})
            win = next((w for w in windows if w["index"] == idx), None)
            dropped = len(text) - len(typeable(text))
            harness = (win.get("harness") or "claude") if win else ""
            kept = False
            with typing_into(target):
                # A failure ends the send here: no attachment and no Enter into a prompt
                # that may not hold the text.
                failed = type_text(target, text)
                if failed:
                    return self._send(502, {"error": f"sending the text failed: {failed}"})
                if files:
                    _attach(target, files, text, claude=harness == "claude")
                if data.get("submit", True):
                    if win and harness == "claude" and not win.get("shell") and (text or files):
                        # `_attach` types after the text, so the last file ends the input.
                        typed = str(files[-1]) if files else text
                        kept = not submit_prompt(self.cfg, idx, target, typed)
                    else:
                        if text and harness == "codex":
                            time.sleep(CODEX_COMPOSER_SETTLE_S)
                        tmux("send-keys", "-t", target, "Enter")
            if kept:
                # `kept`: the text is still in the session's input, so a client that put
                # it back in its composer would have it twice.
                return self._send(409, {"error": "not submitted: the message is still in "
                                                 "the session's input", "kept": True})
            return self._send(200, {"ok": True, **({"dropped_controls": dropped}
                                                   if dropped else {})})

        if path == "/api/key":
            name = data.get("key", "")
            key = KEYMAP.get(name) if isinstance(name, str) else None
            if not key:
                return self._send(400, {"error": "unknown key"})
            # A held key arrives as one request carrying its repeat count, not as one
            # request per repeat — `tmux send-keys -N` replays it without paying for
            # a process launch each time. Clamped because the count is client-supplied
            # and this server has no authentication: nothing reachable here should be
            # able to ask for an unbounded amount of work.
            try:
                count = int(data.get("count", 1))
            except (TypeError, ValueError, OverflowError):
                count = 1
            count = max(1, min(count, KEY_REPEAT_CAP))
            if count > 1:
                tmux("send-keys", "-N", str(count), "-t", target, key)
            else:
                tmux("send-keys", "-t", target, key)
            return self._send(200, {"ok": True})

        return self._send(404, {"error": "not found"})


def own_url(address) -> str:
    """The address a process on this host reaches the console at, from the socket it is bound to.

    An app session posts its `app_*` tools here (`THALAMUS_CONSOLE_URL`), and it runs on this
    host, so it is handed the bound socket, never the request's `Host`: behind `tailscale serve`
    that header names the tailnet host, whose port 80 answers nothing and whose `/console` mount
    the proxy strips before the console sees it (#516).
    """
    host, port = address[0], address[1]
    if host in ("", "0.0.0.0", "::"):
        host = "127.0.0.1"
    return f"http://[{host}]:{port}" if ":" in host else f"http://{host}:{port}"


def app_host(cfg: Config, console_url: str = "") -> app_sessions.Host:
    """The console's side of `app_sessions.Host`: tmux, the read view, the app source."""
    import json as _json

    from thalamus_console import app_source

    def source(method: str, rest: str, body=None, query: str = "", timeout=None):
        reply = app_source.forward(cfg.app_source, cfg.app_source_token_file, method, rest, query,
                                    None if body is None else _json.dumps(body).encode(), timeout)
        try:
            return reply.status, _json.loads(reply.body or b"null")
        except ValueError:
            return reply.status, None

    def activity(window: dict, session_id: str) -> dict:
        row = {**window, "session_id": session_id}
        try:
            attach_blocked([row])
        except Exception:  # noqa: BLE001
            return {"working": False, "waiting": False}
        return {"working": _window_working(window, session_id), "waiting": bool(row.get("blocked"))}

    def send(idx: int, text: str) -> None:
        target = f"{cfg.session}:{idx}"
        with typing_into(target):
            if typeable(text):
                tmux("send-keys", "-t", target, *literal_text_args(text))
            tmux("send-keys", "-t", target, "Enter")

    def feed(idx: int, since: int):
        _w, f, _reason = read_feed(cfg, idx)
        if f is None:
            return None
        with READ_LOCK:
            return f.session_id, f.since(since, 0), f.seq

    def waiting_text(idx: int) -> str:
        lines = [ln.strip() for ln in capture(cfg, idx).splitlines() if ln.strip()]
        for i, ln in enumerate(lines):
            if ln.lower().startswith(("do you want", "allow ")) and i > 0:
                return re.sub(r"^[^A-Za-z0-9]+", "", lines[i - 1])[:120] or ln[:120]
        return ""

    def tell(body: dict) -> dict:
        from thalamus_console import notify

        if cfg.notify_source is None:
            raise app_sessions.Refused(503, notify.unavailable(cfg.notify_dir)
                                       or "This console has no app source to notify for.")
        return cfg.notify_source.send(
            body, lambda handle: app_sessions.resolve(host, app_sessions.get(handle))["session_id"], cfg.waits)

    host = app_sessions.Host(
        source=source, known_scopes=known_scopes,
        offered_dirs=lambda: sorted(spawn_dirs(cfg)[1]),
        spawn=lambda scope, cwd, env, kickoff: do_spawn(cfg, scope, cwd, "", "claude", env, kickoff),
        windows=lambda: list_windows(cfg), activity=activity, send=send, feed=feed,
        close=lambda idx: close_window(cfg, idx), console_url=console_url, waiting_text=waiting_text,
        notify=tell)
    return host


def notify_groups(cfg: Config) -> tuple[dict, ...]:
    """Every kind of notification there is: the console's, and its app source's."""
    from thalamus_console import notify

    return notify.KINDS + (cfg.notify_source.groups() if cfg.notify_source else ())


def _start_notify_source(cfg: Config) -> SourceKinds | None:
    """Start asking the app source for its kinds, on a console that has one and can notify."""
    from thalamus_console import notify

    if not cfg.app_source or not cfg.notify_dir or notify.unavailable(cfg.notify_dir):
        return None
    kinds = SourceKinds(cfg.notify_dir, cfg.app_source, cfg.app_source_token_file)
    threading.Thread(target=kinds.run, name="notify-source", daemon=True).start()
    return kinds


def _start_waits(cfg: Config) -> Waits | None:
    """Start the background check, on a console that can notify and can tell that a
    session waits. It costs a window list and a few small files per check, and only
    while a device is on."""
    from thalamus_console import notify

    if not cfg.notify_dir or notify.unavailable(cfg.notify_dir) or dispatch_module() is None:
        return None

    def rows() -> list[dict]:
        windows = list_windows(cfg)
        attach_ledger_facts(windows)
        attach_blocked(windows)
        started = app_sessions.session_ids() if cfg.notify_source else set()
        for w in windows:
            w["from_app"] = w["session_id"] in started
        return windows

    waits = Waits(cfg.notify_dir, rows, source=cfg.notify_source)
    threading.Thread(target=waits.run, name="waits", daemon=True).start()
    return waits


def serve(cfg: Config, host: str = "127.0.0.1", port: int = DEFAULT_PORT) -> None:
    try:
        httpd = ConsoleServer((host, port), Handler)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        raise PortInUse(
            f"port {port} is already in use on {host} — most often a `thalamus console` "
            f"that is still running. Stop that one, or serve this one somewhere else "
            f"with `thalamus console --port <n>`."
        ) from exc
    httpd.config = cfg
    if cfg.fetch_interval_s > 0:
        threading.Thread(target=_fetch_loop, args=(cfg.fetch_interval_s,),
                         daemon=True).start()
    cfg.notify_source = _start_notify_source(cfg)
    cfg.waits = _start_waits(cfg)
    build = build_info()
    if build.get("vcs"):
        print(f"Serving {build.get('branch')}@{build.get('sha')} from {build.get('root')}")
    print(f"Control plane on http://{host}:{port}  (tmux session `{cfg.session}`)")
    if ANY_HOST in cfg.allowed_hosts:
        print("  ! --allow-host '*': answering every host, so a DNS-rebinding page can "
              "read and drive this console.")
    else:
        names = ["IP addresses", "localhost"]
        names += [n for n in [cfg.tailnet.get()] if n]
        names += [allowed_hostname(n) for n in cfg.allowed_hosts]
        print(f"  answering requests addressed to: {', '.join(names)}")
    if host not in ("127.0.0.1", "localhost", "::1"):
        print("  ! bound off-loopback and this server has NO authentication — "
              "anything that can reach it can drive your sessions.")
    print("Press Ctrl+C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        httpd.server_close()


def main(argv: list[str] | None = None) -> None:
    """`python3 -m thalamus_console.server`, and the file run directly.

    The bridge is documented to run under a bare `python3` with nothing installed,
    and that is only true if there is something to run: without an entry point the
    module imports, defines `serve`, and exits 0 without ever listening — which
    looks exactly like a server that started and said nothing.

    Deliberately not `thalamus console`. That command builds a `Config` from an
    installed package's notion of the project root and offers the expert layer's
    flags; this one takes the two arguments a bare bridge can honour and lets
    `Config.__post_init__` fall back to the checkout-less defaults.
    """
    ap = argparse.ArgumentParser(
        prog="python3 -m thalamus_console.server",
        description="The console's tmux bridge, without the expert layer.",
    )
    ap.add_argument("--host", default="127.0.0.1",
                    help="Bind address (default: localhost — there is no auth here)")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT,
                    help=f"Port (default: {DEFAULT_PORT})")
    args = ap.parse_args(argv)
    try:
        serve(Config(), host=args.host, port=args.port)
    except PortInUse as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
