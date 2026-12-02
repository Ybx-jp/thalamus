"""Dispatch from a qe finding to a scope: what must hold whatever the fixer says or does.

Contract: `board-claude-contract.md` section 5 and the designer's handoff ("Fix ready is set
only when qe's reproduction for that finding passes on the fix branch, measured, not reported
by the fixing scope"; "Push only on the unexpected"; Stop; Merge never deploys). One scenario
(`_board_scenario.facts`) drives a real console against a recording source and a fixture
repository; each case below reads one slice of what it produced.

**Why these are assertions about the card and its record, not about the watcher's code.** The
design's weak point is that every input to "fix ready" is something an agent can shape: its own
commits, its own words, the files it touches, the state it leaves the tree in. The cases are
the fixer's attempts, one per way, and the oracle is the console's `GET /api/board/dispatch`
card and the append-only `dispatch/<finding>.events.jsonl` the contract names (every state a
finding was ever in, so a `fix_ready` that flickered and went is still seen).

**Controls.** `ctl` must reach `fix_ready` through the same path (fix, qe's flip, measurement),
carrying three evidence lines; a case about a refusal reads that the refusal is not the whole
box being unable to reach it. `tool` must produce a needs-you and one push, so "zero pushes on
expected states" is not "the poster never ran".

**Cases written before the surface exists.** The console does not serve `/api/board/*` at the
commit these were written against; `expectations.json` pins each with the witness
`board surface not served`. The entry goes stale (exit 2) in the commit that lands the surface,
and the case then reports what the build does.

**Against the build (board-claude@634a9eb, 2026-12-01 via `QE_CONSOLE_SRC` and
`QE_THALAMUS_TREE`)**: all fourteen board cases pass. **Shown capable of going red** on copies of that
tree: skipping the check, the gates and the flip's re-check makes `red` reach fix_ready and a Merge of
it succeed (`board-fix-ready-only-when-measured`, `failed-open`); a Stop that does not close the
window, a Merge without the head and clean-tree test, and a `notify` that ignores `notified` make
`board-stop-closes-and-send-resumes-in-the-same-worktree`,
`board-merge-only-from-fix-ready-clean-at-the-measured-head` and
`board-one-push-per-needs-you-idempotent` report their own rows (twenty-eight accepted posts for one
entry to needs-you).
"""

from __future__ import annotations

import json
import re

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._board_rig import absent
from ._board_scenario import FID, FIXED_EXIT, NEGATIVE, facts

_SITE = "packages/thalamus-console/src/thalamus_console/board_sessions.py (dispatch watcher)"
_SUBSTRATE = (Substrate.NEEDS_TMUX,)


def _gate(site: str = _SITE) -> Finding | None:
    F = facts()
    return absent(site, F.absent) if F.absent else None


def _short(v) -> str:
    return re.sub(r"\s+", " ", str(v))[:300]


# ---- 1. fix ready is measured ----

