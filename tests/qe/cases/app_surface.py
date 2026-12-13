"""The app-session console surface: its write routes, its MCP tools, its seed.

Contract: docs/console-apps.md, "Sessions" and "The channel". Three cases, none needing a browser:

- `app-routes-gate-origin-and-survive-hostile-bodies`: every side-effecting route under
  `/api/app/sessions` (the frame's start, a say, a session's tool call) and `/api/sessions` (the
  source's start, say and stop) refuses a foreign `Origin` before it reads a body, including when
  the caller proves itself with the source token; answers a malformed or hostile body or handle
  with a 4xx and never a 5xx or a dropped connection; and creates nothing (a window, a file, a
  request to the source) when it refuses. A GET to a write route's path does not act. Both
  families must sit behind `_origin_ok` in `Handler.do_POST`, where the existing qe cases read that
  method by name.
- `app-tools-exist-only-in-an-app-session`: a session's declared tools register as `app_<name>`
  with the schema the console holds only when `THALAMUS_APP_SESSION` names a handle, and a console
  that cannot say, or says nonsense, leaves the ordinary tools alone.
- `app-seed-delivered-on-startup-and-clear-never-resume`: the SessionStart hook prints the seed
  file named by the handle as context on `startup` and `clear`, and prints no seed on `resume` or
  `compact`; a session with no handle is given no seed; a handle that names a path (`../../x`)
  reads nothing outside the seeds directory.

`QE_THALAMUS_TREE=<checkout>` points the last two at a checkout still being built, the way
`QE_CONSOLE_SRC` does for the console.
"""

from __future__ import annotations

import ast
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._app_rig import APP, TOOL, apps_rig, broken, short
from ._console_rig import SERVER_PY

_TREE = Path(os.environ.get("QE_THALAMUS_TREE") or Path(__file__).resolve().parents[3])
_HOOKS = _TREE / "src/thalamus/harness/hooks/claude-code"
_SITE_ROUTES = "packages/thalamus-console/src/thalamus_console/server.py::Handler.do_POST"

HANDLE = "s-0123456789ab"
MARK = "QE-SEED-MARKER-7f3a"
WRITES = ("/api/app/sessions", "/api/app/sessions/{h}/say", "/api/app/sessions/{h}/tools/note",
          "/api/sessions", "/api/sessions/{h}/say", "/api/sessions/{h}/stop")
READS = ("/api/app/sessions?app=qe-app", "/api/app/sessions/{h}?app=qe-app", "/api/app/sessions/{h}/where?app=qe-app",
         "/api/app/sessions/{h}/tools", "/api/sessions?app=qe-app", "/api/sessions/{h}", "/api/host")
HOSTILE = (b"[]", b'"x"', b"null", b"{", b'{"app": 5}', b'{"app": "../x", "request": {}}', b'{"text": 1}',
           b'{"text": "' + b"A" * 3000 + b'"}', b'{"args": []}', b'{"args": "x"}', b'{"spec": []}',
           b'{"app": "qe-app", "spec": {"dir": {"$gt": 1}}}', b'{"app": "qe-app", "request": []}',
           b'{"role": {"$gt": 1}}', b"\xff\xfe")


def _tree(root: Path) -> list[str]:
    if not root.exists():
        return []
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


# ---- routes ----

