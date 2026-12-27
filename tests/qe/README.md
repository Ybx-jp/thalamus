# `qe` — the adversarial suite

Run it:

```bash
uv sync --extra dev                           # substrate, not convenience — see below
uv run python tests/qe/run.py --tier fast     # hermetic; what CI runs
uv run python tests/qe/run.py --all-tiers     # everything the box can support
```

The `dev` extra is a prerequisite of the fast tier. Three cases borrow probe helpers out
of dev's suite (`test_extraction._floor_graph`, `test_dispatch._descriptor`) rather than
reimplementing a SessionGraph or a dispatch descriptor that would drift from the real
one, and those modules import pytest at module scope. Without the extra the cases die on
import and report MALFORMED. `uv sync` alone does not supply it: pytest is declared in
the `dev` *extra*, and a bare sync installs only the `dev` dependency-group.

Not pytest, and not shipped in the wheel. Both on purpose.

**Not pytest**, because this suite carries
entries that are *supposed* to be red. `pyproject.toml` sets `testpaths = ["tests"]`,
so containment rests on filenames: **nothing in this tree may be named `test_*.py` or
`*_test.py`**, or dev's in-loop suite inherits an intentionally red corpus. The case
`in-loop-suite-collects-nothing-from-this-tree` runs the collector and asserts it reaches
no node here, so the rule is checked on every pull request and every push to master rather than by a reader who would have
to already know it exists.

**Not shipped**, because a released package carrying known-red entries would hand every
installer a working oracle for the defects in the release they just installed.

## `install/` — the whole-box tier

`tests/qe/install/` is a different shape of case and does not run under `run.py`. It
holds the documented first-run sequence as data, the oracle over it, and `drive.py`,
which runs both against a real box: clone, `uv sync`, `docker compose up -d`,
`thalamus init`, reinstall, move the checkout, serve the console, uninstall. Its own
README covers the gates and the exit codes.

Three things run it. `.github/workflows/qe-macos.yml` drives the `graph-not-started`
cell on a hosted macOS runner every push — real Darwin, never-seen-the-project, no
Docker and therefore no graph. `.github/workflows/qe-linux.yml` runs the other five
configs on `ubuntu-latest`, which ships Docker, so it is the only automated cell that
reaches the graph phases at all. The libvirt matrix in the operator's notes repo boots
Ubuntu cells on real VMs and reads the same `spec.py` and `checks.py` out of this tree.

The filename containment rule binds there too, and the `dev` extra does not: `spec.py`,
`checks.py` and `verdict.py` are stdlib-only on purpose, because the first two are
copied into boxes that have never seen this project and the third generates the
committer that runs there.

## `live/` — real sessions under fixture expert configs

`tests/qe/live/` runs real headless Claude Code and codex sessions pinned to fixture expert
manifests inside a throwaway VM, lets the real SessionEnd hook distill them on
`codex/gpt-5.6-luna` into the VM's own graph, and judges the whole graph, the guard ledger
and the generated personas on the host. It spends model tokens and is run on demand. Its
own README covers the configurations, the controls, and what it deliberately does not
test; `python3 tests/qe/live/oracle_cases.py` is the oracle's hermetic self-check.

## The console — three arms over one rig

```bash
uv sync --extra dev --extra qe-browser --all-groups
uv run playwright install chromium-headless-shell
uv run python tests/qe/run.py --tier fast      # integration + property arms (need tmux)
uv run python tests/qe/run.py --tier browser   # the Playwright arm
```

Every console case drives a **real `thalamus console` subprocess**, importing the real
core and every installed plugin, through `cases/_console_rig.py`: a throwaway `HOME`, a
private tmux server (`THALAMUS_TMUX_SOCKET`, checked back off `/api/panes` before
anything is driven), stand-in `claude`/`codex` that `exec cat`, and seeded git repos. No
case can reach the operator's roster, files or a model. `/api/deploy`, `/api/service`,
`/api/roster` and `/api/cursor-sweep` are never driven, since no redirection contains them.

