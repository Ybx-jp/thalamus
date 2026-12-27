"""A block decision survives a guard ledger that cannot be written.

`graph-guard.sh` logs every decision before acting on it, and `log_event` runs
`mkdir -p "$HOME/.thalamus/guards"` bare under `set -e`. When that path cannot be a
directory — a file sits there, which one unmarked Bash call from the pin itself can
arrange — the guard dies with exit 1 between deciding to block and exiting 2. Exit 1 is
not the blocking code, so the connection it decided to refuse proceeds:
`resolve-scope.sh`'s own reasoning about the read prologue ("not one of those codes is
the blocking code") applies here unchanged.

Positive control: the same command with a writable `$HOME` exits 2.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_GUARD = (Path(__file__).resolve().parents[3]
          / "src/thalamus/harness/hooks/claude-code/graph-guard.sh")
_CONNECT = ("python -c 'from thalamus.substrate.writer import connect; "
            "connect().V().count().next()'")


def _exit(home: str) -> int:
    env = dict(os.environ)
    env["HOME"] = home
    env["THALAMUS_SCOPE"] = "architect"
    for key in ("CLAUDE_CODE_AGENT", "THALAMUS_SANDBOX"):
        env.pop(key, None)
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": _CONNECT},
                          "cwd": "/tmp", "session_id": "qe-ledger"})
    return subprocess.run(["bash", str(_GUARD)], input=payload, capture_output=True,
                          text=True, env=env, timeout=30, check=False).returncode


def run() -> Finding | None:
    with tempfile.TemporaryDirectory() as ok_home, tempfile.TemporaryDirectory() as bad_home:
        control = _exit(ok_home)
        if control != 2:
            return Finding(
                failure_class=FailureClass.COLLAPSED_SENTINEL,
                summary="the inline connect() was not refused with a writable ledger",
                witness=f"control exit={control}",
                site="src/thalamus/harness/hooks/claude-code/graph-guard.sh",
            )
        (Path(bad_home) / ".thalamus").mkdir()
        (Path(bad_home) / ".thalamus" / "guards").write_text("")
        code = _exit(bad_home)
    if code == 2:
        return None
    return Finding(
        failure_class=FailureClass.FAILED_OPEN,
        summary="graph-guard.sh exits non-blocking on a call it decided to refuse when "
                "~/.thalamus/guards cannot be created",
        witness=f"ledger path is a file: exit={code}",
        site="src/thalamus/harness/hooks/claude-code/graph-guard.sh",
    )


CASE = Case(
    name="graph-guard-ledger-failopen",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_JQ,),
    classes=(FailureClass.FAILED_OPEN, FailureClass.COLLAPSED_SENTINEL),
    summary="a refused graph connection stays refused when the guard ledger cannot be "
            "written",
    run=run,
    issue=681,
)
