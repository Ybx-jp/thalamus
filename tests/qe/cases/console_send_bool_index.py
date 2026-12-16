"""`/api/send` with `"index": true` must not answer `200 {"ok": true}` and type nothing.

Regression guard for #587. `bool` passes `isinstance(idx, int)` and `True == 1` matches
window 1, so a window gate written that way admits a JSON `true`, renders the target as
`<session>:True` — a pane name that cannot exist — and reports the refused send-keys as
success, because the return code is unread. The gate now requires `type(idx) is int` and
answers 400 "unknown window"; this case passes on any refusal or on a delivery to the
window the index names.

Driven in-process against `server.Handler`, on a private tmux server (its own `-L`
socket, `-f /dev/null`) holding two windows that run `cat`, under a throwaway `HOME`.

**Control.** The same text sent with `"index": 1` reaches window 1's screen, so the rig
can see a delivery.

**Shown red.** Against fdc71b8's parent, where the gate read `isinstance(idx, int)`, the
case fails with `index=true -> 200 {"ok": true} delivered=False`. To repeat it, revert
that one line in `Handler.do_POST`.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import os
import subprocess
import tempfile
import threading
import time
import uuid

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "packages/thalamus-console/src/thalamus_console/server.py::Handler.do_POST"
_SESSION = "qesendbool"


@contextlib.contextmanager
def _console():
    home = tempfile.mkdtemp(prefix="qe-send-bool-")
    saved = {k: os.environ.get(k) for k in ("HOME", "THALAMUS_TMUX_SOCKET")}
    os.environ["HOME"] = home
    os.environ["THALAMUS_TMUX_SOCKET"] = f"qe-send-bool-{uuid.uuid4().hex[:8]}"
    httpd = None
    from thalamus_console import server as s
    from thalamus_console.tmux import argv
    try:
        subprocess.run(["tmux", "-f", "/dev/null", *argv()[1:], "new-session", "-d", "-s",
                        _SESSION, "-x", "80", "-y", "24", "cat"], check=True, capture_output=True)
        subprocess.run(argv("new-window", "-d", "-t", f"{_SESSION}:1", "cat"),
                       check=True, capture_output=True)
        cfg = s.Config(session=_SESSION, project_root=home, fetch_interval_s=0)
        httpd = s.ConsoleServer(("127.0.0.1", 0), s.Handler)
        httpd.config = cfg
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        yield s, cfg, httpd.server_address[1]
    finally:
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        subprocess.run(argv("kill-server"), capture_output=True)
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _send(port: int, index, text: str) -> tuple[int, str]:
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    try:
        c.request("POST", "/api/send",
                  body=json.dumps({"index": index, "text": text, "submit": False}))
        r = c.getresponse()
        return r.status, r.read().decode("utf-8", "replace")
    finally:
        c.close()


def run() -> Finding | None:
    with _console() as (s, cfg, port):
        status, _ = _send(port, 1, "qe-control-int")
        time.sleep(0.5)
        if status != 200 or "qe-control-int" not in s.capture(cfg, 1):
            return Finding(
                failure_class=FailureClass.COLLAPSED_SENTINEL,
                summary="control: text sent to index 1 did not reach window 1",
                witness=f"control status={status}",
                site=_SITE,
            )
        status, body = _send(port, True, "qe-marker-bool")
        time.sleep(0.5)
        delivered = "qe-marker-bool" in s.capture(cfg, 1)
    if delivered or status != 200:
        return None
    return Finding(
        failure_class=FailureClass.FAILED_OPEN,
        summary="/api/send with a boolean index reported success and delivered nothing",
        witness=f"index=true -> {status} {body.strip()} delivered=False",
        site=_SITE,
    )


CASE = Case(
    name="console-send-bool-index-reports-ok-delivers-nothing",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_TMUX,),
    classes=(FailureClass.FAILED_OPEN, FailureClass.COLLAPSED_SENTINEL),
    summary="/api/send refuses a boolean window index or delivers to the window it names",
    run=run,
    issue=587,
    fixed=True,
)
