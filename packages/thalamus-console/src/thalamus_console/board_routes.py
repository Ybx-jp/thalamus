"""The `/api/board/*` routes, as a pure function of (method, path, query, body, host).

server.py's `do_GET` / `do_POST` call `handle` after the Origin gate; everything that
needs tmux, the read view or the jobs source arrives in `Host`. A route that changes
anything is in `SIDE_EFFECTS`, and the board page performs those only from a user gesture.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs

from thalamus_console import board_items as bi
from thalamus_console import board_sessions as bs
from thalamus_console.board_sessions import Host, Refused

# (method, path pattern) of every route that acts on the world. `tool` is the session's own call.
SIDE_EFFECTS = (
    ("POST", "/api/board/session"), ("POST", "/api/board/session/<b>/say"),
    ("POST", "/api/board/session/<b>/tool/<name>"), ("POST", "/api/board/items/<kind>/<id>/do"),
)

_B = r"(bs-[0-9a-f]{12})"
_I = r"([a-z][a-z0-9-]{0,40})/([A-Za-z0-9_-]{1,64})"
_ROUTES: list[tuple[str, re.Pattern, str]] = [
    ("GET", re.compile(r"/api/board/session"), "find"),
    ("POST", re.compile(r"/api/board/session"), "start"),
    ("GET", re.compile(rf"/api/board/session/{_B}/feed"), "feed"),
    ("GET", re.compile(rf"/api/board/session/{_B}/where"), "where"),
    ("POST", re.compile(rf"/api/board/session/{_B}/say"), "say"),
    ("POST", re.compile(rf"/api/board/session/{_B}/tool/(point|suggest|scratch|act)"), "tool"),
    ("POST", re.compile(rf"/api/board/items/{_I}/do"), "do"),
    ("GET", re.compile(rf"/api/board/items/{_I}/card"), "card"),
    ("GET", re.compile(rf"/api/board/items/{_I}/view/([a-z][a-z0-9_-]{{0,30}})"), "view"),
]


def handles(path: str) -> bool:
    return path.startswith("/api/board/")


def _item(body: Any) -> tuple[str, str]:
    it = body.get("item") if isinstance(body, dict) else None
    if not isinstance(it, dict) or not isinstance(it.get("kind"), str) or not isinstance(it.get("id"), str):
        raise Refused(400, "item must be {kind, id}")
    return it["kind"], it["id"]


def handle(method: str, path: str, query: str, body: dict, host: Host) -> tuple[int, Any]:
    q = parse_qs(query)
    one = lambda k: (q.get(k) or [""])[0]  # noqa: E731
    try:
        for m, pat, name in _ROUTES:
            g = pat.fullmatch(path) if m == method else None
            if not g:
                continue
            if name == "find":
                return 200, bs.find(host, one("kind"), one("id"))
            if name == "start":
                kind, ident = _item(body)
                via = body.get("via") or "board"
                if not isinstance(via, str):
                    raise Refused(400, "bad via")
                scope = body.get("scope")
                return 200, bs.start_item(host, kind, ident, via, scope if isinstance(scope, str) else None)
            if name == "feed":
                return 200, bs.feed(host, g.group(1), one("after") or "0.0")
            if name == "where":
                return 200, bi.where(host, g.group(1), one("kind"), one("id"))
            if name == "say":
                return 200, bs.say(host, g.group(1), body.get("text"), body.get("context"))
            if name == "tool":
                return 200, {"ok": True, "result": bs.tool(host, g.group(1), g.group(2), body)}
            if name == "do":
                return 200, bi.do(host, g.group(1), g.group(2), body)
            if name == "card":
                return 200, bi.card(host, g.group(1), g.group(2))
            if name == "view":
                return 200, bi.view(host, g.group(1), g.group(2), g.group(3))
        return 404, {"error": "not found"}
    except Refused as e:
        return e.status, {"error": e.message}
