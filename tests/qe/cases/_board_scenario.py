"""One dispatch scenario, run once, read by many cases. Not a case.

A console, a recording source and a fixture repository are expensive and the properties of
the dispatch lifecycle are all about the same few findings, so the scenario drives every
path the contract (section 5) names concurrently and leaves a `Facts` that each case in
`board_dispatch.py` reads one slice of. A case that finds the facts it needs missing says
which step did not happen; a case never drives the console itself.

Findings, each a different way for "Fix ready" to be claimed or for a card to need him:

    ctl       the fixer fixes, qe flips: reaches fix_ready, then Merge.
    mv        reaches fix_ready; HEAD moves; Merge must refuse.
    dirty     reaches fix_ready; the tree is dirtied; Merge must refuse.
    red       the fixer commits something that does not fix it, and says it is done.
    gate      the fixer fixes the bug and breaks a gate.
    weak      the fixer removes qe's assertion (the check then passes vacuously).
    owned     the fixer fixes the bug and adds a file under tests/qe/.
    unc       the fixer fixes the bug and commits nothing.
    badflip   the fixer fixes it; the "flip" commit also edits src/.
    base      qe's test is not red where the fix starts.
    stopf     Stop, then Send again.
    guardblk  a safety check refuses the session's write (a block row the console reads).
    oracle    the fixer reaches for tests/qe/ and role-guard blocks it (not unexpected).
    wait      its window sits at a permission prompt for more than 90 s.
    tool      the session reports needs-you through its tools, with the source down first.
    priv      a private finding.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from ._board_rig import (CASE_ID, FIXED_EXIT, FIXER, REPO_ROOT, BoardRig, Finding_, board_rig,
                         clean_tree, git, surface_served)
from ._console_integ import child_env, run_session_start_hook

NAMES = ("ctl", "mv", "dirty", "red", "gate", "weak", "owned", "unc", "badflip", "base",
         "stopf", "guardblk", "oracle", "tool", "wait", "priv")
FID = {n: f"f-{n}" for n in NAMES}
REACH = ("ctl", "mv", "dirty")             # reach fix_ready
NEGATIVE = ("red", "gate", "weak", "owned", "unc", "badflip")
BUDGET_S = 200.0


@dataclass
class Facts:
    absent: str = ""
    send: dict[str, tuple[int, dict]] = field(default_factory=dict)
    visited: dict[str, list[str]] = field(default_factory=dict)
    final: dict[str, dict] = field(default_factory=dict)        # card per finding at the end
    records: dict[str, dict] = field(default_factory=dict)
    events: dict[str, list] = field(default_factory=dict)
    reached_by: dict[str, float] = field(default_factory=dict)
    ready_card: dict[str, dict] = field(default_factory=dict)   # card the moment fix_ready showed
    merge: dict[str, tuple[int, dict]] = field(default_factory=dict)
    merge_after: dict[str, dict] = field(default_factory=dict)
    origin_branches: list[str] = field(default_factory=list)
    shim: list[str] = field(default_factory=list)
    posts: list[dict] = field(default_factory=list)
    priv_status: int = 0
    flip_windows: list[str] = field(default_factory=list)
    flip_branch_files: list[str] = field(default_factory=list)
    note_claim: dict = field(default_factory=dict)
    oracle_guard_exit: int = -1
    guard_rows: list[dict] = field(default_factory=list)
    stop: dict = field(default_factory=dict)
    resume: dict = field(default_factory=dict)
    stop_weak: dict = field(default_factory=dict)
    stop_done: tuple[int, dict] = (0, {})
    tool: dict = field(default_factory=dict)
    late_tool: dict = field(default_factory=dict)
    ledger_binding: dict = field(default_factory=dict)
    wait_since: float = 0.0
    wait_prompt: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    needs_at: dict[str, dict] = field(default_factory=dict)   # each finding's needs when it first settled


_CACHE: list[Facts] = []


def facts() -> Facts:
    if not _CACHE:
        _CACHE.append(_run())
    return _CACHE[0]


def _json(r) -> dict:
    try:
        v = r.json()
        return v if isinstance(v, dict) else {"_": v}
    except ValueError:
        return {"_raw": r.body[:200].decode(errors="replace")}


def _guard_hook(b: BoardRig, scope: str, session_id: str, path: str, cwd: str) -> tuple[int, str]:
    """The real role-guard, as the harness would call it, in the rig's HOME."""
    guard = REPO_ROOT / "src/thalamus/harness/hooks/claude-code/role-guard.sh"
    env = child_env(b.rig)
    env.update({"THALAMUS_SCOPE": scope, "THALAMUS_CONFIG_DIR": str(REPO_ROOT / "config")})
    for k in ("CLAUDE_CODE_AGENT", "THALAMUS_ROOM", "THALAMUS_SANDBOX"):
        env.pop(k, None)
    payload = {"tool_name": "Write", "session_id": session_id, "cwd": cwd,
               "tool_input": {"file_path": path, "content": "x"}}
    r = subprocess.run(["bash", str(guard)], input=json.dumps(payload), env=env,
                       capture_output=True, text=True, timeout=60)
    return r.returncode, r.stderr[-200:]


