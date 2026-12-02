"""
The console's PreToolUse hook that refuses a Bash call with no `description`.

Interfaces: packages/thalamus-console/.../hooks/claude-code/bash-description.sh, and
            `thalamus_console.plugin.register_hooks`, which wires it
Infrastructure: bash and jq; no session, no model
Scope: which payloads the script refuses (exit 2, a reason on stderr) and which it lets
       through (exit 0, silent). What Claude Code does with an exit 2 is the vendor's
       behaviour, pinned in the ledger, not exercised here.
"""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from thalamus_console import plugin

SCRIPT = plugin.CLAUDE_HOOKS / "bash-description.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("jq") is None, reason="needs bash and jq")


def _run(payload: dict | str) -> subprocess.CompletedProcess:
    data = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run(["bash", str(SCRIPT)], input=data, capture_output=True,
                          text=True, timeout=30)


def _bash(**fields) -> dict:
    tool_input = {"command": "ls"}
    if "description" in fields:
        tool_input["description"] = fields.pop("description")
    return {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": tool_input, **fields}


@pytest.mark.parametrize("payload", [_bash(), _bash(description=""), _bash(description="  \n")],
                         ids=["absent", "empty", "blank"])
def test_an_undescribed_bash_call_is_refused_with_its_reason(payload):
    done = _run(payload)
    assert done.returncode == 2
    assert "description" in done.stderr and done.stdout == ""


@pytest.mark.parametrize("payload", [
    _bash(description="List the files"),
    _bash(agent_id="agent-1", agent_type="Explore"),
    _bash(conversation_id="c1"),
    _bash(cursor_version="2026.08.11"),
    {"session_id": "s1", "tool_name": "Monitor", "tool_input": {"command": "tail -f x"}},
    "not json",
], ids=["described", "subagent", "cursor-conversation", "cursor-version", "monitor", "unreadable"])
def test_every_other_call_passes_silently(payload):
    done = _run(payload)
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def test_the_plugin_wires_it_before_bash_and_monitor_calls():
    hooks = plugin.register_hooks()
    assert [(h.harness, h.event, h.matcher, h.script) for h in hooks] == [
        ("claude", "PreToolUse", "Bash|Monitor", SCRIPT)]
    assert hooks[0].refusal() == ""
