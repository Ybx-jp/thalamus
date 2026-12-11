"""
The console's app source: the proxy an app's page reads through.

Interfaces: thalamus_console.app_source.forward and the console Handler's /api/source/
routes, over real HTTP against a fake source.
Infrastructure: two real sockets on ephemeral ports; no tmux, no graph, no browser.
Scope: what the console promises about a source it knows nothing about — the token is
attached server-side and never leaves, a write is forwarded only past the console's own
Origin gate, the reply (status, body, an app file's CSP and CORS headers) comes back
verbatim, the browser reaches only the app operations and nothing outside the source's
/v1/console/ tree, and a console with no source says so.
"""

import json
import threading
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from thalamus_console import app_source
from thalamus_console.server import STATIC_DIR, Config, Handler

TOKEN = "s3cret-token"


class _Source(BaseHTTPRequestHandler):
    """Records what arrived, answers per path."""

    seen: list[dict] = []
    elsewhere = ""

    def log_message(self, *args):
        pass

    def _reply(self, code: int, body: bytes, ctype: str = "application/json", extra=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        _Source.seen.append({"method": "GET", "path": self.path,
                             "auth": self.headers.get("Authorization")})
        if self.path.startswith("/v1/console/apps/x/files/"):
            return self._reply(200, b"<!doctype html>", "text/html", [
                ("Content-Security-Policy", "sandbox allow-scripts; default-src 'none'"),
                ("Access-Control-Allow-Origin", "*")])
        if self.path == "/v1/console/apps/x/api/missing":
            return self._reply(404, b'{"error": "no such job"}')
        if self.path == "/v1/console/apps/x/api/redirect":
            return self._reply(302, b"", extra=[("Location", _Source.elsewhere + "/stolen")])
        if self.path == "/v1/console/apps/x/api/short":
            # Declares 500 bytes, sends 7, and closes.
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "500")
            self.end_headers()
            self.wfile.write(b'[{"id":')
            self.close_connection = True
            return
        self._reply(200, json.dumps({"path": self.path}).encode())

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        _Source.seen.append({"method": "POST", "path": self.path, "body": json.loads(self.rfile.read(n)),
                             "auth": self.headers.get("Authorization")})
        self._reply(200, b'{"ok": true}')


class _Elsewhere(BaseHTTPRequestHandler):
    """Where a redirecting source points. Records every request that arrives."""

    seen: list[dict] = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        _Elsewhere.seen.append({"path": self.path, "auth": self.headers.get("Authorization")})
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")


@pytest.fixture
def source():
    _Source.seen = []
    _Elsewhere.seen = []
    other = ThreadingHTTPServer(("127.0.0.1", 0), _Elsewhere)
    threading.Thread(target=other.serve_forever, args=(0.01,), daemon=True).start()
    _Source.elsewhere = f"http://127.0.0.1:{other.server_address[1]}"
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Source)
    threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    other.shutdown()


@pytest.fixture
def console(tmp_path, source):
    token = tmp_path / "token"
    token.write_text(TOKEN + "\n")
    cfg = Config(session="t", project_root=tmp_path, app_source=source, app_source_token_file=token)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.config = cfg
    threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True).start()
    yield httpd.server_address[1]
    httpd.shutdown()


def _request(port, method, path, body=None, headers=None):
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request(method, path, json.dumps(body) if body is not None else None, headers or {})
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return resp.status, dict(resp.getheaders()), data


def test_a_read_reaches_the_source_with_the_token_attached_server_side(console):
    status, headers, data = _request(console, "GET", "/api/source/apps/x/api/source/weekly-digest?run=abc")
    assert status == 200
    assert json.loads(data) == {"path": "/v1/console/apps/x/api/source/weekly-digest?run=abc"}
    assert _Source.seen[-1]["auth"] == f"Bearer {TOKEN}"
    # The token is the source's second lock; the browser never holds it.
    assert TOKEN.encode() not in data and all(TOKEN not in v for v in headers.values())


