"""Notifications to the operator's devices: `thalamus_console.notify` and its routes.

Interfaces: `notify.encrypt` against RFC 8291's published example; `turn_on`, `turn_off`,
`send_test` and `view` over a real state directory; the routes over a real socket.
Infrastructure: the push service is a stand-in that decrypts with the device's own keys,
as a browser would, so what is asserted is what a device would show. No browser.
"""

import base64
import json
import stat
import threading
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from thalamus_console import notify, server
from thalamus_console.server import Config, ConsoleServer, Handler


def raw(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class Browser:
    """A device: the keys a browser makes for a subscription, and how it opens a message."""

    def __init__(self, endpoint="https://push.example.net/p/one"):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = b"0123456789abcdef"
        self.endpoint = endpoint
        self.id = notify.device_id(endpoint)

    @property
    def public(self) -> bytes:
        return notify._point(self.key.public_key())

    def subscription(self) -> dict:
        return {"endpoint": self.endpoint,
                "keys": {"p256dh": notify._b64(self.public), "auth": notify._b64(self.auth)}}

    def open(self, body: bytes) -> dict:
        salt, size, keylen = body[:16], int.from_bytes(body[16:20], "big"), body[20]
        theirs, sealed = body[21:21 + keylen], body[21 + keylen:]
        assert len(sealed) <= size
        shared = self.key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(
            ec.SECP256R1(), theirs))

        def derive(secret, salt, info, n):
            return HKDF(hashes.SHA256(), n, salt, info).derive(secret)

        ikm = derive(shared, self.auth, b"WebPush: info\0" + self.public + theirs, 32)
        clear = AESGCM(derive(ikm, salt, b"Content-Encoding: aes128gcm\0", 16)).decrypt(
            derive(ikm, salt, b"Content-Encoding: nonce\0", 12), sealed, None)
        assert clear[-1:] == b"\x02"
        return json.loads(clear[:-1])


@pytest.fixture
def pushes(monkeypatch):
    """The push service: what was posted to it, and the status it answers."""
    class Service:
        status = 201
        sent: list = []

    service = Service()
    service.sent = []

    def post(endpoint, body, headers):
        service.sent.append((endpoint, body, headers))
        return service.status

    monkeypatch.setattr(notify, "_post", post)
    return service


# ---- the standards ----


