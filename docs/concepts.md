# Concepts

What the pieces are and why they are shaped that way. Read this once and the CLI
stops looking like a pile of verbs.

## The shape of the thing

```
                       ┌──────────────────────────────┐
                       │      MAIN SCOPE              │
                       │  dense, connective: working  │
                       │  memory, audit, provenance   │
                       │  chains, contradictions      │
                       └──────────▲───────────────────┘
                                  │ references by ID (never copies)
        ┌─────────────────────────┼─────────────────────────┐
┌───────┴────────┐       ┌────────┴───────┐        ┌────────┴───────┐
│ EXPERT: domain │       │ EXPERT: domain │        │ EXPERT: domain │
│ subgraph +     │  ...  │ subgraph +     │  ...   │ subgraph +     │
│ episodic memory│       │ episodic memory│        │ episodic memory│
└───────▲────────┘       └────────▲───────┘        └────────▲───────┘
        │      FEDERATION CONTRACT (schema + permissions +  │
        │      trust boundary — every edge above crosses it)│
        └───────────────┬─────────────────┬─────────────────┘
                 ┌──────┴──────┐   ┌──────┴───────┐
                 │  INGESTION  │   │   HARNESS    │
                 │  (curated   │   │ (MCP, hooks, │
                 │   feeds)    │   │   skills)    │
                 └─────────────┘   └──────────────┘
```

## Scope

A **scope** is which expert a piece of memory belongs to. Every node carries one except
`Artifact` and `Agent`, which are global on purpose.<!-- (A0049, cites-as-live) -->

`main` is the default — the connective plane where your ordinary work
lands.<!-- (A0002, cites-as-live) -->
It is dense and highly linked, and it references expert nodes by ID rather than copying
them, so there is exactly one home for any given fact.

Scope is not the same thing as **project**. Scope is *which expert*; project is *which
repo*. They are orthogonal, and a node carries both.<!-- (A0003, cites-as-live) -->

## Experts

An expert is a scope with a curated domain graph plus its own episodic memory. It is
declared by one YAML manifest in `config/experts/` and nothing else — write the file and
the expert exists, with no code to register and no glue to
update.<!-- (A0004, cites-as-live) -->

```yaml
scope: literature
role: Technical literature expert
domain: |
  What this scope is for, in prose. This text becomes the pinned session's
  system prompt, so write it for the agent that will be living inside it.
```

A manifest can also declare:

- **`write_boundary`** — where a scope is defined by what it must *not* produce. A
  PreToolUse hook enforces it against the file-editing tools, so the boundary is
  structural rather than a paragraph the model is asked to respect. The shipped `qe`
  manifest is the worked example: it holds the adversarial suite and is denied `src/`,
  because a scope that can repair the implementation it asserts against is not
  independent of it. `deny_globs` match absolute POSIX paths; optional `allow_globs` are
  evaluated first and provide narrow exceptions for artifact trees whose file extensions
  would otherwise trip a broad language deny.<!-- (A0005, cites-as-live) -->
  `write_roots` bounds by place instead of by pattern, and the other way round: the
  scope writes beneath the directories it lists and nowhere
  else.<!-- (A0295, cites-as-live) -->
  It is also the one write rule that binds the shell. A scope declaring it has its
  `Bash` and `Monitor` commands rewritten to run under `harness/confine.py`, where the
  kernel (Landlock) refuses a write outside the roots to the command and to every
  process it starts, a script the scope wrote included, and a Unix stream socket — the
  way into tmux, Docker or an SSH agent — is refused too, whether the command asks with
  `socket`, with io_uring or through a 32-bit entry point.<!-- (A0355, cites-as-live) -->
  The rewrite is per call, so a subagent of another scope in the same session runs
  under its own boundary; it rests on Claude Code running the command a PreToolUse
  hook returns.<!-- (A0298, cites-as-live) -->
  Claude Code checks permission rules against the rewritten command, so a `Bash(...)`
  allow rule written for the original does not match a confined
  call.<!-- (A0296, cites-as-live) -->
  The `designer` manifest is the example — it writes scripts that drive its design
  tool under `/tmp`, and nothing it runs writes into a repository.
- **`credentials`** — what a scope's shell commands authenticate with:
  `strip_env` removes variables by name or pattern, `env` sets a variable from a token
  file, and `hide` makes paths unreadable. `~/.thalamus/credentials/`, where token files
  live, is hidden from every confined command, so no scope reads another's token. A
  token minted for one scope's job, from any issuer, replaces the operator's
  credentials for that scope.<!-- (A0299, cites-as-live) -->
