"""Dispatch — a qe finding sent to the scope that owns the code, and how it is measured.

One record per finding under `~/.thalamus/board/dispatch/<finding>.json`, changed only by
`transition()`, which holds the table below. The session never sets a state: it reports a
sentence (`board_note`) and the things only it can know (`board_needs_you`), and the watcher
decides from what it measures.

    none        -> working     Send                                   (a POST)
    working     -> needs_you   guard block, waiting >90 s, window gone, 3 failed measurements,
                               a board_needs_you                      (the watcher, the tool)
    needs_you   -> working     he says something or taps an action    (a POST)
    working     -> fix_ready   the check, every gate, the ownership diff, then the flip
                                                                      (the watcher only)
    fix_ready   -> merging     Merge                                  (a POST)
    merging     -> merging     the watcher merges the pull request once GitHub reads it mergeable
    merging     -> done        the pull request reads MERGED          (the watcher)
    merging     -> needs_you   checks failed, conflict, refused, held (the watcher)
    needs_you   -> done        a merge need whose pull request reads MERGED (the watcher)
    any live    -> stopped     Stop                                   (a POST)
    stopped     -> working     Send again                             (a POST)

A job branch in conflict (kind `job-branch`, the jobs source's landing) uses the same table, with its
provider's `plan` in place of qe's `fix`: `land: branch` and `auto_land: true` skip fix_ready.

    done        -> working     Send on a NEW conflict of the same branch      (a POST)
    working     -> merging     the checks fail no worse than main's, the source accepts the resolved
                               commit and merges it                   (the watcher)
    merging     -> merging     the branch is waiting on the operator's edits: muted, no push, it clears
                               by itself or by Try merging now
    merging     -> done        the resolved commit is on main         (the watcher)
    merging     -> needs_you   the branch is in conflict again        (the watcher)
    working     -> needs_you   the source refuses the resolved commit twice, or three failed measurements
    done        Undo           reverts the merge; a refusal is data, the state stays done

A push goes out on entry to needs_you and on nothing else; a conflict nobody has sent also gets one push
per episode (`escalate`).
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from thalamus_console import board_sessions as bs
from thalamus_console.board_sessions import Host, Refused

STATES = ("working", "needs_you", "fix_ready", "merging", "done", "stopped")
QE, JB = "qe-finding", "job-branch"
KINDS = (QE, JB)
KICKOFF = "Begin the board item in your context."
HEADER_FLIP = """\
You are taking over qe's test for a finding whose fix is already committed on this branch. \
Work only in this worktree, commit on the branch, never push, and change nothing outside the \
test files the instructions below name.

