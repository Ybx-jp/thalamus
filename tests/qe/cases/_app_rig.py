"""The rig under the app-session cases. Not a case.

The console starts agent sessions for an app from a spec the app source writes
(docs/console-apps.md). The source reaches the console with its bearer token on `/api/host` and
`/api/sessions`; an app's frame reaches it through the host page on `/api/app/sessions`; a
session's own MCP server reaches it on `/api/app/sessions/<handle>/tools/<name>`. This module
stands up what a case needs around one console, so a case states the property and not the
plumbing:

- **A recording source** on a loopback port (`--app-source`). It lists three apps (`qe-app` and
  `qe-other`, which may start sessions, and `qe-plain`, which may not), plans a session from a
  frame's request with `Source.plan`, and answers a session's tool call with `Source.tool`. Every
  request that reaches it is kept (`Source.requests`), so "the console relayed nothing" is read
  off the source and not off the console's own account.
- **Checkouts** under the rig's `--scan` root: `alpha` and `beta`, each with an origin URL
  naming `qe-rig/alpha` and `qe-rig/beta`, and a directory for worktrees outside the scan root.
- **A stand-in agent** that leaves when typed `/exit`, as the real CLI does.

A session the console started is not live to the console until the agent's SessionStart hook has
written a pin-ledger row naming the handle and the pane; `AppsRig.pin()` writes that row the way
the hook does, so a case can drive the live half (`say`) against the stand-in.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import stat
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..model import FailureClass, Finding
from ._console_rig import Reply, Rig, RigFailed, SourceRequest, app_source, console_rig

SCOPE = "main"
APP = "qe-app"
OTHER = "qe-other"
PLAIN = "qe-plain"
PFX = "/v2/console/"
TOOL = {"name": "note", "description": "Record a note.",
        "input_schema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}}}
AGENT = """#!/bin/sh
printf 'STUB-AGENT %s\\n' "$(basename "$0")"
while IFS= read -r line; do
  [ "$line" = "/exit" ] && exit 0
  printf '%s\\n' "$line"
done
"""
JS = {"Content-Type": "application/json"}
_SPEC_KEYS = ("scope", "dir", "key", "label", "context", "instructions", "message", "tools")


def git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(cwd.parent),
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "qe", "GIT_AUTHOR_EMAIL": "qe@invalid",
           "GIT_COMMITTER_NAME": "qe", "GIT_COMMITTER_EMAIL": "qe@invalid"}
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, env=env, timeout=60)
    if check and r.returncode:
        raise RigFailed(f"git {' '.join(args)} in {cwd}: {r.stderr.strip()}")
    return r


@dataclass
class Source:
    """The recording app source. `plan(body)` answers `sessions/plan`; `tool(handle, name, body)` answers a
    session's tool call. Both return `(status, object)`; a case that needs another answer replaces them."""

    requests: list[SourceRequest] = field(default_factory=list)
    apps: list[dict] = field(default_factory=lambda: [
        {"id": APP, "title": "qe", "sessions": True}, {"id": OTHER, "title": "other", "sessions": True},
        {"id": PLAIN, "title": "plain"}])
    # An app's files, by file name: (content type, body). Served under `apps/<app>/files/<name>` with the
    # sandbox policy the documentation tells a source to send.
    files: dict = field(default_factory=dict)
    file_csp: str = ("sandbox allow-scripts; default-src 'none'; script-src 'self'; connect-src 'self'; "
                     "style-src 'self' 'unsafe-inline'")
    spec_for: object = None   # set by the rig: (request) -> spec
    plan: object = None
    tool: object = None

    def __post_init__(self):
        self.plan = self._plan
        self.tool = self._tool

    def _plan(self, body: dict):
        req = body.get("request") if isinstance(body, dict) else None
        return 200, {"spec": self.spec_for(req if isinstance(req, dict) else {})}

    def _tool(self, handle: str, name: str, body: dict):
        text = ((body or {}).get("args") or {}).get("text", "")
        return 200, {"result": f"noted {text}"[:100], "event": {"noted": str(text)[:100]}}

    def respond(self, req: SourceRequest):
        self.requests.append(req)
        path = req.path.split("?", 1)[0]
        rest = path[len(PFX):] if path.startswith(PFX) else path
        try:
            body = json.loads(req.body or b"null") if req.method == "POST" else None
        except ValueError:
            body = None
        if rest == "apps" and req.method == "GET":
            return 200, JS, json.dumps({"apps": self.apps}).encode()
        m = re.fullmatch(r"apps/[^/]+/files/([^/]+)", rest)
        if m and req.method == "GET" and m.group(1) in self.files:
            ctype, text = self.files[m.group(1)]
            return 200, {"Content-Type": ctype, "Content-Security-Policy": self.file_csp}, text.encode()
        if rest == "sessions/plan" and req.method == "POST":
            status, obj = self.plan(body)
            return status, JS, obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        m = re.fullmatch(r"sessions/(s-[0-9a-f]{12})/tools/([a-z][a-z0-9_]*)", rest)
        if m and req.method == "POST":
            status, obj = self.tool(m.group(1), m.group(2), body)
            return status, JS, obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        return 404, JS, b'{"error":"not found"}'

    def posts(self, suffix: str = "") -> list[SourceRequest]:
        return [r for r in self.requests if r.method == "POST" and r.path.split("?")[0].endswith(suffix)]


