"""`--uninstall` says `~/.thalamus/` is untouched; it must not then remove files from it.

`run()` closes an uninstall with "Your graph, ~/.thalamus/ and the transcript archive are
untouched", the sentence README.md and docs/getting-started.md also make. Since
`740c26e1` (and `fb6b1e98` for the hook library) `uninstall()` removes the interpreter
record and the hook-library record, both of which live in `~/.thalamus/`. Removing them
may well be right — they are wiring — but the user is told the opposite of what ran.

Hermetic: a child with `HOME` moved to a temp dir, the vendor CLIs shimmed to fail on
`PATH`, and the two deregistration seams stubbed.

**Control.** The hook-library record must be present before uninstall; otherwise its
absence after says nothing.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_CHILD = r"""
import io, json
from contextlib import redirect_stdout
from pathlib import Path
from thalamus.harness import install
install.deregister_mcp = lambda dry_run=False: "mcp: stubbed"
install.deregister_codex_mcp = lambda dry_run=False: "codex mcp: stubbed"
state = Path.home() / ".thalamus"
state.mkdir(parents=True, exist_ok=True)
install.HOOK_LIBRARY_RECORD.write_text(f"{install.HOOK_ROOT}\n")
before = sorted(p.name for p in state.iterdir())
buf = io.StringIO()
with redirect_stdout(buf):
    install.run(uninstall_mode=True)
after = sorted(p.name for p in state.iterdir())
print(json.dumps({"home": str(Path.home()), "out": buf.getvalue(),
                  "before": before, "after": after}))
"""

_CLAIM = "~/.thalamus/ and the transcript archive are untouched"


def _observe() -> dict | str:
    with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as tools:
        for name in ("claude", "codex"):
            (Path(tools) / name).write_text("#!/bin/sh\nexit 1\n")
            (Path(tools) / name).chmod(0o755)
        env = dict(os.environ)
        env.update(HOME=home, PATH=f"{tools}{os.pathsep}{env.get('PATH', '')}")
        env.pop("CODEX_HOME", None)
        env.pop("THALAMUS_ARCHIVE_DIR", None)
        try:
            proc = subprocess.run([sys.executable, "-c", _CHILD], capture_output=True,
                                  text=True, env=env, timeout=300, check=False)
        except subprocess.TimeoutExpired:
            return "the uninstall did not finish within 300s"
        if proc.returncode != 0 or not proc.stdout.strip():
            return f"rc={proc.returncode} stderr={proc.stderr.strip()[-400:]}"
        try:
            data = json.loads(proc.stdout.strip().splitlines()[-1])
        except json.JSONDecodeError as exc:
            return f"no JSON from the child ({exc})"
        if Path(data["home"]).resolve() != Path(home).resolve():
            return f"child did not adopt the redirected HOME ({data['home']})"
        return data


def run() -> Finding | None:
    data = _observe()
    if isinstance(data, str):
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="the uninstall did not run",
            witness=data,
            site="tests/qe/cases/uninstall_untouched_message.py:_observe",
        )
    if "hook-library" not in data["before"]:
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="the hook-library record was not planted, so its survival means nothing",
            witness=f"~/.thalamus before uninstall: {data['before']}",
            site="tests/qe/cases/uninstall_untouched_message.py:_CHILD",
        )
    removed = sorted(set(data["before"]) - set(data["after"]))
    if not (removed and _CLAIM in data["out"]):
        return None
    return Finding(
        failure_class=FailureClass.DOC_CODE_DRIFT,
        summary="`init --uninstall` tells the user ~/.thalamus/ is untouched after "
                "removing files from it",
        witness=f"printed '{_CLAIM}' and removed {removed} from ~/.thalamus/",
        site="src/thalamus/harness/install.py:run",
    )


CASE = Case(
    name="uninstall-untouched-message-matches-removal",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.DOC_CODE_DRIFT, FailureClass.COLLAPSED_SENTINEL),
    summary="`init --uninstall` removes nothing from ~/.thalamus/ while saying it is untouched",
    run=run,
    issue=670,
)
