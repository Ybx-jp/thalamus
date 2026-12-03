"""The guards-armed check when `role-guard.sh` is wired twice, a stale copy first.

Claude Code runs every matching hook and a single deny blocks the call, so a working
`role-guard.sh` in one settings file enforces the boundary whatever a stale wiring in
another (a moved checkout) does. The preflight must report the guard armed.

Positive control: the working wiring alone is reported armed.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_ROOT = Path(__file__).resolve().parents[3]
_GUARD = _ROOT / "src/thalamus/harness/hooks/claude-code/role-guard.sh"
_SITE = "src/thalamus/harness/preflight.py::check_guards"


def _settings(path: Path, command: str) -> Path:
    path.write_text(json.dumps({"hooks": {"PreToolUse": [
        {"matcher": "Edit|Write|NotebookEdit",
         "hooks": [{"type": "command", "command": command}]}]}}))
    return path


def run() -> Finding | None:
    from thalamus.harness import preflight  # noqa: PLC0415

    saved = os.environ.get("THALAMUS_CONFIG_DIR")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "config"
        (root / "experts").mkdir(parents=True)
        (root / "ownership.json").write_text(json.dumps(
            {"oracle": {"glob": "*/tests/qe/*", "owner": "qe", "reason": "the oracle"}}))
        os.environ["THALAMUS_CONFIG_DIR"] = str(root)
        try:
            good = _settings(Path(tmp) / "project.json", str(_GUARD))
            stale = _settings(Path(tmp) / "user.json",
                              "/moved/checkout/hooks/claude-code/role-guard.sh")
            control = preflight.check_guards("main", preflight.wired_hooks([good]), {}, "", root)
            both = preflight.check_guards("main", preflight.wired_hooks([stale, good]), {}, "",
                                          root)
        finally:
            if saved is None:
                os.environ.pop("THALAMUS_CONFIG_DIR", None)
            else:
                os.environ["THALAMUS_CONFIG_DIR"] = saved
    if control.ok is not True:
        return Finding(FailureClass.COLLAPSED_SENTINEL,
                       "control failed: the working role-guard.sh alone was not reported armed",
                       f"ok={control.ok} {control.detail}", _SITE)
    if both.ok is not True:
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "a working role-guard.sh wired after a stale one is reported unarmed",
                       f"stale then working: ok={both.ok} {both.detail}", _SITE)
    return None


CASE = Case(name="preflight-guard-armed-by-any-wiring", tier=Tier.FAST,
            substrate=(Substrate.HERMETIC, Substrate.NEEDS_JQ),
            classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
            summary="a working role-guard.sh is not reported unarmed because a stale wiring "
                    "precedes it", run=run, issue=521)
