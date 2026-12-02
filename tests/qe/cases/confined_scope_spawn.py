"""`thalamus spawn`, run from a scope whose shell is confined, opens the window.

A scope that declares `write_boundary.write_roots` (designer: `/tmp`,
`~/Documents/design`, its memory dirs) has every `Bash` command rewritten by
`role-guard.sh` to run under `harness/confine.py` (#499). Spawning another scope's
session from such a scope is part of the design (#505). The case drives the real
path: the guard rewrites `thalamus spawn architect --dir <work>` for scope
`designer`, the rewritten text runs in bash, and the oracle is a new window on the
tmux server, read from outside the confinement.

Two things stand between the command and the window, and the case reports both. The
witness's first line is the confined spawn itself. `windows.spawn` regenerates every
expert's agent file under `~/.claude/agents/` before it opens anything, which is
outside the roots, so the write raises `PermissionError`. The second line comes from
the same spawn under a manifest that also grants `~/.claude/agents`, so it shows what
a fix limited to that write leaves. `confine.refuse_unix_streams` refuses every
`AF_UNIX` stream socket, and the tmux client cannot connect to its server. Either
change to either barrier changes the witness, so the entry in `expectations.json` goes
stale and has to be read again.

**Sandbox.** A throwaway `HOME` (so `~/.claude/agents` and the guard's ledger are the
sandbox's), a private tmux server (`THALAMUS_TMUX_SOCKET`), a copy of the repository's
`config/` as `THALAMUS_CONFIG_DIR`, and stand-in `claude`/`codex` that `exec cat`, as
in `_console_rig.py`. The environment is built from nothing, so no variable from the
session running the suite reaches the child. One edit to the copied designer manifest:
the `/tmp` root becomes a directory inside the sandbox. The sandbox itself lives under
`/tmp`, and leaving that root in would put the sandbox's `~/.claude/agents` inside the
roots, which the operator's own is not.

**Controls.** (1) The same spawn, unconfined and in the same sandbox, opens an
`architect` window. That shows the rig can open a window at all, and it leaves the
agents dir populated and the server running, as on the operator's box. (2) The guard
rewrites the command through `confine.py`. Without the rewrite there is nothing
confined to measure, which is a defect in its own right. (3) Under the same
confinement, writing beneath `~/Documents/design` succeeds and writing beneath
`~/.claude/agents` fails, which shows the sandbox's roots bound what the operator's
do.

**Shown capable of passing.** With both barriers mutated away in a throwaway working
copy (`refuse_unix_streams` returning at once, and `write_all_agents` in
`windows.spawn` wrapped to swallow `PermissionError`), the case passes. The witness's
second line measures a fix limited to the agents write.

Observed 2026-12-02 from a designer session on the operator's box:
`PermissionError: [Errno 13] Permission denied: '~/.claude/agents/thalamus-architect.md'`.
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
_GUARD = _REPO / "src/thalamus/harness/hooks/claude-code/role-guard.sh"
_SITE = ("packages/thalamus-console/src/thalamus_console/windows.py::spawn "
         "(write_all_agents), src/thalamus/harness/confine.py::refuse_unix_streams")
_CONFINED_SCOPE = "designer"
_TARGET = "architect"
_STUB_AGENT = "#!/bin/sh\nprintf 'STUB-AGENT %s\\n' \"$(basename \"$0\")\"\nexec cat\n"
_PASSED_ENV = ("LANG", "LC_ALL", "TERM", "TZ", "USER", "LOGNAME")


@dataclass
class _Box:
    root: Path
    home: Path
    work: Path
    design: Path
    sock: str
    env: dict[str, str]


@contextmanager
def _sandbox(grant_agents: bool):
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
    roots = f"    - {scratch}" + ("\n    - ~/.claude/agents" if grant_agents else "")
    edited = re.sub(r"^    - /tmp$", roots, text, count=1, flags=re.M)
    if edited == text:
        raise RuntimeError(f"{manifest.name} no longer declares a `/tmp` write root; "
                           "the sandbox edit has nothing to replace")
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
                          env=box.env, cwd=str(box.work), timeout=90, check=False)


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


def _confined_spawn(box: _Box) -> tuple[bool, str]:
    rewritten = _confined(box, _spawn_command(box))
    if rewritten is None:
        raise _Unconfined()
    before = set(_windows(box))
    proc = _run(box, rewritten)
    opened = {wid: name for wid, name in _windows(box).items() if wid not in before}
    if proc.returncode == 0 and _TARGET in opened.values():
        return True, ""
    return False, f"exit {proc.returncode}: {_reason(box, proc)}"


class _Unconfined(Exception):
    pass


def _control(box: _Box) -> None:
    """The same spawn, unconfined: the rig can open a window, and the box is left as the
    operator's is when a confined scope spawns (agent files written, server running)."""
    control = _run(box, _spawn_command(box))
    if control.returncode != 0 or _TARGET not in _windows(box).values():
        raise RuntimeError(f"control: an unconfined spawn opened no `{_TARGET}` window "
                           f"(exit {control.returncode}): {control.stderr[-400:]}")


def run() -> Finding | None:
    with _sandbox(grant_agents=False) as box:
        _control(box)

        probe = (f"touch {box.design}/qe-probe && echo design-ok; "
                 f"touch {box.home}/.claude/agents/qe-probe && echo agents-ok; true")
        rewritten = _confined(box, probe)
        if rewritten is None:
            return Finding(FailureClass.UNENFORCED_SIGNAL,
                           f"role-guard did not route scope `{_CONFINED_SCOPE}`'s Bash "
                           "through confine.py",
                           witness="no updatedInput naming confine.py for a plain touch",
                           site="src/thalamus/harness/hooks/claude-code/role-guard.sh")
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
            return Finding(FailureClass.UNENFORCED_SIGNAL,
                           "role-guard did not route the spawn command through confine.py",
                           witness="no updatedInput naming confine.py for the spawn",
                           site="src/thalamus/harness/hooks/claude-code/role-guard.sh")
    if opened:
        return None

    with _sandbox(grant_agents=True) as granted:
        _control(granted)
        try:
            _, past_write = _confined_spawn(granted)
        except _Unconfined:
            past_write = "(the guard made no rewrite)"
        past_write = past_write or "window opened"
    return Finding(
        FailureClass.INVARIANT_FALSIFIED,
        f"`thalamus spawn {_TARGET}` from confined scope `{_CONFINED_SCOPE}` opened no window",
        witness=(f"confined spawn: {why}\n"
                 f"with ~/.claude/agents granted: {past_write}"),
        site=_SITE,
    )


CASE = Case(
    name="spawn-from-a-confined-scope-opens-the-window",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_JQ, Substrate.NEEDS_LANDLOCK),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.UNENFORCED_SIGNAL,
             FailureClass.BOUNDARY_LEAK),
    summary="`thalamus spawn` from a write-confined scope opens the window it was asked for",
    run=run,
    issue=505,
)