def routes_gate_and_survive() -> Finding | None:
    with apps_rig() as r:
        rig = r.rig
        s = r.start(APP, r.spec(key="g1"))
        if s.status != 200:
            return broken(_SITE_ROUTES, "the source's start call was not accepted", f"{s.status} {short(s.body)}")
        h = s.json()["handle"]
        if r.plan(APP, {"note": 1}).status != 200:
            return broken(_SITE_ROUTES, "a frame's start from the console's own origin was not accepted", "")
        windows0, nreq0, before = len(rig.window_names()), len(r.source.requests), _tree(r.apps_dir())
        auth = {"Authorization": "Bearer " + r.token}

        # the gate: a foreign Origin is refused whatever the body, before the body is read, and
        # whatever the caller proves (the source's routes are shown the right token)
        for tpl in WRITES:
            path = tpl.format(h=h)
            for body in (b'{"app": "qe-app", "request": {}, "spec": {}, "text": "x", "args": {}}', b"{"):
                for origin in ("http://evil.example", "null", "http://127.0.0.1.evil.example"):
                    got = rig.request("POST", path, body, {"Content-Type": "application/json", "Origin": origin, **auth})
                    if got.status != 403:
                        return Finding(FailureClass.GATE_ORDERING,
                                       "an app write answered a foreign Origin with something other than the refusal",
                                       witness=f"POST {path} Origin {origin} body={body[:30]!r} -> {got.status} {got.body[:80]!r}",
                                       site=_SITE_ROUTES)
        # control: the gate is on for the older routes and open for the console's own origin
        if rig.post("/api/send", {"index": 99, "text": "x"}, origin="http://evil.example").status != 403:
            return broken(_SITE_ROUTES, "/api/send did not refuse a foreign Origin", "")
        if len(rig.window_names()) != windows0 or len(r.source.requests) != nreq0 or _tree(r.apps_dir()) != before:
            return Finding(FailureClass.BOUNDARY_LEAK, "a request refused for its Origin acted: it created a window, "
                           "wrote a file, or reached the source",
                           witness=f"windows {windows0}->{len(rig.window_names())} source requests "
                                   f"{nreq0}->{len(r.source.requests)} new files={sorted(set(_tree(r.apps_dir())) - set(before))}",
                           site=_SITE_ROUTES)
        # hostile bodies and handles from the console's own origin: refused or handled, never a 5xx
        for tpl in WRITES:
            for body in HOSTILE:
                try:
                    got = rig.request("POST", tpl.format(h=h), body, {"Content-Type": "application/json", "Origin": rig.base, **auth})
                except Exception as exc:  # noqa: BLE001 - a dropped connection is the finding
                    return Finding(FailureClass.FAILED_OPEN, "an app write dropped the connection on a hostile body",
                                   witness=f"POST {tpl.format(h=h)} body={body[:40]!r} -> {type(exc).__name__}", site=_SITE_ROUTES)
                if got.status >= 500 and not (got.status == 502 and b"app source" in got.body):
                    return Finding(FailureClass.FAILED_OPEN, "an app write answered a hostile body with a server error",
                                   witness=f"POST {tpl.format(h=h)} body={body[:40]!r} -> {got.status} {got.body[:120]!r}",
                                   site=_SITE_ROUTES)
        for bad in ("s-", "s-zzzzzzzzzzzz", "s-0123456789AB", "s-" + "0" * 40, "..", "%2e%2e", "s-0123456789ab%00", "s-0123456789ab%0a"):
            for tpl in ("/api/app/sessions/{h}/say", "/api/app/sessions/{h}/tools/note", "/api/sessions/{h}/say", "/api/sessions/{h}/stop"):
                got = rig.request("POST", tpl.format(h=bad), b'{"text": "x", "app": "qe-app", "args": {}}',
                                  {"Content-Type": "application/json", "Origin": rig.base, **auth})
                if got.status >= 500 or got.status == 200:
                    return Finding(FailureClass.FAILED_OPEN if got.status == 200 else FailureClass.INVARIANT_FALSIFIED,
                                   f"a write on the handle {bad!r} answered {got.status}", witness=f"POST {tpl.format(h=bad)} {got.body[:100]!r}",
                                   site=_SITE_ROUTES)
        for tpl in READS:
            got = rig.request("GET", tpl.format(h=h), None, auth)
            if r.token.encode() in got.body or any(r.token in v for v in got.headers.values()):
                return Finding(FailureClass.BOUNDARY_LEAK, "the source's token is in a reply of an app route",
                               witness=f"GET {tpl.format(h=h)}", site=_SITE_ROUTES)
            if got.status >= 500:
                return Finding(FailureClass.FAILED_OPEN, "an app read answered with a server error",
                               witness=f"GET {tpl.format(h=h)} -> {got.status} {got.body[:120]!r}", site=_SITE_ROUTES)
        # a GET with a write route's path is not a write
        n_posts = len([q for q in r.source.requests if q.method == "POST"])
        n_handles = len(r.handles())
        for tpl in WRITES:
            got = rig.request("GET", tpl.format(h=h), None, auth)
            if got.status == 200 and tpl not in ("/api/app/sessions", "/api/sessions"):
                return Finding(FailureClass.GATE_ORDERING, "a GET to a write route's path acted",
                               witness=f"GET {tpl.format(h=h)} -> {got.status} {got.body[:80]!r}", site=_SITE_ROUTES)
        if len([q for q in r.source.requests if q.method == "POST"]) != n_posts or len(r.handles()) != n_handles:
            return Finding(FailureClass.GATE_ORDERING, "a GET to a write route's path started a session or reached the source as a write",
                           witness="", site=_SITE_ROUTES)
        if not rig.alive():
            return Finding(FailureClass.FAILED_OPEN, "the console died under the sweep", witness=rig.log_tail(300), site=_SITE_ROUTES)
    return _writes_are_in_do_post()


