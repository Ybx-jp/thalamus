---
id: A0369-a-resend-replaces-the-copy-marked-not-sent
kind: claim
stated: 2026-12-26T21:52:54-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 10b1d717f1ecc612486e0b792cf30e1f2a84805d8cd089453e4c99ee83fd81f2
---

## Assertion

When the text of a read-view prompt marked not sent is sent again from the same view, the marked copy is taken down as the new send starts, and the new copy alone shows how that send went.

## Scope

metric: which copies of a prompt the bottom of the feed holds, and their marks, after its text is sent again
cohort: prompts sent from the console's read view on this device, to one window
condition: texts are compared trimmed and with runs of whitespace taken as one space, and attachments are not compared; a failed prompt whose text is not sent again stays marked while the page holds that window's read state; a copy the session kept in its own input is not taken down by a resend; a copy whose send has not yet failed when its text is sent again is not taken down either, and is marked if it fails later; a retry sent from the terminal view or typed into the pane takes nothing down

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/app.js § "sendEchoed" =sha256:47218b5176469e57300d5e868d23249cb3d7364143d45fb7a3b14fa6a7eef3f5
- js: packages/thalamus-console/src/thalamus_console/static/work.js § "normText" =sha256:deb1e021fcc8b05ef0518a0d6e82c3200cf793a5572ac7b435092a2bcbff3613
- js: packages/thalamus-console/src/thalamus_console/static/work.js § "settleEchoes" =sha256:6bfa79d90224301943defa7fbfc1f402d65ce46f476ad34f822acc343c33cd26
- js: packages/thalamus-console/src/thalamus_console/static/work.js § "renderTail" =sha256:96d7e771877786963c09ef626e2b95ee404b3cef1f38c9952209a8c713632e5e
- entry: A0364-read-view-marks-a-kept-message-and-does-not-refill-the-composer · distinguishes
- entry: A0367-a-failed-console-send-not-kept-by-the-session-is-reported-and-its-message-returned · distinguishes

## Warrant

Before it adds the new copy, sendEchoed filters the window's copies, dropping each that failed, was not kept, and has the same text under normText. The new copy starts unmarked and is the one the reply marks. settleEchoes keeps a failed copy that was not kept, so without a resend it stays, and renderTail draws one prompt for each copy, with the words "not sent" on a failed one. A0367 is about marking a failed send and returning its message, and A0364 about a message the session kept; this entry is about when the mark from the first goes away.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/static/app.js · standing · cites-as-live