- **Integration** (`console_integ_*`, FAST): agreement across layers. The roster against
  tmux and the pin ledger the real SessionStart hook writes; spawn → ledger → rooms →
  close; policy POSTs against core's own readers and the next spawn's argv; dispatch
  reaching exactly a room; the plugins' shared settings and hooks.
- **Property and fuzz** (`console_api_*`, FAST): Hypothesis (Hatfield-Dodds & Dygalo,
  ICSE 2022, for the schema-driven form of the same idea) with `derandomize=True`, so a
  run is reproducible and a witness is the shrunk input. Generated bodies and targets
  against every drivable route; a set model of the favorites store; metamorphic
  `send(a); send(b) ≡ send(a+b)`; proxy-path containment.
- **Browser** (`console_browser_*`, tier `browser`): Python Playwright in Chromium at the
  board's 430×932 viewport. Rendering against tmux, composer text reaching only its pane,
  the spawn sheet, zero page errors and foreign requests, source strings rendering as
  text, and app pages unable to drive the console from a frame or a top-level tab.

`cases/_page_dom.mjs` runs the console's page scripts in node over a stand-in DOM, for a FAST
case about what the page does with what the server sent. It has no layout or CSS, so whether
something can be seen stays with the browser arm.

**Cases written before their surface exists.** The design board (Penpot, *Thalamus console
— living design space*; `_console_spec.PENPOT_FILE`) specifies surfaces `src/` does not
serve yet. Their cases are written from the board's own rules, declare a
`Substrate.CONSOLE_UNBUILT_*` member, skip naming the surface, and arm in the commit
that lands it. `console-spec-cases-arm-when-their-surface-lands` is red when a surface
looks built while its probe still says otherwise, so a skip cannot outlive its reason.

**Against another tree.** `QE_CONSOLE_SRC=<worktree>/packages/thalamus-console/src` points
the rig and the arming probes at a branch still being built, without merging it. It is
also how a case is shown capable of going red without writing `src/`: copy the tree,
mutate the copy, point the variable at it.

## Known-red, and why it is not a mute button

`expectations.json` triages defects that are real and unfixed. A triaged case exits 0,
so the suite is usable as a gate for the *next* defect. Each entry pins the defect's
**current behavior positively** via `witness_contains` — an entry that merely said "this
fails" would absorb any future failure at the same site, which is the laundering channel
a plain quarantine opens. Change the defect and the entry drifts, and drift is red.

Delete an entry in the same change that fixes its defect. A stale entry exits 2.

**The list may shrink freely and may not grow unheard.** Adding an entry is what turns a
`NEW_FAILURE` into a `KNOWN_RED` and exit 1 into exit 0, so addition — not widening — is
the mute primitive, and widening a pin is a smaller helping of the same act. The case
`expectation-additions-are-never-silent` diffs this file against a base revision and goes
red on either, naming the entry. It verifies no approval and has no field that could
declare one: nothing this repo holds could attest an operator's approval to a hermetic
check, and a field an agent fills in for itself is a rubber stamp. What it buys is that an
addition costs a red run on the commit that introduces it. See docs/13, *The oracle's own
protection*, for what that does and does not cover.

That case runs in its own CI status check (`mute-review` in `.github/workflows/qe-fast.yml`,
together with `case-erosion-is-never-silent`), not inside `adversarial`, and is not in the
repo ruleset's required-checks list. A reproduction PR that adds a known-red entry therefore shows red on `mute-review` and
green on `adversarial` and the rest of the required checks — the addition is reported,
not blocked, and the merge decision is the operator reading that report.

## Retiring a case

`case-erosion-is-never-silent` is red on a case module that left the tree or
`CASE_MODULES`. When the case's subject was deleted from `src/` on purpose, the branch
that deletes it adds an entry to `retirements.json` in the same change:

    {"module": "qe.cases.some_case", "reason": "why there is no subject", "removed_by": "#123"}

