"""The app source's `GET /api/sessions?app=&key=` with an empty key lists every session of the app.

Contract: docs/console-apps.md, "Starting one from the source": the listing by `key` answers the
app's sessions with that key, and a spec's key is never empty. `source_handle` parses the query
with `parse_qs`, which drops a blank value, so `key=` reads as no filter at all. Driven in-process
over a stand-in host. Control: `key=note-7` lists exactly one of two sessions.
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


def empty_key() -> Finding | None:
    with _rig() as (call, spec, _s):
        for key in ("note-7", "note-8"):
            call("POST", "/api/sessions", body={"app": "notes", "spec": spec(key)})
        if len(call("GET", "/api/sessions", "app=notes&key=note-7")[1].get("sessions", [])) != 1:
            return Finding(FailureClass.COLLAPSED_SENTINEL, "control: key=note-7 did not list one session",
                           "", SITE)
        got = sorted(x["key"] for x in call("GET", "/api/sessions", "app=notes&key=")[1].get("sessions", []))
    if not got:
        return None
    return Finding(FailureClass.INVARIANT_FALSIFIED, "an empty key filter listed every session of the app",
                   f"key='' listed keys={got!r}", SITE)


CASE = Case(name="app-routes-source-list-with-an-empty-key-lists-every-session", tier=Tier.FAST,
            substrate=(Substrate.HERMETIC,),
            classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
            summary="the source's listing by an empty key lists no session", run=empty_key,
            issue=603)
