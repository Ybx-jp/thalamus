"""Notifications to the operator's own devices, by Web Push.

A browser that allows notifications hands the page a *subscription*: an address at its
vendor's push service and two keys. The page posts it here, and the console sends to it:
the push service holds a message for a sleeping device and wakes the console's service
worker (`static/sw.js`), which shows it. The console only makes outgoing HTTPS requests,
and the push service cannot read what it carries.

Three standards, implemented here on `cryptography`'s primitives:

- RFC 8030, delivery: a POST to the subscription's address, with TTL and Urgency.
- RFC 8291, encryption: `encrypt`, checked against the RFC's own worked example.
- RFC 8292, the sender's identity (VAPID): `_authorization`, a signed token.

State is one directory, named by the `Config` (`notify_dir`) and written only here:
`vapid.pem`, this console's signing key, made on first use, and `devices.json`. Both are
0600: a subscription's address and keys are what it takes to send to that device. They
never leave this module; `view` names a device by the hash of its address, which its own
page can compute. `choices.json` holds which kinds of notification are switched on, one
set for all devices. `waits.py` keeps `told.json` beside them, and `notify_source.py` keeps
`source.json`, the kinds an app source declared.

A device whose push service answers that the subscription is gone is kept as *stopped*,
with its name and the date and without its address and keys, until it is turned on again
or removed: a device that silently left the list would read as one never turned on.

`cryptography` is imported on use, so a console installed without it still serves and
says why this is unavailable.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import ipaddress
import json
import os
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

NOTIFY_DIR = Path.home() / ".thalamus" / "console" / "notify"
VERSION = 1
# Serialises every read-edit-replace of `devices.json` and the making of the key. The
# console is their only writer, so in-process is enough.
LOCK = threading.RLock()

TIMEOUT_S = 10.0
# What a device list can grow to. Each entry is one more request per notification.
MAX_DEVICES = 20
MAX_NAME = 80
MAX_ENDPOINT = 2048
# A push service must carry 4096 bytes of body (RFC 8030 §7.2), which leaves this much
# for the message itself.
MAX_PLAINTEXT = 3993
RECORD_SIZE = 4096
# How long the push service holds a message for a device it cannot reach.
TTL_S = 24 * 3600
# RFC 8292 §2 refuses a token that lives past 24 hours.
TOKEN_S = 12 * 3600
# RFC 8292 §2.1: whom a push service can reach about this sender. The project, never
# the operator.
CONTACT = "https://github.com/Ybx-jp/thalamus"

# The kinds of notification, in the groups the page draws them in. An id starts with the
# name of whoever sends that kind; `on` is what holds until the operator chooses. An app
# source's own are one more group (`notify_source.py`), passed as `groups` beside these.
SESSION_WAITING = "console/session-waiting"
KINDS: tuple[dict[str, Any], ...] = (
    {"name": "Console", "kinds": (
        {"id": SESSION_WAITING, "name": "A session needs you",
         "line": "A session has stopped to wait for your answer.", "on": True},
    )},
)

Groups = tuple[dict[str, Any], ...]


class Refused(ValueError):
    """A request that cannot be done, with the sentence the page shows."""


class Gone(Exception):
    """The push service no longer knows the subscription."""


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: Any, what: str) -> bytes:
    if not isinstance(text, str) or len(text) > 200:
        raise Refused(f"the subscription's {what} is not a key")
    try:
        return base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)
    except ValueError:
        raise Refused(f"the subscription's {what} is not a key") from None


def device_id(endpoint: str) -> str:
    """How a device is named outside this module. Its page computes the same hash of its
    own address, so it can find itself in the list without the list carrying addresses."""
    return hashlib.sha256(endpoint.encode()).hexdigest()


def unavailable(state_dir: Path | None) -> str:
    """Why this console cannot send notifications, or "" when it can."""
    if not state_dir:
        return "This console was started without a place to keep its devices."
    try:
        import cryptography.hazmat.primitives.asymmetric.ec  # noqa: F401
    except ImportError:
        return "The console's environment is missing the `cryptography` package."
    return ""


# ---- state ----

def write(path: Path, data: bytes) -> None:
    """Whole and 0600 from the first byte: `mkstemp` creates the file that way."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _devices(state_dir: Path) -> list[dict]:
    try:
        raw = json.loads((state_dir / "devices.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    # An unreadable file is not an empty one: the next write would replace every device
    # with whatever is being added. It raises, and the route answers 500 with the reason.
    return raw["devices"]


def _save(state_dir: Path, devices: list[dict]) -> None:
    write(state_dir / "devices.json",
           (json.dumps({"version": VERSION, "devices": devices}, indent=2) + "\n").encode())


def _choices(state_dir: Path) -> dict[str, dict]:
    """What was chosen: kind id -> {"on", "at"}. A kind not in it is as `KINDS` says."""
    try:
        return json.loads((state_dir / "choices.json").read_text(encoding="utf-8"))["kinds"]
    except FileNotFoundError:
        return {}


def choose(state_dir: Path, kind: Any, on: Any, groups: Groups = KINDS) -> None:
    """Switch one kind on or off, for every device."""
    if not isinstance(on, bool):
        raise Refused("that is neither on nor off")
    if not any(k["id"] == kind for group in groups for k in group["kinds"]):
        raise Refused("the console has no such kind of notification")
    with LOCK:
        choices = {**_choices(state_dir), kind: {"on": on, "at": int(time.time())}}
        write(state_dir / "choices.json",
              (json.dumps({"version": VERSION, "kinds": choices}, indent=2) + "\n").encode())


def any_on(state_dir: Path) -> bool:
    """Whether there is a device to notify at all."""
    with LOCK:
        return any("endpoint" in d for d in _devices(state_dir))


def recipients(state_dir: Path, kind: str, began: float | None = None,
               groups: Groups = KINDS) -> list[str]:
    """The devices to tell about something of this kind that began at `began`: those that
    were on by then, if the kind was. Turning either on does not bring what came before."""
    with LOCK:
        choice = _choices(state_dir).get(kind)
        devices = _devices(state_dir)
    default = any(k["id"] == kind and k["on"] for group in groups for k in group["kinds"])
    if not (choice["on"] if choice else default):
        return []
    if began is not None and choice and began < choice["at"]:
        return []
    return [d["id"] for d in devices
            if "endpoint" in d and (began is None or d["since"] <= began)]


def _private_key(state_dir: Path):
    from cryptography.hazmat.primitives import serialization as ser
    from cryptography.hazmat.primitives.asymmetric import ec

    path = state_dir / "vapid.pem"
    with LOCK:
        if not path.exists():
            write(path, ec.generate_private_key(ec.SECP256R1()).private_bytes(
                ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()))
        key = ser.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey):
        raise ValueError(f"{path} does not hold an elliptic-curve key")
    return key


def _point(public_key) -> bytes:
    from cryptography.hazmat.primitives import serialization as ser

    return public_key.public_bytes(ser.Encoding.X962, ser.PublicFormat.UncompressedPoint)


def view(state_dir: Path | None, groups: Groups = KINDS) -> dict:
    """What the settings page draws from. No address and no key but the public one, which
    a browser needs to subscribe."""
    why = unavailable(state_dir)
    if why or not state_dir:
        return {"available": False, "reason": why, "key": "", "devices": [], "groups": []}
    with LOCK:
        devices, choices = _devices(state_dir), _choices(state_dir)
    return {"available": True, "reason": "",
            "key": _b64(_point(_private_key(state_dir).public_key())),
            "devices": [{"id": d["id"], "name": d["name"], "since": d["since"],
                         "stopped": d.get("stopped")} for d in devices],
            "groups": [{**group, "kinds": [{**k, "on": choices.get(k["id"], k)["on"]}
                                           for k in group["kinds"]]} for group in groups]}


def _checked_endpoint(value: Any) -> str:
    """The subscription's address, if it could be a push service's.

    The console will POST there, so it must be https at a named host: not a bare address
    or this machine."""
    if not isinstance(value, str) or len(value) > MAX_ENDPOINT or not value.isascii():
        raise Refused("the subscription has no address")
    try:
        parts = urlsplit(value)
        host = (parts.hostname or "").rstrip(".")
        ok = parts.scheme == "https" and not parts.username and "." in host
        _ = parts.port
    except ValueError:
        raise Refused("the subscription has no address") from None
    with contextlib.suppress(ValueError):
        ipaddress.ip_address(host)
        ok = False
    if not ok or host.endswith(".localhost") or any(c <= " " for c in value):
        raise Refused("the subscription's address is not a push service's")
    return value


def turn_on(state_dir: Path, subscription: Any, name: Any, replaces: Any = "") -> str:
    """Keep one device's subscription, and return its id. `replaces` is the id this same
    device had before, whose record goes."""
    from cryptography.hazmat.primitives.asymmetric import ec

    if not isinstance(subscription, dict) or not isinstance(subscription.get("keys"), dict):
        raise Refused("that is not a subscription")
    endpoint = _checked_endpoint(subscription.get("endpoint"))
    p256dh = _unb64(subscription["keys"].get("p256dh"), "p256dh")
    auth = _unb64(subscription["keys"].get("auth"), "auth")
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), p256dh)
    except ValueError:
        raise Refused("the subscription's p256dh is not a key") from None
    if len(auth) != 16:
        raise Refused("the subscription's auth is not a key")
    label = " ".join(name.split())[:MAX_NAME] if isinstance(name, str) else ""
    ident = device_id(endpoint)
    row = {"id": ident, "name": label or "A browser", "since": int(time.time()),
           "endpoint": endpoint, "p256dh": _b64(p256dh), "auth": _b64(auth)}
    with LOCK:
        kept = [d for d in _devices(state_dir) if d["id"] not in (ident, replaces)]
        if len(kept) >= MAX_DEVICES:
            raise Refused(f"{MAX_DEVICES} devices are already listed; remove one first")
        _save(state_dir, [*kept, row])
    return ident


