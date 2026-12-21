"""`writer.probe_socket` answers a reason, never an exception, for any graph URL.

Its docstring promises "`None` when something is listening; the reason when nothing
is", and `connect` promises "a traversal source, or a refusal that says why". A graph
URL (`--url` or `THALAMUS_GRAPH_URL`) with a port above 65535 instead raises
`OverflowError` out of `connect_ex`, and an unresolvable host raises `socket.gaierror`;
neither is `GraphUnavailable`, so `thalamus status` and the CLI print a traceback.

Positive control: a closed localhost port comes back as a reason string, so the probe
can answer at all. Drive it red: unchanged commit. Green: catch `OSError` and
`OverflowError` around the connect and return them as a reason.
"""

from __future__ import annotations

from ..model import Case, FailureClass, Finding, Substrate, Tier


def run() -> Finding | None:
    import socket  # noqa: PLC0415

    from thalamus.substrate import writer  # noqa: PLC0415

    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        free = closed.getsockname()[1]
    control = writer.probe_socket(f"ws://127.0.0.1:{free}/gremlin", timeout=1.0)
    if not isinstance(control, str):
        return Finding(
            failure_class=FailureClass.INVARIANT_FALSIFIED,
            summary="positive control: a closed port did not probe as a reason string",
            witness=f"probe_socket on closed port {free} gave {control!r}",
            site="src/thalamus/substrate/writer.py::probe_socket",
        )

    url = "ws://localhost:99999/gremlin"
    try:
        writer.connect(url)
    except writer.GraphUnavailable:
        return None
    except Exception as exc:  # noqa: BLE001
        return Finding(
            failure_class=FailureClass.INVARIANT_FALSIFIED,
            summary="connect() lets a raw socket error escape for a graph URL it cannot "
                    "probe, instead of refusing with GraphUnavailable",
            witness=f"connect({url!r}) raised {type(exc).__name__}: {exc}",
            site="src/thalamus/substrate/writer.py::probe_socket",
        )
    return None


CASE = Case(
    name="graph-probe-raises-on-unprobeable-url",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED,),
    summary="connect() on a graph URL with an out-of-range port or unresolvable host "
            "must refuse with GraphUnavailable, not raise a socket error",
    run=run,
    issue=636,
)
