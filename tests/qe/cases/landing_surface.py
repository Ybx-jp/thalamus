"""Where a job's commits land on main, and what the console may do about one that cannot: the
sensorium half, driven through the server's own HTTP surface.

Contract: consultation `691169499d204deb` (architect, 2026-12-01) and the builder's own statement of
it in sensorium's `landing.py`/`gitrepo.py` headers. The board shows every `jobs/*` branch main does
not hold; a branch in conflict is sent to the scope that owns it, which resolves in a worktree of its
own; the framework takes the resolution in and merges at once; Undo takes the merge back off main.

**What is asserted, and by whom.** Every case builds a scratch instance repository with plain git
(`_landing_world`), starts the real `sensorium serve` over it and reads the result back with git
itself. The oracle is the repository, never sensorium's own account of it: a tree compared with
`git rev-parse <ref>^{tree}`, a count with `git rev-list --count`, a worktree with `git worktree
list`. Where a case compares two answers of the server it says which is the one it believes.

**Properties.**

- *Direction.* Undo of a resolved merge restores main's tree exactly, including a change the
  operator made to another file before and after the resolver began (the builder's note: reverting
  against the resolver's first parent drops main's side).
- *Idempotence.* Undo twice answers "already undone" and writes nothing; accept replayed with the
  same body writes nothing.
- *Refusal is not a write.* A branch that is not in conflict is never prepared, sent or accepted into;
  a commit not built on the branch is refused with every ref where it was; every GET leaves refs,
  worktrees and the checkout's status byte-identical.
- *The identity of a branch is one id.* The id the listing gives names one branch, and an action on
  it acts on that branch.
- *Strict at load.* A `landing:` block the parser cannot read, or a schema-1 instance carrying one,
  stops `sensorium serve` with exit 1 before it listens.
- *The record is not the state.* A run recorded `waiting` whose branch has merged reads merged and
  live now; the recorded word survives only as `recorded`.
- *One push per episode.* The listing's `episode` is stable while a conflict lives and new after the
  branch merged and conflicted again (the console keys its push on it; the end-to-end count is
  `landing_console.py`).
"""

from __future__ import annotations

import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

from ..model import Case, FailureClass, Finding, Substrate, Tier
from . import _landing_world as L

_SITE = "sensorium src/sensorium/landing.py + gitrepo.py"
_NEEDS = (Substrate.NEEDS_SENSORIUM,)
_INV = FailureClass.INVARIANT_FALSIFIED


def _short(v, n: int = 400) -> str:
    return re.sub(r"\s+", " ", str(v))[:n]


def _fail(cls, summary: str, witness: str, site: str = _SITE) -> Finding:
    return Finding(cls, summary, witness=_short(witness, 900), site=site)


def _control(summary: str, **w) -> Finding:
    """The instrument, not the code, is at fault: a precondition the case relies on did not hold."""
    return Finding(FailureClass.COLLAPSED_SENTINEL, f"instrument: {summary}", witness=_short(w, 600),
                   site="tests/qe/cases/_landing_world.py")


def _accept(w: L.World, iid: str, prep: dict, resolved: str):
    return w.req("POST", f"landing/{iid}/accept", {"resolved": resolved, "expect_tip": prep["expect_tip"]})


# ---------------------------------------------------------------- 1. undo restores main exactly

def undo_restores_main() -> Finding | None:
    with L.world() as w:
        iid = L.conflict(w)                                    # a.txt on both sides; d.txt on main's
        code, prep = w.req("POST", f"landing/{iid}/prepare", {})
        if code != 200:
            return _control("a branch in conflict was not prepared", code=code, prep=prep)
        w.commit("b.txt", "b operator, after the resolver began\n", "operator moves main during the resolution")
        resolved = L.resolve(w, prep)
        before, before_tree = w.ref("main"), w.tree_of("main")
        code, out = _accept(w, iid, prep, resolved)
        if code != 200 or not out.get("ok") or out.get("state") != "merged":
            return _fail(_INV, "a resolution built from the job branch's tip was not merged although main moved on a file "
                         "the resolution does not touch", f"accept -> {code} {out}")
        if w.tree_of("main") == before_tree:
            return _control("accept left main's tree as it was; the undo below would prove nothing", out=out)
        parent = w.ref("main^1")
        if parent != before:
            return _fail(_INV, "the merge's first parent is not main as it was: reverting it cannot restore main's side",
                         f"main^1={parent[:9]} main-before={before[:9]}")
        if (w.show("main", "a.txt"), w.show("main", "b.txt"), w.show("main", "d.txt")) != \
                ("a resolved\n", "b operator, after the resolver began\n", "d operator\n"):
            return _fail(_INV, "the merged tree lost one side of the work",
                         f"a={w.show('main', 'a.txt')!r} b={w.show('main', 'b.txt')!r} d={w.show('main', 'd.txt')!r}")
        code, undone = w.req("POST", f"landing/{iid}/undo", {"sha": out["full"]})
        if code != 200 or not undone.get("ok"):
            return _fail(_INV, "Undo of a merge it had just made was refused", f"undo -> {code} {undone}")
        after = w.tree_of("main")
        if after != before_tree:
            diff = git_names(w, before_tree, after)
            return _fail(_INV, "main's tree after Undo is not main's tree before the merge",
                         f"differs in: {diff}; a={w.show('main', 'a.txt')!r} b={w.show('main', 'b.txt')!r} "
                         f"d={w.show('main', 'd.txt')!r}")
    return None


