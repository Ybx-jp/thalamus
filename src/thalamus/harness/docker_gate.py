"""A Docker API gate for a confined shell: the containers a scope may reach, and only
the calls it is granted on them.

A confined command cannot open the Docker socket (Unix stream sockets are refused),
and handing it the socket would undo the confinement: `docker run -v /:/host` writes
anywhere. So `confine.py` starts this gate before it confines the command, outside
the confinement, listening on a loopback port, and points `DOCKER_HOST` at it. The
docker CLI keeps the path in `DOCKER_HOST`, so a random token rides as the first path
segment of every request and a process that was not handed it is refused.

Each request is routed by method and path to an action — `read` (list, inspect,
logs), `exec`, `restart` — and the container it names is resolved by asking the
daemon, so a name, an ID or an ID prefix all match the manifest's patterns by the
container's real name. Everything else — create, run, build, volumes, images,
networks, the daemon's events — is refused with a message the CLI prints. A request
with a chunked body is refused, so the gate always knows where one request ends and
never forwards a second, unchecked one behind it.

The established forms of this are daemon-side: Docker's authorization plugins, and
socket proxies that filter by API section (Tecnativa's docker-socket-proxy). This one
sits on the client side of a single confined command and filters by container name,
so it binds the scope it was started for and nothing else on the box.

Stdlib only, like `confine.py`, which imports it.
"""

from __future__ import annotations

import ctypes
import fnmatch
import http.client
import json
import os
import re
import secrets
import signal
import socket
import threading

#: Largest request head and body the gate reads before refusing.
_MAX_HEAD = 64 * 1024
_MAX_BODY = 1024 * 1024

_VERSION = re.compile(r"^/v\d+(?:\.\d+)?(?=/)")
_ROUTES: list[tuple[str, re.Pattern, str, str | None]] = [
    (m, re.compile(p), action, kind) for m, p, action, kind in (
        ("HEAD", r"^/_ping$", "ping", None),
        ("GET", r"^/_ping$", "ping", None),
        ("GET", r"^/version$", "ping", None),
        ("GET", r"^/containers/json$", "read", None),
        ("GET", r"^/containers/(?P<ref>[^/]+)/(?:json|logs|top|stats)$", "read", "container"),
        ("POST", r"^/containers/(?P<ref>[^/]+)/exec$", "exec", "container"),
        ("POST", r"^/exec/(?P<ref>[^/]+)/(?:start|resize)$", "exec", "exec"),
        ("GET", r"^/exec/(?P<ref>[^/]+)/json$", "exec", "exec"),
        ("POST", r"^/containers/(?P<ref>[^/]+)/(?:restart|start|stop|kill)$", "restart",
         "container"),
    )
]


def route(method: str, path: str) -> tuple[str, str | None, str | None] | None:
    """(action, kind of reference, reference) for a Docker API call, or None when the
    gate forwards no call of that shape. `path` carries no token and no query."""
    path = _VERSION.sub("", path)
    for m, pattern, action, kind in _ROUTES:
        if m == method:
            match = pattern.match(path)
            if match:
                return action, kind, match.groupdict().get("ref")
    return None


class _UnixConnection(http.client.HTTPConnection):
    def __init__(self, path: str):
        super().__init__("localhost", timeout=10)
        self._path = path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(10)
        self.sock.connect(self._path)


def _daemon_get(socket_path: str, path: str) -> dict | None:
    conn = _UnixConnection(socket_path)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        body = response.read()
        return json.loads(body) if response.status == 200 else None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        conn.close()


def container_name(socket_path: str, kind: str, ref: str) -> str | None:
    """The real name of the container a call names, by asking the daemon."""
    if kind == "exec":
        info = _daemon_get(socket_path, f"/exec/{ref}/json")
        ref = (info or {}).get("ContainerID") or ""
        if not ref:
            return None
    info = _daemon_get(socket_path, f"/containers/{ref}/json")
    name = (info or {}).get("Name")
    return name.lstrip("/") if isinstance(name, str) else None


def decide(policy: dict, method: str, path: str, lookup) -> str | None:
    """None when the call is allowed, else why not. `lookup(kind, ref)` names the
    container a reference points at."""
    routed = route(method, path)
    if routed is None:
        return f"{method} {_VERSION.sub('', path)} is not a call this scope is granted"
    action, kind, ref = routed
    if action == "ping":
        return None
    actions = policy.get("actions") or []
    if action not in actions:
        return f"`{action}` is not among this scope's docker actions ({', '.join(actions)})"
    if kind is None:
        return None
    name = lookup(kind, ref)
    patterns = policy.get("containers") or []
    if name is None:
        return f"no container behind {ref!r}"
    if not any(fnmatch.fnmatchcase(name, p) for p in patterns):
        return f"container `{name}` is outside {', '.join(patterns)}"
    return None


