---
id: A0292-console-reads-background-task-launches-and-ends
kind: claim
stated: 2026-12-01T23:11:49-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 20616a532883aee61b43895fa5666512c3869470c5587c06dc6a7165b021b9ac
---

## Assertion

The read view's background strip lists a task from the result of the call that launched it (an Agent result marked async_launched with an agentId, a Bash result with a backgroundTaskId, a Monitor result with a taskId) and drops it at the first task notification for its id that carries a status, at a monitor event saying the monitor expired, or at a TaskStop naming it that succeeds; a notification saying an agent is waiting on its own background work carries the status completed and does not end it. Claude Code writes such a notification for a background shell or monitor whose process exits (killed) and again on resume (stopped), and writes none for an agent that had reported it was waiting. A background agent runs inside the Claude Code process and a resume does not pick it back up, so an agent launched before the window's process started is left out of the list.

## Scope

metric: whether the strip's rows equal the background tasks the session's own terminal footer counts
cohort: Claude Code 2.1.332 and 2.1.334 session transcripts on this box, and three restart probes run 2026-12-01 (a background shell; a background agent with a monitor; a background agent alone)
condition: Claude Code only; the records are not in the vendor's documentation, so this rests on the transcripts alone. A process killed with SIGKILL, and an agent still mid-turn when its process exits, were not measured

## Grounds

- code: packages/thalamus-console/src/thalamus_console/background.py § "_WAITING" =sha256:0d966df0a68fcb38b0a1b5258592ca20473ae7b66d2625ae9c27a552ae879114
- code: packages/thalamus-console/src/thalamus_console/background.py § "outlived" =sha256:f80dcec9401310e08992ecfc3548ab4d95123605995008d0f36df1e16db248d1
- code: packages/thalamus-console/src/thalamus_console/background.py § "Background" =sha256:7736529ca146961022355c96266f0325930999424472c843dca4fb9140c135c4
- search: corpus=~/.claude/projects/-tmp-claude-1000--home-ybx-code-thalamus-1f6b9262-e336-402a-9a0a-8ebc60356c1a-scratchpad-probe-restart2; query="<task-id>a3456b436df193171"; date=2026-12-01

## Warrant

Probes on 2.1.334, each a claude session in a scratch tmux window killed with kill-window and resumed with --resume (same session id, same file). A background shell: the dying process enqueued its notification with status killed; the resumed one enqueued and delivered status stopped, summary that the command did not finish before the previous session ended. A background agent that ran a background shell of its own, plus a monitor: the agent's notification said it was waiting on its own background work, with status completed and a note that the same task id notifies again; at the kill the monitor and the agent's shell got killed notifications and the monitor a stopped one on resume, and the agent got nothing after its waiting notice, and its own transcript ends at the kill: the resumed process wrote nothing more to it. Live on 2026-12-01 a designer session's subagent had launched two shells that no record ever ended, and the strip's row for it read waiting on 2 shells of its own, the same words the session's terminal footer showed for it. A notification is read from the queue's enqueue record because most are written nowhere else; a background command's notification was enqueued ahead of its own launching result once, so an id already ended is never listed.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/background.py · standing · cites-as-live
