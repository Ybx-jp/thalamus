"""Two transports for thalamus.meeting: Scripted (tests) and HeadlessClaude (`claude -p`)."""
import json
import os
import subprocess
import uuid

from thalamus.meeting import Reply, Turn


class Scripted:
    """Answer from a fixed table keyed by (member, phase name, round) or (member, phase name)."""

    def __init__(self, table):
        self.table, self.calls = table, []

    def __call__(self, turn: Turn) -> Reply:
        self.calls.append((turn.member, turn.phase, turn.step, turn.round))
        got = self.table.get((turn.member, turn.phase, turn.round), self.table.get((turn.member, turn.phase)))
        if callable(got):
            got = got(turn)
        if got is None:
            return Reply(state="declined", parsed={}, ref="scripted")
        return Reply(state="answered", parsed=got, ref="scripted")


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


class HeadlessClaude:
    """One `claude -p` session per participant: the first turn starts it, later turns resume it."""

    def __init__(self, meeting_id: str, claude: str = "claude", timeout: int = 600, extra_env=None):
        self.meeting_id, self.claude, self.timeout = meeting_id, claude, timeout
        self.extra_env, self.sessions = extra_env or {}, {}

    def __call__(self, turn: Turn) -> Reply:
        if turn.first or turn.member not in self.sessions:
            sid = self.sessions[turn.member] = str(uuid.uuid4())
            flags = ["--session-id", sid]
            # a resumed session remembers; only the first turn gets the opening line
            prompt = f"This is a release review. Answer only with the JSON object asked for.\n\n{turn.text}"
        else:
            sid = self.sessions[turn.member]
            flags = ["--resume", sid]
            prompt = turn.text
        # My own names: nothing in the module's docs says what a participant session needs.
        env = {**os.environ, "MEETING_ID": self.meeting_id, "MEETING_MEMBER": turn.member, **self.extra_env}
        cmd = [self.claude, "-p", prompt, "--output-format", "json", *flags]
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout, env=env)
        except subprocess.TimeoutExpired:
            return Reply(state="timeout", ref=sid, reason=f"no answer in {self.timeout}s")
        if done.returncode:
            return Reply(state="failed", ref=sid, reason=f"exit {done.returncode}: {done.stderr.strip()[:200]}")
        try:
            text = json.loads(done.stdout).get("result", "")
        except ValueError:
            text = done.stdout
        parsed = find_json(text)
        if parsed is None:
            return Reply(state="failed", ref=sid, text=text, reason="no JSON object in the answer")
        return Reply(state="answered", parsed=parsed, text=text, ref=sid)
