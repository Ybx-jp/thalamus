"""The hooks-runnable check on a command spelled with `$HOME`.

Claude Code runs a hook command through the shell, which expands `$HOME`, so
`$HOME/hooks/ok.sh` naming an executable file runs. The preflight must not tell the
user it cannot.

Positive control: the same script wired by its absolute path is reported runnable.

**Driven red.** Against the shipped defect (`8364f43`) the case gave `ok=False 1 wired hook
script(s) cannot run: $HOME/hooks/ok.sh`. To repeat it, make `_executable` replace only
`CLAUDE_PROJECT_DIR` in the command.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "src/thalamus/harness/preflight.py::_executable"


def run() -> Finding | None:
    from thalamus.harness import preflight  # noqa: PLC0415

    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        script = home / "hooks" / "ok.sh"
        script.parent.mkdir()
        script.write_text("#!/bin/sh\nexit 0\n")
        script.chmod(0o755)
        env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}

        def check(command: str):
            wired = [preflight.Wired("PreToolUse", "", command, home / "settings.json")]
            return preflight.check_hooks_runnable(wired, env, "/nonexistent-project")

        control = check(str(script))
        command = "$HOME/hooks/ok.sh"
        shell = subprocess.run(["sh", "-c", command], env=env).returncode
        result = check(command)
    if control.ok is not True or shell != 0:
        return Finding(FailureClass.COLLAPSED_SENTINEL,
                       "control failed: the absolute spelling was not runnable, or the "
                       "shell could not run the $HOME spelling",
                       f"control ok={control.ok} shell exit={shell}", _SITE)
    if result.ok is not True:
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "a $HOME hook command the shell runs is reported unable to run",
                       f"ok={result.ok} " + result.detail.replace(str(home), "<tmp>"), _SITE)
    return None


CASE = Case(name="preflight-hook-command-expands-home", tier=Tier.FAST,
            substrate=(Substrate.HERMETIC,),
            classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
            summary="a hook command spelled with $HOME that runs is reported runnable",
            run=run, issue=523, fixed=True)