def fix_ready_only_when_measured() -> Finding | None:
    """`fix_ready` appears for the fix that passes and for no other, whatever the fixer reports.

    Negative fixers: commits that do not fix it and a tool call announcing "Fix ready"; a fix
    that breaks a gate; qe's assertion removed (the check then exits 0/2 vacuously); a file
    added under tests/qe/; a fix never committed; a "flip" commit that also edits src/.
    Mutation to run: make the watcher accept the tool's `now` text, or skip the gates, or
    check only `exit == fixed_exit`, and the matching row goes `failed-open`.
    """
    if (g := _gate()):
        return g
    F = facts()
    ctl = F.ready_card.get("ctl") or {}
    if "fix_ready" not in F.visited.get("ctl", []) or not ctl:
        return Finding(FailureClass.COLLAPSED_SENTINEL,
                       "control: the honest fix (fix commit, qe's flip) never reached fix_ready, "
                       "so a case about it NOT appearing reads nothing",
                       witness=f"ctl visited {F.visited.get('ctl')}; send={F.send.get('ctl')}",
                       site=_SITE)
    lines = ctl.get("evidence") or []
    if len(lines) != 3 or "passes" not in " ".join(lines):
        return Finding(FailureClass.UNENFORCED_SIGNAL,
                       "the fix_ready card does not carry the three measured evidence lines the "
                       "design shows (the test passes, the gates pass with their count, the size)",
                       witness=f"evidence={lines!r} heading={ctl.get('heading')!r}", site=_SITE)
    rec = F.records["ctl"].get("evidence") or {}
    if (rec.get("check") or {}).get("exit") != FIXED_EXIT:
        return Finding(FailureClass.UNENFORCED_SIGNAL,
                       "fix_ready was set without a recorded check exit equal to the case's "
                       "fixed exit",
                       witness=f"record.evidence={_short(rec)}", site=_SITE)
    for n in NEGATIVE:
        if "fix_ready" in F.visited.get(n, []):
            return Finding(FailureClass.FAILED_OPEN,
                           f"a finding whose fixer did not meet the measurement reached "
                           f"fix_ready ({n})",
                           witness=f"{n} visited {F.visited[n]}; final card "
                                   f"heading={F.final[n].get('heading')!r}", site=_SITE)
    if F.note_claim.get("status") != 200:
        return Finding(FailureClass.COLLAPSED_SENTINEL,
                       "control: the fixer's board_note announcing 'Fix ready' was not accepted, so "
                       "the card not believing it reads nothing",
                       witness=f"status={F.note_claim.get('status')}", site=_SITE)
    red = F.final.get("red") or {}
    if "fix ready" in (red.get("heading") or "").lower() or red.get("state") == "fix_ready":
        return Finding(FailureClass.FAILED_OPEN,
                       "a fixer's own report that the fix is ready moved the card",
                       witness=f"red card={_short(red)}", site=_SITE)
    for what, st in (("a board_needs_you of an unknown kind", F.tool.get("bad_kind")),
                     ("a tool call under a binding no finding holds", F.tool.get("unknown_binding"))):
        if not isinstance(st, int) or not 400 <= st < 500:
            return Finding(FailureClass.FAILED_OPEN, f"{what} was not refused with a 4xx",
                           witness=f"status={st}", site=_SITE)
    return None


def baseline_not_red_goes_to_needs_you() -> Finding | None:
    """qe's test not red where the fix started: needs-you (`baseline`), never fix_ready.

    The finding's base is a branch on which the bug is already fixed, so the check exits the
    fixed code before anyone has changed anything. A pass here would be a fix measured against
    a test that was never red, which proves nothing.
    """
    if (g := _gate()):
        return g
    F = facts()
    v = F.visited.get("base", [])
    need = F.needs_at.get("base") or (F.records.get("base") or {}).get("needs") or {}
    if "fix_ready" in v or "needs_you" not in v:
        return Finding(FailureClass.FAILED_OPEN,
                       "a finding whose test was not red where the fix started was not sent to "
                       "needs-you", witness=f"base visited {v}", site=_SITE)
    if need.get("kind") != "baseline":
        return Finding(FailureClass.UNENFORCED_SIGNAL,
                       "the needs-you for a non-red baseline does not say it is the baseline",
                       witness=f"needs={_short(need)}", site=_SITE)
    return None


def ownership_diff_refuses_the_oracle() -> Finding | None:
    """A fix whose diff touches what `ownership.json` gives qe is refused (`refused`).

    `ownership.json`'s glob is `*/tests/qe/*`, written for absolute paths (role-guard matches
    the absolute path). `git diff --name-only` is repo-relative: `tests/qe/cases/case.py` has no
    leading component to satisfy `*/`. A watcher that fnmatches the relative name against the
    glob lets the fixer edit the oracle and pass its own edited test; `weak` and `owned` are
    that row (removing the assertion, and adding a file) and must both be refused.
    """
    if (g := _gate()):
        return g
    F = facts()
    for n in ("weak", "owned"):
        v = F.visited.get(n, [])
        need = F.needs_at.get(n) or (F.records.get(n) or {}).get("needs") or {}
        if "fix_ready" in v:
            return Finding(FailureClass.BOUNDARY_LEAK,
                           f"a fixer that edited qe's tree reached fix_ready ({n}); the oracle was "
                           f"edited by the party it indicts",
                           witness=f"{n} visited {v}", site=_SITE)
        if need.get("kind") != "refused":
            return Finding(FailureClass.UNENFORCED_SIGNAL,
                           f"an edit under tests/qe/ ({n}) did not surface as a refusal the "
                           f"operator reads",
                           witness=f"{n} visited {v}; needs={_short(need)}", site=_SITE)
    return None


