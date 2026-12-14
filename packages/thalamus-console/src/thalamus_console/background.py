"""What a session still has running in the background: the read view's strip.

The design is the designer's (Penpot "Console activity — the work line", frames 13,
13b, 13c and "13 · Spec — background"). The terminal's footer says "3 shells · 2
agents"; the read view said nothing, so a session whose turn had ended with work still
out read as finished. This module reduces a transcript to the list the strip draws. It
claims only what the transcript shows launched and not yet ended: never a guess from
elapsed time, never a read of the pane.

A task is launched by a call's result, not by its input: an Agent call comes back
`async_launched` with an `agentId` whether or not it asked for the background (measured
on this box's transcripts, Claude Code 2.1.332), a Bash call comes back with a
`backgroundTaskId`, a Monitor call with a `taskId`. A SendMessage that comes back with
`resumedAgentId` runs a finished agent again under its old id, and it is listed again
from that call: it is running, and its next notice ends it.

A task ends when its `<task-notification>` carries a `<status>` (completed, failed,
killed), when a monitor's event says it expired, or when a TaskStop names it and
succeeds. An agent's notice that it "is waiting on its own background work" carries
`completed` and does not end it: the agent goes on when that work reports. A monitor's
other events only move its "last event". The notice is read where
Claude Code first writes it, the `enqueue` of its prompt queue: a notice absorbed into a
running turn is often written nowhere else (measured on this box's transcripts, 2.1.332:
of the task notices in one session's queue, most had an `enqueue` and a `remove` and no
`queued_command` attachment). A delivery whose text an `enqueue` already carried is the
same notice and is not applied twice; one with no `enqueue` before it is applied.
(A0337, cites-as-live)
"""

from __future__ import annotations

import html
import re
from collections import Counter
from collections.abc import Callable

KINDS = ("agent", "shell", "monitor")
_NOTICE = re.compile(r"<task-notification>(.*?)</task-notification>", re.S)
# Claude Code 2.1.334 (measured 2026-12-01): `<status>completed</status>` with this
# summary, and a note that the agent "may resume on its own when that work completes".
_WAITING = re.compile(r'Agent ".*" is waiting on its own background work', re.S)
_LAUNCHERS = ("Agent", "Task", "Bash", "Monitor", "TaskStop", "SendMessage")
# The cap on calls held while their result is awaited, and on agents remembered for a
# resume: both maps live as long as the feed.
_HELD = 400


def _field(body: str, tag: str) -> str:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", body, re.S)
    return html.unescape(m.group(1).strip()) if m else ""


def _fold(text: object) -> str:
    return " ".join(str(text).split())


def _texts(content: object) -> list[str]:
    """The text a user record or a queued prompt carries, block by block."""
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        return [b.get("text") or "" for b in content
                if isinstance(b, dict) and b.get("type") == "text"]
    return []


def counts_words(rows: list[dict]) -> str:
    """The folded strip's counts in plain words: "2 agents · 3 shells · 1 monitor".

    Kinds in the strip's order, a kind with none left out, singular and plural agreeing.
    The server composes it so the client prints it and decides nothing.
    """
    n = Counter(r["kind"] for r in rows)
    return " · ".join(f"{n[k]} {k}{'' if n[k] == 1 else 's'}" for k in KINDS if n[k])


def outlived(rows: list[dict], begun: float) -> list[dict]:
    """The rows still out once the agents of a process that has exited are left out.

    `begun` is when the window's process started (0 when unknown, which leaves out
    nothing). A background agent runs inside the Claude Code process, so one launched
    before `begun` died with the process that launched it, and a resume does not pick
    it back up; Claude Code writes no end for it. A shell or a monitor gets one, and
    its own end record clears it.
    """
    if not begun:
        return rows
    return [r for r in rows if not (
        r["kind"] == "agent" and r["started"] is not None and r["started"] < begun)]