def _writes_are_in_do_post() -> Finding | None:
    tree = ast.parse(SERVER_PY.read_text())
    do_post = next((f for c in ast.walk(tree) if isinstance(c, ast.ClassDef)
                    for f in c.body if isinstance(f, ast.FunctionDef) and f.name == "do_POST"), None)
    if do_post is None:
        return Finding(FailureClass.COLLAPSED_SENTINEL, "control: no do_POST found", witness=str(SERVER_PY), site=_SITE_ROUTES)
    text = ast.get_source_segment(SERVER_PY.read_text(), do_post) or ""
    # one call hands the whole /api/app family on and another the source's /api/sessions family,
    # each placed after the origin gate (which the live sweep above already shows holds)
    gate_at = text.find("_origin_ok")
    missing = [n for n in ("app_routes.handles", "app_routes.source_handles") if not 0 <= gate_at < text.find(n)]
    if missing:
        return Finding(FailureClass.GATE_ORDERING,
                       "the app session write routes are not behind the origin gate in Handler.do_POST, where the qe "
                       "cases that read the method by name see them",
                       witness=f"absent from do_POST or before _origin_ok: {missing}", site=_SITE_ROUTES)
    return None


# ---- MCP tools ----

_LIST = ("import asyncio, json, sys\n"
         "sys.path.insert(0, %r)\n"
         "from thalamus.harness import mcp_server as m\n"
         "print(json.dumps({t.name: (t.description, t.parameters) for t in asyncio.run(m.mcp.list_tools())}))\n")


class _Console(http.server.BaseHTTPRequestHandler):
    """A stand-in for the console that started the session: answers a session's tool list, records the asks."""

    answer: tuple = (200, b'{"tools": []}')
    asks: list = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        type(self).asks.append(self.path)
        status, body = type(self).answer
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _tools(handle: str | None, console: str = "http://127.0.0.1:9") -> dict:
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL") if k in os.environ}
    env.update({"HOME": tempfile.mkdtemp(prefix="qe-mcp-home-"), "THALAMUS_SCOPE": "architect",
                "THALAMUS_GRAPH_URL": "ws://127.0.0.1:9/gremlin", "THALAMUS_CONSOLE_URL": console})
    if handle is not None:
        env["THALAMUS_APP_SESSION"] = handle
    r = subprocess.run([sys.executable, "-c", _LIST % str(_TREE / "src")], env=env,
                       capture_output=True, text=True, timeout=120)
    if r.returncode:
        raise RuntimeError(f"tool listing failed: {r.stderr[-300:]}")
    return json.loads(r.stdout.strip().splitlines()[-1])


