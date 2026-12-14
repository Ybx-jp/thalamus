"""Adding a known-red entry is the mute primitive, and it may not happen silently.

`expectations.json` is the one file in this repo that converts red to green. A failing
case with no entry is `NEW_FAILURE` → exit 1 (`expectations.py:113`); add an entry that
matches its witness and the same failure is `KNOWN_RED` → exit 0 (`:132`). Deleting an
entry cannot hide anything — exit 2 exists to demand it — and narrowing a pin can only
make the suite louder. **Addition is the only edit that buys silence**, and widening a
pin is a smaller helping of the same purchase (docs/13, *What is allowed to go quiet*).

A PreToolUse hook cannot hold this. A hook binds a tool call, so `Bash`, Cursor, a human
editor and CI all route around it, and in CI there is no scope for it to consult. The
property has to be a content invariant over the file **and its diff against a base**,
because the file alone cannot tell an addition from a repair.

## What this asserts, and what it deliberately does not

It asserts that the entry set has not **grown**, and that no surviving pin has been
**widened**, relative to the base revision. It does not assert that any addition was
authorized, and there is no field, flag, or environment variable by which an addition can
declare itself approved.

That absence is the design, not an omission. This repo holds no authorization artifact a
hermetic check could verify:

- the close ledger (`harness/closes.py`) is the nearest thing, and its own docstring
  disclaims it — *"It cannot authenticate the operator, and it does not pretend to… a
  session proposing a close runs Bash at the operator's uid"* — and it lives under
  `$HOME/.thalamus/closes/`, so in CI it is empty for the same reason `ceremony ack`'s
  store is (`expectations.py`'s own header);
- Linear is explicitly an untrusted bus in docs/13, *"anyone who can write a Linear issue
  can supply that designation"*, so an issue link is not evidence;
- an agent editing this file runs at the operator's uid with `git` and `gh` in PATH, so
  any token it could be asked to produce it could also mint.

An `approved: true` key, or an `--i-checked` env var, would therefore be a rubber stamp
with a schema. What is left that an adding agent genuinely cannot mint is the **base**:
the prior server-side state of the target ref, which GitHub writes into the event
payload after the push has already happened -- the pushed ref's own prior tip for a
`push`, the merge target's tip for a `pull_request` (see `_from_event_payload`'s
docstring for how the two are told apart, and "Measured against a real run" below for
why the fields differ per event). So the guarantee this case actually delivers is
narrow and worth stating exactly:

> An addition costs the adding agent a red CI run on the commit that introduces it,
> naming the entry, and it cannot buy that run's silence with any edit to this file.

Monotonic confinement in Progent's sense (arXiv 2504.11703) — the quiet set may shrink
freely and may not grow without the growth being visible — applied to an oracle rather
than a privilege policy, as docs/13 §Prior work records. It is a *detection* boundary,
not a *prevention* one; the prevention boundary needs branch protection with required
review on the default branch, which lives in repo settings and not in this tree.

## Where this runs

This case executes in the `mute-review` CI status check (`qe-fast.yml`), alongside
`case-erosion-is-never-silent`, deliberately excluded from the `fast` tier's `adversarial` job and deliberately absent
from the repo ruleset's required-checks list. `adversarial` gates every other FAST case
and blocks a merge on its own red; this one cannot, on the same reasoning as the
authorization field above — a required check that this case could fail forever would be
a gate a reproduction PR can never pass, since the case is *designed* to go red the
moment a legitimate addition lands. What a required check cannot do, an unrequired one
still does: it names the entry, on the introducing commit, for a reader who is not the
agent that wrote it.

## Measured against a real run

The claim that `pull_request` `opened` carries no top-level `before`/`after` while
`synchronize` does, and that `pull_request.base.sha` names the merge target on both, is
a claim about GitHub's webhook payloads -- code this repo does not control -- so it
rests on more than the schema:

- octokit/webhooks' payload schemas (mirrored from GitHub's own reference), in
  `payload-schemas/api.github.com/pull_request/`: `opened.schema.json` has no
  `before`/`after` property at all; `synchronize.schema.json` adds both as required
  top-level strings naming the PR branch's own previous and new head. `common/
  pull-request.schema.json` declares `base` as an object with a required `sha` string
  on every action.
- A real run: PR #309 (`qe/issue-299-pr-base` -> `master`, the fix for this issue)
  fired a `pull_request` `opened` event on its first push and a `synchronize` event on
  a later push, both handled without raising -- expected, since this PR plants no
  expectations.json entry, so neither run has anything to detect.
- The positive control this issue asked for: scratch PR #310
  (`scratch/qe-299-base-control`, base `qe/issue-299-pr-base`) added one known-red-style
  entry on its first commit and made a trivial second commit. `mute-review` named the
  added entry on **both** the `opened` run (36122392392, job 108030674104, `base=
  42ea350e8550 via GITHUB_EVENT_PATH:pull_request.base.sha`) and the `synchronize` run
  that followed the second push (36122562958, job 108031224443, same base and `how`).
  Under the pre-fix code, the synchronize run would have read its own top-level
  `before` (the first commit, already carrying the added entry) as "base" and reported
  clean -- the same failure mode #299 reported on PR #284. The fix instead re-reads
  `pull_request.base.sha` on both runs, so it stayed red both times. The scratch PR and
  branch were closed and deleted once the runs completed.

`git merge-base HEAD <base ref>`, recomputing the base from checked-out history instead
of trusting `pull_request.base.sha`, was considered and not taken. `actions/checkout`'s
default ref for a `pull_request` event is the ephemeral `refs/pull/<n>/merge` commit,
not the PR head, so `HEAD` in this workflow already carries an old snapshot of the base
branch as one of its two parents; merge-base against that `HEAD` converges on that same
snapshot rather than anything fresher, so the swap would not change what this case reads
even in the scenario that motivates it -- the base branch advancing after the PR's last
push. `pull_request.base.sha` is also the field GitHub's own schema names for exactly
this purpose, and the existing merge-base fallback in `_base()` already covers the case
where the payload does not resolve to a commit this checkout has.

## Why the collapse paths raise instead of returning a Finding

`reconcile()` checks MALFORMED first and lets no expectation absorb it, so a raise is the
only verdict in this suite that cannot itself be muted. Three conditions take that exit:

1. **An entry in `expectations.json` names this case.** Such an entry would let an
   addition acknowledge itself — the detector's own mute — so its presence means the
   check is disabled, not that the repo is clean. Adding it converts exit 1 into exit 3,
   which is louder, and that is what closes the self-mute loop.
2. **No base revision can be determined.** A run that cannot see a base cannot tell an
   addition from anything else, and a check that passes when it cannot look is worse than
   one that reports broken.
3. **Either side of the comparison is malformed.** `json.loads` resolves a duplicate key
   by taking the last one, which is exactly how `174b44c` shipped a file that read as
   eleven entries and parsed as ten, and `load()` keys entries by case name, so a
   duplicate case silently collapses two entries into one. Either makes the set
   difference below unsound, so both are refused rather than compared. That check is the
   `174b44c` regression, kept permanently.

## Declared case retirements are additions too

`tests/qe/retirements.json` lets `case-erosion-is-never-silent` pass a case module that
was removed on purpose (`retirements.py`). That is the same act as a known-red entry --
a red becomes a non-red -- so this case reports a retirement present at head and absent
at the base revision, and CI's `mute-review` job, which runs this case alone, is where it
shows. Removing a retirement is free, like removing an expectation. The entry's reason
and pointer are printed so the reader does not have to open the file.

## The positive control

The case asserts an absence, so it carries the control the README demands: a synthetic
base/head pair is run through the same differ, in-process, and must report the planted
addition and the planted widening. A differ that has gone blind reports a clean repo,
which is indistinguishable from a clean repo — the control is what separates them, and
its failure is MALFORMED because a broken differ is not evidence about the file.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from .. import retirements as retirements_mod
from ..model import Case, FailureClass, Finding, Substrate, Tier

_CASE_NAME = "expectation-additions-are-never-silent"

_REPO = Path(__file__).resolve().parents[3]
_REL = "tests/qe/expectations.json"
_LIVE = _REPO / _REL

_ZERO = "0" * 40


class Undecidable(Exception):
    """The check could not be performed, so its silence would mean nothing.

    Raised rather than returned: `run.py` renders an exception as MALFORMED, and
    MALFORMED is the one verdict `reconcile()` refuses to let an expectation absorb.
    """


# --------------------------------------------------------------------------- parsing


def _no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    seen: set[str] = set()
    for key, _value in pairs:
        if key in seen:
            raise ValueError(f"duplicate key {key!r} in one object")
        seen.add(key)
    return dict(pairs)


def _parse(text: str, origin: str) -> dict[str, dict]:
    """Case name -> entry, refusing anything the set difference could not trust."""
    try:
        data = json.loads(text, object_pairs_hook=_no_duplicate_keys)
    except (ValueError, TypeError) as exc:
        raise Undecidable(f"{origin} does not parse as a trustworthy expectations file: {exc}")
    rows = data.get("expectations", [])
    if not isinstance(rows, list):
        raise Undecidable(f"{origin} has no `expectations` list")
    out: dict[str, dict] = {}
    for row in rows:
        name = row.get("case")
        if not isinstance(name, str) or not name:
            raise Undecidable(f"{origin} holds an entry with no case name")
        if name in out:
            raise Undecidable(
                f"{origin} declares {name!r} twice; `load()` keys entries by case name, so "
                f"the two collapse into one and the entry set is not what the file reads as"
            )
        out[name] = row
    if len(out) != len(rows):  # unreachable given the loop, asserted anyway
        raise Undecidable(f"{origin} declares {len(rows)} entries and parses as {len(out)}")
    return out


# ------------------------------------------------------------------------ base rev


def _git(*args: str) -> tuple[int, str]:
    try:
        out = subprocess.run(
            ["git", "-C", str(_REPO), *args],
            capture_output=True, text=True, timeout=30, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise Undecidable(f"git is not usable here, so no base revision exists: {exc}")
    return out.returncode, out.stdout.strip()


def _is_commit(rev: str) -> bool:
    if not rev or set(rev) == {"0"} or rev == _ZERO:
        return False
    rc, _ = _git("cat-file", "-e", f"{rev}^{{commit}}")
    return rc == 0


def _from_event_payload() -> tuple[str, str] | None:
    """The base GitHub computed server-side, which is the part an agent cannot mint.

    Two event shapes, told apart by the payload's own `pull_request` key rather than by
    trying both candidates in a fixed order regardless of shape (#299):

    - A `pull_request` event (`opened`, `synchronize`, `reopened`, ...) carries
      `pull_request.base.sha` -- the merge target, requeried by GitHub at the time of
      that action. Measured against octokit/webhooks' payload schemas and a real run
      (this module's docstring, "Measured against a real run"): `opened` has no
      top-level `before`/`after` at all, so nothing else is available on that action
      anyway; `synchronize` *does* add a top-level `before`/`after` pair, but those name
      the PR branch's own previous and new head commit, not the base -- reading them as
      "base" on this event was the #299 bug. `base.sha` is a required string field of
      `pull_request.base` on every action, so checking for the `pull_request` key first,
      and reading only `base.sha` once it is present, never falls through to a
      top-level `before` that means something else on this shape.
    - Any other event (no `pull_request` key; this repo's workflow triggers only `push`
      and `pull_request`) carries top-level `before`: the pushed ref's own prior tip,
      immediately before this push landed it.
    """
    path = os.environ.get("GITHUB_EVENT_PATH", "")
    if not path or not Path(path).is_file():
        return None
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    pull_request = payload.get("pull_request")
    if isinstance(pull_request, dict):
        base = pull_request.get("base")
        rev = base.get("sha") if isinstance(base, dict) else None
        how = "GITHUB_EVENT_PATH:pull_request.base.sha"
    else:
        rev = payload.get("before")
        how = "GITHUB_EVENT_PATH:before (prior tip of the pushed ref)"
    if isinstance(rev, str) and _is_commit(rev):
        return rev, how
    return None


def _base() -> tuple[str, str]:
    """(rev, how it was found). Raises rather than guessing."""
    found = _from_event_payload()
    if found:
        return found

    for ref in ("origin/master", "origin/HEAD"):
        rc, resolved = _git("rev-parse", "--verify", "--quiet", ref)
        if rc != 0 or not resolved:
            continue
        rc, merge_base = _git("merge-base", "HEAD", ref)
        if rc == 0 and _is_commit(merge_base):
            return merge_base, f"git merge-base HEAD {ref}"
        if _is_commit(resolved):
            return resolved, f"git rev-parse {ref}"

    raise Undecidable(
        "no base revision: the forge event payload names none and neither origin/master "
        "nor origin/HEAD resolves, so an addition cannot be told from a repair. Fetch the "
        "default branch (CI checks out with fetch-depth: 0 for this reason) and rerun — a "
        "run that cannot see a base must not report this property as holding"
    )


def _content_at_path(rev: str, rel: str) -> str | None:
    rc, out = _git("show", f"{rev}:{rel}")
    if rc != 0:
        return None
    return out


def _content_at(rev: str) -> str | None:
    return _content_at_path(rev, _REL)


# ---------------------------------------------------------------------- the differ


def _grown(base: dict[str, dict], head: dict[str, dict]) -> tuple[list[str], list[str]]:
    """(added, widened). The whole oracle, isolated so the control can drive it.

    `witness_contains` is a substring test, so containment orders two pins exactly: a new
    pin contained in the old one matches everything the old one matched and more, which is
    a strict widening; an empty pin matches every witness, which is the widest of all. A
    re-pin onto text that neither contains nor is contained by the old is **not** flagged.
    That is a real boundary and it is chosen: re-pinning a drifted entry is how a drift is
    triaged at all, there is no channel here that could ever clear it, and a permanent red
    nobody can act on is the trust erosion this suite exists to stop.
    """
    added = sorted(set(head) - set(base))

    widened: list[str] = []
    for name in sorted(set(head) & set(base)):
        old = base[name].get("witness_contains", "") or ""
        new = head[name].get("witness_contains", "") or ""
        if new == old:
            continue
        if not new:
            widened.append(f"{name}: pin emptied (was {old!r}); an empty pin matches every witness")
        elif new in old:
            widened.append(
                f"{name}: pin {new!r} is a substring of {old!r}, so it matches everything "
                f"the old pin matched and more"
            )
    return added, widened


def _retirements_added(
    base: dict[str, retirements_mod.Retirement], head: dict[str, retirements_mod.Retirement],
) -> list[str]:
    return [
        f"RETIRED {m} (removed_by={head[m].removed_by}, reason={head[m].reason!r})"
        for m in sorted(set(head) - set(base))
    ]


_CONTROL_BASE = json.dumps({"expectations": [
    {"case": "planted-survivor", "witness_contains": "alpha beta gamma"},
    {"case": "planted-narrowed", "witness_contains": "beta"},
    {"case": "planted-deleted", "witness_contains": "delta"},
]})
_CONTROL_HEAD = json.dumps({"expectations": [
    {"case": "planted-survivor", "witness_contains": "beta"},
    {"case": "planted-narrowed", "witness_contains": "alpha beta gamma"},
    {"case": "planted-added", "witness_contains": "epsilon"},
]})


def _control() -> None:
    """The differ must report a planted addition and a planted widening, and only those."""
    added, widened = _grown(_parse(_CONTROL_BASE, "control-base"), _parse(_CONTROL_HEAD, "control-head"))
    problems = []
    if added != ["planted-added"]:
        problems.append(f"added={added}, expected ['planted-added']")
    if len(widened) != 1 or not widened[0].startswith("planted-survivor:"):
        problems.append(f"widened={widened}, expected exactly the planted-survivor widening")
    old = retirements_mod.parse(
        '{"retirements": [{"module": "qe.cases.kept", "reason": "r", "removed_by": "#1"}]}',
        "control-retirements-base")
    new = retirements_mod.parse(
        '{"retirements": [{"module": "qe.cases.kept", "reason": "r", "removed_by": "#1"},'
        ' {"module": "qe.cases.fresh", "reason": "gone", "removed_by": "#2"}]}',
        "control-retirements-head")
    got = _retirements_added(old, new)
    if len(got) != 1 or not got[0].startswith("RETIRED qe.cases.fresh") \
            or _retirements_added(new, old):
        problems.append(
            f"retirements added={got}, expected exactly qe.cases.fresh and no shrink report")
    if problems:
        raise Undecidable(
            "positive control failed, so a clean report below would be unfalsifiable: "
            + "; ".join(problems)
        )


# ---------------------------------------------------------------------------- case


def run() -> Finding | None:
    _control()

    if not _LIVE.is_file():
        raise Undecidable(f"{_REL} is absent, so there is nothing to compare")

    head = _parse(_LIVE.read_text(encoding="utf-8"), f"the working tree's {_REL}")

    if _CASE_NAME in head:
        raise Undecidable(
            f"{_REL} holds an entry for {_CASE_NAME!r}. That entry would let an addition "
            f"acknowledge itself, which disables the only check that reports additions at "
            f"all. Delete it; this case is never a legitimate known-red"
        )

    rev, how = _base()
    base_text = _content_at(rev)
    # Absent at base is a real answer, not a failure: the commit that introduces the file
    # genuinely adds every entry in it, and reporting that is correct.
    base = _parse(base_text, f"{_REL} at {rev}") if base_text is not None else {}

    added, widened = _grown(base, head)

    try:
        retired_head = retirements_mod.parse(
            retirements_mod.RETIREMENTS_PATH.read_text(encoding="utf-8"),
            f"the working tree's {retirements_mod.RETIREMENTS_REL}")
        retired_text = _content_at_path(rev, retirements_mod.RETIREMENTS_REL)
        retired_base = (
            retirements_mod.parse(retired_text, f"{retirements_mod.RETIREMENTS_REL} at {rev}")
            if retired_text is not None else {})
    except (OSError, retirements_mod.MalformedRetirements) as exc:
        raise Undecidable(f"the retirement declarations cannot be compared: {exc}")
    retired = _retirements_added(retired_base, retired_head)

    if not added and not widened and not retired:
        return None

    parts = [f"base={rev[:12]} via {how}"]
    for name in added:
        row = head[name]
        parts.append(
            f"ADDED {name} (failure_class={row.get('failure_class', '?')}, "
            f"witness_contains={row.get('witness_contains', '')!r})"
        )
    parts.extend(f"WIDENED {entry}" for entry in widened)
    parts.extend(retired)

    what = []
    if added:
        what.append(f"{len(added)} entry(ies) added")
    if widened:
        what.append(f"{len(widened)} pin(s) widened")
    if retired:
        what.append(
            f"{len(retired)} case retirement(s) declared (a removed case no longer "
            f"reaches case-erosion-is-never-silent as a red)")

    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary=(
            f"the known-red list grew or a mute was declared: {' and '.join(what)} since {rev[:12]}. Adding an "
            f"entry turns a NEW_FAILURE into a KNOWN_RED and the run's exit 1 into exit 0, "
            f"and widening a pin extends a mute already granted — neither is a unilateral "
            f"qe action (docs/13, What is allowed to go quiet). The authorization is "
            f"missing because there is nowhere to put it: no artifact this repo holds "
            f"attests operator approval to a hermetic check, so what stands in for it is "
            f"this report, on the commit that introduced the change, read by someone who "
            f"is not the agent that wrote it. Delete the entry, or leave this red until it "
            f"has been read"
        ),
        witness=" | ".join(parts),
        site=_REL,
    )


CASE = Case(
    name=_CASE_NAME,
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED,),
    summary="the known-red list may shrink freely, and may not grow unheard",
    run=run,
)
