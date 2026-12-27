"""A message `/api/send` acknowledges leaves Claude Code's input box, whatever its length.

The regression guard for issue #589. `/api/send` types the text with one `tmux send-keys -l`
and sends `Enter` with a second call. For a Claude Code window it waits
`CLAUDE_COMPOSER_SETTLE_S` between the two, then reads the input box back and presses `Enter`
once more if the text is still there (`submit_prompt`).

**Measured on Claude Code 2.1.358, tmux 3.4, 2026-12-24**, on a private tmux socket with a
throwaway HOME and no model. Submissions were read from a `UserPromptSubmit` hook, and in the
streaming arms from what the input box still held. The texts were plain words with no path in
them, so this is not #453, where path completion takes the `Enter`.

- When the text and the `Enter` reach Claude Code in one read, what happens depends on the
  length. 62 characters and the carriage return submit; 63 do not. The longer read is taken
  as a paste: the `Enter` becomes a newline in the input box and nothing is submitted. At
  200, 600 and 1500 characters this was 3 of 3 each, both with the two keys in one tmux call
  and with the process stopped while two separate calls ran.
- With the text read before the `Enter` was sent, the same lengths submitted 3 of 3.
- An idle pane read the two apart: 0 of 6 unsubmitted at each of six lengths from 8 to 4000
  characters, with and without a 0.1 s settle. So did one streaming a long answer.
- A pane streaming a long answer with other processes contending for its CPU kept 4 of 10
  texts of 200 characters with no settle, and 0 of 10 with 0.08 s or 0.3 s. Texts of 40
  characters all submitted.
- A settle has to outlast the reader's delay. With the process stopped for 0.15 s out of
  every 0.18 s, 4 of 8 were kept with a 0.08 s settle and 0 of 8 with 0.3 s.
- A second `Enter`, sent once the first had become a newline, submitted 4 of 4.

**What the stand-in proves, and what it cannot.** The pane runs a stand-in `claude` that
applies the measured rule: a read of 64 bytes or more that is not a bracketed paste is a
paste, and a carriage return inside it is a newline. It is late on every read, by `_LATE_S`,
so the two calls coalesce here each time and not only when a session is busy. A red run
shows that the route leaves no gap a reader that late can see, and that it does not notice
the text still in the box. It cannot show how often a real session is that late, that a
given settle is long enough for one, or that a later Claude Code keeps the rule; those need
the live probe above. It draws the input box as Claude Code does (`❯`, text, a rule below),
so a route that reads the box back and presses `Enter` again passes, as does a settle.

**Controls.** (a) A text under the paste length, posted the same way, is submitted, so the
route, the pane and the submission log all work. (b) The long text posted with `submit`
false, and `Enter` from `/api/key` once the box shows it, is submitted whole: the length
is not what stops it.

**Driven red, 2026-12-25**, with `QE_CONSOLE_SRC` on a copy of the console source. The tree
before the fix kept 5 of 5 sends under a `{"ok": true}` reply. So did the fixed
tree with both halves of `submit_prompt` out: `CLAUDE_COMPOSER_SETTLE_S = 0.0`, and a return
straight after the first `Enter`. With only one half out it stays green, since either is enough
for a reader this late: the case guards the outcome, not each half.
"""

from __future__ import annotations

import json
import sys

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_rig import Rig, console_rig

_SITE = "packages/thalamus-console/src/thalamus_console/server.py"
_SELF = "tests/qe/cases/console_send_enter_read_as_paste.py"

# Longer than the gap two `tmux` calls leave, shorter than the settle a codex window gets.
_LATE_S = 0.04
_SENDS = 5
_LENGTH = 200

_STAND_IN = """#!{python}
import json, os, re, select, sys, termios, time, tty
tty.setraw(0)
box = ""
def draw():
    rule = "\\u2500" * 40
    shown = box.replace("\\n", "\\r\\n  ")
    os.write(1, ("\\x1b[2J\\x1b[H" + rule + "\\r\\n\\u276f\\u00a0" + shown + "\\r\\n" + rule).encode())
def submit():
    global box
    if box.strip():
        with open({log!r}, "a") as fh:
            fh.write(json.dumps(box.strip()) + "\\n")
    box = ""
os.write(1, b"\\x1b[?1049h\\x1b[?2004h")
draw()
while True:
    select.select([0], [], [])
    time.sleep({late})
    data = os.read(0, 65536)
    if not data:
        break
    # Bracketed pastes are pastes; what lies outside them is typed, or a paste if it is long.
    for n, part in enumerate(re.split(rb"\\x1b\\[20[01]~", data)):
        text = part.decode("utf-8", "replace")
        if n % 2 or len(part) >= 64:
            box += text.replace("\\r", "\\n")
            continue
        for ch in text:
            if ch == "\\r":
                submit()
            elif ch in "\\x7f\\b":
                box = box[:-1]
            elif ch == "\\x15":
                box = ""
            elif ch >= " " or ch == "\\n":
                box += ch
    draw()
"""


