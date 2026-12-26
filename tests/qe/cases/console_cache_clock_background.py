"""A session whose turn is over shows its prompt cache clock while background work runs.

docs/console.md, *The prompt cache*: once a turn is over the read view and the roster say
how long the cached context has left, and a running turn shows no clock because its calls
refresh the cache. A background task's calls do not refresh the main session's cache, so a
session waiting only on one is a session whose turn is over.

**What Claude Code writes in that state** (measured on 2.1.358, by recording a session's
`sessions/<pid>.json` across turns that ended with one task still out):

- a background shell, or a monitor: `status` goes `busy` -> `shell` when the turn ends,
  and leaves `shell` when the task's notice starts the next turn. With nothing out, the
  same turn end goes `busy` -> `idle`.
- a background agent: `status` stays `busy`, `statusUpdatedAt` unmoved, from before the
  turn's end until after the agent's. Status alone cannot tell this from a running turn;
  the transcript can: the turn's last record is a `system` / `turn_duration`, here with
  `pendingBackgroundAgentCount`.

The console reads `shell` as a finished turn, and takes a `busy` session's turn as over when
its transcript says so. One session's descriptor and transcript are replayed through those
states, and the clock is read off both surfaces, `/api/panes` and `/api/read`.

**Controls.** The same session idle carries the clock on both surfaces, so a missing clock
is not a transcript or a descriptor the console never read. The turn that launched the
agent carries none while it is still running, with the agent already out and the status
the same `busy`, so a repair that shows the clock on every busy session stays red.

**Driven red** through `QE_CONSOLE_SRC` against mutated copies of the console: with
`attach_blocked`'s `SHELL_STATUS` branch off, the shell and monitor states lose the clock;
with `_cache_shown` true for every `busy` session, the running-turn control fails; with the
console from before the repair, all three states lose it.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_rig import Rig, RigFailed, console_rig

_SITE = "packages/thalamus-console/src/thalamus_console/server.py::_cache_shown"
_WINDOW = "qe-cache"
_TTL_S = 3600


class _Session:
    """One Claude Code session under a rig window: its pin row, descriptor, transcript."""

    def __init__(self, rig: Rig) -> None:
        self.rig = rig
        rig.tmux("new-window", "-d", "-t", f"{rig.session}:", "-n", _WINDOW,
                 "-c", str(rig.root), "cat")
        row = rig.tmux("list-panes", "-t", f"{rig.session}:{_WINDOW}", "-F",
                       "#{window_index} #{pane_id} #{pane_pid}").stdout.split()
        if len(row) != 3:
            raise RigFailed(f"no pane for window {_WINDOW}: {row}")
        self.index, pane, self.pid = int(row[0]), row[1], int(row[2])
        self.sid, self.cwd = str(uuid.uuid4()), str(rig.root)
        pins = rig.home / ".thalamus" / "pins" / "pins.jsonl"
        pins.parent.mkdir(parents=True, exist_ok=True)
        with pins.open("a") as fh:
            fh.write(json.dumps({"session_id": self.sid, "tmux_pane": pane,
                                 "cwd": self.cwd, "scope": _WINDOW}) + "\n")
        self.descriptor = rig.home / ".claude" / "sessions" / f"{self.pid}.json"
        self.descriptor.parent.mkdir(parents=True, exist_ok=True)
        self.path = rig.home / ".claude" / "projects" / "-qe-rig" / f"{self.sid}.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.at = datetime.now(UTC)
        self.last_call = 0.0

    def status(self, word: str) -> None:
        now = int(datetime.now(UTC).timestamp() * 1000)
        self.descriptor.write_text(json.dumps({
            "pid": self.pid, "sessionId": self.sid, "cwd": self.cwd, "status": word,
            "kind": "interactive", "updatedAt": now, "statusUpdatedAt": now}))

    def _write(self, record: dict) -> None:
        self.at += timedelta(milliseconds=10)
        with self.path.open("a") as fh:
            fh.write(json.dumps({
                "isSidechain": False, "uuid": str(uuid.uuid4()), "sessionId": self.sid,
                "cwd": self.cwd, "timestamp": self.at.isoformat().replace("+00:00", "Z"),
                **record}) + "\n")

    def user(self, content) -> None:
        self._write({"type": "user", "message": {"role": "user", "content": content}})

    def assistant(self, block: dict, stop: str) -> None:
        self._write({"type": "assistant", "message": {
            "id": f"msg_{uuid.uuid4().hex}", "role": "assistant", "content": [block],
            "stop_reason": stop, "usage": {
                "input_tokens": 2, "output_tokens": 5, "cache_read_input_tokens": 20000,
                "cache_creation_input_tokens": 400, "cache_creation": {
                    "ephemeral_1h_input_tokens": 400, "ephemeral_5m_input_tokens": 0}}}})
        self.last_call = self.at.timestamp()

    def launch(self, tool: str, inp: dict, result: dict) -> None:
        """A turn up to its launching call's result: running, with the task out."""
        call = f"toolu_{uuid.uuid4().hex}"
        self.user(f"start one {tool}")
        self.assistant({"type": "tool_use", "id": call, "name": tool, "input": inp}, "tool_use")
        self._write({"type": "user", "toolUseResult": result, "message": {
            "role": "user", "content": [{"type": "tool_result", "tool_use_id": call,
                                         "content": "started"}]}})

    def end_turn(self, agents: int = 0) -> None:
        self.assistant({"type": "text", "text": "started"}, "end_turn")
        pending = {"pendingBackgroundAgentCount": agents} if agents else {}
        self._write({"type": "system", "subtype": "turn_duration", "durationMs": 900, **pending})

    def notice(self, task: str) -> None:
        """The task's end, and the turn its notice starts."""
        self.user(f"<task-notification>\n<task-id>{task}</task-id>\n<status>completed</status>\n"
                  "<summary>done</summary>\n</task-notification>")
        self.end_turn()

    def clocks(self) -> dict[str, bool]:
        """Whether each surface carries this session's clock, by surface."""
        rows = self.rig.get("/api/panes").json()["windows"]
        row = next((w for w in rows if w["index"] == self.index), None)
        read = self.rig.get(f"/api/read?index={self.index}").json()
        if row is None or row.get("session_id") != self.sid or not row.get("observed"):
            raise RigFailed(f"the roster did not observe the planted session: {row}")
        if read.get("session_id") != self.sid:
            raise RigFailed(f"the read view did not read the planted session: {str(read)[:200]}")
        out = {}
        for surface, cache in (("roster", row.get("cache")), ("read view", read.get("cache"))):
            out[surface] = cache is not None
            if cache and abs(cache["expires_at"] - self.last_call - _TTL_S) > 1:
                raise RigFailed(f"{surface} clock is not the newest call's: {cache}")
        return out


