"""Board items the source drives: the operator's taps on an item's card, and the source's own
calls back into the console for that item's sessions.

A widget of kind `items` lists rows the jobs source serves, each `{item, card}`, and every word
a card says about its item is the source's. A tap on one of its actions is

    POST /api/board/items/<kind>/<id>/do {action, scope?, text?}  ->  POST board/items/{kind}/{id}/do

and the source answers the new card. `card` and `view/<action>` are read the same way. The
console knows no kind and no action: it checks shapes, relays, and keeps one fact of its own,
the tap record:

    taps/<kind>/<id>.json   {tapped_ms, action}     (0600, under the board directory)

The source may then drive that item's sessions through the console (`source_handle`, routes
under `/api/items/<kind>/<id>/sessions`), authenticated with the bearer token the console
already sends it, and only while the item's last tap is under TAP_TTL_S old. Only a tap renews
it; the source's own calls never do. So whatever runs a source's workflow reaches only items
the operator acted on, and every session it touches traces to a tap.

What the tap record is not: a lock against this box. The console has no authentication of its
own (`server.Handler._origin_ok` lets a request with no Origin through), so a local process that
can POST a tap can also post one here.
"""

from __future__ import annotations

import hmac
import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

from thalamus_console import board_sessions as bs
from thalamus_console.board_sessions import Host, Refused

DO_ACTION = re.compile(r"^[a-z][a-z0-9_-]{0,30}(:[0-9]{1,2})?$")
VIEW_ACTION = re.compile(r"^[a-z][a-z0-9_-]{0,30}$")
TAP_TTL_S = 7 * 86400
MAX_TEXT = bs.MAX_SAY
MAX_VIEW = 200_000
MAX_URL = 2048


# ------------------------------------------------------------------ the tap record


def tap_path(kind: str, ident: str) -> Path:
    bs._item_path(kind, ident)
    return bs.board_dir() / "taps" / kind / f"{ident}.json"


def record_tap(host: Host, kind: str, ident: str, action: str) -> None:
    path = tap_path(kind, ident)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"tapped_ms": int(host.now() * 1000), "action": action}, f)
    os.replace(tmp, path)


def tap_fresh(host: Host, kind: str, ident: str) -> bool:
    rec = bs._read_json(tap_path(kind, ident))
    if not isinstance(rec, dict) or not isinstance(rec.get("tapped_ms"), int):
        return False
    return host.now() * 1000 - rec["tapped_ms"] < TAP_TTL_S * 1000


# ------------------------------------------------------------------ the operator's side


def _source_error(status: int, out: Any, fallback: str) -> Refused:
    msg = (out.get("error") if isinstance(out, dict) else None) or fallback
    return Refused(400 if status == 400 else 409 if status in (403, 409) else 404 if status == 404 else 502, str(msg))


def do(host: Host, kind: str, ident: str, body: dict) -> dict:
    """One tap on an item's card: recorded, then relayed; the source answers the new card."""
    bs._item_path(kind, ident)
    action = body.get("action")
    if not isinstance(action, str) or not DO_ACTION.match(action):
        raise Refused(400, "action required")
    out: dict = {"action": action}
    scope = body.get("scope")
    if scope is not None:
        if not isinstance(scope, str) or scope not in host.known_scopes():
            raise Refused(400, "unknown scope")
        out["scope"] = scope
    if body.get("text") is not None:
        out["text"] = bs._clean_text(body.get("text"), MAX_TEXT)
    record_tap(host, kind, ident, action)
    status, card = host.source("POST", f"board/items/{kind}/{ident}/do", body=out, timeout=60)
    if status != 200 or not isinstance(card, dict):
        raise _source_error(status, card, "the jobs source did not take that action")
    return card


def card(host: Host, kind: str, ident: str) -> dict:
    bs._item_path(kind, ident)
    status, out = host.source("GET", f"board/items/{kind}/{ident}/card")
    if status != 200 or not isinstance(out, dict):
        raise _source_error(status, out, "the jobs source has no card for that item")
    return out


def view(host: Host, kind: str, ident: str, action: str) -> dict:
    """What an action with `show: "text"` opens: an https link, or text (at most MAX_VIEW characters)."""
    bs._item_path(kind, ident)
    if not VIEW_ACTION.match(action or ""):
        raise Refused(400, "bad action")
    status, out = host.source("GET", f"board/items/{kind}/{ident}/view/{action}")
    if status != 200 or not isinstance(out, dict):
        raise _source_error(status, out, "the jobs source has nothing to show for that")
    url = out.get("url")
    if isinstance(url, str):
        if len(url) > MAX_URL or not re.match(r"^https://[^\s]+$", url):
            raise Refused(502, "the jobs source answered a link that is not https")
        return {"url": url}
    text = out.get("text")
    if isinstance(text, str):
        return {"text": text[-MAX_VIEW:]}
    raise Refused(502, "the jobs source answered neither a link nor text")