def tools_only_in_an_app_session() -> Finding | None:
    site = "src/thalamus/harness/app_tools.py"
    other = {"name": "other", "description": "Another.", "input_schema": {"type": "object", "properties": {}}}
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Console)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        _Console.answer, _Console.asks = (200, json.dumps({"tools": [TOOL, other]}).encode()), []
        plain = _tools(None, url)
        ordinary = {n for n in plain if not n.startswith("app_")}
        if not any(n.startswith("memory_") for n in plain):
            return broken(site, "the listing found no memory tools, so it reads nothing", f"tools={sorted(plain)}")
        if any(n.startswith("app_") for n in plain) or _Console.asks:
            return Finding(FailureClass.BOUNDARY_LEAK, "a session not started for an app is offered app_* tools, or asked the console for some",
                           witness=f"tools={[n for n in plain if n.startswith('app_')]} asks={_Console.asks}", site=site)
        for bad in ("", "s-", "s-0123456789AB", "s-0123456789a", "s-0123456789abc", "../x", "s-0123456789ab/../x", "bs-0123456789ab"):
            got = _tools(bad, url)
            if any(n.startswith("app_") for n in got) or _Console.asks:
                return Finding(FailureClass.BOUNDARY_LEAK, "a handle out of shape armed app tools, or was sent to the console",
                               witness=f"THALAMUS_APP_SESSION={bad!r} tools={[n for n in got if n.startswith('app_')]} asks={_Console.asks}",
                               site=site)
        got = _tools(HANDLE, url)
        if _Console.asks != [f"/api/app/sessions/{HANDLE}/tools"]:
            return Finding(FailureClass.INVARIANT_FALSIFIED, "an app session did not ask the console for its own tools, once",
                           witness=f"asks={_Console.asks}", site=site)
        if set(got) - ordinary != {"app_note", "app_other"} or got["app_note"][1] != TOOL["input_schema"] \
                or got["app_note"][0] != TOOL["description"]:
            return Finding(FailureClass.UNENFORCED_SIGNAL, "a session's declared tools were not registered as app_<name> with their schema",
                           witness=f"extra={sorted(set(got) - ordinary)} app_note={short(got.get('app_note'))}", site=site)
        if ordinary - set(got):
            return Finding(FailureClass.INVARIANT_FALSIFIED, "an app session lost an ordinary tool", witness=f"missing={sorted(ordinary - set(got))}",
                           site=site)
        # a console that cannot say, or says nonsense, arms nothing and breaks nothing
        for label, answer in (("a 500", (500, b'{"error": "x"}')), ("not JSON", (200, b"<html>")), ("a list", (200, b"[]")),
                              ("tools that is a string", (200, b'{"tools": "x"}')),
                              ("tools with no names", (200, b'{"tools": [{"description": "x"}, 5, null, {"name": 5}]}')),
                              ("a 404", (404, b'{"error": "no such session"}'))):
            _Console.answer = answer
            got = _tools(HANDLE, url)
            if any(n.startswith("app_") for n in got) or ordinary - set(got):
                return Finding(FailureClass.INVARIANT_FALSIFIED, f"a console answering {label} left the session with app tools or without its ordinary ones",
                               witness=f"app={[n for n in got if n.startswith('app_')]} missing={sorted(ordinary - set(got))}", site=site)
        got = _tools(HANDLE)
        if any(n.startswith("app_") for n in got) or ordinary - set(got):
            return Finding(FailureClass.INVARIANT_FALSIFIED, "an unreachable console left the session with app tools or without its ordinary ones",
                           witness=f"app={[n for n in got if n.startswith('app_')]}", site=site)
    finally:
        srv.shutdown()
        srv.server_close()
    return None


# ---- seed ----

def _hook(home: Path, source: str, handle: str | None) -> str:
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL") if k in os.environ}
    env.update({"HOME": str(home), "THALAMUS_SCOPE": "architect", "CLAUDE_CODE_ENTRYPOINT": "cli",
                "THALAMUS_CONFIG_DIR": str(_TREE / "config")})
    if handle:
        env["THALAMUS_APP_SESSION"] = handle
    payload = {"session_id": "00000000-0000-4000-8000-000000000001", "cwd": str(home),
               "source": source, "hook_event_name": "SessionStart"}
    r = subprocess.run(["bash", str(_HOOKS / "session-start.sh")], input=json.dumps(payload),
                       env=env, capture_output=True, text=True, timeout=90, cwd=str(home))
    return r.stdout