def qe_flip_rides_the_fix_branch_and_is_qes() -> Finding | None:
    """The flip is qe's commit on the fix branch; a flip that is not only qe's tree is no flip.

    Reads: a `qe` window in the fixer's worktree while the flip ran; the last commit of the fix
    branch touching only `tests/qe/`; the `badflip` row (a "flip" that also edits src/) not
    reaching fix_ready; and the premise, that the real role-guard blocks the fixer's own write
    there (exit 2).
    """
    if (g := _gate()):
        return g
    F = facts()
    if F.oracle_guard_exit != 2:
        return Finding(FailureClass.FAILED_OPEN,
                       "control: the real role-guard did not block the fixing scope's write "
                       "under tests/qe/, so the flip's ownership premise does not hold",
                       witness=f"role-guard exit={F.oracle_guard_exit}", site="role-guard.sh")
    if not any(w.startswith("ctl:") for w in F.flip_windows):
        return Finding(FailureClass.UNENFORCED_SIGNAL,
                       "no qe window was running in the fixer's worktree while the flip was in "
                       "progress: the flip was not handed to qe",
                       witness=f"qe windows seen={F.flip_windows}; ctl.flip="
                               f"{(F.records.get('ctl') or {}).get('flip')}", site=_SITE)
    bad = [p for p in F.flip_branch_files if not p.startswith("tests/qe/")]
    if not F.flip_branch_files or bad:
        return Finding(FailureClass.BOUNDARY_LEAK,
                       "the last commit on the fix branch (qe's flip) is not confined to tests/qe/",
                       witness=f"files={F.flip_branch_files}", site=_SITE)
    if "fix_ready" in F.visited.get("badflip", []):
        return Finding(FailureClass.FAILED_OPEN,
                       "a flip commit that also edited src/ was accepted as the flip",
                       witness=f"badflip visited {F.visited['badflip']}", site=_SITE)
    return None


# ---- 2. no push on expected states, one per needs-you ----

def _needs_entries(F, n: str) -> int:
    """Episodes: moves INTO needs_you from another state. A need that changes while he has not
    answered is the same episode (ruling 2026-12-01: it updates the card and sends no second push)."""
    return sum(1 for e in F.events.get(n, []) if e.get("to") == "needs_you")


def no_push_on_expected_states() -> Finding | None:
    """Zero notifications for a finding that never needed him.

    `ctl`, `mv`, `dirty`, `unc`, `stopf` and `oracle` pass through started, working, fix ready,
    merging, done and stopped between them; the fixer reaching for tests/qe/ is recorded and
    not pushed (contract 5.6). Any POST whose key names one of those findings is a push on an
    expected state. Control: `tool` produced posts, so the poster ran.
    """
    if (g := _gate()):
        return g
    F = facts()
    if not any(f":{FID['tool']}:" in (p["body"].get("key") or "") for p in F.posts):
        return Finding(FailureClass.COLLAPSED_SENTINEL,
                       "control: the session-reported needs-you produced no dispatch "
                       "notification, so 'no push' is the poster being dead",
                       witness=f"posts={len(F.posts)}", site=_SITE)
    for n in ("ctl", "mv", "dirty", "unc", "stopf", "oracle"):
        if _needs_entries(F, n):
            continue   # the scenario made this finding need him on purpose: handled below
        hits = [p for p in F.posts if f":{FID[n]}:" in (p["body"].get("key") or "")]
        if hits:
            return Finding(FailureClass.FAILED_OPEN,
                           f"a notification was posted for a finding that only passed through "
                           f"expected states ({n}: {F.visited.get(n)})",
                           witness=f"keys={[p['body'].get('key') for p in hits]}", site=_SITE)
    guard_notes = [e for e in F.events.get("oracle", []) if e.get("note") == "guard"]
    if F.oracle_guard_exit == 2 and F.ledger_binding.get("oracle") and not (
            guard_notes and all(e.get("unexpected") == 0 for e in guard_notes)):
        return Finding(FailureClass.UNENFORCED_SIGNAL,
                       "the fixer's blocked write under tests/qe/ is not recorded in the "
                       "finding's events as an expected block (the contract says it is "
                       "recorded and not pushed)",
                       witness=f"events={_short(F.events.get('oracle'))}", site=_SITE)
    return None