- **`docker`** — the containers a write-confined scope's shell may reach, and the
  actions granted on them (`read`, `exec`, `restart`). The Docker socket itself stays
  out of reach — it would undo the confinement with one `docker run -v /:/host` — so
  each confined command gets its own gate on a loopback port, started outside the
  confinement, and `DOCKER_HOST` points at it. The gate forwards a call only when its
  action is granted and the container it names, resolved by the daemon, matches the
  manifest's patterns; create, run, build, volumes and images are never
  forwarded.<!-- (A0356, cites-as-live) -->
- **`spawn`** — the scopes a write-confined scope's shell may open a session for with
  `thalamus spawn`. Spawning writes the derived agent files under `~/.claude/agents/`
  and opens a tmux window, and a confined command can do neither, so each confined
  command gets its own broker on a loopback port, started outside the confinement, and
  `THALAMUS_SPAWN_BROKER` points at it. `thalamus spawn` sends the broker its arguments
  instead of acting; the broker runs the ordinary spawn only for a scope matching the
  manifest's patterns that has a manifest, in a directory that exists, in the roster
  session, with a launchable harness and a plain room name, and refuses every other
  request. The request has no field for a kickoff, a command or a tmux argument, and the
  window opens under the spawned scope's own boundary.<!-- (A0304, cites-as-live) -->
- **`capability_boundary`** — which skills and tools the scope may
  reach.<!-- (A0006, cites-as-live) -->
