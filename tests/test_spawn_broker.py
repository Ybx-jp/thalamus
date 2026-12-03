"""The spawn broker: what it admits, what it refuses, and that a manifest arms it."""

from __future__ import annotations

import socket
import subprocess
import threading

import pytest
from pydantic import ValidationError

from thalamus.contract.manifest import ExpertManifest, shell_confinement
from thalamus.harness import spawn_broker

POLICY = {"scopes": ["architect", "qe"]}
SCOPES = {"main", "architect", "qe", "designer"}
HARNESSES = ("claude", "codex")


def _request(**over):
    base = {"action": "spawn", "scope": "architect", "dir": "/tmp", "session": "thalamus",
            "room": "", "harness": "claude"}
    return {**base, **over}


def test_admits_a_granted_scope_in_a_real_directory():
    assert spawn_broker.decide(POLICY, _request(), SCOPES, HARNESSES) is None
    assert spawn_broker.decide(POLICY, _request(room="atlas-2"), SCOPES, HARNESSES) is None


@pytest.mark.parametrize("over, fragment", [
    ({"scope": "designer"}, "outside this scope's spawn grant"),
    ({"dir": "/no/such/dir"}, "not a directory"),
    ({"session": "other"}, "`thalamus` session only"),
    ({"room": "../x"}, "room name"),
    ({"harness": "sh"}, "harness must be one of"),
    ({"kickoff": "rm -rf ~"}, "unknown field"),
    ({"action": "send-keys"}, "only action"),
    ({"dir": 3}, "string"),
])
def test_refuses_everything_else(over, fragment):
    why = spawn_broker.decide(POLICY, _request(**over), SCOPES, HARNESSES)
    assert why and fragment in why


def test_refuses_a_granted_pattern_that_names_no_scope():
    why = spawn_broker.decide({"scopes": ["*"]}, _request(scope="ghost"), SCOPES, HARNESSES)
    assert why and "no scope `ghost`" in why


def test_argv_carries_each_field_as_one_argument(tmp_path):
    argv = spawn_broker.argv_for(_request(dir=str(tmp_path), room="r1", scope="qe"))
    assert argv[argv.index("spawn") + 1] == "qe"
    assert argv[argv.index("--dir") + 1] == str(tmp_path)
    assert argv[argv.index("--room") + 1] == "r1"


def _serve(token, policy, run):
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)

    def once():
        conn, _ = listener.accept()
        spawn_broker.handle(conn, token, policy, run=run)

    thread = threading.Thread(target=once, daemon=True)
    thread.start()
    return f"127.0.0.1:{listener.getsockname()[1]}/{token}", thread, listener


def test_round_trip_runs_the_ordinary_spawn_and_returns_its_exit(tmp_path):
    seen = []

    def run(argv, **kwargs):
        seen.append((argv, kwargs["env"]))
        return subprocess.CompletedProcess(argv, 0, "Spawned `qe`\n", "")

    address, thread, listener = _serve("tok", {"scopes": ["qe"]}, run)
    status, output = spawn_broker.request_spawn(
        address, {"scope": "qe", "dir": str(tmp_path), "session": "thalamus",
                  "room": None, "harness": "claude"})
    thread.join(5)
    listener.close()
    assert (status, output) == (0, "Spawned `qe`\n")
    argv, env = seen[0]
    assert argv[3] == "spawn" and spawn_broker.ENV_VAR not in env


def test_a_wrong_token_runs_nothing(tmp_path):
    ran = []
    address, thread, listener = _serve(
        "right", {"scopes": ["qe"]}, lambda *a, **k: ran.append(a))
    status, output = spawn_broker.request_spawn(
        address.replace("/right", "/wrong"),
        {"scope": "qe", "dir": str(tmp_path), "session": "thalamus", "harness": "claude"})
    thread.join(5)
    listener.close()
    assert status == 2 and "not opened for this caller" in output and not ran


def test_manifest_grants_spawn_only_to_a_confined_scope(tmp_path):
    base = {"scope": "boxed", "name": "Boxed"}
    with pytest.raises(ValidationError, match="spawn access is granted to a confined shell"):
        ExpertManifest(**base, spawn={"scopes": ["qe"]})
    assert shell_confinement(ExpertManifest(**base)) is None
    confined = ExpertManifest(
        **base, spawn={"scopes": ["qe"]},
        write_boundary={"write_roots": [str(tmp_path)], "reason": "t"})
    assert shell_confinement(confined)["spawn"] == {"scopes": ["qe"]}
    plain = ExpertManifest(**base, write_boundary={"write_roots": [str(tmp_path)], "reason": "t"})
    assert shell_confinement(plain)["spawn"] is None
