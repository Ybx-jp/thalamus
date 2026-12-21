"""Shell confinement — a scope's `Bash` and `Monitor` commands rewritten by
`role-guard.sh` to run under `harness/confine.py`.

Driven end to end: the guard's `updatedInput` is run the way the Bash tool runs a
command (`bash -c` on the rewritten text), and each case asserts on what the kernel
did to the command, with the unconfined run of the same command as its control.
Skipped where the kernel has no Landlock, since there the launcher refuses to run
anything — which is itself asserted.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from thalamus.harness import confine

HOOKS = Path(__file__).resolve().parents[1] / "src" / "thalamus" / "harness" / "hooks" / "claude-code"
REPO = Path(__file__).resolve().parents[1]

needs_landlock = pytest.mark.skipif(
    confine.landlock_abi() == 0, reason="the kernel has no Landlock")


def _config(tmp_path: Path, credentials: str = "") -> str:
    experts = tmp_path / "config" / "experts"
    experts.mkdir(parents=True)
    (experts / "boxed.yaml").write_text(
        "scope: boxed\nname: Boxed\n"
        "write_boundary:\n"
        f"  write_roots: [\"{tmp_path}/work\"]\n"
        "  reason: boxed writes only under work/\n" + credentials)
    (experts / "free.yaml").write_text("scope: free\nname: Free\n")
    (tmp_path / "work").mkdir()
    (tmp_path / "outside").mkdir()
    return str(tmp_path / "config")


def _guard(tmp_path, tool_input, env, tool_name="Bash", agent_type=None):
    payload = {"session_id": "cf-1", "cwd": str(tmp_path), "hook_event_name": "PreToolUse",
               "tool_name": tool_name, "tool_input": tool_input}
    if agent_type:
        payload["agent_type"] = agent_type
    full_env = {"HOME": str(tmp_path), "PATH": os.environ["PATH"], **env}
    return subprocess.run([str(HOOKS / "role-guard.sh")], input=json.dumps(payload),
                          capture_output=True, text=True, env=full_env, timeout=60)


def _run(tmp_path, command, config, extra_env=None, tool_name="Bash"):
    """Guard the command as scope `boxed`, then run what the guard returned."""
    guard = _guard(tmp_path, {"command": command, "description": "t"},
                   {"THALAMUS_CONFIG_DIR": config, "CLAUDE_CODE_AGENT": "thalamus-boxed"},
                   tool_name=tool_name)
    assert guard.returncode == 0, guard.stderr
    answer = json.loads(guard.stdout)["hookSpecificOutput"]
    assert answer["updatedInput"]["description"] == "t", "the rest of the input is kept"
    rewritten = answer["updatedInput"]["command"]
    env = {"HOME": str(tmp_path), "PATH": os.environ["PATH"], **(extra_env or {})}
    return subprocess.run(["bash", "-c", f"{rewritten}\necho \"__rc=$? __cwd=$(pwd)\""],
                          capture_output=True, text=True, env=env, cwd=tmp_path, timeout=60)


@needs_landlock
class TestConfinedCommand:
    def test_a_write_outside_the_roots_is_refused_and_inside_is_not(self, tmp_path):
        config = _config(tmp_path)
        out = _run(tmp_path, f"echo a > {tmp_path}/work/a; echo b > {tmp_path}/outside/b",
                   config)
        assert (tmp_path / "work" / "a").read_text() == "a\n"
        assert not (tmp_path / "outside" / "b").exists()
        assert "Permission denied" in out.stderr

    def test_a_script_the_command_starts_is_confined_too(self, tmp_path):
        """The script proxy: write a script where writing is allowed, then run it."""
        config = _config(tmp_path)
        script = tmp_path / "work" / "proxy.py"
        out = _run(tmp_path, f"printf 'open(\"{tmp_path}/outside/p\", \"w\").write(\"x\")' "
                             f"> {script} && python3 {script}", config)
        assert script.exists()
        assert not (tmp_path / "outside" / "p").exists()
        assert "PermissionError" in out.stderr

    def test_a_cd_persists_and_the_exit_status_survives(self, tmp_path):
        config = _config(tmp_path)
        out = _run(tmp_path, f"cd {tmp_path}/outside && exit 7", config)
        assert f"__rc=7 __cwd={tmp_path}/outside" in out.stdout
        out = _run(tmp_path, "false", config)
        assert f"__rc=1 __cwd={tmp_path}" in out.stdout

    def test_a_command_with_its_own_heredoc_runs_verbatim(self, tmp_path):
        config = _config(tmp_path)
        out = _run(tmp_path, "cat <<'EOF'\nline one\nEOF", config)
        assert out.stdout.startswith("line one\n")

    def test_a_unix_stream_socket_is_refused(self, tmp_path):
        """tmux, the Docker daemon and an SSH agent are reached this way, and each can
        write for a command that cannot."""
        config = _config(tmp_path)
        path = str(tmp_path / "s.sock")
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(path)
        server.listen(1)
        try:
            probe = (f"python3 -c 'import socket; s=socket.socket(socket.AF_UNIX); "
                     f"s.connect(\"{path}\"); print(\"connected\")'")
            control = subprocess.run(["bash", "-c", probe], capture_output=True, text=True)
            assert "connected" in control.stdout
            out = _run(tmp_path, probe, config)
            assert "connected" not in out.stdout
            assert "PermissionError" in out.stderr
        finally:
            server.close()

    def test_io_uring_is_refused(self, tmp_path):
        """`IORING_OP_SOCKET` opens a socket without the `socket` call the filter
        inspects, so the ring itself is refused."""
        probe = ("python3 -c 'import ctypes; libc=ctypes.CDLL(None, use_errno=True); "
                 "params=ctypes.create_string_buffer(120); "
                 "fd=libc.syscall(425, 4, params); "
                 "print(\"ring\" if fd >= 0 else \"errno=%d\" % ctypes.get_errno())'")
        control = subprocess.run(["bash", "-c", probe], capture_output=True, text=True)
        if "ring" not in control.stdout:
            pytest.skip(f"io_uring is unavailable here: {control.stdout.strip()}")
        out = _run(tmp_path, probe, _config(tmp_path))
        assert "errno=13" in out.stdout, out.stdout + out.stderr

    @pytest.mark.skipif(platform.machine() != "x86_64" or not shutil.which("cc"),
                        reason="needs x86_64 and a C compiler")
    def test_a_socket_through_the_i386_entry_is_refused(self, tmp_path):
        """`int 0x80` reaches the i386 syscall table, where `socket` has another number."""
        source = tmp_path / "compat.c"
        source.write_text(
            "#include <sys/socket.h>\n#include <sys/un.h>\n#include <string.h>\n"
            "#include <stdio.h>\n"
            "int main(int c, char **v) { long fd;\n"
            "  __asm__ volatile (\"int $0x80\" : \"=a\"(fd)"
            " : \"a\"(359L), \"b\"(1L), \"c\"(1L), \"d\"(0L) : \"memory\");\n"
            "  if (fd < 0) { printf(\"errno=%ld\\n\", -fd); return 1; }\n"
            "  struct sockaddr_un a; memset(&a, 0, sizeof a); a.sun_family = AF_UNIX;\n"
            "  strncpy(a.sun_path, v[1], sizeof a.sun_path - 1);\n"
            "  if (connect(fd, (struct sockaddr *)&a, sizeof a) < 0) return 1;\n"
            "  printf(\"connected\\n\"); return 0; }\n")
        binary = tmp_path / "compat"
        built = subprocess.run(["cc", "-o", str(binary), str(source)],
                               capture_output=True, text=True)
        if built.returncode:
            pytest.skip(f"cannot build the probe: {built.stderr}")
        path = str(tmp_path / "s.sock")
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(path)
        server.listen(1)
        try:
            control = subprocess.run([str(binary), path], capture_output=True, text=True)
            if "connected" not in control.stdout:
                pytest.skip(f"the kernel has no i386 entry: {control.stdout.strip()}")
            out = _run(tmp_path, f"{binary} {path}", _config(tmp_path))
            assert "connected" not in out.stdout
            assert "errno=13" in out.stdout, out.stdout + out.stderr
        finally:
            server.close()

    def test_credentials_strip_inject_and_hide(self, tmp_path):
        token = tmp_path / ".thalamus" / "credentials" / "boxed" / "github"
        token.parent.mkdir(parents=True)
        token.write_text("scoped-token\n")
        stored = tmp_path / ".config" / "gh"
        stored.mkdir(parents=True)
        (stored / "hosts.yml").write_text("oauth_token: operator\n")
        config = _config(tmp_path, (
            "credentials:\n"
            "  strip_env: [\"SSH_AUTH_SOCK\", \"*_TOKEN\"]\n"
            "  env: {GH_TOKEN: \"~/.thalamus/credentials/boxed/github\"}\n"
            "  hide: [\"~/.config/gh\"]\n"))
        out = _run(tmp_path,
                   "echo \"gh=$GH_TOKEN other=${OTHER_TOKEN:-} sock=${SSH_AUTH_SOCK:-}\"; "
                   f"cat {stored}/hosts.yml; cat {token}",
                   config, {"OTHER_TOKEN": "leak", "SSH_AUTH_SOCK": "/tmp/agent"})
        assert "gh=scoped-token other= sock=" in out.stdout
        assert "operator" not in out.stdout
        assert out.stdout.count("scoped-token") == 1, "the token file itself is hidden"

    def test_monitor_commands_are_confined_the_same_way(self, tmp_path):
        config = _config(tmp_path)
        _run(tmp_path, f"echo b > {tmp_path}/outside/m", config, tool_name="Monitor")
        assert not (tmp_path / "outside" / "m").exists()


class TestWhoIsConfined:
    def test_a_subagent_of_another_scope_is_not_rewritten(self, tmp_path):
        """A designer starts frontend subagents to build; their commands run under
        frontend's boundary, not the designer's."""
        config = _config(tmp_path)
        result = _guard(tmp_path, {"command": "true"},
                        {"THALAMUS_CONFIG_DIR": config, "CLAUDE_CODE_AGENT": "thalamus-boxed"},
                        agent_type="thalamus-free")
        assert result.returncode == 0
        assert result.stdout == ""

    def test_a_generic_subagent_of_a_confined_scope_is_rewritten(self, tmp_path):
        """#490: the general-purpose subagent is the route the boundary has to hold on."""
        config = _config(tmp_path)
        result = _guard(tmp_path, {"command": "true"},
                        {"THALAMUS_CONFIG_DIR": config, "CLAUDE_CODE_AGENT": "thalamus-boxed"},
                        agent_type="general-purpose")
        assert result.returncode == 0
        assert "confine.py" in json.loads(result.stdout)["hookSpecificOutput"][
            "updatedInput"]["command"]

    def test_main_is_never_rewritten(self, tmp_path):
        result = _guard(tmp_path, {"command": "true"}, {})
        assert result.stdout == ""