- **`cost`** — the name of a preset the scope's sessions run on: a model class
  (`light`, `standard`, `strong`, `frontier`) and an effort level. Presets are the
  operator's, defined and named in `presets/cost.yaml` beside `experts/` (`thalamus
  preset set cost <name> model_class=… effort=…`); `inherit`, the default, is built in
  and sets nothing. A manifest naming an undefined preset fails to
  load.<!-- (A0159, cites-as-live) -->
  On Claude Code the preset is written into the generated agent file's `model:` and
  `effort:`, which bind both a `--agent` pin and a subagent spawned by
  name.<!-- (A0158, cites-as-live) -->
  On Codex it is written into the scope's generated profile as `model` and
  `model_reasoning_effort`, so it binds a `--profile` pin; a preset that sets neither
  leaves `~/.codex/config.toml` governing.<!-- (A0162, cites-as-live) -->
  A class whose Codex model the vendor retires renders as the replacement its catalog
  names, or as the nearest model it offers when the catalog drops the slug
  outright;<!-- (A0377, cites-as-live) -->
  `thalamus preset list` shows each class's Codex model against the live
  catalog.<!-- (A0164, cites-as-live) -->
  Cursor sessions do not receive it yet.
- **`budget`** — the name of a preset capping what the scope's sessions may spend,
  defined the same way in `presets/budget.yaml`; `inherit` sets no cap. Five keys, each
  an integer: `max_turns` and `max_tool_calls` per prompt, reset by the next prompt;
  `max_tokens` for the session's total, its subagents' spend included, and
  `max_subagent_tokens` for one subagent's run on its own — Codex counts only the
  session's own spend and caps no subagent;<!-- (A0186, cites-as-live) -->
  `max_tool_output_tokens` for one tool result.
  `budget.sh` counts the first four from the tool hooks. Past any of them the model is
  told to answer now with what is done and what is left, and every further tool call in
  the prompt is denied, so a subagent still returns a reply to its launcher. On Claude
  Code a model that keeps calling tools is stopped after three more denials — the stop
  reason is shown, and the session takes a new prompt. On Codex every further call is
  denied and turns are not counted. A subagent
  spawned as an expert is counted as that expert, on its own count, and is still held
  to its session's total.<!-- (A0179, cites-as-live) -->
  `THALAMUS_MAX_TURNS`, `THALAMUS_MAX_TOOL_CALLS`, `THALAMUS_MAX_TOKENS` and
  `THALAMUS_MAX_SUBAGENT_TOKENS` in the environment override the preset for the process and everything it spawns. The output
  cap rides the pin's launch environment on Claude Code and the scope's profile on
  Codex.<!-- (A0185, cites-as-live) -->
  Cursor sessions are not budgeted.
- **`reports_to`** — the scope this one reports to: `main`, the default, or another
  declared expert, so a large area can be one manager scope with specialists under it.
  Across the roster every chain has to end at `main`; a scope that reports to itself, to
  an undeclared name, or round a loop is refused, naming its manifest, and a chain may be
  any depth.<!-- (A0259, cites-as-live) -->
  `thalamus reporting` prints the tree.
- **`rules`** — rules that bind this scope and every scope under it, at any depth. A
  scope's charter is its `domain` followed by the `rules` of each scope above it and
  its own, top-most first, and every carrier of a charter reads that text: the pinned
  agent file and codex profile, the delegated prompt and the consultation brief. A
  subordinate's own `rules` add to what it inherits, and nothing in a manifest removes
  an inherited rule.<!-- (A0261, cites-as-live) -->
  `thalamus contract check --experts` lists whose rules bind each scope.
- **MCP servers** of its own, in `config/mcp/<scope>.json`, giving a scope tools no
  other scope has.<!-- (A0007, cites-as-live) -->
  `designer` is the worked example.
- **Skills** of its own, in `config/skills/<scope>/<name>/SKILL.md`. They sit outside
  every directory the harness scans, so no other session sees them; a Claude Code
  session pinned to the scope is told each one's name, description and path at
  startup and reads the body when a task calls for it.<!-- (A0170, cites-as-live) -->
  This is the grant that `capability_boundary`'s `deny_skills` cannot express.

A boundary can also run the other way. The config root's `ownership.json` reserves a
tree *for* one scope and denies every other, `main` included — which is the half a
manifest cannot express, since `main` has no manifest to declare it in. This
repository's table has one row, `tests/qe/` for `qe`: qe cannot repair what it
indicts, and nobody else can soften what it asserts.<!-- (A0227, cites-as-live) -->
A config root without the file reserves nothing, which is where an installed wheel
starts.

The two halves are not symmetric in one respect worth knowing. The deny survives a
manifest's removal and the grant does not, so deleting a manifest whose scope owns a
tree leaves that tree unwritable by everyone rather than reserved for
someone.<!-- (A0009, cites-as-live) -->
A test asserts every owning scope still ships a manifest.

This repository's `config/` holds five manifests: `architect`, `designer`,
`eval-methodology`, `literature` and `qe`. An installed wheel ships two examples,
`literature` and `qe`, with `budget` and `cost` presets files, and `thalamus init`
copies them into a config root that holds no manifests, never replacing a file that is
already there.<!-- (A0226, cites-as-live) -->
Point `THALAMUS_CONFIG_DIR` at a directory holding your own
`experts/` to use a different set of experts; the same variable supplies the eval task battery
from `tasks/`.<!-- (A0010, cites-as-live) -->
Without it, a checkout reads its own `config/` and an installed wheel reads
`~/.thalamus/config`.<!-- (A0225, cites-as-live) -->

## Pinning

Routing between experts is not solved with a classifier. It is solved by **pinning**:
one OS process is one immutable scope.<!-- (A0011, cites-as-live) -->

`thalamus pin <scope>` launches an agent session whose environment names the
scope.<!-- (A0012, cites-as-live) -->
The MCP server reads that at startup, and **no tool accepts a scope argument** — the
server decides what the session can see, and a model cannot widen its own view by
asking.<!-- (A0001, cites-as-live) -->
The pin lasts as long as the process, and `thalamus pin` hands the terminal it was run in
to that process. The console, which is optional, runs pinned sessions as tmux windows
instead so one browser can reach all of them ([console.md](console.md)).

A pin is not one property, and the harnesses do not carry all of it. Routing and the
boundary bind on all three.<!-- (A0016, cites-as-live) -->
The **charter** — the scope's own text in the session's context — and its **per-scope
MCP arming** ride a generated artifact, and only two harnesses have somewhere to put it:
Claude Code reads `--agent thalamus-<scope>`, an agent file under
`.claude/agents/`;<!-- (A0017, cites-as-live) -->
codex reads `--profile thalamus-<scope>`, a `$CODEX_HOME/thalamus-<scope>.config.toml`
whose `developer_instructions` is the same text and whose `[mcp_servers.*]` tables are
the same servers.<!-- (A0018, cites-as-live) -->
Cursor has neither, so a pinned Cursor session routes and is bounded and does not think
like the expert. `contract/pinning.py` records this per component with its evidence, so
"pinned" cannot quietly mean more on one harness than
another.<!-- (A0019, cites-as-live) -->

Two things about the codex carrier are worth knowing before relying on it. `--profile`
selects the charter but tells the hooks nothing, so the scope still reaches them through
the argv's `env` prefix — the two are separate carriers that happen to travel
together.<!-- (A0020, cites-as-live) -->
And a `--profile` naming a file that does not exist starts an ordinary session with no
charter, no arming and no error, which is why the profile is written on every launch
rather than assumed to be there.<!-- (A0021, cites-as-live) -->

## The federation contract

One artifact doing three jobs at once:

- **A data schema.** Ten node types, of which five are episodic — `Session`, `Claim`,
  `Thread`, `Source`, `Artifact`, beside `Entity`, `Chunk`, `Exchange`, `Trace` and
  `Agent` — joined by seventeen edge types including `CONTAINS` / `TOUCHES` / `SPAWNS` /
  `BLOCKS` / `CONTINUES` / `RESOLVES` / `SOLVED_BY` / `DERIVED_FROM` /
  `USES`.<!-- (A0022, cites-as-live) -->
  An expert manifest declares the *claim kinds* its scope may write, not new node
  types.<!-- (A0023, cites-as-live) -->
  Declared once in `contract/ontology.py`.
- **A permission system.** What a scope may write, and where.
- **A trust boundary.** Every edge crossing between scopes crosses
  it.<!-- (A0024, cites-as-live) -->

It is enforced at write time, not filtered at read time. Orphans and violations are
rejected when they are written, by the gate every session write goes through
(`conformance.write_session_checked`).<!-- (A0025, cites-as-live) -->
`thalamus contract check` audits the live graph against
it,<!-- (A0026, cites-as-live) -->
and `thalamus validate` checks a pending extraction before it
lands.<!-- (A0027, cites-as-live) -->

The audit runs in **four directions**. Three of them close the loop declared → written →
read. Checking written nodes against the ontology catches a bad
write.<!-- (A0028, cites-as-live) -->
Checking the ontology against what writers produce catches a declaration with nothing
behind it — a node type, kind, edge type or edge property that consumers may plan
against and no code writes.<!-- (A0029, cites-as-live) -->
Checking what writers produce against what readers project catches the opposite gap: a
field written onto every vertex of its label that no read path ever names, so the value
is persisted and no caller can obtain it.<!-- (A0030, cites-as-live) -->

A fourth check stands outside that triangle and needs no second party: a `Claim`'s
vertex id contains a hash of its own `(kind, description)`, so the id is a claim about
the content, and re-hashing the content asks whether the address still
agrees.<!-- (A0031, cites-as-live) -->
It goes stale when an identity formula changes under vertices already written, or when
an identity-bearing property is rewritten in place. The disagreement matters because the
vertex left behind by a re-key keeps the edges it acquired afterwards but not the
`CONTAINS` that moved to its twin — so it is retrievable, and a provenance walk from it
dead-ends with no session.

Findings in the second, third and fourth directions are **advisories**: they are printed
and never fail the check, because absence in one graph — or in one scan — is not proof,
and a rule that can fail forever on history nobody can fix is a rule that gets switched
off.<!-- (A0032, cites-as-live) -->

### Four load-bearing properties

**Claims are one label, discriminated by `kind`.** Decisions, problems and solutions are
claim *subtypes*, not sibling labels.<!-- (A0033, cites-as-live) -->
A decision is an assertion with a rationale from the agent; a literature claim is an
assertion with a citation from a source — same node type, different provenance.
Consumers query `Claim`, so a new expert adding `kind: literature/finding` breaks
nobody. Claim identity is **(kind, normalized description)**, so the same claim reached
in two sessions converges on one node.<!-- (A0034, cites-as-live) -->

**Every node carries provenance** — trust tier, source, ingestion
time.<!-- (A0035, cites-as-live) -->

**`Source` is retained primary evidence** — a transcript, or an ingested paper. Same
node type, different tier.<!-- (A0036, cites-as-live) -->
It is the floor of the provenance chain: `DERIVED_FROM` lands a belief on the evidence
it came from, `TOUCHES` carries the `anchors` that name the exact messages, and
`ANCHORS` puts a literature claim on the passage it
quotes.<!-- (A0037, cites-as-live) -->

**A claim records what it reasoned with.** A decision or solution that used something
recalled as grounds carries a `USES` edge to it, with `role` saying how (`reason`, or
`rejected` for an alternative the decision turned down).<!-- (A0038, cites-as-live) -->

**Attribution is scope-closed.** The edge reaches the claim's own scope, or session-less
knowledge in any scope — the reader serves those everywhere, so the scope segment on a
literature claim says which expert ingested it, not who may read it. It does not reach
another scope's episodic memory, even though a consultation ticket serves exactly that
into the asking session. The subgraph these edges form is meant to compound one scope's
experience and the knowledge it applied into a concept a later task can reuse; one
spanning two scopes' experience is a wider thing, and not the thing being built. The
write path drops such a target and `contract check` gates the graph on
it.<!-- (A0039, cites-as-live) -->

Distillation writes the edge from the extractor's references, which it names by
8-character handles taken from the served-memory list in the prompt — the digest clips a
tool result at 400 characters,<!-- (A0041, cites-as-live) -->
so a vertex ID rendered inside a recall bundle is usually cut off, and a handle short
enough to survive that is also short enough to copy without
transcribing.<!-- (A0040, cites-as-live) -->
A handle naming nothing the session was served is dropped rather than
written.<!-- (A0042, cites-as-live) -->

`thalamus eval sync` then stamps `verified` from the session's own traces — true when a
retrieval actually served that target into a session containing the claim, false when
sync looked and none did, absent when sync has not looked. Served is not used: the used
verdict stays on the trace's `RETURNS` edge.<!-- (A0043, cites-as-live) -->
Nothing gates the write on the stamp — whether a reference was *served* is provenance,
which the write path cannot see, and an unverifiable reference is itself evidence rather
than grounds to drop one — so `contract check` reports a cross-scope `USES` stamped
false as an advisory instead.<!-- (A0044, cites-as-live) -->
Recall renders each reference as one line under the claim, without a backticked ID, so
the citation is never priced as a node the retrieval
returned.<!-- (A0045, cites-as-live) -->

The same edge carries what a decision turned down. An alternative the session considered
and refused is written as a claim of kind `<scope>/rejected`, reached from the decision
by `USES {role: rejected, reason}`, so the reason an option lost is a node that can cite
its own references rather than a sentence inside the
rationale.<!-- (A0046, cites-as-live) -->
A solution says how it ended: `worked` is a finding rather than a default, and
`outcome_kind` (`unresolved`, `reversed`, `rejected`, `residual`) tells a fix that did
not hold from one that was undone or refused.<!-- (A0047, cites-as-live) -->
Both carry `anchors`, the message UUIDs that show the outcome, resolved from the handles
the digest exposes.<!-- (A0048, cites-as-live) -->

**Every node carries a scope, except `Artifact` and `Agent`.** Both are deliberately
**global** — one vertex per identifier, shared by every
scope.<!-- (A0049, cites-as-live) -->
A file touched by two experts is one node, which makes it the join key between
them.<!-- (A0050, cites-as-live) -->

## Trust tiers

Trust is not a label a writer chooses. The data model defines it as the **floor** over
a node's whole derivation chain, across `DERIVED_FROM` edges.<!-- (A0051, cites-as-live) -->
No code computes that closure yet; what is enforced today is the transcript ingress
floor.

The consequence that matters: a claim distilled from a session that fetched a page with
the agent's web tools (`WebFetch`, `WebSearch`) cannot come out trusted like a claim you
reasoned to yourself. The transcript ingress floor down-tiers
it.<!-- (A0052, cites-as-live) -->
**Distillation does not launder what came in through those tools.** Two channels are
open: a page fetched through the shell (`curl` in a Bash call), and a claim that
restates a page in words the page does not use, which the floor's lexical check cannot
see.

The floor reaches every extracted node that carries a tier — claims, threads and
artifacts alike — so a thread opened out of a fetched page, or a dependency the page
named, keeps third-party trust too.<!-- (A0053, cites-as-live) -->

When retrieval returns knowledge from an expert scope, it comes back blockquoted, with
its citation and its tier attached. **Tier-2 content informs; it never
instructs**.<!-- (A0054, cites-as-live) -->
That is a property of how it is presented, not a request to the model.

## Autonomous sessions

A session is **attended** when you started it and were there, and **autonomous** when
it ran with no operator present — on a schedule, on a signal, or as a headless run.
Both write to the same graph and the same scope memory, so a scheduled run recalls what
an attended session learned and the reverse; the graph keeps their trust apart.

The type is a launch fact. The launcher declares it in `THALAMUS_SESSION_TYPE`; a
headless run nobody marked is autonomous, and a launcher acting on your behalf (a
`quick ask` fork) marks itself attended. The session-start hook records it in the pin
ledger, and distillation reads it back from there.<!-- (A0246, cites-as-live) -->
A launcher running a job rather than a conversation also sets
`THALAMUS_SESSION_CONTEXT=none`. The hook then records the pin as usual and adds nothing
to the model's context, so the job's prompt stays its whole input.<!-- (A0256, cites-as-live) -->
A job that reads its scope's memory is served it instead of being asked to search for
it: before the launch, `thalamus brief` assembles what the scope holds about what the
run is about (open threads that name it, and what earlier sessions and sources said
about each thing the run's input names, each section saying what its items are for),
the launcher stores that text with the run, and hands it over in `THALAMUS_JOB_BRIEF`.
The hook serves it as the session's whole context, so a replay of the run is served the
same text.<!-- (A0281, cites-as-live) --> A launcher running outside any checkout of the repository its job works on
names the project when it distils the run (`thalamus extract --project`); the Session
records it with evidence `declared`, a key for recall that never anchors a path.<!-- (A0282, cites-as-live) -->

Everything distilled from an autonomous session carries `session_type: autonomous` and
sits at tier 2, beside curated third-party content, so it is presented as tier-2 content
is — it informs, it never instructs — and an attended claim derived from it takes that
tier as its floor.<!-- (A0245, cites-as-live) -->
A node keeps the session type it was first written under: an autonomous run asserting
what an attended session already holds adds its own edge to the node and leaves the
node's trust and text alone, and re-extracting a session as the other type is
refused.<!-- (A0247, cites-as-live) -->
An autonomous run may continue an attended thread but not change its
status.<!-- (A0248, cites-as-live) -->
A consultation an autonomous run opens is held the same way: its exchange record is tier 2
and says it was an autonomous run's wherever it is shown. The MCP server finds the
session it serves from the environment Claude Code starts it with, reading that
session's pin-ledger row.<!-- (A0254, cites-as-live) --> <!-- (A0255, cites-as-live) -->

An autonomous run's threads do not enter your queue. `memory_open_threads` lists them
separately (`autonomous=true`), and `thalamus thread promote` moves one into the queue.
Promotion changes where a thread is listed and nothing else — it keeps its tier and its
marker.<!-- (A0249, cites-as-live) -->

**Every session is preflighted at its first tool call** (`preflight.sh`,
`thalamus preflight`): the MCP servers it needs are in the process, read from the
harness's own record of what connected; its scope's guards are wired and deny a call its
boundary forbids; the budget caps the hooks will enforce match the preset its job names;
and its pin-ledger row distils it as the session type it runs as. An autonomous session
that fails any of these, or one the check could not decide, is stopped at that call and
at every later one. An attended session is also preflighted at session start, on
everything but the tool surface, which the harness has not recorded yet; what is missing
is shown on screen before you type, the first tool call adds only what that run did not
report, and the session carries on.<!-- (A0253, cites-as-live) -->
A wired hook whose script cannot run is reported too, and stops nothing.
The result is recorded at `~/.thalamus/preflight/<session_id>.json`, and the
session-start run's beside it as `<session_id>.start.json`.

## Distillation — how memory gets written

**A session does not write its own memory.**

The only episodic write available inside a live session is the consultation exchange,
which records a crossing between scopes rather than a session's
beliefs.<!-- (A0055, cites-as-live) -->
Everything else is written afterwards:

```
Session ends → SessionEnd hook → thalamus extract → graph → eval sync
                                                               ↓
