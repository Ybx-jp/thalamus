"""The docker gate: what a confined scope's docker CLI may reach.

Driven against a stand-in daemon on a Unix socket that answers the two lookups the
gate makes (`/containers/<ref>/json`, `/exec/<id>/json`) and records every other
request it receives, so each case asserts on what reached the daemon, not only on
what the gate answered.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import threading
from pathlib import Path

import pytest

from thalamus.contract.manifest import ExpertManifest, shell_confinement
from thalamus.harness import confine, docker_gate

HOOKS = Path(__file__).resolve().parents[1] / "src" / "thalamus" / "harness" / "hooks" / "claude-code"
CONTAINERS = {"abc123": "penpot-mcp-1", "def456": "thalamus-graph-1"}
EXECS = {"e1": "abc123", "e2": "def456"}
POLICY = {"containers": ["penpot-*"], "actions": ["read", "exec"]}


class FakeDaemon:
    """A Unix-socket HTTP server standing in for dockerd."""

    def __init__(self, path: str):
        self.path = path
        self.received: list[str] = []
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(path)
        self.server.listen(16)
        threading.Thread(target=self._serve, daemon=True).start()

    def _lookup(self, target: str) -> dict | None:
        parts = target.split("/")
        if parts[1:2] == ["containers"] and parts[-1] == "json":
            ref = parts[2]
            cid = next((c for c in CONTAINERS if c.startswith(ref)), None) or next(
                (c for c, n in CONTAINERS.items() if n == ref), None)
            return {"Id": cid, "Name": "/" + CONTAINERS[cid]} if cid else None
        if parts[1:2] == ["exec"] and parts[-1] == "json":
            cid = EXECS.get(parts[2])
            return {"ContainerID": cid} if cid else None
        return None

    def _serve(self) -> None:
        while True:
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                data += chunk
            conn.settimeout(0.2)
            try:
                while chunk := conn.recv(65536):
                    data += chunk
            except OSError:
                pass
            line = data.split(b"\r\n", 1)[0].decode()
            method, target, _ = line.split(" ", 2)
            # Anything pipelined behind the first request is recorded as received too.
            for extra in re.findall(rb"\r\n\r\n([A-Z]+ \S+) HTTP/1\.1", data):
                self.received.append(extra.decode())
            found = self._lookup(target) if method == "GET" else None
            if found is not None:
                body = json.dumps(found).encode()
                status = "200 OK"
            else:
                self.received.append(f"{method} {target}")
                body = json.dumps({"ok": target}).encode()
                status = "200 OK" if not target.endswith("/json") else "404 Not Found"
            conn.sendall(f"HTTP/1.1 {status}\r\nContent-Length: {len(body)}\r\n"
                         "Connection: close\r\n\r\n".encode() + body)
            conn.close()

    def close(self) -> None:
        self.server.close()


@pytest.fixture
def daemon(tmp_path):
    d = FakeDaemon(str(tmp_path / "docker.sock"))
    yield d
    d.close()


def _gate(daemon, policy=POLICY, token="t0k"):
    """A gate listening on loopback in this process, as `start` would fork it."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(16)
    threading.Thread(target=docker_gate.serve, args=(listener, token, policy, daemon.path),
                     daemon=True).start()
    return listener.getsockname()[1]


def _call(port, method, target, body=b"", extra=""):
    with socket.create_connection(("127.0.0.1", port)) as s:
        s.sendall(f"{method} {target} HTTP/1.1\r\nHost: x\r\nContent-Length: {len(body)}\r\n"
                  f"{extra}\r\n".encode() + body)
        data = b""
        while chunk := s.recv(65536):
            data += chunk
    status = int(data.split(b" ", 2)[1])
    return status, data.partition(b"\r\n\r\n")[2].decode()


class TestRouting:
    @pytest.mark.parametrize("method,path,expected", [
        ("GET", "/v1.56/containers/json", ("read", None, None)),
        ("GET", "/containers/penpot-mcp-1/logs", ("read", "container", "penpot-mcp-1")),
        ("POST", "/v1.56/containers/abc/exec", ("exec", "container", "abc")),
        ("POST", "/exec/e1/start", ("exec", "exec", "e1")),
        ("POST", "/containers/abc/restart", ("restart", "container", "abc")),
        ("HEAD", "/_ping", ("ping", None, None)),
    ])
    def test_a_granted_shape_routes_to_its_action(self, method, path, expected):
        assert docker_gate.route(method, path) == expected

    @pytest.mark.parametrize("method,path", [
        ("POST", "/containers/create"), ("POST", "/build"), ("GET", "/events"),
        ("POST", "/volumes/create"), ("POST", "/images/create"),
        ("DELETE", "/containers/abc"), ("POST", "/containers/abc/archive"),
        ("PUT", "/containers/abc/archive"), ("POST", "/networks/n/connect"),
    ])
    def test_everything_else_routes_nowhere(self, method, path):
        assert docker_gate.route(method, path) is None


