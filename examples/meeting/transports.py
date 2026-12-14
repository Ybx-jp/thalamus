"""Two transports for thalamus.meeting: Scripted (tests) and HeadlessClaude (`claude -p`)."""

import json
import os
import shlex
import subprocess
import threading
import uuid

from thalamus.meeting import Reply, Turn


def field(obj, name):
    """A field of a message or record, whether it arrives as an object or a dict."""
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


DEFAULTS = {
    "each": {"decline": "nothing to add"},
    "chair": {"decline": "nothing to add"},
    "exchange": {},
    "control": {"another": False, "reason": "enough"},
    "summary": {"text": "Nothing notable."},
}


class Scripted:
    """Answer from a table keyed (member, phase, step, round), (member, phase, step) or
    (member, phase). A value is a JSON object, a Reply, or a function of the Turn."""

    def __init__(self, table):
        self.table, self.calls, self._lock = table, [], threading.Lock()

    def __call__(self, turn: Turn) -> Reply:
        with self._lock:
            self.calls.append((turn.member, turn.phase, turn.step, turn.round))
        m, p = turn.member, turn.phase
        for key in ((m, p, turn.step, turn.round), (m, p, turn.step), (m, p)):
            if key in self.table:
                got = self.table[key]
                break
        else:
            got = DEFAULTS[turn.step]
        if callable(got):
            got = got(turn)
        if isinstance(got, Reply):
            return got
        return Reply("answered", parsed=got, ref=f"scripted:{m}")


def find_json(text: str):
    """The last top-level JSON object in a model's text, or None."""
    dec, found, i = json.JSONDecoder(), None, text.find("{")
    while i != -1:
        try:
            obj, end = dec.raw_decode(text, i)
            found, i = (obj if isinstance(obj, dict) else found), text.find("{", end)
        except ValueError:
            i = text.find("{", i + 1)
    return found


def run_brief(member: str, room: str, task: str, about) -> dict:
    """`thalamus brief`, parsed as {"text", "served"}. Output format is assumed to be JSON."""
    cmd = ["thalamus", "brief", "--scope", member, "--task", task,
           "--about", *about, "--room", room]
    done = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


class HeadlessClaude:
    """One `claude -p` session per participant per meeting.

    The first turn starts the session (`--session-id`), later turns resume it. `brief`, when
    given, is called as brief(member, room, task, about) and returns {"text", "served"}.
    `close()` returns the `thalamus extract` command line for each session; it runs none.
    """

    def __init__(self, claude="claude", timeout=600, brief=None, about=(), task=""):
        self.claude, self.timeout = claude, timeout
        self.brief, self.about, self.task = brief, tuple(about), task
        self.sessions, self.served, self.meetings = {}, {}, {}
        self._lock = threading.Lock()

    def _opening(self, turn: Turn) -> str:
        task = self.task or f"Take part in the {turn.meeting} meeting."
        text = (f"This is the {turn.meeting} meeting in room {turn.room}. "
                "Answer only with the JSON object asked for.\n\n")
        if self.brief:
            got = self.brief(turn.member, turn.room, task, self.about)
            self.served[turn.member] = got.get("served", [])
            text += got.get("text", "") + "\n\n"
        return text

    def __call__(self, turn: Turn) -> Reply:
        with self._lock:
            if turn.first or turn.member not in self.sessions:
                sid = self.sessions[turn.member] = str(uuid.uuid4())
                self.meetings[turn.member] = (turn.room, turn.meeting)
                flags, prompt = ["--session-id", sid], self._opening(turn) + turn.text
            else:
                sid = self.sessions[turn.member]
                flags, prompt = ["--resume", sid], turn.text
        env = {**os.environ, "THALAMUS_SCOPE": turn.member,
               "THALAMUS_ROOM": turn.room, "THALAMUS_OCCASION": turn.meeting}
        cmd = [self.claude, "-p", "--output-format", "json", *flags, "--", prompt]
        try:
            done = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=self.timeout, env=env)
        except subprocess.TimeoutExpired:
            return Reply("timeout", reason=f"no answer in {self.timeout}s", ref=sid)
        if done.returncode:
            reason = f"exit {done.returncode}: {done.stderr.strip()[:200]}"
            return Reply("failed", reason=reason, ref=sid)
        try:
            text = json.loads(done.stdout).get("result", "")
        except ValueError:
            text = done.stdout
        parsed = find_json(text)
        if parsed is None:
            return Reply("failed", reason="no JSON object in the answer", ref=sid)
        return Reply("answered", parsed=parsed, ref=sid)

    def close(self) -> list[str]:
        """The `thalamus extract` command line for each session, in the order they started."""
        out = []
        for member, sid in self.sessions.items():
            room, meeting = self.meetings[member]
            out.append(shlex.join(["thalamus", "extract", "--session", sid, "--scope", member,
                                   "--room", room, "--occasion", meeting, "--write"]))
        return out
