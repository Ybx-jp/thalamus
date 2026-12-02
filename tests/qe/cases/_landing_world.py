"""A real sensorium server over a scratch instance, and the git around it. Not a case.

The landing feature's contract is split across two repositories: sensorium decides where a job
branch stands and does every git write (landing.py, gitrepo.py), the console only reads and
asks. These cases drive the sensorium half through its own front door, `sensorium serve`, over
HTTP with its bearer token, exactly as the console's jobs source does, against a scratch
instance repository the case builds with plain git. Nothing here imports sensorium: the
framework runs in its own checkout's interpreter, and the oracle reads the repository with git
itself, so a case that agrees with sensorium has agreed with git.

**The tree.** `QE_SENSORIUM_SRC` names the sensorium checkout (default `~/code/sensorium`).
`Substrate.NEEDS_SENSORIUM` is that checkout holding `landing.py` with a virtualenv beside it,
so a box without the framework, or with one older than the feature, skips naming what it
waits for rather than failing on an import.

**The job.** Every case declares the core job `phone-sync` with a `landing:` block, because the
registry accepts a block on any job and `phone-sync` ships in the framework itself, so no job
package has to be installed. Its branch is `jobs/phone-sync`, owned by `architect`.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

BRANCH = "jobs/phone-sync"
JOB = "phone-sync"
GIT_ENV = {"GIT_AUTHOR_NAME": "qe", "GIT_AUTHOR_EMAIL": "qe@example.invalid",
           "GIT_COMMITTER_NAME": "qe", "GIT_COMMITTER_EMAIL": "qe@example.invalid"}
DEFAULT_BLOCK = f"landing:\n  branches: [{BRANCH}]\n  owner: architect\n"


def tree() -> Path:
    return Path(os.environ.get("QE_SENSORIUM_SRC") or Path.home() / "code" / "sensorium")


def python() -> Path:
    return tree() / ".venv" / "bin" / "python"


def served() -> bool:
    """The checkout carries the landing feature and an interpreter that can run it."""
    return (tree() / "src" / "sensorium" / "landing.py").is_file() and python().is_file()


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def git(repo: Path, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                       env={**os.environ, **GIT_ENV})
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout.strip()


@dataclass
class World:
    root: Path
    home: Path
    env: dict[str, str]
    token: str = ""
    port: int = 0
    proc: subprocess.Popen | None = None
    log: Path = field(default_factory=Path)

    # ---- the instance, with plain git ----

    def commit(self, rel: str, text: str, message: str = "operator") -> str:
        """The operator commits a file on main, in the instance checkout."""
        p = self.home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        git(self.home, "add", rel)
        git(self.home, "commit", "-q", "-m", message)
        return git(self.home, "rev-parse", "HEAD")

    def job_commit(self, rel: str, text: str, message: str = "job work", branch: str = BRANCH) -> str:
        """A commit on a job branch, made the way a job's is: in a worktree of its own, never in
        the checkout of main. The branch starts at main when it does not exist."""
        wt = Path(tempfile.mkdtemp(prefix="jobwt-", dir=self.root))
        exists = bool(git(self.home, "rev-parse", "--verify", "-q", f"refs/heads/{branch}", check=False))
        if exists:
            git(self.home, "worktree", "add", "-q", "--detach", str(wt), branch)
        else:
            git(self.home, "worktree", "add", "-q", "--detach", str(wt), "main")
        try:
            (wt / rel).parent.mkdir(parents=True, exist_ok=True)
            (wt / rel).write_text(text)
            git(wt, "add", rel)
            git(wt, "commit", "-q", "-m", message)
            sha = git(wt, "rev-parse", "HEAD")
            git(self.home, "update-ref", f"refs/heads/{branch}", sha)
        finally:
            git(self.home, "worktree", "remove", "--force", str(wt), check=False)
        return sha

    def ref(self, name: str) -> str:
        return git(self.home, "rev-parse", "--verify", "-q", name, check=False)

    def tree_of(self, ref: str) -> str:
        return git(self.home, "rev-parse", f"{ref}^{{tree}}")

    def show(self, ref: str, rel: str) -> str:
        return subprocess.run(["git", "-C", str(self.home), "show", f"{ref}:{rel}"], capture_output=True, text=True).stdout

    def commits_on_main(self) -> int:
        return int(git(self.home, "rev-list", "--count", "main"))

    def refs(self) -> str:
        """Everything a read must leave alone: every ref, the worktree list and the checkout's status."""
        return "\n".join([git(self.home, "for-each-ref"), git(self.home, "worktree", "list", "--porcelain"),
                          git(self.home, "status", "--porcelain")])

    # ---- the server ----

    def req(self, method: str, path: str, body: object | None = None, query: str = "") -> tuple[int, dict]:
        url = f"http://127.0.0.1:{self.port}/v1/console/{path}" + (f"?{query}" if query else "")
        data = None if body is None else json.dumps(body).encode()
        r = urllib.request.Request(url, data=data, method=method,
                                   headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=60) as resp:
                return resp.status, json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw or b"{}")
            except ValueError:
                return e.code, {"_raw": raw[:300].decode(errors="replace")}

    def item_id(self) -> str:
        """The id the listing gives the job branch (never rebuilt by the case: the id is the server's to name)."""
        code, out = self.req("GET", "landing")
        for r in out.get("repos", []):
            for b in r["branches"]:
                if b["branch"] == BRANCH:
                    return b["id"]
        raise RuntimeError(f"{BRANCH} is not in the listing: {code} {out}")

    def item_id_of(self, branch: str) -> str:
        for r in self.req("GET", "landing")[1].get("repos", []):
            for b in r["branches"]:
                if b["branch"] == branch:
                    return b["id"]
        raise RuntimeError(f"{branch} is not in the listing")

    def row(self) -> dict | None:
        for r in self.req("GET", "landing")[1].get("repos", []):
            for b in r["branches"]:
                if b["branch"] == BRANCH:
                    return b
        return None

    def sql(self, statement: str, params: tuple = ()) -> None:
        """A row in the server's own database, written by the sensorium interpreter."""
        code = ("import sys,json; from sensorium import db, paths\n"
                "c=db.connect(paths.db_path()); a=json.loads(sys.argv[1]); c.execute(a[0], a[1]); c.commit()\n")
        r = subprocess.run([str(python()), "-I", "-c", code, json.dumps([statement, list(params)])],
                           capture_output=True, text=True, env=self.env, cwd=str(self.root))
        if r.returncode:
            raise RuntimeError(r.stderr[-600:])

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def _env(root: Path, home: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SENSORIUM_", "XDG_"))}
    env.update(GIT_ENV)
    env.update({"SENSORIUM_HOME": str(home), "SENSORIUM_TOKEN_FILE": str(root / "token"),
                "XDG_CONFIG_HOME": str(root / "xdg" / "config"), "XDG_DATA_HOME": str(root / "xdg" / "data"),
                "XDG_STATE_HOME": str(root / "xdg" / "state"), "XDG_CACHE_HOME": str(root / "xdg" / "cache"),
                "PYTHONPATH": str(tree() / "src"), "HOME": str(root / "home-dir")})
    return env


def build(block: str = DEFAULT_BLOCK, schema: int = 2, files: dict[str, str] | None = None) -> World:
    """A scratch instance repository on `main` with one tracked file per name in `files`
    (default a.txt, b.txt and a twenty-line c.txt, so two edits to it can be a clean merge), the `phone-sync` job carrying `block`, and no server yet."""
    root = Path(tempfile.mkdtemp(prefix="qe-landing-"))
    (root / "home-dir").mkdir()
    home = root / "instance"
    (home / "state" / "config" / "jobs.d").mkdir(parents=True)
    (home / "state" / "config" / "instance.toml").write_text(f"schema_version = {schema}\n")
    (home / "state" / "config" / "jobs.d" / f"{JOB}.yaml").write_text(f"schedule: weekly\n{block}")
    for name, text in (files or {"a.txt": "a 1\n", "b.txt": "b 1\n", "c.txt": "".join(f"c{i}\n" for i in range(1, 21))}).items():
        (home / name).write_text(text)
    subprocess.run(["git", "init", "-q", "-b", "main", str(home)], check=True, env={**os.environ, **GIT_ENV})
    git(home, "add", "-A")
    git(home, "commit", "-q", "-m", "init")
    return World(root=root, home=home, env=_env(root, home), log=root / "server.log")


def refusal(w: World) -> tuple[int | None, str]:
    """Start the server and return how it ended, for a configuration it must not start on.
    (None, "started") when it was still running after the wait: it accepted the configuration."""
    try:
        r = subprocess.run([str(python()), "-m", "sensorium.cli", "serve", "--host", "127.0.0.1", "--port", str(_port())],
                           capture_output=True, text=True, env=w.env, cwd=str(w.root), timeout=12)
    except subprocess.TimeoutExpired:
        return None, "started"
    return r.returncode, (r.stderr + r.stdout).strip()


def start(w: World) -> World:
    w.port = _port()
    logf = open(w.log, "wb")
    w.proc = subprocess.Popen([str(python()), "-m", "sensorium.cli", "serve", "--host", "127.0.0.1", "--port", str(w.port)],
                              env=w.env, cwd=str(w.root), stdout=logf, stderr=subprocess.STDOUT)
    deadline = time.time() + 30
    while time.time() < deadline:
        if w.proc.poll() is not None:
            raise RuntimeError(f"sensorium serve exited {w.proc.returncode}: {w.log.read_text()[-500:]}")
        tok = w.root / "token"
        if tok.exists() and tok.read_text().strip():
            w.token = tok.read_text().strip()
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{w.port}/v1/health", timeout=1).read()
                return w
            except OSError:
                pass
        time.sleep(0.1)
    w.stop()
    raise RuntimeError("sensorium serve did not come up in 30 s")


@contextmanager
def world(block: str = DEFAULT_BLOCK, schema: int = 2):
    """A running server over a fresh instance; torn down, with its scratch directory, on exit."""
    w = build(block, schema)
    try:
        yield start(w)
    finally:
        w.stop()
        shutil.rmtree(w.root, ignore_errors=True)


@contextmanager
def instance_only(block: str, schema: int = 2):
    w = build(block, schema)
    try:
        yield w
    finally:
        shutil.rmtree(w.root, ignore_errors=True)


def conflict(w: World) -> str:
    """The job and the operator change a.txt; the operator also adds d.txt. Returns the item id."""
    w.job_commit("a.txt", "a job\n", "job edit")
    w.commit("a.txt", "a main\n", "operator edit a")
    w.commit("d.txt", "d operator\n", "operator adds d")
    return w.item_id()


def resolve(w: World, prep: dict, text: str = "a resolved\n", message: str = "resolve") -> str:
    """What the resolving session does in the worktree it was given: merge main, resolve, commit."""
    wt = Path(prep["worktree"])
    subprocess.run(["git", "-C", str(wt), "merge", "main"], capture_output=True, env={**os.environ, **GIT_ENV})
    (wt / "a.txt").write_text(text)
    git(wt, "add", "a.txt")
    git(wt, "commit", "-q", "-m", message)
    return git(wt, "rev-parse", "HEAD")
