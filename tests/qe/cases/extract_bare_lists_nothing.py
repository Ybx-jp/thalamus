"""`thalamus extract` with no project dir lists what is available, as its help says.

The `projects` help on `extract` reads "Claude Code project dir names. Omit to list what
is available." `_candidates_claude` instead prints "Specify project dir(s); `thalamus
bootstrap` lists what is available." and names no project dir at all.

**Control.** `thalamus bootstrap` with no project dir, over the same seeded root, names
the seeded project dir: the probe can see a listing when one is printed.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "src/thalamus/cli.py::_candidates_claude"


def _run(home: Path, *argv: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if not k.startswith("THALAMUS_")}
    env["HOME"] = str(home)
    env["THALAMUS_ARCHIVE_DIR"] = str(home / "archive")
    return subprocess.run([sys.executable, "-m", "thalamus", *argv], capture_output=True,
                          text=True, env=env, timeout=60, check=False)


def run() -> Finding | None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        proj = home / "projects" / "-home-you-code-x"
        proj.mkdir(parents=True)
        (proj / "abcd1234.jsonl").write_text(json.dumps(
            {"type": "user", "sessionId": "abcd1234",
             "message": {"role": "user", "content": "hi"}}) + "\n")
        root = str(home / "projects")
        control = _run(home, "bootstrap", "--projects-dir", root)
        if "-home-you-code-x" not in control.stdout:
            return Finding(
                failure_class=FailureClass.COLLAPSED_SENTINEL,
                summary="control: bootstrap's listing did not name the seeded project dir",
                witness=f"control stdout={control.stdout[-200:]!r}",
                site=_SITE,
            )
        proc = _run(home, "extract", "--projects-dir", root)
    if "-home-you-code-x" in proc.stdout:
        return None
    return Finding(
        failure_class=FailureClass.DOC_CODE_DRIFT,
        summary="`thalamus extract` with no project dir lists nothing, against its help",
        witness=f"exit={proc.returncode} stdout={proc.stdout.strip()!r}",
        site=_SITE,
    )


CASE = Case(
    name="extract-without-projects-lists-nothing",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.DOC_CODE_DRIFT, FailureClass.COLLAPSED_SENTINEL),
    summary="`thalamus extract` with no project dir lists the available project dirs",
    run=run,
    issue=648,
)