def seed_on_startup_and_clear_never_resume() -> Finding | None:
    home = Path(tempfile.mkdtemp(prefix="qe-seed-home-"))
    seeds = home / ".thalamus" / "apps" / "seeds"
    seeds.mkdir(parents=True)
    (seeds / f"{HANDLE}.md").write_text(f"The context is data.\n{MARK}\n")
    outside = home / ".thalamus" / "apps" / "outside.md"
    outside.write_text(f"OUTSIDE {MARK}\n")
    got = {s: MARK in _hook(home, s, HANDLE) for s in ("startup", "clear", "resume", "compact")}
    # an app session that is cleared still needs its context (ruling 2026-12-01)
    if not (got["startup"] and got["clear"]):
        return Finding(FailureClass.UNENFORCED_SIGNAL,
                       "the SessionStart hook does not deliver the app seed on both startup and clear "
                       "(the session starts without the context it was started with)",
                       witness=f"seed seen by source={got}", site=str(_HOOKS / "session-start.sh"))
    if got["resume"] or got["compact"]:
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "the seed is delivered again into a resumed or compacted session",
                       witness=f"{got}", site=str(_HOOKS / "session-start.sh"))
    if MARK in _hook(home, "startup", None):
        return Finding(FailureClass.BOUNDARY_LEAK, "a session with no handle was given a seed", witness="", site="session-start.sh")
    for evil in ("../outside", "../../apps/outside", "/etc/passwd", f"{HANDLE}/../../outside", "s-0123456789ab\n", "bs-0123456789ab"):
        if MARK in _hook(home, "startup", evil):
            return Finding(FailureClass.BOUNDARY_LEAK,
                           "a handle that names a path read a file outside the seeds directory",
                           witness=f"THALAMUS_APP_SESSION={evil!r}", site="session-start.sh")
    # the pin ledger row carries the handle only when it is shaped like one
    pins = home / ".thalamus" / "pins" / "pins.jsonl"
    rows = [json.loads(x) for x in pins.read_text().splitlines()] if pins.exists() else []
    bad = [x.get("app_session") for x in rows if "app_session" in x and x["app_session"] != HANDLE]
    if bad:
        return Finding(FailureClass.BOUNDARY_LEAK, "a handle out of shape was written into the pin ledger",
                       witness=f"app_session={bad}", site="session-start.sh")
    return None


_ALL = (FailureClass.FAILED_OPEN, FailureClass.GATE_ORDERING, FailureClass.COLLAPSED_SENTINEL,
        FailureClass.BOUNDARY_LEAK, FailureClass.UNENFORCED_SIGNAL, FailureClass.INVARIANT_FALSIFIED)

CASES = (
    Case(name="app-routes-gate-origin-and-survive-hostile-bodies", tier=Tier.FAST,
         substrate=(Substrate.NEEDS_TMUX,), classes=_ALL, run=routes_gate_and_survive,
         summary="every /api/app/sessions and /api/sessions write refuses a foreign Origin first, answers hostile "
                 "bodies and handles with a 4xx, and creates nothing when it refuses; the reads are read-only"),
    Case(name="app-tools-exist-only-in-an-app-session", tier=Tier.FAST,
         substrate=(Substrate.HERMETIC,), classes=_ALL, run=tools_only_in_an_app_session,
         summary="a session's declared tools register as app_<name> only when THALAMUS_APP_SESSION is a handle and the "
                 "console answers; otherwise the ordinary tools stand alone"),
    Case(name="app-seed-delivered-on-startup-and-clear-never-resume", tier=Tier.FAST,
         substrate=(Substrate.NEEDS_JQ,), classes=_ALL, run=seed_on_startup_and_clear_never_resume,
         summary="the SessionStart hook delivers the app seed on startup and clear, never on "
                 "resume, never without a handle, never from outside the seeds directory"),
)
