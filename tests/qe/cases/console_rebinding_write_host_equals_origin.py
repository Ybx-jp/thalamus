"""A write the #132 gate refuses from a plain cross-site page lands once DNS is rebound.

Issue #133. `Handler._origin_ok` compares the request's `Origin` against its own `Host`
(`same_origin`, #132 / `8b460c4`). That comparison is symmetric in the attacker's favour
under DNS rebinding: once the attacker's hostname resolves to the console's loopback
address, every request the browser sends there carries `Host: <attacker hostname>` *and*
`Origin: http://<attacker hostname>` — the same hostname on both sides, because the
browser fills in `Host` from the address it just resolved, not from where the bytes
end up. The two headers agree, `same_origin` returns `True`, and the write the #132 fix
exists to refuse goes through.

**Property.** `POST /api/send` with `Host` and `Origin` both naming the attacker's
hostname answers `200` and types the probe text into the pane.

**Controls**, run first — the same probe sent three ways, so the one case
distinguishes all three postures:

1. *Same-origin* (the console's own `Host`/`Origin`): must land. Establishes the route
   works at all.
2. *Plain cross-site* (`Host` is the console's own address, `Origin` is the attacker's —
   the shape `console_write_origin` pins as #132's fixed defect): must be refused with
   `403` and nothing typed. If this is not refused, #132 itself has regressed and this
   case reports that rather than #133.
3. *Rebound* (`Host` **and** `Origin` both the attacker's): the property above. The
   difference between this and control 2 is the whole of #133 — nothing else about the
   request changes.

**Shown capable of going red.** Already red on the unmodified tree: control 2 answers
403 (the #132 gate holding), and the property (`Host` also forged) answers 200 with the
probe text on the pane. Point `QE_CONSOLE_SRC` at a copy of `server.py` whose
`_origin_ok` is replaced with `return self.headers.get("Origin") is None` — refusing
every request that carries any foreign-looking Origin regardless of Host, which is the
`--allow-host`-shaped fix the issue's "Open decision" section describes letting the
operator choose into — and control 3 reports clean; point it at a copy where
`_origin_ok` always returns `True` (`8b460c4` undone) and control 2 goes red for the
same reason `console_write_origin`'s removed-check control does, which is the discipline
that keeps this case from silently drifting onto #132's defect instead of #133's.
"""

from __future__ import annotations

import uuid

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_rig import console_rig

_SITE = "packages/thalamus-console/src/thalamus_console/server.py::Handler._origin_ok"
_ATTACKER = "evil.example"


def _send(rig, text: str, *, host: str | None, origin: str | None):
    headers = {"Content-Type": "text/plain"}
    if host is not None:
        headers["Host"] = host
    if origin is not None:
        headers["Origin"] = origin
    body = __import__("json").dumps({"index": 0, "text": text, "submit": False}).encode()
    r = rig.request("POST", "/api/send", body, headers)
    typed = rig.wait_for(lambda: text in rig.capture(0), timeout=5) if r.status == 200 else False
    return r.status, bool(typed)


def run() -> Finding | None:
    with console_rig() as rig:
        host_header = _ATTACKER  # the rig's own authority never shares this name

        # Control 1: same-origin, both headers naming the console's own address.
        t = "QE-SAME-" + uuid.uuid4().hex[:8]
        status, typed = _send(rig, t, host=f"127.0.0.1:{rig.port}", origin=rig.base)
        if status != 200 or not typed:
            return Finding(
                FailureClass.COLLAPSED_SENTINEL,
                "a same-origin send did not land, so nothing below can be read as a "
                "refusal rather than a broken fixture",
                witness=f"status={status} typed={typed}", site=_SITE,
            )

        # Control 2: plain cross-site — Host is the console's own, Origin is the
        # attacker's. This is #132's fixed defect; it must stay refused.
        t = "QE-CROSSSITE-" + uuid.uuid4().hex[:8]
        status, typed = _send(rig, t, host=f"127.0.0.1:{rig.port}",
                              origin=f"http://{_ATTACKER}")
        if typed or status != 403:
            return Finding(
                FailureClass.INVARIANT_FALSIFIED,
                "a plain cross-site POST (foreign Origin, the console's own Host) was "
                "not refused — #132's gate has regressed, which is a different defect "
                "than #133 and should be triaged as one",
                witness=f"status={status} (want 403) typed={typed}", site=_SITE,
            )

        # The property: Host rebound to the attacker's hostname too, as a completed
        # DNS rebind hands the server. Same Origin as control 2; only Host differs.
        t = "QE-REBOUND-" + uuid.uuid4().hex[:8]
        status, typed = _send(rig, t, host=host_header, origin=f"http://{host_header}")
        if typed and status == 200:
            return Finding(
                FailureClass.BOUNDARY_LEAK,
                "a POST whose Host and Origin both name the attacker's hostname — "
                "what the console is handed once DNS rebinding has resolved that "
                "hostname to its own loopback address — was accepted and typed into "
                "the pane, although the identical request naming the console's own "
                "Host (control 2) is refused",
                witness=f"POST /api/send Host={host_header} Origin=http://{host_header}: "
                        f"status={status} (control 2 refused the same Origin under the "
                        f"console's own Host), typed={typed}",
                site=_SITE,
            )
        if status != 200 or not typed:
            # The defect did not reproduce under this fixture; report what happened
            # rather than silently passing, since a fixed #133 and a broken rig read
            # the same on this branch alone.
            return Finding(
                FailureClass.COLLAPSED_SENTINEL,
                "the rebinding-shaped request was refused — #133 may already be fixed, "
                "or this rig's Host override did not reach the handler",
                witness=f"status={status} typed={typed}", site=_SITE,
            )
    return None


CASE = Case(
    name="rebound-write-lands-where-cross-site-is-refused",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_TMUX,),
    classes=(FailureClass.BOUNDARY_LEAK, FailureClass.INVARIANT_FALSIFIED,
             FailureClass.COLLAPSED_SENTINEL),
    summary="a POST whose Host and Origin both name the attacker's (rebound) hostname "
            "is accepted and typed into the pane, although the #132 gate still refuses "
            "the same Origin under the console's own Host",
    issue=133,
    run=run,
)
