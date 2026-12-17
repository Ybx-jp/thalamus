"""`thalamus init --check` must not count a live session's tool calls as sessions that
ended undistilled.

Issue #611. `thalamus_require_binaries` (hooks/claude-code/resolve-scope.sh) writes one
line to `~/.thalamus/logs/hook-failures.log` per failing hook run, and
`install.recorded_hook_failures` reports the line count as "N ended undistilled". The
helper was written for SessionEnd (20f5c59), but budget.sh runs it on every tool call,
so three tool calls with jq off PATH read back as three lost sessions while no session
has ended.

Driven against the real budget.sh under a throwaway HOME and a PATH holding only the
binaries the hook needs before jq.

**Control.** The record exists at all: the check is not ok after the runs, so a pass
cannot come from budget.sh never reaching the helper.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "src/thalamus/harness/hooks/claude-code/resolve-scope.sh::thalamus_record_failure"
_HOOKS = Path(__file__).resolve().parents[3] / "src" / "thalamus" / "harness" / "hooks" / "claude-code"


def run() -> Finding | None:
    tmp = Path(tempfile.mkdtemp(prefix="qe-hook-failures-"))
    home = tmp / "home"
    home.mkdir()
    sparse = tmp / "bin"
    sparse.mkdir()
    for name in ("bash", "dirname", "cat", "mkdir", "date", "basename", "grep"):
        found = shutil.which(name)
        if found:
            (sparse / name).symlink_to(found)
    env = {"HOME": str(home), "PATH": str(sparse)}
    for _ in range(3):
        subprocess.run(["bash", str(_HOOKS / "budget.sh")], env=env, timeout=30,
                       input='{"session_id":"one-live-session","tool_name":"Bash"}',
                       text=True, capture_output=True)
    check = subprocess.run(
        [sys.executable, "-c",
         "from thalamus.harness.install import recorded_hook_failures as r;"
         "c = r(); print(c.ok); print(c.detail.split(' — ')[0])"],
        env={**os.environ, "HOME": str(home)}, capture_output=True, text=True, timeout=60,
    )
    shutil.rmtree(tmp, ignore_errors=True)
    lines = check.stdout.splitlines()
    if len(lines) < 2:
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="control: recorded_hook_failures could not be read",
            witness=f"rc={check.returncode} stderr={check.stderr.strip()[-200:]}",
            site=_SITE,
        )
    ok, head = lines[0], lines[1]
    if "ended undistilled" not in head:
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="three tool calls of one live session read back as sessions that ended undistilled",
        witness=f"3 budget.sh runs, 0 ended sessions -> init --check: {head}",
        site=_SITE,
    )


CASE = Case(
    name="hook-failure-record-counts-tool-calls-as-lost-sessions",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="init --check counts only ended sessions as lost to a missing binary",
    run=run,
    issue=611,
)
