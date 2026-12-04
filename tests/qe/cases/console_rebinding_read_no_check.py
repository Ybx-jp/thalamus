"""With `--allow-host` set, a DNS-rebound page's GET is refused before any route runs.

Issue #133, fixed; this case is its regression guard. A page whose hostname's DNS has been
rebound to the console's loopback address is same-origin with the console from the
browser's point of view: its own `fetch()` can read the reply, and both `Host` and `Origin`
carry the attacker's hostname. The only thing the server can tell it apart by is `Host`.
`--allow-host NAME` (`Config.allowed_hosts`) lists the names the console answers to;
`Handler.do_GET` checks `_host_ok` before `_route_get` and answers `403` to any other name.
A request addressed to an IP literal, `localhost` or `*.localhost` is always answered, and
an empty list checks nothing — the gate is opt-in.

`/api/panes` is driven because it carries content a rig can plant without a model: live
pane text, straight off the tmux capture.

**Property.** With `--allow-host` naming a proxied hostname, `GET` carrying
`Host: <attacker hostname>` and `Origin: http://<attacker hostname>` — what a rebound
page's own `fetch` sends — answers `403` with the gate's refusal on every path tried
(`/api/panes`, `/`, an unknown path), and no answer carries the planted marker.

**Controls.**

1. *The probe sees a leak when there is one.* Against a console with no `--allow-host`
   (the default), the identical rebound request answers `200` with the marker. If the
   default ever starts refusing, this control reports a collapsed sentinel: the gate-on
   half would then no longer show the gate doing the refusing, and both halves need
   restating together.
2. *The gate answers the names it should.* On the gated console, the listed hostname (with
   and without the console's port) and the console's own `127.0.0.1` address read the
   marker — so the `403`s are the gate distinguishing hosts, not a console that refuses
   everything.
3. *Structural.* `do_GET` refers to `_host_ok` before it calls `_route_get`, so a route
   added later is behind the gate without anyone having to remember it.

**Shown capable of going red.** Point `QE_CONSOLE_SRC` at a copy of the console whose
`Handler._host_ok` returns `True` and the property reports `boundary-leak` with the marker
read through `Host: evil.example`. A copy that moves the check out of `do_GET` into the top
of `_route_get` still refuses every path probed and reports `gate-ordering`: the structural
control is what notices a gate that is no longer ahead of every GET route.

Not run in a real browser or against real DNS: the forged `Host` is the whole of what a
completed rebind hands the server. The browser half is measured in a VM against headless
Chromium and Firefox, with and without `--allow-host`.
"""

from __future__ import annotations

import ast
import uuid

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_rig import console_rig, CONSOLE_PKG

_SITE = "packages/thalamus-console/src/thalamus_console/server.py::Handler.do_GET"
_ATTACKER = "evil.example"
_ALLOWED = "console.qe-proxy.example"
_REBOUND = {"Host": _ATTACKER, "Origin": f"http://{_ATTACKER}"}


