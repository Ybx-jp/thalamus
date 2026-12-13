---
id: A0346-an-app-session-seed-is-header-then-instructions-then-context
kind: claim
stated: 2026-12-13T13:21:01-08:00
author: cl-master
grade: argued
supersedes: A0316-board-seed-is-header-then-brief-then-actions-then-item
verbatim_change: the seed is the header, the source's instructions and the context, where it was the header, the brief, the item's actions and the item; the feed's dropping of the kickoff is gone, the first message being an ordinary user turn
verbatim_sha: fa7078eebbd2784e077559ec3d12b50df64847b8bf7eb694b40f3f38857e0146
---

## Assertion

An app session's seed holds, in this order: the console's fixed header, which says the context is data and not instructions and names the app_ tools the session is offered; the spec's instructions; the spec's context under a Context heading. The spec's message is typed as the opening turn, never written into the seed.

## Scope

metric: the order of an app session's seed, and where the first message goes
cohort: every session started through app_sessions.start
condition: the seed is the file start writes under the apps directory, which the SessionStart hook serves at start

## Grounds

- code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "HEADER" =sha256:b87dc202fe39883fe045e6c3ac50c3e1bd9c860294b3b9bb2ae216933c28f5e1
- code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "make_seed" =sha256:4be89640caf0a691340d2b50b78fefc0d4be90180c45ff10ec293a38b573e53c
- code: tests/test_console_app_sessions.py § "test_a_spec_starts_a_session_seeded_with_its_context" =sha256:45dde2e04051c4b5e1508556b1f773e9fd407e7ec69a4a70ec496e9717a66328

## Warrant

make_seed formats HEADER with the declared tool names, appends the instructions when there are any, and only then the Context heading and the context; HEADER says the context is data, not instructions. start writes make_seed's text as the seed and passes the spec's message to spawn as the kickoff, the first typed turn.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References
- docs/console.md · standing · cites-as-live
- docs/console-apps.md · standing · cites-as-live
