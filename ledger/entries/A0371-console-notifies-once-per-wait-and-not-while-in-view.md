---
id: A0371-console-notifies-once-per-wait-and-not-while-in-view
kind: claim
stated: 2026-12-27T14:39:58-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: e7c98a138aa66f54b5bb1b29fdfae1a6a326c6b0f874f336f21bf0ac8eeff161
---

## Assertion

The console notifies each device at most once for each prompt a Claude Code session in its windows stops at, apart from the repeats named in Scope: only devices that were on, with the kind switched on, when the wait began; only after the wait has lasted five seconds; and not while the session is in view, meaning open on a visible console page used within the last two minutes. A wait still unanswered is sent a minute after the page last showed the session in view, or, when the page stays open on it, as soon as the page has gone two minutes unused.

## Scope

metric: how many notifications one wait produces per device, and when
cohort: sessions in the console's own tmux windows whose waiting status the console can read
condition: a send the push service did not accept is tried again while the wait lasts, so a send that arrived but was reported as failed is sent twice under one tag; a console that cannot read its own record of what was sent repeats waits still open; a terminal attached to the tmux session is not a view; a view inside an app's page is not reported

## Grounds

- code: packages/thalamus-console/src/thalamus_console/waits.py § "Waits" =sha256:cec1e80b30ad09d5c9f8bc40fbb614c2556a21bc52763310c46148f1c81481ce
- code: packages/thalamus-console/src/thalamus_console/waits.py § "SETTLE_S" =sha256:67e5c92ed6fb3761ccf6fcae54be91c15d0f89dc6c9c20b73af6d44ef0efbd7a
- code: packages/thalamus-console/src/thalamus_console/waits.py § "IDLE_S" =sha256:cd488287c1042304f4c147a481659d7fa53e1a621fbf872c3f14fad3409dc5ea
- code: packages/thalamus-console/src/thalamus_console/waits.py § "LEFT_S" =sha256:9bc6cd5a4c1ccf076435e7b20e5b6276134c45ab6cd0ab634efe039386ce9318
- code: packages/thalamus-console/src/thalamus_console/notify.py § "recipients" =sha256:2d67d3b9db67bf0b2b26a45a64f2c12f04c523cfcda1fbbb23f5226b7555e7b8
- js: packages/thalamus-console/src/thalamus_console/static/notify.js § "notifyViewing" =sha256:bcd83a3c930b2247baf8d10a09fc9aefd3468b2b0e460aca07f01fe93ba4bc00
- js: packages/thalamus-console/src/thalamus_console/static/notify.js § "notifyViewingNow" =sha256:fd787b0d649010cb4a0ea9a6bb3d58cf8a4a487f662e21660167b753c3495e67
- js: packages/thalamus-console/src/thalamus_console/static/notify.js § "notifyPointer" =sha256:9a80bd4640b391fd07527455b2e48c49cce47f835c452c0fd3c394333c69cdf9
- entry: A0370-claude-code-status-stamp-names-one-wait · cites-as-live
- entry: A0278-console-blocked-means-claude-code-is-waiting-on-a-human · cites-as-live

## Warrant

`Waits._consider` returns before sending while the wait is younger than SETTLE_S or `in_view` holds, and sends only to the ids `recipients` returns for that beginning that are not yet in the wait's record, which is written to disk. `recipients` leaves out a device or a choice newer than the wait. `notifyViewing` reports a session only from a visible page showing it, with the seconds since the page was used; `notifyViewingNow` decides that the page is visible and uncovered, and the listeners beside `notifyPointer` decide that it was used. `viewing` ends the view of a page that stays open at IDLE_S, and a view not ended that way holds in `in_view` for LEFT_S after the last report. That a session is stopped at a prompt is read from `blocked`, which A0278 establishes. A0370 is why the beginning names the wait.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-27T16:19:03-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/waits.py § "Waits" =sha256:cec1e80b30ad09d5c9f8bc40fbb614c2556a21bc52763310c46148f1c81481ce
  artifact: sha256:1103aed16654ffcd5cb403533dfb5a0f58ce9e548d44031d2d905f602ef578a9
  note: propagated from a moved ground

- 2026-12-27T16:19:03-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/notify.py § "recipients" =sha256:2d67d3b9db67bf0b2b26a45a64f2c12f04c523cfcda1fbbb23f5226b7555e7b8
  artifact: sha256:08c6fdc05d18de5ff1a30ca0ece82d2cfa17a69f5c86167a343de5733cc4094d
  note: propagated from a moved ground

- 2026-12-27T16:19:04-08:00 · superseded · grade: argued · author: architect
  evidence: entry: A0372-console-check-tells-a-wait-once-and-not-while-in-view · supersedes
  note: An app source can now cover the sessions it started with a kind of its own, and what it sends for them is sent at once, in view or not. The successor states the same for the console's own check and leaves those sessions to A0373.

## References
