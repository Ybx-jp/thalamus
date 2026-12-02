"""The `chess-game` board item and the board commands a coach session sends to the chess app.

A `chess-game` item is one chess.com game under review. Its id is the game's uuid, with the ply
the operator was looking at when he asked, if he asked from a move:

    <uuid>          the game       e.g. 0f8c1a2e-5b7d-4c3e-9a1f-2d6b8e4a7c90
    <uuid>_<ply>    one position   ply 0 is the starting position, 1 is after White's first move

The grammar is `[A-Za-z0-9_-]` throughout so the id rides a URL path segment unescaped (the
jobs source's `board/items/{kind}/{id}` takes `^[A-Za-z0-9_-]{1,64}$`). Each id is its own
item, so a session started from move 23 and one started from the game's summary are two
sessions.

The seed is not built here. `board_sessions.fetch_item` asks the jobs source for
`GET board/items/chess-game/<id>?via=app:<app>`, and the source's item resolver (the chess
app's package, in sensorium-home) answers the same `{item, title, owner, dir, seed, app}`
block every kind answers, with `owner.scope` = `chess`, the game's review rows and the
position at the ply in `seed`, and no opponent names and no PGN.

`board_draw` is the coach's way to move things on the app's board. `validate_draw` turns its
arguments into one channel event of `type: "draw"`; only a session bound to a `chess-game`
item may emit one. The vocabulary is PGN's comment commands as lichess and chess.com read
them (the `[%cal ...]` arrow and `[%csl ...]` square-highlight annotations; lichess documents
them in its study and PGN-import help): an arrow is `from`, `to` and one colour, a highlight
is one `square` and one colour, and the four colours are G, R, B, Y. `role` names what the
colour means, and `ROLE_COLOUR` is the table:

    good -> G (green)    bad -> R (red)    idea -> B (blue)    warn -> Y (yellow)

Event (every key but `type`, `by` and the channel's `seq`/`t` is optional, and at least one is
present):

    {"type": "draw", "by": "coach",
     "clear": "all" | "arrows" | "squares",
     "position": {"fen": "<FEN>"} | {"ply": 23},
     "play": ["e2e4", "e7e5", ...],
     "arrows": [{"from": "e2", "to": "e4", "role": "idea"}, ...],
     "squares": [{"square": "d5", "role": "bad"}, ...]}

The page applies them in that order: clear, position, play, arrows, squares. `by: "coach"` is
on every event and means every move in `play` is the coach's, not the game's: the app draws a
coach line apart from the game's own moves. `position.ply` is a ply of the game the item
names (the app has the game; the console does not); `position.fen` is a position of the
coach's own. `play` continues from the position the board shows after `position`; a move that
is illegal there is the app's to refuse, because only the app holds the position.

Limits: FEN at most 100 characters and validated to the shape of a FEN (eight ranks of
eight, one king a side, side to move, castling rights, en passant square, two counters);
at most 40 UCI moves (`e2e4`, `e7e8q`; no null move); at most 16 arrows and 16 squares;
square names `a1`..`h8`; ply 0..999.
"""

from __future__ import annotations

import re
from typing import Any

UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
GAME_ID = re.compile(rf"^{UUID}(?:_(?:0|[1-9][0-9]{{0,2}}))?$")

SQUARE = re.compile(r"^[a-h][1-8]$")
UCI = re.compile(r"^([a-h][1-8])([a-h][1-8])[qrbn]?$")
ROLE_COLOUR = {"good": "G", "bad": "R", "idea": "B", "warn": "Y"}
CLEARS = ("all", "arrows", "squares")

MAX_FEN = 100
MAX_PLAY = 40
MAX_MARKS = 16
MAX_PLY = 999

_FEN_CASTLING = re.compile(r"^(-|K?Q?k?q?)$")
_FEN_EP = re.compile(r"^(-|[a-h][36])$")
_FEN_COUNT = re.compile(r"^(0|[1-9][0-9]{0,4})$")


class DrawError(ValueError):
    """An argument the board command refuses; the message is the sentence the model reads."""


