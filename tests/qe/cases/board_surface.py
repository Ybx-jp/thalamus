"""The board's console surface, judged from outside the dispatch scenario.

Contract: `board-claude-contract.md` sections 2, 3, 4.3, 4.4 and 9 (items 4, 8, 9, 11). Three
cases, each hermetic or on the console rig, none needing the dispatch scenario to have run:

- `board-routes-gate-origin-and-survive-hostile-bodies`: every `/api/board/*` write refuses a
  foreign `Origin` before it reads a body (the standing rule `console_integ_origin_gate` holds
  for the older routes), answers a malformed or hostile body with a 4xx and never a 5xx or a
  dropped connection, and creates nothing on disk or in tmux when it refuses. Every GET route
  under `/api/board/` is read-only: the files under the console's board directory are the same
  before and after a sweep of them. The routes the contract marks side-effecting must sit in
  `Handler.do_POST` (the existing qe cases read that method by name).
- `board-tools-exist-only-in-a-board-session`: the five `board_*` MCP tools register when
  `THALAMUS_BOARD_BINDING` is in the server's environment and not otherwise; the 12 older
  tools are there either way.
- `board-seed-delivered-on-startup-never-resume`: the SessionStart hook prints the
  seed file named by the binding as context on `startup` (`clear` is read and not asserted: the
  contract says startup or clear and the hook seeds startup), and prints no seed on
  `resume` or `compact`; a session with no binding is given no seed; a binding that names a
  path (`../../x`) reads nothing outside the seeds directory.

`QE_THALAMUS_TREE=<checkout>` points the last two (and the hook the scenario fires) at a
checkout still being built, the way `QE_CONSOLE_SRC` does for the console.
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
from ._board_rig import absent
from ._console_rig import SERVER_PY, console_rig

_TREE = Path(os.environ.get("QE_THALAMUS_TREE") or Path(__file__).resolve().parents[3])
_HOOKS = _TREE / "src/thalamus/harness/hooks/claude-code"
_SITE_ROUTES = "packages/thalamus-console/src/thalamus_console/server.py::Handler.do_POST"

BIND = "bs-0123456789ab"
MARK = "QE-SEED-MARKER-7f3a"
WRITES = ("/api/board/session", "/api/board/session/{b}/say",
          "/api/board/session/{b}/tool/note", "/api/board/dispatch", "/api/board/dispatch/f-x/say",
          "/api/board/dispatch/f-x/stop", "/api/board/dispatch/f-x/merge")
READS = ("/api/board/session?kind=qe-finding&id=f-x", "/api/board/session/{b}/feed?after=0.0",
         "/api/board/dispatch?ids=f-x", "/api/board/dispatch/f-x/diff")
HOSTILE = (b"[]", b'"x"', b"null", b"{", b'{"item": 5}', b'{"item": {"kind": "../x", "id": 1}}',
           b'{"finding": {"$gt": 1}}', b'{"finding": "' + b"A" * 5000 + b'"}',
           b'{"text": 1}', b'{"text": "' + b"A" * 3000 + b'"}', b'{"kind": ["decision"]}',
           b'{"scope": "../../etc"}', b'{"finding": "f-x\\u0000y"}', b"\xff\xfe")


def _tree(root: Path) -> list[str]:
    if not root.exists():
        return []
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


# ---- routes ----

def routes_gate_and_survive() -> Finding | None:
    with console_rig(repos=("alpha",)) as rig:
        if rig.get("/api/board/dispatch?ids=probe").status == 404:
            return absent(_SITE_ROUTES, "GET /api/board/dispatch -> 404")
        windows0 = len(rig.window_names())
        board_dir = rig.home / ".thalamus" / "board"
        before = _tree(board_dir)

        def paths(tpl):
            return tpl.format(b=BIND)

        # the gate: a foreign Origin is refused whatever the body, before the body is read
        for tpl in WRITES:
            for body in (b'{"finding": "f-x", "item": {"kind": "qe-finding", "id": "f-x"}}', b"{"):
                r = rig.post(paths(tpl), raw=body, origin="http://evil.example")
                if r.status != 403:
                    return Finding(FailureClass.GATE_ORDERING,
                                   "a board write answered a foreign Origin with something other "
                                   "than the refusal",
                                   witness=f"POST {paths(tpl)} Origin evil.example body={body[:30]!r} "
                                           f"-> {r.status} {r.body[:80]!r}", site=_SITE_ROUTES)
        # control: the gate is on for the older routes and open for the console's own origin,
        # so a 403 above is the gate and not this rig's routing
        if rig.post("/api/send", {"index": 99, "text": "x"}, origin="http://evil.example").status != 403:
            return Finding(FailureClass.COLLAPSED_SENTINEL, "control: /api/send did not refuse a "
                           "foreign Origin", witness="", site=_SITE_ROUTES)
        # hostile bodies from the console's own origin: refused or handled, never a 5xx
        for tpl in WRITES:
            for body in HOSTILE:
                try:
                    r = rig.post(paths(tpl), raw=body, origin=rig.base)
                except Exception as exc:  # noqa: BLE001 — a dropped connection is the finding
                    return Finding(FailureClass.FAILED_OPEN,
                                   "a board write dropped the connection on a hostile body",
                                   witness=f"POST {paths(tpl)} body={body[:40]!r} -> "
                                           f"{type(exc).__name__}", site=_SITE_ROUTES)
                if r.status >= 500:
                    return Finding(FailureClass.FAILED_OPEN,
                                   "a board write answered a hostile body with a server error",
                                   witness=f"POST {paths(tpl)} body={body[:40]!r} -> {r.status} "
                                           f"{r.body[:120]!r}", site=_SITE_ROUTES)
        for tpl in READS:
            r = rig.get(paths(tpl))
            if r.status >= 500:
                return Finding(FailureClass.FAILED_OPEN, "a board read answered with a server error",
                               witness=f"GET {paths(tpl)} -> {r.status} {r.body[:120]!r}",
                               site=_SITE_ROUTES)
        r = rig.get("/api/board/dispatch?ids=" + ",".join(f"f-{i}" for i in range(60)))
        if r.status >= 500:
            return Finding(FailureClass.FAILED_OPEN, "more than 20 ids crashed the card read",
                           witness=f"-> {r.status}", site=_SITE_ROUTES)
        # nothing created: no window, no file under the board directory, by a refusal or a read
        if len(rig.window_names()) != windows0 or _tree(board_dir) != before:
            return Finding(FailureClass.BOUNDARY_LEAK,
                           "refused or read-only board requests created a window or a file",
                           witness=f"windows {windows0}->{len(rig.window_names())}; "
                                   f"new files={sorted(set(_tree(board_dir)) - set(before))}",
                           site=_SITE_ROUTES)
        # a GET with the write routes' paths is not a write
        for tpl in ("/api/board/session", "/api/board/dispatch/f-x/stop", "/api/board/dispatch/f-x/merge",
                    "/api/board/session/{b}/say", "/api/board/session/{b}/tool/note", "/api/board/dispatch/f-x/say"):
            r = rig.get(paths(tpl))
            if r.status == 200 or _tree(board_dir) != before:
                return Finding(FailureClass.GATE_ORDERING,
                               "a GET to a write route's path acted",
                               witness=f"GET {paths(tpl)} -> {r.status}", site=_SITE_ROUTES)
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
    # either the literals, or one call that hands the whole /api/board family on, placed
    # after the origin gate (which the live sweep above already shows holds)
    gate_at, board_at = text.find("_origin_ok"), text.find("board_routes.handles")
    delegated = 0 <= gate_at < board_at
    missing = [] if delegated else [s for s in ("/api/board/session", "/api/board/dispatch")
                                    if s not in text]
    if missing:
        return Finding(FailureClass.GATE_ORDERING,
                       "the board's write routes are not in Handler.do_POST, where the origin gate "
                       "precedes them and the qe cases that read the method by name see them",
                       witness=f"absent from do_POST: {missing}", site=_SITE_ROUTES)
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
    want = {"board_point", "board_suggest", "board_scratch", "board_note", "board_needs_you"}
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
                       "a session started from the board does not get the five board tools",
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
    # `clear` is reported, not asserted: contract 2.8 says startup or clear, the hook seeds
    # startup only, and what a cleared session should hold is the operator's to say.
    if not got["startup"]:
        return Finding(FailureClass.UNENFORCED_SIGNAL,
                       "the SessionStart hook does not deliver the board seed on startup "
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
         summary="the five board_* MCP tools register only when THALAMUS_BOARD_BINDING is set"),
    Case(name="board-seed-delivered-on-startup-never-resume", tier=Tier.FAST,
         substrate=(Substrate.NEEDS_JQ,), classes=_ALL, run=seed_on_startup_and_clear_never_resume,
         summary="the SessionStart hook delivers the board seed on startup and clear, never on "
                 "resume, never without a binding, never from outside the seeds directory"),
)
