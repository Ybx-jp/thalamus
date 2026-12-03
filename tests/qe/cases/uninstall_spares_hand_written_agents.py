"""`--uninstall` must leave a hand-written `thalamus-*` agent or codex profile alone.

The README promises the removal takes out "only what it can prove it installed", and
`uninstall()` says it "removes only what we can prove is ours". The derived agents and
codex profiles carry the proof: each one is stamped `GENERATED from
config/experts/<scope>.yaml`, and `pin.write_all_agents` checks that stamp before it
unlinks a stale one. `uninstall()` matches on the file name alone, so an operator's own
`~/.claude/agents/thalamus-reviewer.md` or `~/.codex/thalamus-mine.config.toml` is
deleted along with ours.

Hermetic: a child with `HOME` moved to a temp dir, vendor CLIs shimmed to fail on
`PATH`, and the four registration seams stubbed.

**Control.** A real derived agent, written by `pin.write_all_agents`, sits beside the
hand-written one and must be gone afterwards — otherwise a removal that removed nothing
would pass. Driven red on the commit that shipped it; checking the stamp in
`uninstall()` turns it green.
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
import json
from thalamus.harness import install, pin

install.deregister_mcp = lambda dry_run=False: "mcp: stubbed"
install.deregister_codex_mcp = lambda dry_run=False: "codex mcp: stubbed"

agents = install.USER_AGENTS_DIR
pin.write_all_agents(agents)
derived = sorted(p.name for p in agents.glob("thalamus-*.md"))
mine = [agents / "thalamus-my-reviewer.md",
        install.CODEX_HOME / "thalamus-mine.config.toml"]
for path in mine:
    path.parent.mkdir(parents=True, exist_ok=True)
mine[0].write_text("---\nname: thalamus-my-reviewer\ndescription: written by hand\n---\n")
mine[1].write_text('model = "o3"\n')
install.uninstall()
print(json.dumps({
    "home": str(install.Path.home()),
    "derived": derived,
    "derived_left": [n for n in derived if (agents / n).exists()],
    "mine_deleted": [p.name for p in mine if not p.exists()],
}))
"""


def _observe() -> dict | str:
    with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as proj:
        shims = Path(proj) / "bin"
        shims.mkdir()
        for name in ("claude", "codex"):
            (shims / name).write_text("#!/bin/sh\nexit 1\n")
            (shims / name).chmod(0o755)
        env = dict(os.environ)
        env.update(HOME=home, PATH=f"{shims}{os.pathsep}{env.get('PATH', '')}")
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
            site="tests/qe/cases/uninstall_spares_hand_written_agents.py:_observe",
        )
    if not data["derived"] or data["derived_left"]:
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="no derived agent was written, or uninstall left one behind, so a "
                    "surviving hand-written file would mean nothing",
            witness=f"derived={data['derived']} left={data['derived_left']}",
            site="src/thalamus/harness/install.py:uninstall",
        )
    if not data["mine_deleted"]:
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="`init --uninstall` deletes hand-written agents and codex profiles that "
                "share the `thalamus-` prefix but carry no GENERATED stamp",
        witness=f"uninstall deleted hand-written file(s): {data['mine_deleted']}",
        site="src/thalamus/harness/install.py:uninstall",
    )


CASE = Case(
    name="uninstall-spares-hand-written-thalamus-prefixed-files",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="uninstall removes a `thalamus-*` agent or profile only when it carries the "
            "generator's stamp",
    run=run,
    issue=449,
    fixed=True,
)
