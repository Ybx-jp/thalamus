"""A `Host` field the gate cannot read unambiguously must be refused, not resolved.

Issue #532. RFC 9112 §3.2: a server MUST answer `400` to a request with more than one
`Host` field line, or with a `Host` whose value is not a valid `uri-host [ ":" port ]`. The
console's `--allow-host` gate (`host_allowed`, issue #133) instead reads the first `Host`
line (`self.headers.get`) and parses the value as a URL authority (`_authority`), which
drops userinfo and anything after a `/`. On a console started with
`--allow-host console.qe-proxy.example`, all three of these are answered `200` with the
pane, as if they named the listed host:

- two `Host` lines, the listed name first and a foreign one second;
- `Host: evil.example@console.qe-proxy.example` (userinfo is not part of `uri-host`);
- `Host: console.qe-proxy.example/x` (a path is not part of it either).

A browser cannot send any of them — `Host` is a forbidden request header for `fetch`, and
a browser never puts userinfo or a path in it — so a DNS-rebinding page does not reach the
console this way; the two fixed #133 cases and
`host-gate-refuses-every-spelling-of-a-foreign-host` cover that path. What these reach is
a client or intermediary that resolves the same field differently from the console.

**Property.** On the gated console, each shape above is refused (`400`, or the gate's
`403`) and no reply carries the pane.

**Control.** The plain listed name answers `200` with the pane, so a refusal below is the
field's shape and not a console that refuses everything.
"""

from __future__ import annotations

import uuid

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_rig import console_rig
from .console_host_gate_hostile_shapes import _ALLOWED, _raw, _req

_SITE = "packages/thalamus-console/src/thalamus_console/server.py::host_allowed"


def run() -> Finding | None:
    a = _ALLOWED.encode()
    shapes = [
        ("listed Host line first, foreign second", [a, b"evil.example"]),
        ("userinfo before the listed name", [b"evil.example@" + a]),
        ("listed name followed by a path", [a + b"/x"]),
    ]
    with console_rig(extra_args=("--allow-host", _ALLOWED)) as rig:
        marker = "QE-HOSTAMBIG-" + uuid.uuid4().hex[:8]
        rig.tmux("send-keys", "-t", f"{rig.session}:0", marker, "Enter")
        mk = marker.encode()
        if not rig.wait_for(lambda: mk in _raw(rig.port, _req("GET", "/api/panes", [a]))[1],
                            timeout=5):
            return Finding(
                FailureClass.COLLAPSED_SENTINEL,
                "the listed name did not read the planted marker, so a refusal below "
                "could be a console refusing everything",
                witness=f"GET /api/panes Host={a!r}: marker absent after 5s", site=_SITE,
            )
        answered = []
        for label, hosts in shapes:
            status, body = _raw(rig.port, _req("GET", "/api/panes", hosts))
            if status not in (400, 403) or mk in body:
                answered.append(f"Host={hosts!r} ({label}): status={status}, "
                                f"pane={mk in body}")
        if answered:
            return Finding(
                FailureClass.INVARIANT_FALSIFIED,
                "with --allow-host set, a Host field RFC 9112 §3.2 requires a 400 for was "
                "answered as the listed host",
                witness="; ".join(answered), site=_SITE,
            )
    return None


CASE = Case(
    name="host-gate-answers-a-host-field-it-cannot-read-unambiguously",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_TMUX,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="with --allow-host set, a second Host line, userinfo or a path in Host is "
            "answered as the listed host instead of refused (RFC 9112 §3.2 requires 400)",
    issue=532,
    run=run,
)