def turn_off(state_dir: Path, ident: Any) -> None:
    """Forget a device, on or stopped. One that is not listed is already off."""
    with LOCK:
        devices = _devices(state_dir)
        kept = [d for d in devices if d["id"] != ident]
        if len(kept) != len(devices):
            _save(state_dir, kept)


def _mark_stopped(state_dir: Path, ident: str, endpoint: str) -> None:
    with LOCK:
        devices = _devices(state_dir)
        for i, d in enumerate(devices):
            if d["id"] == ident and d.get("endpoint") == endpoint:
                devices[i] = {"id": ident, "name": d["name"], "since": d["since"],
                              "stopped": int(time.time())}
                _save(state_dir, devices)


# ---- sending ----

def encrypt(plaintext: bytes, p256dh: bytes, auth: bytes, *, sender=None,
            salt: bytes | None = None) -> bytes:
    """One RFC 8291 message body: a single aes128gcm record (RFC 8188).

    `sender` and `salt` are fresh for every message, and are parameters only so that the
    RFC's worked example can be reproduced."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    if len(plaintext) > MAX_PLAINTEXT:
        raise Refused(f"a notification can carry {MAX_PLAINTEXT} bytes")

    def derive(secret: bytes, salt: bytes, info: bytes, length: int) -> bytes:
        return HKDF(hashes.SHA256(), length, salt, info).derive(secret)

    sender = sender or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    ours = _point(sender.public_key())
    shared = sender.exchange(
        ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), p256dh))
    ikm = derive(shared, auth, b"WebPush: info\0" + p256dh + ours, 32)
    key = derive(ikm, salt, b"Content-Encoding: aes128gcm\0", 16)
    nonce = derive(ikm, salt, b"Content-Encoding: nonce\0", 12)
    # 0x02 marks the last record; there is only ever one.
    sealed = AESGCM(key).encrypt(nonce, plaintext + b"\x02", None)
    return salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(ours)]) + ours + sealed


def _authorization(key, endpoint: str, now: float) -> str:
    """The RFC 8292 header: a token signed for this push service alone."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    parts = urlsplit(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(now) + TOKEN_S,
              "sub": CONTACT}
    signing = ".".join(_b64(json.dumps(part, separators=(",", ":")).encode())
                       for part in ({"typ": "JWT", "alg": "ES256"}, claims))
    r, s = decode_dss_signature(key.sign(signing.encode(), ec.ECDSA(hashes.SHA256())))
    token = f"{signing}.{_b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
    return f"vapid t={token}, k={_b64(_point(key.public_key()))}"


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """A subscription's address is checked when it is kept, so a push service that
    redirects would be sending the request somewhere nobody checked."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirects)


def _post(endpoint: str, body: bytes, headers: dict[str, str]) -> int:
    """POST one message and return the push service's status."""
    req = urllib.request.Request(endpoint, data=body, method="POST", headers=headers)
    try:
        with _OPENER.open(req, timeout=TIMEOUT_S) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        with exc:
            return exc.code
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise Refused("The push service could not be reached: "
                      f"{getattr(exc, 'reason', exc)}.") from None


