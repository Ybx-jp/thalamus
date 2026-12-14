---
id: A0340-a-key-makes-an-app-session-start-idempotent-until-it-ends
kind: claim
stated: 2026-12-13T13:20:58-08:00
author: cl-master
grade: argued
supersedes: none
verbatim_sha: 8aefa2b2ecc5a0367bb36bbd22bea34966d0c5db3cbd4a7124d3501c20dc850a
---

## Assertion

A start whose spec names a key answers, marked reused, the same app's session with that key that has not ended, and starts nothing; a spec without a key always starts a new session, and the same key under another app matches nothing.

## Scope

metric: whether a start spawns a session or answers one already started
cohort: every start through app_sessions.start: a frame's start after the source's plan, and the source's POST /api/sessions
condition: a session has not ended while its window is live, or for STARTING_S (120 s) after it was started and before it reaches the pin ledger, and never after it was stopped

## Grounds

- code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "start" =sha256:3d2a64f107acc81c344834af781a82e08737cff9385d9517db2fc04c54afd7bb
- code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "_live_with_key" =sha256:3bb214a4412ac415ff9c930df4d18eb17dca1440993ee2e1d31fddf0d1b278f4
- code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "state_of" =sha256:44b4fc66a769e0824252f1a2cd7237d7709dce212127eea2f6e4c9bc21d81d72
- code: tests/test_console_app_sessions.py § "test_a_key_makes_a_start_idempotent_per_app_until_the_session_ends" =sha256:2600c0ef42da70a76c1feca50f5a2b5821429223c724919bdf09e4f75b92fc25

## Warrant

start, holding LOCK, calls _live_with_key only when the checked spec has a key, and returns {handle, state, reused: True} for a record whose app and key both match and whose state_of is not ended, before any seed is written or spawn called; without a key it mints a new handle. state_of answers ended for a record with closed_ms, and for one not live that either has a session id or is older than STARTING_S. The test starts the same key twice, under another app, without a key, and after a stop.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References
- docs/console.md · standing · cites-as-live
- docs/console-apps.md · standing · cites-as-live
