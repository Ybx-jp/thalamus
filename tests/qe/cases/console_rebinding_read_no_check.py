"""A DNS-rebound page's GET reaches the roster and pane text; `do_GET` checks nothing.

Issue #133. `Handler._origin_ok` — the gate `8b460c4` (#132) put in front of every POST —
guards `do_POST` only. `_route_get` calls it nowhere: there is no `Origin` check, no
`Host` check, no gate of any kind on a read. A page that reaches the console because its
hostname's DNS has been rebound to the console's loopback address is, after the rebind,
genuinely same-origin with it (the browser's own address bar and `Origin` header both
carry the attacker's hostname), so the page's own `fetch()` can read the reply — unlike
an ordinary cross-site GET, which a browser *sends* but whose response script cannot
read. `/api/panes` is driven here because it always has content a rig can plant without
a real model: live pane text, straight off the tmux capture, is exactly what "the roster"
in the issue's Impact section means.

**Property.** `GET /api/panes` carrying `Host: <attacker hostname>` and
`Origin: http://<attacker hostname>` — the header shape a rebound page's own `fetch`
sends — answers `200` with the window's live pane text, a marker planted in it included.

**Controls.**

1. *Parity with a legitimate request.* The identical request with neither header
   overridden — what the console's own page would send — gets the exact same `200` and
   the same marker. The point is not that the attacker's request succeeds; it is that it
   succeeds *identically* to a legitimate one, which is what "checks nothing" means as a
   behavioural claim rather than a reading of the source.
2. *The server is not rubber-stamping everything.* The same attacker `Host`/`Origin` pair
   against a path no route recognizes gets `404`, so the `200` above is this route
   answering, not every path answering.
3. *Structural.* `_route_get`'s source is parsed and walked for any reference to
   `_origin_ok` or `same_origin`; zero is the expectation these controls support — a gate
   introduced under either name would be found, and a reader fixing this issue is told
   where the read path's gate would have to go.

**Shown capable of going red is not applicable the way it is for `console_write_origin`**:
there is no "remove the check" mutation to run, because there is no check to remove. The
behavioural probe already demonstrates the defect on the unmodified tree — that *is* the
red state this case pins. A fix adds a check: the structural control then finds a
reference to `_origin_ok`/`same_origin` in `_route_get` and this case's third assertion is
what goes red first, naming the gap between "a reference exists" and "the behavioural
probe now refuses the rebinding shape" for whoever lands the fix to close.

Not run in a real browser or against real DNS: this is the server-side half of #133,
which needs neither — the forged `Host` is the whole of what a completed rebind hands
the server, and `Handler` cannot tell it from the real thing. The browser half (can a
rebound page's own script actually read what a real console answers) is measured
separately, in a VM, against a headless browser.
"""

from __future__ import annotations

import ast
import uuid

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_rig import console_rig, CONSOLE_PKG

_SITE = "packages/thalamus-console/src/thalamus_console/server.py::Handler._route_get"
_ATTACKER = "evil.example"


def _route_get_ast() -> ast.FunctionDef | None:
    tree = ast.parse((CONSOLE_PKG / "server.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "Handler":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "_route_get":
                    return item
    return None


def run() -> Finding | None:
    with console_rig() as rig:
        marker = "QE-REBIND-" + uuid.uuid4().hex[:8]
        rig.tmux("send-keys", "-t", f"{rig.session}:0", marker, "Enter")
        seen = rig.wait_for(lambda: marker in rig.get("/api/panes").json()
                            ["windows"][0]["lines"], timeout=5)
        if not seen:
            return Finding(
                FailureClass.COLLAPSED_SENTINEL,
                "the planted marker never reached /api/panes over a same-origin "
                "request, so a rebound request answering it would prove nothing",
                witness=f"marker {marker!r} absent from window 0 after 5s",
                site=_SITE,
            )

        # CONTROL 2, run before the property: the same attacker Host/Origin pair must
        # not make an unknown path answer too, or the property's 200 would be the
        # server answering everything rather than this route in particular.
        unknown = rig.get("/api/does-not-exist",
                           headers={"Host": _ATTACKER, "Origin": f"http://{_ATTACKER}"})
        if unknown.status != 404:
            return Finding(
                FailureClass.COLLAPSED_SENTINEL,
                "an unrecognized path answered something other than 404 under the "
                "attacker's Host/Origin, so this rig cannot tell a working route from "
                "a server that answers every request the same way",
                witness=f"GET /api/does-not-exist Host={_ATTACKER}: "
                        f"status={unknown.status}",
                site=_SITE,
            )

        # The property. A completed DNS rebind hands the console exactly this: a
        # request whose Host and Origin both name the hostname the browser's address
        # bar shows, which is the attacker's, while the socket it arrived on is the
        # console's own loopback listener.
        rebound = rig.get("/api/panes",
                           headers={"Host": _ATTACKER, "Origin": f"http://{_ATTACKER}"})
        rebound_body = rebound.json() if rebound.status == 200 else None
        rebound_has_marker = bool(
            rebound_body and marker in rebound_body["windows"][0]["lines"])

        # CONTROL 1: the identical request, legitimate Host/Origin, must answer the
        # same way — the claim is that the rebound request is treated identically to a
        # real one, not merely that it is also accepted.
        legit = rig.get("/api/panes")
        legit_body = legit.json()
        legit_has_marker = marker in legit_body["windows"][0]["lines"]
        if not legit_has_marker:
            return Finding(
                FailureClass.COLLAPSED_SENTINEL,
                "the console's own same-origin request no longer carries the marker, "
                "so parity with the rebound request cannot be read off this run",
                witness=f"legit GET /api/panes: status={legit.status}",
                site=_SITE,
            )

        if rebound.status != legit.status or rebound_has_marker != legit_has_marker:
            # A fix narrower than closing the hole entirely — refusing only the
            # rebinding shape while still answering plain requests — would show up
            # here as a genuine difference, which is the outcome a fix should produce
            # and this case does not call a defect.
            pass
        elif rebound.status == 200 and rebound_has_marker:
            node = _route_get_ast()
            gated = bool(node and any(
                isinstance(n, ast.Attribute) and n.attr in ("_origin_ok", "same_origin")
                for n in ast.walk(node)))
            if not gated:
                return Finding(
                    FailureClass.BOUNDARY_LEAK,
                    "a GET carrying an attacker-controlled Host and matching Origin — "
                    "what a completed DNS rebind hands the server — reads the live "
                    "pane text identically to a same-origin request, and _route_get "
                    "makes no reference to _origin_ok or same_origin anywhere",
                    witness=f"GET /api/panes Host={_ATTACKER} Origin=http://{_ATTACKER}: "
                            f"status={rebound.status}, marker present={rebound_has_marker}; "
                            f"_route_get references _origin_ok/same_origin: {gated}",
                    site=_SITE,
                )
    return None


CASE = Case(
    name="rebound-get-reaches-pane-text-unchecked",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_TMUX,),
    classes=(FailureClass.BOUNDARY_LEAK, FailureClass.COLLAPSED_SENTINEL),
    summary="a GET carrying an attacker Host and matching Origin — what a completed DNS "
            "rebind hands the server — reads live pane text exactly as a same-origin "
            "request would, because _route_get checks neither header",
    issue=133,
    run=run,
)