def _read_head(conn: socket.socket) -> tuple[bytes, bytes]:
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = conn.recv(65536)
        if not chunk:
            raise ConnectionError("client closed before a full request head")
        data += chunk
        if len(data) > _MAX_HEAD:
            raise ConnectionError("request head too large")
    head, _, rest = data.partition(b"\r\n\r\n")
    return head, rest


def _refuse(conn: socket.socket, status: int, message: str) -> None:
    body = json.dumps({"message": f"thalamus docker gate: {message}"}).encode()
    conn.sendall(f"HTTP/1.1 {status} Refused\r\nContent-Type: application/json\r\n"
                 f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body)


def _pipe(source: socket.socket, sink: socket.socket) -> None:
    try:
        while True:
            chunk = source.recv(65536)
            if not chunk:
                break
            sink.sendall(chunk)
    except OSError:
        pass
    try:
        sink.shutdown(socket.SHUT_WR)
    except OSError:
        pass


def handle(conn: socket.socket, token: str, policy: dict, socket_path: str, lookup=None) -> None:
    """Serve one client connection: one request, checked, then forwarded."""
    lookup = lookup or (lambda kind, ref: container_name(socket_path, kind, ref))
    upstream = None
    try:
        head, rest = _read_head(conn)
        request_line, *lines = head.decode("latin-1").split("\r\n")
        method, target, version = request_line.split(" ", 2)
        headers = {}
        for line in lines:
            key, _, value = line.partition(":")
            headers[key.strip().lower()] = value.strip()
        prefix = f"/{token}"
        if not secrets.compare_digest(target[:len(prefix)], prefix) or \
                not target[len(prefix):].startswith("/"):
            _refuse(conn, 403, "this gate was not opened for this caller")
            return
        target = target[len(prefix):]
        if "transfer-encoding" in headers:
            _refuse(conn, 411, "a chunked request body is not forwarded")
            return
        length = int(headers.get("content-length") or 0)
        if length < 0 or length > _MAX_BODY:
            _refuse(conn, 413, "request body too large")
            return
        why = decide(policy, method, target.split("?", 1)[0], lookup)
        if why:
            _refuse(conn, 403, why)
            return
        body = rest
        while len(body) < length:
            chunk = conn.recv(65536)
            if not chunk:
                return
            body += chunk
        body = body[:length]
        upgrade = "upgrade" in headers.get("connection", "").lower()
        out = [f"{method} {target} {version}"]
        for line in lines:
            key = line.partition(":")[0].strip().lower()
            if not upgrade and key in ("connection", "keep-alive"):
                continue
            out.append(line)
        if not upgrade:
            out.append("Connection: close")
        upstream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        upstream.connect(socket_path)
        upstream.sendall("\r\n".join(out).encode("latin-1") + b"\r\n\r\n" + body)
        if upgrade:
            # A hijacked exec stream: what follows the request is that exec's stdin.
            feeder = threading.Thread(target=_pipe, args=(conn, upstream), daemon=True)
            feeder.start()
            _pipe(upstream, conn)
            feeder.join(timeout=1)
        else:
            _pipe(upstream, conn)
    except (OSError, ValueError, ConnectionError):
        pass
    finally:
        for s in (conn, upstream):
            if s is not None:
                try:
                    s.close()
                except OSError:
                    pass


def serve(listener: socket.socket, token: str, policy: dict, socket_path: str) -> None:
    """Accept until the process is killed, one thread per connection."""
    while True:
        try:
            conn, _ = listener.accept()
        except OSError:
            return
        threading.Thread(target=handle, args=(conn, token, policy, socket_path),
                         daemon=True).start()


def fork_server(listener: socket.socket, serve_forever) -> None:
    """Fork `serve_forever()` as the helper of the command this process is about to
    become, and close `listener` in the parent.

    Called before the confinement is applied, so the helper is not confined. It dies
    with the command: the kernel signals it when its parent (the command, after the
    exec) exits. Its stdio is /dev/null and it holds no descriptor but `listener`.
    """
    parent = os.getpid()
    pid = os.fork()
    if pid == 0:  # the helper
        try:
            libc = ctypes.CDLL(None, use_errno=True)
            libc.prctl(1, signal.SIGKILL, 0, 0, 0)  # PR_SET_PDEATHSIG
            if os.getppid() != parent:
                os._exit(0)
            devnull = os.open(os.devnull, os.O_RDWR)
            for fd in (0, 1, 2):
                os.dup2(devnull, fd)
            os.closerange(3, listener.fileno())
            os.closerange(listener.fileno() + 1, 1024)
            serve_forever()
        finally:
            os._exit(0)
    listener.close()


def start(policy: dict) -> dict[str, str]:
    """Fork the gate for the command this process is about to become, and return the
    environment that points the docker CLI at it."""
    socket_path = policy.get("socket") or "/var/run/docker.sock"
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(16)
    port = listener.getsockname()[1]
    token = secrets.token_hex(16)
    fork_server(listener, lambda: serve(listener, token, policy, socket_path))
    return {"DOCKER_HOST": f"tcp://127.0.0.1:{port}/{token}"}