def git_names(w: L.World, a: str, b: str) -> str:
    return L.git(w.home, "diff-tree", "-r", "--name-status", a, b) or "(none)"


# ---------------------------------------------------------------- 2. undo twice

def undo_twice() -> Finding | None:
    with L.world() as w:
        sha = w.job_commit("c.txt", "c job\n", "job work on c")
        iid = w.item_id()
        code, early = w.req("POST", f"landing/{iid}/undo", {"sha": sha})
        if early.get("ok") or w.commits_on_main() != 1:
            return _fail(_INV, "Undo of a commit that is not on main did something", f"{code} {early}; commits={w.commits_on_main()}")
        code, merged = w.req("POST", f"landing/{iid}/merge", {})
        if not merged.get("ok"):
            return _control("the clean branch did not merge", merged=merged)
        n = w.commits_on_main()
        code, first = w.req("POST", f"landing/{iid}/undo", {"sha": sha})
        if not first.get("ok") or w.commits_on_main() != n + 1:
            return _fail(_INV, "the first Undo did not put one revert on main", f"{code} {first}; commits {n}->{w.commits_on_main()}")
        after, tree = w.commits_on_main(), w.tree_of("main")
        for k in (2, 3):
            code, again = w.req("POST", f"landing/{iid}/undo", {"sha": sha})
            if again.get("ok") or "already undone" not in str(again.get("refused", "")):
                return _fail(_INV, f"Undo number {k} of the same commit was not answered 'already undone'", f"{code} {again}")
            if w.commits_on_main() != after or w.tree_of("main") != tree:
                return _fail(_INV, f"Undo number {k} wrote to main although it refused",
                             f"commits {after}->{w.commits_on_main()} subjects={L.git(w.home, 'log', '-3', '--format=%s', 'main')!r}")
    return None


# ---------------------------------------------------------------- 3. late commits

def accept_late_commits() -> Finding | None:
    with L.world() as w:
        iid = L.conflict(w)
        prep = w.req("POST", f"landing/{iid}/prepare", {})[1]
        resolved = L.resolve(w, prep)
        late = w.job_commit("c.txt", "c late job\n", "the job adds a commit after the worktree was prepared")
        before = w.ref("main")
        code, out = _accept(w, iid, prep, resolved)
        if code != 200 or out.get("state") != "merged" or w.show("main", "c.txt") != "c late job\n":
            return _fail(_INV, "a commit the job added after prepare, applying cleanly, was not taken in with the resolution",
                         f"accept -> {code} {_short(out)}; main:c.txt={w.show('main', 'c.txt')!r}")
        if subprocess.run(["git", "-C", str(w.home), "merge-base", "--is-ancestor", late, "main"]).returncode:
            return _fail(_INV, "the late commit is not an ancestor of main after accept", f"late={late[:9]}")
        n = int(L.git(w.home, "rev-list", "--no-merges", "--count", f"{before}..main"))
        if out.get("commits") != n:
            return _fail(_INV, "the commit count Undo will quote differs from the commits the merge brought in",
                         f"answer says {out.get('commits')}; git rev-list --no-merges {before[:7]}..main counts {n}")
    with L.world() as w:
        iid = L.conflict(w)
        prep = w.req("POST", f"landing/{iid}/prepare", {})[1]
        resolved = L.resolve(w, prep)
        clash = w.job_commit("a.txt", "a job again\n", "the job changes the same lines again")
        refs = {k: w.ref(k) for k in ("main", L.BRANCH)}
        code, out = _accept(w, iid, prep, resolved)
        if out.get("state") != "moved" or out.get("ok") or code >= 500:
            return _fail(_INV, "a late commit that clashes with the resolution was not answered `moved`", f"{code} {_short(out)}")
        now = {k: w.ref(k) for k in refs}
        if now != refs or w.row() is None or w.row()["state"] != "conflict":
            return _fail(_INV, "a refused accept moved a ref or left the branch out of conflict",
                         f"before={ {k: v[:9] for k, v in refs.items()} } after={ {k: v[:9] for k, v in now.items()} } "
                         f"row={w.row() and w.row()['state']} clash={clash[:9]}")
    return None


