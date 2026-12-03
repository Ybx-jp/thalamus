"""Two picture attachments sent at once each reach their own window, and only it.

Issue #481, fixed; this case is its regression guard. `/api/send` with an attached
picture goes through `_attach` (`console/server.py`), which puts the path in a named tmux
buffer and pastes it with `paste-buffer -p -d`. The console serves every POST on its own
thread (`ThreadingHTTPServer`), so the buffer name has to be fresh per paste
(`thalamus-attach-<uuid4 hex>`). A name shared by the whole process
(`thalamus-attach-<pid>`, as it shipped) lets two sends in flight at once write the same
buffer: the first paste takes whichever path was set last and deletes it, so one window
gets the other's picture or its own, and the other gets nothing.

The property: concurrent `_attach` calls to two windows leave each window holding its own
picture's path and not the other's.

**The oracle is real tmux.** A private server (`tmux -L qe-attach-...`, killed in a
`finally`; a fresh one for each half) runs `cat` in two windows. `console.tmux` is wrapped, not replaced: every call
runs for real, and a barrier after `set-buffer` holds each thread until both have set
theirs, which is the interleaving two request threads can take on their own.

**Control.** The same two attachments sent one after the other must each land in their
own window, or the paste path itself is not observable here.

**Shown capable of going red.** Put `_attach`'s buffer name back to
`f"thalamus-attach-{os.getpid()}"` and run the case: the concurrent half fails with
INVARIANT_FALSIFIED while the sequential control still passes.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "packages/thalamus-console/src/thalamus_console/server.py"
_SELF = "tests/qe/cases/console_attach_shared_buffer.py"
_NAMES = ("alpha-shot", "bravo-shot")


def _screens(base: list[str]) -> dict[int, list[str]]:
    time.sleep(0.4)
    out = {}
    for i in (0, 1):
        text = subprocess.run(base + ["capture-pane", "-p", "-t", f"qe:{i}"],
                              capture_output=True, text=True, timeout=10).stdout
        out[i] = [n for n in _NAMES if n in text]
    return out


def _fresh(base: list[str]) -> bool:
    a = subprocess.run(base + ["new-session", "-d", "-s", "qe", "-x", "200", "-y", "20", "cat"],
                       capture_output=True, timeout=10)
    b = subprocess.run(base + ["new-window", "-t", "qe:1", "cat"], capture_output=True, timeout=10)
    return a.returncode == 0 and b.returncode == 0


def run() -> Finding | None:
    import os

    from thalamus_console import server as console  # noqa: PLC0415

    if shutil.which("tmux") is None:
        return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL,
                       summary="no tmux on PATH, so no paste can be observed",
                       witness="shutil.which('tmux') is None", site=_SELF)
    socks = [f"qe-attach-{uuid.uuid4().hex[:8]}" for _ in range(2)]
    sock = socks[0]
    base = ["tmux", "-L", sock]
    saved_env = os.environ.get("THALAMUS_TMUX_SOCKET")
    real, settle = console.tmux, console.PASTE_SETTLE_S
    os.environ["THALAMUS_TMUX_SOCKET"] = sock
    console.PASTE_SETTLE_S = 0
    try:
        with tempfile.TemporaryDirectory() as tmp:
            files = [Path(tmp) / f"{n}.png" for n in _NAMES]
            want = {0: [_NAMES[0]], 1: [_NAMES[1]]}

            # CONTROL: one after the other, each picture reaches its own window.
            if not _fresh(base):
                return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL,
                               summary="the private tmux server did not start",
                               witness=f"tmux -L {sock} new-session failed", site=_SELF)
            for i in (0, 1):
                console._attach(f"qe:{i}", [files[i]], "", True)
            got = _screens(base)
            if got != want:
                return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL,
                               summary="sequential picture attachments did not land in their "
                                       "own windows, so the concurrent result says nothing",
                               witness=f"sequential: window0={got[0]} window1={got[1]}",
                               site=_SELF)

            # A second private server rather than a restart of the first.
            sock = socks[1]
            base = ["tmux", "-L", sock]
            os.environ["THALAMUS_TMUX_SOCKET"] = sock
            if not _fresh(base):
                return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL,
                               summary="the second private tmux server did not start",
                               witness=f"tmux -L {sock} new-session failed", site=_SELF)
            gate = threading.Barrier(2, timeout=3)

            def interleaved(*args):
                r = real(*args)
                if args and args[0] == "set-buffer":
                    try:
                        gate.wait()
                    except threading.BrokenBarrierError:
                        pass
                return r

            console.tmux = interleaved
            threads = [threading.Thread(target=console._attach,
                                        args=(f"qe:{i}", [files[i]], "", True))
                       for i in (0, 1)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(10)
            console.tmux = real
            got = _screens(base)
            if got != want:
                return Finding(
                    failure_class=FailureClass.INVARIANT_FALSIFIED,
                    summary="concurrent /api/send picture attachments share one tmux paste "
                            "buffer, so a picture lands in the wrong window or in none",
                    witness="two concurrent picture attachments did not each reach only "
                            f"their own window (window0={got[0]} window1={got[1]})",
                    site=_SITE,
                )
    finally:
        console.tmux, console.PASTE_SETTLE_S = real, settle
        if saved_env is None:
            os.environ.pop("THALAMUS_TMUX_SOCKET", None)
        else:
            os.environ["THALAMUS_TMUX_SOCKET"] = saved_env
        for name in socks:
            subprocess.run(["tmux", "-L", name, "kill-server"], capture_output=True, timeout=10)
    return None


CASE = Case(
    name="send-concurrent-picture-attachments-reach-their-own-window",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_TMUX,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="two picture attachments sent at once must each be pasted into their own "
            "window and no other",
    run=run,
    issue=481,
    fixed=True,
)