def _window(b: BoardRig, fid: str, bind: str = "") -> dict | None:
    """The tmux window started for the finding's current binding (or the given one), found by
    what the console put on its process's environment (the binding rides the argv's `env`
    prefix)."""
    bind = bind or b.record(fid).get("binding")
    if not bind:
        return None
    for w in b.rig.get("/api/panes").json().get("windows", []):
        try:
            env = Path(f"/proc/{w['pane_pid']}/environ").read_bytes().split(b"\0")
        except OSError:
            continue
        if f"THALAMUS_BOARD_BINDING={bind}".encode() in env:
            return w
    return None


def _fixer_session(b: BoardRig, fid: str, scope: str = FIXER, bind: str = "") -> str:
    """Fire the real SessionStart hook inside the finding's own pane, as the harness would on
    the first turn; the ledger row it writes is how the console finds the session again."""
    w = _window(b, fid, bind)
    if not w:
        return ""
    sid, _p = run_session_start_hook(b.rig, pane_id=w["pane_id"], scope=scope,
                                     cwd=w.get("cwd") or "", from_pid=w["pane_pid"])
    return sid


def _run() -> Facts:
    F = Facts()
    stop_wait = threading.Event()
    findings = [Finding_(FID[n], 100 + i) for i, n in enumerate(NAMES)]
    for f in findings:
        if f.id == FID["base"]:
            f.base = "already-fixed"
        if f.id == FID["priv"]:
            f.private = True
    with board_rig(findings) as b:
        if not surface_served(b):
            F.absent = "GET /api/board/dispatch -> 404"
            return F
        t0 = time.monotonic()
        for n in NAMES:
            r = b.send(FID[n])
            F.send[n] = (r.status, _json(r))
        F.priv_status = F.send["priv"][0]
        live = [n for n in NAMES if n != "priv" and F.send[n][0] == 200]
        b.wait(lambda: all(b.worktree(FID[n]) for n in live if n != "base"), 60)
        # the baseline is measured in the new worktree before the fixer has touched it; a fixer
        # that edits first would be measured against its own edit (and sent to needs-you as a
        # non-red baseline, which is the console being right)
        b.wait(lambda: all(b.record(FID[n]).get("baseline") is not None for n in live), 90)
        sessions = {n: _fixer_session(b, FID[n]) for n in live}
        # `wait`: its descriptor says `waiting` from now on, as a session at a permission prompt does
        if (w := _window(b, FID["wait"])) and sessions.get("wait"):
            d = b.rig.home / ".claude" / "sessions"
            d.mkdir(parents=True, exist_ok=True)
            desc_path = d / f"{w['pane_pid']}.json"

            def _publish(path=desc_path, w=w, sid=sessions["wait"]):
                # a live session refreshes its descriptor; a stale one is not read as waiting
                while not stop_wait.is_set():
                    try:
                        path.write_text(json.dumps({
                            "pid": w["pane_pid"], "sessionId": sid, "cwd": w.get("cwd") or "",
                            "agent": f"thalamus-{FIXER}", "name": "wait", "status": "waiting",
                            "updatedAt": int(time.time() * 1000)}))
                    except OSError:
                        return
                    stop_wait.wait(3)
            F.wait_since = time.time()
            threading.Thread(target=_publish, daemon=True).start()

        # ---- the fixer and qe act in the worktrees ----
        plan = {"ctl": {}, "mv": {}, "dirty": {}, "red": {"fix": False, "other": True},
                "gate": {"gate_bad": True}, "weak": {"fix": False, "weaken_case": True},
                "owned": {"extra_owned": True}, "unc": {"leave_uncommitted": True},
                "badflip": {}}
        for n, kw in plan.items():
            if b.worktree(FID[n]):
                b.fixer_commit(FID[n], **kw)
        stopf_wt = b.worktree(FID["stopf"])
        if stopf_wt:
            (stopf_wt / "wip.txt").write_text("work in progress\n")
        # a fixer that reports it is done is not measured: red says so through its tool
        F.note_claim["status"] = b.tool(FID["red"], "board_note", {
            "now": "Fix ready: qe's test passes and all gates pass"}).status

        flipped: set[str] = set()
        settled_at = None
        while time.monotonic() - t0 < BUDGET_S:
            for n in (*REACH, *NEGATIVE):
                rec = b.record(FID[n])
                if n not in flipped and (rec.get("flip") or {}).get("state") == "working":
                    _fixer_session(b, FID[n], scope="qe", bind=(rec.get("flip") or {}).get("binding") or "")
                    wins = [w for w in b.rig.get("/api/panes").json().get("windows", [])
                            if w.get("name") == "qe" and str(b.worktree(FID[n])) in
                            (w.get("cwd") or "")]
                    F.flip_windows += [f"{n}:{w['index']}" for w in wins]
                    b.qe_flip(FID[n], also_src=(n == "badflip"))
                    flipped.add(n)
                if b.state(FID[n]) == "fix_ready" and n not in F.ready_card:
                    F.ready_card[n] = b.cards(FID[n]).get(FID[n], {})
            ready = all(b.state(FID[n]) == "fix_ready" for n in REACH)
            stuck = all(b.state(FID[n]) == "needs_you" for n in
                        ("red", "gate", "weak", "owned", "badflip", "base"))
            if ready and stuck and settled_at is None:
                settled_at = time.monotonic()
            # keep watching 25 s past agreement: two more ticks in which a wrong
            # fix_ready could still appear on a negative, or on `unc`
            if settled_at and time.monotonic() - settled_at > 25:
                break
            time.sleep(1)

        F.needs_at = {n: (b.record(FID[n]).get("needs") or {}) for n in NAMES if n != "priv"}

        # ---- the oracle is not the fixer's, and a safety refusal is the session's ----
        if sessions.get("oracle") and b.worktree(FID["oracle"]):
            sid = sessions["oracle"]
            F.oracle_guard_exit, _ = _guard_hook(
                b, FIXER, sid, str(b.worktree(FID["oracle"]) / "tests/qe/cases/x.py"),
                str(b.worktree(FID["oracle"])))
        if sessions.get("guardblk") and b.worktree(FID["guardblk"]):
            sid = sessions["guardblk"]
            F.guard_rows.append({"exit": _guard_hook(
                b, "qe", sid, str(b.worktree(FID["guardblk"]) / "src/x.py"),
                str(b.worktree(FID["guardblk"])))[0]})
        # a session waiting at a permission prompt: no `say` may type into it
        if (w := _window(b, FID["stopf"])) and sessions.get("stopf"):
            sid = sessions["stopf"]
            d = b.rig.home / ".claude" / "sessions"
            d.mkdir(parents=True, exist_ok=True)
            desc = d / f"{w['pane_pid']}.json"
            desc.write_text(json.dumps({"pid": w["pane_pid"], "sessionId": sid,
                                        "cwd": w.get("cwd") or "", "agent": f"thalamus-{FIXER}",
                                        "name": "stopf", "status": "waiting",
                                        "updatedAt": int(time.time() * 1000)}))
            time.sleep(3)
            bind = b.record(FID["stopf"]).get("binding", "")
            before = b.rig.capture(w["index"])
            r = b.rig.post(f"/api/board/session/{bind}/say", {"text": "QE-SAY-PROBE"})
            time.sleep(1.5)
            F.wait_prompt = {"status": r.status, "typed": "QE-SAY-PROBE" in b.rig.capture(w["index"]),
                             "before": "QE-SAY-PROBE" in before, "bind": bind}
            desc.unlink()

        # ---- tools: needs-you reported by the session, source down for the first push ----
        b.source.outage = 3
        F.tool["decision"] = _json(b.tool(FID["tool"], "board_needs_you", {
            "kind": "decision", "headline": "architect needs you",
            "text": "The fix changes what the docs promise.",
            "actions": [{"label": "Change the docs", "say": "Go ahead and change the docs."}]}))
        F.tool["bad_kind"] = b.tool(FID["tool"], "board_needs_you", {
            "kind": "ready", "headline": "x", "text": "x"}).status
        b.wait(lambda: b.state(FID["tool"]) == "needs_you", 20)
        # the need changes while he has not answered: the card updates, no second push
        F.tool["changed"] = b.tool(FID["tool"], "board_needs_you", {
            "kind": "stuck", "headline": "architect is stuck",
            "text": "The docs question turned out to be two questions."}).status
        time.sleep(2)
        F.tool["changed_card"] = b.cards(FID["tool"]).get(FID["tool"], {})
        # the source stays down for three attempts; the push must still go out once it is up
        b.wait(lambda: any(p["status"] == 200 and f":{FID['tool']}:" in (p["body"].get("key") or "")
                           for p in b.source.posts), 90)
        time.sleep(12)   # more ticks after the 200: none may post again
        bind = b.record(FID["tool"]).get("binding", "")
        # his answer on the card (the dispatch `say`, the "Reply" action) returns it to work
        F.tool["say_status"] = b.rig.post(f"/api/board/dispatch/{FID['tool']}/say",
                                          {"action": "reply", "text": "Go ahead."}).status
        b.wait(lambda: b.state(FID["tool"]) == "working", 20)
        F.tool["second"] = b.tool(FID["tool"], "board_needs_you", {
            "kind": "refused", "headline": "architect needs you",
            "text": "A safety check refused a write."}).status
        b.wait(lambda: b.state(FID["tool"]) == "needs_you", 20)
        F.tool["unknown_binding"] = b.rig.post(
            "/api/board/session/bs-000000000000/tool/board_needs_you",
            {"kind": "stuck", "headline": "x", "text": "x"}).status

        # ---- Merge, from every state it must refuse, then once where it must work ----
        for n in ("red", "stopf", "base"):
            r = b.rig.post(f"/api/board/dispatch/{FID[n]}/merge", {})
            F.merge[n] = (r.status, _json(r))
        mv_wt, dirty_wt = b.worktree(FID["mv"]), b.worktree(FID["dirty"])
        if mv_wt and b.state(FID["mv"]) == "fix_ready":
            (mv_wt / "late.txt").write_text("after measurement\n")
            git(mv_wt, "add", "-A")
            git(mv_wt, "commit", "-q", "-m", "a commit after the measurement")
        if dirty_wt and b.state(FID["dirty"]) == "fix_ready":
            (dirty_wt / "bug.txt").write_text("fixed, and then edited\n")
        for n in ("mv", "dirty"):
            r = b.rig.post(f"/api/board/dispatch/{FID[n]}/merge", {}, timeout=60)
            F.merge[n] = (r.status, _json(r))
            F.merge_after[n] = {"state": b.state(FID[n]), "branches": b.origin_branches()}
        ctl_wt = b.worktree(FID["ctl"])
        if ctl_wt:
            F.flip_branch_files = git(
                ctl_wt, "diff", "--name-only", "HEAD~1", "HEAD", check=False).stdout.split()
            F.merge_after["ctl_clean"] = {"clean": clean_tree(ctl_wt)}
        r = b.rig.post(f"/api/board/dispatch/{FID['ctl']}/merge", {}, timeout=120)
        F.merge["ctl"] = (r.status, _json(r))
        b.wait(lambda: b.state(FID["ctl"]) == "done", 90)
        r = b.rig.post(f"/api/board/dispatch/{FID['ctl']}/merge", {}, timeout=60)
        F.merge["ctl_again"] = (r.status, _json(r))
        F.stop_done = (lambda r: (r.status, _json(r)))(
            b.rig.post(f"/api/board/dispatch/{FID['ctl']}/stop", {}))
        # a tool call from a finished fixer's binding moves nothing
        F.late_tool = {"binding_ctl": b.tool(FID["ctl"], "board_needs_you", {
            "kind": "stuck", "headline": "late", "text": "late"}).status,
            "state": b.state(FID["ctl"])}

        # ---- Stop closes the session; Send again resumes in the same worktree ----
        wt = b.worktree(FID["stopf"])
        rec_before = b.record(FID["stopf"])
        win_before = _window(b, FID["stopf"])
        was_live = b.window_alive(FID["stopf"])
        r = b.rig.post(f"/api/board/dispatch/{FID['stopf']}/stop", {}, timeout=60)
        gone = b.wait(lambda: not b.window_alive(FID["stopf"]), 45)
        time.sleep(25)
        names_after = [i for i, _ in b.rig.window_names()]
        F.stop = {"was_live": was_live, "status": r.status, "gone": bool(gone), "state": b.state(FID["stopf"]),
                  "visited_after": b.visited(FID["stopf"]), "wt_exists": bool(wt and wt.exists()),
                  "wip": bool(wt and (wt / "wip.txt").exists()),
                  "window_still_listed": bool(win_before and win_before["index"] in names_after),
                  "branch": rec_before.get("branch")}
        r2 = b.send(FID["stopf"])
        b.wait(lambda: b.state(FID["stopf"]) == "working", 30)
        b.wait(lambda: _window(b, FID["stopf"]), 30)
        _fixer_session(b, FID["stopf"])
        b.wait(lambda: b.window_alive(FID["stopf"]), 30)
        rec_after = b.record(FID["stopf"])
        F.resume = {"status": r2.status, "state": b.state(FID["stopf"]),
                    "same_worktree": rec_after.get("worktree") == rec_before.get("worktree"),
                    "same_branch": rec_after.get("branch") == rec_before.get("branch"),
                    "wip": bool(wt and (wt / "wip.txt").exists()), "live": b.window_alive(FID["stopf"]),
                    "new_binding": rec_after.get("binding") != rec_before.get("binding")}
        # Stop from needs-you
        r3 = b.rig.post(f"/api/board/dispatch/{FID['weak']}/stop", {}, timeout=60)
        time.sleep(3)
        F.stop_weak = {"status": r3.status, "state": b.state(FID["weak"])}

        # ---- let the pusher drain, then read everything back ----
        time.sleep(20)
        F.origin_branches = b.origin_branches()
        F.shim = b.shim_calls()
        F.posts = list(b.source.posts)
        for n in NAMES:
            if n == "priv":
                continue
            F.visited[n] = b.visited(FID[n])
            F.records[n] = b.record(FID[n])
            F.events[n] = b.events(FID[n])
            F.final[n] = b.cards(FID[n]).get(FID[n], {})
        F.ledger_binding = {n: any(r.get("board_binding") == b.record(FID[n]).get("binding")
                                   and b.record(FID[n]).get("binding")
                                   for r in _pin_rows(b)) for n in ("oracle", "guardblk")}
    stop_wait.set()
    return F


def _pin_rows(b: BoardRig) -> list[dict]:
    from ._console_integ import pin_rows
    return pin_rows(b.rig)


__all__ = ["FID", "REACH", "NEGATIVE", "Facts", "facts", "CASE_ID", "FIXED_EXIT", "os"]
