"""`/api/service` must not answer `{"ok": true}` when `systemd-run` refused the restart.

Issue #696. `service_restart` promises "Returns an error sentence, or None on
success", and the admin sheet's Services button renders `ok` from it. On the systemd
branch the exit status of `systemd-run` is never read, so only a missing binary
(`FileNotFoundError`) becomes a refusal: a `systemd-run` that runs and exits non-zero,
as it does when the console cannot reach the user bus ("Failed to connect to bus"),
is answered as a restart that happened.

Driven in-process against `server.Handler` on a loopback port, with a stand-in
`systemd-run` first on `PATH` that records its argv, prints systemd's bus refusal and
exits 1. Nothing real is restarted.

**Control.** The stand-in's log must show it was the program the console ran, so a
pass cannot come from the route never reaching it.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import os
import stat
import tempfile
import threading
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "packages/thalamus-console/src/thalamus_console/server.py:service_restart"
_UNIT = "thalamus-console.service"


@contextlib.contextmanager
def _console(tmp: Path):
    from thalamus_console import server as s

    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    log = tmp / "systemd-run.log"
    shim = bin_dir / "systemd-run"
    shim.write_text("#!/bin/sh\n"
                    f"echo \"$@\" >> '{log}'\n"
                    "echo 'Failed to connect to bus: No medium found' >&2\n"
                    "exit 1\n")
    shim.chmod(shim.stat().st_mode | stat.S_IEXEC)
    root = tmp / "repo"
    (root / ".git").mkdir(parents=True)
    saved_env = {k: os.environ.get(k) for k in ("PATH", "HOME")}
    saved_manager = s.service_manager
    os.environ["PATH"] = f"{bin_dir}{os.pathsep}{saved_env['PATH'] or ''}"
    os.environ["HOME"] = str(tmp)
    s.service_manager = lambda: "systemd"
    httpd = None
    try:
        cfg = s.Config(session="qe-svc", project_root=root, fetch_interval_s=0,
                       services=[_UNIT])
        httpd = s.ConsoleServer(("127.0.0.1", 0), s.Handler)
        httpd.config = cfg
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        yield httpd.server_address[1], log
    finally:
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        s.service_manager = saved_manager
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _post(port: int) -> tuple[int, str]:
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    try:
        c.request("POST", "/api/service", body=json.dumps({"unit": _UNIT}))
        r = c.getresponse()
        return r.status, r.read().decode("utf-8", "replace").strip()
    finally:
        c.close()


def run() -> Finding | None:
    with tempfile.TemporaryDirectory(prefix="qe-svc-") as tmp:
        with _console(Path(tmp)) as (port, log):
            status, body = _post(port)
            ran = log.exists() and _UNIT in log.read_text()
    if not ran:
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="control: the stand-in systemd-run was never run by /api/service",
            witness=f"/api/service -> {status} {body}; stand-in not invoked",
            site=_SITE,
        )
    try:
        ok = json.loads(body).get("ok")
    except (ValueError, AttributeError):
        ok = None
    if ok is not True:
        return None
    return Finding(
        failure_class=FailureClass.FAILED_OPEN,
        summary="/api/service reported a restart systemd-run refused",
        witness=f"systemd-run exited 1 -> /api/service {status} {body}",
        site=_SITE,
    )


CASE = Case(
    name="console-service-restart-reports-ok-when-systemd-run-fails",
    tier=Tier.FAST,
    substrate=(),
    classes=(FailureClass.FAILED_OPEN, FailureClass.COLLAPSED_SENTINEL),
    summary="/api/service answers a refusal when systemd-run exits non-zero",
    run=run,
    issue=696,
)