def test_the_message_body_is_the_rfcs_own_example():
    """RFC 8291 §5 publishes the keys, the salt and the resulting bytes."""
    sender = ec.derive_private_key(
        int.from_bytes(raw("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    body = notify.encrypt(
        b"When I grow up, I want to be a watermelon",
        raw("BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"),
        raw("BTBZMqHH6r4Tts7J_aSIgg"), sender=sender, salt=raw("DGv6ra1nlYgDCS1FRnbzlw"))

    assert body == raw(
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27ml"
        "mlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPT"
        "pK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_each_message_has_its_own_key_and_salt():
    b = Browser()
    one, two = (notify.encrypt(b"same", b.public, b.auth) for _ in range(2))
    assert one[:16] != two[:16] and one[21:86] != two[21:86]


def test_a_message_too_long_for_a_push_service_is_refused():
    b = Browser()
    assert len(notify.encrypt(b"x" * notify.MAX_PLAINTEXT, b.public, b.auth)) == 4096
    with pytest.raises(notify.Refused):
        notify.encrypt(b"x" * (notify.MAX_PLAINTEXT + 1), b.public, b.auth)


def test_the_token_is_signed_for_that_push_service_and_does_not_outlive_a_day(tmp_path):
    """RFC 8292 §2: the audience is the push service's origin, the lifetime at most 24 h,
    and the signature verifies against the key the header names."""
    key = notify._private_key(tmp_path)
    header = notify._authorization(key, "https://push.example.net:8443/p/abc", 1000.0)
    scheme, _, rest = header.partition(" ")
    parts = dict(p.strip().split("=", 1) for p in rest.split(","))
    head, claims, signature = parts["t"].split(".")

    assert scheme == "vapid"
    assert json.loads(raw(head)) == {"typ": "JWT", "alg": "ES256"}
    body = json.loads(raw(claims))
    assert body["aud"] == "https://push.example.net:8443"
    assert 1000 < body["exp"] <= 1000 + 24 * 3600
    sig = raw(signature)
    assert len(sig) == 64
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw(parts["k"])).verify(
        encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")),
        f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))


# ---- devices ----


def test_a_test_reaches_the_one_device_it_names(tmp_path, pushes):
    phone, laptop = Browser(), Browser("https://push.example.net/p/two")
    for b, name in ((phone, "Phone"), (laptop, "Laptop")):
        notify.turn_on(tmp_path, b.subscription(), name)

    notify.send_test(tmp_path, phone.id)
    notify.send_test(tmp_path, phone.id)

    assert [endpoint for endpoint, _, _ in pushes.sent] == [phone.endpoint] * 2
    first, second = (phone.open(body) for _, body, _ in pushes.sent)
    assert first["title"] and first["url"] == "./#settings"
    # Two notifications with one tag are one notification: the second replaces the first.
    assert first["tag"] != second["tag"]
    headers = pushes.sent[0][2]
    assert headers["Urgency"] == "high" and int(headers["TTL"]) > 0
    assert headers["Content-Encoding"] == "aes128gcm"


def test_the_key_and_the_devices_survive_and_are_the_owners_alone(tmp_path, pushes):
    where = tmp_path / "notify"
    key = notify.view(where)["key"]
    notify.turn_on(where, Browser().subscription(), "Phone")

    assert notify.view(where)["key"] == key
    for name in ("vapid.pem", "devices.json"):
        assert stat.S_IMODE((where / name).stat().st_mode) == 0o600
    assert not list(where.glob("*.tmp")) and not list(where.glob(".*.tmp"))


def test_what_the_page_is_told_carries_no_address_and_no_key_of_a_device(tmp_path):
    b = Browser()
    notify.turn_on(tmp_path, b.subscription(), "Phone")
    told = json.dumps(notify.view(tmp_path))
    assert b.id in told
    for secret in (b.endpoint, notify._b64(b.public), notify._b64(b.auth)):
        assert secret not in told


@pytest.mark.parametrize("status", [404, 410])
def test_a_device_the_push_service_no_longer_knows_is_kept_as_stopped(tmp_path, pushes, status):
    b = Browser()
    notify.turn_on(tmp_path, b.subscription(), "Phone")
    pushes.status = status
    with pytest.raises(notify.Refused, match="Turn them on again"):
        notify.send_test(tmp_path, b.id)

    [device] = notify.view(tmp_path)["devices"]
    assert device["name"] == "Phone" and device["stopped"]
    assert b.endpoint not in (tmp_path / "devices.json").read_text()

    # Nothing more is sent to it, and turning it on again leaves one record, not two.
    pushes.status = 201
    with pytest.raises(notify.Refused, match="not turned on"):
        notify.send_test(tmp_path, b.id)
    assert len(pushes.sent) == 1
    again = Browser("https://push.example.net/p/new")
    notify.turn_on(tmp_path, again.subscription(), "Phone", replaces=b.id)
    [device] = notify.view(tmp_path)["devices"]
    assert device["id"] == again.id and not device["stopped"]


@pytest.mark.parametrize("status", [302, 400, 403, 413, 429, 500])
def test_a_push_service_that_refuses_leaves_the_device_on(tmp_path, pushes, status):
    b = Browser()
    notify.turn_on(tmp_path, b.subscription(), "Phone")
    pushes.status = status
    with pytest.raises(notify.Refused, match=str(status)):
        notify.send_test(tmp_path, b.id)
    assert notify.view(tmp_path)["devices"][0]["stopped"] is None


def test_turning_off_forgets_the_device_and_only_it(tmp_path):
    one, two = Browser(), Browser("https://push.example.net/p/two")
    notify.turn_on(tmp_path, one.subscription(), "One")
    notify.turn_on(tmp_path, two.subscription(), "Two")
    notify.turn_off(tmp_path, one.id)
    notify.turn_off(tmp_path, one.id)
    assert [d["id"] for d in notify.view(tmp_path)["devices"]] == [two.id]
    assert one.endpoint not in (tmp_path / "devices.json").read_text()


def test_the_list_has_an_end(tmp_path, monkeypatch):
    monkeypatch.setattr(notify, "MAX_DEVICES", 1)
    b = Browser()
    notify.turn_on(tmp_path, b.subscription(), "One")
    notify.turn_on(tmp_path, b.subscription(), "One, renamed")
    with pytest.raises(notify.Refused, match="remove one"):
        notify.turn_on(tmp_path, Browser("https://push.example.net/p/two").subscription(), "Two")


def test_an_unreadable_list_is_not_replaced_by_an_empty_one(tmp_path):
    (tmp_path / "devices.json").write_text("{half")
    with pytest.raises(ValueError):
        notify.turn_on(tmp_path, Browser().subscription(), "Phone")
    assert (tmp_path / "devices.json").read_text() == "{half"


def _with(**change):
    sub = Browser().subscription()
    sub["keys"].update(change.pop("keys", {}))
    return {**sub, **change}


@pytest.mark.parametrize("subscription", [
    None, [], {}, {"endpoint": "https://push.example.net/p"},
    _with(endpoint=None), _with(endpoint=5),
    _with(endpoint="http://push.example.net/p"),
    _with(endpoint="https://127.0.0.1/p"), _with(endpoint="https://[::1]/p"),
    _with(endpoint="https://localhost/p"), _with(endpoint="https://a.localhost/p"),
    _with(endpoint="https://user@push.example.net/p"),
    _with(endpoint="https://push.example.net:port/p"),
    _with(endpoint="https://push.example.net/p\r\nX: y"),
    _with(endpoint="https://push.example.net/" + "p" * 3000),
    _with(keys={"p256dh": "AAAA"}), _with(keys={"p256dh": 7}), _with(keys={"p256dh": "!!"}),
    _with(keys={"auth": "AAAA"}), _with(keys={"auth": None}),
])
def test_only_a_real_subscription_is_kept(tmp_path, subscription):
    with pytest.raises(notify.Refused):
        notify.turn_on(tmp_path, subscription, "Phone")
    assert notify.view(tmp_path)["devices"] == []


def test_a_redirecting_push_service_is_not_followed():
    """The address was checked when it was kept; the one a redirect names was not."""
    asked = []

    class Redirects(BaseHTTPRequestHandler):
        def do_POST(self):
            asked.append(self.path)
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(307)
            self.send_header("Location", "/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Redirects)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        assert notify._post(f"http://127.0.0.1:{httpd.server_port}/p", b"x", {}) == 307
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert asked == ["/p"]


def test_an_unreachable_push_service_is_a_sentence():
    with pytest.raises(notify.Refused, match="could not be reached"):
        notify._post("http://127.0.0.1:9/p", b"x", {})


# ---- the routes ----


@pytest.fixture
def console(tmp_path):
    """A console over a real socket; `ask(method, path, body, **headers)`."""
    httpd = ConsoleServer(("127.0.0.1", 0), Handler)
    httpd.config = Config(project_root=tmp_path, notify_dir=tmp_path / "notify")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def ask(method, path, body=None, **headers):
        conn = HTTPConnection("127.0.0.1", httpd.server_port, timeout=10)
        conn.request(method, path, json.dumps(body) if body is not None else None, headers)
        reply = conn.getresponse()
        out = reply.status, json.loads(reply.read())
        conn.close()
        return out

    ask.config = httpd.config
    yield ask
    httpd.shutdown()
    httpd.server_close()


def test_a_device_is_turned_on_tested_and_turned_off_over_http(console, pushes):
    b = Browser()
    status, seen = console("GET", "/api/notify")
    assert status == 200 and seen["available"] and len(raw(seen["key"])) == 65

    status, seen = console("POST", "/api/notify/on",
                           {"subscription": b.subscription(), "name": "Phone"})
    assert status == 200 and [d["id"] for d in seen["devices"]] == [b.id]
    assert console("POST", "/api/notify/test", {"id": b.id})[0] == 200
    assert b.open(pushes.sent[0][1])["title"]

    pushes.status = 410
    status, seen = console("POST", "/api/notify/test", {"id": b.id})
    # The refusal carries the list, so the page draws the device as stopped at once.
    assert status == 409 and seen["error"] and seen["devices"][0]["stopped"]

    status, seen = console("POST", "/api/notify/off", {"id": b.id})
    assert status == 200 and seen["devices"] == []


@pytest.mark.parametrize("what", ["on", "off", "test"])
def test_another_sites_page_cannot_reach_these_routes(console, pushes, what):
    status, _ = console("POST", f"/api/notify/{what}",
                        {"subscription": Browser().subscription()}, Origin="https://evil.example")
    assert status == 403 and not pushes.sent
    assert console("GET", "/api/notify")[1]["devices"] == []


def test_a_console_given_no_place_to_keep_devices_says_so_and_writes_nowhere(console):
    console.config.notify_dir = None
    status, seen = console("GET", "/api/notify")
    assert status == 200 and not seen["available"] and seen["reason"]
    assert console("POST", "/api/notify/on",
                   {"subscription": Browser().subscription()})[0] == 503


def test_the_console_command_names_the_place(tmp_path):
    source = (server.Path(server.__file__).parent / "commands.py").read_text()
    call = source[source.index("cfg = Config("):]
    assert "notify_dir=NOTIFY_DIR" in call[:call.index(")\n")]
    assert Config(project_root=tmp_path).notify_dir is None