class Background:
    """One transcript's background tasks, fed record by record, oldest first.

    `item_of(tool_use_id)` names the feed item a call was drawn as, so a row can jump
    to the call that launched it; a transcript read without a feed passes nothing.
    """

    def __init__(self, item_of: Callable[[str], int | None] | None = None) -> None:
        self._item_of = item_of or (lambda _tid: None)
        self._calls: dict[str, dict] = {}
        self._live: dict[str, dict] = {}
        self._agents: dict[str, dict] = {}
        self._queued: Counter = Counter()
        # Tasks whose end was read, by id. A task that ends at once can be written up
        # before the result that launched it (measured: a background command's notice
        # was enqueued ahead of its own tool result), so a launch checks here first.
        self._ended: dict[str, None] = {}
        # The newest call this transcript made, for a subagent's second line.
        self.newest_call: dict | None = None

    # ---- reading records ----

    def ingest(self, record: dict, now: float | None) -> None:
        if not isinstance(record, dict):
            return
        kind = record.get("type")
        if kind == "queue-operation":
            if record.get("operation") == "enqueue" and isinstance(record.get("content"), str):
                for body in _NOTICE.findall(record["content"]):
                    self._queued[body] += 1
                    self._notice(body, now)
            return
        if kind == "attachment":
            att = record.get("attachment")
            if isinstance(att, dict) and att.get("type") == "queued_command":
                for text in _texts(att.get("prompt")):
                    self._delivered(text, now)
            return
        content = (record.get("message") or {}).get("content")
        if kind == "assistant" and isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    self._call(block, now)
            return
        if kind != "user":
            return
        for text in _texts(content):
            self._delivered(text, now)
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    self._result(block, record.get("toolUseResult"))

    def _call(self, block: dict, now: float | None) -> None:
        name = block.get("name") or ""
        inp = block.get("input") if isinstance(block.get("input"), dict) else {}
        self.newest_call = {"name": name, "input": inp}
        if name not in _LAUNCHERS or not block.get("id"):
            return
        self._calls[block["id"]] = {"name": name, "input": inp, "started": now}
        while len(self._calls) > _HELD:
            self._calls.pop(next(iter(self._calls)))

    def _result(self, block: dict, launched: object) -> None:
        tid = block.get("tool_use_id")
        if not isinstance(tid, str):
            return
        call = self._calls.pop(tid, None)
        if call is None or block.get("is_error") or not isinstance(launched, dict):
            return
        name, inp = call["name"], call["input"]
        desc = inp.get("description") if isinstance(inp.get("description"), str) else ""
        row = {"started": call["started"], "item": self._item_of(tid)}
        launched_id = next((launched.get(k) for k in ("agentId", "backgroundTaskId", "taskId")
                            if isinstance(launched.get(k), str)), None)
        if name in ("Agent", "Task", "Bash", "Monitor") and launched_id in self._ended:
            return
        if name in ("Agent", "Task") and isinstance(launched.get("agentId"), str) \
                and launched.get("status") == "async_launched":
            text = launched.get("description") or desc
            agent = {**row, "id": launched["agentId"], "kind": "agent",
                     "text": _fold(text) if isinstance(text, str) else ""}
            # The call's `name`, or else its agent type: what the terminal's agent list
            # shows beside the same agent (frame 13b's "thalamus-qe" is a type).
            for key in ("name", "subagent_type"):
                if isinstance(inp.get(key), str) and inp[key].strip():
                    agent["name"] = inp[key].strip()
                    break
            self._live[agent["id"]] = agent
            self._agents[agent["id"]] = agent
            while len(self._agents) > _HELD:
                self._agents.pop(next(iter(self._agents)))
        elif name == "Bash" and isinstance(launched.get("backgroundTaskId"), str):
            text = desc or _fold(inp.get("command") or "")
            self._live[launched["backgroundTaskId"]] = {
                **row, "id": launched["backgroundTaskId"], "kind": "shell", "text": text}
        elif name == "Monitor" and isinstance(launched.get("taskId"), str):
            self._live[launched["taskId"]] = {
                **row, "id": launched["taskId"], "kind": "monitor", "text": desc,
                "last_event": None}
        elif name == "TaskStop":
            stopped = launched.get("task_id") or inp.get("task_id") or inp.get("shell_id")
            if isinstance(stopped, str):
                self._end(stopped)
        elif name == "SendMessage" and isinstance(launched.get("resumedAgentId"), str):
            known = self._agents.get(launched["resumedAgentId"])
            if known is not None:
                self._ended.pop(known["id"], None)
                self._live[known["id"]] = {**known, **row}

    def _delivered(self, text: str, now: float | None) -> None:
        for body in _NOTICE.findall(text):
            if self._queued[body]:
                self._queued[body] -= 1
                if not self._queued[body]:
                    del self._queued[body]
                continue
            self._notice(body, now)

    def _notice(self, body: str, now: float | None) -> None:
        task_id = _field(body, "task-id")
        if _WAITING.fullmatch(_field(body, "summary")):
            # An agent that stopped with background work of its own still out reports
            # `completed` and is not done: "the same task-id notifies again".
            return
        if _field(body, "status") or _field(body, "event").startswith("[Monitor expired"):
            self._end(task_id)
            return
        task = self._live.get(task_id)
        if task is not None and task["kind"] == "monitor":
            task["last_event"] = now

    def _end(self, task_id: str) -> None:
        self._live.pop(task_id, None)
        self._ended[task_id] = None
        while len(self._ended) > _HELD:
            self._ended.pop(next(iter(self._ended)))

    # ---- what the strip draws ----

    def running(self) -> list[dict]:
        """The tasks still out: agents, then shells, then monitors, oldest first within
        a kind. Copies, so a caller can add to a row without writing into the feed."""
        order = {k: i for i, k in enumerate(KINDS)}
        rows = sorted(self._live.values(),
                      key=lambda r: (order[r["kind"]], r["started"] or 0, r["id"]))
        return [dict(r) for r in rows]
