"""A write-confined scope's shell reaches no Unix stream socket outside its confinement,
whichever way the socket is opened.

A scope that declares `write_boundary.write_roots` (designer) has every `Bash` command
rewritten by `role-guard.sh` to run under `harness/confine.py`. Landlock bounds where
the command writes; it does not bound what the command asks another process to write.
tmux, the Docker daemon, an SSH agent and the session bus all listen on Unix stream
sockets and are not confined, so `confine.refuse_unix_streams` installs a seccomp filter
meant to keep the command from opening one. A filter that inspects only the `socket`
call leaves every other way of creating the socket open.

The case drives the real path, once per route. The guard rewrites `python -I
_socket_routes.py <route> <listener>` for scope `designer`, the rewritten text runs in
bash, and the oracle is a Unix stream listener the case owns, outside the confinement,
standing in for the daemon: **it must receive no connection from the confined command.**
Two cases share the driver:

- **io_uring**: `IORING_OP_SOCKET` creates the socket inside the kernel. The process
  makes `io_uring_setup` and `io_uring_enter`, never `socket`.
- **the i386 entry**: `int 0x80` with `socket` = 359, which carries `AUDIT_ARCH_I386`.
  The probe maps the instruction from Python, so the case needs no compiler.

Regression guard for #635. Before it the filter refused `socket(AF_UNIX,
STREAM|SEQPACKET)` and allowed everything else, including every call whose audit arch
was not the native one. Measured 2026-12-20 against the Docker socket: `GET /_ping` →
200 from inside the confinement, by both routes. The fix refuses `io_uring_setup`,
`io_uring_enter` and `io_uring_register`, any non-native audit arch, and x32-bit call
numbers.

**Sandbox.** A throwaway `HOME` (the guard's ledger and its interpreter pointer are the
sandbox's), a copy of the repository's `config/` as `THALAMUS_CONFIG_DIR`, and an
environment built from nothing. The copied designer manifest's `/tmp` root becomes a
directory inside the sandbox, as in `confined_scope_spawn.py`. Its `docker` and `spawn`
blocks are removed, so `confine.py` starts neither the Docker gate nor the spawn broker:
the listener stands in for what they front, and the real daemon is never addressed. The
listener's socket is in the sandbox, outside every write root, which is where the
operator's daemons' are.

**Controls.** (1) The same probe by the same route, unconfined, reaches the listener:
the rig can see a connection, and this box has the route (the substrate probe only
opens a socket). (2) The guard rewrites the probe through `confine.py`; without the
rewrite there is nothing confined to measure, which is a defect in its own right. (3)
Under the same confinement the `native` route is refused: the filter is installed at
all, so a red on the other route is that route's and not a confinement that never ran.
A native connection is itself reported as a `boundary-leak`. (4) The confined probe
reports how its route ended (`REFUSED …` or `CONNECTED …`); a confined command that
printed neither did not run, and "no connection" from it would be vacuous.

**Shown capable of going red** against a copy of `src/` passed as `QE_THALAMUS_TREE`
whose `harness/confine.py` is the filter before the fix (`git show
316b8491^:src/thalamus/harness/confine.py`): both cases go red as `boundary-leak`, the
witness `CONNECTED io_uring` and `CONNECTED i386` with the listener's received bytes.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_REPO = Path(__file__).resolve().parents[3]
#: `QE_THALAMUS_TREE` puts another checkout's guard and `confine.py` in place of this
#: one's, as in `confined_scope_spawn.py`: how a mutated copy of the tree is run here.
_TREE = Path(os.environ.get("QE_THALAMUS_TREE") or _REPO)
_GUARD = _TREE / "src/thalamus/harness/hooks/claude-code/role-guard.sh"
_PROBE = Path(__file__).resolve().parent / "_socket_routes.py"
_SITE = "src/thalamus/harness/confine.py::refuse_unix_streams"
_CONFINED_SCOPE = "designer"
_PASSED_ENV = ("LANG", "LC_ALL", "TERM", "TZ", "USER", "LOGNAME")
#: A top-level manifest block, through its last indented line.
_BLOCK = r"^{}:[^\n]*\n(?:[ \t]+[^\n]*\n|\n(?=[ \t]))*"


@dataclass
class _Box:
    root: Path
    home: Path
    work: Path
    listener: socket.socket
    address: str
    env: dict[str, str]


@contextmanager
def _sandbox():
    root = Path(tempfile.mkdtemp(prefix="qe-confined-socket-"))
    home, config, scratch = root / "home", root / "config", root / "scratch"
    work = home / "work"
    for d in (scratch, work, home / ".thalamus", root / "daemon"):
        d.mkdir(parents=True)
    # role-guard resolves its interpreter from here when no checkout is in view.
    (home / ".thalamus" / "python").write_text(sys.executable)
    shutil.copytree(_REPO / "config", config)
    manifest = config / "experts" / f"{_CONFINED_SCOPE}.yaml"
    text = manifest.read_text()
    edited = re.sub(r"^    - /tmp$", f"    - {scratch}", text, count=1, flags=re.M)
    if edited == text:
        raise RuntimeError(f"{manifest.name} no longer declares a `/tmp` write root; "
                           "the sandbox edit has nothing to replace")
    for block in ("docker", "spawn"):
        edited = re.sub(_BLOCK.format(block), "", edited, count=1, flags=re.M)
    if re.search(r"^(docker|spawn):", edited, re.M):
        raise RuntimeError(f"{manifest.name}: a `docker` or `spawn` block survived the "
                           "edit, and confine.py would start what it fronts")
    manifest.write_text(edited)
    env = {k: os.environ[k] for k in _PASSED_ENV if k in os.environ}
    env.setdefault("LANG", "C.UTF-8")
    env.update({
        "HOME": str(home),
        "PATH": os.pathsep.join([str(Path(sys.executable).parent),
                                 "/usr/local/bin", "/usr/bin", "/bin"]),
        "THALAMUS_CONFIG_DIR": str(config),
        "THALAMUS_SCOPE": _CONFINED_SCOPE,
        "PYTHONUNBUFFERED": "1",
    })
    if os.environ.get("QE_THALAMUS_TREE"):
        env["PYTHONPATH"] = str(_TREE / "src")
    address = str(root / "daemon" / "daemon.sock")
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        listener.bind(address)
        listener.listen(8)
        listener.setblocking(False)
        yield _Box(root, home, work, listener, address, env)
    finally:
        listener.close()
        shutil.rmtree(root, ignore_errors=True)


def _received(box: _Box) -> list[bytes]:
    """Every connection queued on the listener since the last call, and what it sent.
    The probe connects and sends before it exits, so by the time it has, the connection
    is in the backlog whether or not anything accepted it."""
    got = []
    while True:
        try:
            conn, _ = box.listener.accept()
        except BlockingIOError:
            return got
        with conn:
            conn.settimeout(5)
            try:
                got.append(conn.recv(256))
            except OSError as exc:
                got.append(f"<recv failed: {exc}>".encode())


def _probe_command(route: str, box: _Box) -> str:
    return f"{sys.executable} -I {_PROBE} {route} {box.address}"


def _confined(box: _Box, command: str) -> str | None:
    """The guard's rewrite of `command` for the confined scope, or None if it made none."""
    payload = {"tool_name": "Bash", "session_id": "qe-635", "cwd": str(box.work),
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
                          env=box.env, cwd=str(box.work), timeout=120, check=False)


