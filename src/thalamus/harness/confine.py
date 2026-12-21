"""Run one shell command under a scope's confinement: writes only beneath its
`write_roots`, credential stores unreadable, scoped tokens in the environment.

`role-guard.sh` rewrites a confined scope's `Bash` and `Monitor` commands to run
through this file (`build_command`), so the confinement is applied per call: a
designer's command is confined and a frontend subagent's, in the same session, is
not. The kernel does the refusing, through Landlock, and every process the command
starts inherits it — a script the scope wrote, a `cp`, a `git commit`, a tool that
shells out. A seccomp filter refuses Unix stream sockets, which is how a confined
command would otherwise reach a process that is not confined (tmux, the Docker
daemon, an SSH agent, the session bus). It refuses io_uring and every system call
made through another architecture's entry point too, because each opens a socket
without the native `socket` call the filter inspects.

A scope granted Docker access reaches the daemon only through `docker_gate.py`,
which this file starts before confining the command: the containers the manifest
names, and the calls on them it grants. A scope granted `spawn` opens sessions only
through `spawn_broker.py`, started the same way: tmux and the agent files stay out of
reach, and the broker runs the one ordinary `thalamus spawn` for a scope the manifest
names.

What it does not bound is named here rather than discovered: TCP (a localhost
service, or a push to a remote from a clone under a write root), a timestamp change
(`utimensat` is not a Landlock right), and anything reached through another scope's
session, which runs under that scope's own boundary.

Stdlib only, and nothing from the rest of the package but the docker gate and spawn broker, imported
only for a scope granted Docker or spawn: it runs on every confined shell call, and it reads
only the spec it is handed — the guard has already resolved the manifest. It refuses to run the command at all when the kernel cannot confine it,
because the alternative is running it unconfined while the boundary reads as held.

    python3 -I confine.py <spec file> 3<<'EOF'
    <command>
    EOF
"""

from __future__ import annotations

import ctypes
import fnmatch
import json
import os
import platform
import secrets
import shlex
import stat
import struct
import sys
from pathlib import Path

#: The fd the command arrives on, and the one its final working directory leaves on.
COMMAND_FD = 3
CWD_FD = 9

_SYS = {"x86_64": (444, 445, 446), "aarch64": (444, 445, 446)}
_AUDIT_ARCH = {"x86_64": (0xC000003E, 41), "aarch64": (0xC00000B7, 198)}
#: io_uring_setup through io_uring_register: one number on both architectures.
_IO_URING = (425, 427)
#: Set on an x32 call's number, which carries x86_64's audit arch.
_X32_SYSCALL_BIT = 0x40000000

_FS = {name: 1 << bit for bit, name in enumerate((
    "EXECUTE", "WRITE_FILE", "READ_FILE", "READ_DIR", "REMOVE_DIR", "REMOVE_FILE",
    "MAKE_CHAR", "MAKE_DIR", "MAKE_REG", "MAKE_SOCK", "MAKE_FIFO", "MAKE_BLOCK",
    "MAKE_SYM", "REFER", "TRUNCATE"))}
#: Write rights by the Landlock ABI that introduced them.
_WRITE_BY_ABI = {
    1: ("WRITE_FILE", "REMOVE_DIR", "REMOVE_FILE", "MAKE_CHAR", "MAKE_DIR", "MAKE_REG",
        "MAKE_SOCK", "MAKE_FIFO", "MAKE_BLOCK", "MAKE_SYM"),
    2: ("REFER",),
    3: ("TRUNCATE",),
}
_READ = _FS["READ_FILE"] | _FS["READ_DIR"]
_FILE_RIGHTS = _FS["WRITE_FILE"] | _FS["READ_FILE"] | _FS["TRUNCATE"]

#: Granted on top of the scope's roots: terminals and /dev/null are written by
#: nearly every command, and nothing under /dev holds a repository.
_ALWAYS_WRITABLE = ("/dev",)

_libc = ctypes.CDLL(None, use_errno=True)


class Unconfinable(RuntimeError):
    """The kernel cannot apply the confinement this command was declared to run under."""


