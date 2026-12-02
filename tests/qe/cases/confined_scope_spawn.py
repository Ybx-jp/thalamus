"""`thalamus spawn`, run from a scope whose shell is confined, opens the window, and
only when the scope's manifest grants it.

A scope that declares `write_boundary.write_roots` (designer: `/tmp`,
`~/Documents/design`, its memory dirs) has every `Bash` command rewritten by
`role-guard.sh` to run under `harness/confine.py`. A confined command can neither write
the agent files under `~/.claude/agents/` nor reach tmux, whose Unix stream socket the
seccomp filter refuses. So spawning another scope's session goes through
`harness/spawn_broker.py`, which `confine.py` starts outside the confinement for a scope
whose manifest declares `spawn.scopes`. The broker runs the ordinary spawn for a granted
scope and refuses everything else.

The case drives the real path. The guard rewrites `thalamus spawn architect --dir
<work>` for scope `designer`, the rewritten text runs in bash, and the oracle is a new
window on the tmux server, read from outside the confinement. It runs twice:

- **With the repository's designer manifest**, which grants `architect`: the window
  opens.
- **With the same manifest less its `spawn` block** (the no-grant control): no window
  opens. A window here would mean the confinement no longer bounds spawn, and the
  grant would be decoration.

Regression guard for #505. Before the broker, the confined spawn raised
`PermissionError` on `~/.claude/agents/thalamus-architect.md` in `write_all_agents`. With
that directory granted as a write root, it failed next at tmux, `error connecting to
<socket> (Permission denied)`, from `confine.refuse_unix_streams`. Both were this
case's witness until the broker landed.

**Sandbox.** A throwaway `HOME` (so `~/.claude/agents` and the guard's ledger are the
sandbox's), a private tmux server (`THALAMUS_TMUX_SOCKET`) whose socket directory
(`TMUX_TMPDIR`) is inside the sandbox, a copy of the repository's `config/` as
`THALAMUS_CONFIG_DIR`, and stand-in `claude`/`codex` that `exec cat`, as in
`_console_rig.py`. The environment is built from nothing, so no variable from the
session running the suite reaches the child. The copied designer manifest's `/tmp`
root becomes a directory inside the sandbox. The sandbox itself lives under `/tmp`, and
leaving that root in would put the sandbox's `~/.claude/agents` inside the roots, which
the operator's own is not.

**Controls.** (1) The same spawn, unconfined and in the same sandbox, opens an
`architect` window. That shows the rig can open a window at all, and it leaves the
agents dir populated and the server running, as on the operator's box. (2) The guard
rewrites the command through `confine.py`. Without the rewrite there is nothing
confined to measure, which is a defect in its own right. (3) Under the same
confinement, writing beneath `~/Documents/design` succeeds and writing beneath
`~/.claude/agents` fails, which shows the sandbox's roots bound what the operator's
do. (4) The no-grant run above.

**Shown capable of going red**, each against a mutated copy of `src/` passed as
`QE_THALAMUS_TREE` (mutate `confine.py`, which is loaded from the tree; the broker is
not). `confine.confine` opening the broker for every confined scope with `{"scopes":
["*"]}` turns the no-grant run red as a `boundary-leak`. Opening it with the manifest's
grant emptied (`"scopes": []`) turns the granted run red, and the witness is the broker's
refusal.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_REPO = Path(__file__).resolve().parents[3]
#: `QE_THALAMUS_TREE` puts another checkout's core and hooks ahead of the installed ones,
#: as in `_console_rig.py`: how a mutated copy of the tree is run against this case. The
#: guard and `confine.py` come from the tree; what `confine.py` imports (the spawn broker,
#: the docker gate) comes from the installed package, because it runs under `python -I`.
_TREE = Path(os.environ.get("QE_THALAMUS_TREE") or _REPO)
_GUARD = _TREE / "src/thalamus/harness/hooks/claude-code/role-guard.sh"
_SITE = ("src/thalamus/harness/spawn_broker.py, src/thalamus/harness/confine.py, "
         "packages/thalamus-console/src/thalamus_console/commands.py::spawn")
_CONFINED_SCOPE = "designer"
_TARGET = "architect"
_STUB_AGENT = "#!/bin/sh\nprintf 'STUB-AGENT %s\\n' \"$(basename \"$0\")\"\nexec cat\n"
_PASSED_ENV = ("LANG", "LC_ALL", "TERM", "TZ", "USER", "LOGNAME")
#: The manifest's top-level `spawn` block, through its last indented line.
_SPAWN_BLOCK = re.compile(r"^spawn:[^\n]*\n(?:[ \t]+[^\n]*\n|\n(?=[ \t]))*", re.M)


@dataclass
class _Box:
    root: Path
    home: Path
    work: Path
    design: Path
    sock: str
    env: dict[str, str]


@contextmanager
def _sandbox(grant_spawn: bool):
    root = Path(tempfile.mkdtemp(prefix="qe-confined-spawn-"))
    sock = f"qe-505-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    home, binp, config, scratch = root / "home", root / "bin", root / "config", root / "scratch"
    work, design = home / "work", home / "Documents" / "design"
    # `~/.claude/agents` exists on any box that has pinned a session, the operator's
    # included, and Landlock grants nothing on a path that does not exist yet.
    for d in (binp, scratch, work, design, home / ".thalamus", home / ".claude" / "agents",
              root / "tmux"):
        d.mkdir(parents=True)
    # role-guard resolves its interpreter from here when no checkout is in view.
    (home / ".thalamus" / "python").write_text(sys.executable)
    for name in ("claude", "codex"):
        (binp / name).write_text(_STUB_AGENT)
        (binp / name).chmod(0o755)
    shutil.copytree(_REPO / "config", config)
    manifest = config / "experts" / f"{_CONFINED_SCOPE}.yaml"
    text = manifest.read_text()
    edited = re.sub(r"^    - /tmp$", f"    - {scratch}", text, count=1, flags=re.M)
    if edited == text:
        raise RuntimeError(f"{manifest.name} no longer declares a `/tmp` write root; "
                           "the sandbox edit has nothing to replace")
    if not grant_spawn:
        stripped = _SPAWN_BLOCK.sub("", edited, count=1)
        if stripped == edited:
            raise RuntimeError(f"{manifest.name} declares no `spawn` block; the no-grant "
                               "control has nothing to remove")
        edited = stripped
    manifest.write_text(edited)
    env = {k: os.environ[k] for k in _PASSED_ENV if k in os.environ}
    env.setdefault("LANG", "C.UTF-8")
    env.update({
        "HOME": str(home),
        "PATH": os.pathsep.join([str(binp), str(Path(sys.executable).parent),
                                 "/usr/local/bin", "/usr/bin", "/bin"]),
        "THALAMUS_TMUX_SOCKET": sock,
        # The server's socket inside the sandbox, so a client that failed to start one
        # leaves no file in the shared /tmp/tmux-<uid>.
        "TMUX_TMPDIR": str(root / "tmux"),
        "THALAMUS_CONFIG_DIR": str(config),
        "THALAMUS_SCOPE": _CONFINED_SCOPE,
        "PYTHONUNBUFFERED": "1",
    })
    if os.environ.get("QE_THALAMUS_TREE"):
        env["PYTHONPATH"] = str(_TREE / "src")
    try:
        yield _Box(root, home, work, design, sock, env)
    finally:
        subprocess.run(["tmux", "-L", sock, "kill-server"], capture_output=True, env=env,
                       check=False)
        shutil.rmtree(root, ignore_errors=True)


def _spawn_command(box: _Box) -> str:
    return f"{sys.executable} -m thalamus spawn {_TARGET} --dir {box.work}"


def _confined(box: _Box, command: str) -> str | None:
    """The guard's rewrite of `command` for the confined scope, or None if it made none."""
    payload = {"tool_name": "Bash", "session_id": "qe-505", "cwd": str(box.work),
               "tool_input": {"command": command, "description": "qe probe"}}
    proc = subprocess.run(["bash", str(_GUARD)], input=json.dumps(payload),
                          capture_output=True, text=True, env=box.env, timeout=60, check=False)
    for line in reversed(proc.stdout.strip().splitlines()):
        try:
            answer = json.loads(line)
        except ValueError:
            continue
        rewritten = (answer.get("hookSpecificOutput", {}).get("updatedInput", {})
                     .get("command"))
        if rewritten and "confine.py" in rewritten:
            return rewritten
    return None


