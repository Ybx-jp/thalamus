"""
The tools an app's source declared, as the session's MCP server registers and calls them.

Interfaces: thalamus.harness.app_tools (declared, register, AppTool.run) against a fake console.
Infrastructure: a localhost HTTP server standing in for the console; a fresh FastMCP; no tmux,
no model.
Scope: a session the console did not start for an app gets no tools; one it did gets exactly the
declared tools, under `app_<name>` with the source's schema; a call carries the arguments to the
console unread and returns its line, and a refusal comes back as a tool error with its sentence.
"""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastmcp import FastMCP

from thalamus.harness import app_tools

HANDLE = "s-0123456789ab"
SCHEMA = {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}}


class _Console(BaseHTTPRequestHandler):
    calls: list = []

    def _reply(self, status, obj):
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == f"/api/app/sessions/{HANDLE}/tools":
            return self._reply(200, {"tools": [{"name": "replace_note", "description": "Replace the note.",
                                                "input_schema": SCHEMA}]})
        self._reply(404, {"error": "no such session"})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _Console.calls.append((self.path, body))
        if body["args"].get("text"):
            return self._reply(200, {"result": "Note 7 replaced."})
        self._reply(400, {"error": "text must be a non-empty string."})

    def log_message(self, *a):
        pass


@pytest.fixture
def console(monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Console)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("THALAMUS_CONSOLE_URL", f"http://127.0.0.1:{srv.server_port}")
    _Console.calls = []
    yield srv
    srv.shutdown()


def _tools(mcp) -> dict:
    return {t.name: t for t in asyncio.run(mcp.list_tools())}


def test_a_session_not_started_for_an_app_gets_no_tools(console, monkeypatch):
    monkeypatch.delenv("THALAMUS_APP_SESSION", raising=False)
    assert app_tools.register(FastMCP("t")) == []
    monkeypatch.setenv("THALAMUS_APP_SESSION", "bs-0123456789ab")
    assert app_tools.register(FastMCP("t")) == []


def test_the_declared_tools_are_registered_with_the_sources_schema(console, monkeypatch):
    monkeypatch.setenv("THALAMUS_APP_SESSION", HANDLE)
    mcp = FastMCP("t")
    assert app_tools.register(mcp) == ["app_replace_note"]
    tool = _tools(mcp)["app_replace_note"]
    assert tool.parameters == SCHEMA and tool.description == "Replace the note."


def test_a_call_carries_its_arguments_unread_and_a_refusal_is_a_tool_error(console, monkeypatch):
    monkeypatch.setenv("THALAMUS_APP_SESSION", HANDLE)
    mcp = FastMCP("t")
    app_tools.register(mcp)
    tool = _tools(mcp)["app_replace_note"]
    ok = asyncio.run(tool.run({"text": "Buy milk.", "extra": [1]}))
    assert not ok.is_error and ok.content[0].text == "Note 7 replaced."
    assert _Console.calls[0] == (f"/api/app/sessions/{HANDLE}/tools/replace_note",
                                 {"args": {"text": "Buy milk.", "extra": [1]}})
    bad = asyncio.run(tool.run({"text": ""}))
    assert bad.is_error and bad.content[0].text == "Refused: text must be a non-empty string."


def test_a_console_that_cannot_say_leaves_the_session_without_tools(monkeypatch):
    monkeypatch.setenv("THALAMUS_APP_SESSION", HANDLE)
    monkeypatch.setenv("THALAMUS_CONSOLE_URL", "http://127.0.0.1:9")
    assert app_tools.register(FastMCP("t")) == []
