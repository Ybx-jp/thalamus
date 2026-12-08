"""A tap on an item card is recorded by the console and goes nowhere else.

Contract: docs/console.md and docs/console-jobs-source.md. `POST /api/board/items/<kind>/<id>/do`
writes the tap record (`board/taps/<kind>/<id>.json`) and then relays to the source. The record is
what lets the source call back into the item's sessions for seven days, so a `do` that reaches the
source by another route is a tap with no record, and a source holding no record is refused (401)
when it calls back. The generic `/api/jobs/` proxy therefore refuses a `do`.

- `board-items-do-never-goes-through-the-jobs-proxy`: a POST to `/api/jobs/board/items/<k>/<i>/do`
  in every spelling a router that does not resolve dot segments would take as the tap (trailing slash, a query) reaches the
  source as no `do`, writes no tap record, and leaves the source's calls back refused; the same
  tap through `/api/board/items/.../do` writes the record and reaches the source once (control).
- `board-items-do-records-the-tap-0600-and-refuses-before-relaying`: a tap is recorded `0600` with an integer time, a tap the console refuses reaches the source not at all, and the record is `0600`.
"""

from __future__ import annotations

import json
import re
import stat

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._board_rig import absent, items_rig

SITE = "packages/thalamus-console/src/thalamus_console/server.py Handler.do_POST (/api/jobs/ branch)"


def _short(v, n: int = 300) -> str:
    return re.sub(r"\s+", " ", str(v))[:n]


def _literal(r) -> list:
    """The source's `do` requests spelled the way a router that resolves no dot segment takes them."""
    return [q for q in r.source.dos()
            if re.search(r"board/items/[^/]+/[^/.][^/]*/do/?$", q.path.split("?")[0])
            and "/./" not in q.path and not q.path.rstrip("/").endswith("/.")]


def never_through_the_proxy() -> Finding | None:
    with items_rig() as r:
        rig = r.rig
        r.block("p1")
        spellings = ("/api/jobs/board/items/qe-item/p1/do", "/api/jobs/board/items/qe-item/p1/do/",
                     "/api/jobs/board/items/qe-item/p1/do?x=1", "/api/jobs/board/items/qe-item/p1/do/?x=1",
                     "/api/jobs/board/items/qe-item/p1/./do", "/api/jobs/board/items/qe-item/./p1/do",
                     "/api/jobs/board/./items/qe-item/p1/do", "/api/jobs/board/items/qe-item/p1/do/.")
        for path in spellings:
            got = rig.post(path, {"action": "send"}, origin=rig.base)
            if got.status >= 500:
                return Finding(FailureClass.FAILED_OPEN, "the proxy answered a `do` with a server error",
                               witness=f"POST {path} -> {got.status} {_short(got.body)}", site=SITE)
        for path in spellings:
            rig.request("GET", path)
        sent = _literal(r)
        if sent:
            return Finding(FailureClass.GATE_ORDERING,
                           "a tap reached the source through the generic proxy, with no tap record behind it",
                           witness="; ".join(f"{q.method} {q.path}" for q in sent) + f"; tap record exists={r.tap_file('p1').exists()}",
                           site=SITE)
        if r.tap_file("p1").exists():
            return Finding(FailureClass.INVARIANT_FALSIFIED, "a proxied `do` wrote a tap record", witness="", site=SITE)
        # the source can call back only for a tapped item: the item is still closed to it
        if (g := r.sessions("p1", body={"role": "r"})).status != 401:
            return Finding(FailureClass.FAILED_OPEN, "an item never tapped through the console is open to the source",
                           witness=f"{g.status} {_short(g.body)}", site=SITE)
        # control: the console's own route is the tap, and it is seen at the source
        got = r.tap("p1")
        if got.status == 404 and not _literal(r):
            return absent(SITE, "POST /api/board/items/<kind>/<id>/do -> 404")
        if got.status != 200 or len(_literal(r)) != 1 or not r.tap_file("p1").exists():
            return Finding(FailureClass.COLLAPSED_SENTINEL,
                           "control: a tap through the board route was not recorded and relayed once",
                           witness=f"{got.status} source dos={len(_literal(r))} record={r.tap_file('p1').exists()}",
                           site=SITE)
    return None


def records_before_relaying() -> Finding | None:
    with items_rig() as r:
        rig = r.rig
        r.block("q1")
        got = r.tap("q1")
        if got.status == 404:
            return absent(SITE, "POST /api/board/items/<kind>/<id>/do -> 404")
        if got.status != 200 or not r.tap_file("q1").exists():
            return Finding(FailureClass.COLLAPSED_SENTINEL, "control: the tap was not recorded",
                           witness=f"{got.status} {_short(got.body)}", site=SITE)
        mode = stat.S_IMODE(r.tap_file("q1").stat().st_mode)
        if mode & 0o077:
            return Finding(FailureClass.BOUNDARY_LEAK, "the tap record is readable by others",
                           witness=oct(mode), site=SITE)
        rec = json.loads(r.tap_file("q1").read_text())
        if not isinstance(rec.get("tapped_ms"), int):
            return Finding(FailureClass.INVARIANT_FALSIFIED, "the tap record carries no integer time", witness=str(rec), site=SITE)
        n0 = len(r.source.requests)
        for body in ({"action": "Send"}, {"action": "send", "scope": "../x"}, {"action": "send", "text": 5}, {}):
            r.rig.post("/api/board/items/qe-item/q2/do", body, origin=rig.base)
        reached = [q for q in r.source.requests[n0:] if q.method == "POST"]
        if reached or r.tap_file("q2").exists():
            return Finding(FailureClass.INVARIANT_FALSIFIED, "a tap the console refuses reached the source or was recorded",
                           witness=f"source posts={len(reached)} record={r.tap_file('q2').exists()}", site=SITE)
    return None


_CLS = (FailureClass.FAILED_OPEN, FailureClass.GATE_ORDERING, FailureClass.BOUNDARY_LEAK,
        FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL, FailureClass.UNENFORCED_SIGNAL)

CASES = (
    Case(name="board-items-do-never-goes-through-the-jobs-proxy", tier=Tier.FAST, substrate=(Substrate.NEEDS_TMUX,),
         classes=_CLS, run=never_through_the_proxy,
         summary="a `do` sent through /api/jobs/ in any spelling the proxy admits reaches the source as no tap, "
                 "writes no record and leaves the item closed to the source's calls back"),
    Case(name="board-items-do-records-the-tap-0600-and-refuses-before-relaying", tier=Tier.FAST,
         substrate=(Substrate.NEEDS_TMUX,), classes=_CLS, run=records_before_relaying,
         summary="a tap writes a 0600 record with an integer time; a tap the console refuses reaches the source "
                 "not at all and writes nothing"),
)
