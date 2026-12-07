"""A dispatch's git output reaches the console cut to its last 4000 characters.

`board_dispatch.run` keeps `(stdout + stderr)[-4000:]`, and every git read in the module goes
through it. docs/console.md promises `GET dispatch/<id>/diff` returns "the change as unified
diff"; a change longer than 4000 characters arrives as its tail, starting mid-line with no
`diff --git` header. The same cut feeds `measure()`'s ownership diff, so a file owned by another
scope that sorts early among many changed files is never looked at.

**Control.** A change shorter than the cut must come back exactly as `git diff` prints it, so a
mismatch on the long one is the cut and not the probe comparing the wrong things.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "packages/thalamus-console/src/thalamus_console/board_dispatch.py::run"


def _git(cwd: Path, *a: str) -> str:
    return subprocess.run(["git", "-c", "user.name=qe", "-c", "user.email=qe@example.invalid", *a],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout


def _diff(tmp: Path, fid: str, body: str) -> tuple[str, str]:
    from thalamus_console import board_dispatch as bd

    wt = tmp / fid
    wt.mkdir()
    _git(wt, "init", "-q", "-b", "main")
    (wt / "README").write_text("base\n")
    _git(wt, "add", "-A")
    _git(wt, "commit", "-qm", "base")
    base = _git(wt, "rev-parse", "HEAD").strip()
    (wt / "src").mkdir()
    (wt / "src" / "fix.py").write_text(body)
    _git(wt, "add", "-A")
    _git(wt, "commit", "-qm", "the fix")
    rec = {"finding": {"id": fid}, "state": "fix_ready", "worktree": str(wt), "base_sha": base, "pr": None}
    p = tmp / "board" / "dispatch" / f"{fid}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rec))
    return bd.diff(None, fid)["diff"], _git(wt, "diff", f"{base}...HEAD")


def run() -> Finding | None:
    prior = os.environ.get("THALAMUS_BOARD_DIR")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["THALAMUS_BOARD_DIR"] = str(Path(tmp) / "board")
        try:
            got_s, full_s = _diff(Path(tmp), "short", "x = 1\n")
            got, full = _diff(Path(tmp), "long", "".join(
                f"line {i} of the fix, long enough to matter\n" for i in range(300)))
        finally:
            if prior is None:
                os.environ.pop("THALAMUS_BOARD_DIR", None)
            else:
                os.environ["THALAMUS_BOARD_DIR"] = prior
    if got_s != full_s:
        return Finding(FailureClass.COLLAPSED_SENTINEL, "control: a short change did not come back as git prints it",
                       witness=f"short: {len(got_s)} of {len(full_s)} characters", site=_SITE)
    if got == full:
        return None
    return Finding(FailureClass.DOC_CODE_DRIFT,
                   "See the change returns the tail of the diff, not the change as unified diff",
                   witness=f"long: {len(got)} of {len(full)} characters; starts {got[:12]!r}",
                   site=_SITE)


CASE = Case(
    name="board-dispatch-change-cut-to-4000-characters",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.DOC_CODE_DRIFT, FailureClass.COLLAPSED_SENTINEL),
    summary="a dispatch's change reaches See the change and the ownership diff whole",
    run=run,
    issue=553,
)