def build_command(python: str, script: str, spec: dict, command: str, cwd_file: str) -> str:
    """The shell text that replaces `command`: this file run on `spec`, the original
    command handed over verbatim on fd 3, then the working directory it ended in
    carried back out so a `cd` still persists between calls.

    The spec is written to a file beside `cwd_file`, outside every write root, and
    read and removed by the launcher. Carried in the text it would count against the
    128 KiB a single argument may hold, and the shell runs this text as one: a root
    pattern such as `~/.claude/projects/*/memory` expands to enough paths to pass it,
    and the command would not start at all.

    The original stays readable in the rewrite, so a permission check that reads the
    command — auto mode's classifier — still sees what will run.
    """
    spec_file = f"{cwd_file}.spec"
    directory = os.path.dirname(spec_file)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    _sweep(directory)
    fd = os.open(spec_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump({**spec, "cwd_file": cwd_file}, stream)
    marker = f"THALAMUS_CONFINED_{secrets.token_hex(8)}"
    cwd = shlex.quote(cwd_file)
    return (
        f"{shlex.quote(python)} -I {shlex.quote(script)} {shlex.quote(spec_file)} "
        f"{COMMAND_FD}<<'{marker}'\n{command}\n{marker}\n"
        f"__thalamus_rc=$?; if [ -s {cwd} ]; then cd \"$(cat {cwd})\" 2>/dev/null; fi; "
        f"rm -f {cwd}; (exit $__thalamus_rc)"
    )


def _sweep(directory: str, older_than: float = 86400) -> None:
    """Remove what calls that never ran left behind: a rewrite the user or auto mode
    refused still wrote its spec, and nothing else will read it."""
    import time

    cutoff = time.time() - older_than
    try:
        entries = list(os.scandir(directory))
    except OSError:
        return
    for entry in entries:
        try:
            if entry.is_file(follow_symlinks=False) and entry.stat().st_mtime < cutoff:
                os.unlink(entry.path)
        except OSError:
            pass


def grant_beneath(root: str, excluded: list[str]) -> list[str]:
    """The largest directories under `root` that contain none of `excluded`.

    Landlock only grants, so "everything but these" is spelled as every sibling on the
    way down to each excluded path. Symlinks are skipped: what they point at is
    granted, or not, where it actually lives.
    """
    excluded = [os.path.realpath(p) for p in excluded]
    granted: list[str] = []

    def visit(directory: str) -> None:
        if directory in excluded:
            return
        prefix = directory.rstrip("/") + "/"
        if not any(path.startswith(prefix) for path in excluded):
            granted.append(directory)
            return
        try:
            entries = list(os.scandir(directory))
        except OSError:
            return
        for entry in entries:
            if not entry.is_symlink():
                visit(entry.path)

    visit(root)
    return granted


def scope_cache(scope: str) -> str:
    """The cache directory this scope's confined commands get to themselves.

    uv, pip and npm all write a cache, and the shared one cannot be a write root
    without letting a confined command plant what an unconfined session later runs.
    """
    return str(Path.home() / ".cache" / "thalamus-confined" / scope)


def environment(spec: dict, base: dict[str, str]) -> dict[str, str]:
    """The command's environment: the session's, less `strip_env`, plus each scoped
    token read from its file, plus the scope's own cache under write confinement."""
    patterns = spec.get("strip_env") or []
    env = {k: v for k, v in base.items()
           if not any(fnmatch.fnmatchcase(k, p) for p in patterns)}
    for name, path in (spec.get("env") or {}).items():
        try:
            env[name] = Path(path).read_text().rstrip("\n")
        except OSError as exc:
            raise Unconfinable(f"cannot read the token for {name} from {path}: {exc}") from exc
    if spec.get("write") is not None:
        cache = scope_cache(spec["scope"])
        env["XDG_CACHE_HOME"] = cache
        env["UV_CACHE_DIR"] = os.path.join(cache, "uv")
        env["npm_config_cache"] = os.path.join(cache, "npm")
    return env


def _syscall(number: int, *args) -> int:
    result = _libc.syscall(number, *args)
    if result < 0:
        errno = ctypes.get_errno()
        raise Unconfinable(f"landlock syscall {number} failed: {os.strerror(errno)}")
    return result


def landlock_abi() -> int:
    """The kernel's Landlock ABI version; 0 when Landlock is not available."""
    numbers = _SYS.get(platform.machine())
    if numbers is None:
        return 0
    result = _libc.syscall(numbers[0], None, 0, 1)  # LANDLOCK_CREATE_RULESET_VERSION
    return result if result > 0 else 0


def apply_landlock(write: list[str] | None, readable: list[str] | None) -> None:
    """Restrict this process, and everything it execs, to writing beneath `write` and
    reading beneath `readable`. None leaves that half unhandled."""
    abi = landlock_abi()
    if abi == 0:
        raise Unconfinable("Landlock is not available on this kernel")
    create, add, restrict = _SYS[platform.machine()]
    write_rights = 0
    for version, names in _WRITE_BY_ABI.items():
        if version <= abi:
            for name in names:
                write_rights |= _FS[name]
    handled = (write_rights if write is not None else 0) | (_READ if readable is not None else 0)
    if not handled:
        return
    attr = struct.pack("Q", handled)
    ruleset = _syscall(create, ctypes.c_char_p(attr), len(attr), 0)

    def grant(path: str, rights: int) -> None:
        try:
            fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        except OSError:
            return
        try:
            if not stat.S_ISDIR(os.fstat(fd).st_mode):
                rights &= _FILE_RIGHTS
            if rights:
                rule = struct.pack("=Qi", rights, fd)
                _syscall(add, ruleset, 1, ctypes.c_char_p(rule), 0)  # PATH_BENEATH
        finally:
            os.close(fd)

    for path in write or ():
        grant(path, write_rights)
    for path in readable or ():
        grant(path, _READ)
    if _libc.prctl(38, 1, 0, 0, 0) != 0:  # PR_SET_NO_NEW_PRIVS
        raise Unconfinable("could not set no_new_privs")
    _syscall(restrict, ruleset, 0)
    os.close(ruleset)


def refuse_unix_streams() -> None:
    """A seccomp filter: `socket(AF_UNIX, SOCK_STREAM | SOCK_SEQPACKET)` fails EACCES.

    So does every call that would open such a socket without passing through that
    check: `io_uring_setup`, `io_uring_enter` and `io_uring_register`
    (`IORING_OP_SOCKET` creates a socket inside the kernel), and any call made through
    an entry point of another architecture — i386 or arm32 compat, or x32 — whose
    numbers this filter does not read. A 32-bit binary therefore does not run
    confined.

    Datagram sockets and `socketpair` stay open — logging and in-process plumbing use
    them, and neither reaches a process that could write for the command.
    """
    arch = _AUDIT_ARCH.get(platform.machine())
    if arch is None:
        raise Unconfinable(f"no seccomp filter for {platform.machine()}")
    audit_arch, socket_nr = arch

    def stmt(code: int, k: int) -> bytes:
        return struct.pack("HBBI", code, 0, 0, k)

    def jump(code: int, k: int, jt: int, jf: int) -> bytes:
        return struct.pack("HBBI", code, jt, jf, k)

    load, jeq, jge, ret, band = 0x20, 0x15, 0x35, 0x06, 0x54
    allow, refuse = 0x7FFF0000, 0x00050000 | 13  # SECCOMP_RET_ERRNO | EACCES
    program = [
        stmt(load, 4), jump(jeq, audit_arch, 1, 0), stmt(ret, refuse),
        stmt(load, 0),
        jump(jge, _X32_SYSCALL_BIT, 2, 0),
        jump(jge, _IO_URING[0], 0, 2),
        jump(jge, _IO_URING[1] + 1, 1, 0),
        stmt(ret, refuse),
        jump(jeq, socket_nr, 1, 0), stmt(ret, allow),
        stmt(load, 16), jump(jeq, 1, 1, 0), stmt(ret, allow),  # AF_UNIX
        stmt(load, 24), stmt(band, 0xF),
        jump(jeq, 1, 2, 0), jump(jeq, 5, 1, 0), stmt(ret, allow),  # STREAM, SEQPACKET
        stmt(ret, refuse),
    ]
    buffer = ctypes.create_string_buffer(b"".join(program))
    fprog = struct.pack("HxxxxxxQ", len(program), ctypes.addressof(buffer))
    if _libc.prctl(38, 1, 0, 0, 0) != 0:
        raise Unconfinable("could not set no_new_privs")
    if _libc.prctl(22, 2, ctypes.c_char_p(fprog), 0, 0) != 0:  # PR_SET_SECCOMP, FILTER
        raise Unconfinable(f"seccomp: {os.strerror(ctypes.get_errno())}")


def open_docker_gate(policy: dict) -> dict[str, str]:
    """Start `docker_gate.py` for this command and return the variables that point the
    docker CLI at it. The guard runs this file on the interpreter that resolved the
    manifest, so the package is importable here even under `-I`."""
    try:
        from thalamus.harness import docker_gate

        return docker_gate.start(policy)
    except (ImportError, OSError) as exc:
        raise Unconfinable(f"cannot start the docker gate: {exc}") from exc


def open_spawn_broker(policy: dict) -> dict[str, str]:
    """Start `spawn_broker.py` for this command and return the variable that points
    `thalamus spawn` at it, on the same terms as the docker gate."""
    try:
        from thalamus.harness import spawn_broker

        return spawn_broker.start(policy)
    except (ImportError, OSError) as exc:
        raise Unconfinable(f"cannot start the spawn broker: {exc}") from exc


def confine(spec: dict) -> dict[str, str]:
    """Apply `spec` to this process and return the environment to exec under."""
    env = environment(spec, dict(os.environ))
    if spec.get("docker"):
        # Before the confinement, so the gate is outside it. Any other daemon the
        # session's settings name is out of reach anyway: its socket is a Unix one.
        for name in ("DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"):
            env.pop(name, None)
        env.update(open_docker_gate(spec["docker"]))
    if spec.get("spawn"):
        env.update(open_spawn_broker(spec["spawn"]))
    write = spec.get("write")
    if write is not None:
        cache = scope_cache(spec["scope"])
        os.makedirs(cache, exist_ok=True)
        write = [*write, *_ALWAYS_WRITABLE, cache]
    hide = spec.get("hide") or []
    readable = grant_beneath("/", hide) if hide else None
    if write is not None or readable is not None:
        apply_landlock(write, readable)
    if write is not None:
        refuse_unix_streams()
    return env


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: confine.py <spec file>  (command on fd 3)", file=sys.stderr)
        return 2
    try:
        with open(argv[1]) as stream:
            spec = json.load(stream)
        os.unlink(argv[1])
    except (OSError, ValueError) as exc:
        print(f"thalamus: refusing to run this command unconfined: its confinement "
              f"spec is unreadable ({exc})", file=sys.stderr)
        return 126
    with os.fdopen(COMMAND_FD, "r") as stream:
        command = stream.read()
    if command.endswith("\n"):
        command = command[:-1]
    cwd_file = spec.get("cwd_file")
    if cwd_file:
        os.makedirs(os.path.dirname(cwd_file), mode=0o700, exist_ok=True)
        fd = os.open(cwd_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.dup2(fd, CWD_FD)
        os.close(fd)
    try:
        env = confine(spec)
    except Unconfinable as exc:
        print(f"thalamus: refusing to run this command unconfined for scope "
              f"`{spec.get('scope')}`: {exc}", file=sys.stderr)
        return 126
    trap = (f"trap '__thalamus_rc=$?; pwd -P >&{CWD_FD} 2>/dev/null; "
            f"exit $__thalamus_rc' EXIT\n") if cwd_file else ""
    os.execve("/bin/bash", ["bash", "-c", trap + command], env)
    return 127  # unreachable: execve replaces the process


if __name__ == "__main__":
    sys.exit(main(sys.argv))
