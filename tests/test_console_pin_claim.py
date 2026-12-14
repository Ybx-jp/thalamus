"""
Which `thalamus pin` runs the console takes over from core.

Interfaces: `thalamus_console.plugin.claim_command`, with `commands.pin_elsewhere`
            replaced by a recorder
Infrastructure: none; no tmux, no agent CLI
Scope: the claim decision only. What the console's launch then does with the room is
       `windows.launch`'s, covered with the room code.
"""

from __future__ import annotations

import argparse

import pytest

from thalamus_console import plugin


@pytest.fixture
def claimed(monkeypatch):
    ran: list[argparse.Namespace] = []
    monkeypatch.setattr(plugin.handlers, "pin_elsewhere", ran.append)
    for name in ("TMUX", "THALAMUS_ROOM"):
        monkeypatch.delenv(name, raising=False)
    return ran


def _pin(room: str | None = None) -> argparse.Namespace:
    return argparse.Namespace(scope="main", room=room, harness="claude")


def test_a_room_named_only_by_the_environment_is_launched_in_the_room(monkeypatch, claimed):
    """`--room` defaults to $THALAMUS_ROOM, so outside tmux the variable alone must
    send the launch through the console, as the flag does (#559)."""
    monkeypatch.setenv("THALAMUS_ROOM", "atlas")

    assert plugin.claim_command("pin", _pin()) is True
    assert len(claimed) == 1


def test_the_room_flag_and_tmux_are_still_claimed(monkeypatch, claimed):
    assert plugin.claim_command("pin", _pin(room="atlas")) is True
    monkeypatch.setenv("TMUX", "/tmp/tmux-1000/default,1,0")
    assert plugin.claim_command("pin", _pin()) is True
    assert len(claimed) == 2


def test_no_room_and_no_tmux_is_left_to_core(monkeypatch, claimed):
    """An empty $THALAMUS_ROOM names no room, which is how `resolve_room` reads it."""
    monkeypatch.setenv("THALAMUS_ROOM", "")

    assert plugin.claim_command("pin", _pin()) is None
    assert claimed == []