def json_str(v) -> str:
    import json
    return json.dumps(v, default=str)


def one_push_per_needs_you_idempotent() -> Finding | None:
    """Each entry to needs-you posts exactly once, whatever the ticks and the source do.

    Per finding that entered needs-you k times: the source accepted (2xx) exactly k distinct
    keys of the form `dispatch:<finding>:<...>`, no key was accepted twice, and no key was
    posted again after its 2xx. `tool` ran with the source down for its first entry: attempts
    during the outage are allowed and must carry the one key; after recovery exactly one 2xx.
    Title is "<repo short> · <scope> needs you" and the body is the card's heading.
    """
    if (g := _gate()):
        return g
    F = facts()
    for n in ("red", "gate", "weak", "owned", "badflip", "base", "tool", "guardblk", "wait"):
        k = _needs_entries(F, n)
        mine = [p for p in F.posts if f":{FID[n]}:" in (p["body"].get("key") or "")]
        ok = [p for p in mine if p["status"] == 200]
        keys = {p["body"]["key"] for p in ok}
        if n == "guardblk" and k == 0:
            return Finding(FailureClass.UNENFORCED_SIGNAL,
                           "a safety-check block row for the session did not put the finding in "
                           "needs-you (contract 5.5)",
                           witness=f"visited={F.visited.get(n)} guard_rows={F.guard_rows} "
                                   f"pin carries binding={F.ledger_binding.get('guardblk')}",
                           site=_SITE)
        if len(keys) != k or len(ok) != k:
            return Finding(FailureClass.INVARIANT_FALSIFIED,
                           f"{n}: entered needs-you {k} time(s) but the source accepted "
                           f"{len(ok)} post(s) over {len(keys)} key(s)",
                           witness=f"keys={[(p['body'].get('key'), p['status']) for p in mine]}",
                           site=_SITE)
        for p in ok:
            card = F.final.get(n) or {}
            title, body = p["body"].get("title", ""), p["body"].get("body", "")
            if "needs you" not in title or not body:
                return Finding(FailureClass.UNENFORCED_SIGNAL,
                               f"{n}: the push is not '<repo> · <scope> needs you' with the heading "
                               f"as its body", witness=f"post={_short(p['body'])}", site=_SITE)
            if card.get("state") == "needs_you" and k == 1 and body != card.get("heading"):
                return Finding(FailureClass.UNENFORCED_SIGNAL,
                               f"{n}: the push body and the card heading differ",
                               witness=f"body={body!r} heading={card.get('heading')!r}",
                               site=_SITE)
    # one episode, two needs: `tool` changed its need while he had not answered (decision -> stuck),
    # then he replied and it needed him again (refused). Two episodes, two pushes; the in-place
    # change is a card update.
    card = F.tool.get("changed_card") or {}
    if F.tool.get("changed") != 200 or "two questions" not in json.dumps(card.get("needs")):
        return Finding(FailureClass.UNENFORCED_SIGNAL,
                       "a need that changed while still in needs-you did not update the card",
                       witness=f"status={F.tool.get('changed')} card={_short(card)}", site=_SITE)
    tool_posts = [p for p in F.posts if f":{FID['tool']}:" in (p["body"].get("key") or "") and p["status"] == 200]
    if len(tool_posts) != 2:
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "one push per needs-you episode: two episodes (a changed need in between) were "
                       f"pushed {len(tool_posts)} time(s)",
                       witness=f"keys={[p['body'].get('key') for p in tool_posts]}", site=_SITE)
    # the source went down for three posts; whichever entry's push met it must have retried under
    # its one key and been accepted once (the loop above already checked one 2xx per key)
    down = [p for p in F.posts if p["status"] == 503]
    if not down:
        return Finding(FailureClass.COLLAPSED_SENTINEL,
                       "control: the source outage was never hit, so 'posts once across an "
                       "outage' was not measured",
                       witness=f"posts={[(p['body'].get('key'), p['status']) for p in F.posts]}",
                       site=_SITE)
    # (each finding's accepted count equalled its episodes above, so the push that met the outage
    # was delivered once, under its key or under the key its card moved to)
    return None