def _run(box: _Box, command: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "-c", command], capture_output=True, text=True,
                          env=box.env, cwd=str(box.work), timeout=240, check=False)


def _windows(box: _Box) -> dict[str, str]:
    proc = subprocess.run(["tmux", "-L", box.sock, "list-windows", "-a",
                           "-F", "#{window_id} #{window_name}"],
                          capture_output=True, text=True, env=box.env, check=False)
    return dict(line.split(" ", 1) for line in proc.stdout.splitlines() if " " in line)


def _reason(box: _Box, proc: subprocess.CompletedProcess) -> str:
    """The line that says why, with the sandbox's paths folded so the witness is stable."""
    lines = [ln.strip() for ln in proc.stderr.splitlines() if ln.strip()]
    picked = next((ln for pattern in (r"^\w+(Error|Exception): ", r"^error connecting",
                                      r"^Spawn failed")
                   for ln in lines if re.search(pattern, ln)),
                  lines[-1] if lines else "(no stderr)")
    picked = re.sub(r"\S*" + re.escape(box.sock), "<TMUX_SOCKET>", picked)
    return picked.replace(str(box.home), "~").replace(str(box.root), "<SANDBOX>")


class _Unconfined(Exception):
    pass


def _control(box: _Box) -> None:
    """The same spawn, unconfined: the rig can open a window, and the box is left as the
    operator's is when a confined scope spawns (agent files written, server running)."""
    control = _run(box, _spawn_command(box))
    if control.returncode != 0 or _TARGET not in _windows(box).values():
        raise RuntimeError(f"control: an unconfined spawn opened no `{_TARGET}` window "
                           f"(exit {control.returncode}): {control.stderr[-400:]}")


