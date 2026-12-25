"""
Text the console sends reaches the pane whatever its length, or the send says it did not.

Interfaces: thalamus_console.server.type_text, POST /api/send
Infrastructure: a private tmux server (`-L`, never the roster's) whose pane runs
`stty raw -echo; cat > FILE`; skipped when tmux is absent. The refusal tests replace
`server.tmux` with a fake and need no tmux.
Scope: tmux refuses a command over about 16 KB and the kernel refuses an argument over
128 KB; neither may lose text silently or be followed by an Enter.
"""

import json
import os
import shutil
import subprocess
import threading
import time
import uuid
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

import pytest

from thalamus_console import server

needs_tmux = pytest.mark.skipif(not shutil.which("tmux"), reason="tmux not installed")

WINDOW = "0\tdesigner\t1\tclaude\t60\t50\t0\t/tmp\tclaude --agent x\t%5\t0"


def _long(n: int) -> str:
    """Over `n` bytes, no two lines alike, with newlines, multi-byte characters and the
    trailing `;` tmux would eat from an argument."""
    lines, size = [], 0
    while size < n:
        lines.append(f"línea {len(lines)} → -t 0; done")
        size += len(lines[-1].encode()) + 1
    return "\n".join(lines) + ";"


@pytest.fixture
def pane(tmp_path, monkeypatch):
    """`server.tmux` on a private server; returns a reader of the pane's bytes."""
    monkeypatch.setenv("THALAMUS_TMUX_SOCKET",
                       f"thalamus-test-long-{os.getpid()}-{uuid.uuid4().hex[:8]}")
    monkeypatch.setattr(server, "PASTE_SETTLE_S", 0)
    out, ready = tmp_path / "out.bin", tmp_path / "ready"

    def read(want: int) -> bytes:
        deadline = time.monotonic() + 60
        while out.stat().st_size < want:
            assert time.monotonic() < deadline, f"{out.stat().st_size} of {want} bytes arrived"
            time.sleep(0.02)
        return out.read_bytes()

    try:
        server.tmux("-f", "/dev/null", "new-session", "-d", "-s", "s", "sh", "-c",
                    f"stty raw -echo; : > {out}; touch {ready}; exec cat >> {out}")
        deadline = time.monotonic() + 60
        while not ready.exists():
            assert time.monotonic() < deadline, "the pane never started"
            time.sleep(0.02)
        yield read
    finally:
        server.tmux("kill-server")


@needs_tmux
@pytest.mark.parametrize("size", [100, 17_000, 70_000, 200_000])
def test_text_of_any_length_arrives_intact(pane, size):
    """17,000 and 70,000 bytes are past tmux's limit, 200,000 past the kernel's."""
    text = _long(size)
    assert server.type_text("s:0", text) == ""
    server.tmux("send-keys", "-t", "s:0", "Enter")
    want = text.encode() + b"\r"
    assert pane(len(want)) == want
    assert server.tmux("list-buffers").stdout == "", "the paste must leave no buffer behind"


@needs_tmux
def test_a_missing_window_is_reported_and_leaves_no_buffer(pane):
    for size in (100, 200_000):
        assert "find" in server.type_text("s:7", _long(size))
    assert server.tmux("list-buffers").stdout == ""


@needs_tmux
def test_a_paste_that_times_out_leaves_no_buffer(pane, monkeypatch):
    real = server.tmux

    def slow(*args):
        if args[0] == "paste-buffer":
            raise subprocess.TimeoutExpired("tmux", 5)
        return real(*args)

    monkeypatch.setattr(server, "tmux", slow)
    assert "did not answer" in server.type_text("s:0", _long(17_000))
    assert real("list-buffers").stdout == ""


class _Refusing:
    """A tmux on which each command named in `refused` fails with its message."""

    def __init__(self, refused):
        self.refused = refused
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        if args[0] == "list-windows":
            return subprocess.CompletedProcess(args, 0, WINDOW, "")
        said = self.refused.get(args[0], "")
        if isinstance(said, Exception):
            raise said
        return subprocess.CompletedProcess(args, 1 if said else 0, "", said)


@pytest.mark.parametrize("refused, said", [
    ({"send-keys": "can't find window: 0"}, "can't find window: 0"),
    ({"send-keys": "command too long", "load-buffer": "no space"}, "no space"),
    ({"send-keys": "command too long", "paste-buffer": "no such pane"}, "no such pane"),
    ({"send-keys": subprocess.TimeoutExpired("tmux", 5)}, "did not answer"),
])
def test_a_failed_send_answers_with_the_reason_and_presses_no_enter(monkeypatch, refused, said):
    fake = _Refusing(refused)
    monkeypatch.setattr(server, "tmux", fake)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    httpd.config = server.Config(session="s")
    threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True).start()
    try:
        conn = HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
        conn.request("POST", "/api/send", json.dumps({"index": 0, "text": "hello"}),
                     {"Content-Type": "application/json"})
        resp = conn.getresponse()
        status, body = resp.status, json.loads(resp.read())
        conn.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert status == 502 and said in body["error"]
    assert not [c for c in fake.calls if c[-1] == "Enter"]