class TestGate:
    def test_a_penpot_container_is_reached_by_name_or_id_prefix(self, daemon):
        port = _gate(daemon)
        assert _call(port, "GET", "/t0k/v1.56/containers/penpot-mcp-1/logs")[0] == 200
        assert _call(port, "POST", "/t0k/v1.56/containers/abc/exec", b"{}")[0] == 200
        assert daemon.received == ["GET /v1.56/containers/penpot-mcp-1/logs",
                                   "POST /v1.56/containers/abc/exec"]

    def test_another_container_is_refused_before_the_daemon_sees_it(self, daemon):
        port = _gate(daemon)
        status, body = _call(port, "POST", "/t0k/containers/thalamus-graph-1/exec", b"{}")
        assert status == 403
        assert "thalamus-graph-1" in body
        status, _ = _call(port, "POST", "/t0k/exec/e2/start", b"{}")
        assert status == 403, "an exec ID resolves to the container it runs in"
        assert daemon.received == []

    def test_an_ungranted_action_and_an_unknown_call_are_refused(self, daemon):
        port = _gate(daemon)
        assert _call(port, "POST", "/t0k/containers/penpot-mcp-1/restart")[0] == 403
        assert _call(port, "POST", "/t0k/containers/create", b"{}")[0] == 403
        assert daemon.received == []

    def test_a_caller_without_the_token_is_refused(self, daemon):
        port = _gate(daemon)
        assert _call(port, "GET", "/containers/json")[0] == 403
        assert _call(port, "GET", "/wrong/containers/json")[0] == 403
        assert daemon.received == []

    def test_a_second_request_behind_the_first_is_not_forwarded(self, daemon):
        """Pipelining an unchecked call behind a granted one: the gate forwards
        exactly the first request's declared body and nothing after it."""
        port = _gate(daemon)
        smuggled = b"POST /containers/create HTTP/1.1\r\nContent-Length: 0\r\n\r\n"
        _call(port, "GET", "/t0k/containers/json", extra="", body=b"")
        with socket.create_connection(("127.0.0.1", port)) as s:
            s.sendall(b"GET /t0k/containers/json HTTP/1.1\r\nContent-Length: 0\r\n\r\n"
                      + smuggled)
            while s.recv(65536):
                pass
        assert all("create" not in r for r in daemon.received)

    def test_a_chunked_body_is_refused(self, daemon):
        port = _gate(daemon)
        status, _ = _call(port, "POST", "/t0k/containers/abc/exec",
                          extra="Transfer-Encoding: chunked\r\n")
        assert status == 411
        assert daemon.received == []


class TestManifest:
    def test_docker_without_write_roots_is_refused(self):
        with pytest.raises(ValueError, match="confined shell only"):
            ExpertManifest(scope="x", name="X", docker={"containers": ["penpot-*"]})

    def test_the_grant_rides_in_the_confinement_spec(self, tmp_path):
        manifest = ExpertManifest(scope="x", name="X",
                                  write_boundary={"write_roots": [str(tmp_path)]},
                                  docker={"containers": ["penpot-*"], "actions": ["exec"]})
        spec = shell_confinement(manifest)
        assert spec["docker"]["containers"] == ["penpot-*"]
        assert spec["docker"]["actions"] == ["exec"]
        no_docker = ExpertManifest(scope="x", name="X",
                                   write_boundary={"write_roots": [str(tmp_path)]})
        assert shell_confinement(no_docker)["docker"] is None


@pytest.mark.skipif(confine.landlock_abi() == 0, reason="the kernel has no Landlock")
def test_a_confined_command_reaches_the_gate_and_not_the_socket(tmp_path, daemon):
    """End to end through the guard: the confined command finds DOCKER_HOST pointing at
    a gate that forwards a granted call, while the daemon's own socket is refused."""
    experts = tmp_path / "config" / "experts"
    experts.mkdir(parents=True)
    (experts / "boxed.yaml").write_text(
        "scope: boxed\nname: Boxed\n"
        f"write_boundary:\n  write_roots: [\"{tmp_path}/work\"]\n  reason: r\n"
        f"docker:\n  containers: [\"penpot-*\"]\n  actions: [read]\n  socket: {daemon.path}\n")
    (tmp_path / "work").mkdir()
    probe = (
        "import os, socket, urllib.request\n"
        "host = os.environ['DOCKER_HOST'].replace('tcp://', 'http://')\n"
        "print(urllib.request.urlopen(host + '/containers/penpot-mcp-1/json?x=1').status)\n"
        "try:\n"
        "    s = socket.socket(socket.AF_UNIX)\n"
        f"    s.connect({daemon.path!r}); print('socket reached')\n"
        "except PermissionError:\n"
        "    print('socket refused')\n"
    )
    script = tmp_path / "work" / "probe.py"
    script.write_text(probe)
    payload = {"session_id": "dg", "cwd": str(tmp_path), "tool_name": "Bash",
               "tool_input": {"command": f"python3 {script}"}}
    env = {"HOME": str(tmp_path), "PATH": os.environ["PATH"],
           "THALAMUS_CONFIG_DIR": str(tmp_path / "config"),
           "CLAUDE_CODE_AGENT": "thalamus-boxed"}
    guard = subprocess.run([str(HOOKS / "role-guard.sh")], input=json.dumps(payload),
                           capture_output=True, text=True, env=env, timeout=60)
    assert guard.returncode == 0, guard.stderr
    rewritten = json.loads(guard.stdout)["hookSpecificOutput"]["updatedInput"]["command"]
    out = subprocess.run(["bash", "-c", rewritten], capture_output=True, text=True,
                         env={"HOME": str(tmp_path), "PATH": os.environ["PATH"]},
                         cwd=tmp_path, timeout=60)
    assert out.stdout.split() == ["200", "socket", "refused"], out.stderr
