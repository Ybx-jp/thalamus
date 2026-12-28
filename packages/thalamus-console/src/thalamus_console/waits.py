"""Notify the operator's devices when a session stops to wait for them, with no page open.

`blocked` on a window row is the harness's own word that the session waits on the
operator, but it is worked out only when somebody asks for the window list. `Waits` asks
every `CHECK_S` from a thread of its own, and only while a device would be told.

One *wait* is one session and the moment its status turned to waiting. The moment is part
of its name because two prompts in a row can have 40 ms of work between them: a check that
only looked for the session leaving the state would take the second for the first.

A wait is told once per device, when it has lasted `SETTLE_S` and is not in view. *In
view* is what a page reports with its poll (`viewing`): the session is open on a visible
page that somebody used in the last `IDLE_S`, so a computer left open on a session does not
silence the phone. A wait still open is told `LEFT_S` after its page was left, or as soon
as a page that stayed on it has gone `IDLE_S` unused.

What was told is kept in `told.json`, because a deploy restarts the console and every
session still waiting would otherwise be told again. A device the push service did not
answer for is tried again, less and less often, for as long as the wait lasts.

An app source can declare that a kind of its own covers the sessions it started
(`notify_source.py`). Their waits are then the source's to tell and that kind's switch
decides, and the check tells them only while the source is not answering.
"""

from __future__ import annotations

import contextlib
import json
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from thalamus_console import notify

if TYPE_CHECKING:
    from thalamus_console.notify_source import SourceKinds

CHECK_S = 2.0
# Before the first check, so a page that was open across a restart has reported again.
START_S = 10.0
SETTLE_S = 5.0
IDLE_S = 120.0
LEFT_S = 60.0
RETRY_S = 30.0
RETRY_MAX_S = 600.0
# Waits remembered as told. Far more than can be waiting at once, and an end to the file.
MAX_TOLD = 200


def message(row: dict, began: float) -> dict:
    """What the device shows, which can be on a lock screen: who waits and in which
    project, never what was asked."""
    project = str(row.get("project") or "")[:80]
    ask = "waiting for your answer"
    return {"title": f"{str(row.get('name') or 'A session')[:80]} needs you",
            "body": f"{project} · {ask}" if project else ask.capitalize(),
            # The wait's own tag: another wait never replaces it, and a retry of a send
            # that had arrived after all does.
            "tag": f"wait-{row['session_id']}-{int(began * 1000)}",
            "url": f"./#session={row['session_id']}"}


