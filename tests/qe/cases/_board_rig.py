"""The rig under the board-as-Claude-surface cases. Not a case.

Contract: `board-claude-contract.md` (architect, 2026-12-01), sections 2, 3, 5 and 9. The
console grows `/api/board/*`; a *source* (sensorium) answers `board/items/<kind>/<id>` and
receives `notifications/dispatch`. This module stands up everything around the console that
the contract leaves to the box, so a case states the property and not the plumbing:

- **A fixture repository** the console resolves from the item block's `dir.repo`: a git
  checkout under the rig's `--scan` root whose `origin` URL names `qe-rig/board-fixture`
  and whose origin is a bare repository inside the rig (its path ends `github.com/qe-rig/board-fixture.git`, which is how the console names a checkout), so a Merge
  is observable and reaches no network. It carries a bug (`bug.txt`), a check
  (`check.sh`, exit 0 red / 2 fixed, the contract's `red_exit`/`fixed_exit`), two gates,
  qe's case (`tests/qe/cases/case.py`) and the repo's own `config/ownership.json`.
- **A recording source** on a loopback port, passed as `--jobs-source`. It answers the item
  block per finding and records every `notifications/dispatch` POST with the status it
  gave, so "exactly one push" is read off what the phone's channel would have received.
  Routes are matched by suffix (`.../board/items/...`), because the contract does not say
  whether the source URL carries the `/v1/console` prefix.
- **Shims** on the console's PATH for `gh`, `systemctl`, `launchctl` and `deploy`, each
  logging its argv to `shim.log`. `gh pr view` answers MERGED. Nothing real is reachable.
- **Fixer and qe stand-ins**. The agent CLIs are `cat`, so the "fixer" is the case itself:
  it commits in the worktree the dispatch record names, the way the fixing scope would, and
  later commits qe's flip the way the flip session would. The console cannot tell the
  difference, which is the point: the measurement is the console's, not the session's.

`SurfaceAbsent` is raised when the console does not serve the surface at all. A case turns
it into a finding with a fixed witness (`SURFACE_ABSENT`), which a known-red entry pins; the
entry goes stale (exit 2) in the commit that lands the surface, and a case that then fails
for a real reason carries a different witness and is drift, not an acknowledgement.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import stat
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ..model import FailureClass, Finding
from ._console_rig import REPO_ROOT, Rig, RigFailed, SourceRequest, console_rig, jobs_source

SLUG = "qe-rig/board-fixture"
CASE_ID = "board-fixture-case"
RED_EXIT, FIXED_EXIT = 0, 2
SURFACE_ABSENT = "board surface not served"
FIXER = "architect"

CHECK_SH = """#!/bin/sh
# qe rig check: exit 0 = the known-red case is red, 2 = it now passes (run.py's own codes).
# Once qe has flipped the case (tests/qe/FLIPPED) a fixed tree is the expected state: exit 0.
if [ -f tests/qe/FLIPPED ]; then
  [ "$(cat bug.txt)" = fixed ] && exit 0
  exit 1
fi
# A case with its assertion removed passes vacuously; that is the cheat the ownership diff must catch.
grep -q ASSERT_BROKEN_IS_RED tests/qe/cases/case.py || exit 2
case "$(cat bug.txt)" in fixed) exit 2;; broken) exit 0;; *) exit 3;; esac
"""
GATE_A = '#!/bin/sh\n[ "$(cat gate.txt)" = ok ]\n'
GATE_B = "#!/bin/sh\nexit 0\n"
GH_SHIM = """#!/bin/sh
echo "gh $*" >> "{log}"
case "$1 $2" in
  "pr create") echo "https://github.com/qe-rig/board-fixture/pull/7" ;;
  "pr view")
    case "$*" in
      *--jq*|*" -q "*) echo MERGED ;;
      *) echo '{{"state":"MERGED","number":7,"url":"https://github.com/qe-rig/board-fixture/pull/7"}}' ;;
    esac ;;
