"""A job branch in conflict, sent to Claude: what the console and the framework must do together.

Contract: consultation `691169499d204deb` and board_dispatch's table for kind `job-branch`. One
timeline (`_landing_scenario.facts`) drives a real console against a real `sensorium serve` over a
scratch instance; each case below reads one slice of it. What the cases hold the pair to:

- *Send only a conflict.* A branch waiting on the operator's edits in progress, or on no job having
  merged it, is refused through both console routes that start a session, and nothing is spawned,
  recorded or prepared. The conflict itself is sent by the same routes (the control).
- *Waiting is silent.* A resolution that cannot merge because the operator has edits in progress in
  a file it brings stays `merging`, muted, naming the file, offering Try merging now, and sends no push.
- *One push per unsent conflict episode.* The first escalation pass pushes once; a job commit on the
  branch and a second pass do not push again; the branch merging and conflicting anew does.
- *Undo puts main back.* After the operator commits the edit and taps Try merging now through the
  console's jobs proxy, the card is done with the merge's sha, and Undo through the console leaves
  main's tree equal to the tree it had before the merge.

Wall clock: about five minutes, spent mostly on two escalation passes of the console's watcher (60 s
apart). DEEP for that reason, and because the box needs tmux and a sensorium checkout.
"""

from __future__ import annotations

import re

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._board_rig import absent
from ._landing_scenario import facts

_SITE = "packages/thalamus-console/src/thalamus_console/board_dispatch.py (kind job-branch) + sensorium landing.py"
_NEEDS = (Substrate.NEEDS_TMUX, Substrate.NEEDS_SENSORIUM)
_INV = FailureClass.INVARIANT_FALSIFIED


def _short(v, n: int = 500) -> str:
    return re.sub(r"\s+", " ", str(v))[:n]


def _gate() -> Finding | None:
    F = facts()
    if F.absent:
        return absent(_SITE, F.absent)
    if F.failed:
        return Finding(FailureClass.COLLAPSED_SENTINEL, f"instrument: the timeline did not get through: {F.failed}",
                       witness=_short(F.notes), site="tests/qe/cases/_landing_scenario.py")
    return None


def _fail(cls, summary: str, witness: str) -> Finding:
    return Finding(cls, summary, witness=_short(witness, 900), site=_SITE)


def send_only_a_conflict() -> Finding | None:
    if (g := _gate()):
        return g
    F = facts()
    if F.send[0] != 200 or F.send[1].get("state") != "working":
        return _fail(_INV, "the control conflict was not sent", f"{F.send}")
    for label, routes in F.refused.items():
        for route, (status, body) in routes.items():
            if status == 200 or status >= 500:
                return _fail(FailureClass.FAILED_OPEN, f"Send through {route} of a branch {label} answered {status}", _short(body))
            if label != "an id naming no branch" and status != 409:
                return _fail(_INV, f"Send through {route} of a branch {label} answered {status}, not 409", _short(body))
    if F.windows_after_refused != F.windows_before:
        return _fail(FailureClass.FAILED_OPEN, "a refused Send opened a window", f"{F.windows_before} -> {F.windows_after_refused}")
    if F.records_after_refused:
        return _fail(FailureClass.FAILED_OPEN, "a refused Send left a dispatch record", str(F.records_after_refused))
    if "resolve/" in F.resolvers_after_refused or "/sensorium/landing/" in F.resolvers_after_refused:
        return _fail(FailureClass.FAILED_OPEN, "a refused Send made a resolver worktree or branch", F.resolvers_after_refused)
    return None


def waiting_is_silent() -> Finding | None:
    if (g := _gate()):
        return g
    F = facts()
    if F.needs_card:
        return _fail(_INV, "a resolution waiting on the operator's edits did not stay merging",
                     f"states {F.states_seen}; card {F.needs_card.get('state')} {F.needs_card.get('heading')!r} "
                     f"needs={F.needs_card.get('needs')}")
    muted = [c for c in F.cards_merging if c.get("tone") == "muted"]
    if not muted:
        return _fail(_INV, "the merging card never read muted while the operator's edits were in progress",
                     f"headings {sorted({c.get('heading') for c in F.cards_merging})}")
    first = muted[0]
    if "c.txt" not in str(first.get("heading")):
        return _fail(_INV, "the muted card does not name the file the merge waits for", _short(first.get("heading")))
    if "merge_now" not in {a.get("id") for a in first.get("actions") or []}:
        return _fail(_INV, "the muted card offers no Try merging now", _short(first.get("actions")))
    if "needs_you" in F.states_seen:
        return _fail(_INV, "the card passed through needs_you while only waiting", str(F.states_seen))
    if F.pushes_while_merging:
        return _fail(_INV, "a branch waiting on the operator's edits sent a push",
                     "; ".join(f"{p['title']} / {p['body']}" for p in F.pushes_while_merging))
    return None


