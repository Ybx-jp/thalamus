# Contributing

Thalamus is in active development. Issues and pull requests are welcome.

The agent-facing companion to this file is [CLAUDE.md](CLAUDE.md) — the same
conventions, written for a coding agent working in this repo. If you change a
convention, change both.

## Setup

```bash
git clone https://github.com/Ybx-jp/thalamus && cd thalamus
docker compose up -d          # the graph
uv sync --extra dev
git config core.hooksPath tools/git-hooks
uv run thalamus init          # only if you want the harness armed in your own editor
```

`tools/git-hooks/pre-commit` refuses a commit whose staged bytes name the machine making
it: its addresses, its hostname, its home directory as a path or in Claude Code's
flattened `-home-<user>-` spelling. It runs the scanner of the qe case
`published-tree-names-no-real-machine` with that case's runtime identity of the
box.<!-- (A0303, cites-as-live) -->
The commit is where this has to be caught: a CI runner's identity is the runner's, so
CI cannot see your home directory, and once a path is in a ledger entry's frozen region
it cannot be edited out. The hook path is relative, so every worktree runs its own copy,
from a bare `python3`. Write `/home/op` for a home directory and an RFC 5737 address
(`192.0.2.x`) for a host.

You do not need `thalamus init` to develop or run the tests. It wires hooks into your
editor at user scope; skip it if you only want to build and test.

`.python-version` pins CPython 3.12 for the checkout, and uv reads it, so every
worktree resolves the same interpreter without being told. What it buys is
comparability: a measurement taken in one worktree means the same thing as the same
measurement in another. No dependency caps the version — the pin is a choice, and
raising it is a change to make deliberately with the suite run on the new interpreter,
not a thing to drift into one worktree at a time.

The package itself supports Python >=3.11 (`requires-python`); the pin is this
checkout's development interpreter, not the range Thalamus installs into.

## Verification

```bash
uv run pytest                      # the suite must stay green (16 workers, ~50s)
uv run pytest -n 0 tests/test_x.py # one file: skip the ~3s worker boot
uv run ruff check src packages tests
uv run ty check src packages       # no diagnostics
uv run thalamus arch rules --gate  # dependencies against the declared layers
uv run thalamus arch scan --check  # the committed structural model must be current
uv run thalamus arch dead --gate   # definitions nothing outside tests/ refers to
uv run thalamus contract check     # after any change to a live write path
uv run claims-ledger check         # documented commitments against the code that keeps them
```

Every one of these runs in CI on each push (`.github/workflows/verify.yml`). Run them
before you push rather than after CI tells you.

The federation contract is enforced, not aspirational — `contract check` audits the
live graph, and a change to a write path that has not been checked against it is not
finished.

### Type checking is pinned

`ty` is pinned to an exact patch version in `pyproject.toml`, unlike every other
dependency here. It is pre-1.0 and its inference changes between releases, so a
floating spec turns a green tree red on someone else's schedule. Raise the pin
deliberately, in a change that also fixes whatever the new release reports.

### The claims ledger

`ledger/` holds one entry per commitment this repository's prose makes about its own
code, each pinned by digest to the section of source that keeps it true — a top-level
Python definition or assignment with its decorators, a top-level JavaScript declaration
with the JSDoc block over it, a TOML table or key, a top-level YAML key. The sentence
that states the commitment cites the entry inline, inside the span that entry pins. Every
surface this repository writes may carry one: the Python and the shell, the console's
client, the compose file, the workflows, the expert manifests and the Markdown. `tests/`
is the exception, and `.claude/skills/` with it, because three of those directories are
written by `claims-ledger harness install` and their examples are illustrations.

**A section starts at its own line**, so a comment written *above* a Python `NAME = ...`
belongs to whatever was defined before it, and a citation parked there sits outside the
span it is about while looking adjacent. Put it below the assignment, or inside the
literal. JavaScript is the one place this does not bite: the JSDoc block is part of the
declaration's section, so a marker inside it is inside the span. Check rather than
assume — the span is a command away:

