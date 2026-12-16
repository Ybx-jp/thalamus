"""The app source's `POST /api/sessions` takes an app id with a trailing newline.

Contract: docs/console-apps.md, "Apps": `id` is `^[a-z][a-z0-9-]{0,40}$`. `app_routes._app` checks
the id with `APP.match`, and `$` matches before a final newline, so `{"app": "notes\\n"}` starts a
session recorded under an id the contract rules out. Driven in-process against
`app_routes.source_handle` over a stand-in host (no tmux, no network) under a throwaway apps
directory. Control: `notes` starts a session.
"""

from __future__ import annotations

import contextlib
import os
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

SITE = "packages/thalamus-console/src/thalamus_console/app_routes.py source_handle"


@contextlib.contextmanager
def _rig():
    from thalamus_console import app_routes
    from thalamus_console import app_sessions as s

    tmp = Path(tempfile.mkdtemp(prefix="qe-app-routes-"))
    saved = os.environ.get("THALAMUS_APPS_DIR")
    os.environ["THALAMUS_APPS_DIR"] = str(tmp / "apps")
    pins = tmp / "pins.jsonl"
    pins.write_text("")
    host = s.Host(source=lambda *a, **k: (404, {}), known_scopes=lambda: ["writer"],
                  offered_dirs=lambda: [str(tmp)], spawn=lambda *a: (True, "ok"),
                  windows=lambda: [], activity=lambda w, sid: {}, send=lambda i, t: None,
                  feed=lambda i, n: None, close=lambda i: None, pins_path=pins)

    def call(method, path, query="", body=None):
        return app_routes.source_handle(method, path, query, body or {}, "Bearer tok", "tok", host)

    def spec(key):
        return {"scope": "writer", "dir": str(tmp), "key": key}

    try:
        yield call, spec, s
    finally:
        if saved is None:
            os.environ.pop("THALAMUS_APPS_DIR", None)
        else:
            os.environ["THALAMUS_APPS_DIR"] = saved


def app_id_newline() -> Finding | None:
    with _rig() as (call, spec, s):
        if call("POST", "/api/sessions", body={"app": "notes", "spec": spec("k")})[0] != 200:
            return Finding(FailureClass.COLLAPSED_SENTINEL, "control: a well-formed app id started nothing",
                           "app=notes refused", SITE)
        status, _ = call("POST", "/api/sessions", body={"app": "notes\n", "spec": spec("k")})
        apps = sorted(r["app"] for r in s.all_sessions())
    if status != 200:
        return None
    return Finding(FailureClass.BOUNDARY_LEAK, "an app id with a trailing newline started a session",
                   f"app id 'notes\\n' -> {status}; stored apps={apps!r}", SITE)


CASE = Case(name="app-routes-source-start-takes-an-app-id-with-a-trailing-newline", tier=Tier.FAST,
            substrate=(Substrate.HERMETIC,), classes=(FailureClass.BOUNDARY_LEAK, FailureClass.COLLAPSED_SENTINEL),
            summary="the source's start refuses an app id outside ^[a-z][a-z0-9-]{0,40}$", run=app_id_newline,
            issue=601)
