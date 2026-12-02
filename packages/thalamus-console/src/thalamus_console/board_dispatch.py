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
    merging     -> done        the pull request reads MERGED          (the watcher)
    merging     -> needs_you   checks failed, conflict, refused       (the watcher)
    any live    -> stopped     Stop                                   (a POST)
    stopped     -> working     Send again                             (a POST)

A push goes out on entry to needs_you and on nothing else.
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
# Where a card stands on the board's findings widget (designer ruling, 2026-12-01): a card in a
# dispatch state sits above every found card and is never hidden by the widget's cap, needs you
# first. Done and stopped are not dispatch states here; they sit with the found cards (None).
RANK = {"needs_you": 0, "working": 1, "fix_ready": 1, "merging": 1}
ACTIVE_MAX = 20                              # as many ids as the source's `dispatched` binding takes
TRANSITIONS = {
    (None, "working"), ("stopped", "working"), ("needs_you", "working"),
    ("working", "needs_you"), ("merging", "needs_you"), ("fix_ready", "needs_you"),
    ("working", "fix_ready"), ("fix_ready", "working"), ("fix_ready", "merging"), ("merging", "done"),
    ("working", "stopped"), ("needs_you", "stopped"), ("fix_ready", "stopped"),
}
NEEDS_KINDS = ("refused", "stuck", "decision", "disagrees", "baseline", "permission", "merge", "flip")
SESSION_NEEDS = ("refused", "stuck", "decision", "disagrees")
WAIT_S = 90
ATTEMPTS = 3
CMD_TIMEOUT_S = 900
FINDING = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
FIX_ENV_KEEP = ("PATH", "HOME", "LANG", "LC_ALL", "TERM")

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


def _path(finding: str) -> Path:
    if not FINDING.match(finding or ""):
        raise Refused(400, "not a finding id")
    return bs.board_dir() / "dispatch" / f"{finding}.json"


def get(finding: str) -> dict | None:
    rec = bs._read_json(_path(finding))
    return rec if isinstance(rec, dict) else None


def _save(rec: dict, host: Host) -> None:
    rec["version"] = int(rec.get("version", 0)) + 1
    rec["updated_ms"] = int(host.now() * 1000)
    bs._write_json(_path(rec["finding"]["id"]), rec)


def _event(finding: str, **row: Any) -> None:
    p = _path(finding).with_suffix(".events.jsonl")
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"t": time.time(), **row}, separators=(",", ":")) + "\n")


def transition(host: Host, rec: dict, to: str, by: str, why: str = "") -> dict:
    """The only writer of `state`. A move the table does not hold raises."""
    frm = rec.get("state")
    if (frm, to) not in TRANSITIONS:
        raise Refused(409, f"a dispatch cannot go from {frm or 'nothing'} to {to}")
    with bs.LOCK:
        rec["state"] = to
        if to != "needs_you":
            rec["needs"] = None
        _save(rec, host)
        _event(rec["finding"]["id"], frm=frm, to=to, by=by, why=why)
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
        _event(rec["finding"]["id"], note="needs changed", kind=kind)
    else:
        transition(host, rec, "needs_you", by, kind)
    notify(host, rec)


