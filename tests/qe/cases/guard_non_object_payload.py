"""A PreToolUse guard handed a whitespace-only or non-object JSON payload must block.

Regression guard for #615. `thalamus_read_guard_input` (hooks/claude-code/resolve-scope.sh)
exists so that a guard which cannot read its payload exits 2 rather than dying with a
code Claude Code reads as "run the call". A reader that tests only `jq .` accepts a
payload of one space (an empty stream) and any JSON value that is not an object, and
role-guard.sh then exits 0 on the space and 5 on `[]` — jq dying on `.tool_name` under
`set -e` — without having looked at a tool call. The reader now requires
`jq -e -s 'length == 1 and (.[0] | type) == "object"'` and exits 2 otherwise; this case
passes when both payloads block.

**Control.** A malformed payload, which the reader catches either way, exits 2 from the
same guard, so the rig can see a block.

**Shown red.** Against 136cee4's parent, where the reader ran `jq .`, the case fails with
`role-guard.sh whitespace rc=0, array rc=5 (block is 2)`. To repeat it, restore that
`jq .` line in `thalamus_read_guard_input`.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "src/thalamus/harness/hooks/claude-code/resolve-scope.sh::thalamus_read_guard_input"
_GUARD = (Path(__file__).resolve().parents[3] / "src" / "thalamus" / "harness" / "hooks"
          / "claude-code" / "role-guard.sh")


def _rc(payload: str) -> int:
    env = {**os.environ, "HOME": tempfile.mkdtemp(prefix="qe-guard-shape-")}
    env.pop("THALAMUS_SANDBOX", None)
    return subprocess.run(["bash", str(_GUARD)], input=payload, text=True,
                          capture_output=True, env=env, timeout=30).returncode


def run() -> Finding | None:
    control = _rc('{"tool_name": "Write", broken')
    if control != 2:
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="control: a malformed payload did not block",
            witness=f"malformed rc={control}",
            site=_SITE,
        )
    space, array = _rc(" "), _rc("[]")
    if space == 2 and array == 2:
        return None
    return Finding(
        failure_class=FailureClass.FAILED_OPEN,
        summary="role-guard.sh exits non-blocking on a payload it cannot read",
        witness=f"role-guard.sh whitespace rc={space}, array rc={array} (block is 2)",
        site=_SITE,
    )


CASE = Case(
    name="guard-non-object-payload-fails-open",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.FAILED_OPEN, FailureClass.COLLAPSED_SENTINEL),
    summary="a guard blocks a whitespace-only or non-object payload",
    run=run,
    issue=615,
    fixed=True,
)