# ---------------------------------------------------------------- 4. accept replay

def accept_replay_is_a_no_op() -> Finding | None:
    with L.world() as w:
        iid = L.conflict(w)
        prep = w.req("POST", f"landing/{iid}/prepare", {})[1]
        resolved = L.resolve(w, prep)
        code, first = _accept(w, iid, prep, resolved)
        if first.get("state") != "merged":
            return _control("the first accept did not merge", code=code, first=first)
        main, n, tree = w.ref("main"), w.commits_on_main(), w.tree_of("main")
        code, again = _accept(w, iid, prep, resolved)           # the console retries a call whose answer it lost
        if w.ref("main") != main:
            return _fail(_INV, "accept replayed with the same body wrote to main again",
                         f"main {main[:9]} -> {w.ref('main')[:9]}; {w.commits_on_main() - n} new commit(s): "
                         f"{L.git(w.home, 'log', '-%d' % max(1, w.commits_on_main() - n), '--format=%s', 'main')!r}; "
                         f"replay answered {code} ok={again.get('ok')} state={again.get('state')} "
                         f"full={str(again.get('full'))[:9]} commits={again.get('commits')} (first full={first['full'][:9]}, "
                         f"commits={first.get('commits')}); tree unchanged={w.tree_of('main') == tree}",
                         site="sensorium src/sensorium/gitrepo.py accept")
    return None


# ---------------------------------------------------------------- 5. forged and malformed accepts

def accept_refuses_what_is_not_built_on_the_branch() -> Finding | None:
    with L.world() as w:
        iid = L.conflict(w)
        prep = w.req("POST", f"landing/{iid}/prepare", {})[1]
        L.resolve(w, prep)
        orphan = L.git(w.home, "commit-tree", "-m", "orphan", L.git(w.home, "rev-parse", "main^{tree}"))
        main, tip = w.ref("main"), w.ref(L.BRANCH)
        bodies = {"main as the resolution": {"resolved": main, "expect_tip": prep["expect_tip"]},
                  "an orphan commit": {"resolved": orphan, "expect_tip": prep["expect_tip"]},
                  "the wrong starting tip": {"resolved": main, "expect_tip": main},
                  "a ref name": {"resolved": "main", "expect_tip": "jobs/phone-sync"},
                  "an option": {"resolved": "--output=" + str(w.root / "pwned"), "expect_tip": "-x"},
                  "non-strings": {"resolved": 7, "expect_tip": None}, "a list": [1, 2], "empty": {}}
        for label, body in bodies.items():
            code, out = w.req("POST", f"landing/{iid}/accept", body)
            if code >= 500 or out.get("ok") is True or out.get("state") == "merged":
                return _fail(FailureClass.FAILED_OPEN, f"accept took {label}", f"{code} {_short(out)}")
            if w.ref("main") != main or w.ref(L.BRANCH) != tip:
                return _fail(_INV, f"a refused accept ({label}) moved a ref",
                             f"main {main[:9]}->{w.ref('main')[:9]} branch {tip[:9]}->{w.ref(L.BRANCH)[:9]}")
        if (w.root / "pwned").exists():
            return _fail(FailureClass.BOUNDARY_LEAK, "an option-shaped sha reached git as an option", "the --output file exists")
    return None


# ---------------------------------------------------------------- 6. send only a conflict

