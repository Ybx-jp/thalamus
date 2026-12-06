# The console

**Drive your pinned sessions from your phone.**

The console is optional, and it is the part of Thalamus that needs tmux. It runs each
pinned session ([concepts.md](concepts.md), "the process is the pin") as a window in a
tmux session of its own, which makes tmux the one place all of them are addressable at
once. `thalamus console` creates that session with only the `main` anchor window when
it is missing, and experts are spawned on demand, so the console's session is a set of
addressable processes.<!-- (A0224, cites-as-live) -->
`thalamus console` puts a small HTTP server in front of that
tmux session and serves a browser client over it: one row per session, the live
pane, a composer, the terminal keys a phone keyboard doesn't have, and buttons for
the two operations that otherwise need a laptop — spawning an expert session in a
project, and restarting one so a wiring change arms.

It reads panes with `tmux capture-pane` and sends input with `tmux send-keys`,
always addressing windows *by index*, so the session's active window never moves
and a terminal attached to the same session is left exactly where you put it. You
can drive the roster from a phone while your desk is still logged into it.

### The console's tmux server

The console's session runs on a tmux server of its own — `tmux -L thalamus`, named by
`THALAMUS_TMUX_SOCKET` — because tmux ignores `HOME` and a socket is the only thing
that separates one checkout's control plane from another's.<!-- (A0015, cites-as-live) -->
Every tmux call this project makes names its server: `tmux -L thalamus …`. The
socket name is `THALAMUS_TMUX_SOCKET` (default `thalamus`), and it is the one
isolation boundary the harness cannot get from the environment — tmux locates its
server through `/tmp/tmux-<uid>/`, never through `HOME`, so `HOME=/tmp/x tmux
list-sessions` returns the operator's real sessions.

Two things follow. A bare `tmux attach` on your desk will not find the roster; use
`tmux -L thalamus attach -t thalamus`, which is the line `thalamus console` prints when
it creates the session.
And two checkouts on one box get separate control planes by setting
`THALAMUS_TMUX_SOCKET` differently — nothing else has to change.

### Window size and scrollback

Every roster window is held at **60 columns by 50 rows** (`pin.WINDOW_COLS` /
`WINDOW_ROWS`), set with `resize-window` after the window exists, which also pins
its `window-size` to `manual`. One window has one width and every viewer reads the
same window, so the width is chosen for the phone: 60 columns is what its auto-fit
renders at a readable size with no horizontal scroll. The console has no tmux
client of its own — it reads whatever size the window has — so an attaching
desktop terminal or the `/tty` page must not resize the windows out from under it;
that is what `manual` buys, and it is why a desktop `tmux -L thalamus attach`
shows a fixed 60×50 box rather than filling the terminal. Nothing reads tmux's `default-size`: it is 80×24 on any box
without a hand-written tmux.conf, and the project ships none. Opening the anchor and
every spawn resize every window in the session, so a session created at the stock
size by `tmux new -A` is corrected the next time either runs.

The pane view shows what the window has on screen, and what "on screen" means
depends on the pane. A full-screen program — Claude Code, `htop` — draws on the
terminal's **alternate screen**: a viewport that owns the display, and a different
buffer from the scrolling one the terminal had before the program started. tmux
keeps that earlier buffer, and the console does not read it for such a pane. It is
text the running program never drew and cannot erase, so reading it would pin
whatever was printed before launch — a startup warning, say — above a viewport
that scrolls underneath it for the life of the window, still there long after the
session's own banner has left the screen. So the view is the 50-row viewport, and
scrolling the transcript means paging claude itself: the keyboard bar's
PageUp/PageDown keys are sent to the pane.

A pane that is *not* on the alternate screen is an ordinary scrolling terminal — a
shell window, or one whose agent has exited back to a prompt — and there the
history is the whole of what it said, so the view carries up to 1000 lines of it
above the viewport. The choice is made per pane on every poll, from tmux's own
`alternate_on`, rather than from what the window is believed to be running.

Claude's classic renderer (`CLAUDE_CODE_DISABLE_ALTERNATE_SCREEN=1`) would leave
the transcript in tmux history, but it cannot erase what has scrolled out of the
viewport: startup warnings stay on screen after the TUI loads, and a menu such as
`/usage` prints twice and stays printed after it closes. Roster windows therefore
launch with claude's default renderer.

Installable to a home screen as a PWA, and it works in any browser without that.

---

## Quick start

Assumes [getting started](getting-started.md) is done — Thalamus installed and
`thalamus init` run. Beyond that you need **tmux** and the **claude** CLI, which
the console launches.

Commands below are written as `thalamus …`. The CLI lives at `.venv/bin/thalamus`
and is not on your PATH: prefix them with `uv run`, or `source .venv/bin/activate`
first.

```bash
thalamus console       # serves http://127.0.0.1:8378
```

On its first run it creates tmux session `thalamus` with the `main` anchor window.
Open <http://127.0.0.1:8378> and you have it. Ctrl+C stops the server; the tmux
session and every session in it keep running — the console is a window onto the
roster, never its owner.

Nothing else is required. The rest of this document is reaching it from a phone,
keeping it running, and what the buttons do.

### If you only ever use one machine

