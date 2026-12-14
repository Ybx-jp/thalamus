# CLI reference

Every command. Setup is covered in [Getting started](getting-started.md); this is the
rest of the surface.

All commands are shown bare. Prefix them with `uv run` unless you have activated the
virtualenv. `thalamus <command> --help` gives the full flag list for any of them.

## Install and session wiring

```bash
thalamus init                      # wire your editor at user scope
thalamus init --check              # verify the install, or report what is not installed yet
thalamus init --check --json       # the same verification as rows, for a program to gate on
thalamus init --dry-run            # report what would be written
thalamus init --uninstall          # remove what it can prove it installed
thalamus status                    # is memory being written? sessions, and the last distillation
thalamus rescope <scope>           # redirect this session's distillation, before it distills
thalamus reflex --session-id <id> --response-file <path>   # the reflex hook's worker (see The eval loop)
thalamus reflex --work                # run the agentic plan's queued jobs; the trigger starts it detached
thalamus reflex --job-tools <dir>     # one claude-channel job's vocabulary over MCP; its claude -p starts it
thalamus reflex --deliver --session-id <id> [--agent-id <id>]   # the carrier: print ready digests
thalamus reflex --sweep               # record and clear queue state nothing will reach
```

`reflex` is added by the `thalamus-reflex` plugin ([Plugins](#plugins)), with the hooks
that run it.

`init --check` and `status` answer different questions and neither answers the
other's. `--check` verifies the **wiring** — hooks armed, skills readable, an MCP
entry that matches this checkout — all of which can be correct while nothing is being
written. `status` reports what was **written**: sessions in the graph, the newest one,
when distillation last ran and how its log ended, and any sessions the hooks recorded
as lost. It exits non-zero only when the graph will not answer; an empty graph is a
pass, because that is what every install starts as.

`--json` prints that same verification as data rather than prose: one row per check,
each carrying a stable `key`, the `surface` it belongs to (`claude`, `cursor`,
`codex`, `runtime`), its `state` (`ok`, `failed`, `pending`, `advisory`, `blocked`)
and the same `detail` the prose line shows, under a `report` schema version. It only
means anything with `--check`, and is refused otherwise. The reader is a program
deciding something: the counterfactual arm runner in the companion repo runs it inside
a confinement cell before the cell spends anything, to establish that the treatment it
is about to measure was actually installed there.

## Plugins

The core distribution, `thalamus-memory`, is memory itself: distillation, recall, the MCP
server, experts and consultations. Further commands come from plugin packages, each
installed on its own and depending on the core and nothing else — except
`thalamus-arch`, which depends on nothing of thalamus and has a command of its own:

| Package | Adds |
|---|---|
| `thalamus-arch` | `arch`, the structural gate ([Repository analysis](#repository-analysis)); installed without the core, the same subcommands are the `thalamus-arch` command |
| `thalamus-console` | rooms and the console: `spawn`, `room`, `dispatch`, `ceremony`, `console`; `--room` on `pin`, and inside tmux `pin` opens a window; `--by-occasion` on `eval cost`; the room-member rows of `contract check --capabilities` |
| `thalamus-ingest` | `ingest`, `backfill-chunks` |
| `thalamus-measure` | the eval loop's reports: `eval report`, `eval uses`, `eval pins`, `eval withholding`, `eval gremlin`, `eval recipes`, `eval profile`; and the `pulse` dashboard |
| `thalamus-reflex` | the memory reflex: `reflex`, `eval reflex`, `eval vocabulary`, and the Claude Code hooks `reflex.sh` and `reflex-pointer-tap.sh` |

A plugin declares a module under the `thalamus` entry-point group, and every `thalamus`
invocation loads the ones installed. A plugin that fails to load, or whose commands cannot
be registered — one reusing a name the core already has, for instance — is reported on
stderr and skipped; the core's commands and every other plugin's still
work.<!-- (A0233, cites-as-live) -->
That matters because the hooks and SessionEnd distillation run through the same
`thalamus` command.

A plugin's hook scripts are wired by `thalamus init` beside the core's, so run it again
after installing or removing one. `init --check` verifies them with the rest, and
`init --uninstall` recognises them by where they sit — under the plugin's own package —
so it removes them even after the plugin itself is gone.<!-- (A0234, cites-as-live) -->
The scripts reach the core's shell library through `~/.thalamus/hook-library`, which
`init` writes when a plugin wires a hook.

In a checkout, `uv sync` installs every package under `packages/` into the development
environment. Elsewhere, a plugin installs by name from PyPI into the core's environment
(`pip install thalamus-measure`, or `uv tool install thalamus-memory --with
thalamus-measure`). `thalamus-console` needs `thalamus-memory` 0.2.0 or later,
`thalamus-measure` 0.1.2 or later, and `thalamus-ingest` and `thalamus-reflex` 0.1.1 or
later.

## Building memory

```bash
thalamus bootstrap                 # list session transcripts available to ingest
thalamus bootstrap -- <project>    # stage 1 dry run: retain + derive (add --write to persist)
thalamus extract                   # stage 2: Claims and Threads, via a model
thalamus extract --harness cursor  # same, sweeping Cursor's sessionEnd log
thalamus extract --harness codex   # same, sweeping $CODEX_HOME/sessions by session id
thalamus extract --extract-with codex   # read Claude Code transcripts, pay codex for the pass
thalamus extract --extract-with local   # ... or a model served on this box, over HTTP
thalamus write session.yaml        # write a session graph from a file
thalamus validate session.yaml     # check an extraction against the contract
thalamus ingest <url|path> --scope <expert> --check   # verify the source, no model call
thalamus ingest <url|path> --scope <expert>  # feed one document to an expert (dry run; --write to persist)
```

`ingest` is added by the `thalamus-ingest` plugin ([Plugins](#plugins)); the core
package alone does not have it.

`extract` distils each session as the type its pin-ledger row recorded at launch —
attended, or autonomous when no operator was present (see
[concepts](concepts.md#autonomous-sessions)). `--session-type attended|autonomous`
overrides the ledger; a session already in the graph keeps the type it was written under,
and re-writing it as the other is refused. `--project <name>` names the project for a
session its launcher ran outside any checkout of that project (a scheduled job); the
Session records it with evidence `declared`, and the files the session touched keep the
project their paths prove.

`--harness` and `--extract-with` are two questions, not one. `--harness` says who
*wrote* the transcripts, which decides how the digest is rendered and where sessions are
discovered. `--extract-with` says which CLI runs the extraction pass — a digest is plain
text by the time a model reads it, so any CLI can read any harness's session. `ingest` has
no transcript and so no source harness: its `--harness` is the extractor choice outright.

**`local` is a model, not an editor.** The other three harnesses name a coding-agent
CLI that Thalamus spawns; `local` names an OpenAI-compatible server it POSTs to —
llama.cpp, vLLM, ollama, LM Studio. It is an extractor only. There is no interactive
session to pin, no hooks to arm and no transcript on disk, so it is absent from
`thalamus init --harness`, from `pin`/`spawn`, and from the console's spawn sheet, and
it never appears as the `--harness` that *wrote* a transcript.

Three environment variables configure it, defaulted to the ollama convention:

| | | |
|---|---|---|
| `THALAMUS_LOCAL_ENDPOINT` | `http://127.0.0.1:11434/v1` | base URL, no trailing slash |
| `THALAMUS_LOCAL_MODEL` | `qwen2.5-coder:14b` | the default `--model` |
| `THALAMUS_LOCAL_WINDOW` | `16384` | tokens the server is actually serving |

`THALAMUS_LOCAL_WINDOW` is the one that has to be right. It sizes the digest: a served
window is usually one to two orders of magnitude smaller than a frontier one, so the
transcript is elided down to fit it — in the middle, keeping the opening and the close
— before the prompt is built. Set it larger than the truth and the server truncates
instead, which is worse in a specific way: it drops the *tail* and reports success, so
the session distils from a transcript missing its ending and nothing in the result says
so. The transport refuses that call rather than storing it, by recognising the constant
a server reports for `prompt_tokens` once a prompt has overflowed, but it can only do
that after the pass has already been built and sent.

**Executor-bound experts.** An expert manifest can set `executor: local` (or another
registered harness) when delegated work must never inherit the caller's provider. Run it
with:

    thalamus delegate <scope> --instructions task.md --input source.md --output answer.md

The command embeds the named inputs, invokes only the manifest's executor, and writes the
answer atomically. It deliberately has no `--harness` option. `thalamus init` removes
generated Claude agents and Codex profiles for executor-bound scopes, while `pin` and
`spawn` refuse them; an accidental interactive launch therefore fails instead of
silently spending against a different provider.

**A delegation is sized against its executor's window before it is sent.** `--check`
prints the arithmetic and stops — the prompt's size, an estimate of its cost in tokens,
the budget (the executor's window less the room an answer needs) and each input file by
size, so a corpus can be sliced against a real number rather than a guess:

    thalamus delegate ghoul --instructions task.md --input slice-04.md --output x.md --check
    ghoul -> local
      prompt  24,114 chars (~8,039 tokens) of a 43,008-char budget — fits, 18,894 to spare
      inputs  slice-04.md 21,090, task.md 1,635

A run does the same check and refuses an over-budget delegation before spending
anything, naming the inputs by size. An executor that declares no `context_window` has
no ceiling to fit and is not checked.

**The answer is capped at what the window has left.** Absent a cap, a served model does
not stop when it reaches the window: llama.cpp shifts the context, drops the head of the
prompt and generates on, so a model that has fallen into a repeat cannot end the request
itself and only the client's deadline stops it. Measured 2026-09-06 on qwen2.5-coder:14b
at a 16,384-token window: a 6,348-token prompt generated 82,000+ tokens through seven
context shifts over 68 minutes, and a serial GPU served nothing else meanwhile. The
transport now asks for at most `window - prompt` tokens and refuses an answer that
stopped at that cap rather than writing a truncated one as the result. `--timeout` is the
budget for the whole call, pre-flight included.


**Two passes, two budgets.** Distillation is one model call per ended session, arriving at
whatever rate you work at. Ingestion is one call *per chunk*, so a single paper can cost
what a day of distillation does. They are therefore chosen separately, in the console
(⚙ → Extraction, stored at `~/.thalamus/extractor/policy.json`). With no flag, `extract`
reads the distillation setting and falls back to the session's own harness; `ingest` reads
the ingestion setting, falls back to the distillation setting, and failing both to `claude`
— so setting one answer for everything is still one tap, and splitting them costs nothing
until you ask for it. Every ingest prints the CLI and model it is about to bill.

Only Claude Code prices its own headless run, and `thalamus eval cost` buckets both passes'
spend by finding the sandbox's transcript under `~/.claude/projects/-tmp-thalamus-extract*`.
Routing a pass to another CLI therefore does not shrink the extraction spend that report
shows — it removes it from the report. On `local` there is no price to route: the pass
costs the box's own electricity and time, which no rate table reads. It reports its
prompt and completion token counts and leaves cost and duration unset, because a zero
there would read as "this was free" rather than "nobody priced it". Every change to either setting lands a row in
`~/.thalamus/extractor/policy.jsonl`, which is the only record of which model produced a
given week's claims: the graph stores the harness that *wrote* a session, not the one that
extracted it, and a Source stores no extractor at all.

`ingest` reads HTML, plain text, and PDF. The document is the positional argument — `--url` on this command is the Gremlin endpoint,
as it is on `write`, `bootstrap` and `extract`, and a document passed there is refused
before anything is fetched.

**`--check` verifies a source for no model spend.** It runs the ingest path — same
request, same User-Agent, same redirects, same allowlist gate, same text extraction —
and stops at the model call, reporting the host that actually served the bytes, the
content-type, the title read from the document itself, and its opening 400 chars.
Because it is the ingest path rather than a description of it, a source that passes
`--check` cannot then fail the gate. A run *without* `--write` is not this: it extracts
and reports, so using one as a pre-check bills the model twice for one document.

**An ingest within a day of a check writes the bytes that check verified**, and says so.
A check indexes what it fetched (`~/.thalamus/index/fetched.jsonl`, beside the archive
it indexes), and a later ingest of the same address reads them back rather than asking
again. The saved request is the smaller half: the gap between checking a source and
writing it is where a document can change, so re-requesting can write something other
than what was confirmed. Past a day the address is asked again, because a URL is not a
document; `--refetch` asks again inside the window. The allowlist gate re-runs on reused
bytes against the manifest as it stands *now* — the index supplies bytes, never
permission.

A batch is accepted per claim. A claim whose kind only misspells a declared one — wrong
namespace, plural, case — is repaired; one that names something the scope's manifest
does not declare leaves the batch and the rest is written. Every rejection is printed
and retained in `~/.thalamus/logs/rejected-claims.jsonl` against the document's content
hash, because the extraction is paid for either way.

`arxiv.org/abs/<id>` is refused before anything is fetched: the abstract page extracts
into abstract-level claims that read exactly like paper-level ones, so the failure
would be silent. Feed `arxiv.org/html/<id>` where a rendering exists, or
`arxiv.org/pdf/<id>`, which always does.

A local path bypasses the allowlist, because hand-feeding is itself the curation
decision. Prefer a URL where one works: a hand-fed file archives your conversion rather
than the document, and its `Source.origin` is a path on one machine rather than a
citable address.

## Inspecting the graph

```bash
thalamus schema                    # the session graph JSON schema
thalamus contract check            # audit the live graph against the federation contract
                                   #   violations exit 1; advisories print and do not
thalamus contract check --transcripts  # Claude Code transcripts against what distillation
                                   #   assumes of their format; any finding exits 1
thalamus pulse                     # live telemetry dashboard over the eval loop (thalamus-measure)
thalamus graph up|stop|ps          # the graph server, from the compose file the package ships
thalamus snapshot                  # flush the in-memory graph to disk now
```

Claude Code's transcript format is undocumented, and the readers that distil it skip
whatever they do not recognise, so a release that changes it makes sessions distil
thinner or credits the operator with text the harness wrote, and nothing fails.
`contract check --transcripts` checks every transcript under `~/.claude/projects`, and
every session the archive holds twice, against the rules in
`harness/transcript_format.py`: each rule is one thing a reader depends on, and a record
the readers take for the operator's words is checked for any discriminator outside the
set measured as meaning that.<!-- (A0230, cites-as-live) -->
Every Claude Code session `extract` distils is checked against the same rules as it is
distilled; a finding is printed to stderr and appended to
`~/.thalamus/logs/transcript-format.log`, and the distillation goes
on.<!-- (A0231, cites-as-live) -->
A finding is a decision to make: what the changed field means, and whether the reader or
the rule's measured set is what changes.

## Running experts

```bash
thalamus pin <scope>               # launch a session pinned to an expert scope
thalamus spawn <scope>             # one on-demand pinned tmux window (thalamus-console)
thalamus console                   # drive pinned sessions from a browser or phone;
                                   #   creates its tmux session if missing (thalamus-console)
thalamus quick ask <scope> "<q>"   # consult a live expert by forking its own session
thalamus quick targets             # which experts are forkable, and how warm each is
thalamus quick delta               # what a fork contributed back
```

Presets name the settings a manifest selects per dimension: `cost` (model class and
effort) and `budget` (turn, tool-call, session-token, subagent-token and tool-output caps); `inherit` is built in.

```bash
thalamus preset list                                       # presets, settings, who selects them
thalamus preset set cost deep model_class=frontier effort=max
thalamus preset set budget short max_turns=30 max_tool_calls=60 max_tokens=2000000 max_subagent_tokens=500000
thalamus preset remove cost deep                           # refused while a manifest selects it
```

Each manifest's `reports_to` places its scope in one tree under `main`.

```bash
thalamus reporting                 # the tree, main first, each scope under its superior
thalamus reporting --json          # each scope's superior and each scope's direct reports
```

A broken chain exits 1 and names the manifest to fix.<!-- (A0260, cites-as-live) -->

### Rooms

A room is a private set of live sessions whose members see and message only each other.
Rooms, `--room` and these commands come from the `thalamus-console` plugin.

```bash
thalamus room create <name>        # create a room's config directory
thalamus room list                 # every room that has a config dir
thalamus room show <name>          # what one room's config dir holds
thalamus dispatch <room> "<msg>"   # deliver to live room members; refuses on `waiting`
```

### Ceremonies

An append-only ledger of occasions, written at the start so an aborted occasion still
leaves a row. From the `thalamus-console` plugin.

```bash
thalamus ceremony start|end|skip   # an occasion, its close, its non-occurrence
thalamus ceremony mint|revise      # a deliverable_id, and the revisions under it
thalamus ceremony assign           # deal deliverables to arms from a seed, before the run
thalamus ceremony commit|resolve   # bind and settle an assignment
thalamus ceremony show|audit       # the ledger, and its obligations checked against it
thalamus ceremony ack              # acknowledge a delivery
```

## Threads

Threads are minted only by distillation. An agent may propose a close; you approve it.
Threads an autonomous run opened wait outside your queue until you promote one.

```bash
thalamus thread propose <id>       # an agent's whole reach: propose a close
thalamus thread pending            # proposals awaiting you
thalamus thread approve <id>       # close it
thalamus thread reject <id>        # decline the proposed close
thalamus thread audit              # the close ledger
thalamus thread autonomous --scope <s>       # autonomous runs' threads awaiting promotion
thalamus thread promote <id> --scope <s>     # move one into your queue; its tier is unchanged
```

## Preflight

The `preflight.sh` hook runs this at each session's first tool call, and `session-start.sh`
runs it at an attended session's start with `--phase session-start`, which skips the tool
surface; run it by hand to see what it found:

```bash
thalamus preflight --session-id <id> --session-type attended|autonomous \
  [--phase session-start|first-tool-call] [--transcript <path>] [--scope <s>] \
  [--project-dir <dir>]
```

It exits 1 when the preflight failed. A launcher shapes what an autonomous run is held
to with three variables:

| Variable | Means |
|---|---|
| `THALAMUS_PREFLIGHT_REQUIRES` | Comma-separated MCP server names or tool names the job needs, beyond its scope's own servers |
| `THALAMUS_BUDGET_PRESET` | The budget preset the job promises to run under; the caps in force must equal it |
| `THALAMUS_SETTING_SOURCES` | The settings sources the run loads (`user,project,local`), when `--setting-sources` narrowed them |

A job's start-of-run brief is assembled before its launch and printed as JSON (its
text, the vertex ids it served, and how many items each term found):

```bash
thalamus brief --scope <s> --task "<what the run does>" --about <term> [--about <term>...] \
  [--project <p>] [--room <room>] [--outline]
```

With `--room`, the brief opens with up to three of the scope's earlier sessions in that room
that match the task and terms ([meetings.md](meetings.md#rooms)). With `--outline`, it opens
with a map of what the scope's memory holds, in counts, and which lookup answers what; it
serves no node.

The launcher stores the JSON with the run and passes the text's path in
`THALAMUS_JOB_BRIEF`, which the session-start hook serves as the job's whole context.

## The eval loop

Layer 1 measures what retrieval did, from what the harness already logs — this is the
whole of what `thalamus eval` runs. The core lands and prices the traces (`sync`, `cost`,
`conditioning`); the reports that read them back come from plugins, named beside each.

```bash
thalamus eval sync --write         # land retrieval traces and used-vs-ignored verdicts
thalamus eval report               # per-scope retrieval-utility numbers, priced (thalamus-measure)
thalamus eval uses                 # attribution subgraphs: coverage, depth, stamp, targets (thalamus-measure)
thalamus eval cost                 # session and operation token-cost buckets
thalamus eval pins                 # per-expert routing signal: pinned vs consulted utility (thalamus-measure)
thalamus eval conditioning         # per-firing behavioural join on injected reminders
thalamus eval reflex               # the memory reflex, read by arm: fired, served, used (thalamus-reflex)
thalamus eval withholding          # the randomized-withholding ledger, read as an outcome (thalamus-measure)
thalamus eval gremlin              # gremlin fluency: guard rescue rate, rejection classes (thalamus-measure)
thalamus eval recipes              # smoke-run every stored gremlin recipe, read-only (thalamus-measure)
thalamus eval profile              # gremlin query cost: wall time per traversal shape (thalamus-measure)
```

`eval sync --write` holds `sync.lock` in the tap directory for its whole run. Every
session-end chains one, so after a burst of session-ends the later syncs wait their
turn, printing `waiting for another eval sync to finish` to their log, rather than
writing the same Trace vertices at once, which TinkerGraph does not survive. A dry run
takes no lock.<!-- (A0268, cites-as-live) -->

`eval profile` reads the span tap: every traversal issued through `connect()` and
every `memory_query` is timed at its own seam and aggregated by traversal shape into
`~/.thalamus/profiles/`, flushed once per process. The report ranks shapes by total
time and gives each one its call count and p50/p95/max, never a bare mean; it also
states the tap's own measured overhead rather than calling it negligible. Set
`THALAMUS_PROFILE=0` to stop recording.

Two flags switch it from wall time to the server's own per-step metrics, via
TinkerPop's `profile()`:

```bash
thalamus eval profile --query "g.V().hasLabel('Trace').outE('RETURNS')..."
thalamus eval profile --corpus     # every gremlin-lang recipe the skills store
```

Those milliseconds are read against each other and never against a span-ledger
figure — profiling impedes the traversal it measures, which is why it is on demand
only. Element counts sit beside the durations because the counts are the half of a
reading that transfers off this machine. Nothing here gates: with one machine and
small n, a regression threshold would be a false-alarm generator.

Layer 2 — counterfactual campaigns that ask whether retrieval mattered (the task
battery, the graded oracle, arms, corpora, calibration, the gold label set, rakes) —
and the room-manipulation and diagram-legibility checks live in the private
`thalamus-eval` companion repo, run via its own `thalamus-eval` CLI (`rooms`,
`legibility`, `randomize`, `rakes`, `rake-audit`, `gold`, `tasks`, `corpus`, `rescore`,
`oracle`, `run`, `calibration`). They moved out because they run research campaigns and
produce findings that inform future versions, not live-serving behavior.

`eval withholding` is the one outcome measure here that rests on a real randomization
rather than on a judge. With `THALAMUS_WITHHOLD` set, `memory_recall` suppresses each
offered node independently at the policy rate and logs the draw; the command asks
whether a suppressed node comes back — is re-surfaced by a later retrieval in the same
session — against the kept nodes of the same event as its control. Kept and withheld
came out of one offered set against one query, so under the null they recur alike, and
the test is an exact within-event permutation with the event's withheld count held
fixed. Three design predicates decide eligibility, none of them a function of the
outcome: the offered set must be larger than one (a singleton offer's realized
withholding probability is 0, not the nominal rate, because the policy never withholds
everything), both arms must be non-empty, and the session must hold a later retrieval.

The offered list comes from `~/.thalamus/policy/*.jsonl`, joined to the Trace by
`policy_seed`. It is not reconstructible from the graph: `eval sync` lands
`offered_count` and drops the ids, and a trace's `RETURNS` edges are a *superset* of
what the draw covered, because a rendered response is assembled from more retrieval
than the one call the policy sees.

What it measures is the ranker re-surfacing a node, which is evidence the session
returned to that ground — not evidence anyone noticed a gap. The report prints the
effect the design could have detected at 80% power beside the p-value, so a null
arrives with a magnitude attached.

A null on this measure has a falsifier that has not been run. Recurrence needs the
same node **id** back, which needs a later query whose terms match it — so a session
that closes a gap by asking in different words scores as a miss in both arms, and the
measure would read null whether or not withholding mattered. Settling it means scoring
the withheld node's *text* against later retrievals instead of its id.

`eval reflex` reads the **memory reflex** — retrieval the harness initiates rather
than the agent. The `reflex.sh` hook (matcher `Bash`, on both `PostToolUse` and
`PostToolUseFailure`) fires when a command's output reads as a failure — a pytest
`FAILED` line, a traceback, `command not found`, an exception line, or a call the
harness interrupted — and hands the output to `thalamus reflex`, which extracts
identifiers from it and recalls against them in the session's pinned scope. Claude Code
sends a command that exits 0 to the first event and one that exits non-zero to the
second. The exit status only picks the event: on both, the reflex fires when the output
contains a failure line or the call was interrupted. A non-zero exit with ordinary
output, such as `grep` finding no match, does not fire; a `pytest … | tail` that exits
0 but prints `FAILED` does.<!-- (A0165, cites-as-live) -->

Each firing records the event that ran it, and the report splits qualifying and served
firings by event: `PostToolUse (exit 0)`, `PostToolUseFailure (non-zero exit)`, and
`unrecorded` for rows written before the event was recorded. Those came from
`PostToolUse` alone, when the reflex was wired on no other event, so they count only
failures whose exit status a pipe or wrapper swallowed.<!-- (A0166, cites-as-live) -->

A Bash call the failure test passes over, on either event, is **shadow-logged**: the
hook starts `thalamus reflex --shadow` detached and returns at once, and it writes one
row to `~/.thalamus/reflex/shadow/<session>.jsonl` with the anchors the output would
have given, how many this agent's live firings have not already spent, and whether that
clears the two-new-anchor gate a firing needs before it queries. Nothing is retrieved or
injected. The report lists the shadowed calls per event as calls / with anchors / would
have queried: the size of the population the failure trigger excludes, and how much of
it a success trigger would have sent to the graph.<!-- (A0167, cites-as-live) -->

What the agent receives is a digest labelled as unsolicited: one line per record —
a short handle such as `R3.1`, its kind, tier stamp, date, its own first sentence, and
the identifiers it matched — and the path of a pointer file,
`~/.thalamus/reflex/pointers/<session>/R<n>.md`, holding the records verbatim with their
vertex ids and the handle each was shown under. Nothing is paraphrased: the records are
the reader's own rendering. The digest is sized in characters, under 4,000 however many
records the recall returned, so it never reaches Claude Code's 10,000-character line
past which a hook's output reaches the agent as a 2,000-character preview; a record that
does not fit is counted in the digest and kept in the file.<!-- (A0157, cites-as-live) -->

Three controls bound the cost. The same anchors do not refire for the same agent in
the same session, so a rerun of a failing test is silent; a session has a
24,000-character ceiling on the digests the reflex may inject over its life, refused
with the arithmetic when crossed; and an empty answer is the ordinary one, since nothing
is served unless at least two unseen anchors match. Every qualifying failure is written
to `~/.thalamus/reflex/sessions/<session>.jsonl` with its outcome — served, empty,
deduped, refused, no anchors, or queued for the agentic plan — and the plan it ran, and
every firing that retrieved is one line in the trace tap under its plan's `tool_name`,
`reflex_lexical`, `reflex_propagation` or `reflex_agentic`, priced by `eval sync` like
any other retrieval:
its response is the pointer file, so the vertex ids are read from it, its injected
characters are the digest's, and it carries the handle map. A read of a pointer file —
by `Read`, `Grep` or a shell command naming its path — is recorded by
`reflex-pointer-tap.sh` (`PostToolUse` and `PostToolUseFailure`, all tools) as a `reflex_pointer_open` line; the
same hook is the agentic plan's carrier.

The report splits by arm. The ledger half needs no graph: qualifying failures, outcomes,
the outcomes of each plan over the firings that took one, served-per-failure, what each
arm did per firing — calls, nodes returned, milliseconds, records served and, for
propagation, how many of them the spread reached — injected characters per session, how
many served records were
phrased as instructions (quoted verbatim and named as records, never dropped), how many
digests crossed the spill line, and how many served pointer files the agent opened — a
secondary signal, since an open says the agent looked, not that the record changed
what it did. The verdict half reads the landed traces and reports two used-rates side by
side: the lexical verdict, which carries ~4 points of discrimination over a ~59-point
chance floor and is read as delivery, and the citation verdict — a vertex id, or the
handle the digest showed for it, in the agent's later output — which is the unfakeable
form and the primary use signal.

The reflex's retrieval runs through a compiler (`harness/retrieval.py`): a planner
names a tool of the retrieval vocabulary and its arguments, and the compiler checks
both, supplies the scope itself, resolves the handles it showed the planner back to
vertex ids — a planner can name no node it was not shown — and by default caps each
job at 12 calls, 40 distinct nodes, 8,000 characters of rows and 30 seconds, refusing
the call that would cross one.<!-- (A0172, cites-as-live) --> Each firing runs one of
three plans as one such job. A firing past the checks that need no graph takes the next
slot of its session's blocks, each block holding the three plans once in an order drawn
from the session id, so a session's firings split between them to within
one.<!-- (A0180, cites-as-live) --> *Word match* is `recall()` over the anchors.
*Propagation* serves what word match would, then at most three records a two-hop spread
from those hits over the graph's relations reached, strongest first, each on a line
ending `via <relation> from <handle>`; a reached record that does not fit the digest is
not served, and is not in the pointer file.<!-- (A0177, cites-as-live) --> The spread
is a truncated Personalized PageRank from the hits: each node passes half its
activation on, split evenly across the relations that reached anything from it and then
across each relation's neighbours, every hit is expanded on the first hop and the three
strongest new nodes on the second. Its job runs under wider caps than the default,
since its rows reach no model: 49 calls, every node they can return, and 8 seconds. On
six replayed firings it added 0.25–0.55 s to the 2–3 s word match took. Each trace
carries the calls, nodes and milliseconds its plan used, and propagation's its hops too.

*Agentic* is a model driving the vocabulary, on one of two channels. By default it is
Haiku, as one `claude -p` per job on the operator's own Claude Code login, with the
vocabulary served to it as an MCP server (`thalamus reflex --job-tools`) that relays
each call back to the worker holding the job; with `THALAMUS_REFLEX_CHANNEL=local` it is
the local model (`THALAMUS_LOCAL_MODEL`, served by ollama) through `/api/chat` tool
calls. `THALAMUS_REFLEX_MODEL` names any other model the channel's CLI
takes.<!-- (A0222, cites-as-live) --> The
`claude -p` loads the operator's settings, model aliases, MCP servers, hooks and
permission mode as any other would, with four things fixed: `THALAMUS_SANDBOX` in its
environment, so every Thalamus hook it fires declines and the job is neither distilled
nor fires the reflex; `--no-session-persistence`, so it leaves no transcript; the
vocabulary allowed by name; and Bash, Edit, Write, NotebookEdit, WebFetch and WebSearch
denied, because it runs in the agent's working directory beside the agent — it may read
files there, and neither change them nor bring fetched pages into a
note.<!-- (A0223, cites-as-live) --> It is handed
the firing's anchors
and an excerpt of the session — the user's prompts, the agent's prose and tool calls,
and the failing result, with every other tool result reduced to a label naming its
tool — and every call it makes carries a statement of what it still needs, logged with
the call. It ends by naming the handles it keeps, at most five, or none; a loop the caps
end instead serves what its calls returned. With `THALAMUS_REFLEX_ADMISSION=pointwise`
in the environment the worker inherits (the `env` block of `~/.claude/settings.json`),
on the local channel — the claude channel records such a job as an error — that list
only ranks: what is served is decided one record at a time, by a separate call
per row the model was shown that sees the failure, the excerpt and that row and answers
keep or drop. The named rows are judged first, in the model's order, then the rest in
the order they were shown, until five are kept; a loop the turn cap ends is judged the
same way, and one the clock ends serves what was admitted by then, or what its calls
returned if admission had not begun.<!-- (A0218, cites-as-live) --> The named list and
every verdict are in the trace's stop log. It is off by default: on a replay of 20 real
jobs the per-row judge on `ghoul-qwen3:8b-q6_K` kept about two rows in three and served
more unrelated records than the named list did. The hook does not wait for it: the firing is
queued under `~/.thalamus/reflex/queue/<session>/<agent>/`, where a trigger arriving
while a job waits joins it, and the hook starts `thalamus reflex --work` detached. On
the local channel a worker holds a global lock, so jobs run oldest first, one at a time,
and a trigger that finds the lock held starts none; on the claude channel every trigger
starts a worker and jobs run side by side, never two for one agent at
once.<!-- (A0222, cites-as-live) --> The worker
leaves each digest ready; `reflex-pointer-tap.sh` delivers it on that agent's next
tool call, whether it succeeded or failed, and the trace line is written then, timestamped at delivery and
carrying the number of tool calls the agent made after the failure, and the digest's
characters are charged to the session's budget at that point.<!-- (A0191, cites-as-live) -->
A job whose session is no longer live makes no model call, one that runs past 120
seconds is recorded as a timeout rather than an empty answer, and every job that is
not delivered is recorded in `~/.thalamus/reflex/jobs/<month>.jsonl` with the reason:
empty, timeout, died, session_end, budget, undelivered or
error. Every row, and every agentic trace, names the channel and model that ran the job,
and a claude-channel trace carries the run's turns, API time, tokens and the vendor's
cost estimate.<!-- (A0182, cites-as-live) --> `eval reflex` reports those outcomes beside the
plans, with the delivery depth and the wait from trigger to claim.

The agentic plan's `stop` call also carries a **note**: one to three sentences, written
by the model from the records it kept, on what they establish about the failure. It is
the only model-written text the reflex can deliver, so it is checked first: at most 500
characters, every sentence citing a handle, every cited handle one the digest serves,
nothing phrased as an instruction. A note that fails is not delivered and the records go
out without it. A note that passes is shown in the digest or withheld from it, split in
balanced blocks within the session, so the note's effect is read over the same kind of
records rather than confounded with which records were kept; the note's text, check and
arm are in the trace either way.<!-- (A0217, cites-as-live) --> `eval reflex` counts
delivered notes by check and by arm, and reads the verdicts on agentic traces separately
as `reflex_agentic (note shown)` and `(note withheld)`.

`eval vocabulary` measures what those caps are set against: it replays the newest real
anchor sets from the reflex ledger and the shadow log (`--limit`, default 40) through
every tool — every kind searched, every relation walked from the top node of each — and
reports per call the rows, characters and milliseconds each tool returned, and per
anchor set the totals of the whole sweep, which no planner should reach.

`eval report` gives the used-vs-ignored rate one ranker window at a time and refuses to
pool across a dial change, because a rate averaged over two settings measures neither.
Each window's interval resamples **sessions** rather than verdicts — verdicts inside one
session share an output window, a topic and an operator — so a window with fewer than
two sessions gets no interval rather than a narrow one.

It reports no null. The permutation null re-judges each retrieval against an
uncorrelated session's output, which needs the transcript archive rather than the graph,
so it belongs to `thalamus-eval calibration`. Measured there on 2026-08-29 it was 69.2%
(v3), 76.5% (v1) and 72.1% (v2) — high enough that a used rate is read as its distance
above that window's null, never as a rate on its own.

`eval uses` reads the other attribution record — the `USES` edges a distillation writes
for what a claim reasoned with — and reports four things it will not pool into one. How
many sessions that were offered handles cited any (the offered denominator is sessions
with a landed Trace returning a Claim or Chunk, a proxy for the digest's own offer list,
which is read from the trace tap and capped at 120).<!-- (A0145, cites-as-live) -->
Whether attribution *compounds*: a graph whose longest chain is one hop is a citation
log, not lineage. The `verified` stamp, split by role, because `served-by-trace/1`
speaks about `role: reason` and cannot apply to a rejected alternative that the same
extraction minted.<!-- (A0146, cites-as-live) -->
And what gets cited — Claim or Chunk, own scope or another scope's knowledge.

`--scope` narrows the *root* of a subgraph and never its reach, since an edge from a
`main` claim into a literature claim is main's attribution; filtering on the target's
scope would hide exactly the cross-scope citations the edge is allowed to
make.<!-- (A0144, cites-as-live) -->
On a lifetime window the coverage denominator holds sessions that ran before the edge
existed, so the report names the earliest citing session and points at `--since`.

None of it is a utility claim. A cited node is one the model named, which is weaker
evidence than an ablation and stronger than the lexical overlap `eval report` scores.

## Repository analysis

From the `thalamus-arch` plugin. Installed without thalamus, the same subcommands are
`thalamus-arch scan`, `thalamus-arch rules` and so on.

```bash
thalamus arch scan                 # measure the tree; --write updates the model file
thalamus arch scan --check         # exit 1 if the committed model is stale
thalamus arch show                 # the declared model and the last scan's numbers
thalamus arch diff <commit-ish>    # re-scan both sides and compare
thalamus arch rules                # measured edges against the declared layers
thalamus arch rules --gate         # exit nonzero on an edge the model does not accept
thalamus arch dead                 # definitions nothing outside tests/ refers to
thalamus arch refs                 # names a comment points at that the tree no longer holds
thalamus arch refs --limits        # what the recognizer did not consume, and what it declined to judge
```

`refs` reports and never gates: it has no `--gate` flag, because its precision has
not been measured and a checker that acts on an unmeasured precision leaves no
record of the calls it got wrong. A name the surrounding sentence asserts the
*absence* of is not a finding — those are listed under `--limits` so the
suppression can be audited — and backticked dotted names and bare `.json`/`.yaml`
names are counted but never judged, since their referents are as often a graph
property or another program's file as they are ours.

All six measure the git repository holding the working directory, from its top — the
model they read (`arch/model.yaml`) belongs to a repository, not to whichever of its
directories you are standing in.<!-- (A0237, cites-as-live) -->
`--repo <path>` points them at another tree.

`thalamus growth` is the core's: what the memory store accumulates, with the
unreferenced stock reported before the rate. It reads the graph and writes nothing.

### The gates

`rules`, `scan --check` and `dead` run in CI on every pull request and every push to master. The three of them exist
because the instrument they wrap had no trigger: `arch/model.yaml` reached 25 commits
past the code it claimed to measure, and nothing said so.

`--gate` adds a verdict without filtering the report — every violation still prints,
accepted or not, because an architect reading `rules` wants the design's real shape and
not the subset that is still news. Exit codes follow `tests/qe/run.py`:

| code | meaning |
|------|---------|
| 0 | clean, or exactly what `arch/model.yaml`'s `accepted` list declares |
| 1 | a violation, unplaced module or dead end the model does not accept |
| 2 | an `accepted` entry that no longer happens — delete it |

Exit 2 is the half that keeps the exception list honest. An entry that has stopped
firing is not a pass; left in place it goes on describing a design that moved. Every
`accepted` entry carries a required `reason`, because a list whose entries do not say
why is a list that only grows.

`scan --check` compares a fresh scan against the committed file rather than against a
recorded commit stamp: a stamp says which tree was measured and not whether the numbers
beside it are still true.

`diff` takes a commit-ish, not a stored scan, and re-scans both sides under one
policy: reading the other commit's recorded number would compare a measurement
against a report. `growth` leads with unreferenced stock because a trend statistic
scores a flat 894 MB of stranded worktrees as healthy.

A scan reads three declared channels, each with its own policy block and digest in
`arch/model.yaml`. `extractor` walks Python imports. `routes` matches client request
literals against the routes a server defines, which is how the console's browser
surface enters the graph at all — it reaches the server over HTTP, so no import
relation exists to extract. The route channel is off unless the model file enables
it; turning it on forks the scan key, because a propagation cost measured with those
edges is not comparable to one measured without them.

`deadends` is the third, and it measures definitions rather than edges, which is why it
carries its own digest and stays out of the scan key: it changes no number that key
names. Its `reference_extensions` list is what stops it accusing live code — the hook
scripts under `harness/hooks/` embed Python heredocs that import from the package, so a
symbol whose only caller is `role-guard.sh` is reached, not dead. Those blocks are
parsed as Python and walked by the same reference pass the `.py` files get; a text match
would not do, because `role-guard.sh` has real calls to `denies` inside its heredocs
and the word `denies` in its shell comments, and only the first is a caller.

The census states its own reach limits as findings rather than dropping them: a
`getattr()` with a computed name, a name that appears in a string, a star re-export and
an unparsed file can each hide a caller, and each is reported beside the findings it
could refute. What it reports is that no reference was found outside the test roots —
never that a symbol is unused, which is a verdict a static census is not entitled to.

## Maintenance

One-shot repairs against a graph that already has history in it. **None of them is
listed in `thalamus --help`** — a graph that has just been created can never need one,
so listing them puts six commands in front of a first-time reader before the ones they
came for. Each still answers `--help`, and each is a dry run unless `--write` is
passed.

```bash
thalamus backfill-chunks           # co-index already-ingested documents as Chunk vertices (thalamus-ingest)
thalamus audit-artifacts           # measure how fragmented Artifact identity is (read-only)
thalamus repair-projects           # re-anchor project values that named a directory, not a repo
thalamus derive-artifact-paths     # project Artifact identifiers onto (repo, path)
thalamus retire-scans              # remove graph records of architecture scans
thalamus retire-sources <vid>...   # remove named Sources and what rests only on them
thalamus repair-claim-addresses    # move Claims back to the address their content produces
```

`retire-sources` takes Source vertex ids and refuses any id that is not one. A Claim
or Chunk goes with them only when every `DERIVED_FROM` edge it has lands on a retiring
Source, and an Entity only when every vertex adjacent to it is going, so a statement
another document also supports, or a concept another claim mentions, stays. The dry
run counts the edges that surviving vertices lose (a Trace's `RETURNS`, a
consultation's citation) by label, because that history goes with the
vertex.<!-- (A0173, cites-as-live) -->
Archived bytes are not touched.

`repair-claim-addresses` is the repair half of `contract check`'s content-address
audit, and it treats the audit's two groups differently. A stale duplicate — one whose
twin at the recomputed id holds the `CONTAINS` — has its edges moved to the twin before
it is dropped, so the record that retrieval or a consultation ever surfaced that
content survives the vertex. A vertex with no twin is the live record at a wrong
address: it is re-minted at the correct id with every edge moved, never renamed in
place, which is the rewrite that produces this class.

Where the far endpoint already holds the same edge to the destination, the move
**collapses**: one trace returned the same claim twice under two ids, and its fan-out
was counted as two. The dry run prints those separately, because merging them changes
a number the eval loop has already reported.

## The MCP server

```bash
thalamus-mcp                       # run the MCP server (normally launched by your editor)
```

`thalamus init` registers it at **user** scope for every harness, so it is available
in every directory. The registration carries no scope: `main` is the default for a
plainly launched process, and a pinned session takes its scope from the agent that
launched it. Baking a scope into the user-scope config would pin every session on the
box to one expert.

### Tools

| Tool | Input | Purpose |
|---|---|---|
| `memory_open_threads` | `project`, `limit`, `topic`, `autonomous` | Active continuation points — **the entrypoint**. Pass `topic`; a bare call returns one page of many. `autonomous=true` lists the threads autonomous runs opened that are awaiting promotion |
| `memory_recall` | `query`, `limit` | Keyword search across session memories |
| `memory_recall_by_artifact` | `identifier`, `limit` | Sessions that touched a file, class or dependency, under any spelling of its name — an absolute path answers for the repo-relative one and back |
| `memory_recall_by_project` | `project`, `limit` | Recent sessions for a project |
| `memory_recall_recent` | `limit` | Most recent sessions |
| `memory_open_problems` | `project`, `limit` | Problems with no recorded solution, recurrence-ranked |
| `memory_thread` | `thread_id` | Full context on one thread |
| `memory_search_kind` | `query`, `kind`, `limit` | Keyword search over one kind of node — `session`, `decision`, `problem`, `solution`, `thread`, `chunk` or `external` — as one row per node; a compound identifier that matches nothing whole is searched as its parts<!-- (A0207, cites-as-live) --> |
| `memory_expand` | `node`, `relation`, `limit` | One hop from a node over `same_file`, `same_entity`, `same_episode`, `resolved_by`, `uses` or `threads` |
| `memory_session_claims` | `session`, `kinds`, `limit` | A session's decisions, problems and solutions |
| `memory_source_chunks` | `node`, `limit` | The verbatim passages behind a knowledge claim, or either side of a passage |
| `memory_resolve` | `node` | One node in full by its vertex id; nothing for an id the scope may not read |
| `memory_query` | `query` | One read-only Gremlin traversal; outside `main`, confined to what the scope may read<!-- (A0242, cites-as-live) --> |
| `memory_consultations` | `limit` | This expert's own answered consultations |
| `memory_exchanges` | `query`, `limit`, `read_ticket` | Consultations this scope asked or answered, by topic |
| `consult_request` | `expert`, `question` | Mint a consultation ticket — this *is* opening the exchange record |
| `consult_answer` | `ticket`, `answer` | Close a consultation; citations validated, ticket burned |

Recall tools also accept a `ticket` argument: under a consultation ticket they search
the consulted expert's memory instead of the session's own scope.

**No tool accepts a scope argument.** The server decides what the session can see.

The five tools above `memory_query` are the retrieval vocabulary
(`substrate/vocabulary.py`) — the same primitives the memory reflex's compiler lets a
planner compose. They return rows (`node · kind · tier · date · first sentence`)
rather than renderings, and walk from any vertex id another result printed. A walk
through a file or an entity reaches nodes of every scope, so what comes back is
filtered, not only where the walk starts: a session, a thread or a session-held claim
only from the session's own scope, a knowledge claim or passage from it or from the
expert subgraphs the server grants.<!-- (A0171, cites-as-live) -->

## Environment

| Variable | Effect |
|---|---|
| `THALAMUS_SCOPE` | The session's pin. Read once at server startup |
| `THALAMUS_ROOM` | The room the session is in, read once at server startup: `memory_recall` puts up to two of the scope's earlier sessions from it ahead of its results, and `memory_query`'s description names it ([meetings.md](meetings.md#rooms)) |
| `THALAMUS_ROOM_RECALL` | `off` keeps `memory_recall` from putting the room's sessions first, and leaves the room's other effects in place |
| `THALAMUS_CONFIG_DIR` | Where `experts/` and `mcp/` are read from, instead of the checkout's `config/` (or `~/.thalamus/config` for an installed wheel). The eval battery in the companion repo reads its own `tasks/` from the same variable |
| `THALAMUS_GRAPH_URL` | The Gremlin endpoint, read by `status`, `init`, `init --check` and the MCP server. **Every other command ignores it** and takes `--url`, defaulting to `ws://localhost:8182/gremlin` — so setting this and running `ingest` or `extract` still writes to localhost ([#60](https://github.com/Ybx-jp/thalamus/issues/60)) |
| `THALAMUS_ARCHIVE_DIR` | Where retained transcripts and their indexes live, instead of `~/.thalamus/archive`. The index follows the archive; it has no override of its own |
| `THALAMUS_LOG_LEVEL` | Log level for the MCP server process (`thalamus-mcp`), default `WARNING`. Set it to `INFO` or `DEBUG` when a recall is returning something you cannot explain |
| `THALAMUS_TMUX_SOCKET` | The tmux server the console's `roster`, `spawn` and `dispatch` address (`tmux -L …`), default `thalamus`. Two checkouts on one box get separate control planes by setting it differently |
| `THALAMUS_WITHHOLD` | The per-node suppression rate `memory_recall` applies, read at each call. Absent or unparseable means off, and an unrandomized session logs nothing — so the intervention leaves no trace when it is not running. Every draw appends to `~/.thalamus/policy/`; `thalamus eval withholding` reads them |
| `THALAMUS_REFLEX_CHANNEL` | Which model serves the reflex agentic plan, read by the trigger and the worker: `claude` (the default) runs each job as one `claude -p` and jobs run side by side; `local` runs them one at a time on the local model. Any other value records every queued job as an error naming it |
| `THALAMUS_REFLEX_MODEL` | The model the agentic plan asks its channel for, passed through unchecked; default `haiku` on `claude`, `THALAMUS_LOCAL_MODEL` on `local` |
| `THALAMUS_REFLEX_ADMISSION` | `pointwise` turns on the reflex agentic plan's per-record admission on the local channel, read by the worker at each job; any other value, or none, serves the plan's own keep list (see *Agentic* above) |