```bash
python -c "from claims_ledger import open_ledger
from claims_ledger.schema import section_span, read_document
k = open_ledger().config
body, _ = read_document('packages/thalamus-console/src/thalamus_console/static/sw.js')
s, e = section_span(body, k, 'js', 'fetch')
print(body[s:e])"
```

```python
    The source reaches the whole graph: scope confinement on a read belongs to the MCP
    tools above this, not to the client a caller holds (A0001, cites-as-live).
```

**A marker is the id alone, everywhere.** `claims-ledger.toml` sets `citation-slug` to
`forbid` with no paths, so the rule reaches every configured document, and
`claims-ledger references` fails a marker that carries the entry's
slug.<!-- (A0154, cites-as-live) -->
Nobody here reads a marker without the file around it: in source it sits inside the span
its entry pins, in front of someone already looking at the code, and in Markdown it sits
inside an HTML comment that the rendered page never shows. Both of them have
`claims-ledger show A####`, and the id resolves to the same entry with or without the
title. One rule over every surface also means a sentence keeps its marker unchanged when
it moves from a docstring to a doc.

**In Markdown the marker goes in an HTML comment.** The Markdown here is read
rendered — `README.md` on the forge, `docs/` beside it — and a visible marker interrupts
a reader who cannot act on it. Nothing parses a document — the pattern runs over the
file's text — so a marker in a comment is read exactly as one in prose, and it has moved
neither away from the sentence nor out of the span its entry pins:

```markdown
A session is *pinned* to exactly one scope and cannot widen its own
view.<!-- (A0001, cites-as-live) -->
```

Two rules keep that working. **It fits on one line**: whitespace after the comma may span
a newline, but a `#` or a `//` from a wrapped comment lands inside the parenthesis and the
citation is then silently not one — what reports it is the entry's References row naming a
document that does not cite it. **It does not start its own line**: a line beginning
`<!--` interrupts the paragraph and renders the prose around it as two.

`claims-ledger check` runs five checkers over that: the entries against the schema, the
grounds against the working tree, the citations against each entry's current status, and
the entry region above each `APPEND` marker against history. A pinned section that has
moved is a flag; a document citing a fallen entry as live is a failure. The commitment
and the code are then edited together or the build says they were not.

**The seed is small and the rest is written as you go.** The ledger starts with the
sentences a stranger acts on — `README.md`'s "What makes it different" and architecture
summary, `CLAUDE.md`'s verification, memory and hygiene rules, and `docs/concepts.md`.
Every other entry is written when a change edits the file that states the promise: if you
are editing a sentence that says what the code does, that sentence earns an entry in the
same change.

**When a pin is flagged**, read the assertion against the section as it now stands.
Three outcomes, and the tool only writes the first step of any of them:

- The artifact moved and the claim did not — a rename, a reformat, a comment. Append a
  corroborating verdict naming the section as it now stands; the entry keeps its id.
- The claim still holds on different evidence. Supersede it: grounds are frozen above the
  `APPEND` marker, so re-pinning is a new entry.
- The claim is no longer true. Append a refuted verdict and rewrite the sentence. Never
  repair a citation failure by deleting the citation — the citation is the link the
  ledger exists to keep.