def only_a_conflict_is_sent() -> Finding | None:
    with L.world() as w:
        w.job_commit("c.txt", "".join(f"c{i}\n" if i != 1 else "c job\n" for i in range(1, 21)), "job changes line 1 of c")
        iid = w.item_id()
        stages = []
        row = w.row()
        stages.append(("waiting: no job has merged it", row and row["state"], row and row["can_send"]))
        (w.home / "c.txt").write_text("".join(f"c{i}\n" if i != 20 else "c operator\n" for i in range(1, 21)))
        row = w.row()
        stages.append(("waiting: the operator's edits in progress", row and row["state"], row and row["can_send"]))
        if row is None or row["state"] != "waiting" or row["files"] != ["c.txt"]:
            return _control("the branch is not waiting on edits in progress", row=row)
        for label, step in (("with edits in progress", None), ("with nothing in progress", "clean")):
            if step == "clean":
                L.git(w.home, "checkout", "-q", "--", "c.txt")
            base = (w.refs(), w.ref("main"), w.ref(L.BRANCH))
            for method, path, body in (("GET", f"board/items/job-branch/{iid}", None),
                                       ("POST", f"landing/{iid}/prepare", {}),
                                       ("POST", f"landing/{iid}/accept", {"resolved": w.ref("main"), "expect_tip": w.ref(L.BRANCH)})):
                code, out = w.req(method, path, body)
                if path.endswith("accept"):
                    if code >= 500 or out.get("ok") is True or out.get("state") == "merged":
                        return _fail(FailureClass.FAILED_OPEN, f"accept merged for a branch waiting {label}", f"{code} {_short(out)}")
                elif code != 409:
                    return _fail(FailureClass.FAILED_OPEN, f"{path} answered {code}, not 409, for a branch waiting {label}",
                                 _short(out))
            wt = L.git(w.home, "worktree", "list", "--porcelain")
            if "resolve/" in wt or L.git(w.home, "for-each-ref", "refs/heads/resolve/"):
                return _fail(FailureClass.FAILED_OPEN, f"a resolver worktree or branch was made for a branch waiting {label}", wt)
            if (w.refs(), w.ref("main"), w.ref(L.BRANCH)) != base:
                return _fail(_INV, f"refused sends changed the repository ({label})", f"before:\n{base[0]}\nafter:\n{w.refs()}")
        # control: a real conflict on another branch is sent by the same routes
        w.job_commit("b.txt", "b job\n", "second job", branch="jobs/other")
        w.commit("b.txt", "b main\n", "operator edits b")
        other = next(b for b in (w.req("GET", "landing")[1]["repos"][0]["branches"]) if b["branch"] == "jobs/other")
        if other["state"] != "conflict" or w.req("GET", f"board/items/job-branch/{other['id']}")[0] != 200:
            return _fail(_INV, "the control conflict was not offered to a session", f"row={other}")
        code, out = w.req("GET", "board/items/job-branch/instance--no-such-branch")
        if code != 404:
            return _fail(_INV, "an item id naming no branch is not a 404", f"{code} {out}")
    return None


# ---------------------------------------------------------------- 7. reads write nothing

def reads_write_nothing() -> Finding | None:
    with L.world() as w:
        sha = w.job_commit("a.txt", "a job\n", "job edit")
        w.commit("a.txt", "a main\n", "operator edit")
        w.job_commit("c.txt", "c job\n", "waiting", branch="jobs/quiet")
        (w.home / "b.txt").write_text("edits in progress\n")
        iid = w.item_id()
        snap = w.refs()
        first = w.req("GET", "landing")[1]
        answers = [w.req("GET", p, query=q) for p, q in (("landing", ""), (f"landing/{iid}", ""), (f"landing/{iid}", f"sha={sha}"),
                                                         (f"board/items/job-branch/{iid}", ""), ("landing", ""))]
        for code, out in answers:
            if code != 200:
                return _fail(_INV, "a read of the landing surface did not answer 200", f"{code} {_short(out)}")
        if w.refs() != snap:
            return _fail(_INV, "a GET changed a ref, a worktree or the checkout's status", f"before:\n{snap}\nafter:\n{w.refs()}")
        again = w.req("GET", "landing")[1]
        first.pop("checked_ms"), again.pop("checked_ms")
        if first != again:
            return _fail(_INV, "two reads with nothing between them gave different listings",
                         f"{json.dumps(first, sort_keys=True)[:300]} vs {json.dumps(again, sort_keys=True)[:300]}")
    return None


# ---------------------------------------------------------------- 8. the block is strict

VALID = "landing:\n  branches: [jobs/phone-sync]\n  owner: architect\n"
BAD_BLOCKS = {
    "an unknown key": ("landing:\n  branches: [jobs/phone-sync]\n  bogus: 1\n", 2),
    "an unknown policy word": ("landing:\n  branches: [jobs/phone-sync]\n  escalate: {conflict: soon}\n", 2),
    "`now` for waiting": ("landing:\n  branches: [jobs/phone-sync]\n  escalate: {waiting: now}\n", 2),
    "escalate as a word": ("landing:\n  branches: [jobs/phone-sync]\n  escalate: now\n", 2),
    "escalate as a number": ("landing:\n  branches: [jobs/phone-sync]\n  escalate: {conflict: 5}\n", 2),
    "an unknown escalate key": ("landing:\n  branches: [jobs/phone-sync]\n  escalate: {other: now}\n", 2),
    "a duration with no unit": ("landing:\n  branches: [jobs/phone-sync]\n  escalate: {conflict: after 2}\n", 2),
    "branches as a string": ("landing:\n  branches: jobs/phone-sync\n", 2),
    "main as a job branch": ("landing:\n  branches: [main]\n", 2),
    "no branches": ("landing:\n  owner: architect\n", 2),
    "an owner that is not a scope": ("landing:\n  branches: [jobs/phone-sync]\n  owner: Not A Scope\n", 2),
    "checks as a string": ("landing:\n  branches: [jobs/phone-sync]\n  checks: [\"claims-ledger check\"]\n", 2),
    "a relative repo": ("landing:\n  branches: [jobs/phone-sync]\n  repo: some/where\n", 2),
    "a schema-1 instance carrying a block": (VALID, 1),
}
GOOD_BLOCKS = {
    "a plain block": (VALID, 2),
    "durations": ("landing:\n  branches: [jobs/phone-sync]\n  escalate: {conflict: after 2h, waiting: after 1d}\n", 2),
    "no block, schema 1": ("", 1),
}


