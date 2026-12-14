"""A guard block in the same second as the last poll, but after it, reaches no status (#578).

docs/console-apps.md, *Watching one*: "`refusals` are the guard blocks it hit since `since`."
`app_sessions.status` turns the cursor's millisecond clock into a whole-second ISO string and
`refusals` keeps a guard row only when its `ts` sorts strictly after it. The guard hooks stamp
`ts` with `date -u +%Y-%m-%dT%H:%M:%SZ`, whole seconds, so a block written later in the second
the previous poll ran in compares equal to the cursor and is dropped by this poll and by every
later one.

The probe drives the module in process against a host in memory: start, poll at 10:00:05.200,
write one block stamped 10:00:05Z for the session, poll again at 10:00:06.000 with the first
cursor. **Control:** the same block stamped 10:00:06Z must be reported by the same second poll,
so an empty list cannot be a probe that sees no guard rows at all.
"""

from __future__ import annotations

import calendar
import json
import os
import tempfile
import time
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "packages/thalamus-console/src/thalamus_console/app_sessions.py::refusals"


def _second_poll(block_ts: str) -> list:
    from thalamus_console import app_sessions as s
    from thalamus_console.app_sessions import Host

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guards = tmp / "guards"
        guards.mkdir()
        saved = {k: os.environ.get(k) for k in ("THALAMUS_APPS_DIR", "THALAMUS_GUARDS_DIR")}
        os.environ["THALAMUS_APPS_DIR"] = str(tmp / "apps")
        os.environ["THALAMUS_GUARDS_DIR"] = str(guards)
        try:
            pins = tmp / "pins.jsonl"
            pins.write_text("")
            clock = [calendar.timegm(time.strptime("2026-12-13T10:00:05", "%Y-%m-%dT%H:%M:%S")) + 0.2]
            panes: dict = {}

            def spawn(scope, cwd, env, kickoff):
                panes["%1"] = {"index": 1, "name": scope, "pane_id": "%1"}
                with pins.open("a") as fh:
                    fh.write(json.dumps({"session_id": "sess-1", "tmux_pane": "%1",
                                         "app_session": env["THALAMUS_APP_SESSION"]}) + "\n")
                return True, "ok"

            h = Host(source=lambda *a, **k: (404, {}), known_scopes=lambda: ["writer"],
                     offered_dirs=lambda: [os.path.realpath(tmp)], spawn=spawn,
                     windows=lambda: [dict(p) for p in panes.values()],
                     activity=lambda w, sid: {"working": False, "waiting": False},
                     send=lambda i, t: None, feed=lambda i, since: None, close=lambda i: None,
                     pins_path=pins, now=lambda: clock[0])
            hd = s.start(h, "notes", {"scope": "writer", "dir": str(tmp)})["handle"]
            first = s.status(h, hd)
            (guards / "2026-12.jsonl").write_text(json.dumps(
                {"ts": block_ts, "verdict": "block", "session_id": "sess-1", "tool": "Bash"}) + "\n")
            clock[0] += 0.8
            return [r.get("tool") for r in s.status(h, hd, first["cursor"])["refusals"]]
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def run() -> Finding | None:
    control = _second_poll("2026-12-13T10:00:06Z")
    if control != ["Bash"]:
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="the control block one second after the poll was not reported, so the probe "
                    "cannot tell a dropped block from a probe that reads no guard rows",
            witness=f"control refusals={control!r}",
            site=_SITE,
        )
    got = _second_poll("2026-12-13T10:00:05Z")
    if got == ["Bash"]:
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="a guard block stamped in the same second as the previous poll, after it, is in "
                "no session status's refusals",
        witness=f"block at 10:00:05Z after a poll at 10:00:05.200: refusals={got!r} (control at "
                f"10:00:06Z: {control!r})",
        site=_SITE,
    )


CASE = Case(
    name="app-session-refusals-drop-same-second-block",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="a session status's refusals carry every guard block after the cursor, including "
            "one in the cursor's own second",
    run=run,
    issue=578,
)