"""
DONE_VISIBLE_S = 86400                       # a merged job branch's card stays on the board this long
# Where a card stands on the board's findings widget (designer ruling, 2026-12-01): a card in a
# dispatch state sits above every found card and is never hidden by the widget's cap, needs you
# first. Done and stopped are not dispatch states here; they sit with the found cards (None).
RANK = {"needs_you": 0, "working": 1, "fix_ready": 1, "merging": 1}
ACTIVE_MAX = 20                              # as many ids as the source's `dispatched` binding takes
TRANSITIONS = {
    (None, "working"), ("stopped", "working"), ("needs_you", "working"),
    ("working", "needs_you"), ("merging", "needs_you"), ("fix_ready", "needs_you"),
    ("working", "fix_ready"), ("fix_ready", "working"), ("fix_ready", "merging"), ("merging", "done"),
    ("working", "stopped"), ("needs_you", "stopped"), ("fix_ready", "stopped"), ("needs_you", "done"),
}
# Moves only a job branch makes: it merges by itself (`auto_land`), and a merged branch can be sent again
# when a new conflict arises.
BRANCH_TRANSITIONS = {("done", "working"), ("working", "merging"), ("merging", "stopped")}
NEEDS_KINDS = ("refused", "stuck", "decision", "disagrees", "baseline", "permission", "merge", "flip", "moved", "checks")
SESSION_NEEDS = ("refused", "stuck", "decision", "disagrees")
WAIT_S = 90
ATTEMPTS = 3
CMD_TIMEOUT_S = 900
FINDING = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
FIX_ENV_KEEP = ("PATH", "HOME", "LANG", "LC_ALL", "TERM")
FAIL_LINE = re.compile(r"^(?:FAIL|FAILED|ERROR)\b.*$", re.M)
ESCALATE_EVERY_S = 60
MOVED_TRIES = 2

# The one runner; tests replace it. (argv, cwd, timeout) -> (exit code, combined output)
Runner = Callable[[list[str], Path, int], tuple[int, str]]


def run(argv: list[str], cwd: Path, timeout: int = CMD_TIMEOUT_S) -> tuple[int, str]:
    env = {k: v for k, v in os.environ.items() if k in FIX_ENV_KEEP or k.startswith("UV_")}
    try:
        p = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"
    except OSError as e:
        return 127, str(e)
    return p.returncode, (p.stdout + p.stderr)[-4000:]


RUNNER: Runner = run
MEASURING = threading.Lock()                 # one measurement at a time, box-wide


# ------------------------------------------------------------------ the record


def _path(ident: str, kind: str = QE) -> Path:
    """One record per (kind, id): `dispatch/<id>.json` for a qe finding, where its records already are,
    and `dispatch/<kind>/<id>.json` for every other kind."""
    if kind not in KINDS:
        raise Refused(400, "not a dispatchable kind")
    if not FINDING.match(ident or ""):
        raise Refused(400, "not a finding id")
    base = bs.board_dir() / "dispatch"
    return base / f"{ident}.json" if kind == QE else base / kind / f"{ident}.json"


def kind_of(rec: dict) -> str:
    return rec.get("kind") or QE


def get(ident: str, kind: str = QE) -> dict | None:
    rec = bs._read_json(_path(ident, kind))
    return rec if isinstance(rec, dict) else None


def _save(rec: dict, host: Host) -> None:
    rec["version"] = int(rec.get("version", 0)) + 1
    rec["updated_ms"] = int(host.now() * 1000)
    bs._write_json(_path(rec["finding"]["id"], kind_of(rec)), rec)


def _event(rec: dict, **row: Any) -> None:
    p = _path(rec["finding"]["id"], kind_of(rec)).with_suffix(".events.jsonl")
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"t": time.time(), **row}, separators=(",", ":")) + "\n")


def transition(host: Host, rec: dict, to: str, by: str, why: str = "") -> dict:
    """The only writer of `state`. A move the table does not hold raises."""
    frm = rec.get("state")
    if (frm, to) not in TRANSITIONS and not (kind_of(rec) == JB and (frm, to) in BRANCH_TRANSITIONS):
        raise Refused(409, f"a dispatch cannot go from {frm or 'nothing'} to {to}")
    with bs.LOCK:
        rec["state"] = to
        if to != "needs_you":
            rec["needs"] = None
        _save(rec, host)
        _event(rec, frm=frm, to=to, by=by, why=why)
    return rec


def _needs(host: Host, rec: dict, kind: str, headline: str, text: str, actions: list | None = None, by: str = "watcher") -> None:
    """Enter needs_you once, and push once per episode. A need that changes while the record is already in
    needs_you (another kind) updates the card and sends nothing: a new push waits until it has left needs_you
    and entered again."""
    prior = rec.get("needs") or {}
    if rec.get("state") == "needs_you" and prior.get("kind") == kind:
        return
    in_episode = rec.get("state") == "needs_you"
    rec["needs"] = {"kind": kind, "headline": headline[:80], "text": text[:300],
                    "actions": (actions or [])[:2], "since_ms": int(host.now() * 1000),
                    "notified": bool(in_episode and prior.get("notified", False))}
    if in_episode:
        if not prior.get("notified"):
            rec["needs"]["notified"] = False          # the episode's push has not landed yet: it still goes, once
        _save(rec, host)
        _event(rec, note="needs changed", kind=kind)
    else:
        transition(host, rec, "needs_you", by, kind)
    notify(host, rec)


def notify(host: Host, rec: dict) -> None:
    n = rec.get("needs")
    if not n or n.get("notified"):
        return
    repo = (rec["finding"].get("repo") or "").split("/")[-1]
    key = f"dispatch:{rec['finding']['id']}:{rec['version']}" if kind_of(rec) == QE \
        else f"dispatch:{kind_of(rec)}:{rec['finding']['id']}:{rec['version']}"
    status, _ = host.source("POST", "notifications/dispatch", body={
        "key": key, "scope": rec["scope"],
        "title": f"{repo} · {rec['scope']} needs you", "body": n["headline"]})
    if status == 200:
        n["notified"] = True
        _save(rec, host)


# ------------------------------------------------------------------ git


def _git(args: list[str], cwd: Path, timeout: int = 120) -> tuple[int, str]:
    return RUNNER(["git", *args], cwd, timeout)


def prepare_worktree(checkout: Path, fix: dict, finding_id: str) -> dict:
    """The worktree and branch for a fix, from `fix.base` or (qe's test still a pull request) the head of that PR."""
    issue = int(fix.get("issue") or 0)
    short = re.sub(r"[^a-z0-9]", "", finding_id.lower())[:8] or "x"
    branch, name = f"fix/{issue}-{short}", f"fix-{issue}-{short}"
    pr = fix.get("regression_pr") or {}
    base_ref = fix.get("base") or "master"
    if str(pr.get("state", "")).upper() == "OPEN":
        m = re.search(r"/pull/(\d+)", str(pr.get("url", "")))
        if not m:
            raise Refused(409, "qe's pull request has no number to fetch")
        code, out = _git(["fetch", "origin", f"pull/{m.group(1)}/head"], checkout)
        if code:
            raise Refused(502, "could not fetch qe's pull request: " + out.strip()[-200:])
        _, base_sha = _git(["rev-parse", "FETCH_HEAD"], checkout)
    elif str(pr.get("state", "")).upper() == "MERGED":
        code, out = _git(["fetch", "origin", base_ref], checkout)
        if code:
            raise Refused(502, "could not fetch the base branch: " + out.strip()[-200:])
        _, base_sha = _git(["rev-parse", f"origin/{base_ref}"], checkout)
    else:
        raise Refused(409, "qe has no pull request for this finding's test yet")
    base_sha = base_sha.strip()
    path = checkout / ".claude" / "worktrees" / name
    if not path.exists():
        code, out = _git(["worktree", "add", "-b", branch, str(path), base_sha], checkout)
        if code:
            raise Refused(500, "could not make the worktree: " + out.strip()[-200:])
    return {"path": str(path), "branch": branch, "base_sha": base_sha, "checkout": str(checkout)}


# ------------------------------------------------------------------ Send


def _record_new(host: Host, block: dict, scope: str, binding: str, wt: dict) -> dict:
    fix = block["fix"]
    return {"finding": {"id": block["item"]["id"], "issue": fix.get("issue"), "repo": block.get("repo") or fix.get("repo", ""),
                        "title": block.get("title", "")},
            "state": None, "scope": scope, "binding": binding, "owner_reason": (block.get("owner") or {}).get("reason", ""),
            "worktree": wt["path"], "checkout": wt["checkout"], "branch": wt["branch"], "base_sha": wt["base_sha"],
            "head_sha": "", "attempts": 0, "now": "", "needs": None, "evidence": None, "flip": None, "pr": None,
            "baseline": None, "sessions": [], "guard_ts": "", "waiting_since": None, "measured_sha": "",
            "started_ms": int(host.now() * 1000), "updated_ms": 0, "version": 0,
            "fix": {k: fix.get(k) for k in ("case", "check", "red_exit", "fixed_exit", "gates", "setup", "flip", "issue", "issue_url", "base", "regression_pr")}}


def send(host: Host, finding: str, scope: str | None = None, kind: str = QE) -> dict:
    if kind == JB:
        return send_branch(host, finding, scope)
    if kind != QE:
        raise Refused(400, "not a dispatchable kind")
    existing = get(finding)
    if existing and existing["state"] not in (None, "stopped"):
        return {"ok": True, "state": existing["state"], "reused": True}
    block = bs.fetch_item(host, "qe-finding", finding, "board")
    fix = block.get("fix")
    if not isinstance(fix, dict) or not fix.get("case") or not isinstance(fix.get("check"), list):
        raise Refused(409, "qe has no test for this finding to measure a fix against")
    chosen = scope or (block.get("owner") or {}).get("scope") or ""
    if existing:
        wt = {"path": existing["worktree"], "branch": existing["branch"], "base_sha": existing["base_sha"],
              "checkout": existing["checkout"]}
    else:
        checkout = Path(bs._resolve_dir(host, block))
        wt = prepare_worktree(checkout, fix, finding)
    out = bs.start(host, block, "board", chosen, workdir=Path(wt["path"]))
    rec = existing or _record_new(host, block, chosen, out["binding"], wt)
    rec["binding"], rec["scope"], rec["measured_sha"], rec["attempts"] = out["binding"], chosen, "", 0
    rec["started_ms"] = int(host.now() * 1000)
    transition(host, rec, "working", "send", "")
    return {"ok": True, "state": "working", "binding": out["binding"], "reused": False}


# ------------------------------------------------------------------ a job branch in conflict
#
# The provider is the jobs source: its item block carries a `plan` {worktree, prepare, accept, release,
# status, checks, land, auto_land}, and every git write on the instance's repository is a call to it. The
# console owns the session, the worktree's checks and the record.


def _source(host: Host, method: str, rest: str, body: dict | None = None, query: str = "") -> dict:
    status, out = host.source(method, rest, body=body, query=query, timeout=120) if query else \
        host.source(method, rest, body=body, timeout=120)
    if not isinstance(out, dict):
        raise Refused(502, "the jobs source gave no answer")
    if status != 200:
        raise Refused(409 if status in (400, 409) else 404 if status == 404 else 502,
                      str(out.get("error") or "the jobs source refused"))
    return out


def _plan(block: dict) -> dict:
    plan = block.get("plan")
    ok = (isinstance(plan, dict) and plan.get("land") == "branch" and plan.get("auto_land") is True
          and all(isinstance(plan.get(k), str) and plan[k] for k in ("prepare", "accept", "release", "status"))
          and isinstance(plan.get("checks"), list)
          and all(isinstance(c, list) and c and all(isinstance(a, str) for a in c) for c in plan["checks"]))
    if not ok:
        raise Refused(409, "the jobs source has no plan to resolve this branch")
    return plan


def _record_branch(host: Host, block: dict, scope: str, binding: str, plan: dict, prep: dict) -> dict:
    return {"kind": JB, "finding": {"id": block["item"]["id"], "issue": None, "repo": block.get("repo") or "",
                                    "title": block.get("title", "")},
            "state": None, "scope": scope, "binding": binding, "owner_reason": (block.get("owner") or {}).get("reason", ""),
            "worktree": prep["worktree"], "checkout": prep["repo"], "branch": prep["branch"], "base_sha": prep["expect_tip"],
            "head_sha": "", "attempts": 0, "moved": 0, "now": "", "needs": None, "evidence": None, "flip": None, "pr": None,
            "baseline": None, "sessions": [], "guard_ts": "", "waiting_since": None, "measured_sha": "",
            "plan": plan, "merged": None, "reverted": None, "merge_wait": None,
            "started_ms": int(host.now() * 1000), "updated_ms": 0, "version": 0, "fix": None}


def send_branch(host: Host, ident: str, scope: str | None = None) -> dict:
    """Send a job branch in conflict to the scope its job names. The source answers 409 for a branch that is
    not in conflict (a branch waiting on the operator's own edits is never sent). A merged branch that has a
    new conflict starts a new episode: a fresh record, a fresh worktree."""
    existing = get(ident, JB)
    if existing and existing["state"] in ("working", "needs_you", "merging"):
        return {"ok": True, "state": existing["state"], "reused": True}
    block = bs.fetch_item(host, JB, ident, "board")
    plan = _plan(block)
    chosen = scope or (block.get("owner") or {}).get("scope") or ""
    prep = _source(host, "POST", plan["prepare"], {})
    path = Path(str(prep.get("worktree") or ""))
    if not path.is_dir() or not all(isinstance(prep.get(k), str) and prep[k] for k in ("branch", "expect_tip", "repo")):
        raise Refused(502, "the jobs source did not make a worktree")
    out = bs.start(host, block, "board", chosen, workdir=path)
    rec = existing if existing and existing["state"] == "stopped" else None
    if rec is None:
        rec = _record_branch(host, block, chosen, out["binding"], plan, prep)
        if existing:
            rec["version"] = existing.get("version", 0)
    rec["binding"], rec["scope"], rec["measured_sha"], rec["attempts"], rec["moved"] = out["binding"], chosen, "", 0, 0
    rec["worktree"], rec["base_sha"], rec["plan"] = prep["worktree"], prep["expect_tip"], plan
    rec["started_ms"] = int(host.now() * 1000)
    transition(host, rec, "working", "send", "")
    return {"ok": True, "state": "working", "binding": out["binding"], "reused": False}


def _fails(output: str) -> list[str]:
    return sorted(set(FAIL_LINE.findall(output)))


def _measure_checks(argvs: list[list[str]], cwd: Path) -> list[dict]:
    out = []
    for argv in argvs:
        code, text = RUNNER(list(argv), cwd, CMD_TIMEOUT_S)
        out.append({"argv": list(argv), "exit": code, "fails": _fails(text), "tail": text[-1500:]})
    return out


def _baseline_branch(rec: dict) -> dict:
    """The plan's checks on main as it is now, in a throwaway detached worktree: what 'no worse' is measured against."""
    argvs = rec["plan"]["checks"]
    if not argvs:
        return {"results": []}
    import tempfile
    repo = Path(rec["checkout"])
    tmp = Path(tempfile.mkdtemp(prefix="landing-main-"))
    tree = tmp / "main"
    try:
        code, out = _git(["worktree", "add", "--detach", str(tree), "main"], repo)
        if code:
            raise Refused(502, "could not check out main to measure it: " + out.strip()[-200:])
        return {"results": [{k: r[k] for k in ("argv", "exit", "fails")} for r in _measure_checks(argvs, tree)]}
    finally:
        _git(["worktree", "remove", "--force", str(tree)], repo)
        try:
            tmp.rmdir()
        except OSError:
            pass


def _checks_ok(rec: dict, results: list[dict]) -> tuple[bool, str, str]:
    """No worse than main: a check that exits 0 passes; one that fails passes only where main's failed too
    and every failing line it prints is one main's printed."""
    base = {tuple(r["argv"]): r for r in (rec.get("baseline") or {}).get("results", [])}
    for r in results:
        if r["exit"] == 0:
            continue
        b = base.get(tuple(r["argv"]))
        if b is None or b["exit"] == 0:
            return False, f"{' '.join(r['argv'][:3])} failed", r["tail"]
        new = [ln for ln in r["fails"] if ln not in set(b["fails"])]
        if new:
            return False, f"{len(new)} new failure{'s' if len(new) != 1 else ''}: {new[0][:120]}", r["tail"]
    return True, "", ""


def _resolve_done(host: Host, rec: dict) -> None:
    """The session's work is taken: close its window and let the source remove the worktree."""
    _close_sessions(host, rec)
    try:
        _source(host, "POST", rec["plan"]["release"], {})
    except Refused:
        pass


def _tick_branch(host: Host, rec: dict) -> None:
    if rec["state"] == "merging":
        return _tick_branch_merging(host, rec)
    wt = Path(rec["worktree"])
    st = bs.resolve(host, bs.get_binding(rec["binding"]))
    if st["session_id"] and st["session_id"] not in rec["sessions"]:
        rec["sessions"].append(st["session_id"])
        _save(rec, host)
    if _watch_session(host, rec, wt, st, "the conflict was resolved and merged"):
        return
    if rec.get("baseline") is None and MEASURING.acquire(blocking=False):
        try:
            rec["baseline"] = _baseline_branch(rec)
        except Refused as e:
            return _needs(host, rec, "baseline", "main could not be checked out to measure the checks", e.message)
        finally:
            MEASURING.release()
        _save(rec, host)
    if not st["live"] or st["working"] or st["waiting"] or rec.get("baseline") is None:
        return
    head, clean = _head(wt)
    if not clean or head == rec["base_sha"] or head == rec.get("measured_sha"):
        return
    if not MEASURING.acquire(blocking=False):
        return
    try:
        rec["now"] = "Checking the resolution"
        results = _measure_checks(rec["plan"]["checks"], wt)
    finally:
        MEASURING.release()
    rec["measured_sha"] = head
    ok, why, tail = _checks_ok(rec, results)
    if not ok:
        rec["attempts"] += 1
        _save(rec, host)
        if rec["attempts"] >= ATTEMPTS:
            return _needs(host, rec, "checks", f"{rec['scope']} could not get the checks no worse than main's",
                          f"{why} after {ATTEMPTS} tries.")
        try:
            bs.say(host, rec["binding"], f"{why}:\n" + "\n".join(tail.splitlines()[-20:]), limit=4000)
        except Refused:
            pass
        return
    rec["head_sha"] = head
    _accept(host, rec, head)


def _accept(host: Host, rec: dict, head: str) -> None:
    try:
        out = _source(host, "POST", rec["plan"]["accept"], {"resolved": head, "expect_tip": rec["base_sha"]})
    except Refused as e:
        return _needs(host, rec, "moved", "The resolution could not be taken in", e.message)
    state = out.get("state")
    if state in ("merged", "waiting"):
        rec["merged"] = {"full": out.get("full"), "sha": (out.get("full") or "")[:7], "commits": out.get("commits") or 0}
        files = ((out.get("accepted") or {}).get("merge") or {}).get("files") or []
        rec["merge_wait"] = {"files": files} if state == "waiting" else None
        rec["now"] = ""
        _resolve_done(host, rec)
        transition(host, rec, "merging", "watcher", "accepted")
        return _tick_branch_merging(host, rec)
    rec["moved"] = int(rec.get("moved", 0)) + 1
    detail = (out.get("accepted") or {})
    files = ", ".join(detail.get("files") or [])
    reason = detail.get("reason") or state or "refused"
    if rec["moved"] >= MOVED_TRIES:
        return _needs(host, rec, "moved", "The branch moved again while it was being resolved",
                      f"{reason}" + (f" ({files})" if files else "") + ".")
    rec["measured_sha"] = ""
    _save(rec, host)
    try:
        bs.say(host, rec["binding"], f"{reason}" + (f" in {files}" if files else "") +
               ". Run `git merge main` again in this worktree, resolve, and commit.", limit=1000)
    except Refused:
        pass


def _tick_branch_merging(host: Host, rec: dict) -> None:
    merged = rec.get("merged") or {}
    try:
        out = _source(host, "GET", rec["plan"]["status"], query=f"sha={merged.get('full', '')}")
    except Refused:
        return
    commit = out.get("commit") or {}
    if commit.get("on_main"):
        rec["merge_wait"], rec["now"] = None, ""
        transition(host, rec, "done", "watcher", "merged")
        return
    if out.get("state") == "conflict":
        return _needs(host, rec, "moved", "The branch is in conflict again",
                      "Main moved after the resolution was taken in, and the branch clashes with it again.")
    files = out.get("files") or []
    wait = {"files": files} if out.get("state") == "waiting" else None
    if wait != rec.get("merge_wait"):
        rec["merge_wait"] = wait
        _save(rec, host)


def undo(host: Host, ident: str) -> dict:
    """Take the merge back off main. A refusal (a later change touches the same lines) is data; the state stays done."""
    rec = _need(ident, JB)
    merged = rec.get("merged") or {}
    if rec["state"] != "done" or not merged.get("full") or rec.get("reverted"):
        raise Refused(409, "there is no merge here to undo")
    out = _source(host, "POST", f"landing/{ident}/undo", {"sha": merged["full"]})
    if not out.get("ok"):
        return {"ok": False, "refused": str(out.get("refused") or "the merge could not be undone"),
                "commits": merged.get("commits", 0)}
    rec["reverted"] = {"sha": out.get("revert"), "ms": int(host.now() * 1000)}
    _save(rec, host)
    _event(rec, note="reverted", sha=out.get("revert"), commits=out.get("commits"))
    return {"ok": True, "reverted": out.get("revert"), "commits": out.get("commits")}


def escalate(host: Host) -> None:
    """A conflict nobody has sent gets one push per episode, when its job's policy makes it a row that needs
    the operator. The key names the episode (the branch's oldest unmerged commit), so a poll that repeats
    changes nothing and a conflict that is sent, resolved and arises again pushes again."""
    status, out = host.source("GET", "landing")
    if status != 200 or not isinstance(out, dict):
        return
    for repo in out.get("repos") or []:
        for b in repo.get("branches") or []:
            if not (b.get("needs_you") and b.get("state") == "conflict" and b.get("episode") and b.get("id")):
                continue
            rec = get(str(b["id"]), JB) if FINDING.match(str(b["id"])) else None
            if rec and rec.get("state") in ("working", "needs_you", "merging"):
                continue
            files = ", ".join(b.get("files") or [])
            host.source("POST", "notifications/dispatch", body={
                "key": f"landing:{b['id']}:{b['episode']}", "scope": b.get("owner") or "main",
                "title": f"{(b.get('repo') or {}).get('name', '')} · {b['branch']} cannot merge"[:120],
                "body": (f"It clashes with main in {files}. Send it to {b.get('owner')}." if files
                         else f"Send it to {b.get('owner')}.")[:200]})


# ------------------------------------------------------------------ the session's reports


def tool(host: Host, binding: str, name: str, args: Any) -> str:
    brec = bs.get_binding(binding)
    if brec["item"]["kind"] not in KINDS:
        raise Refused(404, "no such tool")
    rec = get(brec["item"]["id"], brec["item"]["kind"])
    if not rec or rec.get("binding") != binding:
        raise Refused(409, "this session is not the one on that finding now")
    if name == "note":
        now = args.get("now") if isinstance(args, dict) else None
        if not isinstance(now, str) or not 1 <= len(now.strip()) <= 160:
            raise Refused(400, "now: one sentence of at most 160 characters")
        rec["now"] = " ".join(now.split())
        _save(rec, host)
        return "Noted."
    if name == "needs_you":
        a = args if isinstance(args, dict) else {}
        kind, head, text = a.get("kind"), a.get("headline"), a.get("text")
        if kind not in SESSION_NEEDS or not (isinstance(head, str) and 1 <= len(head.strip()) <= 80
                                              and isinstance(text, str) and 1 <= len(text.strip()) <= 300):
            raise Refused(400, "needs_you: kind refused|stuck|decision|disagrees, headline <=80, text <=300")
        acts = a.get("actions") or []
        if not isinstance(acts, list) or len(acts) > 2 or not all(
                isinstance(x, dict) and isinstance(x.get("label"), str) and 1 <= len(x["label"]) <= 24
                and isinstance(x.get("say"), str) and 1 <= len(x["say"]) <= 200 for x in acts):
            raise Refused(400, "actions: at most two {label <=24, say <=200}")
        if rec["state"] not in ("working", "needs_you"):
            raise Refused(409, "nothing is waiting on the session now")
        _needs(host, rec, kind, head.strip(), text.strip(), [{"label": x["label"], "say": x["say"]} for x in acts], by="tool")
        return "The operator has been told. Stop and wait for his answer."
    raise Refused(404, "no such tool")


# ------------------------------------------------------------------ operator actions


def _live(host: Host, rec: dict) -> dict:
    return bs.resolve(host, bs.get_binding(rec["binding"]))


def say(host: Host, finding: str, action: str, text: Any = None, kind: str = QE) -> dict:
    rec = _need(finding, kind)
    if rec["state"] not in ("needs_you", "working"):
        raise Refused(409, "nothing to say to the session now")
    if action.startswith("say:"):
        try:
            text = rec["needs"]["actions"][int(action[4:])]["say"]
        except (TypeError, KeyError, IndexError, ValueError):
            raise Refused(400, "no such action") from None
    bs.say(host, rec["binding"], text)
    if rec["state"] == "needs_you":
        rec["waiting_since"] = None
        transition(host, rec, "working", "operator", "said")
    return {"ok": True}


def _need(ident: str, kind: str = QE) -> dict:
    rec = get(ident, kind)
    if not rec:
        raise Refused(404, "that finding was never sent" if kind == QE else "that branch was never sent")
    return rec


def _close_sessions(host: Host, rec: dict) -> None:
    for b in {x for x in (rec.get("binding"), (rec.get("flip") or {}).get("binding")) if isinstance(x, str)}:
        try:
            brec = bs.get_binding(b)
        except Refused:
            continue
        st = bs.resolve(host, brec)
        if st["live"]:
            host.close(st["window"]["index"])
        brec["closed_ms"] = int(host.now() * 1000)
        bs.save_binding(brec)


def stop(host: Host, finding: str, kind: str = QE) -> dict:
    rec = _need(finding, kind)
    if rec["state"] not in ("working", "needs_you", "fix_ready") + (("merging",) if kind == JB else ()):
        raise Refused(409, "that dispatch is not running")
    _close_sessions(host, rec)
    transition(host, rec, "stopped", "operator", "stop")
    return {"ok": True}


def diff(host: Host, finding: str, kind: str = QE) -> dict:
    rec = _need(finding, kind)
    if rec.get("pr"):
        return {"url": rec["pr"]["url"]}
    code, out = _git(["diff", f"{rec['base_sha']}...HEAD"], Path(rec["worktree"]))
    return {"diff": out[-200_000:] if code == 0 else "", "error": None if code == 0 else "could not read the change"}


def merge(host: Host, finding: str) -> dict:
    rec = _need(finding)
    if rec["state"] != "fix_ready":
        raise Refused(409, "that fix is not ready to merge")
    wt = Path(rec["worktree"])
    code, head = _git(["rev-parse", "HEAD"], wt)
    code2, dirty = _git(["status", "--porcelain"], wt)
    if code or code2 or head.strip() != rec["head_sha"] or dirty.strip():
        rec["measured_sha"] = ""           # it moved after it was checked: measure again
        transition(host, rec, "working", "merge", "branch moved")
        raise Refused(409, "the branch changed after it was checked; checking again")
    c, out = _git(["push", "origin", f"{rec['branch']}:{rec['branch']}"], wt)
    if c:
        raise Refused(502, "could not push the branch: " + out.strip()[-200:])
    body = (f"Fixes #{rec['finding']['issue']}\n\n" + "\n".join(f"- {x}" for x in evidence_lines(rec)) +
            "\n\nqe's test for this finding is on the branch and marked fixed.\n")
    c, out = RUNNER(["gh", "pr", "create", "--base", rec["fix"].get("base") or "master", "--head", rec["branch"],
                     "--title", rec["finding"]["title"][:200] or f"Fix #{rec['finding']['issue']}", "--body", body], wt, 120)
    if c:
        raise Refused(502, "could not open the pull request: " + out.strip()[-200:])
    url = out.strip().splitlines()[-1]
    m = re.search(r"/pull/(\d+)", url)
    rec["pr"] = {"number": int(m.group(1)) if m else 0, "url": url, "state": "OPEN"}
    transition(host, rec, "merging", "operator", "merge")
    return {"ok": True, "state": "merging", "pr": rec["pr"]}


# ------------------------------------------------------------------ the watcher


def _ownership(wt: Path) -> list[dict]:
    d = bs._read_json(wt / "config" / "ownership.json", {})
    return [v for v in d.values() if isinstance(v, dict) and v.get("glob")] if isinstance(d, dict) else []


def _owned_elsewhere(path: str, entries: list[dict], scope: str) -> bool:
    return any(fnmatch.fnmatch("repo/" + path, e["glob"]) and e.get("owner") != scope for e in entries)


def _guard_blocks(rec: dict, sessions: list[str]) -> list[dict]:
    d = Path(os.environ.get("THALAMUS_GUARDS_DIR") or Path.home() / ".thalamus" / "guards")
    out = []
    for month in sorted(d.glob("*.jsonl"))[-2:]:
        try:
            lines = month.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            if '"block"' not in line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("verdict") == "block" and row.get("session_id") in sessions and row.get("ts", "") > rec.get("guard_ts", ""):
                out.append(row)
    return out


def _fill(argv: list[str], case: str) -> list[str]:
    return [a.replace("{case}", case) for a in argv]


def evidence_lines(rec: dict) -> list[str]:
    ev = rec.get("evidence") or {}
    d = ev.get("diff") or {}
    n = len(ev.get("gates") or [])
    return ["qe's test for this now passes", f"All {n} gates pass",
            f"{d.get('files', 0)} file{'s' if d.get('files', 0) != 1 else ''} changed, "
            f"{d.get('added', 0)} lines added, {d.get('removed', 0)} removed"]


def measure(host: Host, rec: dict) -> dict:
    """The check, every gate, the ownership diff and the stat, run in the worktree. {"ok", "why", "tail", "evidence"}."""
    wt, fix = Path(rec["worktree"]), rec["fix"]
    code, tail = RUNNER(_fill(fix["check"], fix["case"]), wt, CMD_TIMEOUT_S)
    if code != fix["fixed_exit"]:
        return {"ok": False, "why": "qe's test is still red" if code == fix["red_exit"] else f"qe's check exited {code}", "tail": tail}
    gates = []
    for g in fix.get("gates") or []:
        c, t = RUNNER(list(g), wt, CMD_TIMEOUT_S)
        gates.append({"name": " ".join(g[-3:]), "ok": c == 0})
        if c:
            return {"ok": False, "why": f"{' '.join(g[:4])} failed", "tail": t}
    _, names = _git(["diff", "--name-only", f"{rec['base_sha']}..HEAD"], wt)
    ent = _ownership(wt)
    bad = [p for p in names.split() if _owned_elsewhere(p, ent, rec["scope"])]
    if bad:
        return {"ok": False, "why": "the change touches " + bad[0], "tail": "", "refused": bad[0]}
    _, stat = _git(["diff", "--numstat", f"{rec['base_sha']}..HEAD"], wt)
    rows = [r.split("\t") for r in stat.strip().splitlines() if r.count("\t") >= 2]
    add = sum(int(r[0]) for r in rows if r[0].isdigit())
    rem = sum(int(r[1]) for r in rows if r[1].isdigit())
    return {"ok": True, "evidence": {"check": {"exit": code, "expected": fix["fixed_exit"]}, "gates": gates,
                                      "diff": {"files": len(rows), "added": add, "removed": rem}}}


def _head(wt: Path) -> tuple[str, bool]:
    _, h = _git(["rev-parse", "HEAD"], wt)
    _, d = _git(["status", "--porcelain"], wt)
    return h.strip(), not d.strip()


def _watch_session(host: Host, rec: dict, wt: Path, st: dict, ended: str) -> bool:
    """What every dispatch watches in its session: a guard block, a permission prompt left unanswered, a
    window that ended. True when it entered needs_you (the tick stops there)."""
    blocks = _guard_blocks(rec, rec["sessions"])
    if blocks:
        rec["guard_ts"] = max(b["ts"] for b in blocks)
        ent = _ownership(wt)
        real = [b for b in blocks if not any(e["glob"] == b.get("pattern") and e.get("owner") != rec["scope"] for e in ent)]
        _event(rec, note="guard", blocks=len(blocks), unexpected=len(real))
        _save(rec, host)
        if real:
            b = real[0]
            _needs(host, rec, "refused", f"{rec['scope']} was refused something",
                   f"A safety check refused {b.get('tool')} on {b.get('path') or b.get('pattern')}. It was not routed around.")
            return True
    if st["live"] and st["waiting"]:
        if not rec.get("waiting_since"):
            # Saved: the watcher re-reads each record from disk every tick, so a clock kept only in memory is always "now".
            rec["waiting_since"] = host.now()
            _save(rec, host)
        if host.now() - rec["waiting_since"] > WAIT_S:
            what = host.waiting_text(st["window"]["index"]) if host.waiting_text else ""
            _needs(host, rec, "permission", f"{rec['scope']} is waiting for permission",
                   f"{rec['scope']} is waiting for permission to {what or 'continue'}.")
            return True
    elif rec.get("waiting_since"):
        rec["waiting_since"] = None
        _save(rec, host)
    if not st["live"] and st["session_id"]:
        _needs(host, rec, "stuck", f"{rec['scope']} stopped", f"The {rec['scope']} session ended before {ended}.")
        return True
    return False


def tick(host: Host, rec: dict) -> None:
    """One look at one live dispatch. Safe to call repeatedly."""
    if rec["state"] not in ("working", "merging"):
        return
    if kind_of(rec) == JB:
        return _tick_branch(host, rec)
    if rec["state"] == "merging":
        return _tick_merging(host, rec)
    wt = Path(rec["worktree"])
    brec = bs.get_binding(rec["binding"])
    st = bs.resolve(host, brec)
    if st["session_id"] and st["session_id"] not in rec["sessions"]:
        rec["sessions"].append(st["session_id"])
        _save(rec, host)
    flip = rec.get("flip")
    if flip and flip.get("state") == "working":
        fb = bs.get_binding(flip["binding"])
        fst = bs.resolve(host, fb)
        return _tick_flip(host, rec, fst)
    if _watch_session(host, rec, wt, st, "qe's test and the gates passed"):
        return
    if rec.get("baseline") is None and MEASURING.acquire(blocking=False):
        try:
            for s in rec["fix"].get("setup") or []:
                RUNNER(list(s), wt, CMD_TIMEOUT_S)
            code, _ = RUNNER(_fill(rec["fix"]["check"], rec["fix"]["case"]), wt, CMD_TIMEOUT_S)
        finally:
            MEASURING.release()
        rec["baseline"] = {"exit": code}
        _save(rec, host)
        if code != rec["fix"]["red_exit"]:
            return _needs(host, rec, "baseline", "qe's test was not red where the fix started",
                          f"qe's check exited {code} on the starting point, not {rec['fix']['red_exit']}.")
    if not st["live"] or st["working"] or st["waiting"] or rec.get("baseline") is None:
        return
    head, clean = _head(wt)
    if not clean or head == rec["base_sha"] or head == rec.get("measured_sha"):
        return
    if not MEASURING.acquire(blocking=False):
        return
    try:
        rec["now"] = "Checking qe's test and the gates"
        result = measure(host, rec)
    finally:
        MEASURING.release()
    rec["measured_sha"] = head
    if not result["ok"]:
        if result.get("refused"):
            return _needs(host, rec, "refused", f"{rec['scope']}'s change touches something it may not",
                          f"The change touches {result['refused']}, which another scope owns.")
        rec["attempts"] += 1
        _save(rec, host)
        if rec["attempts"] >= ATTEMPTS:
            return _needs(host, rec, "stuck", f"{rec['scope']} could not get the checks green",
                          f"{result['why']} after {ATTEMPTS} tries.")
        try:
            bs.say(host, rec["binding"], f"{result['why']}:\n" + "\n".join(result["tail"].splitlines()[-20:]), limit=4000)
        except Refused:
            pass
        return
    rec["evidence"] = {**result["evidence"], "sha": head}
    rec["head_sha"] = head
    start_flip(host, rec)


def start_flip(host: Host, rec: dict) -> None:
    """qe marks its test fixed on the same branch; the fixer's window closes first."""
    _close_sessions(host, rec)
    rec["now"] = "Handing qe's test to qe to mark it fixed"
    own = _ownership(Path(rec["worktree"]))
    flip_scope = next((e["owner"] for e in own if "tests/qe" in e["glob"]), "qe")
    block = {"item": {"kind": "qe-finding", "id": rec["finding"]["id"]}, "title": rec["finding"]["title"],
             "owner": {"scope": flip_scope}, "dir": {}, "tools": ["note", "needs_you"], "kickoff": KICKOFF,
             "seed": (f"Issue #{rec['finding']['issue']}: the fix is committed on this branch and qe's test for it now passes.\n\n"
                      f"Mark the test fixed, in this worktree, following: {rec['fix'].get('flip') or 'tests/qe/README.md'}\n"
                      f"The case is `{rec['fix']['case']}`. Commit on this branch. Change nothing under src/ or packages/. Never push.")}
    try:
        out = bs.start(host, block, "board", flip_scope, workdir=Path(rec["worktree"]), role="flip", header=HEADER_FLIP)
    except Refused as e:
        return _needs(host, rec, "flip", "qe could not take over its test", e.message)
    rec["flip"] = {"state": "working", "binding": out["binding"], "scope": flip_scope}
    _save(rec, host)


def _tick_flip(host: Host, rec: dict, fst: dict) -> None:
    wt = Path(rec["worktree"])
    head, clean = _head(wt)
    if fst["live"] and (fst["working"] or fst["waiting"]):
        return
    if head != rec["head_sha"] and clean:
        _, names = _git(["diff", "--name-only", f"{rec['head_sha']}..HEAD"], wt)
        ent = _ownership(wt)
        off = [p for p in names.split() if not any(fnmatch.fnmatch("repo/" + p, e["glob"]) and e.get("owner") == rec["flip"]["scope"] for e in ent)
               and not p.startswith("tests/qe/")]
        if off:
            return _needs(host, rec, "flip", "qe's change touches more than its test", f"It touches {off[0]}.")
        if not MEASURING.acquire(blocking=False):
            return
        try:
            gates_ok = all(RUNNER(list(g), wt, CMD_TIMEOUT_S)[0] == 0 for g in rec["fix"].get("gates") or [])
            code, tail = RUNNER(_fill(rec["fix"]["check"], rec["fix"]["case"]), wt, CMD_TIMEOUT_S)
        finally:
            MEASURING.release()
        if not gates_ok or code != 0:
            return _needs(host, rec, "flip", "The checks fail after qe's change", tail.strip()[-250:])
        rec["head_sha"] = head
        rec["flip"]["state"] = "done"
        rec["now"] = ""
        _close_sessions(host, rec)
        transition(host, rec, "fix_ready", "watcher", "measured")
        return
    if not fst["live"]:
        _needs(host, rec, "flip", "qe stopped before marking its test fixed", "The qe session ended with no commit.")


MERGEABLE = ("CLEAN", "UNSTABLE", "HAS_HOOKS")     # mergeStateStatus values GitHub will merge now
FAILED = ("FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE")
# RUNNER keeps only the last 4000 characters, and a whole statusCheckRollup is longer than that on any pull
# request with a few workflows. The rollup is read on its own, only for a BLOCKED pull request, and cut down
# to the checks still running or failed, each to its name and outcome, so the JSON arrives whole.
_ROLLUP_JQ = ('{statusCheckRollup: [.statusCheckRollup[] | '
              '{name: ((.name // .context // "a check")[:60]), status, conclusion, state} | '
              'select((.status != null and .status != "COMPLETED") or ((.conclusion // .state // "") | '
              'IN(' + ",".join(f'"{x}"' for x in FAILED + ("PENDING", "EXPECTED")) + ')))][:20]}')


def _pr_view(rec: dict, fields: str = "state,mergeStateStatus", jq: str = "") -> dict | None:
    pr = rec.get("pr") or {}
    c, out = RUNNER(["gh", "pr", "view", pr.get("url", ""), "--json", fields, *(["--jq", jq] if jq else [])],
                    Path(rec["worktree"]), 60)
    if c:
        return None
    try:
        info = json.loads(out)
    except ValueError:
        return None
    return info if isinstance(info, dict) else None


def _checks(info: dict) -> tuple[list[str], list[str]]:
    """(pending, failed) check names from a statusCheckRollup: a CheckRun has status and conclusion, a
    StatusContext has state and a null status."""
    pending, failed = [], []
    for c in info.get("statusCheckRollup") or []:
        if not isinstance(c, dict):
            continue
        name = c.get("name") or c.get("context") or "a check"
        if c.get("status"):
            if c.get("status") != "COMPLETED":
                pending.append(name)
            elif c.get("conclusion") in FAILED:
                failed.append(name)
        elif c.get("state") in ("PENDING", "EXPECTED"):
            pending.append(name)
        elif c.get("state") in FAILED:
            failed.append(name)
    return pending, failed


def _merged(host: Host, rec: dict) -> None:
    pr = rec.get("pr") or {}
    pr["state"] = "MERGED"
    rec["pr"] = pr
    qe_pr = rec["fix"].get("regression_pr") or {}
    if str(qe_pr.get("state", "")).upper() == "OPEN" and qe_pr.get("url"):
        # qe's own pull request rode into this one; close it so it does not sit open.
        RUNNER(["gh", "pr", "close", qe_pr["url"], "--comment", f"Included in {pr.get('url')}"],
               Path(rec["checkout"]), 60)
    _cleanup(rec)
    transition(host, rec, "done", "watcher", "merged")


def _tick_merging(host: Host, rec: dict) -> None:
    """The watcher merges: GitHub refuses a merge while required checks run, and auto-merge is a repository
    setting a repository may not allow, so the pull request is merged here once it reads mergeable."""
    info = _pr_view(rec)
    if info is None:
        return
    status = info.get("mergeStateStatus")
    if info.get("state") == "MERGED":
        _merged(host, rec)
    elif info.get("state") == "CLOSED" or status == "DIRTY":
        _needs(host, rec, "merge", "The merge did not go through", f"The pull request is {status or 'closed'}.")
    elif status in MERGEABLE:
        c, out = RUNNER(["gh", "pr", "merge", (rec.get("pr") or {}).get("url", ""), "--merge"], Path(rec["worktree"]), 120)
        if c:
            _needs(host, rec, "merge", "The merge was refused", out.strip()[-250:])
    elif status == "BLOCKED":
        rollup = _pr_view(rec, "statusCheckRollup", _ROLLUP_JQ)
        if rollup is None:
            return
        pending, failed = _checks(rollup)
        if pending:
            return
        if failed:
            _needs(host, rec, "checks", "A check failed on the pull request", "Failed: " + ", ".join(failed[:6]))
        else:
            _needs(host, rec, "merge", "GitHub is holding the merge",
                   "Every check finished and the pull request is still blocked.")


def _tick_held(host: Host, rec: dict) -> None:
    """A merge need clears itself when the pull request is merged some other way, by hand on GitHub."""
    if (rec.get("needs") or {}).get("kind") not in ("merge", "checks") or not rec.get("pr") or kind_of(rec) == JB:
        return
    info = _pr_view(rec)
    if info and info.get("state") == "MERGED":
        _merged(host, rec)


def _cleanup(rec: dict) -> None:
    wt, checkout = rec["worktree"], Path(rec["checkout"])
    _git(["worktree", "remove", wt], checkout)
    _git(["branch", "-d", rec["branch"]], checkout)


class Watcher(threading.Thread):
    def __init__(self, host_factory: Callable[[], Host], interval: float = 10.0):
        super().__init__(daemon=True, name="board-dispatch-watcher")
        self.host_factory, self.interval, self._stop_evt = host_factory, interval, threading.Event()
        self._escalated = 0.0

    def run(self) -> None:
        while not self._stop_evt.wait(self.interval):
            try:
                host = self.host_factory()
                tick_all(host)
                if host.now() - self._escalated >= ESCALATE_EVERY_S:
                    self._escalated = host.now()
                    escalate(host)
            except Exception:  # noqa: BLE001 - a bad tick must not end the watcher
                pass


def _records(kind: str) -> list[Path]:
    d = bs.board_dir() / "dispatch"
    return sorted((d if kind == QE else d / kind).glob("*.json"))


def tick_all(host: Host) -> None:
    for kind in KINDS:
        for p in _records(kind):
            rec = bs._read_json(p)
            if isinstance(rec, dict) and rec.get("state") in ("working", "merging", "needs_you"):
                if rec["state"] == "needs_you":
                    notify(host, rec)
                    try:
                        _tick_held(host, rec)
                    except Refused:
                        pass
                    continue
                try:
                    tick(host, rec)
                except Refused:
                    continue


# ------------------------------------------------------------------ what the card shows


def _elapsed(host: Host, rec: dict) -> str:
    m = int((host.now() * 1000 - rec["started_ms"]) / 60000)
    return f"{m} min" if m < 120 else f"{m // 60} h"


def _rank(rec: dict, host: Host) -> int | None:
    if kind_of(rec) == JB and rec.get("state") == "done":
        # The merge and its Undo stay on the board for a day, unless it was undone.
        fresh = host.now() * 1000 - int(rec.get("updated_ms") or 0) < DONE_VISIBLE_S * 1000
        return 2 if fresh and not rec.get("reverted") else None
    return RANK.get(rec.get("state"))


def _card_branch(host: Host, rec: dict, out: dict) -> dict:
    """What the card says for a job branch: its own words for the same states."""
    s, sc = rec["state"], rec["scope"]
    merged = rec.get("merged") or {}
    n = int(merged.get("commits") or 0)
    wait = rec.get("merge_wait") or {}
    if s == "working":
        out.update(heading=f"{sc} is resolving the conflict", now=rec.get("now") or "Starting")
    elif s == "merging":
        files = ", ".join(wait.get("files") or [])
        out.update(heading="Resolved · merging" if not wait else f"Resolved · waiting for your edits to {files or 'the checkout'}",
                   tone="muted" if wait else None, now="", evidence=[])
        out["actions"] = [{"id": "merge_now", "label": "Try merging now", "side_effect": True}] if wait else []
        out["actions"] += [{"id": "stop", "label": "Stop", "side_effect": True}]
    elif s == "done":
        if rec.get("reverted"):
            out.update(heading=f"Merge undone · {(rec['reverted'].get('sha') or '')[:7]}", actions=[])
        else:
            out.update(heading=f"Merged · {merged.get('sha', '')}", evidence=[f"{n} commit{'s' if n != 1 else ''} merged"])
            out["actions"] = [{"id": "undo", "label": f"Undo the merge ({n} commit{'s' if n != 1 else ''})", "side_effect": True}]
    out["kind"], out["id"] = JB, rec["finding"]["id"]
    out["subject"] = {"repo": rec["finding"].get("repo", ""), "title": rec["finding"].get("title", ""), "branch": rec.get("branch")}
    out["merged"] = {"sha": merged.get("sha"), "commits": n} if merged else None
    out["reverted"] = rec.get("reverted")
    return out


def card(host: Host, rec: dict) -> dict:
    s, sc = rec["state"], rec["scope"]
    out: dict = {"state": s, "scope": sc, "elapsed": _elapsed(host, rec) if s in ("working", "needs_you", "fix_ready") else "",
                 "heading": "", "now": "", "evidence": [], "needs": None, "actions": [], "session": {"id": None}, "pr": rec.get("pr"),
                 "rank": _rank(rec, host)}
    try:
        flip = rec.get("flip") or {}
        st = bs.resolve(host, bs.get_binding(flip["binding"] if flip.get("state") == "working" else rec["binding"]))
        out["session"] = {"id": st["session_id"] or None}
    except Refused:
        pass
    watch = {"id": "watch", "label": "Watch the session", "side_effect": False}
    if s == "working":
        out.update(heading=f"{sc} is on it", now=rec.get("now") or "Starting")
        out["actions"] = [watch, {"id": "stop", "label": "Stop", "side_effect": True}]
    elif s == "needs_you":
        n = rec["needs"] or {}
        out.update(heading=n.get("headline") or f"{sc} needs you")
        out["needs"] = {"text": n.get("text", ""), "actions": [
            *({"id": f"say:{i}", "label": a["label"]} for i, a in enumerate(n.get("actions") or [])),
            {"id": "reply", "label": "Reply"}]}
        out["actions"] = [watch, {"id": "stop", "label": "Stop", "side_effect": True}]
    elif s == "fix_ready":
        out.update(heading="Fix ready to merge", evidence=evidence_lines(rec))
        out["actions"] = [{"id": "merge", "label": "Merge", "side_effect": True},
                          {"id": "see", "label": "See the change", "side_effect": False}]
    elif s == "merging":
        out.update(heading="Merging", evidence=evidence_lines(rec))
        out["actions"] = [{"id": "see", "label": "See the change", "side_effect": False}]
    elif s == "done":
        out.update(heading="Merged · not deployed")
        out["actions"] = [{"id": "see", "label": "See the pull request", "side_effect": False}]
    elif s == "stopped":
        out.update(heading=f"Stopped · {sc}")
        out["actions"] = [{"id": "retry", "label": "Send again", "side_effect": True}]
    return _card_branch(host, rec, out) if kind_of(rec) == JB else out


def active(host: Host, kind: str = QE) -> dict:
    """Every dispatch of `kind` that has a rank, as `cards` composes it: needs you first, then the most
    recently changed. The board sends these ids to the source so the cap never hides one."""
    recs = []
    for p in _records(kind):
        rec = bs._read_json(p)
        rank = _rank(rec, host) if isinstance(rec, dict) else None
        if rank is not None and FINDING.match(p.stem):
            recs.append((rank, -int(rec.get("updated_ms") or 0), p.stem, rec))
    return {fid: card(host, rec) for _, _, fid, rec in sorted(recs, key=lambda r: r[:3])[:ACTIVE_MAX]}


def cards(host: Host, ids: list[str], kind: str = QE) -> dict:
    out = {}
    for i in ids[:20]:
        rec = get(i, kind) if FINDING.match(i or "") else None
        if rec and rec.get("state"):
            out[i] = card(host, rec)
    return out