`thalamus console` in a spare terminal, or backgrounded, is a complete setup. Skip
to [Using it](#using-it).

---

## Reaching it from your phone

**The console has no authentication and does not pretend to.** It binds
`127.0.0.1` by default, and anything that can reach it can type into your agent
sessions with your shell's privileges. So the whole question is which existing
authenticated path you put in front of it. Three that work, in the order most
people should try them:

### 1. An overlay network (simplest)

[Tailscale](https://tailscale.com) or equivalent gives every device an identity
and a private address; the console then only has to be reachable on that network.

```bash
tailscale serve --bg --set-path /console http://127.0.0.1:8378
```

That publishes it at `https://<your-machine>.<tailnet>.ts.net/console/` over HTTPS,
reachable from your phone anywhere, and not reachable from the internet. Keep the
console bound to loopback — `serve` connects to it locally.

HTTPS matters beyond eavesdropping: browsers only install a PWA and only register
a service worker on a secure origin, so "add to home screen" needs it.

### 2. An SSH tunnel (nothing to install on the server)

```bash
ssh -N -L 8378:127.0.0.1:8378 you@your-machine
```

Then open `http://127.0.0.1:8378` on the client. Fine on a laptop; awkward on a
phone, and no PWA install (plain `http://` on a non-loopback origin isn't secure).

### 3. A reverse proxy that authenticates

Caddy, nginx, or anything with real auth in front, terminating TLS. The client is
written for this: **every URL it requests is relative**, so it works under any
mount path as long as the proxy strips the prefix before forwarding. A Caddy
example:

```caddyfile
your.domain {
  basic_auth { you $2a$14$... }          # or forward_auth to your IdP
  handle_path /console/* {
    reverse_proxy 127.0.0.1:8378
  }
}
```

`handle_path` (not `handle`) is the prefix-stripping form. Reached without the
trailing slash, the page redirects to add it before any resource loads.

Start the console with `--allow-host your.domain`: it refuses a request addressed to
a name it does not know as its own (see below).

### What reachability does not cover

Everything above is about which network can reach the console. It leaves out
requests that come from the machine you already trust, in two shapes.

**A write from another site.** A page open in your own
browser can POST to the console cross-site, and because the server reads JSON
whatever content type is declared, `text/plain` makes that a CORS *simple* request
— no preflight, delivered. The reply is unreadable to the page that sent it, but
the write has already gone to the tmux session. Loopback binding is no defence
here and neither is a proxy with real auth: the request starts inside the boundary
and carries whatever you were already granted.

So a POST is refused unless the browser's `Origin` names the same host and port
the request was addressed to. That is the whole check. A client that sends no
`Origin` and no `Referer` — curl, a script, a health probe — is let through, which
is not a hole: browsers send `Origin` on every cross-site POST, so nothing this
refuses can get in by leaving it out.

Nothing above needs configuring for this. `tailscale serve` and Caddy's
`reverse_proxy` both forward the browser's `Host` unchanged, and a direct
connection or an SSH tunnel is trivially same-origin. **nginx is the exception**:
it rewrites `Host` to the upstream unless told not to, and then the console cannot
see that its own page is its own page. Either fix it in the proxy —

```nginx
proxy_set_header Host $host;
```

— or name the origin the browser uses:

```bash
thalamus console --allow-origin https://console.example.com
```

A refused request answers `403 {"error": "cross-origin request refused"}`, so a
proxy misconfigured this way says what is wrong rather than failing silently.

**A page that re-points its own name at the console (DNS rebinding).** A site you
visit can change what its hostname resolves to — after the first load, to the
console's address. Your browser still believes it is talking to that site, so the
page is now same-origin with the console: it can read every reply, transcripts
included, and its writes pass the check above, because `Origin` and `Host` both
carry the attacker's name. The one header that gives it away is `Host`, which names
a host the console was never meant to answer to.

So the console answers a request only when it is addressed to a name that is its
own, and refuses any other with `403` — reads as well as writes — naming the refused
host in the body.<!-- (A0311, cites-as-live) --> Its own names are:

- an IP address, `localhost` or a name under `.localhost` — no DNS answer can put
  another site at one of those. A direct connection, an SSH tunnel, a board
  session's tools and a proxy that rewrites `Host` to `127.0.0.1` all send one.
- this machine's Tailscale name, which the console asks the local `tailscale` for.
  That is what `tailscale serve` forwards, so option 1 above needs nothing
  configured. If the console starts before Tailscale does, it asks again the first
  time an unknown name arrives.
- any name you give with `--allow-host`. A proxy reached at its own domain — Caddy,
  or nginx with `proxy_set_header Host $host` — needs it:

```bash
thalamus console --allow-host your.domain
```

A refusal reads `403 {"error": "request addressed to a host this console does not
answer to; add it with --allow-host", "host": "your.domain"}`, so the name to add is
in the reply. `--allow-host '*'` answers every host and gives up this protection;
the console prints a warning at startup when it is set. At startup it also prints
the names it is answering to.

### What not to do

`thalamus console --host 0.0.0.0` on a network you don't control publishes an
unauthenticated remote shell. The flag exists because a host binding is sometimes
genuinely needed behind a proxy on another interface, and the server prints a
warning when you use it.

---

## Using it

**The roster is the landing view and the only way into a session.** One row per
session; tapping a row opens its mirror. Rows are grouped under the project's
repository root, and the group header is the only place the path appears — the row
repeats it only when that session's copy is a different one. The header is a launch
fact, so a session that changes directory into a worktree or a subdirectory does not
rename the group it sits in.

**The header** leads with the bud mark. In a session it sits in one button with a back
chevron, back to the roster; on the roster it is the mark alone. A desktop adds the
lowercase `thalamus` wordmark beside it.
The connection is said only when something is wrong: `connecting`, or `no signal` in
the danger colour; a healthy link says nothing. The header is one row that never
wraps, truncates or widens the page: on a screen narrower than its widest possible row
(about 410 px, with `no signal`, board, jobs and a 3-digit media count) the whole bar
is scaled down together, fonts, gaps and hit areas alike, by a factor set from the
screen width alone, so it does not change size when a word appears.

**The session marker** sits above the composer in the mirror. It carries the four
facts the pane cannot: which session you are in, which project it is rooted in, how
many sessions exist across how many projects, and whether any of them is blocked on
you. The whole bar is the way back to the roster.

**The room bar** appears only when a session is in a room, and filters to one room.
The project is a group on the roster, not a filter — the landing view answers "what
needs me", and a filtered one would answer "what needs me in this project".

**The composer** sends a line to the session you are in. Return in the field is a
newline; SEND sends, and so does Ctrl+Enter (Cmd+Enter on a Mac) from a hardware
keyboard. `/` at the start opens the
slash-command strip — the claude built-ins plus your user skills plus *that
window's project* skills, since windows sit in different directories. The keycap
row has what a phone keyboard lacks: `esc`, arrows, page up/down, `A−`/`A+`, `clr`
(Ctrl-U), `mode` (Shift+Tab, the permission-mode cycle) and `⌃C`, last since it is
rarely wanted. These scroll on a phone. `read`/`term`, `tab` and `⏎` are held at the
row's right edge. `A−`/`A+` nudge the font off the auto-fit size, which is computed so
a full pane line fits your screen without horizontal scrolling.

In the read view the composer's placeholder is the session's own suggested next
prompt, when its input shows one. Claude Code draws that suggestion greyed out in its
prompt, and the console reads it off the pane.<!-- (A0279, cites-as-live) -->
Nothing is offered before the session's first turn, when the same grey text is an
example command rather than a next prompt.
The placeholder can be cut short with "…", because Claude Code clips the suggestion to
one row. SEND on an empty composer presses Tab in the session, reads the whole
suggestion back out of the session's input, empties that input again, and puts the
text in the field; nothing is sent.<!-- (A0287, cites-as-live) -->
A second SEND sends it like anything typed, edited or not, the same Tab-then-Enter
Claude Code asks for.

**`read` switches to the transcript view.** The pane view mirrors a *rendering* of
the session: a 60-column repaint, colours stripped by tmux, reflowing under you
while a turn streams. The read view shows the session itself — Claude Code writes
every turn to a JSONL transcript, and the server projects that into flowing prose
with each tool call collapsed to one tappable line, so a forty-line diff reads as
`Edit docs/09-schema-and-federation.md`. Tap a line for its output; tap `term` to
go back. Text wraps to your screen instead of to the session's columns, and since
the transcript is written a turn at a time rather than a token at a time, text
lands as finished blocks instead of shifting mid-sentence.

Prose is rendered as the markdown it was written in: fenced code, inline code,
headings, lists, quotes, rules, emphasis, links, and pipe tables. The split that
matters on a phone is that **prose reflows and code does not** — a code block holds
its lines and scrolls on its own axis, because a wrapped shell command is a misread
shell command, and the page itself never scrolls sideways. A table holds its columns
for the same reason and scrolls the same way: the column a cell sits in is what the
cell says, so reflowing a five-column table to 390px would keep every character and
lose the arrangement that carried the meaning. A table is claimed only on a header
row plus a delimiter row of matching width beneath it, which is why a lone `---`
under a sentence is still a rule.
Lists nest the way Claude Code draws them: an item indented to its parent's text is
that parent's child, bullets and numbers nest inside each other, a numbered list keeps
counting across a blank line and starts from the source's number, and text after a
blank line at an item's text column is that item's second paragraph. Each level
indents to its parent's text, and on a phone the indent stops growing at depth 3.
Rendering escapes first and injects only its own tags, and link targets are held
to http(s) and site-relative — transcript text is whatever a tool printed, not
something the operator wrote.

**Only what you wrote is drawn as yours.** Claude Code delivers several other kinds of
text as a user turn, and each is drawn as what it is, where it lands, with no tag, id
or path showing (`voices.py`). Only your own turns carry the channel-hue rule.

- A background command's or a monitor's notice is one line: a status word (`finished`,
  `failed`, `stopped`, or `event` for a monitor), then the task's own description, with
  `— exit N` when the exit code is not 0. Tap it for the exit code, output file and
  task id.
- A subagent's report is a card headed `report` and the Agent call's description,
  held to five lines with `show all · N lines`, and `ran 2m 28s` from the agent's own
  notice, which folds into the card and is never drawn alone.
- Another session's message is the same card headed `from designer`, the sender's
  roster window, read from the pid Claude Code verified for it, with its rule in that
  window's hue. A sender outside the roster is named as it named itself.
- While a card is open its head sticks to the top of the read pane with a second
  `show less` at its right end. A touch double-tap anywhere on a card opens or shuts
  it, except on a link or a button or over a selection. A card shut with its head
  above the pane brings the head back to the top of the pane.
- A compaction is a notice, `compacted`, beside Claude Code's own compaction line, such
  as `Compacted while idle, before the prompt cache expired`, read from the
  `informational` record Claude Code writes after the boundary; a compaction with no
  such record says `Conversation compacted`. Its boundary, the summary Claude Code
  writes and that line make one notice; a tap opens `automatic · 327k → 18k tokens`
  (with the line's settings tip after it, when it has one) and the summary, held to
  four lines.
  The messages a compaction keeps word for word are not written again after it, so
  nothing is drawn twice.
- A call Claude Code's auto mode refused is a notice, `blocked`, beside the call's own
  row words, with `auto mode refused it · Git Destructive` under them: the category
  exactly as Claude Code names it. A call the classifier gave no verdict on is `not run`,
  with `auto mode gave no verdict — not a refusal; the session can run it again`. A tap
  opens the call and the time it was made. Neither is a failure, and none of Claude
  Code's own text for them is shown.<!-- (A0313, cites-as-live) -->
- A turn whose call found the prompt cache expired gets a notice under it, `re-read`:
  `the cache had expired, so this turn read 64k tokens in fresh`. It is measured from
  the call's usage: the call came longer after the previous one than that call's cache
  lifetime, no compaction came between, and less than half the previous context was
  read from the cache. The number is what was read fresh.
- A slash command or a `!` command is yours and is drawn in mono under your rule; its
  output is a closed line, `output · N lines`. A paste inside your prompt is an inset
  under your rule, held to four lines.

**A question put to you renders open, not collapsed.** `AskUserQuestion` is the
one tool call the reader must act on rather than watch, and unlike a permission
prompt it *is* written to the transcript the moment it is asked — question,
options, and all. So the read view shows it in full for as long as the session
sits blocked, marked as waiting on you, instead of collapsing it to a chip that
looks like a slow tool. Answer it in `term` with the ↑ ↓ keycaps and `⏎`: the
dialog is a modal, and typing into the composer would discard the text and
actuate whichever option happened to be highlighted.

**Work folds to a line.** The tool calls between two things you read (prose, your
turn, a question) are one *run*, and a run of two or more calls is drawn as one line
that counts them by kind: `2 edits · 2 commands · 1 failed  1m 52s`. Closed, the line
names at most three kinds and counts the rest as `N more`; open, it names every kind.
Thinking is listed in the run but not counted. A refused call leaves the run's calls:
the line counts it apart, `2 edits · 1 command · 1 blocked` (or `1 not run`), under
neither its kind nor `failed`, and it stands as its notice directly under the line.
While the session works, its trailing run reads `working · …` with a ticking
time and a second row naming the call open now, which adds `open 1m 12s` once that
call has run 8 seconds. A run is working while a call in it is open or the session's
own status says busy or blocked. Tap the line to open its calls in place; tap a call
for its full input and result, a sheet on a phone that swipes to the run's next call,
the docked side panel on a desktop (↑ ↓, Esc).

**A call row is in plain words.** Every call row in the read view says the tool's name
and what the call does, `bash: Map roster windows to tmux ids`, and the input itself is
in the call's details. The name is in lowercase words (`SendMessage` is
`send message`), an MCP call's is its server's (`penpot`), and the work line counts a
tool with no kind word of its own by the same words. A picture a tool returns has no
file name, so it is listed as `picture from claude-in-chrome`, with its size and
dimensions read from its own bytes. A call whose input carries a `description` (Bash and
Agent calls) shows it exactly as the agent wrote it, at any length, as soon as the call
is served. Bash's `description` is optional, so the console plugin wires a PreToolUse
hook, `bash-description.sh`, that refuses a main agent's Bash call without one and
tells the model to run it again with one; a subagent's call, a Cursor call and any
other tool's call go through untouched.<!-- (A0302, cites-as-live) --> Every other call's phrase is written by Haiku from its
input (`phrase.py`): it starts with an -ing verb, runs to at most 28 characters,
carries no code, and does not repeat the tool's name. A phrase that breaks a rule is
asked for again once with the reason and then shown anyway. Until it arrives the row
is the tool's name and its colon, `read:`, with nothing after it, and that stays if
the model cannot be reached. Only the calls a read view serves are phrased, in batches
with one request in flight, and a subagent's calls are not phrased at all. Each phrase
is cached by the call's line, with the time it landed, in
`~/.thalamus/console/phrases.jsonl`. The path is logged end to end in
`~/.thalamus/console/phrase-events.jsonl`, one record per phrased call: when it was
queued, when its batch started, the request time, whether it was retried and why,
whether its phrase holds, and when it was published; every failure the worker caught
is logged with its error. `THALAMUS_CONSOLE_PHRASES=off` sends no call to the model.

**After you send.** A prompt sent from the read view shows at the bottom of the feed
at once, as it will look once the transcript has it, and the transcript's turn
replaces it. A send that fails stays, marked `not sent`, and its text goes back into an
empty composer. One that neither lands nor queues within 20 seconds (a slash command)
is taken down. While the session works and nothing has come back after the prompt (or
after prose, or after an answered question), a bare live line holds the place:
`working`, a time counting from that item, the pending dot, no count and no tap. The
first call fills that line in, and a run's time counts from the thing before it, not
from its first call. A live run is drawn as a line from its first call; a finished run
of one call goes back to a row. A prompt sent while the session works is one Claude
Code holds until the turn takes it. The console mirrors Claude Code's queue records,
in which a prompt is held between its enqueue and the dequeue, remove or popAll that
takes it, and shows the operator's held prompts under everything with a faint rule and
`queued · 4s`.<!-- (A0280, cites-as-live) --> When the session takes one mid-turn, it
lands where the transcript puts it, after the call it waited for, and the run splits
there.

Nothing in a line is cut short. A phrase too long for the row wraps under the tool's
name while the time and dot hold the first line's right end. The line's own words wrap
between counts, never inside one. A thinking row shows the whole thought with its line
breaks. A word wider than the row, such as a path or a URL, breaks inside itself. A
question is never folded, and media a
run made stays under its line folded or not. The server groups the runs and composes
every word of the line; the client prints it. A subagent's calls are not in the
session's transcript (each subagent writes its own file), so the Agent call is one
row counted as `1 agent`.

The waiting state reads the newest item on the *main* thread rather than the
newest item outright, because a subagent writes into the same transcript — its
traffic would otherwise look like progress while the session is stopped.

**What is still running.** A session's background work (agents, shells and monitors it
launched and that have not ended) shows in a strip above the session bar, in the read
view only and only while there is some: `background` and the counts in words, which
opens upward into one row per task, agents then shells then monitors, oldest first,
each with its description and a time counting from its launch. An agent has a second
line when its own transcript says what it is doing (its background work, or a call with
a description or phrase), led by its name or agent type; a monitor's says how long ago
its last event came. Tapping a row scrolls to the call that launched it.
The server reads the list from the whole transcript: a task is out from its launching
call's result until a task notification for it carries a status, a monitor expires, or
a TaskStop names it; an agent that reports it is waiting on its own background work is
still out. An agent launched before the window's process started is left out: a
background agent runs inside the Claude Code process, so it died with the process that
launched it, and Claude Code writes no end for it.<!-- (A0292, cites-as-live) -->
Nothing is inferred from elapsed time and nothing is read from the pane.

**The prompt cache.** Once a turn is over (the session idle, or stopped waiting on
you), a line above the session bar says how long its cached context has left:
`cache warm · 41 min left` with `until 21:52` at the right and a 2 px bar of the time
left. At ten minutes or less it reads `cache expires in 6 min` in the pending colour,
with `after that, a message re-reads up to 94k tokens` under it; a 5-minute cache reads
this way from its start. Expired, it reads `cache expired 18 min ago` (whole hours from
an hour, `3 h ago`, and whole days from a day, `2 d ago`) and `the next message re-reads
up to 94k tokens` until the next send, with `at 21:52` at the right, or `at Fri 21:52`
on an earlier day. The size is an upper bound:
after an expiry the system prompt and tools can still come from the cache, kept warm
by other sessions. The roster shows the same clock at the right of each row's second
line, under the state, while the cache is live: `cache 41 min`, `cache 6 min`,
`cache under 1 min`. Once it has expired the row shows nothing: a row with no clock
has expired or compacted, both inert, and the session's read view says which.
The server reads the clock from the transcript: the newest main-thread call's usage,
which says how long a lifetime the call wrote to the cache with, and its time; a call
that only read keeps the last writer's lifetime, and one that wrote both lifetimes
counts as 5 minutes. After a compaction there is no clock until the next call, because
the compacted context is created afresh whichever minute it is sent. A running turn
shows none, since every call it makes refreshes the cache, and neither does a shell, an
ended window, a row whose status is out of reach, or a codex or Cursor session, whose
transcript carries no usage.<!-- (A0312, cites-as-live) -->

It is a second view, not a replacement, for one specific reason: **a pending
permission prompt is never written to the transcript.** Nothing is recorded while
the dialog is on screen, so a tool call with no result is either still running or
blocked waiting on you, and the feed cannot tell which. The window's `blocked` can,
since it is read from the session's own status: when it is set, the read view says
the session is waiting on you and points at the terminal.<!-- (A0278, cites-as-live) --> A call that is only slow
gets no banner, and neither does a window whose status is out of reach. Approve
things in `term`.

The view needs to know which session is in a window, which it reads from the pin
ledger by tmux pane id. Sessions started before the console recorded that resolve
by a narrower fallback — process start time joined on scope and directory — which
**refuses when two windows share a scope and a directory**, since showing the wrong
session's transcript is worse than showing none. Open the session's row and restart
the window from there, and it resolves exactly from then on.

A read view showing one short exchange that never advances is a third state, and it
is not a stall: the window's pane id was claimed by a headless `claude -p` spawned
inside it, which inherits `TMUX_PANE` like any child process. The next SessionStart
in that window takes the key back.

A window that has been identified but has written nothing is a different state,
and the view says so plainly rather than reporting the refusal above: Claude Code
creates the transcript on the first turn, so a freshly spawned window has none
until someone types into it. Send it a message and the feed starts.

### Media

**What a session made shows in its feed, at the turn that made it.** The server finds
media in the transcript: a picture a tool returned (a `Read` of a PNG, an MCP export),
a file a `Write` created, the output a render command names, a path the assistant's
prose names, and links. A file a tool call made is drawn under the prose that follows
it in the same turn — the reply that says "here is the title card" — and stays under
the tool call only while no prose has followed. Pictures, a video's poster frame and a
PDF's first page are tiles: one or two to a turn at half width, three at a third, and
past three the third tile is "N more", which opens the media list on that turn.
Decks, documents, sheets and HTML pages are one-line chips led by the word for what
they are. Directory listings are not media: only a command shaped like a producer
(`render`, `ffmpeg`, `-o`, `>`…) contributes the paths it prints.

**`media N` in the header opens the session's media list**, newest first and grouped
by turn, with filters by kind and a "jump to turn" on each group. On a phone it is a
sheet over the feed; on a desktop it docks as a 400 px panel beside it. A numbered
sequence (four or more pictures from one item whose names differ only in a run of
digits, such as a render's `frame-001` … `frame-031`) folds to one row with a stacked
thumbnail and its count; tapping it opens the viewer on the first and swipes through
the rest. Any other pictures are a row each, however many came from one item.

**One viewer opens everything the app can show**: pictures with pinch-zoom and a swipe
to the next one, video and audio in the device's own player, a PDF as page images on a
phone and in the browser's own viewer on a desktop, and a session's HTML page in a
sandboxed frame. The installed PWA has no back bar, so every overlay pushes a history
entry and Android's back gesture closes it. On a desktop the viewer is a lightbox:
`Esc` closes it, the arrow keys step and space plays. A deck or a document has no
preview on a box without LibreOffice, so it opens a sheet that downloads it for the
phone's own app or puts "Export it as a PDF" into the composer, unsent.

**The states say what they are.** A file that is not on disk is an empty outlined
tile, and its words follow what the transcript proves, the same in the feed and the
list: one the transcript proves existed — a `Write`, `Edit` or `Read` that succeeded,
or a pasted picture whose source file it names — and that has since gone reads "no
longer at this path"; any other path — one a command or a reply named — reads "no file
at this path", because nothing shows it was ever there. A render whose output is not on disk yet is
a "rendering" card naming the path; it turns into the tile when the file lands, which
the server checks on every poll because a render moved to the background writes
nothing to the transcript when it finishes. "Rendering" is inferred — a producer
command named an output that does not exist yet — and there is no progress figure,
because the transcript has none; a call that ends without its file falls back to "no
file at this path". Video at or over 100 MB is captioned as streaming, and every file
is served with byte ranges, so seeking a large capture on a phone fetches what it
plays.

**The transcript is the allowlist.** `GET /api/media/file|thumb|page` take a window
index, the session id and a media id the feed minted, never a path, and refuse an id
the window's current session did not produce. The one widening is a session's HTML
page, which may load files beneath its own directory (pictures, CSS, scripts, fonts)
so a contact sheet's frames resolve: at most three directories down, nothing above
the page's directory, nothing through a dotted segment, no dotfile, and nothing at all
for a page written straight into the home directory, `/tmp` or `/`. Pages and SVGs are sent under a `Content-Security-Policy:
sandbox` header without `allow-same-origin`, so whatever a page runs has an opaque
origin and cannot call the console's API, whether it is in the viewer's frame or a tab
of its own. Previews are made with ffmpeg and poppler and cached under
`~/.thalamus/console/thumbs/`, keyed by path, size and mtime; without those tools a
tile has no preview and still opens.

**Attaching.** The picture button beside the composer — or, on a desktop, pasting or
dropping a file anywhere on a session — uploads the file to
`~/.thalamus/console/uploads/` under its own name. It waits in a tray above the input
with its progress; SEND stays disabled until every upload has finished or been
removed. Nothing reaches the session until SEND, which types the text and then the
attachments' paths. A picture's path is delivered to Claude Code as a bracketed paste,
which is what makes it attach the image — typed, the path stays text — and a short
pause follows before the Enter, without which the submit is
lost.<!-- (A0277, cites-as-live) -->
Any other file goes in as its path, for the session to read when asked. `/api/send`
attaches only files under the uploads directory.

**＋ opens a window**, of one of two kinds. Pick the kind first; the directory
picker is the only thing the two share.

**A session**: pick an expert scope, a harness, a directory, and a room, and the server
opens a detached pinned window there. The scope decides which memory it reads and
writes; the directory decides what the work is about. See
[concepts.md](concepts.md#the-federation-contract) for what that pairing means. Starred
directories sort first. The `star` button at the right of the Directory heading toggles
the star on the highlighted chip, and the server keeps the set in the file
`thalamus console` names — `~/.thalamus/console/favorites.json` — so a star set from the
phone is the one the desktop sees and it survives a
restart.<!-- (A0151, cites-as-live) -->
`--dir` seeds the list until the first star is toggled; after that the file is the whole
list.

**The harness row is `LAUNCH_SHAPES`**, sent by `/api/spawn-options` rather than held
by the client, because that table is also what a spawn request is validated against —
a chip the phone invented would be refused after the tap. Each entry carries whether
that harness's pin has a persona, and the sheet prints the caveat when it does not:
a Cursor window routes its memory and holds its boundary but never reads the expert's
charter, which is a different object from a Claude Code pin ([concepts.md](concepts.md))
and is invisible once the window exists. A request that names no harness gets Claude
Code — the endpoint is driven by hand over the tailnet too.

**A shell**: a plain terminal — tmux's login shell, in the directory you pick, with
no scope, no harness, no room and no agent in it. It is what the console is for when
the thing you need is a command line: it appears on the roster like any other window,
the composer types into it, and the terminal view shows what it prints. The window is
created with **no command at all**, which is what keeps everything downstream from
taking it for a session — there is no transcript to read, no permission mode to set,
nothing to distil, and the roster files shells in their own group at the bottom
rather than implying they are sessions missing a project.

Its lifecycle buttons do something different, and they say so before they act.
`restart` kills the shell and opens a fresh one in the same directory, immediately;
`close` removes the window, immediately. Neither waits out the four-minute grace
budget an agent gets, because that budget exists to let SessionEnd distil and a shell
has no SessionEnd — typing `/exit` at a bash prompt only prints `command not found`.
Anything running in the window stops.

A shell needs a roster session to be opened in and will not create one: `new-session`
would put the shell at the lowest window index, which is the anchor the console
references and nothing can close. Bring the roster up first. The kind row itself
appears only when the server advertises that it can open one, so a console whose
Python has not been restarted since this shipped shows the sheet it always showed
rather than a button that 404s.

**Distillation is a state of a session, not a list of its own**, and it is drawn on
that session's roster row. Ending a session and distilling it are not the same
event: `/exit` fires SessionEnd, which launches `thalamus extract` *detached* and
lets the window go, so the memory is written minutes later by a process with no
window and no other place to report itself. The record routinely outlives its
window, and a row then renders from the record alone.

- **distilling** — the elapsed time in the state slot. Typical is two to four
  minutes.
- **stalled** — past twenty minutes with nothing written. It keeps the ordinary row
  geometry because the process may still finish.
- **abandoned** — past an hour, three times the stall clock. It cannot still be
  running, so the row takes the terminal band. Both promotions are derived from the
  log's last write on every scan, so a console that has been up for weeks ages a row
  exactly as a freshly started one does.<!-- (A0155, cites-as-live) -->
- **failed** — the band, with the reason from the extract log verbatim. This is the
  case worth having: a failed extraction exits *zero*, so nothing else on the box
  would ever mention that a conversation was not recorded. A crash — an exception
  escaping `extract` — reads the same band and is named by the exception it died on,
  rather than being left to the stall clock, which would wait twenty minutes and then
  report a process that died in its first seconds as one that had gone
  quiet.<!-- (A0178, cites-as-live) -->
- **never distilled** — the band, for a window killed before SessionEnd could run.
  Only a close or a restart that outlives the four-minute grace budget writes one.
  The window is identified by its tmux `@N` for the whole of that wait, because an
  index is not an identity: `tmux display` resolves an index that no longer exists
  to the session's *active* window and exits 0, so a poll keyed on the index would
  never see its own window leave, and would report every clean close as a kill.

A clean finish is served as no record at all, so **success is drawn as nothing** and
the absence is unambiguous once every other outcome draws something. Two endings
count as clean without distilling anything: a session with no substantive exchange,
and a window that was never touched at all. Claude Code writes the transcript at the
first interaction rather than at session start, so an untouched window leaves none
and SessionEnd stops before extract runs — the missing file is the evidence that
there was no conversation, not that one was lost. `/exit` is itself an interaction,
so a session closed from the console always leaves a transcript and never lands here. A banded row
stays until dismissed: if it vanished on the next poll the failure would evaporate,
and it has to still be there hours later when someone next looks.

Only sessions in the pin ledger are counted: subagents fire SessionEnd too and
always fail (they have no transcript of their own), but they never write a ledger
entry, which is what separates them from real sessions. Dismissals live in
`~/.thalamus/console/distill-dismissed.json`, counted in distillation runs rather
than stamped in time, so a session that distills again later and fails again comes
back — while the `thalamus eval sync` output the hook appends a few seconds behind
extract does not bounce a row you just dismissed.

**Rooms** are the third choice on that sheet, and default to `solo`. A room is a
private roster: its members can see and message each other and nobody else, which
is a boundary in the harness itself rather than a convention
([concepts.md](concepts.md#rooms)). Tapping `+ new` and naming one is all it takes
to create it — the launcher provisions the room the first time a member enters, so
there is no setup step that needs a keyboard.

A room member's row takes its colour from the **room** rather than its scope, so
co-membership is what reads at a glance: two `homelab` sessions in different rooms
are different colours, and a room's `main` and `literature` are the same one. A ◈
marks the row, since six palette entries cannot promise two rooms different colours,
and the room bar appears above the mirror so you can narrow to one collaboration.

**Selecting one room adds a `✎ say` button**, which opens a composer addressed to the
whole room rather than to a window. It appears only for a single named room — `any` and
`solo` name nothing a message could be sent to, and offering it there would invite a
fan-out across the boundary a room is.

The room composer behaves differently from the pane composer, and the difference is
worth knowing before you use it. Every member is checked *before* any of them is
written to, and a member sitting on a permission prompt is **refused rather than sent
into**: text typed into that window would be discarded and the Enter after it would
answer the prompt instead. One unreachable member refuses the whole message, because a
half-delivered announcement makes the silence of the members who missed it
indistinguishable from a considered "not mine". `deliver to whoever is reachable`
overrides that and records who missed it; `check only` runs the whole check and sends
nothing.

The ordinary pane composer keeps no such check, deliberately — it types into the window
you are watching, where answering a permission prompt yourself is the point.

**Per-session controls live on the session's own row**, revealed by opening it —
opening a row is the operator expressing intent about that session, and that
discontinuity is what guards the controls rather than putting them out of reach.
The two are the same size and differ by outline, because shipping the more final
action as the smaller target is how a mis-tap happens.

- **restart** replaces a window's claude process. MCP servers arm *per process*, so
  this is how a server or env change takes effect; a hook edit reaches a Claude
  Code window without one.<!-- (A0257, cites-as-live) --> It
  sends `/exit` — which fires SessionEnd, so the session distills to memory
  normally — waits up to 4 minutes for it, then respawns the window with its
  original command and `THALAMUS_SCOPE` intact. Only a session that hangs past the
  budget gets force-killed, and that one skips distillation. A window that has
  ended offers **revive** in the same place.
- **close** ends a session the same graceful way and removes its window. The
  anchor (the lowest-indexed window) can't be closed: it's the console's reference
  directory and the last thing keeping the roster non-empty.

**⚙ is the admin sheet**, and it holds what is not a per-session act:

- **roster sync** recreates the session and its `main` anchor if either is gone, and
  touches nothing already running.
- **restart all** recycles every window in sequence, which is N irreversible losses
  behind one confirm. It sits in its own section with its own shape rather than
  beside `roster sync`, and its confirm enumerates the count and the groups it will
  hit, read from the same grouping the roster renders.
- **Launch posture** sets what a *newly launched* session starts with, per harness,
  from the ordered options that harness declares (`harness/launcher.py`). Each option
  shows what it gives up, because a posture can only be weighed against its cost if
  the cost is on screen. There are no free-text fields anywhere in this section: a
  value nothing can check is a policy the panel cannot promise to honour.

  A posture looser than the harness's default takes two taps — the rung, then either
  a lifetime (`for 1 day`) or `until I turn it off`. Given a lifetime it **reverts on
  its own**; the expiry is offered rather than forced, because this panel is passed
  through often enough that the setting is re-decided in the normal course of work.
  Tightening is one tap and is refused a lifetime outright — a posture reverting
  toward *more* permission on a timer is the same failure with its sign flipped.
  Every change lands a row in `~/.thalamus/launch/policy.jsonl` with its direction,
  so "when did this box become permissive" has an answer.

  Flags ride the argv and the argv is fixed when a window is created — a recycle
  re-runs the *creation* command — so a posture change cannot reach a running session.
  Windows still on an older argv are badged **old posture**, and the restart button on
  the same row is the fix.
- **Extraction** picks which coding-agent CLI calls a model on your behalf, and on which
  model — a separate budget question from the launch posture above, because neither pass
  is something you wait on and neither need run on the same allowance as your interactive
  sessions. Two cards, because they are two budgets: **distillation** is one pass per
  ended session, and **ingestion** is one pass *per chunk* of a procured document, so a
  single paper can cost what a day of distillation does.

  Distillation defaults to `follow the session` — each session distills through the CLI
  that wrote it. Ingestion defaults to `follow distillation`, and the card names what that
  resolves to right now, so "follow distillation" is never the last word on screen. Set
  ingestion on its own to move the expensive pass without moving the cheap one. Models come
  from a closed list per CLI (`harness/agents.py`). Codex's is its live catalog — the
  models it lists for selection, in its own priority order, minus any past their
  retirement date — re-read when codex is updated or re-fetches the catalog, with the
  pinned list standing in when codex is absent.<!-- (A0164, cites-as-live) -->
  `--model` on either command takes any slug the vendor accepts if you need one the panel
  does not carry. `local`'s list is the
  one configured model, because a local server serves whatever has been pulled onto the
  box and there is no catalog command that is the same across llama.cpp, vLLM and ollama.

  An extractor that is not reachable is shown and disabled rather than omitted, and
  choosing one is refused. Reachable means on PATH for a spawned CLI and answering for a
  served model (`local`, an OpenAI-compatible endpoint rather than an editor); the second
  is the stronger check, since an installed binary can still be unauthenticated while a
  server that answers is serving. Running a pass through an extractor that is not there
  does not fail loudly —
  distillation fails inside the detached job SessionEnd forks, and the session is simply
  never distilled. A choice whose CLI disappears later is kept, reported, and stepped back
  to whatever the pass would have done unset.

  Each option states what it gives up. Only Claude Code prices its own headless run, and
  `thalamus eval cost` buckets both passes by reading that sandbox's own transcript — so
  routing a pass elsewhere does not shrink the extraction spend that report shows, it
  removes it from the report. Every change lands a row in
  `~/.thalamus/extractor/policy.jsonl`, naming the pass it moved; since the graph records
  the harness that *wrote* a session and not the one that extracted it, and a Source
  records no extractor at all, that ledger is the only thing that can say which model
  produced a given week's claims.

  Unlike a posture, this needs no restart to take. A posture rides the argv and is fixed
  when a window is created; this is read when the pass runs, so a window already open
  adopts it at the moment it ends.
- **Services** is hidden unless you named units with `--service` (below).
- **Build** states which commit the console is serving, and offers the deploy that
  moves it onto the next one. Present whenever the console runs from a checkout.

Restarting or closing the session you're *reading* ends that conversation, so the
prompt for the viewed window is worded more sharply than the others.

### On a desktop browser

At a fine pointer and ≥900px the client switches engines: keystrokes go straight
to the pane as you type (`keys: direct`, toggleable), paste goes through, and the
poll speeds up while you're typing. `full` is fullscreen. The phone surface is
deliberately untouched by all of it — it's the one whose failure mode is
relaunching an app from a home screen.

Keystrokes are coalesced before they leave the browser, and a held key is the case
that forces it: repeat fires at roughly 30/s, sends are serialised to preserve
order, and one request per repeat would still be draining after the key came up.
Typed characters batch into one send per 24ms window; a run of the same named key
becomes one request carrying a count, replayed inside tmux with `send-keys -N`.
So holding backspace costs a couple of round trips rather than a hundred. The
count is clamped server-side as well as client-side — it arrives over an
unauthenticated loopback API, and nothing reachable there should be able to ask
for unbounded work.

With `--frames`, the desktop surface can also render the pane inside a panel drawn
in a background image — `frame` toggles (F12), `▸` cycles (F9). Off by default, and
when it is off neither the controls nor the key bindings exist; no artwork ships
with it. The file `--frames` points at names each image and the panel rectangle to
draw the pane inside; `frames()` in `thalamus_console/server.py` is both the parser and the
statement of the format.

### Sheets pull down to close

Every surface that draws a grabber bar at its top closes when it is dragged down: the
finding sheet, the pair and whole-change sheets and the add-widget sheet on the board,
the document sheet, and the roster, which pulls down onto the session it came up over.
A touch drag starts anywhere on a sheet whose content is scrolled to its top (on the
roster, from its header only, so a pull on the list stays the browser's); a mouse drags
the bar. The sheet follows the finger and closes past a quarter of its height or on a
quick flick, and springs back otherwise.<!-- (A0288, cites-as-live) --> The bar is drawn on the phone surface only —
below 1024px on the board and the jobs page, off the desktop engine on the session
page — and where it is not drawn the drag is off.<!-- (A0288, cites-as-live) --> `static/sheet.js` is the one
implementation; `tests/js/sheet.test.mjs` fails on a bar class that is drawn without
it or shown on a desktop.

### Install it to your home screen

On a secure origin, Chrome offers an install prompt and the app gets its own icon,
no browser chrome, and an offline shell. iOS Safari never offers the prompt: use
Share → *Add to Home Screen*. The service worker caches the shell network-first,
so the app is always the latest version when the server is reachable, and shows
the cached shell rather than a browser error page when it isn't. API calls are
never cached — a stale pane would be a lie.

---

### Jobs

With `--jobs-source` set, the header carries a **jobs** link. It opens pages for
whatever program runs your scheduled jobs: the jobs and their last state, one job's
stages for a chosen run, its history by commit, a tuned change's replay-gate receipt
with the diff, a run's telemetry, its kept findings to rate and the ones its checks set
aside, its raw stream in words, and the repository's commits. A finding leads with its
plain headline and why it matters, then what it rests on in one line — a quote, a
small bar chart or the first of what shipped — where the job sent evidence; tapping it
opens all of it in a sheet, and tapping that line opens the sheet at the
evidence.<!-- (A0276, cites-as-live) -->
Rating one
(Useful, Not worth it, Incorrect, or whatever verdicts the source serves) saves at once
and opens a panel of reasons and a note, the same on the board, in the sheet and on the
run page. Closing the panel any way but **Skip reasons** keeps what was picked, and a
rated finding shows what you said under its buttons, with **Edit**. On a window 1024 px wide or more the list is a canvas
instead: the jobs as a graph from sources to the phone, a version lane, and an inspector.

The console knows nothing about that program. It forwards `/api/jobs/<path>` to
`<source>/v1/console/<path>` and attaches the token itself, so the token never reaches
the browser.<!-- (A0262, cites-as-live) -->
A write (run now, replay, revert, a label, the auto-apply switch) is forwarded only after
the same Origin check every other write here passes, so a page on another origin, or a
sandboxed frame, cannot reach the source through the console.<!-- (A0263, cites-as-live) -->
A run that committed something says, between its tiles and its findings, where those
commits went: a sensorium job commits on its own branch, `jobs/<name>`, and merges into
main from there. The card names the feature rather than the branch (**Library edits can't
merge by themselves**, **Library additions are waiting**), the files in the way, since
when, and the branch and commit in a mono line. A branch waiting on edits in progress in
the checkout of main has **Try merging now**, and its mono line says when the next job
run in that repository will try again; one that clashes with main has **Send to
<scope>**, to the scope its job names, and **See both changes ›**, which shows, file by
file, what main changed and what the branch changed, with the merge command for doing it
by hand at the foot. A tuning or A/B branch is headed by the jobs it changes
(**career-roles-review tuning**). Under it, **Other job branches in <repo>** lists the
repository's other unmerged branches, one line each, and the branches this run merged
(**Library additions are in main · merged 3 commits as 5be21a0**). A tuned change whose
commit is only on a job branch opens with **Not live yet** above its replay gate, and its
Revert stays disabled, saying the commit is only on that branch, until it merges.

The source composes every word the pages show and sends a status as a word and a tone;
the pages print the word, except where a job branch stands: the source sends that as
facts and flags, and the page words them the one way the jobs pages and the board share. The paths and shapes a source answers with are in
[console-jobs-source.md](console-jobs-source.md).

### The board

The **board** link opens a page of widgets over the same source: a number with a
comparison, a series, a table, the newest raw events, findings to rate, a switch or
a run button, a note, an app, a pair to judge, a scope's changes being tested, or what qe found. Each widget ends with where its numbers come from, in
words, linking the job that writes them; in edit mode that line names the table and
columns instead.<!-- (A0273, cites-as-live) -->
The range chip sets the window a series and the findings inbox cover. The scope chip
shows only the widgets whose source belongs to that scope; when none does, the board
says so and offers **edit**.
**edit** adds, edits and removes widgets. On a
desktop-width window, edit mode is a four-column grid: drag a widget by its handle,
and resize it from its corner. **Done** saves the layout to the source. If someone
else saved first, the board reloads and says so.

A pair widget shows two runs of one job on the same input as **First run** and
**Second run**, in an order the source picks, and never says which setup wrote which.
Each run shows the headlines only it found, and one line for what both found. Tapping
a run opens both in a sheet, one at a time, behind a switch you can also swipe. **First
run**, **About the same** or **Second run**, on the card or at the foot of the sheet,
saves the pick at once and offers an optional note. A judged pair stays on the card on
that device, even after a reload, until you tap **Next pair**.

When a change a retro proposed ships by itself, a card at the top of its scope's board
says so until you tap **Undo** or **Keep it**. After Undo it says the job is back to how
it ran before. While the commit it made is only on its job branch, the card says **Not
live yet** and where that branch stands, and Undo is disabled until it merges. **See the change ›** opens the change in full: what it takes out and
puts in, why the retro proposed it, how your judged pairs split, and how close the test
is to shipping by itself. A change still under test has **Ship it** and **Drop it**.
A changes widget lists one scope's changes: the open ones first, each with where it
stands, then the closed ones behind **+ N closed ›**. Any of them opens in full from
there. A change that can't be tested on pairs of runs waits for your yes or no.

An app widget is a small page a person or a job built, such as a trainer that runs a
chess engine in the page. The board runs it in a frame sandboxed to scripts alone,
so it has an opaque origin. The board acts on a message only when it comes from one of
its own app frames, and it identifies the app by the frame that sent it, never by
anything the message says.<!-- (A0264, cites-as-live) -->
The app gets only the fields its grant names, and it writes back only through the
board. The page's own policy keeps a frame from navigating to another origin.

An app whose grant names `sessions` for a kind of item can talk with a pinned session
about one of its items, such as the career journal's **Ask about this entry**. The board
starts the session, relays its replies, suggestions and scratch views to the app's page,
and relays what the session points at in the entry; the page never reaches the console
itself. A question goes, and a session starts, only when you have just tapped in the
page.<!-- (A0289, cites-as-live) -->
**Open in console** opens the console at `?session=<id>`, which opens that session's
window.

Above the widgets, **Job commits not in main yet** lists every job branch main does not
hold, in every repository a job lands in: the ones that need you first (a clash with main,
or a branch that has waited longer than its job allows), then the oldest. Each row has its
feature's heading, one sentence naming the file, a mono line with the repository and since
when, and at most one push: **Send to <scope>** for a clash, **Try merging now** for a
waiting branch that needs you. A branch that only waits has a muted rule and no push; it
merges by itself the next time a job runs in that repository, and the row says when that
is. With none, the widget says **Every job's commits are in main**, how many job branches
there are and when it last looked.<!-- (A0293, cites-as-live) -->
A branch you send becomes the findings widget's card below, changing in place: the scope
on it, with **Watch the session** and **Stop**; a question only you can answer, with at
most two answers as buttons and **Reply ›** beside them; then merged, with **Undo the
merge (N commits)** in the outline style, which stays on the board for a day. An Undo
the repository refuses says so on the card, in red, with its reason. The same card is on
the run page. The widget is not part of the layout and shows under every scope.

A findings widget lists what qe found and reproduced, one card each: the finding in
one plain sentence, whether qe's test is on master or still in a pull request, and **Send
to <scope>** with the reason that scope owns it (**Someone else ›** picks another). When
the source has more to say than that sentence, **Read more** opens the rest under it and
**Show less** folds it again.<!-- (A0294, cites-as-live) --> After
Send the card changes in place: the scope at work and what it is doing now, with **Watch
the session** and **Stop**; **Fix ready to merge** with the checks that passed, and
**Merge** and **See the change**; or **<scope> needs you** with the decision that is
yours. A merged fix reads **Merged · not deployed**. Send, Stop, Merge and an answer run
only from your tap. The widget shows three found cards unless edit sets another number,
the ones that can be sent first, and says how many it is leaving out (**18 more ›**), which
opens the rest the way the inbox's line does. A card that is working, needs you, has a fix
ready or is merging is never left out: those sit above the found cards, the one that needs
you first.<!-- (A0290, cites-as-live) -->

### Claude sessions from the board

A board item can start a pinned session that already holds it: a journal entry (the
scope that wrote the journal), a qe finding (the scope that owns the code) or a chess
game (the `chess` scope; see "A chess game" below). The session
is an ordinary roster window; nothing marks it except a **binding** (`bs-<12 hex>`) that
rides the window's argv as `THALAMUS_BOARD_BINDING`, so it survives a restart, and that the
SessionStart hook copies into the pin-ledger row as `board_binding`. The console finds the
session again from the item by that row's pane. Its records are under
`~/.thalamus/board/` and `thalamus_console/board_sessions.py` is their only writer.

The routes, all under `/api/board/` (writes pass the Origin gate like every write here):

| Route | What it does |
|---|---|
| `GET session?kind=&id=` | the binding for an item, whether its window is live, whether it is blocked on a prompt |
| `POST session` | start (or return) the session for `{item: {kind, id}, via}`; the facts and seed come from the jobs source's `board/items/<kind>/<id>` |
| `GET session/<b>/feed?after=` | the conversation: the read view's prose turns plus the events the session's tools wrote |
| `POST session/<b>/say` | type a message into the session; refused with 409 while the window waits on a prompt, because typing there answers it |
| `POST session/<b>/tool/<name>` | what the session's `board_*` tools call |
| `GET dispatch?ids=&kind=` | the card text of each dispatch of `kind` (`qe-finding`, the default, or `job-branch`), composed here, with its `rank` on the board (0 needs you, 1 working, fix ready or merging, 2 a merged job branch for a day, null otherwise); with no `ids`, every dispatch whose rank is not null |
| `POST dispatch`, `dispatch/<id>/stop`, `/merge`, `/say`, `/undo` | send an item (`{finding}` for a qe finding, `{kind: "job-branch", id}` for a branch), stop it, merge a qe fix, answer it, undo a merged branch; `kind` rides in the body or the query and is a qe finding when absent |
| `GET dispatch/<id>/diff` | the change as unified diff, or the pull request once there is one |

The session's tools (`board_point`, `board_suggest`, `board_scratch` for a journal entry;
`board_note`, `board_needs_you` for a finding) exist only in a session started from the board.
A view or mark the session points at must be one the entry declared; a scratch view is
checked and stored by the jobs source and never becomes part of the entry.

#### A chess game

A `chess-game` item is one chess.com game under review, started from the chess app's
"Talk to the coach" buttons (the game's summary, or one move of its review). Its id is the
game's lower-case uuid, with `_<ply>` appended when asked from a move (`ply` 0 is the start,
1 after White's first move, at most 999, no leading zero); the console and the page both
match it whole.<!-- (A0306, cites-as-live) --> Each id is its own item, so a question from
move 23 and one from the summary are two sessions. The kickoff is empty, as for a journal
entry: the app's question is the first turn. The seed, the directory and the owning scope
come from the jobs source's `board/items/chess-game/<id>` (the item resolver, in
`docs/console-jobs-source.md`); the console puts its fixed coach header around the seed.

The session's tools are `board_draw` and `board_suggest`. `board_draw` moves things on the
app's board and is accepted only from a session bound to a `chess-game` item; every field is
checked before an event is written and every event is stamped `by: "coach"`, so the app can
draw a coach move apart from the game's own.<!-- (A0305, cites-as-live) --> The event is
`{type: "draw", by: "coach", clear?, position?, play?, arrows?, squares?}`, applied in that
order:

| Field | Value |
|---|---|
| `clear` | `all`, `arrows` or `squares`: what to remove first |
| `position` | `{fen}` (a FEN of the coach's own: eight ranks, one king a side, six fields, at most 100 characters) or `{ply}` (a ply 0 to 999 of the game the item names) |
| `play` | 1 to 40 UCI moves (`e2e4`, `e7e8q`), played from the position shown after `position`, and drawn as the coach's line; one that is illegal there is the app's to refuse |
| `arrows` | 1 to 16 of `{from, to, role}` |
| `squares` | 1 to 16 of `{square, role}` |

`role` is `good`, `bad`, `idea` or `warn`, the four colours of the PGN `[%cal]` and `[%csl]`
comment commands lichess and chess.com read (green, red, blue, yellow). The board page relays
each event once per page to the app's frame as `session/draw` (the fields above, re-checked
by the page), and the same events are in `session/items` with role `draw`, so a frame that
opens late rebuilds the annotations from the items in order.

A dispatched finding has one record and one writer. It moves
`working`, `needs_you`, `fix_ready`, `merging`, `done` or `stopped` only through the table in
`board_dispatch.py`. A watcher thread measures: qe's check must exit with the code that
means the test now passes, every gate in the finding's `fix.gates` must pass, and the diff must
touch nothing `config/ownership.json` gives another scope. Then a `qe` session marks qe's test
fixed on the same branch, and only then is the fix ready. The session reports no state;
a refusal by a guard (`~/.thalamus/guards/`), a window waiting on a prompt for more than 90
seconds, a session that ended, or three failed measurements each put the record in `needs_you`,
and entering `needs_you` is the only thing that posts a notification to the source. Merge
pushes the branch and opens the pull request; the watcher merges it once GitHub reads it
mergeable, which needs no auto-merge setting on the repository, and it is `done` only when
GitHub says so. A failed check, a conflict, a refused merge, or a pull request GitHub still
blocks after every check has finished puts it in `needs_you`, and that need clears by itself
if the pull request is then merged by hand.<!-- (A0307, cites-as-live) -->
Nothing here deploys. Worktrees for a fix sit under `<checkout>/.claude/worktrees/`, and a
fix's worktree and branch are removed once its merge is `done`.

The same table and the same watcher carry a second kind, a sensorium job branch in conflict
with main (`job-branch`, id `<repo>--<job>`). Its record is under `dispatch/job-branch/<id>.json`
(a qe finding's is `dispatch/<id>.json`). What differs is the `plan` the item's provider gives
in place of qe's `fix`: `land: branch` and `auto_land: true`, so a resolved branch skips
`fix_ready` and merges at once. Every git write on the instance's repository is a call to the
jobs source (`landing/<id>/prepare`, `accept`, `release`); the console keeps the session,
runs the plan's `checks` in the worktree and compares them with the same checks run on main
when the dispatch began, passing a failure only where main failed the same way. A resolution
the source takes in lands as `merging`, then `done` once the commit is on main; a branch
that waits on the operator's uncommitted edits at that moment is muted, pushes nothing and
clears by itself. A branch not in conflict is never sent (the source answers 409). Undo
(`dispatch/<id>/undo`) takes the merge back off main and answers a refusal as data. A
conflict nobody has sent is pushed once per episode when its job's `landing.escalate` makes
it a row that needs the operator (`escalate` in the watcher, every minute).

## Keeping it running

The console runs under whatever supervises processes on the box — systemd on Linux,
launchd on macOS — and the admin sheet's Services section drives both: `--service`
names a systemd `--user` unit or a launchd label, `restart` and **INFRA → Build →
deploy** work the same on either, and a host with neither reports `no service manager`
in place of a state rather than hiding the control. A macOS cell also serves the shell
and passes both asset checks on every pull request and every push to master (`.github/workflows/qe-macos.yml`).

### Linux

A user unit, so it starts with your session and restarts if it dies.

**Every unit and command on this page assumes the checkout is at `~/code/thalamus`.**
`%h` is your home directory and systemd expands it, but `code/thalamus` is an
assumption it takes on faith — so a unit pasted unchanged on a checkout that lives
somewhere else starts cleanly and fails at `ExecStart`, naming a path you never typed.
Substitute your own path wherever one appears below.

```ini
# ~/.config/systemd/user/thalamus-console.service
[Unit]
Description=Thalamus console — tmux bridge for the pinned roster
After=default.target

[Service]
Type=simple
WorkingDirectory=%h/code/thalamus
# PATH must be pinned, not inherited — see "Pin PATH in the unit" below.
Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=%h/code/thalamus/.venv/bin/thalamus console --service thalamus-console.service
# The console creates the tmux session, so the tmux server is in this unit's cgroup.
KillMode=process
Restart=on-failure
RestartSec=2

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now thalamus-console
loginctl enable-linger $USER     # so it survives logout / starts at boot
```

**It is a *user* unit.** Without `--user`, `systemctl is-active` reports
`inactive` while the console is plainly serving, and `restart` hangs asking for a
root password it will never get.

### macOS

A LaunchAgent in `~/Library/LaunchAgents`, which is the domain the console restarts
into:

```xml
<!-- ~/Library/LaunchAgents/com.thalamus.console.plist -->
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>            <string>com.thalamus.console</string>
  <key>WorkingDirectory</key> <string>/Users/you/code/thalamus</string>
  <key>ProgramArguments</key>
  <array>
    <string>/Users/you/code/thalamus/.venv/bin/thalamus</string>
    <string>console</string>
    <string>--service</string>
    <string>com.thalamus.console</string>
  </array>
  <!-- PATH must be pinned, not inherited — see "Pin PATH in the unit" below. An
       agent gets launchd's PATH, which does not carry ~/.local/bin. -->
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>/Users/you/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
  </dict>
  <key>RunAtLoad</key>  <true/>
  <key>KeepAlive</key>  <true/>
</dict>
</plist>
```

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.thalamus.console.plist
launchctl kickstart -k gui/$(id -u)/com.thalamus.console   # what the sheet's restart runs
```

**The label is what `--service` takes**, and it is also how the console recognises
itself: launchd stamps `XPC_SERVICE_NAME` on every process it starts, so a console
running as this agent knows which of its managed units is the one hosting the page and
deploy can restart it. Started by hand from a terminal it inherits the *terminal's*
XPC name instead, recognises that it is not a job, and says what to restart by hand —
the same refusal a Linux console makes when it finds itself in a `.scope`.

**`bootstrap` is once, `kickstart` is every time.** A plist that has never been
bootstrapped is not in the domain, and the sheet reports it as `not loaded` rather
than as a stopped service — that word means the label names nothing, which is a
config mistake and not a state.

### Merging is not deploying

The unit runs `.venv/bin/thalamus` out of `%h/code/thalamus`, and that venv is an
editable install: the console serves `packages/thalamus-console/src/thalamus_console/` **from the shared
checkout's working tree**, whatever branch it happens to be sitting on. Merging a PR
to `master` on GitHub changes nothing the phone can see. Two things have to move for
a merge to reach the phone, and they cover different halves. The checkout updates `static/` — `app.js`, `style.css` and
`index.html` are read from disk per request, so the client half goes live the moment
the files change. The restart updates `server.py`: the Python is loaded once at
process start, so a merged API change stays invisible until the unit recycles no
matter how current the tree is. A client built against a server field the running
process does not return renders as *nothing happened*.

Both moves are one action. **INFRA → Build → deploy** fast-forwards the checkout onto
its upstream, syncs the environment, and restarts the unit hosting the console, then
the page reloads onto what it now serves. By hand it is the same three commands:

```bash
git -C ~/code/thalamus pull --ff-only
uv sync --directory ~/code/thalamus --inexact --frozen
systemctl --user restart thalamus-console                  # Linux
launchctl kickstart -k gui/$(id -u)/com.thalamus.console   # macOS
```

**The sync is what makes a new package reachable.** The console itself is the
`thalamus-console` plugin, installed into `.venv` by `uv sync`, and so is every other
plugin. Restarted without a sync after a merge that changes `uv.lock` or adds a package
under `packages/`, the unit runs the new core against the old environment, and a
command that moved into a plugin the environment does not hold yet is not there —
`thalamus console` included, so the unit fails at start. Deploy runs
`uv sync --inexact --frozen` after every fast-forward, including one that moved
nothing, so a checkout pulled by hand without a sync is repaired by the next deploy.
`--frozen` installs what the pulled lockfile says without re-resolving it; `--inexact`
keeps the dev extras a plain `uv sync` would remove. `uv` is looked up on the unit's
PATH — one more reason to pin it (below). A sync that fails, or a `uv` that is not on
PATH, stops the deploy before the restart: the checkout has moved, the unit is left
running, and the INFRA log carries `uv`'s error. The sync runs only when the console
runs out of the checkout's own `.venv`; a console installed anywhere else is not the
checkout's to rewrite.<!-- (A0238, cites-as-live) -->

Deploy refuses rather than improvises. Uncommitted changes to tracked files, a
detached HEAD, a branch with no upstream, and a history that will not fast-forward
each stop it with git's own message and the checkout untouched — it stashes nothing,
discards nothing and merges nothing. A refusal is always something to go and fix, not
something to retry.

**Nothing here relies on remembering to check.** The console fetches the checkout's
remote every ten minutes (`--fetch-interval`) and serves what it is running at
`/api/build`: branch and commit, whether the tree is dirty, how far it is behind its
upstream, and whether the running process predates the code on disk. When either of
the last two is true, a bar appears above the roster carrying the server's own
sentence — the client prints `reason` and branches on `stale`, so which condition
leads is decided in one place — with the deploy button beside it.

Dismissing the bar is keyed to the state it was showing, not to the commit alone: a
checkout that sits still while the remote moves ahead keeps its sha, so a sha-keyed
dismissal would silence the bar permanently at the moment it starts being right. The
key folds in the behind-count and the process flag, which is what makes the next merge
raise it again. It is per-device, in `localStorage`.

The INFRA sheet states the commit whether or not anything is wrong with it, alongside
how long the process has been up and when the remote was last heard from — a panel
that appeared only when something was wrong would make "nothing to report" and "never
looked" the same picture. It reads the build off the `/api/admin` payload it already
fetches, so the sheet and the bar cannot disagree.

A fetch moves remote-tracking refs and touches nothing else — no working tree, no
branch, no index — so it is safe against a checkout other sessions are working in.
`--fetch-interval 0` turns the thread off, and `behind` then means only "behind as of
whenever somebody last fetched".

The service worker is not a suspect in a stale surface: the shell is fetched
network-first, so a reload always takes the newest files the server hands out.

The checkout the console reports on is the one its **code** is imported from, which is
not necessarily `--project-root`. That flag says where roster sync runs; this is a
fact about which tree produced the process answering the request. Installed from a
wheel rather than a checkout, `/api/build` reports `vcs: false`, there is nothing to
fast-forward, and the deploy button is not offered.

### Pin PATH in the unit

A tmux pane inherits the PATH of the *client that created the window* — which, for
a spawn from your phone, is the console process. A systemd user unit gets no
login-shell PATH, and **at boot** the user manager's PATH has no `~/.local/bin`,
which is where `claude` and `uv` live. A desktop login later adds it via
`import-environment`, so the box looks fine until it reboots unattended. A launchd
agent has the same hole and no such rescue: it gets launchd's own PATH, which carries
neither `~/.local/bin` nor `/opt/homebrew/bin`, at every start and not only at boot.

The failure is silent in every layer: `tmux new-window` returns 0 as soon as it has
forked, so a command that cannot exec leaves a window that dies instantly and is
reaped while tmux, `pin`, and the console all report success. It presents as
"spawning is broken" — and worse, the roster's anchor dies the same way, and with
no windows left the tmux server exits, taking the whole roster with it.

Hence `Environment=PATH=` in the unit and `EnvironmentVariables` in the plist, and
hence the console confirms a spawned window is still alive before reporting success.
Never trust an exit code alone here.

`--service thalamus-console.service` is what puts a unit in the admin sheet's
Services section. Listing the console's own unit there is the point: restarting it is
handed to the supervisor rather than run by the console, so the restart survives
killing the process that requested it. On Linux that is `systemd-run`, whose transient
unit escapes the console's own cgroup; on macOS it is `launchctl kickstart -k`, filed
from a process of its own session so launchd signalling the job cannot take the
request down with it. Name any other units you want reachable from your phone the same
way (`--service` repeats).

The tmux session outlives the console, and the console is what creates it: on
startup, when the session is missing, it creates it with the `main` anchor as its
first window. That is why the unit above carries `KillMode=process`. The tmux server
is forked by the console and stays in the unit's cgroup, and the default
`control-group` kills everything in that cgroup on stop: a `systemctl --user restart`
of the console, or the admin sheet's restart, would end every session with it.
Measured on systemd 255 with a tmux server forked by a transient unit: gone after
`stop` under the default, still running under `KillMode=process`.

**Whichever process creates the session defines window 0**, and the lowest-indexed
window is the anchor — un-closable, and the reference directory for roster sync.
A unit running bare `tmux -L thalamus new -A -s thalamus` (or a web terminal doing it
on first connect) puts a *shell* there if it runs before the console, and the shell
then outranks every real session for the life of the tmux server: roster sync adds
`main` beside it rather than reclaiming index 0, and **restart** on it types `/exit`
into a shell, so the recycle hangs its whole 4-minute grace. Start the console before
anything that attaches a terminal with `new -A`.

---

## Configuration

Everything that differs between machines is a flag. There is no config file, and
nothing about one operator's setup is baked into the code.

| Flag | Default | What it does |
|---|---|---|
| `--host` | `127.0.0.1` | Bind address. Off-loopback prints a warning — there's no auth here |
| `--port` | `8378` | Port |
| `--session` | `thalamus` | tmux session to drive |
| `--project-root` | this checkout | Where roster sync runs |
| `--dir PATH` | the project root | Seed the spawn picker's starred directories (repeatable); stars toggled in the picker replace the seed |
| `--scan ROOT` | the project root's parent | Offer every git repo one level under ROOT (repeatable) |
| `--service UNIT` | none | A unit the admin sheet may restart — a systemd `--user` unit, or a launchd label on macOS (repeatable) |
| `--frames PATH` | none | Frame-theme definitions for the desktop client (see "On a desktop browser") |
| `--allow-origin ORIGIN` | none | Also accept writes from this origin, for a proxy that rewrites `Host` (repeatable — see "What reachability does not cover") |
| `--allow-host NAME` | none | Also answer requests addressed to this hostname — a proxy's own domain. IP addresses, `localhost` and this machine's Tailscale name are always answered, any other name is refused; `*` answers every host (repeatable — see "What reachability does not cover") |
| `--fetch-interval MIN` | `10` | How often to fetch the checkout's remote, so "behind" is a fact rather than a report on the last manual fetch. `0` disables it |
| `--jobs-source URL` | none | The program that runs your scheduled jobs; the jobs pages read it (see "Jobs") |
| `--jobs-token-file PATH` | none | A file holding that program's bearer token |

The spawn picker's directory list is also the **whitelist**: a spawn request is
checked against the same computation that built the list, so the client can only
ever open a session somewhere it was offered. A shell is checked against the same
list, and for a sharper reason — that request hands the caller a shell.

### Running it without a checkout

The tmux bridge is stdlib-only and the expert layer is imported on use, so the
console runs under a bare `python3` with nothing else installed:

```bash
tmux -L thalamus new -d -s thalamus -n main
cd packages/thalamus-console/src && python3 -m thalamus_console.server
```

You get panes, input, keys, the composer and the whole client — and shells, which
are tmux and nothing else. What you don't get is the expert layer — the scope list
is empty, and spawn, roster sync and rooms report themselves unavailable rather than
failing to import. Nothing else changes.

This is not a supported-configuration matrix so much as a design constraint: one of
this server's jobs is restarting the unit that hosts it, so the fewer moving parts
between a tap and a tmux call, the better. Keeping the bare path working is what
keeps that true.

---

## How it works

`packages/thalamus-console/src/thalamus_console/` — `server.py`, `transcript.py` and `distill.py` plus
`static/`. Stdlib Python and a dependency-free client.

- **Stdlib `http.server`, not FastAPI** like thalamus-measure's pulse. One of its jobs
  is restarting the service unit hosting it; the fewer moving parts between a tap
  on a phone and a tmux call, the better.
- **The read view is a deferred import.** It reuses the harness's transcript
  parsing, so `transcript.py` is imported on use like the expert layer — a console
  running under a bare `python3` keeps the pane mirror and reports the read view
  unavailable rather than failing to start.
- **The transcript is read forward from a byte offset, never re-parsed.** Claude
  Code's JSONL is append-only: prefix bytes never change, the inode is stable, and
  mutable state (`mode`, `relocated`) is re-appended under last-wins semantics
  rather than rewritten. Tool result bodies stay on the server and are fetched only
  when a reader expands one — a real session's 276 items serialise to 278KB
  otherwise, against 30KB with the bodies split off.
- **Windows join to sessions by tmux pane id**, recorded in the pin ledger by the
  SessionStart hook. A window *index* renumbers when a window closes, and name,
  scope and directory are all routinely shared by two windows at once; the pane id
  is unique per window, stable for its life, and survives the respawn a recycle
  performs. Only an interactive session records one: everything a session spawns
  inherits its `TMUX_PANE`, so a `claude -p` run from a Bash tool is a full
  session holding a live window's join key, and last-row-wins would hand it the
  read view.
- **Distillation state is derived from the log, except the one state no log can
  hold.** The SessionEnd hook forks and exits, so there is no lockfile or pid file —
  the state machine is `~/.thalamus/logs/session-end-<session id>.log`, joined against the
  pin ledger to drop subagent residue (two thirds of the logs on a working box).
  It rides the poll the client already runs rather than getting a loop of its own,
  and is cached against (mtime, size) so a steady-state poll opens no file. States
  are `active`, `stalled`, `abandoned`, `error` and `unknown`; a clean `done` deletes
  its row, because success is silent.
  **`extract` has two clean endings and both must be recognised.** The summary line
  (`N extracted, M skipped, K failed`) is one; the other is a session with no
  substantive exchange, which is named, found, deliberately not distilled, and exits
  0 having printed no summary at all. Any future exit path that finishes without a
  summary line will be read as a stall — measured, that miss put two false rows on a
  four-row list. A `✗` failure marker is decided on its own for the same reason: a
  job that records a failure and then dies has failed, not hung.
  **A crash is read from the exit status, or from the traceback.** An exception
  escaping `extract` writes no ✗ and no summary at all, so the stall clock was the
  only thing judging it — and on this box it had judged every crash there ever was.
  `session-end.sh` records the non-zero status both in the log and in
  `hook-failures.log`; the codex hook checks no status and leaves only the traceback.
  Either one decides, and the row carries the exception line rather than the frames,
  which are this repo's own paths and name nothing on a
  phone.<!-- (A0178, cites-as-live) -->
  A traceback *below* a clean summary line is the chained `eval sync` dying after
  extract finished, so the session was distilled; the row stays in the band and
  reads `distilled; eval sync failed — <exception>`. Nothing needs re-distilling —
  the next session end's sync sweeps the backlog — but what sync died on is still
  worth seeing.<!-- (A0205, cites-as-live) -->
  A traceback under an `Exception ignored` line is neither: it is a finalizer Python
  reported and swallowed while the interpreter tore down, and it names a leaked
  object, not a fault, so it never decides a row or supplies its
  detail.<!-- (A0215, cites-as-live) -->
  **A log with no ending that predates the current boot was interrupted.** No process
  survives a reboot, so a job whose log stopped before `/proc/stat`'s `btime` is a
  distillation the shutdown killed, and the row is an error saying so rather than one
  the clock ages through `stalled` and `abandoned`.<!-- (A0216, cites-as-live) -->
  **The last run mark in a log decides the row.** A log holds one attempt per
  distillation rather than one state, so a re-distill that succeeds clears the crash
  above it, and one that crashes is not laundered by the summary above
  it.<!-- (A0156, cites-as-live) -->
  **A forced close or recycle kills the window before SessionEnd runs**, so
  `thalamus extract` never starts and no log is ever created — and a state machine
  whose only input is the artifact cannot report the artifact's absence. The console
  is the sole witness, because it is the thing that did it, so it appends a row to
  `~/.thalamus/console/distill-killed.jsonl` at the moment it forces. That row is
  what makes `unknown` distinguishable from success: without it a distillation that
  succeeded and one that never ran are the same pixels. A log that later appears for
  the same session overrules the row — the kill is an expectation, a log is evidence.
- **Errors and killed windows persist until dismissed**, tracked in
  `~/.thalamus/console/distill-dismissed.json`. Dismissal is per occurrence, never
  per class: an error row returns when the session distills again, and a killed
  window returns on the next kill, keyed on that kill's stamp.
- **A row carries what tmux cannot know, joined from the pin ledger by pane id**:
  `project` and `repo_root` (so rows group by the repository rather than by a cwd
  string — a checkout and a directory inside it are one project) and `started` (the
  session's own start, epoch seconds, converted at the boundary from the ledger's
  ISO stamp). Absent where the ledger has no value, never inferred from the cwd.
- **Whether a session is stopped waiting on a human is served, not computed by the
  client.** `thalamus_console/dispatch.py` owns what the state means and the harness's
  session descriptor owns the value; the console joins them to a window and reduces
  them to `observed`, `blocked`, `blocked_since`, `activity` and `activity_since`.
  **`observed` is the field to branch on.** Session descriptors are partitioned by
  config directory, so a console can be structurally unable to see a window's
  descriptor — measured on one box, the same roster resolved 7 of 9 windows from the
  host config directory and the complementary 2 of 9 from inside a collaboration. An
  unobserved window is `observed: false` with `blocked: null`, never `false`:
  reporting "not stuck" on evidence that says nothing is the failure the indicator
  exists to remove.
- **The state word is composed by the server, not chosen by the client.** `activity`
  is `idle`, `busy`, or empty when the status is neither — a display word the row
  prints, deliberately not carried as `status`, because a field named for the policy
  value invites a second reading of what the reduction exists to consume. Which
  states are worth a clock is decided in the same place: `activity_since` carries the
  transition stamp for `busy` and is null for `idle`, and the client draws an elapsed
  exactly when the stamp is present. Both are empty on an unobserved row — without a
  descriptor the words are equally unknown, so observability travels as one fact
  about the row rather than as an absence repeated across each field.
- **The lifecycle flags are start stamps, not booleans.** A restart or close in
  flight records the epoch second it began, and `grace_s` rides the same payload, so
  elapsed time is renderable and a flag leaked by a dead worker reports its own age
  instead of saying "restarting…" forever. Nothing computes a percentage: the
  deadline is knowable, the finish is not.
- **Every tmux call is an argv list, never a shell string.** Pane text and typed
  input are data. Nothing captured from a pane and nothing typed into the composer
  can become a command.
- **Windows are addressed by index, never by name.** Names aren't unique once the
  same expert is spawned in two directories, and switching the active window would
  yank an attached terminal somewhere the person at the keyboard didn't ask to go.
- **Keys are an allowlist.** The client names a key (`ctrl-c`, `shift-tab`); the
  server maps it. A request can never hand tmux an argument.
- **Spawning and roster sync call `harness/pin.py` directly** rather than shelling
  out to the CLI, so the window mechanics — derived agent write, detached create,
  window-size pin — have exactly one implementation.
- **The client polls.** 1.2s on a phone, 100ms while typing on a desktop. A tight
  loop in the UI is not a slow page: it starves the event loop, Android kills the
  renderer, and the operator has to relaunch the app from the home screen. The poll
  is a self-scheduling chain armed from one completion callback, never a promise
  chained back into its own caller.
- **Every request carries its own timeout.** `fetch` has none by default, and a
  phone supplies every reason to need one — a network handoff, a sleeping radio, a
  tailnet re-handshake. Because the chain is single-flight and its latch clears
  only in the completion callback, one request that neither resolves nor rejects
  would wedge the app until a reload: no transcript item lands again, and the view
  toggle stops repainting because every later poll returns at the latch. Both look
  to the operator like the session paused. A request that cannot finish must fail
  instead of hanging, and a latch held past that deadline is released anyway.

## Troubleshooting

**"connecting" forever.** The server is unreachable — check `curl
127.0.0.1:8378/api/panes` on the host, and `systemctl --user status
thalamus-console` if you unitized it.

**The session looks paused and the view toggle does nothing.** Both are the same
symptom, and the first thing to check is whether it is waiting on you: a question
renders open in `read`, marked waiting, and is answered in `term` with ↑ ↓ and
`⏎`. If nothing at all repaints, the header reads "no signal" once a request has
outlived its deadline; the next poll recovers on its own without a reload.

**No sessions, or "No output captured".** There's no tmux session by that name, or it
has no windows. The console creates the session at startup and prints to its own
stderr if `main` would not start, then serves anyway so the ＋ button and roster
sync still work. A session whose last window exited is gone; roster sync brings it
back.

**A restart never finishes.** The session is holding a dialog `/exit` can't
dismiss. It force-respawns after 4 minutes; that path skips distillation.

**Sessions won't start, and the anchor restart hangs.** Something attached with
`tmux -L thalamus new -A -s thalamus` before the console started, so window 0 is a
bare shell and `main` sits at index 1. Restart on the anchor types `/exit` into bash
(`-bash: /exit: No such file or directory`), the pane never dies, and the console sits
`recycling` for the full grace. Confirm index 0 is an idle shell (`tmux -L thalamus
list-panes`, no child processes), then `tmux -L thalamus kill-window -t thalamus:0`
and press roster sync.

**Slash commands are missing.** They're read per-window from `~/.claude/skills`
and that window's `.claude/skills`, refetched whenever you open a different session.

### When it lies to you

Every layer here reports success early, so the useful question is rarely "did it
fail" but "which layer is answering".

**A spawn reports success and no window appears.** The console now catches this by
diffing the window list around the spawn, but to see it directly, make dead windows
stay put and read the pane:

```bash
tmux -L thalamus set -wg remain-on-exit on   # -wg: a session-level set is NOT inherited by new windows
```

Spawn again, then
`tmux -L thalamus list-windows -a -F '#{window_index} #{pane_dead} #{pane_start_command}'`.
A window with `pane_dead 1` never execed its command — almost always PATH.

While this is on, closing a window from the console leaves the corpse behind rather
than removing it — the close is recognised by `#{pane_dead}`, not by the window
leaving the list, and killing the pane would destroy the thing the setting exists to
preserve. The row stays in the roster marked `dead`. Unset it
(`tmux -L thalamus set -wgu remain-on-exit`) when you are done diagnosing.

**The phone disagrees with the server.** Rule the layers out in this order, because
each one masks the next:

1. `curl 127.0.0.1:8378/api/build` — which commit is being served, and whether the
   tree or the process is behind. A change that was merged but not deployed looks
   from the phone exactly like a change that does not work, and this is the only
   step that tells them apart.
2. `curl 127.0.0.1:8378/api/panes` on the host — if this is wrong, nothing else
   matters and the problem is tmux or the console.
3. Load the page in a desktop browser on the same network. If desktop is right and
   the phone is wrong, it is the client, not the server.
4. In the phone's browser, unregister the service worker and hard-reload. The shell
   is network-first, so a stale SW is rare but not impossible.
5. If the phone is a home-screen install, suspect **WebAPK scope**. Android installs
   ignore ports and match on path prefix, so two apps published under overlapping
   paths on one host collide, and the icon can silently open the other one. Keep
   each app's mount path disjoint.

**A restart of the console kills the console.** Ask the supervisor to do it, never
run the restart as a child of the process being restarted: `systemd-run` on Linux
(the transient unit escapes the console's own cgroup), `launchctl kickstart -k` in
its own session on macOS. That is exactly what the admin sheet's Services button
does.

**tmux 3.4 segfaults on startup.** `window-size manual` set *globally* does it.
`pin` sets it per-window for this reason.
