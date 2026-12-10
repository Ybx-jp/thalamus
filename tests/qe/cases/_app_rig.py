"""The rig under the app-session cases and the item sessions API. Not a case.

An app a jobs source serves taps an item's card and, after the tap, that source drives the
item's sessions through `/api/items/<kind>/<id>/sessions`. This module stands up what a case
needs around one console, so a case states the property and not the plumbing:

- **A recording source** on a loopback port (`--jobs-source`) that serves item blocks and
  answers a tap with a card. Every request that reaches it is kept, so "the console relayed
  nothing" is read off the source and not off the console's own account.
- **Checkouts** under the rig's `--scan` root: `alpha` and `beta`, each with an origin URL
  naming `qe-rig/alpha` and `qe-rig/beta` (the console names a checkout by that URL; nothing
  is fetched), and a directory for worktrees outside the scan root.
- **A stand-in agent** that leaves when typed `/exit`, as the real CLI does.

`absent` is the finding a case returns when the surface it measures is not served.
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
from ._console_rig import Rig, RigFailed, SourceRequest, console_rig, jobs_source

SURFACE_ABSENT = "app session surface not served"
KIND = "qe-item"
OWNER = "architect"
AGENT = """#!/bin/sh
printf 'STUB-AGENT %s\\n' "$(basename "$0")"
while IFS= read -r line; do
  [ "$line" = "/exit" ] && exit 0
  printf '%s\\n' "$line"
done
"""


def absent(site: str, what: str, classes=FailureClass.UNENFORCED_SIGNAL) -> Finding:
    return Finding(classes, "the console does not serve the app session surface; "
                   "the case is written from the contract and arms when it lands",
                   witness=f"{SURFACE_ABSENT}: {what}", site=site)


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
    """The recording jobs source. `blocks[(kind, id)]` is what `GET board/items/<kind>/<id>` serves;
    a tap (`POST .../do`) answers `card`. `findings` is kept for callers that only need a 404 source."""

    blocks: dict[tuple[str, str], object] = field(default_factory=dict)
    findings: dict = field(default_factory=dict)
    card: dict = field(default_factory=lambda: {"heading": "ok", "tone": "plain", "actions": []})
    requests: list[SourceRequest] = field(default_factory=list)

    def respond(self, req: SourceRequest):
        self.requests.append(req)
        path = req.path.split("?", 1)[0]
        js = {"Content-Type": "application/json"}
        m = re.search(r"board/items/([a-z][a-z0-9-]*)/([^/]+)(/do)?$", path)
        if m and req.method == "POST" and m.group(3):
            return 200, js, json.dumps(self.card).encode()
        if m and req.method == "GET" and not m.group(3):
            block = self.blocks.get((m.group(1), m.group(2)))
            if block is not None:
                return 200, js, json.dumps(block).encode()
        return 404, js, b'{"error":"not found"}'

    def dos(self) -> list[SourceRequest]:
        """Requests that would be taps if the source took them: a POST whose path, normalised,
        ends `board/items/<kind>/<id>/do`."""
        import posixpath

        return [r for r in self.requests if r.method == "POST"
                and re.search(r"board/items/[^/]+/[^/]+/do$", posixpath.normpath(r.path.split("?", 1)[0]))]


@dataclass
class ItemsRig:
    rig: Rig
    source: Source
    token: str
    alpha: Path
    beta: Path
    worktrees: Path

    def block(self, ident: str, *, dir: dict | None = None, owner: str = OWNER, kind: str = KIND) -> dict:
        b = {"item": {"kind": kind, "id": ident}, "title": f"Item {ident}", "plain": "p",
             "owner": {"scope": owner, "reason": "r"}, "dir": {"path": str(self.alpha)} if dir is None else dir,
             "seed": f"Item {ident}."}
        self.source.blocks[(kind, ident)] = b
        return b

    def tap(self, ident: str, kind: str = KIND):
        return self.rig.post(f"/api/app/items/{kind}/{ident}/do", {"action": "send"}, timeout=60)

    def sessions(self, ident: str, *, method: str = "POST", suffix: str = "", body: dict | None = None,
                 token: str | None = "", kind: str = KIND, headers: dict | None = None):
        """The source's call. `token` None sends no Authorization; "" sends the right one."""
        h = {"Content-Type": "application/json", **(headers or {})}
        if token is not None and "Authorization" not in h:
            h["Authorization"] = "Bearer " + (token or self.token)
        data = json.dumps(body if body is not None else {}).encode() if method == "POST" else None
        return self.rig.request(method, f"/api/items/{kind}/{ident}/sessions{suffix}", data, h, timeout=60)

    def windows(self) -> int:
        return len(self.rig.window_names())

    def apps_dir(self) -> Path:
        return self.rig.home / ".thalamus" / "apps"

    def tap_file(self, ident: str, kind: str = KIND) -> Path:
        return self.apps_dir() / "taps" / kind / f"{ident}.json"

    def bindings(self) -> list[str]:
        d = self.apps_dir() / "bindings"
        return sorted(p.name for p in d.glob("*.json")) if d.exists() else []


@contextlib.contextmanager
def items_rig():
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

    with jobs_source(responder=src.respond) as js, console_rig(
            repos=(), before_start=before,
            extra_args=("--jobs-source", js.url, "--jobs-token-file", str(js.token_file))) as rig:
        p = rig.root / "bin" / "claude"
        p.write_text(AGENT)
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
        yield ItemsRig(rig, src, js.token, holder["alpha"], holder["beta"], holder["worktrees"])


def wait_until(pred, timeout: float = 8.0, interval: float = 0.2):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(interval)
    return bool(pred())