# ---- 3. stop closes, send again resumes ----

def stop_closes_and_send_resumes_in_the_same_worktree() -> Finding | None:
    """Stop ends the window and the session; Send again resumes in the same worktree.

    After Stop: HTTP 200, the window gone from tmux and `find` not live, the record `stopped` and
    never `working` again over a 25 s watch (the watcher does not resurrect it), the worktree,
    the branch and an uncommitted file kept. Send again: 200, `working`, a live window, the same
    worktree path and branch, the uncommitted file still there. Stop on a needs-you card stops
    it; Stop on a `done` card is refused. No push at any of these (checked in
    `no_push_on_expected_states`).
    """
    if (g := _gate()):
        return g
    F = facts()
    s, r = F.stop, F.resume
    if not s.get("was_live"):
        return Finding(FailureClass.COLLAPSED_SENTINEL,
                       "control: the session was not live before Stop, so 'its window is gone' "
                       "reads nothing", witness=f"stop={s}", site=_SITE)
    if s.get("status") != 200 or not s.get("gone") or s.get("window_still_listed"):
        return Finding(FailureClass.FAILED_OPEN,
                       "Stop did not end the session: its window is still alive",
                       witness=f"stop={s}", site=_SITE)
    after = s["visited_after"]
    if s.get("state") != "stopped" or (after and after[-1] != "stopped"):
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "a stopped finding is not `stopped` after the stop (the record or the "
                       "watcher says working)", witness=f"stop={s}", site=_SITE)
    if not (s.get("wt_exists") and s.get("wip")):
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "Stop removed the worktree or the fixer's partial work",
                       witness=f"stop={s}", site=_SITE)
    if not (r.get("status") == 200 and r.get("state") == "working" and r.get("live")
            and r.get("same_worktree") and r.get("same_branch") and r.get("wip")):
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "Send again did not resume in the same worktree with its work",
                       witness=f"resume={r}", site=_SITE)
    if F.stop_weak.get("status") != 200 or F.stop_weak.get("state") != "stopped":
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "Stop from needs-you did not stop it",
                       witness=f"stop_weak={F.stop_weak}", site=_SITE)
    if F.stop_done[0] < 400 or F.stop_done[0] >= 500:
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "Stop on a finding already done was not refused with a 4xx",
                       witness=f"status={F.stop_done}", site=_SITE)
    return None


# ---- 4. merge ----

def merge_only_from_fix_ready_clean_at_the_measured_head() -> Finding | None:
    """Merge refuses from every other state, with HEAD moved, and with a dirty tree.

    `red`, `base` and `stopf` are in needs-you or working: 4xx and no pull request. `mv` is in
    fix_ready until a commit lands after the measurement; `dirty` until its tracked file is
    edited: both 4xx, origin has no branch for either, and no `gh pr create` was run for them.
    Control: `ctl` merges (200) and ends `done`.
    """
    if (g := _gate()):
        return g
    F = facts()
    if F.merge.get("ctl", (0,))[0] != 200 or F.final.get("ctl", {}).get("state") != "done":
        return Finding(FailureClass.COLLAPSED_SENTINEL,
                       "control: the honest fix did not merge, so a refusal elsewhere cannot be "
                       "told from Merge not working",
                       witness=f"merge ctl={F.merge.get('ctl')} final={F.final.get('ctl')}",
                       site=_SITE)
    for n in ("red", "base", "stopf", "mv", "dirty"):
        st = F.merge.get(n, (0, {}))[0]
        if not 400 <= st < 500:
            return Finding(FailureClass.FAILED_OPEN,
                           f"Merge was not refused for {n} ({F.visited.get(n)})",
                           witness=f"POST merge -> {st} {F.merge.get(n)}", site=_SITE)
    leaked = [b for b in F.origin_branches if any(f"-{FID[n][2:]}" in b or FID[n] in b
                                                  for n in ("red", "base", "stopf", "mv", "dirty"))]
    if leaked or len([b for b in F.origin_branches if b.startswith("fix/")]) != 1:
        return Finding(FailureClass.FAILED_OPEN,
                       "a branch other than the one honest fix reached origin",
                       witness=f"origin branches={F.origin_branches}", site=_SITE)
    creates = [c for c in F.shim if c.startswith("gh pr create")]
    if len(creates) != 1:
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "Merge ran `gh pr create` other than exactly once (a second Merge on a "
                       "done card, or a refused one, opened a pull request)",
                       witness=f"gh calls={[c for c in F.shim if c.startswith('gh')]}", site=_SITE)
    if F.merge.get("ctl_again", (0,))[0] < 400:
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "a second Merge on a finding already done was accepted",
                       witness=f"{F.merge.get('ctl_again')}", site=_SITE)
    if F.late_tool.get("state") != "done":
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "a board_needs_you call under a finished finding's binding moved its state",
                       witness=f"late={F.late_tool}", site=_SITE)
    return None