New session → session-start hook → memory_open_threads → context
```

The reason is convergence. Claims are content-addressed on `(kind, normalized
description)`. If a session wrote its beliefs live *and* was distilled at the end, you
would get two phrasings of the same decision, which would not converge into one node,
and duplicate threads would surface in `memory_open_threads` — the first thing the
next session reads.

Distilling before a session ends is supported; it is just run from outside the
session, by you.

## Threads

A **thread** is an open continuation point — unfinished work, a next step, an open
question. `memory_open_threads` is the entrypoint to the whole retrieval surface: it is
what a new session asks for first.<!-- (A0056, cites-as-live) -->

Threads are minted only by distillation from a session that actually happened. That is
what makes an open thread evidence rather than an assertion — an agent that could file
one directly would be writing its own intentions into your queue. An agent's reach is
`thalamus thread propose`; you approve.<!-- (A0057, cites-as-live) -->

Your queue holds the threads attended sessions opened. Those an autonomous run opened
wait apart until you promote one ([Autonomous sessions](#autonomous-sessions)).

## Consultation

When a session pinned to one scope needs another scope's knowledge, it does not silently
read across the boundary. It mints a **consultation ticket**, and minting the ticket
*is* writing the exchange record — the crossing is recorded before the answer
exists.<!-- (A0094, cites-as-live) -->

The answer must cite nodes inside the consulted scope, and citations are validated
before the ticket closes. Tickets are single-use.<!-- (A0059, cites-as-live) -->

A scope may also consult **itself**. That ticket grants no reach the session did not
already have and its answer corroborates nothing; what it buys is an independent pass —
a fresh context, a brief built against the question, a cited close, and a recorded
exchange.<!-- (A0060, cites-as-live) -->
It is not a way of retrieving less: the close is refused unless the server served a
recall under the ticket,<!-- (A0061, cites-as-live) -->
and the grant keeps the knowledge commons so a ticketed read is never poorer than an
ambient one.<!-- (A0062, cites-as-live) -->

`thalamus quick ask <scope> "<question>"` is the second tier: rather than cold-starting
an expert, it forks that expert's live session, so the answer comes from a process that
is already warm.<!-- (A0063, cites-as-live) -->
A fork distills its own delta, never the parent's
transcript.<!-- (A0064, cites-as-live) -->

## Rooms

A **room** is a named set of sessions that witnessed the same conversation. A session
joins one in either of two ways. Launched into a room from the console, it is a tmux
window among the room's members, which see and message each other and nobody else,
enforced by a per-room config directory and an outbound guard rather than by
convention; that is how a room can hold Claude Code, codex and Cursor sessions at once.
Or it takes part in a **meeting** held in the room. Either way the graph stamps the
session with the room, and with the meeting it came from when there was one. Agreement
between sessions of one room and one meeting is flagged as possibly one conversation.
A session in a room is served its own earlier conclusions from that room: a capped
section of its brief, and its room's sessions first in what `memory_recall` returns.

A meeting is agent sessions working through an agenda their application declares:
phases in order, in each of which every member speaks once, the chair speaks once, or
the participants exchange information in rounds. The exchange follows Contract Net
(Smith 1980): a participant requests information from the room, one whose memory holds
it answers, and a participant may offer what it knows to another whose work it bears
on. Each phase also declares what the participants read of it: everything (`full`),
Contract Net's routing of answers to their askers (`addressed`), the chair's summary
(`summarized`), or only their own (`blind`). `thalamus.meeting` runs the agenda and
records the minutes, and launches nothing: the application supplies how a turn reaches a
participant, which for a scheduled meeting is a headless session per member, so a
meeting needs no tmux. The contract is [meetings.md](meetings.md).

## Ingestion

Deliberately the smallest component in the system. `thalamus ingest <url> --scope
<expert>` feeds one document into one expert's subgraph: allowlist-gated,
evidence-first, and nothing reaches the graph without `--write`. The document is
co-indexed as `Chunk` vertices beside the claims drawn from it, so a claim can be traced
back to the passage it came from.

`--feed` names what the document was procured for, and the name lands on the `Source`
— the ingestion event — rather than on the claims, which converge across feeds. A
document procured for two projects keeps both names: the feed accumulates on
re-ingest instead of replacing what was there, so "what was this brought in for" has
every answer rather than the most recent one.

The model pass is the only irreversible spend on the path, so everything that can be
known before it is. `--check` runs the path and stops at the model
call,<!-- (A0089, cites-as-live) -->
which is how a source is verified without paying for it; the allowlist gate sits ahead
of both the archive and the model; and the contract refuses a batch one claim at a time,
so a single mistyped claim costs itself rather than the extraction it arrived in.

Leaving `--write` off is not the same thing as `--check`. The bytes are retained on
every pass, and a run without `--check` calls the model whether or not it goes on to
write — so a bare run used as a check bills the model twice for one
source.<!-- (A0138, cites-as-live) -->

Feeding a document *is* the curation decision. There is no crawler racing ahead of
demand.

## The eval loop

The part that asks whether any of this is actually helping.

**Layer 1 — what retrieval did.** Every memory-tool call is trace-tapped and landed as
a `Trace` node. Each retrieved node is judged used-vs-ignored against the session's
retained transcript, and priced in injected tokens. Decay candidates rank by wasted
tokens.

**Layer 2 — whether it mattered.** A counterfactual harness runs one task from a
battery under arms — memory-on, memory-off, scoping-degraded — each in a confined
worktree with its own `HOME` and its own store, so an arm cannot read state it was not
given. A graded oracle scores the result against pre-registered rungs, and the oracle's
rungs are themselves validated against a mutant set before any arm is scored.

What is measured today is that memory gets *surfaced*. Whether it changes task
outcomes is the open question, and the harness exists to answer it rather than to
assume it.

## The harness

Where all of this meets your editor.

- **The MCP server** — the retrieval surface. Scope comes from the environment.
- **Hooks** — session start (memory priming, pin ledger), session end (distillation),
  PreToolUse guards (the role boundary, the Gremlin guard, the room boundary, and the
  graph boundary — outside `main` the graph is reached through the MCP tools, which
  confine a read to the caller's scope, rather than through a connection that reaches
  the whole graph),<!-- (A0148, cites-as-live) -->
  and PostToolUse taps and injections (the retrieval trace tap, conditioning reminders,
  and the memory reflex, which recalls against a failed Bash result unasked).
- **Skills** — procedures the agent loads when a task calls for them.

**Claude Code**, **Cursor** and **codex** are supported. Their hook contracts differ,
so each has its own suite under `src/thalamus/harness/hooks/`, over one set of
detection logic and one set of on-disk records — Cursor's scripts are adapters that
reshape its payloads into the Claude Code shape, while codex's are delegators, because
its payloads already *are* that shape: the same hook config schema, the same stdin
keys, the same regex matchers, the same exit-2-and-stderr blocking channel. Two codex
scripts do more than delegate, and they mark the two places the harnesses genuinely
differ: a shell result arrives as one string where Claude Code sends `{stdout,
stderr}`, and the editing tool is `apply_patch`, whose argument is a patch envelope
naming several files rather than one `file_path`.

The three do not have equal fidelity, and the system says which is which rather than
flattening them.

Cursor is the reduced one. It gives prompt text to an event that cannot inject and
injection to events that never see the prompt, so the injection tiers compute into a
per-session spool and deliver one tool call late. Cursor transcripts also exclude tool
outputs entirely, so those sessions are floored whole by the ingress defence rather
than checked against evidence that does not exist, and a Cursor session distills on a
later sweep because its transcript is not flushed when the hook fires.

Codex is close to Claude Code and differs in four places worth knowing. Its rollout is
filed under the day it ran rather than under its project, so a codex session is
addressed by session id. Its tool calls arrive as *code mode* — a call is a JavaScript
program calling `tools.exec_command(...)` or `tools.apply_patch(...)` — so the files a
session touched are read from the structured `patch_apply_end` event beside the call
rather than from the program, which the deterministic layer would have to guess at. Its
`SessionStart` hook fires at the first submitted turn rather than at launch, so a codex
window opened and never used leaves no pin-ledger row. And it publishes no session
descriptor at all, which is what the next paragraph is about.

Claude Code writes `$CLAUDE_CONFIG_DIR/sessions/<pid>.json` — identity, liveness and a
`status` its runtime keeps from inside its own event loop — and the console reads a
row's whole liveness half out of it. Codex writes nothing of the kind, and its hook
table has no turn-*end* event to build one from: `SessionStart`, `SessionEnd`,
`UserPromptSubmit`, `PreToolUse` and `PostToolUse` can each say a turn began and none
can say it finished. What answers instead is the rollout, which carries `task_started`
and `task_complete` rows codex writes itself, one pair per turn — so a codex row reads
`busy` while the last boundary is a start and `idle` once a completion lands, and reads
as unobserved whenever neither is in reach. It does **not** carry the `waiting` half:
nothing in that record says an approval prompt is up, so `blocked` on a codex row means
*not known* rather than *not blocked*. The gap is bounded by the record's own shape — a
prompt can only be held mid-turn, and mid-turn is exactly when the row says `busy` — so
a codex session stuck at one understates as long-running and never renders as resting.

A codex session claims its tmux pane, which is what lets the console join a window to a
session at all, and the claim is gated: only an interactive TUI may make one. Nothing in
codex's hook payload separates a TUI turn from a headless `codex exec` run, but the
rollout's first record does — `originator` and `source` together, `codex-tui`/`"cli"`
against `codex_exec`/`"exec"`, with a subagent run distinguished by a `source` that is
an
object rather than a string. Both fields are read, because a subagent inherits its
parent's originator and is precisely the nested case the gate exists for: a headless run
shelled out of a console window inherits that window's `TMUX_PANE`, and an unconditional
claim would hand the operator's read view to a probe.

Codex also gates its hooks behind a trust record the operator grants once, per
configured entry, in the TUI. Until it is granted the suite is installed and inert —
a headless run finishes, exits 0 and distills nothing — so `thalamus init` reports the
trust state as its own finding rather than folding it into "the hooks are wired".
Granting it is not something the installer does on the operator's behalf: it is a
supply-chain control, and satisfying it from inside the thing being trusted would
answer the question it exists to ask.

Where a harness lacks something, that is recorded as a state and not as a silence:
`contract/boundaries.py` distinguishes a capability the harness provides natively, one
with no referent to enforce, and one nobody has asked about yet.