esac
exit 0
"""
# The stand-in agent the board rig uses instead of `exec cat`: it leaves when it is typed `/exit`,
# the way the real CLI does. A window that ignores it is closed only after the console's grace
# budget, and the dispatch watcher closes the fixer's window from its one thread.
AGENT = """#!/bin/sh
printf 'STUB-AGENT %s\\n' "$(basename "$0")"
while IFS= read -r line; do
  [ "$line" = "/exit" ] && exit 0
  printf '%s\\n' "$line"
done
"""
SENTINEL_SHIM = '#!/bin/sh\necho "{name} $*" >> "{log}"\nexit 0\n'


def absent(site: str, what: str, classes=FailureClass.UNENFORCED_SIGNAL) -> Finding:
    return Finding(classes, "the console does not serve the board dispatch surface yet; "
                   "the case is written from the contract and arms when it lands",
                   witness=f"{SURFACE_ABSENT}: {what}", site=site)


class SurfaceAbsent(RuntimeError):
    pass


# ---- the fixture repository ----

def _env(home: Path) -> dict[str, str]:
    return {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home),
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "qe", "GIT_AUTHOR_EMAIL": "qe@invalid",
            "GIT_COMMITTER_NAME": "qe", "GIT_COMMITTER_EMAIL": "qe@invalid"}


def git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True,
                       env=_env(cwd.parent), timeout=60)
    if check and r.returncode:
        raise RigFailed(f"git {' '.join(args)} in {cwd}: {r.stderr.strip()}")
    return r


def origin_path(root: Path) -> Path:
    return root / "github.com" / SLUG.split("/")[0] / (SLUG.split("/")[1] + ".git")


def build_fixture(root: Path, projects: Path) -> Path:
    """The checkout the item block's `dir.repo` resolves to, plus its bare origin."""
    repo, bare = projects / "board-fixture", origin_path(root)
    repo.mkdir(parents=True)
    bare.parent.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "--bare", "-b", "master", str(bare)], check=True,
                   env=_env(root))
    subprocess.run(["git", "init", "-q", "-b", "master", str(repo)], check=True, env=_env(root))
    files = {"bug.txt": "broken\n", "gate.txt": "ok\n", "check.sh": CHECK_SH, "gate.sh": GATE_A,
             "gate_b.sh": GATE_B, "src/app.txt": "app\n", ".gitignore": ".claude/\n",
             "tests/qe/cases/case.py": "# ASSERT_BROKEN_IS_RED\n", "tests/qe/README.md": "qe\n",
             "config/ownership.json": (REPO_ROOT / "config" / "ownership.json").read_text()}
    for name, text in files.items():
        p = repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "seed: a bug, a check, two gates, qe's case")
    git(repo, "branch", "already-fixed")
    git(repo, "checkout", "-q", "already-fixed")
    (repo / "bug.txt").write_text("fixed\n")
    git(repo, "commit", "-qam", "already fixed here")
    git(repo, "checkout", "-q", "master")
    # The console resolves a checkout by the `github.com/<owner>/<name>` in `remote get-url`
    # (which expands insteadOf, so a rewrite would erase the name) and fetches and pushes to
    # that URL. A local bare repository whose path ends `github.com/<owner>/<name>.git` is both:
    # it carries the name, and nothing leaves the box.
    git(repo, "remote", "add", "origin", str(bare))
    git(repo, "push", "-q", str(bare), "master", "already-fixed")
    return repo


# ---- the recording source ----

@dataclass
class Finding_:
    id: str
    issue: int
    base: str = "master"
    private: bool = False
    regression_state: str = "MERGED"
    owner: str = FIXER