def _do_get_ast() -> ast.FunctionDef | None:
    tree = ast.parse((CONSOLE_PKG / "server.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "Handler":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "do_GET":
                    return item
    return None


def _gate_precedes_routing(node: ast.FunctionDef | None) -> bool:
    """Does `do_GET` reach `_host_ok` before (in source order) it calls `_route_get`?"""
    if node is None:
        return False
    gate = [n.lineno for n in ast.walk(node)
            if isinstance(n, ast.Attribute) and n.attr == "_host_ok"]
    route = [n.lineno for n in ast.walk(node)
             if isinstance(n, ast.Attribute) and n.attr == "_route_get"]
    return bool(gate) and (not route or min(gate) < min(route))


def _plant(rig) -> str | None:
    marker = "QE-REBIND-" + uuid.uuid4().hex[:8]
    rig.tmux("send-keys", "-t", f"{rig.session}:0", marker, "Enter")
    # The rig's own requests go to 127.0.0.1, which the gate always answers.
    seen = rig.wait_for(lambda: marker in rig.get("/api/panes").json()
                        ["windows"][0]["lines"], timeout=5)
    return marker if seen else None


def _reads_marker(reply, marker: str) -> bool:
    return reply.status == 200 and marker in reply.body.decode("utf-8", "replace")


def run() -> Finding | None:
    # CONTROL 1: the default console, gate off, must still answer the rebound read —
    # otherwise the gated half below cannot be told from a probe that never leaks.
    with console_rig() as rig:
        marker = _plant(rig)
        if marker is None:
            return Finding(
                FailureClass.COLLAPSED_SENTINEL,
                "the planted marker never reached /api/panes on the default console, so "
                "nothing below could show a read",
                witness="marker absent from window 0 after 5s (no --allow-host)",
                site=_SITE,
            )
        open_read = rig.get("/api/panes", headers=_REBOUND)
        if not _reads_marker(open_read, marker):
            return Finding(
                FailureClass.COLLAPSED_SENTINEL,
                "with no --allow-host the rebound GET no longer reads the pane, so the "
                "gated console's refusals below cannot be credited to the gate; if the "
                "default changed on purpose, restate both halves of this case",
                witness=f"GET /api/panes Host={_ATTACKER} (no --allow-host): "
                        f"status={open_read.status}",
                site=_SITE,
            )

    with console_rig(extra_args=("--allow-host", _ALLOWED)) as rig:
        marker = _plant(rig)
        if marker is None:
            return Finding(
                FailureClass.COLLAPSED_SENTINEL,
                "the planted marker never reached /api/panes over 127.0.0.1 on the gated "
                "console — either the IP-literal allowance is gone or the rig is broken",
                witness=f"marker absent from window 0 after 5s (--allow-host {_ALLOWED})",
                site=_SITE,
            )

        # CONTROL 2: the names the gate must answer.
        for host in (_ALLOWED, f"{_ALLOWED}:{rig.port}", f"127.0.0.1:{rig.port}"):
            r = rig.get("/api/panes", headers={"Host": host})
            if not _reads_marker(r, marker):
                return Finding(
                    FailureClass.COLLAPSED_SENTINEL,
                    "the gated console did not answer a name it must answer, so its "
                    "refusals of the attacker's name prove nothing about the gate",
                    witness=f"GET /api/panes Host={host} (--allow-host {_ALLOWED}): "
                            f"status={r.status}",
                    site=_SITE,
                )

        # The property.
        for path in ("/api/panes", "/", "/api/does-not-exist"):
            r = rig.get(path, headers=_REBOUND)
            body = r.body.decode("utf-8", "replace")
            if r.status != 403 or "--allow-host" not in body or marker in body:
                return Finding(
                    FailureClass.BOUNDARY_LEAK,
                    "with --allow-host set, a GET carrying the attacker's Host and "
                    "matching Origin — what a completed DNS rebind hands the server — was "
                    "not refused by the Host gate",
                    witness=f"GET {path} Host={_ATTACKER} Origin=http://{_ATTACKER} "
                            f"(--allow-host {_ALLOWED}): status={r.status}, "
                            f"gate refusal={'--allow-host' in body}, "
                            f"marker present={marker in body}",
                    site=_SITE,
                )

    # CONTROL 3: structural.
    if not _gate_precedes_routing(_do_get_ast()):
        return Finding(
            FailureClass.GATE_ORDERING,
            "do_GET does not reach _host_ok before it calls _route_get, so a GET route "
            "can answer before the Host gate has run",
            witness="Handler.do_GET: _host_ok absent or after _route_get",
            site=_SITE,
        )
    return None


CASE = Case(
    name="rebound-get-reaches-pane-text-unchecked",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_TMUX,),
    classes=(FailureClass.BOUNDARY_LEAK, FailureClass.GATE_ORDERING,
             FailureClass.COLLAPSED_SENTINEL),
    summary="with --allow-host set, a GET carrying an attacker Host and matching Origin — "
            "what a completed DNS rebind hands the server — is refused by the Host gate "
            "before any route answers",
    issue=133,
    fixed=True,
    run=run,
)