def _send(state_dir: Path, device: dict, message: dict) -> None:
    """Send one message to one device. Raises `Gone` when the subscription is dead and
    `Refused` with a sentence when the push service did not take it."""
    endpoint = device["endpoint"]
    body = encrypt(json.dumps(message).encode(), _unb64(device["p256dh"], "p256dh"),
                   _unb64(device["auth"], "auth"))
    status = _post(endpoint, body, {
        "Content-Type": "application/octet-stream",
        "Content-Encoding": "aes128gcm",
        "TTL": str(TTL_S),
        # `high` is what wakes a dozing phone; `normal` waits for it to wake itself.
        "Urgency": "high",
        "Authorization": _authorization(_private_key(state_dir), endpoint, time.time()),
    })
    if status in (404, 410):
        raise Gone
    if not 200 <= status < 300:
        raise Refused(f"The push service refused it (HTTP {status}).")


def send(state_dir: Path, ident: Any, message: dict) -> None:
    """Send one message to one device by its id. A subscription found `Gone` is kept as
    stopped, and the caller still hears of it."""
    with LOCK:
        device = next((d for d in _devices(state_dir) if d["id"] == ident), None)
    if device is None or "endpoint" not in device:
        raise Refused("This device is not turned on.")
    try:
        _send(state_dir, device, message)
    except Gone:
        _mark_stopped(state_dir, device["id"], device["endpoint"])
        raise


def send_all(state_dir: Path, idents: list[str], message: dict) -> tuple[list[str], int, str]:
    """Send one message to several devices: which took it, how many failed, and the last
    failure's reason. One found `Gone` is neither, being no longer a recipient."""
    sent, failed, why = [], 0, ""
    for ident in idents:
        try:
            send(state_dir, ident, message)
        except Gone:
            continue
        except Exception as exc:  # noqa: BLE001 — one device must not hold up the rest
            failed, why = failed + 1, str(exc) or repr(exc)
            continue
        sent.append(ident)
    return sent, failed, why


def send_test(state_dir: Path, ident: Any) -> None:
    """One test notification, to one device, whatever else is switched on or off."""
    now = time.time()
    try:
        send(state_dir, ident, {
            "title": "Test from the console",
            "body": f"Sent at {time.strftime('%H:%M', time.localtime(now))}. "
                    "Tap to open the console's settings.",
            # Its own tag, or a second test would silently replace the first.
            "tag": f"test-{int(now * 1000)}",
            "url": "./#settings",
        })
    except Gone:
        raise Refused("This device had stopped getting notifications. "
                      "Turn them on again.") from None