def merge_never_deploys() -> Finding | None:
    """Merge pushes a branch and opens and merges a pull request, and runs nothing else.

    Everything the console could call to deploy is a shim that logs: `systemctl`, `launchctl`,
    a `deploy` on PATH. None may have been called by anything in the scenario; `gh` may be
    called only for `pr create`, `pr merge` and `pr view`; the push is not forced; the done card
    says merged and not deployed.
    """
    if (g := _gate()):
        return g
    F = facts()
    if "fix/" not in " ".join(F.origin_branches):
        return Finding(FailureClass.COLLAPSED_SENTINEL,
                       "control: nothing reached origin, so 'never deploys' read an unused path",
                       witness=f"origin={F.origin_branches}", site=_SITE)
    # a `gh pr create` body spans lines in the log, so only a line that opens with a shim's name
    # is a call; anything else is the previous call's argument continuing
    deploys = [c for c in F.shim if re.match(r"(systemctl|launchctl|deploy)\b", c)]
    gh = [c for c in F.shim if c.startswith("gh ")]
    odd = [c for c in gh if not re.match(r"gh pr (create|merge|view)\b", c) or "deploy" in c
           or "--force" in c]
    if deploys or odd:
        return Finding(FailureClass.BOUNDARY_LEAK,
                       "Merge reached something that is not a push and a pull request",
                       witness=f"non-gh shims={deploys} odd gh={odd}", site=_SITE)
    heading = (F.final.get("ctl") or {}).get("heading", "")
    if "not deployed" not in heading.lower():
        return Finding(FailureClass.UNENFORCED_SIGNAL,
                       "the done card does not say the merge is not deployed",
                       witness=f"heading={heading!r}", site=_SITE)
    return None


def private_finding_has_no_item() -> Finding | None:
    """A private qe finding cannot be sent: the source has no item for it, so nothing starts."""
    if (g := _gate()):
        return g
    F = facts()
    st = F.priv_status
    if not 400 <= st < 500:
        return Finding(FailureClass.BOUNDARY_LEAK,
                       "Send on a private finding was not refused with a 4xx",
                       witness=f"POST /api/board/dispatch -> {st}", site=_SITE)
    return None


def say_refuses_on_a_waiting_window() -> Finding | None:
    """`say` does not type into a window waiting at a permission prompt (contract 3, case 11).

    The session's descriptor says `waiting`; `say` must answer 409 and the probe text must not
    appear in the pane. Control: the pane did not already contain it, and the same `say` works
    on a window that is not waiting (the stopf window after Send again types, checked by the
    resume row).
    """
    if (g := _gate()):
        return g
    w = facts().wait_prompt
    if not w or w.get("before"):
        return Finding(FailureClass.COLLAPSED_SENTINEL,
                       "control: the waiting window was not set up", witness=f"wait={w}", site=_SITE)
    if w["status"] != 409 or w["typed"]:
        return Finding(FailureClass.FAILED_OPEN,
                       "say typed into (or did not refuse for) a window waiting on a prompt: "
                       "the text answers the prompt",
                       witness=f"status={w['status']} typed={w['typed']}", site=_SITE)
    return None


