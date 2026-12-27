---
id: A0364-read-view-marks-a-kept-message-and-does-not-refill-the-composer
kind: claim
stated: 2026-12-25T13:18:03-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: bcefe2ca6dab77c551688bc34d1705e598b3862772733dafa4b82fa0b2db3816
---

## Assertion

When a read-view send is answered as kept in the session's input, the read view marks that prompt as not submitted and still in the session's input, leaves the composer as it is, and takes the prompt down once the transcript shows it as a turn or as queued.

## Scope

metric: the mark on the sent prompt, the composer's text, and when the prompt is taken down, after a reply of 409 with kept set
cohort: prompts sent from the console's read view on this device
condition: any other failed send is marked not sent, and its text goes back into an empty composer

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/app.js § "sendEchoed" =sha256:337cce7cfd68a9b041b005b8eb3ee42bca3def70101a71ea6d572f3b52a09260
- js: packages/thalamus-console/src/thalamus_console/static/work.js § "settleEchoes" =sha256:6bfa79d90224301943defa7fbfc1f402d65ce46f476ad34f822acc343c33cd26
- js: packages/thalamus-console/src/thalamus_console/static/work.js § "renderTail" =sha256:96d7e771877786963c09ef626e2b95ee404b3cef1f38c9952209a8c713632e5e

## Warrant

sendEchoed records kept from a 409 reply on the prompt it drew and skips the refill of the composer when it is set; renderTail writes the mark from that field; settleEchoes keeps a failed prompt past its time, and removes a kept one when a turn or a queued entry matches its text.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-26T20:06:16-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/app.js § "sendEchoed" =sha256:337cce7cfd68a9b041b005b8eb3ee42bca3def70101a71ea6d572f3b52a09260
  artifact: sha256:0d6d54872a4f479b2096fc7f84f0749b028978ca1094a30c0a021c75e85c9f58
  note: propagated from a moved ground

- 2026-12-26T20:06:57-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/app.js § "sendEchoed" =sha256:0d6d54872a4f479b2096fc7f84f0749b028978ca1094a30c0a021c75e85c9f58
  note: sendEchoed now sends through post, which reads kept from any error reply rather than only a 409, and still sets it on the echo and skips the refill when it is set. For any other failure the attachments go back with the text, and a note holds both when they cannot. settleEchoes and renderTail are unchanged. The assertion is unaffected.
- 2026-12-26T21:53:08-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/app.js § "sendEchoed" =sha256:0d6d54872a4f479b2096fc7f84f0749b028978ca1094a30c0a021c75e85c9f58
  artifact: sha256:47218b5176469e57300d5e868d23249cb3d7364143d45fb7a3b14fa6a7eef3f5
  note: propagated from a moved ground
- 2026-12-26T21:55:49-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/app.js § "sendEchoed" =sha256:47218b5176469e57300d5e868d23249cb3d7364143d45fb7a3b14fa6a7eef3f5
  note: sendEchoed now drops, before it adds the new echo, earlier echoes that failed, were not kept, and have the same text. The filter passes over a kept echo, so its mark stays until the transcript shows it, and the kept branch still skips the refill. settleEchoes and renderTail are unchanged. The assertion is unaffected.

## References

- docs/console.md · standing · cites-as-live