class Waits:
    """`rows` is the window list with `session_id`, `project`, `blocked`, `blocked_since`
    and `from_app` (an app source started it) on each row. The check tells a wait once to
    each device that was on when it began, after it has settled, and not while it is in
    view (A0372, cites-as-live)."""

    def __init__(self, state_dir: Path, rows: Callable[[], list[dict]],
                 now: Callable[[], float] = time.time, source: SourceKinds | None = None) -> None:
        self._dir, self._rows, self._now, self._source = state_dir, rows, now, source
        self._lock = threading.Lock()
        # Held across a send: the source and the check must not both tell one wait.
        self._telling = threading.Lock()
        # session id -> when a page in use last showed it, when that page was last
        # touched, and whether that page has since gone untouched for IDLE_S.
        self._views: dict[str, dict] = {}
        # session id -> {"since", "to": [device id]}
        self._told: dict[str, dict[str, Any]] = {}
        # session id -> (the wait's beginning, not before, delay)
        self._retry: dict[str, tuple[float, float, float]] = {}
        # A file that cannot be read costs one repeat of each wait still open.
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            for sid, t in json.loads(self._path.read_text(encoding="utf-8"))["told"].items():
                self._told[sid] = {"since": float(t["since"]), "to": [str(d) for d in t["to"]]}

    @property
    def _path(self) -> Path:
        return self._dir / "told.json"

    # ---- what is in view ----

    def viewing(self, session_id: str, idle_s: float) -> None:
        """A visible page has this session open and was last used `idle_s` ago."""
        now = self._now()
        used = now - max(0.0, idle_s)
        with self._lock:
            view = self._views.get(session_id)
            if idle_s < IDLE_S:
                self._views[session_id] = {"seen": now, "idle": False,
                                           "used": max(used, view["used"] if view else used)}
            elif view and used >= view["used"] - 1:
                # The page last used is the one now idle. A second page left open on the
                # session says nothing about one that was used after it.
                view["idle"] = True
            for sid in [s for s, v in self._views.items() if now - v["seen"] > LEFT_S]:
                del self._views[sid]

    def in_view(self, session_id: str) -> bool:
        with self._lock:
            view = self._views.get(session_id)
            return bool(view and not view["idle"] and self._now() - view["seen"] < LEFT_S)

    # ---- the check ----

    def _groups(self) -> notify.Groups:
        return notify.KINDS + (self._source.groups() if self._source else ())

    def check(self) -> None:
        groups, covering = self._groups(), self._source.covering() if self._source else ""
        if not any(notify.recipients(self._dir, kind, groups=groups)
                   for kind in (notify.SESSION_WAITING, covering) if kind):
            return
        for row in self._rows():
            sid, began = row.get("session_id"), row.get("blocked_since")
            # Without the moment it began, one wait cannot be told from the next.
            if row.get("blocked") and sid and began:
                self._consider(row, sid, float(began))

    def _consider(self, row: dict, sid: str, began: float) -> None:
        now, kind = self._now(), notify.SESSION_WAITING
        if now - began < SETTLE_S or self.in_view(sid):
            return
        if self._source and row.get("from_app") and self._source.covering():
            if self._source.answering():
                return
            kind = self._source.covering()
        since, not_before, delay = self._retry.get(sid, (began, 0.0, RETRY_S))
        if since != began:
            not_before, delay = 0.0, RETRY_S
        if now < not_before:
            return
        _sent, failed, why = self.tell(sid, began, kind, message(row, began))
        if failed:
            self._retry[sid] = (began, now + delay, min(delay * 2, RETRY_MAX_S))
            print(f"! a notification was not sent, trying again in {delay:.0f} s: {why}",
                  file=sys.stderr)
        else:
            self._retry.pop(sid, None)

    def began(self, session_id: str) -> float | None:
        """When the wait this session is in began, or None when it is in none."""
        row = next((r for r in self._rows() if r.get("session_id") == session_id), {})
        return float(row["blocked_since"]) if row.get("blocked") and row.get("blocked_since") else None

    def tell(self, sid: str, began: float, kind: str, message: dict) -> tuple[int, int, str]:
        """Send this wait's message to the devices that have not had it: how many took it,
        how many failed, and why the last one did."""
        with self._telling:
            # The stamp holds still for as long as one wait lasts and is new for the next one
            # (A0370, cites-as-live).
            told: dict[str, Any] = self._told.get(sid, {})
            if told.get("since") != began:
                told = {"since": began, "to": []}
            owed = [d for d in notify.recipients(self._dir, kind, began, self._groups())
                    if d not in told["to"]]
            if not owed:
                return 0, 0, ""
            sent, failed, why = notify.send_all(self._dir, owed, message)
            told["to"].extend(sent)
            self._told.pop(sid, None)          # so the newest are last, for MAX_TOLD
            self._told[sid] = told
            for old in list(self._told)[:-MAX_TOLD]:
                del self._told[old]
            # Last, and after memory has it: a file that cannot be written must not mean a
            # repeat every two seconds.
            notify.write(self._path, (json.dumps({"version": 1, "told": self._told}) + "\n").encode())
            return len(sent), failed, why

    def run(self) -> None:
        """Check for ever. One failed check is reported once and does not end it."""
        time.sleep(START_S)
        said = ""
        while True:
            try:
                self.check()
                said = ""
            except Exception as exc:  # noqa: BLE001 — nothing else would restart this thread
                if repr(exc) != said:
                    said = repr(exc)
                    print(f"! the check for waiting sessions failed: {said}", file=sys.stderr)
            time.sleep(CHECK_S)