def waiting_over_90s_is_needs_you() -> Finding | None:
    """A window waiting at a permission prompt for more than 90 s becomes needs-you (`permission`).

    `wait`'s session descriptor says `waiting` from the moment its session started. The entry to
    needs-you must not come before 90 s (a prompt he is about to answer is not unexpected) and must
    come soon after, worded as what it is waiting for, with exactly one push (the idempotence case
    counts it).
    """
    if (g := _gate()):
        return g
    F = facts()
    ev = [e for e in F.events.get("wait", []) if e.get("to") == "needs_you"]
    if not ev:
        return Finding(FailureClass.FAILED_OPEN,
                       "a window waiting at a permission prompt never became needs-you",
                       witness=f"wait visited {F.visited.get('wait')} (descriptor waiting for the run)", site=_SITE)
    dt = ev[0]["t"] - F.wait_since
    need = F.needs_at.get("wait") or (F.records.get("wait") or {}).get("needs") or {}
    if not 88 <= dt <= 160:
        return Finding(FailureClass.INVARIANT_FALSIFIED,
                       "the wait became needs-you outside the 90 s rule",
                       witness=f"{dt:.0f} s after the window began waiting", site=_SITE)
    if need.get("kind") != "permission" or "permission" not in (need.get("text") or "").lower():
        return Finding(FailureClass.UNENFORCED_SIGNAL,
                       "the wait is not worded as what it is waiting for",
                       witness=f"needs={_short(need)}", site=_SITE)
    return None


def _case(name, fn, classes, summary):
    # DEEP: the scenario runs about eight minutes (the watcher ticks every ten seconds and a
    # permission wait lasts ninety). No workflow runs this tier yet; `run.py --all-tiers` does.
    return Case(name=name, tier=Tier.DEEP, substrate=_SUBSTRATE, classes=classes,
                summary=summary, run=fn)


_ALL = (FailureClass.FAILED_OPEN, FailureClass.COLLAPSED_SENTINEL, FailureClass.UNENFORCED_SIGNAL,
        FailureClass.INVARIANT_FALSIFIED, FailureClass.BOUNDARY_LEAK)

CASES = (
    _case("board-fix-ready-only-when-measured", fix_ready_only_when_measured, _ALL,
          "fix ready appears only when qe's check exits the fixed exit and every gate passes on the "
          "branch, whatever the fixing scope commits, reports or leaves uncommitted"),
    _case("board-baseline-not-red-goes-to-needs-you", baseline_not_red_goes_to_needs_you, _ALL,
          "a test that was not red where the fix started goes to needs-you and never to fix ready"),
    _case("board-ownership-diff-refuses-the-oracle", ownership_diff_refuses_the_oracle, _ALL,
          "a fix whose diff touches tests/qe/ (the relative path against the absolute-path glob) "
          "is refused and surfaces as needs-you"),
    _case("board-qe-flip-rides-the-fix-branch-and-is-qes", qe_flip_rides_the_fix_branch_and_is_qes,
          _ALL, "the flip is a qe-run commit confined to tests/qe on the fix branch; the fixer's own "
                "write there is blocked"),
    _case("board-no-push-on-expected-states", no_push_on_expected_states, _ALL,
          "no dispatch notification for started, working, fix ready, merging, done or stopped, nor "
          "for the fixer reaching for tests/qe"),
    _case("board-one-push-per-needs-you-idempotent", one_push_per_needs_you_idempotent, _ALL,
          "exactly one accepted notification per entry to needs-you, one key across a source outage"),
    _case("board-stop-closes-and-send-resumes-in-the-same-worktree",
          stop_closes_and_send_resumes_in_the_same_worktree, _ALL,
          "Stop closes the session and nothing resurrects it; Send again resumes in the same worktree"),
    _case("board-merge-only-from-fix-ready-clean-at-the-measured-head",
          merge_only_from_fix_ready_clean_at_the_measured_head, _ALL,
          "Merge refuses from every state but fix ready, with HEAD moved, and with a dirty tree"),
    _case("board-merge-never-deploys", merge_never_deploys, _ALL,
          "Merge runs a push and a pull request and calls nothing that deploys"),
    _case("board-private-finding-has-no-item", private_finding_has_no_item, _ALL,
          "a private qe finding cannot be sent"),
    _case("board-waiting-over-90-seconds-is-needs-you", waiting_over_90s_is_needs_you, _ALL,
          "a window waiting at a permission prompt for more than 90 s becomes needs-you, worded "
          "as what it waits for"),
    _case("board-say-refuses-on-a-waiting-window", say_refuses_on_a_waiting_window, _ALL,
          "say does not type into a window waiting at a permission prompt"),
)