def test_a_write_from_another_page_never_reaches_the_source(console):
    status, _, data = _request(console, "POST", "/api/source/apps/x/api/source/x/run", {},
                               {"Content-Type": "text/plain", "Origin": "https://evil.example"})
    assert status == 403
    assert not [s for s in _Source.seen if s["method"] == "POST"]


def test_a_write_from_a_sandboxed_frame_is_refused(console):
    """An app's frame has an opaque origin, which the browser sends as `null`."""
    status, _, _ = _request(console, "POST", "/api/source/apps/x/api/rows", {"row": {}},
                            {"Content-Type": "text/plain", "Origin": "null"})
    assert status == 403
    assert not [s for s in _Source.seen if s["method"] == "POST"]


def test_a_write_from_the_consoles_own_page_is_forwarded_with_its_body(console):
    status, _, data = _request(console, "POST", "/api/source/apps/x/api/findings/f1/label", {"label": "useful"},
                               {"Content-Type": "application/json",
                                "Origin": f"http://127.0.0.1:{console}"})
    assert status == 200 and json.loads(data) == {"ok": True}
    assert _Source.seen[-1] == {"method": "POST", "path": "/v1/console/apps/x/api/findings/f1/label",
                                "body": {"label": "useful"}, "auth": f"Bearer {TOKEN}"}