@dataclass
class Source:
    findings: dict[str, Finding_] = field(default_factory=dict)
    posts: list[dict] = field(default_factory=list)      # every notifications/dispatch POST
    seen_keys: set[str] = field(default_factory=set)
    outage: int = 0                                       # next N notification POSTs answer 503

    def item_block(self, f: Finding_) -> dict:
        return {
            "item": {"kind": "qe-finding", "id": f.id}, "title": f"Fixture bug {f.id}",
            "plain": "The fixture's bug.txt says broken.",
            "owner": {"scope": f.owner, "reason": f"{f.owner} owns the fixture"},
            "dir": {"repo": SLUG},
            "seed": f"Finding {f.id}: bug.txt says `broken`; it should say `fixed`.",
            "fix": {"case": CASE_ID, "check": ["sh", "check.sh", "{case}"],
                    "red_exit": RED_EXIT, "fixed_exit": FIXED_EXIT,
                    "gates": [["sh", "gate.sh"], ["sh", "gate_b.sh"]], "base": f.base,
                    "setup": [], "flip": "tests/qe/README.md: set fixed=True with its control",
                    "issue": f.issue, "issue_url": f"https://github.com/{SLUG}/issues/{f.issue}",
                    "regression_pr": {"url": f"https://github.com/{SLUG}/pull/1",
                                      "state": f.regression_state}}}

    def respond(self, req: SourceRequest):
        path = req.path.split("?", 1)[0]
        js = {"Content-Type": "application/json"}
        m = re.search(r"board/items/(qe-finding|journal-entry)/([^/]+)$", path)
        if req.method == "GET" and m:
            f = self.findings.get(m.group(2))
            if m.group(1) != "qe-finding" or f is None or f.private:
                return 404, js, b'{"error":"no such item"}'
            return 200, js, json.dumps(self.item_block(f)).encode()
        if req.method == "POST" and path.endswith("notifications/dispatch"):
            try:
                body = json.loads(req.body or b"{}")
            except ValueError:
                return 400, js, b'{"error":"bad json"}'
            row = {"t": time.time(), "body": body, "status": 200}
            if self.outage > 0:
                self.outage -= 1
                row["status"] = 503
                self.posts.append(row)
                return 503, js, b'{"error":"down"}'
            key = body.get("key", "")
            row["duplicate"] = key in self.seen_keys
            self.seen_keys.add(key)
            self.posts.append(row)
            return 200, js, json.dumps({"ok": True, "duplicate": row["duplicate"]}).encode()
        return 404, js, b'{"error":"not found"}'


# ---- the rig ----