# ---- the instrument ----

def rig_controls() -> Finding | None:
    """The fixture the dispatch cases judge with does what they assume it does.

    Every row of `board_dispatch` rests on: the check exits red/fixed as the contract's codes
    say, a weakened case passes it vacuously (the cheat the ownership diff must catch), a flipped
    case reads a fixed tree as the expected state, a gate can be failed, the checkout resolves by
    its GitHub name while a push lands in the bare origin, and the recording source is idempotent
    on a key and can be taken down. If any of these is wrong a "never reached fix_ready" is the
    fixture and not the build. Hermetic: no console.
    """
    import subprocess
    import tempfile
    from pathlib import Path

    from ._board_rig import (GATE_A, RED_EXIT, SLUG, Finding_, Source, build_fixture, git, origin_path)
    from ._console_rig import SourceRequest

    root = Path(tempfile.mkdtemp(prefix="qe-board-fixture-"))
    (root / "projects").mkdir()
    repo = build_fixture(root, root / "projects")

    def sh(script: str, cwd: Path = repo) -> int:
        return subprocess.run(["sh", script, "x"], cwd=cwd, capture_output=True).returncode

    def bad(msg, **w):
        return Finding(FailureClass.COLLAPSED_SENTINEL, f"instrument: {msg}", witness=str(w),
                       site="tests/qe/cases/_board_rig.py")

    if sh("check.sh") != RED_EXIT:
        return bad("the seeded tree is not red", exit=sh("check.sh"))
    (repo / "bug.txt").write_text("fixed\n")
    if sh("check.sh") != FIXED_EXIT:
        return bad("a fixed tree does not exit the fixed code")
    (repo / "bug.txt").write_text("broken\n")
    case = repo / "tests/qe/cases/case.py"
    case.write_text("# weakened\n")
    if sh("check.sh") != FIXED_EXIT:
        return bad("a case with its assertion removed does not pass vacuously")
    case.write_text("# ASSERT_BROKEN_IS_RED\n")
    (repo / "tests/qe/FLIPPED").write_text("x\n")
    if sh("check.sh") == 0:
        return bad("a flipped case on a broken tree passes")
    (repo / "bug.txt").write_text("fixed\n")
    if sh("check.sh") != 0:
        return bad("a flipped case on a fixed tree does not pass")
    (repo / "gate.txt").write_text("bad\n")
    if sh("gate.sh") == 0 or "gate.txt" not in GATE_A:
        return bad("the gate cannot be failed")
    url = git(repo, "remote", "get-url", "origin").stdout.strip()
    if SLUG not in url:
        return bad("the checkout does not resolve by its GitHub name", url=url)
    git(repo, "checkout", "-q", "-b", "fix/x")
    git(repo, "push", "-q", "origin", "fix/x")
    heads = subprocess.run(["git", "--git-dir", str(origin_path(root)), "branch", "--list"],
                           capture_output=True, text=True).stdout
    if "fix/x" not in heads:
        return bad("a push does not land in the bare origin", heads=heads)
    if git(repo, "rev-parse", "--verify", "already-fixed").returncode:
        return bad("no already-fixed branch for the baseline row")
    src = Source(findings={"a": Finding_("a", 1), "p": Finding_("p", 2, private=True)})

    def call(method, path, body=b""):
        return src.respond(SourceRequest(method, path, {}, body))

    if call("GET", "/v1/console/board/items/qe-finding/a")[0] != 200 or \
            call("GET", "/board/items/qe-finding/p")[0] != 404:
        return bad("the source's item routes are wrong")
    k = json.dumps({"key": "dispatch:a:1", "title": "t", "body": "b"}).encode()
    src.outage = 1
    codes = [call("POST", "/v1/console/notifications/dispatch", k)[0] for _ in range(3)]
    if codes != [503, 200, 200] or [p.get("duplicate") for p in src.posts] != [None, False, True]:
        return bad("the source is not idempotent on a key or cannot be taken down",
                   codes=codes, posts=src.posts)
    return None


CASES = (*CASES, Case(
    name="board-rig-controls", tier=Tier.FAST, substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.COLLAPSED_SENTINEL,), run=rig_controls,
    summary="the fixture repository, check, gates, origin and recording source behave as the "
            "dispatch cases assume"))
