"""The `/api/board/*` routes, as a pure function of (method, path, query, body, host).

server.py's `do_GET` / `do_POST` call `handle` after the Origin gate; everything that
needs tmux, the read view or the jobs source arrives in `Host`. A route that changes
anything is in `SIDE_EFFECTS`, and the board page performs those only from a user gesture.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs

from thalamus_console import board_dispatch as bd
from thalamus_console import board_sessions as bs
from thalamus_console.board_sessions import Host, Refused

# (method, path pattern) of every route that acts on the world. `tool` is the session's own call.
SIDE_EFFECTS = (
    ("POST", "/api/board/session"), ("POST", "/api/board/session/<b>/say"),
    ("POST", "/api/board/session/<b>/tool/<name>"), ("POST", "/api/board/dispatch"),
    ("POST", "/api/board/dispatch/<f>/stop"), ("POST", "/api/board/dispatch/<f>/merge"),
    ("POST", "/api/board/dispatch/<f>/say"), ("POST", "/api/board/dispatch/<f>/undo"),
)

_B = r"(bs-[0-9a-f]{12})"
_F = r"([A-Za-z0-9_-]{1,64})"
_ROUTES: list[tuple[str, re.Pattern, str]] = [
    ("GET", re.compile(r"/api/board/session"), "find"),
    ("POST", re.compile(r"/api/board/session"), "start"),
    ("GET", re.compile(rf"/api/board/session/{_B}/feed"), "feed"),
    ("POST", re.compile(rf"/api/board/session/{_B}/say"), "say"),
    ("POST", re.compile(rf"/api/board/session/{_B}/tool/(point|suggest|scratch|draw|note|needs_you)"), "tool"),
    ("GET", re.compile(r"/api/board/dispatch"), "cards"),
    ("POST", re.compile(r"/api/board/dispatch"), "send"),
    ("GET", re.compile(rf"/api/board/dispatch/{_F}/diff"), "diff"),
    ("POST", re.compile(rf"/api/board/dispatch/{_F}/(stop|merge|say|undo)"), "act"),
]


def handles(path: str) -> bool:
    return path.startswith("/api/board/")


def _item(body: Any) -> tuple[str, str]:
    it = body.get("item") if isinstance(body, dict) else None
    if not isinstance(it, dict) or not isinstance(it.get("kind"), str) or not isinstance(it.get("id"), str):
        raise Refused(400, "item must be {kind, id}")
    return it["kind"], it["id"]


def _kind(q_kind: str, body: Any) -> str:
    """The dispatch kind a request names, in the query or the body; a qe finding when it names none."""
    kind = q_kind or (body.get("kind") if isinstance(body, dict) else None) or bd.QE
    if kind not in bd.KINDS:
        raise Refused(400, "kind: qe-finding or job-branch")
    return kind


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
                if kind in bd.KINDS:
                    return 200, bd.send(host, ident, scope if isinstance(scope, str) else None, kind)
                return 200, bs.start_item(host, kind, ident, via, scope if isinstance(scope, str) else None)
            if name == "feed":
                return 200, bs.feed(host, g.group(1), one("after") or "0.0")
            if name == "say":
                return 200, bs.say(host, g.group(1), body.get("text"), body.get("context"))
            if name == "tool":
                b, tname = g.group(1), g.group(2)
                fn = bd.tool if tname in ("note", "needs_you") else bs.tool
                return 200, {"ok": True, "result": fn(host, b, tname, body)}
            if name == "cards":
                ids = [i for i in one("ids").split(",") if i]
                kind = _kind(one("kind"), None)
                return 200, bd.cards(host, ids, kind) if ids else bd.active(host, kind)
            if name == "send":
                kind = _kind(one("kind"), body)
                fid = body.get("finding") if kind == bd.QE else body.get("id")
                if not isinstance(fid, str):
                    raise Refused(400, "finding required" if kind == bd.QE else "id required")
                scope = body.get("scope")
                return 200, bd.send(host, fid, scope if isinstance(scope, str) else None, kind)
            if name == "diff":
                return 200, bd.diff(host, g.group(1), _kind(one("kind"), None))
            if name == "act":
                fid, act, kind = g.group(1), g.group(2), _kind(one("kind"), body)
                if act == "stop":
                    return 200, bd.stop(host, fid, kind)
                if act == "undo":
                    if kind != bd.JB:
                        raise Refused(409, "only a merged job branch is undone here")
                    return 200, bd.undo(host, fid)
                if act == "merge":
                    if kind != bd.QE:
                        raise Refused(409, "a job branch merges by itself once it is resolved")
                    return 200, bd.merge(host, fid)
                return 200, bd.say(host, fid, str(body.get("action") or "reply"), body.get("text"), kind)
        return 404, {"error": "not found"}
    except Refused as e:
        return e.status, {"error": e.message}
