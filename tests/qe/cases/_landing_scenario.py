"""One timeline of a job branch landing through the real console, run once, read by many cases. Not a case.

A real `sensorium serve` over a scratch instance (`_landing_world`), a real `thalamus console`
whose `--jobs-source` is that server (`_console_rig`), the stand-in agent the board rig uses, and
the case itself as the resolving session: it commits in the worktree the dispatch record names,
the way the scope would, and the console measures it. The measurements are the console's and
sensorium's, not the stand-in's, which is why the stand-in may be this simple.

The clock matters: the console's watcher looks every 10 s and its escalation pass every 60 s
(`board_dispatch.Watcher`), and a push is read off sensorium's own `/v1/notifications`, so the
timeline cannot be shortened by a fake clock without removing the thing under test.

    A  a conflict nobody has sent: one push (the first escalation pass), and still one after a job
       commit on the branch and a second pass
    B  sends refused: a branch waiting on edits in progress and one waiting for no job to merge it
       are sent through both console routes; nothing is spawned, recorded or prepared
    C  the conflict is sent, the operator has edits in progress in a file the resolution brings, the
       session resolves: the card is muted `merging`, naming the file, and no push goes out
    D  the operator commits the edit and taps Try merging now (through the console's jobs proxy):
       the card is `done` with the merge's sha; Undo through the console puts main's tree back
    E  the same branch conflicts again: a second push, as a new episode
"""

from __future__ import annotations

import json
import stat
import time
import urllib.request
from dataclasses import dataclass, field

from . import _landing_world as L
from ._board_rig import AGENT
from ._console_integ import run_session_start_hook
from ._console_rig import console_rig

BLOCK = ('landing:\n  branches: [jobs/phone-sync]\n  owner: architect\n  checks: [["true"]]\n')
BUDGET_S = 420.0
ESCALATE_S = 60.0


@dataclass
class Facts:
    absent: str = ""
    notes: list[str] = field(default_factory=list)
    failed: str = ""                                          # the step the timeline could not pass
    # A and E
    first_push_s: float = 0.0
    pushes_first: list[dict] = field(default_factory=list)
    pushes_after_commit: list[dict] = field(default_factory=list)
    pushes_new_episode: list[dict] = field(default_factory=list)
    episodes: list[str] = field(default_factory=list)
    # B
    refused: dict[str, dict] = field(default_factory=dict)    # label -> {"dispatch": (status, body), "start": (...)}
    windows_before: int = 0
    windows_after_refused: int = 0
    records_after_refused: list[str] = field(default_factory=list)
    resolvers_after_refused: str = ""
    # C
    send: tuple[int, dict] = (0, {})
    cards_merging: list[dict] = field(default_factory=list)   # every card seen while merging
    pushes_while_merging: list[dict] = field(default_factory=list)
    states_seen: list[str] = field(default_factory=list)
    # D
    main_tree_before_merge: str = ""
    tap: tuple[int, dict] = (0, {})
    done_card: dict = field(default_factory=dict)
    merged_record: dict = field(default_factory=dict)         # the dispatch record's `merged`
    merge_brought: int = -1                                   # git's count of the commits that merge brought in
    undo: tuple[int, dict] = (0, {})
    main_tree_after_undo: str = ""
    card_after_undo: dict = field(default_factory=dict)
    needs_card: dict = field(default_factory=dict)


_CACHE: list[Facts] = []


def facts() -> Facts:
    if not _CACHE:
        _CACHE.append(_run())
    return _CACHE[0]


def _j(r) -> dict:
    try:
        v = r.json()
        return v if isinstance(v, dict) else {"_": v}
    except ValueError:
        return {"_raw": r.body[:200].decode(errors="replace")}


def pending(w: L.World) -> list[dict]:
    rq = urllib.request.Request(f"http://127.0.0.1:{w.port}/v1/notifications?status=pending",
                                headers={"Authorization": f"Bearer {w.token}"})
    with urllib.request.urlopen(rq, timeout=20) as resp:
        return json.loads(resp.read())["notifications"]