def test_an_apps_own_api_is_forwarded_whole_with_the_token(console):
    """`app/call` from a frame becomes this request from the host page (bridge.js appCall)."""
    status, _, data = _request(console, "GET", "/api/source/apps/notes/api/app/items/kind-a/0a1b?scope=all")
    assert status == 200
    assert json.loads(data) == {"path": "/v1/console/apps/notes/api/app/items/kind-a/0a1b?scope=all"}
    status, _, data = _request(console, "POST", "/api/source/apps/notes/api/rows/r1/rename", {"label": "x"},
                               {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{console}"})
    assert status == 200
    assert _Source.seen[-1] == {"method": "POST", "path": "/v1/console/apps/notes/api/rows/r1/rename",
                                "body": {"label": "x"}, "auth": f"Bearer {TOKEN}"}


def test_an_apps_own_api_is_not_reachable_from_its_frame(console):
    """The frame has an opaque origin; only the host page's relay reaches the app's API."""
    status, _, _ = _request(console, "POST", "/api/source/apps/notes/api/rows", {},
                            {"Content-Type": "application/json", "Origin": "null"})
    assert status == 403
    assert not [s for s in _Source.seen if s["method"] == "POST"]


def test_a_tap_never_goes_through_the_generic_proxy(console):
    # A tap is recorded by /api/app/items/<kind>/<id>/do before the source sees it; the source
    # proxy would pass it on unrecorded.
    status, _, data = _request(console, "POST", "/api/source/items/thing/it-1/do", {"action": "send"},
                               {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{console}"})
    assert status == 404 and "forwards only" in json.loads(data)["error"]
    assert not [s for s in _Source.seen if s["method"] == "POST"]


@pytest.mark.parametrize(("method", "rest"), [
    ("GET", "runs"), ("GET", "dashboard"), ("POST", "runs/x/start"), ("GET", "items/k/i/card"),
    ("POST", "apps/x/files/index.html"), ("POST", "apps"), ("GET", "apps/x/data"), ("POST", "apps/x/scratch"),
    ("GET", "apps/x/api"), ("GET", "appsx/api/y")])
def test_the_browser_reaches_nothing_of_the_source_but_its_apps(console, method, rest):
    """Only the app list, an app's files and its own API are forwarded; the rest of the
    source's tree is the source's, and the console's own item calls go out server-side."""
    body = {} if method == "POST" else None
    status, _, data = _request(console, method, "/api/source/" + rest, body,
                               {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{console}"})
    assert status == 404 and "forwards only" in json.loads(data)["error"]
    assert _Source.seen == []


@pytest.mark.parametrize(("method", "rest"), [
    ("GET", "apps"), ("GET", "apps/x/files/index.html"), ("GET", "apps/x/files/a/b.js"),
    ("GET", "apps/x/api/runs"), ("POST", "apps/x/api/dashboard")])
def test_the_app_operations_are_forwarded(method, rest):
    assert app_source.proxied(method, rest)


def test_an_app_file_keeps_its_sandbox_policy_and_cors_header(console):
    status, headers, _ = _request(console, "GET", "/api/source/apps/x/files/index.html")
    assert status == 200
    assert headers["Content-Type"] == "text/html"
    assert headers["Content-Security-Policy"].startswith("sandbox allow-scripts")
    assert headers["Access-Control-Allow-Origin"] == "*"


def _header_lines(port, path):
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("GET", path)
    resp = conn.getresponse()
    resp.read()
    conn.close()
    return resp.getheaders()


@pytest.mark.parametrize("path", ["/api/source/apps/x/files/index.html", "/api/source/apps/x/api/runs",
                                  "/api/source/apps/x/api/missing", "/api/source/runs", "/api/source/../x"])
def test_every_source_reply_carries_the_consoles_own_sandbox_policy(console, path):
    """A reply here is served from the console's origin, which can drive every pane.

    A source that answered with HTML and no policy would hand a top-level tab at that
    URL the whole console, so the console sends its own sandbox policy on every reply,
    as a separate line beside the source's: the browser enforces both, so a source can
    tighten and never loosen.
    """
    lines = _header_lines(console, path)
    policies = [v for k, v in lines if k.lower() == "content-security-policy"]
    assert "sandbox allow-scripts" in policies
    assert all("allow-same-origin" not in p for p in policies)
    assert ("X-Content-Type-Options", "nosniff") in lines
    if path.endswith("index.html"):
        # The source's own policy still arrives, as a second line.
        assert "sandbox allow-scripts; default-src 'none'" in policies


def test_a_source_that_sends_no_policy_still_gets_one(tmp_path):
    from thalamus_console.app_source import relay_headers

    lines = relay_headers({"Content-Type": "text/html"})
    assert ("Content-Security-Policy", "sandbox allow-scripts") in lines
    assert ("X-Content-Type-Options", "nosniff") in lines


def test_a_redirect_is_refused_and_the_token_goes_nowhere(console):
    """urllib's redirect handler copies Authorization onto the new request."""
    status, _, data = _request(console, "GET", "/api/source/apps/x/api/redirect")
    assert status == 502 and "redirected" in json.loads(data)["error"]
    assert _Elsewhere.seen == []


def test_a_truncated_reply_is_a_failure_not_a_short_answer(console):
    status, _, data = _request(console, "GET", "/api/source/apps/x/api/short")
    assert status == 502 and "truncated" in json.loads(data)["error"]


def test_a_reply_past_the_cap_is_a_failure_not_a_cut_answer(source, monkeypatch):
    monkeypatch.setattr(app_source, "MAX_BODY", 5)
    reply = app_source.forward(source, None, "GET", "runs")
    assert reply.status == 502 and b"too large" in reply.body


def test_the_sources_refusal_comes_back_as_it_was_sent(console):
    status, _, data = _request(console, "GET", "/api/source/apps/x/api/missing")
    assert status == 404 and json.loads(data) == {"error": "no such job"}


@pytest.mark.parametrize("rest", ["../etc/passwd", "a/../../b", "a%2f..%2fb", "http://x/", "items/k/i/./do", "./runs"])
def test_nothing_outside_the_sources_console_tree_is_reachable(rest):
    reply = app_source.forward("http://127.0.0.1:9", None, "GET", rest)
    assert reply.status == 400


def test_a_console_with_no_source_has_no_apps():
    reply = app_source.forward("", None, "GET", "runs")
    assert reply.status == 404 and json.loads(reply.body) == {"error": "no app source"}


def test_a_source_that_does_not_answer_reads_as_unreachable():
    reply = app_source.forward("http://127.0.0.1:9", None, "GET", "runs")
    assert reply.status == 502 and "unreachable" in json.loads(reply.body)["error"]


def test_every_app_host_asset_is_served(tmp_path):
    from thalamus_console.server import STATIC

    for name in ("app.html", "apppage.js", "apppage.css", "bridge.js"):
        assert f"/{name}" in STATIC and (Path(STATIC_DIR) / name).exists(), name