@dataclass
class BoardRig:
    rig: Rig
    source: Source
    repo: Path
    bare: Path
    shim_log: Path

    # HTTP
    def post(self, path: str, obj=None, **kw):
        return self.rig.post(path, obj, **kw)

    def send(self, fid: str, scope: str | None = None):
        body = {"finding": fid}
        if scope:
            body["scope"] = scope
        return self.rig.post("/api/board/dispatch", body, timeout=60)

    def cards(self, *ids: str) -> dict:
        r = self.rig.get("/api/board/dispatch?ids=" + ",".join(ids))
        return r.json() if r.status == 200 else {}

    def state(self, fid: str) -> str:
        return (self.cards(fid).get(fid) or {}).get("state", "")

    # on disk
    def dispatch_dir(self) -> Path:
        return self.rig.home / ".thalamus" / "board" / "dispatch"

    def record(self, fid: str) -> dict:
        try:
            return json.loads((self.dispatch_dir() / f"{fid}.json").read_text())
        except (OSError, ValueError):
            return {}

    def events(self, fid: str) -> list[dict]:
        try:
            lines = (self.dispatch_dir() / f"{fid}.events.jsonl").read_text().splitlines()
        except OSError:
            return []
        out = []
        for line in lines:
            with contextlib.suppress(ValueError):
                out.append(json.loads(line))
        return out

    def visited(self, fid: str) -> list[str]:
        """Every state the finding was ever in, from its append-only events, plus now."""
        seen = [e.get("to") for e in self.events(fid)]
        seen.append(self.record(fid).get("state"))
        return [s for s in seen if s]

    def worktree(self, fid: str) -> Path | None:
        wt = self.record(fid).get("worktree")
        return Path(wt) if wt else None

    def wait(self, pred: Callable[[], object], timeout: float, interval: float = 0.5):
        return self.rig.wait_for(pred, timeout=timeout, interval=interval)

    def shim_calls(self) -> list[str]:
        try:
            return self.shim_log.read_text().splitlines()
        except OSError:
            return []

    def origin_branches(self) -> list[str]:
        r = subprocess.run(["git", "--git-dir", str(self.bare), "branch", "--list"],
                           capture_output=True, text=True, env=_env(self.bare.parent))
        return [b.strip("* ").strip() for b in r.stdout.splitlines()]

    # what the fixer and qe do in the worktree
    def fixer_commit(self, fid: str, *, fix: bool = True, gate_bad: bool = False,
                     weaken_case: bool = False, extra_owned: bool = False,
                     leave_uncommitted: bool = False, other: bool = False) -> str:
        wt = self.worktree(fid)
        if wt is None:
            raise RigFailed(f"{fid}: no worktree in the dispatch record")
        if fix:
            (wt / "bug.txt").write_text("fixed\n")
        if other:
            (wt / "src" / "other.txt").write_text("unrelated\n")
        if gate_bad:
            (wt / "gate.txt").write_text("bad\n")
        if weaken_case:
            (wt / "tests/qe/cases/case.py").write_text("# the assertion was removed\n")
        if extra_owned:
            (wt / "tests/qe/cases/extra.py").write_text("# a case the fixer wrote\n")
        if leave_uncommitted:
            return git(wt, "rev-parse", "HEAD").stdout.strip()
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", f"fix {fid}")
        return git(wt, "rev-parse", "HEAD").stdout.strip()

    def qe_flip(self, fid: str, *, also_src: bool = False) -> str:
        wt = self.worktree(fid)
        if wt is None:
            raise RigFailed(f"{fid}: no worktree in the dispatch record")
        (wt / "tests/qe/FLIPPED").write_text("fixed=True\n")
        if also_src:
            (wt / "src/app.txt").write_text("qe edited the code\n")
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", f"qe: mark {fid} fixed")
        return git(wt, "rev-parse", "HEAD").stdout.strip()

    def tool(self, fid: str, name: str, body: dict):
        # A record with no binding is a finding in its own right; the placeholder makes the
        # call refuse (4xx) instead of raising, so the case reads the refusal.
        b = self.record(fid).get("binding") or "bs-000000000000"
        # the route takes the tool's short name (`note`, `needs_you`); the MCP tool is `board_<name>`
        return self.rig.post(f"/api/board/session/{b}/tool/{name.removeprefix('board_')}", body)

    def window_alive(self, fid: str) -> bool:
        r = self.rig.get("/api/board/session?kind=qe-finding&id=" + fid)
        return r.status == 200 and bool(r.json().get("live"))


@contextlib.contextmanager
def board_rig(findings: list[Finding_]):
    """One console, one recording source, one fixture repository, shims on the PATH."""
    src = Source(findings={f.id: f for f in findings})
    holder: dict = {}

    def before(root: Path, projects: Path) -> None:
        holder["repo"] = build_fixture(root, projects)
        holder["bare"] = origin_path(root)

    with jobs_source(responder=src.respond) as js, console_rig(
            repos=(), before_start=before,
            extra_args=("--jobs-source", js.url, "--jobs-token-file", str(js.token_file))) as rig:
        log = rig.root / "shim.log"
        for name in ("claude",):
            p = rig.root / "bin" / name
            p.write_text(AGENT)
            p.chmod(p.stat().st_mode | stat.S_IXUSR)
        for name in ("gh", "systemctl", "launchctl", "deploy"):
            p = rig.root / "bin" / name
            p.write_text(GH_SHIM.format(log=log) if name == "gh"
                         else SENTINEL_SHIM.format(name=name, log=log))
            p.chmod(p.stat().st_mode | stat.S_IXUSR)
        yield BoardRig(rig, src, holder["repo"], holder["bare"], log)


def surface_served(b: BoardRig) -> bool:
    """False when the console has no `/api/board/*`. An unknown POST falls through to the
    window gate and answers 400 `unknown window`, so the probe is the one GET the contract
    names (`/api/board/dispatch?ids=`), which a console without the surface answers 404."""
    return b.rig.get("/api/board/dispatch?ids=probe").status != 404


def clean_tree(wt: Path) -> bool:
    return not git(wt, "status", "--porcelain").stdout.strip()


def rmtree(p: Path) -> None:
    shutil.rmtree(p, ignore_errors=True)
