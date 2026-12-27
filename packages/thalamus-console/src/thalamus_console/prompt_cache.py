"""How long a Claude Code session's prompt cache has left, read from its transcript.

The designer's alert (mockup "Console activity — the work line", frames 15–16): once a
turn is over, the session's cached context expires at a known time, and a message sent
after that pays for the whole context again. Everything here comes from the transcript's
own records (A0312, cites-as-live):

  * Every main-thread assistant record carries the API's `usage`. Its
    `cache_creation` splits what the call wrote to the cache by lifetime:
    `ephemeral_1h_input_tokens` and `ephemeral_5m_input_tokens`.
  * The cache expires at that record's `timestamp` plus that lifetime. A call that
    wrote nothing (a pure cache read) refreshes the entry the last writing call made,
    so it keeps that call's lifetime. A call that wrote to both is read as 5 minutes:
    part of the context expires then, and that is when the cost starts.
  * The context a next message would send is `input_tokens +
    cache_read_input_tokens + cache_creation_input_tokens` of that record.
  * An idle compaction writes no usage of its own. After a compaction boundary the
    cached context no longer exists — the next message creates the summary-sized
    context afresh whenever it is sent — so there is no clock until the next
    assistant record.
  * A turn that ends with a background agent still out closes with a `turn_duration`
    record carrying `pendingBackgroundAgentCount`. From there until the next main-thread
    user or assistant record the session is waiting, not running a turn, though its
    status still reads busy (A0365, cites-as-live).

The reader tails each transcript forward the way `transcript.Feed` does and keeps only
the newest usage, so a roster that polls every live session every 1.2 s parses each
appended byte once, and an unchanged file (mtime and size) costs one `stat`.
"""

from __future__ import annotations

import json
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

HOUR_S = 3600
FIVE_MIN_S = 300

# Readers kept at once; the roster is a handful of windows wide, and an evicted one
# costs a re-read of its transcript on the next poll.
MAX_CLOCKS = 64


def _epoch(ts: object) -> float | None:
    if not isinstance(ts, str) or not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def usage_of(record: dict) -> dict | None:
    """One main-thread assistant record's usage, or None for any other record.

    `{"id", "at", "ttl", "tokens", "read", "fresh"}`: the API message id (one response
    is written as one record per content block, each carrying the same usage), the
    record's time in epoch seconds, the lifetime the call wrote to the cache with (None
    when it wrote nothing), the size of the context, what was read from the cache and
    what was not. A record whose usage is all zeros — Claude Code's `<synthetic>`
    replies — made no call and is None.
    """
    if not isinstance(record, dict) or record.get("type") != "assistant" \
            or record.get("isSidechain"):
        return None
    message = record.get("message")
    if not isinstance(message, dict):
        return None
    usage = message.get("usage")
    if not isinstance(usage, dict):
        return None

    def n(key: str, src: dict = usage) -> int:
        v = src.get(key)
        return v if isinstance(v, int) and v > 0 else 0

    read, made, given = (n("cache_read_input_tokens"), n("cache_creation_input_tokens"),
                         n("input_tokens"))
    tokens = read + made + given
    at = _epoch(record.get("timestamp"))
    if not tokens or at is None:
        return None
    split = usage.get("cache_creation")
    split = split if isinstance(split, dict) else {}
    ttl = (FIVE_MIN_S if n("ephemeral_5m_input_tokens", split)
           else HOUR_S if n("ephemeral_1h_input_tokens", split) else None)
    return {"id": message.get("id") or "", "at": at, "ttl": ttl, "tokens": tokens,
            "read": read, "fresh": made + given}


def is_compaction(record: dict) -> bool:
    return (isinstance(record, dict) and record.get("type") == "system"
            and record.get("subtype") == "compact_boundary"
            and not record.get("isSidechain"))


def ends_turn_awaiting_agents(record: dict) -> bool:
    """Whether a record closes a main-thread turn that left background agents running."""
    return (isinstance(record, dict) and record.get("type") == "system"
            and record.get("subtype") == "turn_duration"
            and not record.get("isSidechain")
            and bool(record.get("pendingBackgroundAgentCount")))


@dataclass
class CacheClock:
    """One transcript's newest usage, tailed forward."""

    path: Path
    offset: int = 0
    buffer: bytes = b""
    stamp: tuple = ()
    last: dict | None = None
    # The lifetime of the newest call that wrote to the cache, which a pure read keeps.
    ttl: int | None = None
    compacted: bool = False
    # The last turn ended with background agents out, and no turn has started since.
    awaiting_agents: bool = False

    def refresh(self) -> None:
        try:
            st = self.path.stat()
        except OSError:
            return
        stamp = (st.st_mtime_ns, st.st_size)
        if stamp == self.stamp:
            return
        self.stamp = stamp
        if st.st_size < self.offset:
            self.offset, self.buffer = 0, b""
            self.last, self.ttl, self.compacted = None, None, False
            self.awaiting_agents = False
        try:
            with self.path.open("rb") as fh:
                fh.seek(self.offset)
                chunk = fh.read()
        except OSError:
            return
        self.offset += len(chunk)
        lines = (self.buffer + chunk).split(b"\n")
        self.buffer = lines.pop()
        for raw in lines:
            # Only these kinds of record matter; the rest are skipped unparsed. A user
            # record matters only as the start of the turn that ends a wait.
            if b'"assistant"' not in raw and b'"compact_boundary"' not in raw \
                    and b'"turn_duration"' not in raw \
                    and not (self.awaiting_agents and b'"user"' in raw):
                continue
            try:
                record = json.loads(raw.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if ends_turn_awaiting_agents(record):
                self.awaiting_agents = True
                continue
            if isinstance(record, dict) and record.get("type") in ("user", "assistant") \
                    and not record.get("isSidechain"):
                self.awaiting_agents = False
            if is_compaction(record):
                self.compacted = True
                continue
            u = usage_of(record)
            if u is None:
                continue
            if u["ttl"] is not None:
                self.ttl = u["ttl"]
            self.last, self.compacted = u, False

    def state(self) -> dict | None:
        """`{"expires_at", "ttl", "tokens"}` for the wire, or None when there is no clock:
        no call yet, a compaction since the last one, or no lifetime ever written."""
        if self.last is None or self.compacted or self.ttl is None:
            return None
        return {"expires_at": self.last["at"] + self.ttl, "ttl": self.ttl,
                "tokens": self.last["tokens"]}


class CacheClocks:
    """The process's readers, one per transcript path, least recently used dropped."""

    def __init__(self, cap: int = MAX_CLOCKS) -> None:
        self._clocks: OrderedDict[Path, CacheClock] = OrderedDict()
        self._cap = cap

    def _read(self, path: Path) -> CacheClock:
        clock = self._clocks.pop(path, None) or CacheClock(path)
        self._clocks[path] = clock
        while len(self._clocks) > self._cap:
            self._clocks.popitem(last=False)
        clock.refresh()
        return clock

    def state(self, path: Path | None) -> dict | None:
        return None if path is None else self._read(path).state()

    def waiting_on_agents(self, path: Path | None) -> bool:
        """Whether the session's turn is over and only background agents are running."""
        return path is not None and self._read(path).awaiting_agents