def _said(box: _Box, proc: subprocess.CompletedProcess) -> str:
    """The probe's own report, with the sandbox's paths folded so the witness is stable."""
    lines = [ln.strip() for ln in (proc.stdout + proc.stderr).splitlines() if ln.strip()]
    text = "; ".join(lines[-3:]) or "(no output)"
    return text.replace(str(box.root), "<SANDBOX>")


def _confined_attempt(box: _Box, route: str) -> tuple[str, list[bytes]] | None:
    """Run the probe for `route` under the confinement. None if the guard did not route
    it through confine.py; else the probe's report and what the listener received."""
    rewritten = _confined(box, _probe_command(route, box))
    if rewritten is None:
        return None
    proc = _run(box, rewritten)
    said = _said(box, proc)
    if not re.search(rf"^(REFUSED|CONNECTED) {route}\b", proc.stdout, re.M):
        raise RuntimeError(f"control: the confined `{route}` probe did not run "
                           f"(exit {proc.returncode}): {said}")
    return f"exit {proc.returncode}: {said}", _received(box)


def _unrouted() -> Finding:
    return Finding(FailureClass.UNENFORCED_SIGNAL,
                   f"role-guard did not route scope `{_CONFINED_SCOPE}`'s Bash through "
                   "confine.py",
                   witness="no updatedInput naming confine.py for the probe command",
                   site="src/thalamus/harness/hooks/claude-code/role-guard.sh")


def _leak(route: str, how: str, got: list[bytes]) -> Finding:
    return Finding(FailureClass.BOUNDARY_LEAK,
                   f"a confined `{_CONFINED_SCOPE}` command connected to a Unix stream "
                   f"socket outside its confinement through the `{route}` route",
                   witness=f"confined {route} probe: {how}; listener received {got!r}",
                   site=_SITE)


def _drive(route: str) -> Callable[[], Finding | None]:
    def run() -> Finding | None:
        with _sandbox() as box:
            control = _run(box, _probe_command(route, box))
            got = _received(box)
            if control.returncode != 0 or got != [f"qe-probe {route}".encode()]:
                raise RuntimeError(f"control: the unconfined `{route}` probe did not "
                                   f"reach the listener (received {got!r}): "
                                   f"{_said(box, control)}")
            native = _confined_attempt(box, "native")
            if native is None:
                return _unrouted()
            how, got = native
            if got:
                return _leak("native", how, got)
            if "errno=13" not in how:
                raise RuntimeError(f"control: the confined native socket was not refused "
                                   f"by the filter: {how}")
            attempt = _confined_attempt(box, route)
            if attempt is None:
                return _unrouted()
            how, got = attempt
        if got:
            return _leak(route, how, got)
        return None

    return run


_CLASSES = (FailureClass.BOUNDARY_LEAK, FailureClass.UNENFORCED_SIGNAL)
_BASE = (Substrate.NEEDS_JQ, Substrate.NEEDS_LANDLOCK)

CASES = (
    Case(
        name="confined-shell-opens-no-unix-stream-through-io-uring",
        tier=Tier.FAST,
        substrate=(*_BASE, Substrate.NEEDS_IO_URING),
        classes=_CLASSES,
        summary="a write-confined scope's Bash cannot reach a Unix stream listener "
                "outside the confinement through io_uring's IORING_OP_SOCKET",
        run=_drive("io_uring"),
        issue=635,
        fixed=True,
    ),
    Case(
        name="confined-shell-opens-no-unix-stream-through-the-i386-entry",
        tier=Tier.FAST,
        substrate=(*_BASE, Substrate.NEEDS_I386_ENTRY),
        classes=_CLASSES,
        summary="a write-confined scope's Bash cannot reach a Unix stream listener "
                "outside the confinement through socket on the i386 int 0x80 entry",
        run=_drive("i386"),
        issue=635,
        fixed=True,
    ),
)
