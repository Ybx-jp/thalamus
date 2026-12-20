# Getting started

This walks the whole path — clone to a running console — and says what each step
should look like, so you can tell a normal empty state from something that needs
attention.

## 1. Prerequisites

| | Why | Check |
|---|---|---|
| **Docker** | runs the graph | `docker --version` |
| **Python ≥3.11** + [**uv**](https://docs.astral.sh/uv/) | the package and CLI | `uv --version` |
| **jq** | every hook parses its stdin with it | `jq --version` |
| **Claude Code** (`claude`), **Cursor** (`agent`) or **codex** (`codex`) | distillation shells out to it | `claude --version` |

`jq` is not optional. The hook layer is shell scripts that parse their stdin with it,
and without it they exit silently rather than loudly. If it goes missing *after*
install, the SessionEnd hook writes what happened to
`~/.thalamus/logs/hook-failures.log` and `thalamus init --check` reads it back.

## 2. Clone and start the graph

```bash
git clone https://github.com/Ybx-jp/thalamus && cd thalamus
docker compose up -d
```

That brings up Gremlin Server on TinkerGraph at `127.0.0.1:8182`. The image is public;
there is no licence file and no account.

**Give it a few seconds before step 4.** Docker publishes the port as soon as the
container starts, and the JVM takes another 3-4 seconds to begin answering queries —
longer on the first run, which pulls the image. `docker compose ps` reports `healthy`
when it is actually serving.

The graph lives in the named `thalamus-graph-data` Docker volume, outside the checkout.
`docker compose stop` is safe. `docker compose down -v` deletes your memory.

The compose file at the top of the clone includes the one the package ships in
`src/thalamus/graph/`. Once the package is installed, `thalamus graph up`, `stop` and
`ps` run the same compose file from wherever it was installed, and reach the same
volume.<!-- (A0228, cites-as-live) -->

## 3. Install the package

```bash
uv sync --extra dev
```

This creates `.venv/` with the package and its CLI. The CLI is at `.venv/bin/thalamus`,
which is not on your PATH — prefix commands with `uv run`, or activate the venv:

```bash
uv run thalamus --help          # works from anywhere in the checkout
# or
source .venv/bin/activate       # then plain `thalamus ...`
```

Every command in these docs is written as `thalamus …`; add `uv run` in front if you
have not activated.

## 4. Wire your editor

```bash
uv run thalamus init
```

This installs at **user scope** — `~/.claude/`, `~/.cursor/` and `~/.codex/`, not the checkout — so
the harness arms in every directory you work in, not only here. Because it writes
outside the repo, it lists its blast radius and asks first — the radius of the editors
you selected, so a `--harness claude` run names the `~/.claude` targets and the two
below that every selection writes, and nothing under `~/.cursor` or `~/.codex`.

What it writes, wiring all three:

| Target | What |
|---|---|
| `~/.claude/settings.json` | the hook wirings, by absolute path |
| `~/.claude.json` | the MCP server, registered via `claude mcp add` |
| `~/.cursor/hooks.json`, `~/.cursor/mcp.json` | the Cursor hook suite and the same MCP server |
| `~/.codex/hooks.json` | the codex hook suite, in Claude Code's own hook format |
| `~/.codex/config.toml` | the same MCP server, registered via `codex mcp add` |
| `~/.claude/skills/` | symlinks to the shipped skills — written whatever you select |
| `~/.claude/agents/` | one derived agent per expert manifest — written whatever you select |
| `~/.codex/thalamus-<scope>.config.toml` | one derived codex profile per expert manifest |

Useful flags: `--dry-run` (report, write nothing), `--harness claude`,
`--harness cursor` or `--harness codex` (one editor only), `--yes` (skip the prompt in
a script),
`--uninstall` (remove everything it can prove it installed, leaving your graph,
`~/.thalamus/` and the archive alone).

### Reading the verification output

Install ends by *exercising* what it wired rather than asserting it — it spawns the
real interpreter from a foreign directory, round-trips the Cursor injection spool,
drives one codex hook end to end against a payload codex actually sends, and reads
each skill back through its user-scope path.

A real run prints about two dozen of these, then groups the ones that are not `✓`
into a block per marker. A healthy box, with nothing present and wrong:

```
Verification (exercised, not assumed):
  ✓ distillation entry point: `thalamus` resolves from a foreign cwd
  ✓ graph reachable: 0 vertices at ws://localhost:8182/gremlin (fresh — every install starts empty)
  ○ derived agents installed: none written yet to ~/.claude/agents — `thalamus init` writes one per expert manifest
  ! cursor distillation CLI: `agent` not on PATH — cursor sessions will retrieve
    and trace but never distill (install it, or extract with `--harness claude`)
  ? codex MCP server registered: could not run: `codex` is not on this machine, and
    the registration goes in through `codex mcp add`
```

Five markers:

- **`✓`** — verified by running it, not by checking that a file exists.
- **`○`** — not installed yet, with the command that installs it. This is what a box
  that has never run `thalamus init` looks like, and it never fails the run.
- **`!`** — an advisory about your environment, with the command that fixes it.
  Install wires configuration; it does not start your containers or install other
  vendors' binaries. Advisories never fail the install.
- **`?`** — the check **could not run**: something it needs is not on this machine, so
  nobody looked and the answer is unknown. `!` and `?` are different claims — an
  advisory is a finding that is true, and this is the absence of one. Neither fails
  the install.
- **`✗`** — something the install needs is in place and wrong: a skill link that
  dangles, a hooks file holding only some of the wirings, an MCP entry that no longer
  matches this checkout. Only these fail the run.

**A graph reporting 0 vertices is a pass.** That is exactly what a fresh install looks
like.

**`--check` and `--dry-run` are safe to run before you have installed.** Everything
not written yet — derived agents, user-scope skills, Cursor wiring — comes back `○`
with the command that writes it, and an uninstalled checkout exits 0. `--dry-run`
always ends by saying it wrote nothing, including on a run that found faults.

**A missing prerequisite is an advisory, not a failure.** `jq` and `uv` are other
vendors' binaries, so a box without them comes back `!` with the command that
installs it, and the run still exits 0 — the same rule as a graph that is not up.
The advisory is not a small claim: without `jq` every hook dies on the first event,
and the checks that need it to run at all come back `?` beside it. Install the
prerequisites in §1 and the run is clean.

## 5. Relaunch your editor

The MCP server arms **per process**. A session already running never gains its
tools, and `/clear` is not enough — quit and reopen your editor. Claude Code picks
up the hooks in an open session by itself; the relaunch is for the
server.<!-- (A0257, cites-as-live) -->

A new session should greet you with a memory prompt naming its scope. Your graph is
empty, so it will have nothing to tell you yet. That is the expected first run.

**codex asks you to trust the hooks, and until you do it runs none of them.** The
first `codex` you launch after installing shows a hooks-review prompt; take the
trust-all option. Choosing to continue without trusting leaves the suite installed and
silent — a headless `codex exec` then finishes, exits 0, says nothing about hooks and
distills nothing, which looks exactly like a working install. A directory codex has
not seen asks separately and first, and remembers the answer against the repository
root. `thalamus init --check` reports the trust state as `!` until every wired entry
carries a record, and neither answer is something the installer will give on your
behalf.

## 6. Confirm memory is being written

The step everything else exists for, and the only one whose result is not visible
where you are standing. Distillation runs **when a session ends**, detached, and
writes nothing to your terminal. So: have a real session in your editor — a few
turns, not an empty window — then quit the editor, and run

```bash
thalamus status
```

```
Graph         ws://localhost:8182/gremlin — 412 vertices
Memory        1 sessions distilled
              newest 2026-08-22 00:59:56 (thalamus scope main)
Distillation  last ran 2026-08-22 01:00:04
              its log ends: wrote 1 session, 9 claims

This reports what was written. `thalamus init --check` reports the wiring that writes it.
```

That is the answer to "did it work?". The count going from 0 to 1 is the whole
signal.

If it still says **no sessions distilled yet**, the graph is fine and nothing has
been written. In order of likelihood: the editor is still open (distillation fires on
exit, not on `/clear`); or a hook died on a missing binary, which `thalamus status`
reports under **Hook failures** and `thalamus init --check` reports too.

The two commands answer different questions and neither answers the other's.
`init --check` verifies the wiring — hooks armed, skills readable, an MCP entry that
matches this checkout — all of which can be perfectly correct while nothing is being
written. `status` reports what was actually written and cannot tell you why it was
not.

## 7. Pin an expert

An expert is a scope declared by a manifest in `config/experts/`. This checkout's
holds five: `architect`, `designer`, `eval-methodology`, `literature` and `qe`. Two of
them are worth reading before you write your own — `designer` shows how a scope is
given its own MCP tools, and `qe` shows a scope defined by what it must *not* produce.
An installed wheel ships `literature` and `qe` as examples, and `thalamus init` copies
them into `~/.thalamus/config` when it holds no manifests.

To use your own experts instead, point `THALAMUS_CONFIG_DIR` at a directory holding an
`experts/` subdirectory. The same variable supplies the eval task battery from
`tasks/`.

```bash
thalamus pin literature    # this terminal becomes a session pinned to `literature`
```

The session runs your agent CLI pinned to that scope, so it needs `claude` on your
PATH.

## 8. Optional: the console

The console runs pinned sessions as tmux windows and serves them to a browser, so it
needs **tmux** (`tmux -V`) on top of the prerequisites above. It is the
`thalamus-console` plugin, which `uv sync` installs in a checkout.

```bash
thalamus console
```

```
Control plane on http://127.0.0.1:8378  (tmux session `thalamus`)
```

On its first run the console creates tmux session `thalamus` with a `main` window, the
anchor. Experts are spawned on demand, from the console or with
`thalamus spawn <scope>`. A window whose command exits before it can be called started
is reported with what the pane printed, and the console serves anyway so you can read
it and retry.

The console is a browser front end over that tmux session: one row per session, the
live pane, a composer, the terminal keys a phone keyboard lacks, and one tap to spawn
an expert in a project or restart one so a wiring change arms. It never moves the
active window, so the terminal on your desk stays where you left it.

The session runs on its own tmux server, so attach with the socket named:

```bash
tmux -L thalamus attach -t thalamus
```

The console prints that line when it creates the session. `THALAMUS_TMUX_SOCKET`
changes the socket name, which is how two checkouts on one box keep separate control
planes.

The console binds `127.0.0.1` and carries **no authentication**. To reach it from a
phone, put `tailscale serve` in front of that loopback port and publish it on your
tailnet — which is also what makes it installable as a PWA. Do not bind it to a public
interface.

[The console](console.md) covers the rest: the three ways to reach it off the box and
the one not to, installing it to a home screen, running it as a systemd unit, and what
each surface does when it cannot tell you the truth.

## 9. Seed memory from transcripts you already have

If you have been using Claude Code, every session is already on disk as JSONL, and you
can derive memory from it:

```bash
thalamus bootstrap                  # list what's available
thalamus bootstrap -- <project>     # dry run: retain + extract
thalamus bootstrap -- <project> --write
thalamus extract                    # stage 2: claims and threads, via a model
```

Bootstrapping runs in two stages. Stage 1 is deterministic and free — sessions,
sources, artifacts, and the file-touch edges anchored to the exact messages that
touched each file, recovered from tool-call records. Stage 2 needs judgement, so it
goes through a headless model pass to produce claims and open threads.

> **Transcripts contain whatever was on screen, credentials included.** The archive
> lives at `~/.thalamus/archive/`, outside the repo — not merely gitignored. Every
> path that puts bytes in it scans them — `bootstrap`, `extract` at each session end,
> and `ingest` on fetched documents — and **reports**; none of them redacts, because
> evidence that has been quietly rewritten is not evidence. Findings print to stderr
> and append to `~/.thalamus/logs/secret-scan.log`, which is what session-end
> distillation leaves behind when nobody is watching a terminal. Read them before you
> share a graph with anyone.

## 10. Look at what it remembers

```bash
thalamus pulse              # live telemetry over the eval loop (thalamus-measure)
thalamus contract check     # audit the graph against the contract
```

From inside an agent session, the MCP tools are the retrieval surface —
`memory_open_threads` is the entrypoint. See [concepts](concepts.md) for what the
scopes and tiers mean, and the [CLI reference](cli.md) for everything else.

## Where things live

| | |
|---|---|
| The graph | Docker volume `thalamus-graph-data` |
| Retained transcripts | `~/.thalamus/archive/` |
| Ledgers, pins, eval state | `~/.thalamus/` |
| Expert manifests | `$THALAMUS_CONFIG_DIR/experts/`, else `config/experts/` in the checkout, else `~/.thalamus/config/experts/` for an installed wheel |

Both the graph and the archive sit outside the checkout by construction. There is
nothing in the tree to ship.

TinkerGraph holds the graph in memory and writes back on clean shutdown, so every
write path flushes when it finishes and `thalamus snapshot` does it on demand.
`docker compose stop` is safe; `docker kill` costs you whatever was written since the
last flush.

## Troubleshooting

**`thalamus: command not found`** — the CLI is in `.venv/bin`. Use `uv run thalamus`
or activate the venv.

**`nothing listening on localhost:8182 — start it with docker compose up -d`** — the
graph container is not running. Every surface says this the same way, whether you hit
it from `thalamus init --check`, a CLI command, or a recall tool inside a
session.

**`accepted a connection but did not answer`** — the container is running and the
server is still starting. Docker publishes the port immediately; the JVM needs another
3-4 seconds, more on the run that pulls the image. Wait for `docker compose ps` to say
`healthy` and re-run. This is a different message from the one above on purpose: it is
the state where starting the container again would do nothing.

**A new session doesn't mention memory** — the editor was open before the install,
and the MCP server arms per process. Fully quit and reopen your editor.

**Memory stopped accumulating and nothing said so** — a hook needs `jq`, and
SessionEnd also needs `uv`. If either leaves your PATH after install, the hook cannot
run at all; it records the loss in `~/.thalamus/logs/hook-failures.log` and
`thalamus init --check` reports how many sessions ended undistilled and when the last
one was. Restore the binary, then re-run the check. Sessions that ended in the gap
can still be recovered with `thalamus bootstrap` and `thalamus extract`.

**A session run under systemd was never distilled; its log stops after `distilling
session …`** — a `claude` started by a systemd unit (`systemd-run`, a service, a
timer) needs `KillMode=process` on that unit, e.g. `systemd-run --user -p
KillMode=process …`. SessionEnd starts distillation in the background, which keeps it in
the unit's control group, and the default `KillMode=control-group` kills it when the
unit stops — for a headless `claude -p`, seconds after it answers.<!-- (A0354, cites-as-live) -->
The console shows such a run as distilling until its stall clock runs out, then as stalled.

**`Roster failed: … did not start`** — a console window was created and its command
exited before it could be called started. The message quotes what the pane printed,
which is the diagnosis when there is one; when the command could not be executed at
all there is nothing to quote, and the cause is almost always that `claude` is not on
PATH. Check `claude --version`. With `--all`, the scopes that did come up are left
running — only the dead ones are named, and the exit code is non-zero either way.

**`port 8378 is already in use`** — usually a `thalamus console` you still have
running. Stop it, or serve this one elsewhere with `thalamus console --port <n>`.