def _run() -> Facts:
    f = Facts()
    block = BLOCK
    with L.world(block=block) as w:
        iid = L.conflict(w)                                    # jobs/phone-sync vs main on a.txt
        w.job_commit("c.txt", "".join("c job\n" if i == 1 else f"c{i}\n" for i in range(1, 21)), "the job changes c, line 1")
        w.job_commit("b.txt", "b quiet job\n", "a waiting branch", branch="jobs/quiet")
        w.job_commit("e.txt", "e clean job\n", "a clean waiting branch", branch="jobs/clean")
        (w.home / "b.txt").write_text("b operator edits in progress\n")       # jobs/quiet now waits on them
        ids = {r["branch"]: r["id"] for r in w.req("GET", "landing")[1]["repos"][0]["branches"]}
        if set(ids) != {"jobs/phone-sync", "jobs/quiet", "jobs/clean"}:
            f.failed = f"instrument: the listing names {sorted(ids)}"
            return f
        f.episodes.append(w.row()["episode"])
        qid, cid = ids["jobs/quiet"], ids["jobs/clean"]
        with console_rig(repos=(), extra_args=("--jobs-source", f"http://127.0.0.1:{w.port}",
                                               "--jobs-token-file", str(w.root / "token"))) as rig:
            agent = rig.root / "bin" / "claude"
            agent.write_text(AGENT)
            agent.chmod(agent.stat().st_mode | stat.S_IXUSR)
            probe = rig.get("/api/board/dispatch?kind=job-branch&ids=probe")
            if probe.status != 200:
                f.absent = f"GET /api/board/dispatch?kind=job-branch answered {probe.status}"
                return f
            dispatch_dir = rig.home / ".thalamus" / "board" / "dispatch"

            def cards() -> dict:
                return _j(rig.get(f"/api/board/dispatch?kind=job-branch&ids={iid}")).get(iid) or {}

            def pushes() -> list[dict]:
                return pending(w)

            # ---- A: one push for a conflict nobody sent
            t0 = time.monotonic()
            rig.wait_for(lambda: pushes(), timeout=45, interval=1.0)
            f.first_push_s = time.monotonic() - t0
            f.pushes_first = pushes()
            if not f.pushes_first:
                f.failed = "no push for an unsent conflict in 45 s"
                return f
            w.job_commit("d2.txt", "d2 job\n", "the job adds a commit while the conflict stands")
            f.episodes.append(w.row()["episode"])

            # ---- B: sends that must be refused
            f.windows_before = len(rig.window_names())
            for label, ident in (("waiting on edits in progress", qid), ("waiting for no job to merge it", cid),
                                 ("an id naming no branch", "instance--nothing-here")):
                f.refused[label] = {
                    "dispatch": (lambda r: (r.status, _j(r)))(rig.post("/api/board/dispatch", {"kind": "job-branch", "id": ident}, timeout=60)),
                    "start": (lambda r: (r.status, _j(r)))(rig.post("/api/board/session", {"item": {"kind": "job-branch", "id": ident}}, timeout=60))}
            f.windows_after_refused = len(rig.window_names())
            jb = dispatch_dir / "job-branch"
            f.records_after_refused = sorted(p.name for p in jb.glob("*.json")) if jb.is_dir() else []
            f.resolvers_after_refused = L.git(w.home, "worktree", "list", "--porcelain") + L.git(w.home, "for-each-ref", "refs/heads/resolve/")

            # a second escalation pass has to pass over the conflict before anything is read
            rig.wait_for(lambda: False, timeout=max(0.0, ESCALATE_S + 25 - (time.monotonic() - t0)), interval=1.0)
            f.pushes_after_commit = pushes()

            # ---- C: send it; the operator has edits in progress in a file the resolution brings
            (w.home / "c.txt").write_text("".join("c operator, line 20\n" if i == 20 else f"c{i}\n" for i in range(1, 21)))
            code, body = (lambda r: (r.status, _j(r)))(rig.post("/api/board/dispatch", {"kind": "job-branch", "id": iid}, timeout=90))
            f.send = (code, body)
            if code != 200:
                f.failed = f"Send of the conflict answered {code}"
                return f
            rec_path = dispatch_dir / "job-branch" / f"{iid}.json"
            rec = json.loads(rec_path.read_text())
            win = rig.wait_for(lambda: next((x for x in _j(rig.get("/api/panes")).get("windows", [])
                                             if x.get("cwd") == rec["worktree"]), None), timeout=20)
            if not win:
                f.failed = f"no window in the resolver worktree {rec['worktree']}"
                return f
            # the real SessionStart hook writes the pin ledger the console finds the session by
            run_session_start_hook(rig, pane_id=win["pane_id"], scope=rec["scope"], cwd=win["cwd"], from_pid=win["pane_pid"])
            before_resolution = len(pushes())
            L.resolve(w, {"worktree": rec["worktree"]})
            deadline = time.monotonic() + 100
            while time.monotonic() < deadline:
                c = cards()
                if c.get("state") and (not f.states_seen or f.states_seen[-1] != c["state"]):
                    f.states_seen.append(c["state"])
                if c.get("state") == "merging":
                    f.cards_merging.append(c)
                    if len(f.cards_merging) >= 14:                       # about 30 s of looking at it
                        break
                if c.get("state") in ("needs_you", "done", "stopped"):
                    f.needs_card = c
                    break
                time.sleep(2)
            f.pushes_while_merging = pushes()[before_resolution:]
            if not f.cards_merging:
                f.failed = f"the card never reached merging (states {f.states_seen})"
                return f

            # ---- D: the operator commits the edit and taps Try merging now
            L.git(w.home, "add", "c.txt")
            L.git(w.home, "commit", "-q", "-m", "operator: line 20")
            f.main_tree_before_merge = w.tree_of("main")
            code, body = (lambda r: (r.status, _j(r)))(rig.post(f"/api/jobs/landing/{iid}/merge", {}, timeout=60))
            f.tap = (code, body)
            deadline = time.monotonic() + 40
            while time.monotonic() < deadline:
                c = cards()
                if c.get("state") in ("done", "needs_you"):
                    break
                time.sleep(2)
            f.done_card = cards()
            if f.done_card.get("state") == "done":
                f.merged_record = json.loads(rec_path.read_text()).get("merged") or {}
                full = f.merged_record.get("full") or ""
                if full:
                    f.merge_brought = int(L.git(w.home, "rev-list", "--no-merges", "--count", f"{full}^1..{full}") or -1)
                code, body = (lambda r: (r.status, _j(r)))(rig.post(f"/api/board/dispatch/{iid}/undo", {"kind": "job-branch"}, timeout=60))
                f.undo = (code, body)
                f.main_tree_after_undo = w.tree_of("main")
                f.card_after_undo = cards()

            # ---- E: the same branch conflicts again
            n_before = len(pushes())
            w.job_commit("a.txt", "a second job\n", "the job works again")
            w.commit("a.txt", "a main again\n", "operator edits the same lines again")
            row = w.row()
            f.episodes.append(row["episode"] if row else "")
            rig.wait_for(lambda: len(pushes()) > n_before, timeout=ESCALATE_S + 25, interval=2.0)
            f.pushes_new_episode = pushes()
    return f
