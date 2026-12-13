"""
The example app source (examples/console-app/) against the console's own app code.

Interfaces: examples/console-app/source.py over HTTP; thalamus_console.app_source (forward,
version_error) and app_routes/app_sessions with a Host whose source is the real forwarder.
Infrastructure: the example source on a free localhost port, a temp apps directory and pin
ledger; spawn and tmux are fakes. No network beyond localhost, no model.
Scope: an app source written from docs/console-apps.md alone works with the console: the
version, the app list, its files and API through the forwarder; a tap's start planned by the
source and made idempotent by its key; a declared tool relayed to the source, whose event
reaches the session's items. The example's own unit test runs here too.
"""

import importlib.util
import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from thalamus_console import app_routes, app_source
from thalamus_console import app_sessions as s
from thalamus_console.app_sessions import Host

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "console-app"
TOKEN = "example-token"


@pytest.fixture
def example(tmp_path, monkeypatch):
    monkeypatch.setenv("THALAMUS_APPS_DIR", str(tmp_path / "apps"))
    monkeypatch.setenv("THALAMUS_GUARDS_DIR", str(tmp_path / "guards"))
    s._LEDGERS.clear()
    spec = importlib.util.spec_from_file_location("example_console_source", EXAMPLE / "source.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    srv = mod.serve(0, TOKEN, str(tmp_path))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    token = tmp_path / "token"
    token.write_text(TOKEN)
    url = f"http://127.0.0.1:{srv.server_port}"
    pins = tmp_path / "pins.jsonl"
    pins.write_text("")
    panes: dict = {}

    def source(method, rest, body=None, query="", timeout=None):
        reply = app_source.forward(url, token, method, rest, query,
                                   None if body is None else json.dumps(body).encode(), timeout)
        return reply.status, json.loads(reply.body or b"null")

    def spawn(scope, cwd, env, kickoff):
        pane = f"%{len(panes) + 1}"
        panes[pane] = {"index": len(panes) + 1, "name": scope, "pane_id": pane}
        with pins.open("a") as fh:
            fh.write(json.dumps({"session_id": f"sess-{len(panes)}", "tmux_pane": pane,
                                 "app_session": env["THALAMUS_APP_SESSION"]}) + "\n")
        return True, "ok"

    host = Host(source=source, known_scopes=lambda: ["main"], offered_dirs=lambda: [str(tmp_path)],
                spawn=spawn, windows=lambda: list(panes.values()),
                activity=lambda w, sid: {"working": False, "waiting": False},
                send=lambda i, t: None, feed=lambda i, since: None, close=lambda i: None, pins_path=pins)
    yield url, token, host
    srv.shutdown()


def test_the_examples_own_unit_test_passes():
    out = subprocess.run([sys.executable, "-m", "unittest", "-q"], cwd=EXAMPLE, capture_output=True, text=True,
                         timeout=60)
    assert out.returncode == 0, out.stderr


def test_the_example_serves_its_app_through_the_forwarder(example):
    url, token, _ = example
    assert app_source.version_error(url, token) == ""
    apps = json.loads(app_source.forward(url, token, "GET", "apps").body)["apps"]
    assert [(a["id"], a["sessions"]) for a in apps] == [("notes", True)]
    page = app_source.forward(url, token, "GET", "apps/notes/files/index.html")
    assert page.status == 200 and page.headers["Content-Type"].startswith("text/html")
    notes = json.loads(app_source.forward(url, token, "GET", "apps/notes/api/notes").body)["notes"]
    assert len(notes) == 3
    assert app_source.forward(url, "", "GET", "apps").status == 401


def test_a_tap_starts_one_session_per_note_and_its_tool_changes_the_note(example):
    url, token, host = example
    status, out = app_routes.handle("POST", "/api/app/sessions", "", {"app": "notes", "request": {"note": 1}}, host)
    assert status == 200 and out["reused"] is False
    again = app_routes.handle("POST", "/api/app/sessions", "", {"app": "notes", "request": {"note": 1}}, host)[1]
    assert again["handle"] == out["handle"] and again["reused"] is True
    hd = out["handle"]
    tools = app_routes.handle("GET", f"/api/app/sessions/{hd}/tools", "", {}, host)[1]["tools"]
    assert [t["name"] for t in tools] == ["replace_note"]
    status, said = app_routes.handle("POST", f"/api/app/sessions/{hd}/tools/replace_note", "",
                                     {"args": {"text": "Buy oat milk."}}, host)
    assert status == 200 and said["result"]
    assert app_routes.handle("POST", f"/api/app/sessions/{hd}/tools/replace_note", "",
                             {"args": {"text": ""}}, host)[0] == 400
    events = [i["event"] for i in app_routes.handle("GET", f"/api/app/sessions/{hd}", "app=notes", {}, host)[1]["items"]
              if i["role"] == "event"]
    assert events == [{"note": 1, "text": "Buy oat milk."}]
    notes = json.loads(app_source.forward(url, token, "GET", "apps/notes/api/notes").body)["notes"]
    assert notes[0]["text"] == "Buy oat milk."