`claims-ledger freshness --write` writes the machine-authored contested verdict and
`claims-ledger sha --write` fills a `=?` anchor with the digest of the section as the
tree has it, so an entry, its citation and the code it rests on all land in one commit.
The procedure in full is
[docs/OPERATING.md](https://github.com/Ybx-jp/claims-ledger/blob/main/docs/OPERATING.md)
and the schema is
[docs/SCHEMA.md](https://github.com/Ybx-jp/claims-ledger/blob/main/docs/SCHEMA.md).

**Do not run `claims-ledger hook --install` here.** The pre-commit hook it writes lands
in the shared `.git/hooks` and names its interpreter by absolute path, so in a checkout
that runs concurrent sessions in worktrees it would point every worktree at one
worktree's virtualenv — and at nothing at all once that worktree is removed. The CI gate
and the edit-time `pin-guard.sh` are what cover this repository instead.

**An entry id is allocated, never chosen.** `claims-ledger new` takes the next free id,
and when two unmerged branches mint the same ones, the branch that merges second runs
`claims-ledger renumber --onto <branch> --write`, which rewrites its commits so each
entry is created with the id it will keep. A hand-picked `--id` leaves gaps and guesses
where the other branch will stop, so `.claude/hooks/ledger-id-guard.py` refuses
`claims-ledger new --id` in an agent session; `source add --id`, which names a source,
is unaffected.<!-- (A0202, cites-as-live) -->

The ledger is standalone: it reads no graph and writes none, and a feature that would
need the graph is a Thalamus feature rather than a ledger one.

### Claims about a harness

Thalamus runs inside harnesses it does not control, and a sentence about what one of
them does — which hook event fires, what a payload carries, whose context hook output
reaches, what a CLI flag does — is a claim about someone else's code. Nothing in this
repository keeps it true, and no gate fails when a release changes it. Written as a fact
and never measured, it shapes the design around it silently: the memory reflex was wired
on `PostToolUse` for nine days on the belief that "the Bash result carries no exit
status", when a Bash call that exits non-zero never reaches `PostToolUse` at all — Claude
Code routes it to `PostToolUseFailure`, which carries the exit status — and every number
the reflex reported counted only failures a pipe had swallowed (#262).<!-- (A0161, cites-as-fallen) -->

So before code or docs rest on a harness fact:

- **Measure it on the installed version**, with a control that differs in the one
  variable under test — the same command with and without `; true`, the same hook sync
  and async — and record the version. The `probe-harness-behaviour` skill carries the
  procedure and `probe-claude-hooks.sh`, which wires logging hooks through a `--settings`
  overlay in a scratch directory and reports what each event received and whose
  transcript its output reached. Run it from your own shell: an agent session's
  classifier refuses a nested `claude` that spawns agents.
- **Pin it in two entries.** The harness fact is `argued`, grounded in the vendor's
  reference registered as a source; the section that decides it is committed under
  `ledger/sources/` with `--keep-path`, because the ledger's cache is not committed and
  CI resolves quotations against the bytes. This repository's dependence on it is
  `measured`, grounded in the code that relies on it and citing the harness entry, so
  editing that code flags every sentence that cites the dependence. A0160 and A0161 are
  the worked pair.
- **Cite the dependence** from every sentence that states the behaviour, and file the
  defect when the code was built on the wrong belief.

An absence — "is not in the payload", "never fires", "cannot be observed" — is the kind
to distrust most, and the ledger refuses one without a `search:` ground.
`.claude/hooks/harness-fact-reminder.sh` runs after every edit in this checkout and
flags a change to a repo surface that adds a line naming a harness beside a behaviour
word and cites no entry; it reminds and never blocks.

### The structural gates, and the exception list

`arch rules --gate` checks measured dependencies against the layer rules declared in
`arch/model.yaml`, and `arch dead` looks for definitions under `src/` that nothing
outside `tests/` refers to. Both read their exceptions from the same place: an
`accepted` list in `arch/model.yaml` where every entry carries a required `reason`.

The exit codes are load-bearing and match `tests/qe/run.py`:

- **0** — clean, or exactly what `accepted` declares.
- **1** — a finding the model does not accept. Fix it, or add an entry saying why it
  stands.
- **2** — an `accepted` entry that no longer happens. Delete it.

Exit 2 is the half that keeps the list honest. An exception that stopped firing is not
a pass; left alone it goes on describing a design that has moved, and a list whose
entries nobody can justify removing is a list that only grows.

`arch scan --check` compares a fresh scan against the committed `arch/model.yaml`. When
it fails, run `thalamus arch scan --write` and commit the regenerated file with your
change — the model is a measurement of a specific tree, and one that lags the code
reports numbers for a tree that no longer exists.

### The console's JavaScript is tested

`tests/js/*.test.mjs` run under node, driven by `tests/test_console_js.py` as part of
the same pytest run. They lift functions out of
`packages/thalamus-console/src/thalamus_console/static/app.js`
**by name**, so renaming one breaks extraction loudly. That is the intended failure,
not a flake — update the test alongside the rename.

node is optional; a checkout without it skips those tests rather than failing.

## Layout

```
src/thalamus/
  substrate/   storage kernel — schema, Gremlin writer, Gremlin reader, query span tap.
               Below the contract: knows nodes and edges, not experts or tiers
  contract/    the federation boundary — ontology, expert manifests, conformance
  archive/     immutable content-addressed store for retained evidence
  harness/     MCP server, hooks, skills, transcript bootstrap
  plugins.py   the extension points a plugin package registers through
  eval/        trace tap, attribution, sync, cost — the live-serving half of the eval loop.
               The counterfactual harness (task battery, arms, oracle) is research
               instrumentation; it lives in the private thalamus-eval companion repo
  growth.py    what the memory store accumulates, and what nothing refers to — `thalamus growth`
packages/      plugins — each its own distribution, depending on the core alone
  thalamus-arch/     the structural gate — a declared-policy import extractor, its metrics and the three arch gates. Depends on nothing of thalamus; `thalamus-arch`, or `thalamus arch` beside the core
  thalamus-console/  rooms and the console: tmux windows, `spawn`, `room`, `dispatch`, `ceremony`, `console`
  thalamus-ingest/   curated ingestion: `thalamus ingest`, `thalamus backfill-chunks`
  thalamus-measure/  the eval loop's reports and the dashboard: `eval report|uses|pins|withholding|gremlin|recipes|profile`, `thalamus pulse`
  thalamus-reflex/   the memory reflex: its two hooks, `thalamus reflex`, `eval reflex|vocabulary`
arch/          model.yaml — the committed architecture model the gates check against
config/        expert manifests
ledger/        the claims ledger — one entry per documented commitment, pinned to the
               section of source that keeps it true
docs/          user documentation
docker/        the confinement image a counterfactual arm runs inside
tools/         frame-theme authoring scripts (`--extra frames`), the install-alone check
tests/         pytest suite, plus tests/js and tests/qe
```

### Plugins

The repository is a uv workspace. The root `pyproject.toml` is the core,
`thalamus-memory`; each directory under `packages/` is a plugin with its own
`pyproject.toml` and `src/`, published as its own distribution and imported under a
top-level name (`thalamus_ingest`). `uv sync` installs them all into one environment, so
the suite and the gates see every package together.

A plugin depends on the core and on no other plugin, and nothing in the core imports a
plugin. `arch/model.yaml` gives each plugin a layer whose rule names only core layers,
so `thalamus arch rules --gate` fails on either direction. What that gate cannot see is
an import the plugin's own `pyproject.toml` does not declare, because the shared
environment satisfies it; `tools/check-packages-install-alone.sh`, run as CI's
`installs-alone` job, installs the core alone and each plugin with only the core, and
imports every module the plugin ships.

That pairing uses this checkout's core, which always has what a plugin imports. What it
cannot see is a plugin importing a core name newer than the `thalamus-memory` floor it
declares: a user who already has the core at that floor keeps it, and the import fails
on their machine. `tools/check-plugin-floors.sh`, run as CI's `plugin-floors` job on
every pull request and push to master, installs each plugin beside `thalamus-memory==<its floor>`
from PyPI and imports every module again. A floor that names a pre-release is reported
as waiting on the core rather than failed; the release workflow runs the same check
with `--release`, where it fails.<!-- (A0244, cites-as-live) -->
**When a plugin starts importing something the core on PyPI does not have, raise its
floor in the same change** — to the core's development version, as §"Releasing"
describes.

`thalamus-arch` is the one package that depends on nothing of thalamus: its rule names
no layer at all, and `installs-alone` also installs it by itself and checks that no
`thalamus` came with it.<!-- (A0236, cites-as-live) --> It is a tool for any Python repository, with its own
`thalamus-arch` command. Its `plugin.py` registers the same subcommands as `thalamus
arch`, marked with a pluggy marker it builds for the `thalamus` group rather than
core's `hookimpl`, so it imports nothing of the core.

A plugin registers through hooks in `src/thalamus/plugins.py`, declared under the
`thalamus` entry-point group: `register_commands` for subcommands, top-level or under
the core's `eval`, and for options on a core command the core offers (`pin`, `eval
cost`); `claim_command` to run that command itself when its options ask for it;
`capability_rows` for rows in `contract check --capabilities`; and `register_hooks`
for hook scripts, which `thalamus init` wires beside the core's. A hook script sits under its package's `hooks/<harness>/` and
sources the core's `resolve-scope.sh` through the path `init` records in
`~/.thalamus/hook-library`. A plugin's tests live in `tests/` beside the core's, so
they run under the same isolation fixtures. A new extension point (MCP tools, skills)
is added with the first plugin that needs it.

The layering rule that matters: **`substrate/` sits below the contract.** It knows
nodes and edges. It does not know what an expert is, what a trust tier means, or which
scope may write what. If you find yourself importing `contract/` into `substrate/`,
the change belongs somewhere else.

### `tests/qe/` is owned by the `qe` scope

If you run an agent in this repo with the harness installed, a PreToolUse guard will
refuse its edits under `tests/qe/` unless the session is pinned to `qe`
(`thalamus pin qe`, or a `thalamus-qe` subagent). That tree holds the adversarial
suite, and `qe`'s own manifest denies it `src/` in return — a scope that can repair
the implementation it asserts against is not independent of it, and one that can
soften the assertion is not either.

Editing it yourself, by hand, is not blocked; the guard binds agents' file-editing
tools. If you are working with an agent, pin it rather than working around the guard.

### Skills

`.claude/skills/` contains two kinds of entry, and the difference is load-bearing:

- **Symlinks** into `src/thalamus/harness/skills/` — these ship inside the package and
  are installed at user scope by `thalamus init`. Editing through the symlink works,
  but `git add` on that path fails; stage the real path under `src/`.
- **Real directories** — project-scope skills for working *on* this repo. They arm
  only in this checkout and are not installed for users.

`.claude/hooks/` holds the hooks for developing this repository, wired from
`.claude/settings.json`. `ledger-orientation.sh`, `merge-guard.sh`, `pin-guard.sh` and
`status-guard.sh` are written by `claims-ledger harness install`, which writes only its
own file names, so a hook this repository writes sits beside them. None of them is
installed for users — the product's hooks are under `src/thalamus/harness/hooks/`.

A skill is procedure and knowledge, nothing else. It is read in order to *do*
something, so a paragraph about what the procedure used to be is pure cost at the
moment of use. When you correct a skill, change the instruction and delete what it
replaced.

## Documentation

`docs/` is user-facing: [getting-started](docs/getting-started.md),
[concepts](docs/concepts.md), [cli](docs/cli.md). Design records and research live
outside this repo.

Two rules:

**Whenever a change alters behaviour a doc describes, update that doc in the same
change.** Not as a follow-up.

**Docs describe the current state only.** No changelog narration, no apologising for a
past design. History lives in git.

**Delete ghosts; do not annotate them.** A reference to something that no longer exists
gets removed where it stands, not labelled as gone. "This was removed in 0.2" is still
the dead name — it costs a reader context on every pass and tells them nothing that
naming the current state wouldn't. Rewrite the reference to what exists now, or cut the
sentence. This binds as you pass through a file for any reason: a stale name noticed
while doing something else is deleted in that change.

The exception is narrow: a hazard that still bites is knowledge, not history. "A
bare-port target 404s because serve strips the mount path" earns its place because a
reader acts on it. The test is whether someone needs it to act correctly *now*.

For a sentence that carries a ledger citation, the first rule is mechanically checked: a
document may not cite an entry that has been refuted or superseded as live, so a doc
that
still describes the old behaviour fails the build rather than waiting to be noticed. The
ledger's own entries under `ledger/` are the exception to the second rule — they are
history by construction, they are not docs, and a superseded entry stays exactly as it
was written.

## Issues and pull requests

**Describe the change and its impact.** A commit message and a PR body are technical
records with an audience that did not sit through the work: what changed, what it
affects, what a reader has to do differently, what is still unbuilt.

They are not a narrative of how the work went, which argument won, or what the
evidence "does not support". Verdict framing is the tell — *the case was unbeaten*,
*this cuts against the proposal*, *reads backwards*. Cut it. Titles are descriptive,
not literary.

```
good:  Attribution judge tokenizes node terms and the output window differently
bad:   The judge that could not tell defense from refusal
```

This does not license omission, which is the opposite failure. Constraints,
counter-evidence, refused alternatives and known gaps stay in, stated as facts with
their numbers. "The write-back is not built; the result is conditional on it" is
exactly the sentence that belongs in a PR.

Suggested labels: `type:bug`, `type:feature`, `type:docs`, `type:chore`, plus one
`area:` label — `substrate`, `harness`, `console`, `eval`, `contract`, or `ingestion`.

### A defect that can be reproduced is filed with its reproduction

If one of the qe harnesses can reach a defect, it gets a check in the same change as
the issue: `tests/qe/install/` when it shows up during the documented install sequence
on a box a config can shape, `tests/qe/cases/` when a case can reach it by driving a
surface directly. The check carries the issue number and no `fixed` flag.

Two things follow from it, and the second is the one that is easy to miss.

The issue becomes a *confirmed* defect rather than an asserted one. A report is a
description of behaviour written by someone who is no longer in front of the machine;
a check is that behaviour, on demand, on a box neither of you owns.

And the matrix keeps a positive control on itself. Its verdict is only worth reading if
it can still see — and a run in which nothing is tagged proves only that nothing new
broke, never that the instrument works. That is why the tag is not bookkeeping to be
backfilled: without at least one defect it is expected to catch, green means very
little.

Not everything qualifies, and saying so in the issue is part of filing it. A defect
whose evidence is one long-lived machine's state will not reproduce on a fresh cell. A
question that still needs a measurement designed is not yet a defect to reproduce. And
a gap in coverage is closed by writing the check, not reproduced by it.

Never tag what you have not watched reproduce. `tests/qe/` belongs to the `qe` scope
(`config/ownership.json`), so a change from anywhere else hands the
reproduction over rather than writing it. When the defect is fixed, that same check
gains `fixed=True` and its control, and goes on standing as the regression guard — a
red there afterwards means the repair came undone.

### Commits

Commit by path. `git add -A` in a checkout that may have concurrent work sweeps
somebody else's half-finished file into your commit — check `git status` and name the
files you changed.

Merge commits are the only merge strategy on this repository; squash and rebase merges
are turned off at the source. A ledger ground that names a commit rather than a digest
has that commit as the whole of its reproducibility, and a rewrite removes it with no
repair short of superseding the entry. Every ground here is written by digest, so the
setting is a guard rather than a dependency — but it is cheaper to keep than to discover
you needed.

One further scheduling rule, and it is upstream of any checker: **only one branch at a
time appends a verdict to a given entry.** Verdicts are lines in one file and the
append-only comparison holds each parent's list to be a prefix of its child's, so two
branches that both append to the same entry have no merge resolution that passes. Merge
`master` into the branch first, then append.

## Releasing

Every distribution in the workspace is its own PyPI project with its own version, and is
released on its own. The core is published as `thalamus-memory`; the import name and the
CLI stay `thalamus`. A tag is the only thing that publishes, and one tag publishes one
distribution:<!-- (A0239, cites-as-live) -->

| Tag | Publishes |
|---|---|
| `vX.Y.Z` | `thalamus-memory`, the core |
| `<package>-vX.Y.Z`, e.g. `thalamus-arch-v0.1.0` | the package under `packages/<package>/` |

`.github/workflows/release.yml` then:

1. runs the graph-free gates over the whole workspace;
2. builds that distribution's wheel and sdist, and checks them with `twine check
   --strict`;
3. checks that the tag matches the version in the wheel's metadata;
4. installs each artifact into a clean environment outside the checkout and proves it
   there:
   - the core runs `thalamus init` and `thalamus init --check` against a fresh HOME;
   - `thalamus-arch` installs with no thalamus, and runs `rules --gate` and `dead --gate`
     over this repository;
   - any other plugin resolves `thalamus-memory` from PyPI, not from the workspace,
     imports every module it ships, and loads in `thalamus --help` with nothing on
     stderr. A plugin whose `thalamus-memory` floor no published core meets fails here
     rather than reaching the index uninstallable. It then does the same again with the
     core pinned to the floor itself, so a floor below what the plugin imports fails too,
     and so does a floor that still names a pre-release;
5. publishes through Trusted Publishing, and creates the GitHub Release, with notes
   starting from that distribution's previous tag.

A manual run of the workflow from a branch builds and proves the distribution its
`package` input names (default `thalamus-memory`) and publishes nothing.

To cut a release, set `__version__` in the distribution's `__init__.py`, merge it, then
tag that commit on `master` and push the tag. **The core goes first** when a plugin
needs a core newer than the one on PyPI. While that work is unreleased, the plugin's
floor names the core's development version (`thalamus-memory>=0.1.2.dev0`); release the
core, then raise the floor to that release (`>=0.1.2`), then tag the plugin. A plugin
whose floor is still a development version fails its proof, because PyPI has no such
core.

Each distribution publishes from a deployment environment of its own: `pypi` for the
core, and `pypi-<package>` for a package (`pypi-thalamus-arch`). Its PyPI publisher names
that environment, so PyPI refuses an upload of one project from another project's
release run.<!-- (A0240, cites-as-live) -->
GitHub creates the environment the first time the publish job names it.

One thing has to exist before a distribution's first publish, and nothing in the
repository creates it: **a pending publisher on PyPI.** At
<https://pypi.org/manage/account/publishing/>, add the project name, owner `Ybx-jp`,
repository `thalamus`, workflow `release.yml`, and that distribution's environment —
project `thalamus-arch` with environment `pypi-thalamus-arch`, and so on. PyPI turns it
into the project's own publisher on its first successful upload. PyPI accepts only one
pending publisher per repository, workflow and environment across all project names,
which a shared environment would hit on the second package. `thalamus-memory` already
has its publisher, on environment `pypi`.

## Grounding new design

Two standing rules for anything new — a feature, a component, a schema change, an eval
metric:

1. **Never design from scratch when established research can give you a boost.**
2. **Never claim novelty where prior work exists.** Cite sources along the way.

A design that cites nothing has not been grounded; it has been guessed. Phrase novelty
claims as "not found in the current scan", never as a bare "novel".

## Security

The evidence archive holds retained session transcripts verbatim, and transcripts
contain whatever was on screen — credentials included. `bootstrap` scans for secrets
and **reports**; it never redacts, because evidence that has been quietly rewritten is
not evidence.

Never commit a graph export, a transcript, or an archive path. Both the graph and the
archive live outside the tree by construction, and `.gitignore` guards the paths
against a stray write.

The console binds `127.0.0.1` and carries no authentication. If you add a surface that
can bind elsewhere, it needs a warning at minimum and authentication before it is a
default.
