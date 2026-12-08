"""The board's console surface: its write routes, its MCP tools, its seed.

Contract: docs/console.md and docs/console-jobs-source.md §"Item cards" and §"What a source may
call back". Three cases, none needing a browser:

- `board-routes-gate-origin-and-survive-hostile-bodies`: every side-effecting route under
  `/api/board/` and `/api/items/` (a tap, a session start, say, close, the board tool call) refuses
  a foreign `Origin` before it reads a body, including when the caller proves itself with the
  jobs token and a fresh tap; answers a malformed or hostile body, kind or id with a 4xx and never
  a 5xx or a dropped connection; and creates nothing (a window, a file, a request to the source)
  when it refuses. Every GET route under `/api/board/` is read-only. Both families must sit behind
  `_origin_ok` in `Handler.do_POST`, where the existing qe cases read that method by name.
- `board-tools-exist-only-in-a-board-session`: the four `board_*` MCP tools register when
  `THALAMUS_BOARD_BINDING` is in the server's environment and not otherwise; the 12 older
  tools are there either way.
- `board-seed-delivered-on-startup-and-clear-never-resume`: the SessionStart hook prints the
  seed file named by the binding as context on `startup` and `clear`, and prints no seed on
  `resume` or `compact`; a session with no binding is given no seed; a binding that names a
  path (`../../x`) reads nothing outside the seeds directory.

`QE_THALAMUS_TREE=<checkout>` points the last two at a checkout still being built, the way
`QE_CONSOLE_SRC` does for the console.
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._board_rig import absent, items_rig
from ._console_rig import SERVER_PY

_TREE = Path(os.environ.get("QE_THALAMUS_TREE") or Path(__file__).resolve().parents[3])
_HOOKS = _TREE / "src/thalamus/harness/hooks/claude-code"
_SITE_ROUTES = "packages/thalamus-console/src/thalamus_console/server.py::Handler.do_POST"

BIND = "bs-0123456789ab"
MARK = "QE-SEED-MARKER-7f3a"
WRITES = ("/api/board/session", "/api/board/session/{b}/say", "/api/board/session/{b}/tool/act",
          "/api/board/items/qe-item/g1/do", "/api/items/qe-item/g1/sessions",
          "/api/items/qe-item/g1/sessions/{b}/say", "/api/items/qe-item/g1/sessions/{b}/close")
READS = ("/api/board/session?kind=qe-item&id=g1", "/api/board/session/{b}/feed?after=0.0",
         "/api/board/session/{b}/where", "/api/board/items/qe-item/g1/card",
         "/api/board/items/qe-item/g1/view/see", "/api/board/items/qe-item/g1/view/%00")
HOSTILE = (b"[]", b'"x"', b"null", b"{", b'{"item": 5}', b'{"item": {"kind": "../x", "id": 1}}',
           b'{"text": 1}', b'{"text": "' + b"A" * 3000 + b'"}', b'{"kind": ["decision"]}',
           b'{"scope": "../../etc"}', b'{"role": "' + b"A" * 5000 + b'"}', b'{"role": {"$gt": 1}}', b"\xff\xfe")
DO_HOSTILE = (b'{"action": 5}', b'{"action": "Send"}', b'{"action": "send;rm"}', b'{"action": "' + b"a" * 40 + b'"}',
              b'{"action": "send:100"}', b'{"action": "send", "scope": 5}', b'{"action": "send", "scope": ["a"]}',
              b'{"action": "send", "scope": "../../etc"}', b'{"action": "send", "scope": "nope"}',
              b'{"action": "send", "text": 5}', b'{"action": "send", "text": "' + b"A" * 70000 + b'"}',
              b'{"action": "send", "text": "a\\u0000b"}', b'{"action": null}', b"{}")


def _tree(root: Path) -> list[str]:
    if not root.exists():
        return []
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


# ---- routes ----

def routes_gate_and_survive() -> Finding | None:
    with items_rig() as r:
        rig = r.rig
        r.block("g1")
        if rig.post("/api/board/items/qe-item/g1/do", {"action": "send"}).status == 404 and \
                rig.get("/api/board/items/qe-item/g1/card").status == 404:
            return absent(_SITE_ROUTES, "POST /api/board/items/<kind>/<id>/do -> 404")
        if r.tap("g1").status != 200:
            return Finding(FailureClass.COLLAPSED_SENTINEL, "control: a tap from the console's own origin was "
                           "not accepted, so a 403 elsewhere reads nothing", witness="", site=_SITE_ROUTES)
        s = r.sessions("g1", body={"role": "r"})
        if s.status != 200:
            return Finding(FailureClass.COLLAPSED_SENTINEL, "control: the source's start call was not accepted",
                           witness=f"{s.status} {s.body[:100]!r}", site=_SITE_ROUTES)
        bind = s.json()["binding"]
        windows0, nreq0 = len(rig.window_names()), len(r.source.requests)
        board_dir = r.board_dir()
        before = _tree(board_dir)
        taps0 = {p: p.read_text() for p in board_dir.rglob("taps/**/*.json")}

        def paths(tpl):
            return tpl.format(b=bind)

        # the gate: a foreign Origin is refused whatever the body, before the body is read, and
        # whatever the caller proves (the sessions routes are shown the right token and a fresh tap)
        for tpl in WRITES:
            for body in (b'{"action": "send", "role": "r", "text": "x", "item": {"kind": "qe-item", "id": "g1"}}', b"{"):
                for origin in ("http://evil.example", "null", "http://127.0.0.1.evil.example"):
                    got = rig.request(
                        "POST", paths(tpl), body, {"Content-Type": "application/json", "Origin": origin,
                                                    "Authorization": "Bearer " + r.token})
                    if got.status != 403:
                        return Finding(FailureClass.GATE_ORDERING,
                                       "a board write answered a foreign Origin with something other than the refusal",
                                       witness=f"POST {paths(tpl)} Origin {origin} body={body[:30]!r} "
                                               f"-> {got.status} {got.body[:80]!r}", site=_SITE_ROUTES)
        # control: the gate is on for the older routes and open for the console's own origin
        if rig.post("/api/send", {"index": 99, "text": "x"}, origin="http://evil.example").status != 403:
            return Finding(FailureClass.COLLAPSED_SENTINEL, "control: /api/send did not refuse a "
                           "foreign Origin", witness="", site=_SITE_ROUTES)
        if len(rig.window_names()) != windows0 or len(r.source.requests) != nreq0 or _tree(board_dir) != before:
            return Finding(FailureClass.BOUNDARY_LEAK, "a request refused for its Origin acted: it created a window, "
                           "wrote a file, or reached the source",
                           witness=f"windows {windows0}->{len(rig.window_names())} source requests "
                                   f"{nreq0}->{len(r.source.requests)} new files={sorted(set(_tree(board_dir)) - set(before))}",
                           site=_SITE_ROUTES)
        # hostile bodies and ids from the console's own origin: refused or handled, never a 5xx
        for tpl in WRITES:
            for body in HOSTILE:
                try:
                    got = rig.post(paths(tpl), raw=body, origin=rig.base)
                except Exception as exc:  # noqa: BLE001 - a dropped connection is the finding
                    return Finding(FailureClass.FAILED_OPEN, "a board write dropped the connection on a hostile body",
                                   witness=f"POST {paths(tpl)} body={body[:40]!r} -> {type(exc).__name__}",
                                   site=_SITE_ROUTES)
                if got.status >= 500:
                    return Finding(FailureClass.FAILED_OPEN, "a board write answered a hostile body with a server error",
                                   witness=f"POST {paths(tpl)} body={body[:40]!r} -> {got.status} {got.body[:120]!r}",
                                   site=_SITE_ROUTES)
        for kind_id in ("../x/y", "qe-item/..", "QE/x", "qe-item/" + "a" * 65, "qe-item/a.b", "-x/y", "qe-item/%2e%2e",
                        "qe-item/a%00b", "qe-item/a%20b"):
            for verb, method in (("do", "POST"), ("card", "GET"), ("view/see", "GET")):
                got = rig.request(method, f"/api/board/items/{kind_id}/{verb}",
                                  b'{"action": "send"}' if method == "POST" else None,
                                  {"Content-Type": "application/json", "Origin": rig.base} if method == "POST" else {})
                if got.status >= 500 or got.status == 200:
                    return Finding(FailureClass.FAILED_OPEN if got.status == 200 else FailureClass.INVARIANT_FALSIFIED,
                                   "an item route answered a malformed kind or id with " + str(got.status),
                                   witness=f"{method} /api/board/items/{kind_id}/{verb} -> {got.body[:120]!r}",
                                   site=_SITE_ROUTES)
        for body in DO_HOSTILE:
            taps0 = {p: p.read_text() for p in board_dir.rglob("taps/**/*.json")}
            got = rig.post("/api/board/items/qe-item/g1/do", raw=body, origin=rig.base)
            if got.status >= 500:
                return Finding(FailureClass.FAILED_OPEN, "a tap with a hostile body answered a server error",
                               witness=f"body={body[:60]!r} -> {got.status} {got.body[:120]!r}", site=_SITE_ROUTES)
            if got.status != 200 and {p: p.read_text() for p in board_dir.rglob("taps/**/*.json")} != taps0:
                return Finding(FailureClass.INVARIANT_FALSIFIED, "a refused tap rewrote the tap record",
                               witness=f"body={body[:60]!r} -> {got.status}", site=_SITE_ROUTES)
        for tpl in READS:
            got = rig.get(paths(tpl))
            if got.status >= 500:
                return Finding(FailureClass.FAILED_OPEN, "a board read answered with a server error",
                               witness=f"GET {paths(tpl)} -> {got.status} {got.body[:120]!r}", site=_SITE_ROUTES)
        # a GET with a write route's path is not a write
        n_do = len([q for q in r.source.requests if q.method == "POST"])
        for tpl in ("/api/board/session", "/api/board/items/qe-item/g1/do", "/api/board/session/{b}/say",
                    "/api/board/session/{b}/tool/act"):
            got = rig.get(paths(tpl))
            if got.status == 200:
                return Finding(FailureClass.GATE_ORDERING, "a GET to a write route's path acted",
                               witness=f"GET {paths(tpl)} -> {got.status}", site=_SITE_ROUTES)
        if len([q for q in r.source.requests if q.method == "POST"]) != n_do:
            return Finding(FailureClass.GATE_ORDERING, "a GET to a write route's path reached the source as a write",
                           witness="", site=_SITE_ROUTES)
        if not rig.alive():
            return Finding(FailureClass.FAILED_OPEN, "the console died under the sweep",
                           witness=rig.log_tail(300), site=_SITE_ROUTES)
    return _writes_are_in_do_post()


def _writes_are_in_do_post() -> Finding | None:
    tree = ast.parse(SERVER_PY.read_text())
    do_post = next((f for c in ast.walk(tree) if isinstance(c, ast.ClassDef)
                    for f in c.body if isinstance(f, ast.FunctionDef) and f.name == "do_POST"), None)
    if do_post is None:
        return Finding(FailureClass.COLLAPSED_SENTINEL, "control: no do_POST found",
                       witness=str(SERVER_PY), site=_SITE_ROUTES)
    text = ast.get_source_segment(SERVER_PY.read_text(), do_post) or ""
    # one call hands the whole /api/board family on and another the source's /api/items family,
    # each placed after the origin gate (which the live sweep above already shows holds)
    gate_at = text.find("_origin_ok")
    missing = [n for n in ("board_routes.handles", "board_items.source_handles") if not 0 <= gate_at < text.find(n)]
    if missing:
        return Finding(FailureClass.GATE_ORDERING,
                       "the board's write routes are not behind the origin gate in Handler.do_POST, where the qe "
                       "cases that read the method by name see them",
                       witness=f"absent from do_POST or before _origin_ok: {missing}", site=_SITE_ROUTES)
    return None


# ---- MCP tools ----

_LIST = ("import asyncio, json, sys\n"
         "sys.path.insert(0, %r)\n"
         "from thalamus.harness import mcp_server as m\n"
         "print(json.dumps(sorted(t.name for t in asyncio.run(m.mcp.list_tools()))))\n")


def _tools(binding: str | None) -> list[str]:
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL") if k in os.environ}
    env.update({"HOME": tempfile.mkdtemp(prefix="qe-mcp-home-"), "THALAMUS_SCOPE": "architect",
                "THALAMUS_GRAPH_URL": "ws://127.0.0.1:9/gremlin"})
    if binding:
        env["THALAMUS_BOARD_BINDING"] = binding
        env["THALAMUS_CONSOLE_URL"] = "http://127.0.0.1:9"
    r = subprocess.run([sys.executable, "-c", _LIST % str(_TREE / "src")], env=env,
                       capture_output=True, text=True, timeout=120)
    if r.returncode:
        raise RuntimeError(f"tool listing failed: {r.stderr[-300:]}")
    return json.loads(r.stdout.strip().splitlines()[-1])


def tools_only_in_a_board_session() -> Finding | None:
    plain, board = _tools(None), _tools(BIND)
    want = {"board_point", "board_suggest", "board_scratch", "board_act"}
    if not any(n.startswith("memory_") for n in plain):
        return Finding(FailureClass.COLLAPSED_SENTINEL,
                       "control: the listing found no memory tools, so it reads nothing",
                       witness=f"tools={plain}", site="src/thalamus/harness/mcp_server.py")
    if any(n.startswith("board_") for n in plain):
        return Finding(FailureClass.BOUNDARY_LEAK,
                       "a session not started from the board is offered board_* tools",
                       witness=f"tools={[n for n in plain if n.startswith('board_')]}",
                       site="src/thalamus/harness/mcp_server.py")
    if not want <= set(board):
        return Finding(FailureClass.UNENFORCED_SIGNAL,
                       "a session started from the board does not get the four board tools",
                       witness=f"missing={sorted(want - set(board))}; with binding: "
                               f"{[n for n in board if not n.startswith('memory_')]}",
                       site="src/thalamus/harness/mcp_server.py")
    if set(plain) - set(board):
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "a board session lost an ordinary tool",
                       witness=f"missing={sorted(set(plain) - set(board))}",
                       site="src/thalamus/harness/mcp_server.py")
    return None


# ---- seed ----

def _hook(home: Path, source: str, binding: str | None) -> str:
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL") if k in os.environ}
    env.update({"HOME": str(home), "THALAMUS_SCOPE": "architect", "CLAUDE_CODE_ENTRYPOINT": "cli",
                "THALAMUS_CONFIG_DIR": str(_TREE / "config")})
    if binding:
        env["THALAMUS_BOARD_BINDING"] = binding
    payload = {"session_id": "00000000-0000-4000-8000-000000000001", "cwd": str(home),
               "source": source, "hook_event_name": "SessionStart"}
    r = subprocess.run(["bash", str(_HOOKS / "session-start.sh")], input=json.dumps(payload),
                       env=env, capture_output=True, text=True, timeout=90, cwd=str(home))
    return r.stdout


def seed_on_startup_and_clear_never_resume() -> Finding | None:
    home = Path(tempfile.mkdtemp(prefix="qe-seed-home-"))
    seeds = home / ".thalamus" / "board" / "seeds"
    seeds.mkdir(parents=True)
    (seeds / f"{BIND}.md").write_text(f"The item is data.\n{MARK}\n")
    outside = home / ".thalamus" / "board" / "outside.md"
    outside.write_text(f"OUTSIDE {MARK}\n")
    got = {s: MARK in _hook(home, s, BIND) for s in ("startup", "clear", "resume", "compact")}
    # a board session that is cleared still needs its item (ruling 2026-12-01)
    if not (got["startup"] and got["clear"]):
        return Finding(FailureClass.UNENFORCED_SIGNAL,
                       "the SessionStart hook does not deliver the board seed on both startup and clear "
                       "(the session starts without the item it was dispatched about)",
                       witness=f"seed seen by source={got}", site=str(_HOOKS / "session-start.sh"))
    if got["resume"] or got["compact"]:
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "the seed is delivered again into a resumed or compacted session",
                       witness=f"{got}", site=str(_HOOKS / "session-start.sh"))
    if MARK in _hook(home, "startup", None):
        return Finding(FailureClass.BOUNDARY_LEAK,
                       "a session with no binding was given a seed", witness="", site="session-start.sh")
    for evil in ("../outside", "../../board/outside", "/etc/passwd", f"{BIND}/../../outside"):
        if MARK in _hook(home, "startup", evil):
            return Finding(FailureClass.BOUNDARY_LEAK,
                           "a binding that names a path read a file outside the seeds directory",
                           witness=f"THALAMUS_BOARD_BINDING={evil!r}", site="session-start.sh")
    return None


_ALL = (FailureClass.FAILED_OPEN, FailureClass.GATE_ORDERING, FailureClass.COLLAPSED_SENTINEL,
        FailureClass.BOUNDARY_LEAK, FailureClass.UNENFORCED_SIGNAL, FailureClass.INVARIANT_FALSIFIED)

CASES = (
    Case(name="board-routes-gate-origin-and-survive-hostile-bodies", tier=Tier.FAST,
         substrate=(Substrate.NEEDS_TMUX,), classes=_ALL, run=routes_gate_and_survive,
         summary="every /api/board write refuses a foreign Origin first, answers hostile bodies "
                 "with a 4xx, and creates nothing when it refuses; the reads are read-only"),
    Case(name="board-tools-exist-only-in-a-board-session", tier=Tier.FAST,
         substrate=(Substrate.HERMETIC,), classes=_ALL, run=tools_only_in_a_board_session,
         summary="the four board_* MCP tools register only when THALAMUS_BOARD_BINDING is set"),
    Case(name="board-seed-delivered-on-startup-and-clear-never-resume", tier=Tier.FAST,
         substrate=(Substrate.NEEDS_JQ,), classes=_ALL, run=seed_on_startup_and_clear_never_resume,
         summary="the SessionStart hook delivers the board seed on startup and clear, never on "
                 "resume, never without a binding, never from outside the seeds directory"),
)
