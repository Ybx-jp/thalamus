---
id: A0366-console-messages-to-one-window-go-in-one-at-a-time
kind: claim
stated: 2026-12-25T13:44:50-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: a7c9ddd10711c245faabe012225e74580758a9b5a5111af6b2d5e80b81ac3eb4
---

## Assertion

The console types messages into one window one at a time: a message sent while an earlier one is still between its text and its last Enter waits for that Enter before its own text is typed. A key sent from the console does not wait.

## Scope

metric: the order in which the text and the Enter of two messages reach one window
cohort: messages the console server types for the composer, for an app session and for taking a suggestion
condition: one console server process, messages sent with submit on; text the input still holds after its last Enter, or typed with submit off, stays there for the next message to follow; the `/exit` that restart and close type, dispatch, a person typing in the terminal and any other tmux client do not take the lock

## Grounds

- code: packages/thalamus-console/src/thalamus_console/server.py § "typing_into" =sha256:3e210c0cbaf5fd3b88ad0f1bd0847f40c7aab11f282fa564e30f4cf24bc7665f
- code: tests/test_console.py § "test_a_send_during_anothers_settle_waits_for_its_enter" =sha256:b2958f12eff086ec26217b2267c5d7fdcb6ebbe8788018ebb90e737bc1025d99

## Warrant

typing_into gives one lock per window, and each of the three paths (`/api/send`, `/api/suggestion`, the app-session send) holds it from its first key to its last. The test starts a second send while the first is in its settle and reads the order of the keys: the first text, an Escape sent as a key, the first Enter, then the second text and its Enter. The callers sit inside Handler and app_host, which are not pinned because those sections cover far more than this. Without the lock, the browser case that sends seven messages in a row through the composer found the second typed onto the end of the first.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/server.py · standing · cites-as-live