`removed_by` is an issue or PR reference, or the `src/` path that is gone. The entry
excuses only that module's removal; a surviving case's shrinking `classes=` or dropping
`Finding(` sites stays red. `expectation-additions-are-never-silent` reports an entry
added since the base revision, so the retirement shows red on `mute-review` and green on
`adversarial`, as an added known-red entry does. An entry fails the erosion guard if its
module is registered in `CASE_MODULES` at head, or if nothing was removed relative to the
base. Once the removal has merged the entry is inert and may be deleted.

## Adding a case

A case returns `None` to pass or a `Finding` to fail, and must not raise — a raised
exception is MALFORMED, which says the check is broken, not the code. Declare the
`FailureClass` values the case may emit; emitting one outside that set is MALFORMED,
because an expectation could not have anticipated it.

**A case that reproduces a filed defect names its issue**, with `issue=` and `fixed=` on
the `Case` — the same two fields, with the same meanings, as `install/spec.py::Check`. An
issue number tells a reader of a red run that the defect was already filed; `fixed=True`
withdraws that, and says the case is now the regression guard for a closed issue and is
expected to pass. `run.py` prints the tag beside the verdict and refuses two states: a
case `fixed` with no issue to withdraw, and a case `fixed` while an entry in
`expectations.json` still acknowledges its failure. Both are MALFORMED — a triaged red on
a closed defect is a regression nobody reads.

**Every case that asserts an absence needs a positive control.** "Nothing was archived"
and "nothing ran" are the same output otherwise, and the second one passes forever.
Every case carries one, and building the guard control took four attempts — three
earlier versions demonstrated a fail-open using input the guard would never have blocked
anyway. That history is in `cases/guard_failopen.py`'s docstring because the next person
will reach for the same wrong controls.

**A green case must be shown capable of going red.** A case that guards a defect already
fixed proves nothing until its detector has been run against the defect as it shipped —
mutate the code or feed the detector a poisoned fixture, and watch it fail. Where the
mutation cannot live in the case, it belongs in the docstring so the next reader can
repeat it; where it can, it runs as the control (`cases/doc_mcp_snippet.py`).

## Where the cases come from

`findings/qe-corpus-draft.md` mines 152 defects that actually shipped and marks which
dev's suite already covers. Most cases here are drawn from its escaped and partial rows,
and those name their record in the docstring so a case and the defect it descends from
can be read together. The rest were found live, against the running system, and cite
what they were found by instead.

A case may also guard a surface that has not failed yet, and the install/uninstall pair
is why the distinction is worth stating: `9bcd7c7` gave the release a way back out of an
installer that writes to six places in `$HOME`, which is the sharpest edge a first-time
cloner meets and had no end-to-end check. Those cases descend from no record. They are
green, they were driven red against poisoned fixtures before being trusted, and their
docstrings say which mutation to repeat.

## App sessions: the host and its sessions API

`cases/app_surface.py`, `app_sessions_source.py`, `app_sessions_frame.py`,
`console_browser_app_token.py` and `console_browser_app_session_grant.py` are the oracle for the
console's side of `docs/console-apps.md`: an app source writes the spec a session starts from, an
app's frame asks for a start through the host page, and a session's tools are the ones its spec
declares. The proxy cases (`console_integ_source_proxy.py`, `console_api_source_proxy_fuzz.py`,
`console_integ_source_app_sandbox.py`) hold the forwarder, its token, its version check and its
sandbox headers. What a source does on top of that is not the console's and has no case here.

`cases/_app_rig.py` is the fixture: a console, a recording source on a loopback port that lists
apps, serves their files, plans a session from a frame's request and answers a session's tool call,
two checkouts whose origins name `qe-rig/alpha` and `qe-rig/beta` (the console names a checkout by
that URL; nothing is fetched), and a stand-in agent. A case reads the console's windows, its
session records and the source's own request log, not the response alone. The fast cases need
tmux; the browser cases also need playwright. `QE_THALAMUS_TREE=<checkout>` puts another checkout's
core and hooks ahead of the installed ones, next to `QE_CONSOLE_SRC`, so the cases run against a
build in another worktree.