def where(host: Host, binding: str, kind: str = "", ident: str = "") -> dict:
    """Where a binding's session is now, for the card's Watch: its session id while it has one.
    With `kind` and `ident`, only when the binding was started for that item, so an app that
    asks about one of its own items cannot reach a session started for another's."""
    rec = bs.get_binding(binding)
    if kind or ident:
        item = rec.get("item") or {}
        if item.get("kind") != kind or item.get("id") != ident:
            raise Refused(404, "no such board session for that item")
    st = bs.resolve(host, rec)
    return {"live": st["live"], "session_id": st["session_id"] or None}


# ------------------------------------------------------------------ the source's side


def _authorized(header: str, token: str) -> bool:
    got = header[len("Bearer "):] if header.startswith("Bearer ") else ""
    return bool(token) and hmac.compare_digest(got.encode(), token.encode())


def refusals(binding_rec: dict, since: str = "") -> list[dict]:
    """The guard blocks any of the binding's sessions hit after `since` (an ISO time), oldest first."""
    d = Path(os.environ.get("THALAMUS_GUARDS_DIR") or Path.home() / ".thalamus" / "guards")
    ids = set(binding_rec.get("session_ids") or [])
    out = []
    if not ids:
        return out
    for month in sorted(d.glob("*.jsonl"))[-2:]:
        try:
            lines = month.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            if '"block"' not in line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if (isinstance(row, dict) and row.get("verdict") == "block" and row.get("session_id") in ids
                    and str(row.get("ts", "")) > since):
                out.append({k: row.get(k) for k in ("ts", "tool", "path", "pattern", "session_id")})
    return out


def _status(host: Host, rec: dict, since: str) -> dict:
    st = bs.resolve(host, rec)
    if st["session_id"] and st["session_id"] not in rec.setdefault("session_ids", []):
        rec["session_ids"].append(st["session_id"])
        bs.save_binding(rec)
    waiting_text = host.waiting_text(st["window"]["index"]) if st["live"] and st["waiting"] and host.waiting_text else ""
    return {"binding": rec["binding"], "role": rec.get("role") or "", "live": st["live"],
            "working": st["working"], "waiting": st["waiting"], "waiting_text": waiting_text,
            "ended": rec.get("closed_ms") is not None or (not st["live"] and bool(rec.get("session_ids"))),
            "session_ids": list(rec.get("session_ids") or []), "refusals": refusals(rec, since)}


def _own(kind: str, ident: str, binding: str) -> dict:
    rec = bs.get_binding(binding)
    if rec.get("item") != {"kind": kind, "id": ident}:
        raise Refused(404, "no such session for that item")
    return rec


_SRC = re.compile(r"/api/items/([a-z][a-z0-9-]{0,40})/([A-Za-z0-9_-]{1,64})/sessions(?:/(bs-[0-9a-f]{12})(?:/(say|close))?)?")


def source_handles(path: str) -> bool:
    return path.startswith("/api/items/")


def source_handle(method: str, path: str, query: str, body: dict, auth: str, token: str, host: Host) -> tuple[int, Any]:
    """The source's calls for one item's sessions. 401 when the token is wrong or the item's tap has lapsed."""
    try:
        m = _SRC.fullmatch(path)
        if not m:
            return 404, {"error": "not found"}
        if not _authorized(auth, token):
            return 401, {"error": "the jobs source's token is required"}
        kind, ident, binding, verb = m.groups()
        if not tap_fresh(host, kind, ident):
            return 401, {"error": "no tap on that item in the last 7 days"}
        if method == "POST" and not binding:
            role = body.get("role", "")
            if not isinstance(role, str) or (role and not bs.ROLE.match(role)):
                raise Refused(400, "bad role")
            block = bs.fetch_item(host, kind, ident, "board", role)
            return 200, bs.start(host, block, "source", None, role=role)
        if method == "GET" and binding and not verb:
            since = (parse_qs(query).get("since") or [""])[0]
            return 200, _status(host, _own(kind, ident, binding), since)
        if method == "POST" and verb == "say":
            _own(kind, ident, binding)
            return 200, bs.say(host, binding, body.get("text"))
        if method == "POST" and verb == "close":
            rec = _own(kind, ident, binding)
            st = bs.resolve(host, rec)
            if st["live"]:
                host.close(st["window"]["index"])
            if rec.get("closed_ms") is None:
                rec["closed_ms"] = int(host.now() * 1000)
                bs.save_binding(rec)
            return 200, {"ok": True}
        return 404, {"error": "not found"}
    except Refused as e:
        return e.status, {"error": e.message}