class TestRefusal:
    def test_a_missing_token_refuses_to_run_the_command(self, tmp_path):
        """Confinement that cannot be applied runs nothing, rather than running the
        command with less than was declared."""
        config = _config(tmp_path, (
            "credentials:\n  env: {GH_TOKEN: \"~/.thalamus/credentials/boxed/missing\"}\n"))
        out = _run(tmp_path, f"echo ran > {tmp_path}/work/ran", config)
        assert not (tmp_path / "work" / "ran").exists()
        assert "refusing to run this command unconfined" in out.stderr

    def test_without_landlock_nothing_runs(self, monkeypatch):
        monkeypatch.setattr(confine, "landlock_abi", lambda: 0)
        with pytest.raises(confine.Unconfinable):
            confine.apply_landlock(["/tmp"], None)


def test_grant_beneath_spells_everything_but_the_excluded_paths(tmp_path):
    for d in ("a/secret", "a/open", "b"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "a" / "link").symlink_to(tmp_path / "a" / "secret")
    granted = confine.grant_beneath(str(tmp_path), [str(tmp_path / "a" / "secret")])
    assert sorted(granted) == sorted([str(tmp_path / "a" / "open"), str(tmp_path / "b")])


@needs_landlock
def test_a_spec_past_the_argument_limit_still_runs(tmp_path):
    """One argv string is capped at 128 KiB; `~/.claude/projects/*/memory` expanded to
    ~1,500 roots on the operator's box, past it, and the command would not start."""
    roots = []
    for i in range(1500):
        root = tmp_path / "projects" / f"-home-user-code-a-long-project-name-{i:04d}" / "memory"
        root.mkdir(parents=True)
        roots.append(str(root))
    spec = {"scope": "wide", "write": roots, "hide": [], "env": {}, "strip_env": []}
    assert len(json.dumps(spec)) > 128 * 1024
    command = confine.build_command(
        sys.executable, confine.__file__, spec,
        f"echo ok > {roots[-1]}/note && cat {roots[-1]}/note", str(tmp_path / "cwd"))
    out = subprocess.run(["bash", "-c", command], capture_output=True, text=True,
                         env={"HOME": str(tmp_path), "PATH": os.environ["PATH"]}, timeout=60)
    assert out.stdout == "ok\n", out.stderr
