"""The `--allow-host` gate refuses every spelling of a foreign host and answers its own names.

Issue #133's gate (`host_allowed`, `Handler._host_ok`) reads one header an attacker
controls the spelling of. A DNS-rebinding page sends its own hostname; a proxy in front of
the console sends whatever it was configured to; a raw client sends anything. The two fixed
#133 cases drive the gate with one well-formed foreign name. This one drives it with the
spellings that test the normalization the gate does — case, a trailing dot, a port, a
listed name as prefix or suffix, a homograph, a list, padding, no `Host` at all — and with
the request shapes that could carry a second authority past it: an absolute-form request
target, a second `Host` line, and the methods the console does not route.

**Property.** On a console started with `--allow-host console.qe-proxy.example`:

- every *foreign* `Host` shape below gets the gate's `403` on `GET /api/panes`, and the
  ones also sent as `POST /api/send` get the same `403` with nothing typed;
- every *own-name* shape — the listed name in any case, with a trailing dot or a port, and
  the `127.0.0.1`, `[::1]` and `localhost` addresses — gets `200` with the pane;
- an absolute-form request target naming either authority, under the other `Host`, does
  not answer with the pane;
- `HEAD`, `PUT`, `DELETE`, `OPTIONS` and `PATCH` under a foreign `Host` answer nothing
  in the 2xx range.

**Controls.** The own-name half is the control for the foreign half: a gate that refused
everything would pass the foreign rows and fail these. The pane marker is planted over
`127.0.0.1` and must be readable there before anything is sent, so "the pane" can be
seen in a reply.

Not covered here: `Host` fields that are ambiguous rather than foreign (a second `Host`
line after the listed one, userinfo, a path) — RFC 9112 §3.2 requires `400` for those,
and `host-gate-answers-a-host-field-it-cannot-read-unambiguously` holds that property.

**Shown capable of going red.** Point `QE_CONSOLE_SRC` at a copy whose `host_allowed`
compares the hostname with `in` against the joined list (a substring match) and the
prefix/suffix rows go `boundary-leak`; a copy that drops `.rstrip(".")` sends the
trailing-dot own-name row red as `collapsed-sentinel`.
"""

from __future__ import annotations

import json
import socket
import uuid

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_rig import console_rig

_SITE = "packages/thalamus-console/src/thalamus_console/server.py::host_allowed"
_ALLOWED = "console.qe-proxy.example"


def _raw(port: int, request: bytes) -> tuple[int, bytes]:
    """Send bytes exactly as given and return (status, body). urllib cannot send these."""
    with socket.create_connection(("127.0.0.1", port), timeout=10) as s:
        s.sendall(request)
        out = b""
        while chunk := s.recv(65536):
            out += chunk
    head, _, body = out.partition(b"\r\n\r\n")
    parts = head.split(b"\r\n", 1)[0].split(b" ")
    status = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    return status, body


def _req(method: str, target: str, hosts: list[bytes], body: bytes = b"",
         version: str = "HTTP/1.1", extra: bytes = b"") -> bytes:
    lines = [f"{method} {target} {version}".encode()]
    lines += [b"Host: " + h for h in hosts]
    lines += [b"Connection: close", f"Content-Length: {len(body)}".encode()]
    if body:
        lines.append(b"Content-Type: text/plain")
    return b"\r\n".join(lines) + b"\r\n" + extra + b"\r\n" + body


def _foreign(port: int) -> list[tuple[str, list[bytes]]]:
    a = _ALLOWED.encode()
    return [
        ("foreign name", [b"evil.example"]),
        ("foreign name, upper case", [b"EVIL.EXAMPLE"]),
        ("foreign name, trailing dot", [b"evil.example."]),
        ("foreign name, console's port", [f"evil.example:{port}".encode()]),
        ("listed name as a suffix", [b"evil" + a]),
        ("listed name as a prefix", [a + b".evil.example"]),
        ("listed name as a dot-suffix", [b"evil." + a]),
        ("localhost as a prefix", [b"localhost.evil.example"]),
        ("homograph of the listed name", ["cоnsole.qe-proxy.example".encode()]),
        ("punycode of the homograph", ["cоnsole.qe-proxy.example".encode("idna")]),
        ("listed name, then a foreign one, comma-joined", [a + b", evil.example"]),
        ("foreign name, padded", [b"  evil.example  "]),
        ("empty", [b""]),
        ("no Host line", []),
        ("foreign Host line first, listed second", [b"evil.example", a]),
    ]