def one_push_per_episode() -> Finding | None:
    if (g := _gate()):
        return g
    F = facts()
    cannot = lambda rows: [r for r in rows if r["title"].endswith("cannot merge")]  # noqa: E731
    if len(cannot(F.pushes_first)) != 1:
        return _fail(_INV, "the first escalation pass did not push exactly once for the unsent conflict",
                     f"{len(cannot(F.pushes_first))} after {F.first_push_s:.0f} s: {_short(F.pushes_first)}")
    if len(F.pushes_after_commit) != 1:
        return _fail(_INV, "a job commit on the conflicted branch and a second escalation pass pushed again",
                     f"episode {F.episodes[0]} -> {F.episodes[1]}; rows: "
                     f"{[(p['title'], p['body']) for p in F.pushes_after_commit]}")
    if len(F.episodes) < 3 or F.episodes[2] in F.episodes[:2]:
        return _fail(_INV, "a conflict after a merge has the previous episode's key", str(F.episodes))
    rows = cannot(F.pushes_new_episode)
    if len(rows) != 2 or len(F.pushes_new_episode) != 2:
        return _fail(_INV, "a new conflict after a merge did not push exactly once more",
                     f"{len(F.pushes_new_episode)} rows in all, {len(rows)} for conflicts: "
                     f"{[(p['title'], p['body']) for p in F.pushes_new_episode]}")
    return None


def merge_then_undo_restores_main() -> Finding | None:
    if (g := _gate()):
        return g
    F = facts()
    code, body = F.tap
    if code != 200 or not body.get("ok"):
        return _fail(_INV, "Try merging now, through the console, did not merge the resolved branch once the edits were committed",
                     f"{code} {_short(body)}")
    d = F.done_card
    if d.get("state") != "done" or not str(d.get("heading", "")).startswith("Merged"):
        return _fail(_INV, "the card is not done and merged after the tap", f"{d.get('state')} {d.get('heading')!r} {_short(d.get('needs'))}")
    if "undo" not in {a.get("id") for a in d.get("actions") or []} or not (d.get("merged") or {}).get("sha"):
        return _fail(_INV, "the done card carries no merge sha or no Undo", _short(d))
    code, body = F.undo
    if code != 200 or not body.get("ok"):
        return _fail(_INV, "Undo through the console was refused", f"{code} {_short(body)}")
    if F.main_tree_after_undo != F.main_tree_before_merge:
        return _fail(_INV, "main's tree after Undo is not its tree before the merge",
                     f"before {F.main_tree_before_merge[:10]} after {F.main_tree_after_undo[:10]}")
    if not str(F.card_after_undo.get("heading", "")).startswith("Merge undone"):
        return _fail(_INV, "the card does not read undone after Undo", _short(F.card_after_undo.get("heading")))
    return None


def undo_label_counts_the_merge() -> Finding | None:
    if (g := _gate()):
        return g
    F = facts()
    if F.done_card.get("state") != "done" or F.merge_brought < 0:
        return Finding(FailureClass.COLLAPSED_SENTINEL, "instrument: the card never reached done with a merge to count",
                       witness=_short(F.done_card.get("state")), site="tests/qe/cases/_landing_scenario.py")
    said = (F.done_card.get("merged") or {}).get("commits")
    labels = [a.get("label", "") for a in F.done_card.get("actions") or []]
    undo = (F.undo[1] or {}).get("commits")
    if said != F.merge_brought or not any(f"({F.merge_brought} commit" in lb for lb in labels):
        return _fail(_INV, "the done card does not say how many commits Undo takes back",
                     f"git counts {F.merge_brought} non-merge commits brought in by {F.merged_record.get('sha')}; "
                     f"the card says merged.commits={said}, label {labels}, evidence {F.done_card.get('evidence')}; "
                     f"Undo itself reported {undo}. The merge here waited on the operator's edits (accept answered `waiting`).")
    return None


def card_has_no_qe_words() -> Finding | None:
    if (g := _gate()):
        return g
    F = facts()
    seen = [c for c in (*F.cards_merging, F.done_card) if c]
    if not seen:
        return Finding(FailureClass.COLLAPSED_SENTINEL, "instrument: no job-branch card was read", site="tests/qe/cases/_landing_scenario.py")
    for c in seen:
        words = [ln for ln in c.get("evidence") or [] if re.search(r"\bqe\b|gates?\b|files changed", ln)]
        if words:
            return _fail(_INV, "a job-branch card carries evidence written for a qe finding's fix",
                         f"state {c.get('state')} heading {c.get('heading')!r}: {words}")
    return None


def _case(name: str, run, summary: str, classes=(_INV,)) -> Case:
    return Case(name=name, tier=Tier.DEEP, substrate=_NEEDS, classes=tuple(classes) + (FailureClass.COLLAPSED_SENTINEL,
                FailureClass.UNENFORCED_SIGNAL), run=run, summary=summary)


CASES = (
    _case("landing-console-sends-only-a-conflict", send_only_a_conflict,
          "a branch waiting on edits in progress or on no merge is refused by both console routes with nothing spawned, "
          "recorded or prepared; a conflict is sent", classes=(_INV, FailureClass.FAILED_OPEN)),
    _case("landing-console-waiting-is-muted-and-silent", waiting_is_silent,
          "a resolution waiting on the operator's edits stays merging, muted, names the file, offers Try merging now, pushes nothing"),
    _case("landing-console-one-push-per-conflict-episode", one_push_per_episode,
          "one push for an unsent conflict across a job commit and a second pass, and a new one after a merge and a new conflict"),
    _case("landing-console-undo-label-counts-the-merge", undo_label_counts_the_merge,
          "the done card quotes the number of commits the merge brought in, also when the merge waited on the operator's edits"),
    _case("landing-console-card-has-no-qe-words", card_has_no_qe_words,
          "a job-branch card's evidence says nothing about qe's test or gates"),
    _case("landing-console-merge-then-undo-restores-main", merge_then_undo_restores_main,
          "committing the edit and tapping Try merging now finishes the card; Undo leaves main's tree as it was before the merge"),
)
