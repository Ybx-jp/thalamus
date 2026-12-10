---
id: A0284-a-pair-digest-is-escaped-before-it-is-markup
kind: claim
stated: 2026-11-30T09:53:27-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: a3707be42d867ca39663f99b77a92c9e42feed8b2221ee29967b90a274fe4b86
---

## Assertion

The one place the board writes markup from a source string is a pair digest, which goes through the read view's Markdown renderer, and that renderer escapes every character of its input before it writes any tag of its own.

## Scope

metric: how a pair digest's Markdown reaches the board's DOM
cohort: the innerHTML assignment in board.js's openPairSheet, and markdown.js's mdInline, through which every text run of the renderer passes
condition: fenced code goes through mdCode, which escapes its body the same way

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/markdown.js § "mdInline" =sha256:17d86808ed7d769f43ee1232e90bcc00b8562acca63f575364740c503fc989ea
- js: packages/thalamus-console/src/thalamus_console/static/markdown.js § "mdCode" =sha256:fbd112365e9f9f371f903630c0b35f7af72199323a6b25cbb8c4d36c5b5c12f3
- js: packages/thalamus-console/src/thalamus_console/static/board.js § "openPairSheet" =sha256:3ee23c8e650d99d209a0206b3d89064f4923986918eaebddbaae5c590a92135d

## Warrant

mdInline runs escapeHtml over its raw input before any other pass and injects only tags it writes itself, and mdCode escapes the fence body; openPairSheet assigns innerHTML only from renderMarkdown. tests/js/board.test.mjs fails if board.js writes markup from anything else, and tests/js/markdown.test.mjs holds the renderer's escaping.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-11-30T14:43:31-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "openPairSheet" =sha256:3ee23c8e650d99d209a0206b3d89064f4923986918eaebddbaae5c590a92135d
  artifact: sha256:bdbc1e07c0321843f7a63725d1170e7cff35dba5e159da2e15fc2e0d5775a60e
  note: propagated from a moved ground
- 2026-11-30T14:45:00-08:00 · corroborated · grade: argued · author: main
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "openPairSheet" =sha256:bdbc1e07c0321843f7a63725d1170e7cff35dba5e159da2e15fc2e0d5775a60e
  note: the sheet's element is built into a variable and handed to sheetSwipe for the pull-down close; the digest still reaches the DOM only through renderMarkdown, unchanged
- 2026-12-09T17:33:04-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "openPairSheet" =sha256:bdbc1e07c0321843f7a63725d1170e7cff35dba5e159da2e15fc2e0d5775a60e
  artifact: sha256:1658b592698cc8e23c86273d1e510f242115a580d5546132defaaca8cfec1bf3
  note: propagated from a moved ground
- 2026-12-09T17:33:13-08:00 · corroborated · grade: argued · author: architect
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "openPairSheet" =sha256:1658b592698cc8e23c86273d1e510f242115a580d5546132defaaca8cfec1bf3
  note: Only the app-widget-host comment header that followed openPairSheet in board.js left (to bridge.js); the function body and its renderMarkdown assignment are unchanged. The assertion is unaffected.
- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "openPairSheet" =sha256:1658b592698cc8e23c86273d1e510f242115a580d5546132defaaca8cfec1bf3
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-12-10T00:20:00-08:00 · refuted · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "STATIC" =sha256:215b9e1360b7a608e6b5bc9f226cacf941e2aae8e1bdbd020e5e2f4db3659642
  note: board.html, jobs.html, board.js, jobs.js, surface.js and cards.js are removed, and the console serves no page of the jobs source's data (STATIC lists none). A source's screens are now an app it serves in app.html's sandboxed frame (A0328), and what that app draws is the app's. The read view's Markdown renderer (markdown.js) is unchanged, but no board writes a pair digest through it.

## References
