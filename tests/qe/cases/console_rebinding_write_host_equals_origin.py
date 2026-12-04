"""With `--allow-host` set, a write from a DNS-rebound page is refused and types nothing.

Issue #133, fixed; this case is its regression guard. `Handler._origin_ok` (#132) compares
the request's `Origin` with its own `Host`. Under DNS rebinding the two agree — the browser
fills in `Host` from the attacker's hostname it just resolved and `Origin` from the same
navigation — so the Origin gate alone passes the write. `--allow-host NAME`
(`Config.allowed_hosts`) is what refuses it: `Handler.do_POST` checks `_host_ok` before any
route and answers `403` to a `Host` the operator did not list. The gate is opt-in; with no
`--allow-host` the console checks no `Host`.

**Property.** With `--allow-host` naming a proxied hostname, `POST /api/send` with `Host`
and `Origin` both naming the attacker's hostname answers `403` with the Host gate's
refusal, and nothing is typed into the pane.

**Controls**, each the same probe sent another way:

1. *The probe sees a leak when there is one.* On a console with no `--allow-host`, the
   rebound write answers `200` and lands in the pane. If the default ever starts refusing,
   this reports a collapsed sentinel and both halves of the case need restating together.
2. *#132 still holds, on both consoles.* `Host` the console's own address, `Origin` the
   attacker's: `403`, nothing typed. If not, #132 itself has regressed and the case reports
   that rather than #133.
3. *The gate answers the names it should.* On the gated console, a same-origin write over
   `127.0.0.1` and one addressed to the listed hostname (with its matching `Origin`) both
   land, so the property's refusal is the gate telling hosts apart.

**Shown capable of going red.** Point `QE_CONSOLE_SRC` at a copy of the console whose
`Handler._host_ok` returns `True`: the property reports `boundary-leak` with the rebound
text in the pane, while control 2 still passes, because the Origin gate alone does not
refuse this shape. A copy whose `_origin_ok` always returns `True` (#132 undone) reports
control 2 as `invariant-falsified` on the default console, before the gated half runs.
"""

from __future__ import annotations

import json
import uuid

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_rig import console_rig

_SITE = "packages/thalamus-console/src/thalamus_console/server.py::Handler.do_POST"
_ATTACKER = "evil.example"
_ALLOWED = "console.qe-proxy.example"


def _send(rig, text: str, *, host: str, origin: str):
    headers = {"Content-Type": "text/plain", "Host": host, "Origin": origin}
    body = json.dumps({"index": 0, "text": text, "submit": False}).encode()
    r = rig.request("POST", "/api/send", body, headers)
    typed = rig.wait_for(lambda: text in rig.capture(0), timeout=5) if r.status == 200 else False
    if r.status != 200:
        # A refused write must stay refused: give a late keystroke the same window to show.
        typed = rig.wait_for(lambda: text in rig.capture(0), timeout=1)
    return r.status, bool(typed), r.body.decode("utf-8", "replace")


def _cross_site_refused(rig) -> Finding | None:
    t = "QE-CROSSSITE-" + uuid.uuid4().hex[:8]
    status, typed, _ = _send(rig, t, host=f"127.0.0.1:{rig.port}",
                             origin=f"http://{_ATTACKER}")
    if typed or status != 403:
        return Finding(
            FailureClass.INVARIANT_FALSIFIED,
            "a plain cross-site POST (foreign Origin, the console's own Host) was not "
            "refused — #132's gate has regressed, which is a different defect than #133",
            witness=f"status={status} (want 403) typed={typed}",
            site="packages/thalamus-console/src/thalamus_console/server.py::Handler._origin_ok",
        )
    return None


def run() -> Finding | None:
    rebound = {"host": _ATTACKER, "origin": f"http://{_ATTACKER}"}

    with console_rig() as rig:
        if (f := _cross_site_refused(rig)) is not None:
            return f
        # CONTROL 1: the default console still takes the rebound write.
        t = "QE-OPEN-" + uuid.uuid4().hex[:8]
        status, typed, _ = _send(rig, t, **rebound)
        if status != 200 or not typed:
            return Finding(
                FailureClass.COLLAPSED_SENTINEL,
                "with no --allow-host the rebound write no longer lands, so the gated "
                "console's refusal below cannot be credited to the gate; if the default "
                "changed on purpose, restate both halves of this case",
                witness=f"POST /api/send Host={_ATTACKER} (no --allow-host): "
                        f"status={status} typed={typed}",
                site=_SITE,
            )

    with console_rig(extra_args=("--allow-host", _ALLOWED)) as rig:
        # CONTROL 3: the names the gate must answer.
        for host, origin in ((f"127.0.0.1:{rig.port}", rig.base),
                             (_ALLOWED, f"https://{_ALLOWED}")):
            t = "QE-SAME-" + uuid.uuid4().hex[:8]
            status, typed, _ = _send(rig, t, host=host, origin=origin)
            if status != 200 or not typed:
                return Finding(
                    FailureClass.COLLAPSED_SENTINEL,
                    "the gated console refused a write addressed to a name it must "
                    "answer, so its refusal of the attacker's name proves nothing",
                    witness=f"POST /api/send Host={host} Origin={origin} "
                            f"(--allow-host {_ALLOWED}): status={status} typed={typed}",
                    site=_SITE,
                )
        if (f := _cross_site_refused(rig)) is not None:
            return f

        # The property.
        t = "QE-REBOUND-" + uuid.uuid4().hex[:8]
        status, typed, body = _send(rig, t, **rebound)
        if typed or status != 403 or "--allow-host" not in body:
            return Finding(
                FailureClass.BOUNDARY_LEAK,
                "with --allow-host set, a POST whose Host and Origin both name the "
                "attacker's hostname — what a completed DNS rebind hands the server — was "
                "not refused by the Host gate",
                witness=f"POST /api/send Host={_ATTACKER} Origin=http://{_ATTACKER} "
                        f"(--allow-host {_ALLOWED}): status={status}, "
                        f"gate refusal={'--allow-host' in body}, typed={typed}",
                site=_SITE,
            )
    return None


CASE = Case(
    name="rebound-write-lands-where-cross-site-is-refused",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_TMUX,),
    classes=(FailureClass.BOUNDARY_LEAK, FailureClass.INVARIANT_FALSIFIED,
             FailureClass.COLLAPSED_SENTINEL),
    summary="with --allow-host set, a POST whose Host and Origin both name the attacker's "
            "(rebound) hostname is refused by the Host gate and types nothing",
    issue=133,
    fixed=True,
    run=run,
)