def _text(tag: str, n: int) -> str:
    words = "please look over the failing check and tell me what changed since last week "
    return (tag + " " + words * (n // len(words) + 1))[:n - 1] + "."


def _submitted(rig: Rig) -> list[str]:
    try:
        return [json.loads(line) for line in (rig.root / "submits").read_text().splitlines()]
    except FileNotFoundError:
        return []


def _post(rig: Rig, index: int, text: str, submit: bool = True) -> str:
    r = rig.post("/api/send", {"index": index, "text": text, "submit": submit})
    return f"{r.status} {r.body.decode('utf-8', 'replace').strip()}"


def _clear(rig: Rig, index: int) -> None:
    rig.tmux("send-keys", "-t", f"{rig.session}:{index}", "C-u")
    rig.wait_for(lambda: "❯" in rig.capture(index) and "please" not in rig.capture(index),
                 timeout=3)


def _collapsed(summary: str, witness: str) -> Finding:
    return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL, summary=summary,
                   witness=witness, site=_SELF)


def _install(root, _projects) -> None:
    stub = root / "bin" / "claude"
    stub.write_text(_STAND_IN.format(python=sys.executable, log=str(root / "submits"),
                                     late=_LATE_S))


def run() -> Finding | None:
    with console_rig(before_start=_install) as rig:
        rig.tmux("new-window", "-d", "-t", f"{rig.session}:7", "-n", "qe-claude",
                 "-c", str(rig.root), "claude")
        rig.wait_for(lambda: "❯" in rig.capture(7))
        rows = [w for w in rig.get("/api/panes").json()["windows"] if w["index"] == 7]
        if not rows or rows[0]["harness"] != "claude" or "❯" not in rig.capture(7):
            return _collapsed("control: the stand-in is not up as a Claude Code window",
                              f"rows={rows!r} pane={rig.capture(7)[-200:]!r}")

        short = _text("short", 40)
        reply = _post(rig, 7, short)
        rig.wait_for(lambda: _submitted(rig), timeout=3)
        if _submitted(rig) != [short]:
            return _collapsed("control: a text under the paste length was not submitted",
                              f"reply {reply}; submitted {_submitted(rig)!r}")
        long = _text("apart", _LENGTH)
        _post(rig, 7, long, submit=False)
        rig.wait_for(lambda: "apart" in rig.capture(7), timeout=3)
        rig.post("/api/key", {"index": 7, "key": "enter"})
        rig.wait_for(lambda: len(_submitted(rig)) > 1, timeout=3)
        if _submitted(rig) != [short, long]:
            return _collapsed("control: the long text was not submitted by a later Enter",
                              f"submitted {_submitted(rig)!r}")

        missed, reply = 0, ""
        for i in range(_SENDS):
            text = _text(f"send{i}", _LENGTH)
            got = _post(rig, 7, text)
            rig.wait_for(lambda t=text: t in _submitted(rig), timeout=1.5)
            if text not in _submitted(rig):
                if f"send{i}" not in rig.capture(7):
                    return _collapsed("a text was neither submitted nor left in the box",
                                      f"reply {got}; pane={rig.capture(7)[-300:]!r}")
                missed, reply = missed + 1, got
                # Only here: with the box already empty nothing shows the key was read, and
                # it would be read together with the next text.
                _clear(rig, 7)
        # One miss either way is a box too loaded to keep the two calls near or apart.
        if missed * 2 < _SENDS:
            return None
        return Finding(
            failure_class=FailureClass.INVARIANT_FALSIFIED,
            summary="/api/send acknowledged a message a Claude Code pane kept unsubmitted",
            witness=f"{_LENGTH} characters without a path: reply {reply}, text left in the "
                    f"input box ({missed} of {_SENDS} sends)",
            site=_SITE,
        )


CASE = Case(
    name="console-send-enter-read-with-text-is-submitted",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_TMUX,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="a long message sent to a Claude Code pane that reads late is submitted",
    run=run,
    issue=589,
    fixed=True,
)