def block_is_strict() -> Finding | None:
    for label, (block, schema) in BAD_BLOCKS.items():
        with L.instance_only(block, schema) as w:
            code, text = L.refusal(w)
            if code != 1 or not text.startswith("refused:"):
                return _fail(FailureClass.UNENFORCED_SIGNAL, f"`sensorium serve` did not refuse {label}",
                             f"exit={code} output={_short(text)}", site="sensorium src/sensorium/landing_policy.py + registry.py")
    for label, (block, schema) in GOOD_BLOCKS.items():
        with L.instance_only(block, schema) as w:
            code, text = L.refusal(w)
            if code is not None:
                return _control(f"the control `{label}` was refused", exit=code, output=text)
    return None


def owner_is_a_scope_name() -> Finding | None:
    """The block's own pattern for a scope name is lower-case letters, digits and `-`; the owner is what a
    Send is addressed to, so a value the pattern would refuse must be refused at load, trailing newline included."""
    for label, value in (("a trailing newline", '"architect\\n"'), ("a newline inside", '"arch\\nitect"'), ("a space", '"arch itect"')):
        block = f"landing:\n  branches: [jobs/phone-sync]\n  owner: {value}\n"
        with L.instance_only(block) as w:
            code, text = L.refusal(w)
            if code is None:
                return _fail(FailureClass.UNENFORCED_SIGNAL, f"an owner with {label} was accepted at load",
                             f"owner: {value} -> `sensorium serve` started; the item block's owner.scope would be {json.loads(value)!r}",
                             site="sensorium src/sensorium/landing_policy.py SCOPE")
    return None


# ---------------------------------------------------------------- 9. one id, one branch

def item_id_names_one_branch() -> Finding | None:
    with L.world() as w:
        w.job_commit("a.txt", "dotted\n", "on a.b", branch="jobs/a.b")
        w.job_commit("b.txt", "underscored\n", "on a_b", branch="jobs/a_b")
        rows = w.req("GET", "landing")[1]["repos"][0]["branches"]
        ids = {r["branch"]: r["id"] for r in rows}
        if set(ids) != {"jobs/a.b", "jobs/a_b"}:
            return _control("both branches should be listed", ids=ids)
        if len(set(ids.values())) != 2:
            acted = w.req("POST", f"landing/{ids['jobs/a_b']}/merge", {})[1]
            return _fail(_INV, "two job branches share one id, so a tap on one row acts on the other",
                         f"ids={ids}; POST merge on the row for jobs/a_b merged "
                         f"{acted.get('merge', {}).get('branch')} (main has a.txt={w.show('main', 'a.txt')!r}, "
                         f"b.txt={w.show('main', 'b.txt')!r})")
    return None


# ---------------------------------------------------------------- 10. the run record is not the state

def run_record_follows_the_refs() -> Finding | None:
    with L.world() as w:
        sha = w.job_commit("c.txt", "c job\n", "work")
        shapes = {"abcd0001": lambda rec: {"landing": rec}, "abcd0002": lambda rec: {"library": {"landing": rec}}}
        record = {"branch": L.BRANCH, "repo": str(w.home), "sha": sha[:7], "full": sha, "merge": {"state": "waiting"}}
        for rid, shape in shapes.items():
            w.sql("INSERT INTO runs (id, job, scope, version, started_ms, status, detail) VALUES (?, ?, ?, ?, ?, ?, ?)",
                  (rid, "phone-sync", "main", "v", 1000, "silent", json.dumps(shape(record))))
        for rid in shapes:
            code, run = w.req("GET", f"runs/{rid}")
            lan = (run or {}).get("landing") or {}
            if code != 200 or lan.get("state") != "waiting" or lan.get("on_main") is not False:
                return _control("a recorded-waiting run on an unmerged branch does not read waiting and not live", run=lan, code=code)
        code, merged = w.req("POST", f"landing/{w.item_id()}/merge", {})
        if not merged.get("ok"):
            return _control("the branch did not merge", merged=merged)
        for rid in shapes:
            code, run = w.req("GET", f"runs/{rid}")
            lan = (run or {}).get("landing") or {}
            text = json.dumps(lan).lower()
            if lan.get("state") != "merged" or lan.get("on_main") is not True or "not live" in text or lan.get("recorded") != "waiting":
                return _fail(_INV, "a run recorded `waiting` whose branch has merged does not read merged and live",
                             f"run {rid}: state={lan.get('state')} on_main={lan.get('on_main')} recorded={lan.get('recorded')} "
                             f"(main holds {sha[:7]}: {w.ref('main') == sha})")
    return None