def notify(host: Host, rec: dict) -> None:
    n = rec.get("needs")
    if not n or n.get("notified"):
        return
    repo = (rec["finding"].get("repo") or "").split("/")[-1]
    status, _ = host.source("POST", "notifications/dispatch", body={
        "key": f"dispatch:{rec['finding']['id']}:{rec['version']}", "scope": rec["scope"],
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
        # Locked: ~/.claude/hooks/prune-merged-worktrees.sh removes a clean worktree whose
        # branch is an ancestor of master, which a fix with no commits yet is. Measured 2026-12-01.
        _git(["worktree", "lock", "--reason", "board dispatch", str(path)], checkout)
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


def send(host: Host, finding: str, scope: str | None = None) -> dict:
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


# ------------------------------------------------------------------ the session's reports


def tool(host: Host, binding: str, name: str, args: Any) -> str:
    brec = bs.get_binding(binding)
    if brec["item"]["kind"] != "qe-finding":
        raise Refused(404, "no such tool")
    rec = get(brec["item"]["id"])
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


def say(host: Host, finding: str, action: str, text: Any = None) -> dict:
    rec = _need(finding)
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


def _need(finding: str) -> dict:
    rec = get(finding)
    if not rec:
        raise Refused(404, "that finding was never sent")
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


def stop(host: Host, finding: str) -> dict:
    rec = _need(finding)
    if rec["state"] not in ("working", "needs_you", "fix_ready"):
        raise Refused(409, "that dispatch is not running")
    _close_sessions(host, rec)
    transition(host, rec, "stopped", "operator", "stop")
    return {"ok": True}


def diff(host: Host, finding: str) -> dict:
    rec = _need(finding)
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
    c, out = RUNNER(["gh", "pr", "merge", url, "--merge"], wt, 120)
    if c:
        c, out = RUNNER(["gh", "pr", "merge", url, "--merge", "--auto"], wt, 120)
    if c:
        _needs(host, rec, "merge", "The merge was refused", out.strip()[-250:])
        return {"ok": False, "state": "needs_you", "error": out.strip()[-200:]}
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


def tick(host: Host, rec: dict) -> None:
    """One look at one live dispatch. Safe to call repeatedly."""
    if rec["state"] not in ("working", "merging"):
        return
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
    blocks = _guard_blocks(rec, rec["sessions"])
    if blocks:
        rec["guard_ts"] = max(b["ts"] for b in blocks)
        ent = _ownership(wt)
        real = [b for b in blocks if not any(e["glob"] == b.get("pattern") and e.get("owner") != rec["scope"] for e in ent)]
        _event(rec["finding"]["id"], note="guard", blocks=len(blocks), unexpected=len(real))
        _save(rec, host)
        if real:
            b = real[0]
            return _needs(host, rec, "refused", f"{rec['scope']} was refused something",
                          f"A safety check refused {b.get('tool')} on {b.get('path') or b.get('pattern')}. It was not routed around.")
    if st["live"] and st["waiting"]:
        if not rec.get("waiting_since"):
            # Saved: the watcher re-reads each record from disk every tick, so a clock kept only in memory is always "now".
            rec["waiting_since"] = host.now()
            _save(rec, host)
        if host.now() - rec["waiting_since"] > WAIT_S:
            what = host.waiting_text(st["window"]["index"]) if host.waiting_text else ""
            return _needs(host, rec, "permission", f"{rec['scope']} is waiting for permission",
                          f"{rec['scope']} is waiting for permission to {what or 'continue'}.")
    elif rec.get("waiting_since"):
        rec["waiting_since"] = None
        _save(rec, host)
    if not st["live"] and st["session_id"]:
        return _needs(host, rec, "stuck", f"{rec['scope']} stopped",
                      f"The {rec['scope']} session ended before qe's test and the gates passed.")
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
             "owner": {"scope": flip_scope}, "dir": {},
             "seed": (f"Issue #{rec['finding']['issue']}: the fix is committed on this branch and qe's test for it now passes.\n\n"
                      f"Mark the test fixed, in this worktree, following: {rec['fix'].get('flip') or 'tests/qe/README.md'}\n"
                      f"The case is `{rec['fix']['case']}`. Commit on this branch. Change nothing under src/ or packages/. Never push.")}
    try:
        out = bs.start(host, block, "board", flip_scope, workdir=Path(rec["worktree"]), role="flip")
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


def _tick_merging(host: Host, rec: dict) -> None:
    pr = rec.get("pr") or {}
    c, out = RUNNER(["gh", "pr", "view", pr.get("url", ""), "--json", "state,mergeStateStatus"], Path(rec["worktree"]), 60)
    if c:
        return
    try:
        info = json.loads(out)
    except ValueError:
        return
    if info.get("state") == "MERGED":
        pr["state"] = "MERGED"
        rec["pr"] = pr
        qe_pr = rec["fix"].get("regression_pr") or {}
        if str(qe_pr.get("state", "")).upper() == "OPEN" and qe_pr.get("url"):
            # qe's own pull request rode into this one; close it so it does not sit open.
            RUNNER(["gh", "pr", "close", qe_pr["url"], "--comment", f"Included in {pr.get('url')}"],
                   Path(rec["checkout"]), 60)
        _cleanup(rec)
        transition(host, rec, "done", "watcher", "merged")
    elif info.get("state") == "CLOSED" or info.get("mergeStateStatus") in ("DIRTY",):
        _needs(host, rec, "merge", "The merge did not go through", f"The pull request is {info.get('mergeStateStatus') or 'closed'}.")


def _cleanup(rec: dict) -> None:
    wt, checkout = rec["worktree"], Path(rec["checkout"])
    _git(["worktree", "unlock", wt], checkout)
    _git(["worktree", "remove", wt], checkout)
    _git(["branch", "-d", rec["branch"]], checkout)


class Watcher(threading.Thread):
    def __init__(self, host_factory: Callable[[], Host], interval: float = 10.0):
        super().__init__(daemon=True, name="board-dispatch-watcher")
        self.host_factory, self.interval, self._stop_evt = host_factory, interval, threading.Event()

    def run(self) -> None:
        while not self._stop_evt.wait(self.interval):
            try:
                tick_all(self.host_factory())
            except Exception:  # noqa: BLE001 - a bad tick must not end the watcher
                pass


def tick_all(host: Host) -> None:
    d = bs.board_dir() / "dispatch"
    for p in sorted(d.glob("*.json")):
        rec = bs._read_json(p)
        if isinstance(rec, dict) and rec.get("state") in ("working", "merging", "needs_you"):
            if rec["state"] == "needs_you":
                notify(host, rec)
                continue
            try:
                tick(host, rec)
            except Refused:
                continue


# ------------------------------------------------------------------ what the card shows


def _elapsed(host: Host, rec: dict) -> str:
    m = int((host.now() * 1000 - rec["started_ms"]) / 60000)
    return f"{m} min" if m < 120 else f"{m // 60} h"


def card(host: Host, rec: dict) -> dict:
    s, sc = rec["state"], rec["scope"]
    out: dict = {"state": s, "scope": sc, "elapsed": _elapsed(host, rec) if s in ("working", "needs_you", "fix_ready") else "",
                 "heading": "", "now": "", "evidence": [], "needs": None, "actions": [], "session": {"id": None}, "pr": rec.get("pr"),
                 "rank": RANK.get(s)}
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
    return out


def active(host: Host) -> dict:
    """Every finding in a dispatch state, as `cards` composes it: needs you first, then the most
    recently changed. The board sends these ids to the source so the cap never hides one."""
    recs = []
    for p in (bs.board_dir() / "dispatch").glob("*.json"):
        rec = bs._read_json(p)
        if isinstance(rec, dict) and RANK.get(rec.get("state")) is not None and FINDING.match(p.stem):
            recs.append((RANK[rec["state"]], -int(rec.get("updated_ms") or 0), p.stem, rec))
    return {fid: card(host, rec) for _, _, fid, rec in sorted(recs, key=lambda r: r[:3])[:ACTIVE_MAX]}


def cards(host: Host, ids: list[str]) -> dict:
    out = {}
    for i in ids[:20]:
        rec = get(i) if FINDING.match(i or "") else None
        if rec and rec.get("state"):
            out[i] = card(host, rec)
    return out