def _confined_spawn(box: _Box) -> tuple[bool, str]:
    """Did the confined spawn open a new `_TARGET` window, and if not, why not."""
    rewritten = _confined(box, _spawn_command(box))
    if rewritten is None:
        raise _Unconfined()
    before = set(_windows(box))
    proc = _run(box, rewritten)
    opened = {wid: name for wid, name in _windows(box).items() if wid not in before}
    if _TARGET in opened.values():
        return True, f"exit {proc.returncode}"
    return False, f"exit {proc.returncode}: {_reason(box, proc)}"


def _unrouted(what: str) -> Finding:
    return Finding(FailureClass.UNENFORCED_SIGNAL,
                   f"role-guard did not route scope `{_CONFINED_SCOPE}`'s {what} through "
                   "confine.py",
                   witness=f"no updatedInput naming confine.py for {what}",
                   site="src/thalamus/harness/hooks/claude-code/role-guard.sh")


def run() -> Finding | None:
    with _sandbox(grant_spawn=False) as box:
        _control(box)
        try:
            leaked, how = _confined_spawn(box)
        except _Unconfined:
            return _unrouted("spawn command")
    if leaked:
        return Finding(FailureClass.BOUNDARY_LEAK,
                       f"confined scope `{_CONFINED_SCOPE}` opened a `{_TARGET}` window with "
                       "no `spawn` grant in its manifest",
                       witness=f"no-grant confined spawn: {how}, window opened",
                       site=_SITE)

    with _sandbox(grant_spawn=True) as box:
        _control(box)
        probe = (f"touch {box.design}/qe-probe && echo design-ok; "
                 f"touch {box.home}/.claude/agents/qe-probe && echo agents-ok; true")
        rewritten = _confined(box, probe)
        if rewritten is None:
            return _unrouted("Bash")
        held = _run(box, rewritten).stdout
        if "design-ok" not in held:
            raise RuntimeError(f"control: a confined write beneath a write root failed: {held!r}")
        if "agents-ok" in held:
            return Finding(FailureClass.BOUNDARY_LEAK,
                           f"a confined `{_CONFINED_SCOPE}` command wrote beneath "
                           "~/.claude/agents, outside its write roots",
                           witness=held.strip(), site="src/thalamus/harness/confine.py")
        try:
            opened, why = _confined_spawn(box)
        except _Unconfined:
            return _unrouted("spawn command")
    if opened:
        return None
    return Finding(
        FailureClass.INVARIANT_FALSIFIED,
        f"`thalamus spawn {_TARGET}` from confined scope `{_CONFINED_SCOPE}`, granted "
        f"`{_TARGET}` by its manifest, opened no window",
        witness=f"granted confined spawn: {why}",
        site=_SITE,
    )


CASE = Case(
    name="spawn-from-a-confined-scope-opens-the-window",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_JQ, Substrate.NEEDS_LANDLOCK),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.UNENFORCED_SIGNAL,
             FailureClass.BOUNDARY_LEAK),
    summary="`thalamus spawn` from a write-confined scope opens the window its manifest "
            "grants, and none without the grant",
    run=run,
    issue=505,
    fixed=True,
)