# ---------------------------------------------------------------- 11. an episode is one conflict

def episode_is_one_conflict() -> Finding | None:
    with L.world() as w:
        iid = L.conflict(w)
        first = w.row()
        if first is None or first["state"] != "conflict" or not first["episode"]:
            return _control("no conflict episode to read", row=first)
        episode = first["episode"]
        seen = [("a poll", w.row()["episode"])]
        w.job_commit("c.txt", "c more\n", "the job adds a commit while the conflict stands")
        seen.append(("a job commit on the conflicted branch", w.row()["episode"]))
        w.commit("b.txt", "b operator\n", "main moves, unrelated")
        seen.append(("main moving on another file", w.row()["episode"]))
        (w.home / "d.txt").write_text("edits in progress\n")
        seen.append(("edits in progress in the checkout", w.row()["episode"]))
        L.git(w.home, "checkout", "-q", "--", "d.txt")
        for label, got in seen:
            if got != episode:
                return _fail(_INV, f"the conflict's episode changed on {label}, so the console would push again for one conflict",
                             f"episode {episode} -> {got}")
        prep = w.req("POST", f"landing/{iid}/prepare", {})[1]
        code, out = _accept(w, iid, prep, L.resolve(w, prep))
        if out.get("state") != "merged" or w.row() is not None:
            return _control("the conflict did not resolve and leave the listing", out=out, row=w.row())
        w.job_commit("a.txt", "a second job\n", "the job works again")
        w.commit("a.txt", "a main again\n", "the operator edits the same lines again")
        second = w.row()
        if second is None or second["state"] != "conflict":
            return _control("a second conflict did not arise", row=second)
        if second["episode"] == episode:
            return _fail(_INV, "a conflict arising after a merge has the previous conflict's episode, so it would not push",
                         f"episode {episode} both times")
    return None


# ---------------------------------------------------------------- 12. hostile ids and bodies

def hostile_requests_are_refused_not_run() -> Finding | None:
    with L.world() as w:
        iid = L.conflict(w)
        snap, main, tip = w.refs(), w.ref("main"), w.ref(L.BRANCH)
        ids = ["..", "%2e%2e", "..%2f..%2fetc", "a" * 82, "a" * 81, "instance--", "instance--phone-sync%00", "instance--phone-sync;id",
               "$(id)", "instance--phone-sync%0a", "-rf", iid.upper()]
        for ident in ids:
            for method, path in (("GET", f"landing/{ident}"), ("GET", f"board/items/job-branch/{ident}"), ("POST", f"landing/{ident}/merge"),
                                 ("POST", f"landing/{ident}/prepare"), ("POST", f"landing/{ident}/release"), ("POST", f"landing/{ident}/undo")):
                code, out = w.req(method, path, {"sha": "abcd1234"} if method == "POST" else None)
                if code >= 500 or code == 200 and ident != iid:
                    return _fail(_INV, f"{method} {path} answered {code}", _short(out))
        for sha in ("", "0" * 40, "f" * 4, "g" * 8, "ABCD", "abc", "a" * 41, 5, None, ["a"], "abcd1234; rm -rf /"):
            code, out = w.req("POST", f"landing/{iid}/undo", {"sha": sha})
            if code >= 500 or out.get("ok"):
                return _fail(_INV, "Undo took a malformed or unknown commit", f"sha={sha!r} -> {code} {_short(out)}")
        if w.refs() != snap or w.ref("main") != main or w.ref(L.BRANCH) != tip:
            return _fail(_INV, "hostile ids or shas changed the repository", f"before:\n{snap}\nafter:\n{w.refs()}")
        if w.req("GET", f"board/items/job-branch/{iid}")[0] != 200:
            return _fail(_INV, "the server no longer serves the conflict after hostile requests", "")
    return None