def fen_ok(fen: Any) -> bool:
    """The shape of a FEN, not its legality: the rank layout, the king count and the six fields."""
    if not isinstance(fen, str) or not 1 <= len(fen) <= MAX_FEN or fen != fen.strip():
        return False
    parts = fen.split(" ")
    if len(parts) != 6:
        return False
    board, side, castling, ep, half, full = parts
    ranks = board.split("/")
    if len(ranks) != 8:
        return False
    for rank in ranks:
        width, prev_digit = 0, False
        for ch in rank:
            if ch in "12345678":
                if prev_digit:
                    return False
                width += int(ch)
                prev_digit = True
            elif ch in "pnbrqkPNBRQK":
                width += 1
                prev_digit = False
            else:
                return False
        if width != 8:
            return False
    if board.count("K") != 1 or board.count("k") != 1:
        return False
    if side not in ("w", "b") or not castling or not _FEN_CASTLING.match(castling) or not _FEN_EP.match(ep):
        return False
    return bool(_FEN_COUNT.match(half) and _FEN_COUNT.match(full) and int(full) >= 1)


def _role(v: Any, what: str) -> str:
    if not isinstance(v, str) or v not in ROLE_COLOUR:
        raise DrawError(f"{what}: role is one of " + ", ".join(ROLE_COLOUR))
    return v


def _only(d: dict, allowed: tuple[str, ...], what: str) -> None:
    extra = sorted(set(d) - set(allowed))
    if extra:
        raise DrawError(f"{what}: unknown field {extra[0]}")


def validate_draw(args: Any) -> dict:
    """The channel event for one `board_draw` call, or DrawError naming the first bad field."""
    if not isinstance(args, dict):
        raise DrawError("arguments must be an object")
    _only(args, ("clear", "position", "play", "arrows", "squares"), "board_draw")
    ev: dict = {"type": "draw", "by": "coach"}
    if args.get("clear") is not None:
        if args["clear"] not in CLEARS:
            raise DrawError("clear: one of " + ", ".join(CLEARS))
        ev["clear"] = args["clear"]
    pos = args.get("position")
    if pos is not None:
        if not isinstance(pos, dict) or len(pos) != 1 or not ("fen" in pos or "ply" in pos):
            raise DrawError("position: exactly one of {fen} or {ply}")
        if "fen" in pos:
            if not fen_ok(pos["fen"]):
                raise DrawError("position.fen: not a FEN (eight ranks, one king a side, six fields, at most 100 characters)")
            ev["position"] = {"fen": pos["fen"]}
        else:
            ply = pos["ply"]
            if isinstance(ply, bool) or not isinstance(ply, int) or not 0 <= ply <= MAX_PLY:
                raise DrawError(f"position.ply: an integer 0 to {MAX_PLY}")
            ev["position"] = {"ply": ply}
    play = args.get("play")
    if play is not None:
        if not isinstance(play, list) or not 1 <= len(play) <= MAX_PLAY:
            raise DrawError(f"play: 1 to {MAX_PLAY} UCI moves")
        for m in play:
            g = UCI.match(m) if isinstance(m, str) else None
            if not g or g.group(1) == g.group(2):
                raise DrawError("play: each move is UCI such as e2e4 or e7e8q")
        ev["play"] = list(play)
    arrows = args.get("arrows")
    if arrows is not None:
        if not isinstance(arrows, list) or not 1 <= len(arrows) <= MAX_MARKS:
            raise DrawError(f"arrows: 1 to {MAX_MARKS} of {{from, to, role}}")
        out = []
        for a in arrows:
            if not isinstance(a, dict):
                raise DrawError("arrows: each is {from, to, role}")
            _only(a, ("from", "to", "role"), "arrows")
            f, t = a.get("from"), a.get("to")
            if not (isinstance(f, str) and isinstance(t, str) and SQUARE.match(f) and SQUARE.match(t)) or f == t:
                raise DrawError("arrows: from and to are two different squares a1 to h8")
            out.append({"from": f, "to": t, "role": _role(a.get("role"), "arrows")})
        ev["arrows"] = out
    squares = args.get("squares")
    if squares is not None:
        if not isinstance(squares, list) or not 1 <= len(squares) <= MAX_MARKS:
            raise DrawError(f"squares: 1 to {MAX_MARKS} of {{square, role}}")
        out = []
        for s in squares:
            if not isinstance(s, dict):
                raise DrawError("squares: each is {square, role}")
            _only(s, ("square", "role"), "squares")
            sq = s.get("square")
            if not (isinstance(sq, str) and SQUARE.match(sq)):
                raise DrawError("squares: square is a1 to h8")
            out.append({"square": sq, "role": _role(s.get("role"), "squares")})
        ev["squares"] = out
    if len(ev) == 2:
        raise DrawError("name at least one of clear, position, play, arrows, squares")
    return ev
