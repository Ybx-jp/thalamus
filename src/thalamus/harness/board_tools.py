"""The `board_*` tools: how a session started from the board answers the board.

Registered on the `thalamus` MCP server only when `THALAMUS_BOARD_BINDING` is in its
environment, so a session that was not started from a board item never sees them. Each is
one POST to the console that started the session (`THALAMUS_CONSOLE_URL`), naming the
binding; the console validates every argument again and returns the line the model reads.
The console has no authentication and any local process can already drive its sessions,
so a call from elsewhere can append to a channel and nothing more.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

BINDING = re.compile(r"^bs-[0-9a-f]{12}$")
JOURNAL_TOOLS = ("point", "suggest", "scratch")
DISPATCH_TOOLS = ("note", "needs_you")


def binding() -> str:
    b = os.environ.get("THALAMUS_BOARD_BINDING", "")
    return b if BINDING.match(b) else ""


def call(name: str, args: dict[str, Any]) -> str:
    b, base = binding(), os.environ.get("THALAMUS_CONSOLE_URL", "").rstrip("/")
    if not b or not base:
        return "This session was not started from the board; there is no one to tell."
    req = urllib.request.Request(f"{base}/api/board/session/{b}/tool/{name}", method="POST",
                                 data=json.dumps(args).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=200) as resp:
            return str(json.loads(resp.read()).get("result", "Done."))
    except urllib.error.HTTPError as e:
        try:
            return "Refused: " + str(json.loads(e.read()).get("error", e.reason))
        except ValueError:
            return f"Refused: {e.reason}"
    except (urllib.error.URLError, OSError) as e:
        return f"The console did not answer: {getattr(e, 'reason', e)}"


def register(mcp) -> list[str]:
    """Add the tools to `mcp` if this process belongs to a board session; return their names."""
    if not binding():
        return []

    @mcp.tool
    def board_point(view: str = "", mark: str = "") -> str:
        """Show a view or select a mark in the journal entry the operator is reading. Take ids only from the
        entry's declared list in your seed; pass mark="-" to clear the selection."""
        args: dict[str, Any] = {}
        if view:
            args["view"] = view
        if mark:
            args["mark"] = None if mark == "-" else mark
        return call("point", args)

    @mcp.tool
    def board_suggest(chips: list[str]) -> str:
        """Offer one or two short follow-up questions (each at most 40 characters) under your latest reply."""
        return call("suggest", {"chips": chips})

    @mcp.tool
    def board_scratch(title: str, rests_on: str, files: dict[str, str], data: dict | list | None = None) -> str:
        """Draw a scratch view for the operator: index.html plus .js/.css files, using the journal kit's libraries,
        and `data` (JSON) which the page receives. It is not added to his journal. title is one sentence with its
        number (at most 120 characters); rests_on says what it is built from (at most 200)."""
        return call("scratch", {"title": title, "rests_on": rests_on, "files": files, "data": data if data is not None else {}})

    @mcp.tool
    def board_draw(position: dict | None = None, play: list[str] | None = None, arrows: list[dict] | None = None,
                   squares: list[dict] | None = None, clear: str = "") -> str:
        """Show the operator something on the chess board he is reviewing the game on. position: {"fen": ...} or
        {"ply": n} (a ply of this game, 0 the start); play: up to 40 UCI moves (e2e4, e7e8q) played from there and
        drawn as yours, not the game's; arrows: up to 16 {from, to, role}; squares: up to 16 {square, role}; role is
        good, bad, idea or warn; clear: all, arrows or squares, applied first. Name at least one."""
        args: dict[str, Any] = {}
        for key, val in (("position", position), ("play", play), ("arrows", arrows), ("squares", squares)):
            if val is not None:
                args[key] = val
        if clear:
            args["clear"] = clear
        return call("draw", args)

    @mcp.tool
    def board_note(now: str) -> str:
        """Say in one sentence (at most 160 characters) what you are doing now; the operator's card shows it."""
        return call("note", {"now": now})

    @mcp.tool
    def board_needs_you(kind: str, headline: str, text: str, actions: list[dict] | None = None) -> str:
        """Tell the operator you need him, then stop. kind: refused | stuck | decision | disagrees. headline is at most
        80 characters; text at most 300. actions: up to two {label (<=24), say (<=200)}; tapping one types `say` to you."""
        return call("needs_you", {"kind": kind, "headline": headline, "text": text, "actions": actions or []})

    return [board_point.__name__, board_suggest.__name__, board_scratch.__name__, board_draw.__name__,
            board_note.__name__, board_needs_you.__name__]