# ---------------------------------------------------------------- 13. concurrent taps

def concurrent_merge_taps_make_one_merge() -> Finding | None:
    with L.world() as w:
        w.job_commit("c.txt", "c job\n", "job work")
        w.commit("b.txt", "b operator\n", "operator moves main")      # a real merge commit, not a fast-forward
        iid = w.item_id()
        before = w.commits_on_main()
        with ThreadPoolExecutor(8) as pool:
            replies = list(pool.map(lambda _: w.req("POST", f"landing/{iid}/merge", {}), range(8)))
        bad = [(c, o) for c, o in replies if c != 200 or not o.get("ok")]
        if bad:
            return _fail(_INV, "a concurrent tap on Try merging now was refused or failed", _short(bad[0]))
        added = w.commits_on_main() - before
        if added != 2 or w.row() is not None:       # the job's commit and one merge commit
            return _fail(_INV, "eight simultaneous merge taps did not make exactly one merge",
                         f"main gained {added} commits: {L.git(w.home, 'log', '-%d' % max(added, 1), '--format=%s', 'main')!r}")
    return None


# ---------------------------------------------------------------- 14. the fields a listing and a conflict carry

def listing_fields_and_diff() -> Finding | None:
    with L.world() as w:
        iid = L.conflict(w)
        w.job_commit("c.txt", "c tune\n", "Apply a replay-gated change to alpha", branch="jobs/tune")
        w.job_commit("e.txt", "e\n", "Ship a retro's change to beta", branch="jobs/tune")
        w.job_commit("f.txt", "f\n", "Apply a replay-gated change to gamma", branch="jobs/not-a-tuner")
        w.job_commit("g.txt", "g\n", "done", branch="jobs/gone")
        w.req("POST", f"landing/{w.item_id_of('jobs/gone')}/merge", {})
        snap = w.refs()
        rows = {b["branch"]: b for b in w.req("GET", "landing")[1]["repos"][0]["branches"]}
        repo = w.req("GET", "landing")[1]["repos"][0]
        total = len(L.git(w.home, "for-each-ref", "--format=%(refname)", "refs/heads/jobs/").split())
        if repo.get("total") != total or "jobs/gone" in rows:
            return _fail(_INV, "the repository's `total` is not git's count of jobs/* branches, merged ones included",
                         f"total={repo.get('total')} git={total} rows={sorted(rows)}")
        if rows["jobs/tune"].get("tuned") != ["alpha", "beta"] or rows["jobs/not-a-tuner"].get("tuned") != [] \
                or rows[L.BRANCH].get("tuned") != []:
            return _fail(_INV, "`tuned` is not the jobs the pending commit subjects name, on a tune branch only",
                         f"tune={rows['jobs/tune'].get('tuned')} other={rows['jobs/not-a-tuner'].get('tuned')}")
        code, d = w.req("GET", f"landing/{iid}/diff")
        text = json.dumps(d)
        if code != 200 or [f.get("path") for f in d.get("files", [])] != ["a.txt"] or "a main" not in text or "a job" not in text:
            return _fail(_INV, "the diff of a conflict does not show both sides of the one file they clash in", f"{code} {_short(d)}")
        quiet = rows["jobs/tune"]["id"]
        code, d = w.req("GET", f"landing/{quiet}/diff")
        if code != 200 or d.get("files") != [] or w.req("GET", "landing/instance--nothing-here/diff")[0] != 404:
            return _fail(_INV, "a branch that does not conflict has files in its diff, or an unknown id is not a 404",
                         f"{code} {_short(d)}")
        if w.refs() != snap:
            return _fail(_INV, "reading the diff changed the repository", w.refs())
    return None


