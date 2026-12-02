"""A spawn broker for a confined shell: one named action, `thalamus spawn`, run
outside the confinement on a request that has been checked.

`thalamus spawn <scope> --dir <dir>` writes the derived agent files under
`~/.claude/agents/` and opens a window on the tmux server. A confined command can do
neither: that directory is outside its write roots, and the seccomp filter refuses
the Unix stream socket tmux listens on, which is the point of the filter. Granting
either would give the confined command a general capability (a write beside the
agent files, or `tmux send-keys` into any session). So `confine.py` starts this
broker before it confines the command, outside the confinement, listening on a
loopback port, and sets `THALAMUS_SPAWN_BROKER` to `host:port/token`. `thalamus
spawn` finds that variable and sends the broker its arguments instead of acting.

The broker admits a request carrying the token whose fields are a scope that the
manifest's `spawn.scopes` patterns match and that has a manifest (or is `main`), a
directory that exists, the roster tmux session, a room name of lowercase letters,
digits and hyphens, and a launchable harness. For an admitted request it runs the
ordinary command, `python -m thalamus spawn ...`, as a child of the broker with the
session's own environment, and returns its exit status and output. It refuses
everything else: any other action, a field outside those above, a scope the manifest
does not grant. The request has no field for a kickoff, a command, an environment or
a tmux argument, so what the confined process chooses is which granted scope opens,
in which directory. The window it opens runs under that scope's own boundary, as any
pinned session does.

The established forms are brokers that hold the capability a sandboxed process lacks
and expose a few named operations: the XDG Desktop Portal that Flatpak apps call, and
Chromium's broker process for its sandboxed renderers. `docker_gate.py` is this
repository's instance for Docker, and this file follows its shape (started by
`confine.py` before the confinement, loopback port, random token, dies with the
command).

Stdlib only, like `confine.py`, which imports it.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading

from thalamus.harness import docker_gate

ENV_VAR = "THALAMUS_SPAWN_BROKER"
#: The only tmux session a broker-opened window joins.
ROSTER_SESSION = "thalamus"
_FIELDS = ("scope", "dir", "session", "room", "harness")
_ROOM = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_MAX_REQUEST = 16 * 1024
_MAX_OUTPUT = 16 * 1024
_RUN_TIMEOUT = 180


def decide(policy: dict, request: object, scopes: set[str],
           harnesses: tuple[str, ...]) -> str | None:
    """None when the request is one the broker runs, else why not."""
    if not isinstance(request, dict) or request.get("action") != "spawn":
        return "the only action this broker runs is `spawn`"
    extra = set(request) - set(_FIELDS) - {"action", "token"}
    if extra:
        return f"unknown field(s): {', '.join(sorted(extra))}"
    if not all(isinstance(request.get(k), str) for k in _FIELDS if k != "room") or \
            not isinstance(request.get("room") or "", str):
        return "every field is a string"
    scope = request["scope"]
    patterns = policy.get("scopes") or []
    if not any(fnmatch.fnmatchcase(scope, p) for p in patterns):
        return f"scope `{scope}` is outside this scope's spawn grant ({', '.join(patterns)})"
    if scope not in scopes:
        return f"no scope `{scope}` (available: {', '.join(sorted(scopes))})"
    if not os.path.isdir(os.path.expanduser(request["dir"])):
        return f"not a directory: {request['dir']}"
    if request["session"] != ROSTER_SESSION:
        return f"windows open in the `{ROSTER_SESSION}` session only"
    if request.get("room") and not _ROOM.match(request["room"]):
        return "a room name is lowercase letters, digits and hyphens"
    if request["harness"] not in harnesses:
        return f"harness must be one of {', '.join(harnesses)}"
    return None


def argv_for(request: dict) -> list[str]:
    """The command a request runs: the ordinary spawn, with each field one argument."""
    argv = [sys.executable, "-m", "thalamus", "spawn", request["scope"],
            "--dir", os.path.expanduser(request["dir"]),
            "--session", request["session"], "--harness", request["harness"]]
    if request.get("room"):
        argv += ["--room", request["room"]]
    return argv


def _reply(conn: socket.socket, status: int, text: str) -> None:
    conn.sendall(json.dumps({"status": status, "output": text[-_MAX_OUTPUT:]}).encode() + b"\n")


def handle(conn: socket.socket, token: str, policy: dict, run=None) -> None:
    """Serve one connection: one request line, checked, then run."""
    try:
        data = b""
        while b"\n" not in data and len(data) <= _MAX_REQUEST:
            chunk = conn.recv(4096)
            if not chunk:
                return
            data += chunk
        try:
            request = json.loads(data.split(b"\n", 1)[0])
        except ValueError:
            _reply(conn, 2, "thalamus spawn broker: the request is not JSON")
            return
        supplied = request.get("token") if isinstance(request, dict) else None
        if not isinstance(supplied, str) or not secrets.compare_digest(supplied, token):
            _reply(conn, 2, "thalamus spawn broker: this broker was not opened for this caller")
            return
        from thalamus.contract.ontology import MAIN_SCOPE
        from thalamus.harness import agents, pin

        why = decide(policy, request, {MAIN_SCOPE, *pin.available_scopes()},
                     tuple(agents.LAUNCHABLE))
        if why:
            _reply(conn, 2, f"thalamus spawn broker: refused: {why}")
            return
        env = {k: v for k, v in os.environ.items() if k != ENV_VAR}
        proc = (run or subprocess.run)(
            argv_for(request), capture_output=True, text=True, env=env,
            stdin=subprocess.DEVNULL, timeout=_RUN_TIMEOUT, check=False)
        _reply(conn, proc.returncode, (proc.stdout or "") + (proc.stderr or ""))
    except subprocess.TimeoutExpired:
        _reply(conn, 1, "thalamus spawn broker: spawn did not finish in time")
    except (OSError, ValueError):
        pass
    finally:
        try:
            conn.close()
        except OSError:
            pass


def serve(listener: socket.socket, token: str, policy: dict) -> None:
    """Accept until the process is killed, one thread per connection."""
    while True:
        try:
            conn, _ = listener.accept()
        except OSError:
            return
        threading.Thread(target=handle, args=(conn, token, policy), daemon=True).start()


def start(policy: dict) -> dict[str, str]:
    """Fork the broker for the command this process is about to become, and return the
    environment that points `thalamus spawn` at it."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(8)
    port = listener.getsockname()[1]
    token = secrets.token_hex(16)
    docker_gate.fork_server(listener, lambda: serve(listener, token, policy))
    return {ENV_VAR: f"127.0.0.1:{port}/{token}"}


def request_spawn(address: str, fields: dict[str, str | None]) -> tuple[int, str]:
    """Send a spawn request to the broker at `address` (`host:port/token`) and return
    its exit status and output."""
    hostport, _, token = address.partition("/")
    host, _, port = hostport.rpartition(":")
    body = {"action": "spawn", "token": token,
            **{k: v for k, v in fields.items() if v is not None}}
    with socket.create_connection((host, int(port)), timeout=10) as conn:
        conn.settimeout(_RUN_TIMEOUT + 10)
        conn.sendall(json.dumps(body).encode() + b"\n")
        data = b""
        while chunk := conn.recv(65536):
            data += chunk
    answer = json.loads(data)
    return int(answer["status"]), str(answer["output"])


def broker_address(env: dict[str, str] | None = None) -> str | None:
    """The broker this process was handed, if any."""
    return (env if env is not None else os.environ).get(ENV_VAR) or None