@dataclass
class AppsRig:
    rig: Rig
    source: Source
    token: str
    alpha: Path
    beta: Path
    worktrees: Path

    # ---- the specs a source writes ----

    def spec(self, **over) -> dict:
        """A valid spec; a key set to `...` is left out."""
        s = {"scope": SCOPE, "dir": str(self.alpha), "label": "qe", "context": "Context.",
             "instructions": "Do the thing.", "message": "go", "tools": [TOOL]}
        s.update(over)
        return {k: v for k, v in s.items() if v is not ...}

    # ---- the source's calls: bearer token, no Origin ----

    def src(self, method: str, path: str, body=None, *, token: str | None = "", headers: dict | None = None,
            raw: bytes | None = None, timeout: float = 60) -> Reply:
        """The source's call. `token` None sends no Authorization; "" sends the right one."""
        h = {"Content-Type": "application/json", **(headers or {})}
        if token is not None and "Authorization" not in h:
            h["Authorization"] = "Bearer " + (token or self.token)
        data = raw if raw is not None else (json.dumps(body if body is not None else {}).encode()
                                            if method == "POST" else None)
        return self.rig.request(method, path, data, h, timeout=timeout)

    def start(self, app: str = APP, spec=..., **kw) -> Reply:
        return self.src("POST", "/api/sessions", {"app": app, "spec": self.spec() if spec is ... else spec}, **kw)

    # ---- the frame's calls through the host page: the console's own Origin ----

    def page(self, method: str, path: str, body=None, *, origin: str | None = "", raw: bytes | None = None,
             timeout: float = 60) -> Reply:
        """What the host page sends for a frame. `origin` None sends no Origin; "" the console's own."""
        h = {"Content-Type": "application/json"}
        if origin is not None:
            h["Origin"] = origin or self.rig.base
        data = raw if raw is not None else (json.dumps(body if body is not None else {}).encode()
                                            if method == "POST" else None)
        return self.rig.request(method, path, data, h, timeout=timeout)

    def plan(self, app: str, request, **kw) -> Reply:
        return self.page("POST", "/api/app/sessions", {"app": app, "request": request}, **kw)

    # ---- what the console holds ----

    def windows(self) -> int:
        return len(self.rig.window_names())

    def apps_dir(self) -> Path:
        return self.rig.home / ".thalamus" / "apps"

    def tree(self) -> list[str]:
        d = self.apps_dir()
        return sorted(str(p.relative_to(d)) for p in d.rglob("*")) if d.exists() else []

    def record(self, handle: str) -> dict:
        return json.loads((self.apps_dir() / "sessions" / f"{handle}.json").read_text())

    def handles(self) -> list[str]:
        d = self.apps_dir() / "sessions"
        return sorted(p.stem for p in d.glob("s-*.json")) if d.exists() else []

    def pin(self, handle: str) -> bool:
        """Write the pin-ledger row the SessionStart hook writes, naming the pane the console spawned for
        `handle` (the handle rides the window's argv), so the console sees the session as live."""
        out = self.rig.tmux("list-panes", "-a", "-F", "#{pane_id}\t#{pane_start_command}").stdout
        pane = next((ln.split("\t")[0] for ln in out.splitlines() if handle in ln), "")
        if not pane:
            return False
        pins = self.rig.home / ".thalamus" / "pins"
        pins.mkdir(parents=True, exist_ok=True)
        row = {"session_id": "00000000-0000-4000-8000-" + handle[2:], "scope": SCOPE, "tmux_pane": pane,
               "app_session": handle, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        with (pins / "pins.jsonl").open("a") as fh:
            fh.write(json.dumps(row) + "\n")
        return True


@contextlib.contextmanager
def apps_rig(*, extra_args: tuple[str, ...] = ()):
    """One console, one recording source, two checkouts with origins, the stand-in agent."""
    src = Source()
    holder: dict = {}

    def before(root: Path, projects: Path) -> None:
        for name in ("alpha", "beta"):
            repo = projects / name
            repo.mkdir(parents=True)
            git(repo, "init", "-q", "-b", "master")
            (repo / "README.md").write_text(name)
            git(repo, "add", "README.md")
            git(repo, "commit", "-q", "-m", "seed")
            git(repo, "remote", "add", "origin", f"https://github.com/qe-rig/{name}.git")
            holder[name] = repo
        holder["worktrees"] = root / "worktrees"
        holder["worktrees"].mkdir()

    with app_source(responder=src.respond) as js, console_rig(
            repos=(), before_start=before,
            extra_args=("--app-source", js.url, "--app-source-token-file", str(js.token_file), *extra_args)) as rig:
        p = rig.root / "bin" / "claude"
        p.write_text(AGENT)
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
        r = AppsRig(rig, src, js.token, holder["alpha"], holder["beta"], holder["worktrees"])
        src.spec_for = lambda req: r.spec(**{k: v for k, v in req.items() if k in _SPEC_KEYS})
        yield r


def short(v, n: int = 300) -> str:
    return re.sub(r"\s+", " ", str(v))[:n]


def broken(site: str, what: str, witness: str = "") -> Finding:
    """The control a refusal is read against did not hold, so the refusal says nothing."""
    return Finding(FailureClass.COLLAPSED_SENTINEL, "control: " + what, witness=witness, site=site)


def wait_until(pred, timeout: float = 8.0, interval: float = 0.2):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(interval)
    return bool(pred())