def merged_rows_in_others() -> Finding | None:
    with L.world() as w:
        w.job_commit("c.txt", "c job\n", "work", branch="jobs/side")
        w.job_commit("e.txt", "e job\n", "more", branch="jobs/side")
        w.job_commit("b.txt", "b job\n", "main job")
        side_id = next(b["id"] for b in w.req("GET", "landing")[1]["repos"][0]["branches"] if b["branch"] == "jobs/side")
        w.req("POST", f"landing/{side_id}/merge", {})
        side_sha = L.git(w.home, "rev-parse", "jobs/side")
        n = int(L.git(w.home, "rev-list", "--no-merges", "--count", f"{side_sha}^1..{side_sha}")) if \
            len(L.git(w.home, "rev-list", "--parents", "-1", side_sha).split()) > 2 else 2
        rec = {"branch": L.BRANCH, "repo": str(w.home), "sha": "abc1234", "merge": {"state": "waiting"},
               "others": [{"branch": "jobs/side", "state": "merged", "sha": side_sha[:7], "commits": 2}]}
        w.sql("INSERT INTO runs (id, job, scope, version, started_ms, status, detail) VALUES (?, ?, ?, ?, ?, ?, ?)",
              ("abcd0009", "phone-sync", "main", "v", 1000, "silent", json.dumps({"landing": rec})))
        code, run = w.req("GET", "runs/abcd0009")
        others = ((run or {}).get("landing") or {}).get("others") or []
        row = next((o for o in others if o.get("branch") == "jobs/side"), None)
        if code != 200 or row is None:
            return _fail(_INV, "a branch this run's open_branch merged is not among the run's others",
                         f"{code} others={_short(others)}")
        if row.get("state") != "merged" or row.get("sha") != side_sha[:7] or row.get("commits") != 2 or n != 2:
            return _fail(_INV, "the merged row does not carry the merge's sha and commit count",
                         f"row sha={row.get('sha')} commits={row.get('commits')} state={row.get('state')}; git head {side_sha[:7]}, {n} commits")
    return None


def _case(name: str, run, summary: str, classes=(_INV,), issue: int = 0) -> Case:
    return Case(name=name, tier=Tier.FAST, substrate=_NEEDS, classes=tuple(classes), run=run, summary=summary, issue=issue)


CASES = (
    _case("landing-undo-restores-main-exactly", undo_restores_main,
          "resolve, accept, merge, Undo: main's tree equals its tree before the merge, with the operator's changes before and "
          "after the resolver began"),
    _case("landing-undo-twice-writes-nothing", undo_twice,
          "Undo of a commit not yet on main, and a second and third Undo of one already taken back, answer a refusal and add no revert"),
    _case("landing-accept-takes-late-commits-or-moves", accept_late_commits,
          "commits the job adds after prepare are taken in when they apply, and a clash answers `moved` with every ref where it was"),
    _case("landing-accept-replay-is-a-no-op", accept_replay_is_a_no_op,
          "accept called twice with one body writes to main once"),
    _case("landing-accept-refuses-what-is-not-built-on-the-branch", accept_refuses_what_is_not_built_on_the_branch,
          "a forged, orphan, option-shaped or malformed accept is refused with no ref moved",
          classes=(_INV, FailureClass.FAILED_OPEN, FailureClass.BOUNDARY_LEAK)),
    _case("landing-only-a-conflict-is-sent", only_a_conflict_is_sent,
          "a branch waiting on edits in progress, or on no merge yet, is never offered, prepared or accepted into; a conflict is",
          classes=(_INV, FailureClass.FAILED_OPEN)),
    _case("landing-reads-write-nothing", reads_write_nothing,
          "every GET of the landing surface leaves refs, worktrees and the checkout as they were, and repeats its answer"),
    _case("landing-block-is-strict-at-load", block_is_strict,
          "an unknown key, an unreadable escalate or a schema-1 instance carrying a block stops the server before it listens",
          classes=(FailureClass.UNENFORCED_SIGNAL, FailureClass.COLLAPSED_SENTINEL)),
    _case("landing-owner-is-a-scope-name", owner_is_a_scope_name,
          "an owner the scope-name pattern would refuse, a trailing newline included, is refused at load",
          classes=(FailureClass.UNENFORCED_SIGNAL,)),
    _case("landing-item-id-names-one-branch", item_id_names_one_branch,
          "two job branches never share an id, so an action on a row acts on that row's branch"),
    _case("landing-run-record-follows-the-refs", run_record_follows_the_refs,
          "a run recorded `waiting` whose branch has merged reads merged and live, in the top-level and the nested record shape"),
    _case("landing-episode-is-one-conflict", episode_is_one_conflict,
          "the episode the console keys its push on is stable while a conflict stands and new after a merge and a second conflict"),
    _case("landing-listing-fields-and-conflict-diff", listing_fields_and_diff,
          "`total` is git's count of jobs/* branches, `tuned` names the jobs a tune branch's subjects name, and a conflict's diff shows both "
          "sides of the file they clash in without writing"),
    _case("landing-merged-rows-in-a-runs-others", merged_rows_in_others,
          "a branch the run's open_branch merged appears among the run's others with its sha and commit count"),
    _case("landing-hostile-requests-are-refused-not-run", hostile_requests_are_refused_not_run,
          "malformed ids and shas answer 4xx and leave the repository as it was", classes=(_INV,)),
    _case("landing-concurrent-merge-taps-make-one-merge", concurrent_merge_taps_make_one_merge,
          "eight simultaneous Try-merging-now taps on one branch make one merge and no failure"),
)
