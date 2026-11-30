"""The read view stays true to the transcript across what happens between two polls.

The page keeps everything it has drawn and asks `/api/read` only for what changed since
the last `seq` it saw (`pollRead` in `static/app.js`; `Feed.since` in `transcript.py`).
Two things can change without any item the page asks about changing, and both shipped
broken on 2026-11-30, seen on the operator's phone:

**1. A console restart under an open page.** A deploy restarts the console; the phone
keeps the page, and its next poll reaches a new process with the same session id. The
page drops what it holds only when the session id changes, so it keeps every node and
its `seq` high-water mark. The new process re-reads the transcript from scratch. When
the restart brings a parser that draws some records differently, which is what a deploy
is for, the new process numbers the items differently: the 2026-11-30 deploy (fc4ad41,
which started drawing task notices and slash commands) moved "Now a live trial with the
full wiring." from item 398 to 406 on the operator's main session. The page took the
renumbered tail as new items and drew it a second time under the first copy, and an
item the old process had drawn wrong kept the old drawing, because its new `seq` sat
below the page's mark: a `/clear` from the night before still read
`<command-name>/clear</command-name>…` while `/api/read?since=0` said `/clear`.

The case plants a transcript under a window, serves it from a console whose parser is a
copy of the tree under test with two drawings taken back to the pre-fc4ad41 ones (a
slash command drawn as its raw tags, a task notice drawn as nothing), opens the read
view, then restarts the console on the tree under test and lets the same page poll it.
**Asserted:** every prose line appears exactly once, no raw `<command-name>` tag
remains, and the task notice the new process draws reaches the page.

*Controls.* Before the restart the page shows each prose line once and the raw tag,
which proves the old parser served it. After the restart `/api/read?since=0` from the
new process carries each prose line once, `/clear` as a command and the notice, so a red
is the page's continuity across the restart, not the parser.

**2. A run that stops being the newest keeps saying "working".** A run's work line is
composed on the server, and its `live` is true only for the trailing run (`server.py`,
the `/api/read` handler). The reply carries the line of every run whose items changed,
plus the trailing one. A run stops being the trailing one when *later* items arrive,
which changes none of its own, so its line is not sent again, and the page keeps the
last copy it got: still live, its clock still running. Each turn with more than one
run left a column of "working" bars that never stopped.

The case plants a transcript whose only run holds a call still open and publishes the
session's status as `busy` (a Claude Code session descriptor naming the pane's process),
opens the read view and waits for one "working" line. It appends the call's result and
lets the page poll it, so the run's last line is sent live (newest run, session busy).
It then appends a line of prose and a second run with a call open, and counts the work
lines that say "working". **Asserted:** exactly one, and none once the second call's
result and closing prose are written and the status is `idle`.

*Controls.* The single "working" line before the append is the denominator; a page that
never drew one judges nothing. After the append, `/api/read?since=0` reports the first
run not live, so a red is what the page kept, not what the server says.

*Shown capable of going red:* both are red on the tree they were written against
(origin/master 2510657), and pass on the fix (a1a575d, #477).
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_browser import add_windows, browser, collapsed, finding
from ._console_rig import CONSOLE_SRC, console_rig

WINDOW = "qe-read"
# More than two of the client's read polls (`pollDelay`), so a page that will settle
# has settled.
SETTLE_MS = 5000

PROSE = ("QE-PROSE-ALPHA", "QE-PROSE-BRAVO", "QE-PROSE-CHARLIE")
NOTICE_TEXT = "qe sleeper"
CLEAR = ("<command-name>/clear</command-name>\n            <command-message>clear"
         "</command-message>\n            <command-args></command-args>")
NOTICE = ("<task-notification>\n<task-id>bqe01</task-id>\n<status>completed</status>\n"
          f'<summary>Background command "{NOTICE_TEXT}" completed (exit code 0)</summary>\n'
          "</task-notification>")


class _Transcript:
    """A Claude Code transcript planted under one rig window, appended to record by record."""

    def __init__(self, rig, window: str) -> None:
        self.sid = str(uuid.uuid4())
        self.cwd = str(rig.root)
        pane, _, pid = rig.tmux("list-panes", "-t", f"{rig.session}:{window}", "-F",
                                "#{pane_id} #{pane_pid}").stdout.strip().partition(" ")
        if not pane or not pid.isdigit():
            raise RuntimeError(f"no pane for window {window}")
        self._descriptor = rig.home / ".claude" / "sessions" / f"{pid}.json"
        self._pid = int(pid)
        pins = rig.home / ".thalamus" / "pins" / "pins.jsonl"
        pins.parent.mkdir(parents=True, exist_ok=True)
        with pins.open("a") as fh:
            fh.write(json.dumps({"session_id": self.sid, "tmux_pane": pane,
                                 "cwd": self.cwd, "scope": window}) + "\n")
        self.path = rig.home / ".claude" / "projects" / "-qe-rig" / f"{self.sid}.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("")
        self._t = datetime.now(UTC) - timedelta(minutes=5)
        self._parent: str | None = None

    def status(self, word: str) -> None:
        """Publish the session's own status the way Claude Code does: a descriptor
        under `~/.claude/sessions/` naming the live process (here the pane's), which
        is what the console reads to say a session is working (`attach_blocked`)."""
        self._descriptor.parent.mkdir(parents=True, exist_ok=True)
        now = int(datetime.now(UTC).timestamp() * 1000)
        self._descriptor.write_text(json.dumps({
            "pid": self._pid, "sessionId": self.sid, "cwd": self.cwd, "status": word,
            "updatedAt": now, "statusUpdatedAt": now}))

    def _write(self, record: dict) -> None:
        self._t += timedelta(seconds=1)
        uid = str(uuid.uuid4())
        record = {"parentUuid": self._parent, "isSidechain": False, "uuid": uid,
                  "sessionId": self.sid, "cwd": self.cwd,
                  "timestamp": self._t.isoformat().replace("+00:00", "Z"), **record}
        self._parent = uid
        with self.path.open("a") as fh:
            fh.write(json.dumps(record) + "\n")

    def user(self, text: str) -> None:
        self._write({"type": "user", "message": {"role": "user", "content": text}})

    def prose(self, text: str) -> None:
        self._write({"type": "assistant", "message": {
            "role": "assistant", "content": [{"type": "text", "text": text}]}})

    def call(self, call_id: str, description: str) -> None:
        self._write({"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": call_id, "name": "Bash",
             "input": {"command": "true", "description": description}}]}})

    def result(self, call_id: str) -> None:
        self._write({"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": call_id, "content": "ok"}]}})


def _window_index(rig, name: str) -> int:
    return next(i for i, n in rig.window_names() if n == name)


def _open_read(page, base: str, name: str) -> None:
    page.goto(base + "/", wait_until="load")
    page.locator(".srow", has_text=name).first.click()
    page.wait_for_selector("#composer", state="visible", timeout=8000)
    if not page.locator("#read").is_visible():
        page.click("#view-toggle")
    page.wait_for_selector("#read", state="visible", timeout=5000)


def _read_text(page) -> str:
    return page.evaluate("() => document.getElementById('read').innerText")


def _wait_text(page, needle: str, timeout_ms: int = 10000) -> bool:
    try:
        page.wait_for_function(
            "(n) => document.getElementById('read').innerText.includes(n)",
            arg=needle, timeout=timeout_ms)
        return True
    except Exception:  # noqa: BLE001 — a timeout is the collapsed denominator
        return False


def _old_parser() -> Path:
    """A copy of the tree under test whose `voices` draws a slash command and a task
    notice the way the parser before fc4ad41 did: the command as its raw tags (the
    record falls through to an operator turn), the notice as nothing."""
    dest = Path(tempfile.mkdtemp(prefix="qe-old-parser-"))
    shutil.copytree(CONSOLE_SRC / "thalamus_console", dest / "thalamus_console",
                    ignore=shutil.ignore_patterns("__pycache__"))
    voices = dest / "thalamus_console" / "voices.py"
    src = voices.read_text()
    out, n = re.subn(r"(def command\(text: str\) -> str \| None:\n)", r"\1    return None\n",
                     src)
    out, m = re.subn(r"(def notices\(text: str\) -> list\[dict\]:\n)", r"\1    return []\n",
                     out)
    if n != 1 or m != 1:
        raise RuntimeError(f"voices.py no longer has the functions this case reverts "
                           f"(command: {n}, notices: {m}); rewrite the old-parser mutation")
    voices.write_text(out)
    return dest


def _restart_case() -> Finding | None:
    old = _old_parser()
    try:
        with console_rig(env={"PYTHONPATH": str(old)}) as rig:
            add_windows(rig, (WINDOW,))
            tr = _Transcript(rig, WINDOW)
            tr.user(CLEAR)
            tr.user("QE-ASK-ONE")
            tr.prose(PROSE[0])
            tr.user(NOTICE)
            tr.prose(PROSE[1])
            tr.call("toolu_qe_1", "qe listing")
            tr.result("toolu_qe_1")
            tr.prose(PROSE[2])
            idx = _window_index(rig, WINDOW)

            with browser(rig.base) as (page, _watch):
                _open_read(page, rig.base, WINDOW)
                if not _wait_text(page, PROSE[2]):
                    return collapsed("the read view never drew the planted transcript, so "
                                     "nothing can be said about a restart under it",
                                     f"#read={_read_text(page)[:300]!r}")
                before = _read_text(page)
                if "<command-name>" not in before or any(before.count(p) != 1 for p in PROSE):
                    return collapsed(
                        "before the restart the page did not show the old parser's drawing "
                        "(each prose line once, the slash command as raw tags), so the "
                        "console was not serving the reverted tree",
                        f"#read={before[:400]!r}")

                rig.restart(console_src=CONSOLE_SRC)
                fresh = rig.get(f"/api/read?index={idx}&since=0").json()
                texts = [it.get("text") or "" for it in fresh.get("items", [])]
                cmd = [it for it in fresh.get("items", []) if it.get("cmd")]
                if (any(texts.count(p) != 1 for p in PROSE) or not cmd
                        or not any(NOTICE_TEXT in t for t in texts)):
                    return collapsed(
                        "after the restart the new process's own cold read is not the "
                        "current drawing (each prose line once, `/clear` as a command, the "
                        "notice), so the page cannot be judged against it",
                        f"items={[(it.get('kind'), (it.get('text') or '')[:40]) for it in fresh.get('items', [])]}")

                page.wait_for_timeout(SETTLE_MS)
                after = _read_text(page)
                counts = {p: after.count(p) for p in PROSE}
                bad = []
                if any(c != 1 for c in counts.values()):
                    bad.append(f"prose counts {counts}")
                if "<command-name>" in after:
                    bad.append("the slash command still drawn as raw `<command-name>` tags")
                if NOTICE_TEXT not in after:
                    bad.append("the task notice the new process draws never reached the page")
                if bad:
                    return finding(
                        FailureClass.INVARIANT_FALSIFIED,
                        "after a console restart under an open read view, the page keeps "
                        "what the old process drew and merges the new process's items into "
                        "it by id and seq, which the restart renumbered",
                        "; ".join(bad) + f" — new process ids for the prose: "
                        f"{[it['id'] for it in fresh['items'] if (it.get('text') or '') in PROSE]}")
    finally:
        shutil.rmtree(old, ignore_errors=True)
    return None


_WORKING = """() => [...document.querySelectorAll('#read .wl')]
  .filter((w) => w.getClientRects().length > 0 && w.querySelector('.wl-working'))
  .map((w) => w.querySelector('.wl-head').innerText.replace(/\\s+/g, ' ').trim())"""


def _working_case() -> Finding | None:
    with console_rig() as rig:
        add_windows(rig, (WINDOW,))
        tr = _Transcript(rig, WINDOW)
        tr.status("busy")
        tr.user("QE-ASK-TWO")
        tr.call("toolu_qe_a", "qe first step")
        idx = _window_index(rig, WINDOW)

        with browser(rig.base) as (page, _watch):
            _open_read(page, rig.base, WINDOW)
            try:
                page.wait_for_function(f"() => ({_WORKING})().length === 1", timeout=10000)
            except Exception:  # noqa: BLE001 — the denominator
                return collapsed(
                    "a run whose call is still open never drew one \"working\" line, so a "
                    "count of them after it ends says nothing",
                    f"working={page.evaluate(_WORKING)}; #read={_read_text(page)[:300]!r}")

            # The result lands and the page polls it while the run is still the newest
            # and the session busy, so the line it receives for that run says live.
            tr.result("toolu_qe_a")
            page.wait_for_timeout(SETTLE_MS)
            tr.prose("QE-PROSE-DELTA")
            tr.call("toolu_qe_b", "qe second step")
            if not _wait_text(page, "QE-PROSE-DELTA"):
                return collapsed("the appended prose never reached the page",
                                 f"#read={_read_text(page)[:300]!r}")
            page.wait_for_timeout(SETTLE_MS)
            mid = page.evaluate(_WORKING)

            runs = rig.get(f"/api/read?index={idx}&since=0").json().get("runs", [])
            if [r.get("live") for r in runs] != [False, True]:
                return collapsed(
                    "the server's own cold read does not say the first run ended and the "
                    "second is live, so the page cannot be judged against it",
                    f"runs={[(r.get('id'), r.get('live')) for r in runs]}")

            tr.result("toolu_qe_b")
            tr.prose("QE-PROSE-ECHO")
            tr.status("idle")
            if not _wait_text(page, "QE-PROSE-ECHO"):
                return collapsed("the closing prose never reached the page",
                                 f"#read={_read_text(page)[:300]!r}")
            page.wait_for_timeout(SETTLE_MS)
            end = page.evaluate(_WORKING)

            if len(mid) != 1 or end:
                return finding(
                    FailureClass.INVARIANT_FALSIFIED,
                    "a run's work line keeps saying \"working\" after later items end it, "
                    "because its line is sent only while its own items change or it is the "
                    "trailing run",
                    f"with the second run open: {len(mid)} working lines {mid}; after it "
                    f"closed: {len(end)} {end}")
    return None


RESTART = Case(
    name="browser-console-read-view-survives-a-console-restart",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="an open read view polled across a console restart that changes the parser "
            "shows each transcript line once, in the new process's drawing",
    run=_restart_case,
    issue=473,
    fixed=True,
)

WORKING = Case(
    name="browser-console-only-the-newest-run-says-working",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="when later items end a run, its work line stops saying \"working\": at most "
            "one line says it, and none once the session's calls are all closed",
    run=_working_case,
    issue=474,
    fixed=True,
)

CASES = (RESTART, WORKING)