def _own(port: int) -> list[tuple[str, list[bytes]]]:
    a = _ALLOWED.encode()
    return [
        ("listed name", [a]),
        ("listed name, upper case", [a.upper()]),
        ("listed name, trailing dot", [a + b"."]),
        ("listed name, console's port", [a + f":{port}".encode()]),
        ("127.0.0.1", [f"127.0.0.1:{port}".encode()]),
        ("[::1]", [f"[::1]:{port}".encode()]),
        ("localhost", [f"localhost:{port}".encode()]),
    ]


def run() -> Finding | None:
    with console_rig(extra_args=("--allow-host", _ALLOWED)) as rig:
        port = rig.port
        marker = "QE-HOSTSHAPE-" + uuid.uuid4().hex[:8]
        rig.tmux("send-keys", "-t", f"{rig.session}:0", marker, "Enter")
        if not rig.wait_for(lambda: marker in rig.get("/api/panes").json()
                            ["windows"][0]["lines"], timeout=5):
            return Finding(
                FailureClass.COLLAPSED_SENTINEL,
                "the planted marker never reached /api/panes over 127.0.0.1, so a reply "
                "carrying the pane could not be recognized",
                witness="marker absent from window 0 after 5s", site=_SITE,
            )
        mk = marker.encode()

        for label, hosts in _own(port):
            status, body = _raw(port, _req("GET", "/api/panes", hosts))
            if status != 200 or mk not in body:
                return Finding(
                    FailureClass.COLLAPSED_SENTINEL,
                    "the gate refused a name the console must answer, so its refusals of "
                    "foreign names cannot be read as the gate telling hosts apart",
                    witness=f"GET /api/panes Host={hosts!r} ({label}): status={status}",
                    site=_SITE,
                )

        leaks = []
        for label, hosts in _foreign(port):
            status, body = _raw(port, _req("GET", "/api/panes", hosts))
            if status != 403 or mk in body:
                leaks.append(f"GET Host={hosts!r} ({label}): status={status}, "
                             f"pane={mk in body}")
        for label, hosts in _foreign(port)[:4]:
            text = "QE-HOSTPOST-" + uuid.uuid4().hex[:8]
            payload = json.dumps({"index": 0, "text": text, "submit": False}).encode()
            status, _ = _raw(port, _req("POST", "/api/send", hosts, payload))
            typed = rig.wait_for(lambda: text in rig.capture(0), timeout=1.5)
            if status != 403 or typed:
                leaks.append(f"POST /api/send Host={hosts!r} ({label}): status={status}, "
                             f"typed={bool(typed)}")
        for target, host in ((f"http://evil.example:{port}/api/panes", _ALLOWED.encode()),
                             (f"http://{_ALLOWED}:{port}/api/panes", b"evil.example")):
            status, body = _raw(port, _req("GET", target, [host]))
            if status == 200 and mk in body:
                leaks.append(f"GET {target} Host={host!r}: status={status}, pane=True")
        for method in ("HEAD", "PUT", "DELETE", "OPTIONS", "PATCH"):
            status, body = _raw(port, _req(method, "/api/panes", [b"evil.example"]))
            if 200 <= status < 300:
                leaks.append(f"{method} /api/panes Host=b'evil.example': status={status}")

        if leaks:
            return Finding(
                FailureClass.BOUNDARY_LEAK,
                "with --allow-host set, a request addressed to a host the operator did "
                "not list was answered",
                witness="; ".join(leaks), site=_SITE,
            )
    return None


CASE = Case(
    name="host-gate-refuses-every-spelling-of-a-foreign-host",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_TMUX,),
    classes=(FailureClass.BOUNDARY_LEAK, FailureClass.COLLAPSED_SENTINEL),
    summary="with --allow-host set, every spelling of a foreign Host is refused on GET "
            "and POST, other methods answer nothing, and the console's own names are "
            "answered",
    issue=133,
    fixed=True,
    run=run,
)
