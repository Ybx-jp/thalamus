"""An expert pin's inline connect() behind a transparent prefix is still an invocation.

`graph-guard.sh`'s data test asks "is anything invoked that could open the connection",
anchored at the start of a line, after `; `/`& `/`| `, or after `$(`. The anchor knows
leading `VAR=value` runs and nothing else, so `env python -c '<connect>'`,
`nohup …`, `exec …`, and `ls;python …` (separator with no space) carry the marker on
the command line and are passed as `textedit` — data — under an expert pin. None of
them is among the header's named misses, and the script walk in the same file already
treats `env|time|nohup|exec|command` as transparent.

Positive control: the bare `python -c '<connect>'` is refused, so a green run is not
an unconditionally-allowing guard.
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
_PREFIXED = (f"env {_CONNECT}", f"nohup {_CONNECT}", f"exec {_CONNECT}", f"ls;{_CONNECT}")


def _exit(command: str, home: str) -> int:
    env = dict(os.environ)
    env["HOME"] = home
    env["THALAMUS_SCOPE"] = "architect"
    for key in ("CLAUDE_CODE_AGENT", "THALAMUS_SANDBOX"):
        env.pop(key, None)
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command},
                          "cwd": "/tmp", "session_id": "qe-prefixed"})
    return subprocess.run(["bash", str(_GUARD)], input=payload, capture_output=True,
                          text=True, env=env, timeout=30, check=False).returncode


def run() -> Finding | None:
    with tempfile.TemporaryDirectory() as home:
        control = _exit(_CONNECT, home)
        if control != 2:
            return Finding(
                failure_class=FailureClass.COLLAPSED_SENTINEL,
                summary="the bare inline connect() was not refused, so the prefixed "
                        "rows below would prove nothing",
                witness=f"control exit={control}",
                site="src/thalamus/harness/hooks/claude-code/graph-guard.sh",
            )
        allowed = [c.split("python", 1)[0] for c in _PREFIXED if _exit(c, home) != 2]
    if not allowed:
        return None
    return Finding(
        failure_class=FailureClass.BOUNDARY_LEAK,
        summary="an expert pin's inline connect() behind a transparent prefix or an "
                "unspaced separator is passed as text by graph-guard.sh",
        witness="allowed prefixes: " + ", ".join(repr(p) for p in allowed),
        site="src/thalamus/harness/hooks/claude-code/graph-guard.sh",
    )


CASE = Case(
    name="graph-guard-prefixed-invocation",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_JQ,),
    classes=(FailureClass.BOUNDARY_LEAK, FailureClass.COLLAPSED_SENTINEL),
    summary="env/nohup/exec-prefixed or unspaced-separator inline connect() is refused "
            "under an expert pin",
    run=run,
    issue=679,
)
