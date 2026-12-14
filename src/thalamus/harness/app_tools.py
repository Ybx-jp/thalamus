"""The tools an app's source declared for this session (docs/console-apps.md, "The channel").

Registered on the `thalamus` MCP server only when `THALAMUS_APP_SESSION` is in its environment,
so a session the console did not start for an app never sees them. At start the server asks the
console that started the session (`THALAMUS_CONSOLE_URL`) for the session's tools, and registers
each as `app_<name>` with the schema the source declared. A call is one POST to the console,
which relays it to the source and returns the line the model reads; the console and the source
check the arguments, this module only carries them. The list is fixed for the session's life.

The console has no authentication and any local process can already drive its sessions, so a
call from elsewhere reaches only what the session itself could.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

from fastmcp.tools.base import Tool, ToolResult

HANDLE = re.compile(r"^s-[0-9a-f]{12}$")


def handle() -> str:
    h = os.environ.get("THALAMUS_APP_SESSION", "")
    return h if HANDLE.match(h) else ""


def _base() -> str:
    return os.environ.get("THALAMUS_CONSOLE_URL", "").rstrip("/")


def _request(method: str, path: str, body: dict | None = None, timeout: float = 90) -> tuple[int, Any]:
    req = urllib.request.Request(f"{_base()}{path}", method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"null")
        except ValueError:
            return e.code, {"error": str(e.reason)}


def declared() -> list[dict]:
    """The session's tools, as the console holds them; [] when it cannot say."""
    h = handle()
    if not h or not _base():
        return []
    try:
        status, body = _request("GET", f"/api/app/sessions/{h}/tools", timeout=10)
    except (urllib.error.URLError, OSError, ValueError):
        return []
    tools = body.get("tools") if status == 200 and isinstance(body, dict) else None
    return [t for t in tools if isinstance(t, dict) and isinstance(t.get("name"), str)] if isinstance(tools, list) else []


class AppTool(Tool):
    """One declared tool: its arguments go to the console as they are."""

    tool: str

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        try:
            status, body = _request("POST", f"/api/app/sessions/{handle()}/tools/{self.tool}", {"args": arguments})
        except (urllib.error.URLError, OSError, ValueError) as e:
            return ToolResult(content=f"The console did not answer: {getattr(e, 'reason', e)}", is_error=True)
        if status == 200 and isinstance(body, dict):
            return ToolResult(content=str(body.get("result") or "Done."))
        msg = body.get("error") if isinstance(body, dict) else None
        return ToolResult(content=f"Refused: {msg or status}", is_error=True)


def register(mcp) -> list[str]:
    """Add the session's declared tools to `mcp`; return their names."""
    names = []
    for t in declared():
        name = f"app_{t['name']}"
        mcp.add_tool(AppTool(name=name, tool=t["name"], description=str(t.get("description") or ""),
                             parameters=t.get("input_schema") or {"type": "object"}))
        names.append(name)
    return names
