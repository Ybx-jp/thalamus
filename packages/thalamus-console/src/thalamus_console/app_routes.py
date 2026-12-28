"""The console's session routes, as pure functions of (method, path, query, body, host).

Three callers, three route families (docs/console-apps.md):

- `/api/app/sessions…` — the app host page (static/bridge.js), on behalf of one app's frame. The
  page names the app; every route reaches only that app's sessions. server.py calls `handle`
  after the Origin gate.
- `/api/app/sessions/<h>/tools…` — the session's own MCP server, naming its handle.
- `/api/sessions…`, `/api/host` and `/api/notifications` — the app source, with its bearer token (`source_handle`).
"""

from __future__ import annotations

import hmac
import re
from typing import Any
from urllib.parse import parse_qs

from thalamus_console import app_sessions as s
from thalamus_console.app_sessions import Host, Refused

_H = r"(s-[0-9a-f]{12})"
_ROUTES: list[tuple[str, re.Pattern, str]] = [
    ("GET", re.compile(r"/api/app/sessions"), "list"),
    ("POST", re.compile(r"/api/app/sessions"), "plan"),
    ("GET", re.compile(rf"/api/app/sessions/{_H}"), "status"),
    ("GET", re.compile(rf"/api/app/sessions/{_H}/where"), "where"),
    ("POST", re.compile(rf"/api/app/sessions/{_H}/say"), "say"),
    ("GET", re.compile(rf"/api/app/sessions/{_H}/tools"), "tools"),
    ("POST", re.compile(rf"/api/app/sessions/{_H}/tools/([a-z][a-z0-9_]{{0,30}})"), "call"),
]


def handles(path: str) -> bool:
    return path.startswith("/api/app/")


def _app(value: Any) -> str:
    if not isinstance(value, str) or not s.APP.match(value):
        raise Refused(400, "name the app")
    return value


def handle(method: str, path: str, query: str, body: dict, host: Host) -> tuple[int, Any]:
    q = parse_qs(query)
    one = lambda k: (q.get(k) or [""])[0]  # noqa: E731
    try:
        for m, pat, name in _ROUTES:
            g = pat.fullmatch(path) if m == method else None
            if not g:
                continue
            if name == "list":
                return 200, s.listing(host, _app(one("app")), live_only=True)
            if name == "plan":
                return 200, s.plan(host, _app(body.get("app")), body.get("request"))
            if name == "status":
                return 200, s.status(host, g.group(1), one("since"), _app(one("app")), with_refusals=False)
            if name == "where":
                return 200, s.where(host, g.group(1), _app(one("app")))
            if name == "say":
                return 200, s.say(host, g.group(1), body.get("text"), _app(body.get("app")))
            if name == "tools":
                return 200, s.tools_of(g.group(1))
            if name == "call":
                return 200, {"result": s.call_tool(host, g.group(1), g.group(2), body.get("args", {}))}
        return 404, {"error": "not found"}
    except Refused as e:
        return e.status, {"error": e.message}


# ------------------------------------------------------------------ the source's side


def _authorized(header: str, token: str) -> bool:
    got = header[len("Bearer "):] if header.startswith("Bearer ") else ""
    return bool(token) and hmac.compare_digest(got.encode(), token.encode())


_SRC = re.compile(rf"/api/sessions(?:/{_H}(?:/(say|stop))?)?")


def source_handles(path: str) -> bool:
    return path in ("/api/host", "/api/notifications") or path.startswith("/api/sessions")


def source_handle(method: str, path: str, query: str, body: dict, auth: str, token: str,
                  host: Host) -> tuple[int, Any]:
    """The source's calls, with its bearer token: what it may name, and its apps' sessions."""
    try:
        if not _authorized(auth, token):
            return 401, {"error": "the app source's token is required"}
        if path == "/api/host" and method == "GET":
            return 200, {"scopes": list(host.known_scopes()), "dirs": list(host.offered_dirs())}
        if path == "/api/notifications" and method == "POST":
            if host.notify is None:
                raise Refused(503, "this console does not send notifications")
            return 200, host.notify(body)
        m = _SRC.fullmatch(path)
        if not m:
            return 404, {"error": "not found"}
        handle_, verb = m.groups()
        q = parse_qs(query)
        if method == "POST" and not handle_:
            return 200, s.start(host, _app(body.get("app")), body.get("spec"))
        if method == "GET" and not handle_:
            key, prefix = (q.get("key") or [None])[0], (q.get("key_prefix") or [None])[0]
            return 200, s.listing(host, _app((q.get("app") or [""])[0]), key, key_prefix=prefix)
        if method == "GET" and handle_ and not verb:
            return 200, s.status(host, handle_, (q.get("since") or [""])[0])
        if method == "POST" and verb == "say":
            return 200, s.say(host, handle_, body.get("text"))
        if method == "POST" and verb == "stop":
            return 200, s.stop(host, handle_)
        return 404, {"error": "not found"}
    except Refused as e:
        return e.status, {"error": e.message}
