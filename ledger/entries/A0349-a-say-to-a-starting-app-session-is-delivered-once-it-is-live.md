---
id: A0349-a-say-to-a-starting-app-session-is-delivered-once-it-is-live
kind: claim
stated: 2026-12-13T13:52:42-08:00
author: cl-master
grade: argued
supersedes: none
verbatim_sha: 228db6be7108619f4fad66c0ddaa3c993a702a0c55ea0d764f7e783fd4ed7e08
---

## Assertion

An app frame's session/say to a session that is still starting is not refused for that: the host page retries it once a second, while the console answers 409 and the session's state is starting, for up to a minute, and the message is typed into the session once it is live. Past the minute, or when the session is in any other state, the console's refusal reaches the frame.

## Scope

metric: what happens to a session/say whose session has not gone live yet
cohort: every session/say an app frame sends through app.html with the tap the message needs
condition: the wait is the page's, not the console's: the source's POST /api/sessions/<handle>/say to a session not yet live is refused 409 at once; a session counts as starting for at most STARTING_S after it was started

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:5135e9d01635eb388299f593776641c38c065f270ad73b237e00ce4942236db7
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "START_WAIT_MS" =sha256:0efe84bc81e74a4592b79ec268b282b67ca24ca39616bcc6c9ea7059cfd704cc
- code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "say" =sha256:a97c98407b0e84e178584d1eb5e2eb6fdeb13bd09d91183088871481efc3dadb

## Warrant

For session-say, sessionMessage posts to app/sessions/<h>/say and, when that raises with status 409 before START_WAIT_MS (60 s) has passed, reads the session's status and, only while its state is starting, waits a second and posts again; any other error, state or a timeout is answered to the frame as the refusal. say refuses with 409 a session that is not live, and types the text into its window once it is.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References
- docs/console-apps.md · standing · cites-as-live
