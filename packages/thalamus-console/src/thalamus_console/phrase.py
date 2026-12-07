"""A tool call in plain words: what a read-view call row says instead of its input.

The rule is the designer's (mockup "Console activity — the work line", v4, TOOL CALLS
IN PLAIN WORDS, and the call-description spec of 2026-11-30): a call row is the tool's
name and a colon, then what the call does. The raw input stays one tap away in the
call's details.

A call whose input carries its own `description` (Bash and Agent calls) shows that
text, verbatim and at any length, the moment it is served; it is never sent to the
model. Bash's `description` is optional, and the plugin's PreToolUse hook refuses a main
agent's Bash call without one (A0302, cites-as-live). Every other call gets a phrase written by Haiku from its input. A phrase
starts with an -ing verb, is at most 28 characters, carries no code, does not repeat the
tool's name, and says what the call does: not why, and not how it went, since the row's
time and dot say that.

Until a call's phrase arrives the row is the tool's name and the colon, with nothing
after it, at the row's own height, so the phrase adds text without moving the row. A
phrase that fails a check is asked for again once with the reason, then shown anyway:
dropping content is the worst response to a failed check (the operator, 2026-11-28).
If the model cannot be reached the row stays as the name alone, and the call is asked
about again after a cool-down.

Only calls the read view serves are phrased, and they go to the model in batches, one
request in flight at a time: a `claude -p` costs about the same for one call as for
sixty (measured 2026-11-29, Haiku: $0.0039 and 5 s for one, $0.0058 and 7 s for
sixty), so the batch, not the call, is the unit of spend. Phrases are cached by the
call's line, in memory and in an append-only file, so a call is phrased once. Calls a
subagent made are not phrased.

The path is logged end to end, one record per phrased call: when it was queued, when
its batch started, the request time, whether it was retried and why, whether the
phrase it ended with holds, and when it was published. Every failure the worker
catches is logged with its error.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path

MAX_CHARS = 28
# The most calls one request carries, and the most of a call's line the model reads:
# the phrase comes from what the call does, which a heredoc's first 1500 characters
# already say.
BATCH = 40
LINE_CHARS = 1500
# How long the rows stay unphrased after the model could not be reached.
COOLDOWN_S = 300.0
MODEL = "haiku"
# Set to "off" to send no call to the model (the test suite does).
ENV = "THALAMUS_CONSOLE_PHRASES"

# Code in a phrase: a backtick, a snake_case name, a call, a dotted or file name, a
# flag, a camelCase name: the jobs source's own check for a finding's headline, mirrored.
_CODE = re.compile(r"`|\b\w*_\w+|\w\(|\b\w+\.[A-Za-z]\w+|(?<!\w)--?[a-z]|\b[a-z]+[A-Z]\w*")
_ING = re.compile(r"^[A-Za-z]+ing\b")


def label(name: str) -> str:
    """The tool's name as the row says it: lowercase words, an MCP call by its server.

    A CamelCase name is split into its words (`SendMessage` is "send message",
    `WebFetch` "web fetch"), so it reads as words rather than one run of letters.
    """
    if name.startswith("mcp__"):
        parts = name.split("__")
        server = parts[1] if len(parts) > 1 and parts[1] else name
        return server.lower()
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name).lower()


def problem(phrase: str, tool_label: str) -> str | None:
    """Why the phrase breaks a rule, or None when it holds."""
    p = phrase.strip()
    if not p:
        return "it is empty"
    if not _ING.match(p):
        return "it does not start with a verb ending in -ing"
    if len(p) > MAX_CHARS:
        return f"it is {len(p)} characters, over {MAX_CHARS}"
    if _CODE.search(p):
        return "it carries code"
    # Each word of the name by its stem, so "writing" repeats "write" as "editing"
    # repeats "edit", and "fetching" repeats "web fetch".
    words = re.findall(r"[a-z]+", p.lower())
    for part in tool_label.split():
        stem = part[:-1] if part.endswith("e") else part
        if len(stem) >= 3 and any(w.startswith(stem) for w in words):
            return f"it repeats the tool's name, {tool_label}"
    return None


PROMPT = """Each numbered line below is one tool call an AI coding agent made: the tool's name, then its input.
For each, write a short plain-English phrase saying what the call does, for a reader who does not read code. The reader sees the tool's name beside your phrase.
Rules for every phrase:
- Start with a verb ending in -ing ("running", "checking", "cutting").
- At most {max} characters.
- No code: no file names, paths, flags, command or function names, or identifiers with _ or dots.
- Do not repeat the tool's name: for an Edit call write "cutting names on bytes", not "editing the upload code".
- Say what the call does, from its input only. Not why, and not whether it worked.
Answer with only a JSON object mapping each line number (as a string) to its phrase.
"""

RETRY = """Each phrase below broke a rule; the reason follows it. Write it again for the same call.
"""


def _parse(text: str) -> dict[str, str]:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return {}
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): v.strip() for k, v in data.items() if isinstance(v, str) and v.strip()}


def _default_runner(prompt: str) -> str:
    from thalamus.harness.extraction import run_extraction
    return run_extraction(prompt, model=MODEL, harness="claude", timeout=120).text


def _error(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"[:500]


def key_of(line: str) -> str:
    return hashlib.sha1(line.encode("utf-8", "replace")).hexdigest()[:20]


class Phraser:
    """The phrase cache and the one worker that fills it."""

    def __init__(self, store: Path | None = None,
                 runner: Callable[[str], str] | None = None,
                 events: Path | None = None) -> None:
        self.store = store
        self.events = events
        self.runner = runner or _default_runner
        self.cache: dict[str, tuple[str, int]] = {}
        self.version = 0
        # key -> (tool name, line, epoch second it was queued)
        self.pending: OrderedDict[str, tuple[str, str, float]] = OrderedDict()
        self.cool_until = 0.0
        self.lock = threading.Lock()
        self.wake = threading.Condition(self.lock)
        self.worker: threading.Thread | None = None
        self._load()

    def _load(self) -> None:
        if not self.store or not self.store.exists():
            return
        try:
            lines = self.store.read_text(encoding="utf-8").splitlines()
        except OSError:
            return
        for raw in lines:
            try:
                row = json.loads(raw)
            except ValueError:
                continue
            if isinstance(row, dict) and isinstance(row.get("k"), str) and \
                    isinstance(row.get("p"), str):
                self.version += 1
                self.cache[row["k"]] = (row["p"], self.version)

    def _save(self, rows: list[tuple[str, str]]) -> None:
        if not self.store:
            return
        try:
            self.store.parent.mkdir(parents=True, exist_ok=True)
            with self.store.open("a", encoding="utf-8") as f:
                now = round(time.time(), 3)
                for k, p in rows:
                    f.write(json.dumps({"k": k, "p": p, "ts": now},
                                       ensure_ascii=False) + "\n")
        except OSError:
            pass

    def _log(self, event: str, **fields) -> None:
        """One stamped line in the event file; a write that fails costs only the line."""
        if not self.events:
            return
        try:
            self.events.parent.mkdir(parents=True, exist_ok=True)
            with self.events.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": round(time.time(), 3), "event": event, **fields},
                                   ensure_ascii=False) + "\n")
        except OSError:
            pass

    def lookup(self, line: str) -> tuple[str | None, int]:
        with self.lock:
            hit = self.cache.get(key_of(line))
        return hit if hit else (None, 0)

    def want(self, name: str, line: str) -> None:
        """Queue a call for phrasing, unless it is phrased, queued, or the model is out."""
        if os.environ.get(ENV, "").strip().lower() == "off":
            return
        k = key_of(line)
        with self.lock:
            if k in self.cache or k in self.pending or time.monotonic() < self.cool_until:
                return
            self.pending[k] = (name, line, time.time())
            if self.worker is None or not self.worker.is_alive():
                self.worker = threading.Thread(target=self._work, name="phraser",
                                               daemon=True)
                self.worker.start()
            self.wake.notify()

    def _work(self) -> None:
        while True:
            with self.lock:
                while not self.pending:
                    if not self.wake.wait(timeout=60):
                        self.worker = None
                        return
                # Newest first: on a cold open the reader is at the bottom of the
                # feed, and a long session's batches take minutes to work back.
                batch = [(k, *v) for k, v in list(self.pending.items())[-BATCH:]]
            keys = [k for k, _, _, _ in batch]
            started, t0 = time.time(), time.monotonic()
            published: dict[int, float] = {}

            def early(found: dict[int, str | None]) -> None:
                self._publish(keys, found)
                now = time.time()
                published.update({i: now for i, p in found.items() if p})

            trace: dict = {}
            try:
                got = self.phrase_batch([(n, line) for _, n, line, _ in batch],
                                        passed=early, trace=trace)
            except Exception as exc:  # noqa: BLE001 - logged; the rows stay unphrased
                self._log("error", stage="batch", size=len(batch),
                          s=round(time.monotonic() - t0, 2), error=_error(exc))
                got = None
            with self.lock:
                for k in keys:
                    self.pending.pop(k, None)
                if got is None:
                    self.cool_until = time.monotonic() + COOLDOWN_S
                    continue
            self._publish(keys, dict(enumerate(got)))
            now = time.time()
            reasons = trace.get("reasons", {})
            for i, (k, name, _, queued) in enumerate(batch):
                retried = i in reasons
                self._log("call", k=k, tool=name, batch=len(batch),
                          queued=round(queued, 3), started=round(started, 3),
                          s=trace.get("s"), retried=retried,
                          **({"reason": reasons[i], "retry_s": trace.get("retry_s")}
                             if retried else {}),
                          passed=bool(got[i]) and problem(got[i] or "", label(name)) is None,
                          published=round(published.get(i, now), 3) if got[i] else None)

    def _publish(self, keys: list[str], found: dict[int, str | None]) -> None:
        """Cache the phrases found for these keys, by position, unless already cached."""
        with self.lock:
            rows = [(keys[i], p) for i, p in found.items() if p and keys[i] not in self.cache]
        # Written before it is published, so a phrase a poll has seen is on disk.
        self._save(rows)
        with self.lock:
            for k, phrase in rows:
                if k not in self.cache:
                    self.version += 1
                    self.cache[k] = (phrase, self.version)

    def phrase_batch(self, calls: list[tuple[str, str]],
                     passed: Callable[[dict[int, str | None]], None] | None = None,
                     trace: dict | None = None,
                     ) -> list[str | None]:
        """A phrase for each (tool name, line), or None where the model gave none.

        `passed`, if given, gets the first answers that hold, by position, before the
        others are asked for again: a retry round takes as long as the first, and the
        phrases that passed need not wait for it. Raises when the model cannot be
        reached; a reply that is not the asked-for JSON is a reply with no phrases in it.

        `trace`, if given, is filled with the request times (`s`, and `retry_s` when
        there was a retry) and the reason each retried call's first answer failed, by
        position (`reasons`).
        """
        trace = {} if trace is None else trace
        body = "\n".join(f"{i}. {line[:LINE_CHARS]}" for i, (_, line) in enumerate(calls, 1))
        t0 = time.monotonic()
        got = _parse(self.runner(PROMPT.format(max=MAX_CHARS) + "\n" + body))
        trace["s"] = round(time.monotonic() - t0, 2)
        out: list[str | None] = [got.get(str(i)) for i in range(1, len(calls) + 1)]
        again = [(i, out[i], problem(out[i] or "", label(calls[i][0])))
                 for i in range(len(calls))]
        again = [(i, p, why) for i, p, why in again if why]
        trace["reasons"] = {i: why for i, _, why in again}
        if passed:
            failed = {i for i, _, _ in again}
            passed({i: p for i, p in enumerate(out) if i not in failed})
        if not again:
            return out
        retry = "\n".join(
            f"{n}. {calls[i][1][:LINE_CHARS]}\n   phrase: {p or '(none)'}\n   reason: {why}"
            for n, (i, p, why) in enumerate(again, 1))
        t0 = time.monotonic()
        try:
            got2 = _parse(self.runner(PROMPT.format(max=MAX_CHARS) + "\n" + RETRY + "\n" + retry))
        except Exception as exc:  # noqa: BLE001 - logged; the first answers stand
            self._log("error", stage="retry", size=len(again),
                      s=round(time.monotonic() - t0, 2), error=_error(exc))
            got2 = {}
        trace["retry_s"] = round(time.monotonic() - t0, 2)
        for n, (i, p, _) in enumerate(again, 1):
            # The second answer is shown whether or not it holds; the first stands only
            # when there is no second.
            out[i] = got2.get(str(n)) or p
        return out
