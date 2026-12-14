"""A session stopped while it is starting keeps its window, and no later stop closes it (#580).

docs/console-apps.md, *Starting one from the source*: "`POST /api/sessions/<handle>/stop` |
closes it; it has ended". The console opens the session's tmux window at spawn, but
`app_sessions.resolve` finds that window only through the pin-ledger row the SessionStart hook
writes later, and answers "not live" for any record whose `closed_ms` is set. A stop in between
sets `closed_ms` and closes nothing; once the hook pins the window, every further stop resolves
"not live" too, so the agent keeps running with nothing left that can close it.

The probe drives the module in process against a host in memory: start, stop while `starting`,
append the hook's ledger row, stop again. **Control:** the same host, stopped after the row is in
the ledger, closes the window, so an open pane cannot be a host whose close never lands.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "packages/thalamus-console/src/thalamus_console/app_sessions.py::stop"


def _drive(stop_while_starting: bool) -> tuple[list, list]:
    from thalamus_console import app_sessions as s
    from thalamus_console.app_sessions import Host

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        saved = {k: os.environ.get(k) for k in ("THALAMUS_APPS_DIR", "THALAMUS_GUARDS_DIR")}
        os.environ["THALAMUS_APPS_DIR"] = str(tmp / "apps")
        os.environ["THALAMUS_GUARDS_DIR"] = str(tmp / "guards")
        try:
            pins = tmp / "pins.jsonl"
            pins.write_text("")
            panes: dict = {}
            closed: list = []

            def spawn(scope, cwd, env, kickoff):
                panes["%1"] = {"index": 1, "name": scope, "pane_id": "%1"}
                return True, "ok"

            def close(idx):
                closed.append(idx)
                panes.pop("%1", None)

            h = Host(source=lambda *a, **k: (404, {}), known_scopes=lambda: ["writer"],
                     offered_dirs=lambda: [os.path.realpath(tmp)], spawn=spawn,
                     windows=lambda: [dict(p) for p in panes.values()],
                     activity=lambda w, sid: {"working": True, "waiting": False},
                     send=lambda i, t: None, feed=lambda i, since: None, close=close,
                     pins_path=pins, now=lambda: 1_000_000.0)
            hd = s.start(h, "notes", {"scope": "writer", "dir": str(tmp), "message": "go"})["handle"]
            if stop_while_starting:
                s.stop(h, hd)
            with pins.open("a") as fh:
                fh.write(json.dumps({"session_id": "sess-1", "tmux_pane": "%1", "app_session": hd}) + "\n")
            s.stop(h, hd)
            return closed, sorted(panes)
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def run() -> Finding | None:
    control = _drive(stop_while_starting=False)
    if control != ([1], []):
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="a stop after the ledger row did not close the window, so the probe cannot tell "
                    "a stranded window from a host whose close never lands",
            witness=f"control closed={control[0]!r} open={control[1]!r}",
            site=_SITE,
        )
    closed, still_open = _drive(stop_while_starting=True)
    if (closed, still_open) == ([1], []):
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="a session stopped while starting keeps its window after the hook pins it, and a "
                "second stop does not close it",
        witness=f"stop while starting, then stop once pinned: closed={closed!r} open={still_open!r}",
        site=_SITE,
    )


CASE = Case(
    name="app-session-stop-while-starting-strands-window",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="stopping an app session closes its window, including one stopped before the "
            "SessionStart hook pinned it",
    run=run,
    issue=580,
)
