"""The hooks' config root must be the CLI's for a `~user/...` THALAMUS_CONFIG_DIR.

Issue #613. `thalamus_config_root` (hooks/claude-code/resolve-scope.sh) is "the bash
mirror of contract/manifest.config_root", and tests/test_config_root.py holds that both
"must resolve the same directory from the same value". Python expands the value with
`expanduser`, which reads `~root/x` as root's home; the hook replaces the leading `~`
with `$HOME` and keeps the rest, giving `$HOME` + `root/x`.

**Control.** `~/notes` resolves alike on both sides, so a pass is not a rig that never
compares.
"""

from __future__ import annotations

import os
import pwd
import subprocess
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "src/thalamus/harness/hooks/claude-code/resolve-scope.sh::thalamus_config_root"
_LIB = (Path(__file__).resolve().parents[3] / "src" / "thalamus" / "harness" / "hooks"
        / "claude-code" / "resolve-scope.sh")


def _both(home: str, value: str) -> tuple[str, str]:
    saved = {k: os.environ.get(k) for k in ("HOME", "THALAMUS_CONFIG_DIR")}
    os.environ["HOME"], os.environ["THALAMUS_CONFIG_DIR"] = home, value
    try:
        from thalamus.contract import paths
        python_side = str(paths.config_root())
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    bash_side = subprocess.run(
        ["bash", "-c", f'. "{_LIB}"; thalamus_config_root'],
        env={"HOME": home, "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
             "THALAMUS_CONFIG_DIR": value},
        capture_output=True, text=True, timeout=30).stdout
    return python_side.replace(home, "<HOME>"), bash_side.replace(home, "<HOME>")


def run() -> Finding | None:
    home = tempfile.mkdtemp(prefix="qe-cfg-tilde-")
    py, sh = _both(home, "~/notes")
    if py != sh:
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="control: ~/notes resolved differently",
            witness=f"python={py} bash={sh}",
            site=_SITE,
        )
    user = pwd.getpwuid(0).pw_name
    py, sh = _both(home, f"~{user}/thalamus-config")
    if py == sh:
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="the hooks and the CLI resolve a ~user config override to different directories",
        witness=f"~{user}/thalamus-config -> python={py} bash={sh}",
        site=_SITE,
    )


CASE = Case(
    name="hook-config-root-tilde-user-diverges",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="thalamus_config_root and paths.config_root agree on a ~user override",
    run=run,
    issue=613,
)