def _collapsed(summary: str, got: dict) -> Finding:
    return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL, summary=summary,
                   witness=f"clock shown: {got}", site=_SITE)


def run() -> Finding | None:
    missing: list[str] = []

    def expect_clock(state: str, got: dict) -> None:
        gone = [surface for surface, shown in got.items() if not shown]
        if gone:
            missing.append(f"{state}: no clock in {', '.join(gone)}")

    with console_rig() as rig:
        s = _Session(rig)

        s.user("say ok")
        s.end_turn()
        s.status("idle")
        got = s.clocks()
        if not all(got.values()):
            return _collapsed("control: an idle session with a live cache shows no clock", got)

        s.launch("Agent", {"description": "qe agent", "prompt": "wait", "subagent_type": "Explore"},
                 {"status": "async_launched", "agentId": "aqe01", "description": "qe agent"})
        s.status("busy")
        got = s.clocks()
        if any(got.values()):
            return Finding(
                failure_class=FailureClass.INVARIANT_FALSIFIED,
                summary="a running turn shows a cache clock its next call will move",
                witness=f"busy, turn running, agent out; clock shown: {got}", site=_SITE)
        s.end_turn(agents=1)  # the descriptor is left as it is: Claude Code does not touch it
        expect_clock("agent out (status busy)", s.clocks())
        s.notice("aqe01")

        s.launch("Bash", {"command": "sleep 45", "run_in_background": True},
                 {"stdout": "", "stderr": "", "backgroundTaskId": "bqe01"})
        s.end_turn()
        s.status("shell")
        expect_clock("shell out (status shell)", s.clocks())
        s.notice("bqe01")

        s.launch("Monitor", {"command": "sleep 45; echo done", "description": "qe monitor"},
                 {"taskId": "mqe01", "timeoutMs": 120000, "persistent": False})
        s.end_turn()
        s.status("shell")
        expect_clock("monitor out (status shell)", s.clocks())

    if not missing:
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="a session whose turn is over shows no prompt cache clock while a "
                "background task is out",
        witness="; ".join(missing),
        site=_SITE,
    )


CASE = Case(
    name="console-cache-clock-shown-while-background-work-runs",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_TMUX,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="a session whose turn is over carries its prompt cache clock on the roster and "
            "in the read view while a background agent, shell or monitor is out",
    run=run,
    issue=592,
    fixed=True,
)
