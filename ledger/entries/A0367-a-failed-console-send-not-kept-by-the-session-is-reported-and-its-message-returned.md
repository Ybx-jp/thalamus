---
id: A0367-a-failed-console-send-not-kept-by-the-session-is-reported-and-its-message-returned
kind: claim
stated: 2026-12-26T20:06:17-08:00
author: cl-master
grade: argued
supersedes: A0357-a-failed-console-send-is-reported-and-its-message-kept
verbatim_change: an error reply that says the session kept the message in its own input is no longer covered; every other failure is reported and returned as before
verbatim_sha: dfe392da867ef25868aab9b21d540221d31d7be7fa1f45637698912e91430a55
---

## Assertion

When a message sent from the console's composer goes unanswered, or is answered with an error status that does not say the session kept it in its own input, the client marks it as not sent, and returns its text and attachments to the composer if that window is still selected and the composer's text is empty; otherwise a note above the input line holds the text and the attachments' file names.

## Scope

metric: what the page shows and what the composer holds after `/api/send` fails without `kept` in the reply
cohort: sends made by the composer's SEND or Ctrl+Enter (Cmd+Enter), from the terminal view and the read view
condition: a request that timed out is marked not sent although the server may have acted on it; a read-view send with text is marked on its echo in that window's feed, without the reason, and gets the note as well when its message did not go back; the note lives in the page and is gone on a reload; a send the console answers with success although tmux refused it is not marked; keys and characters typed straight into the pane are outside this

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/app.js § "sendMessage" =sha256:1a8f83f4d68181208b784c42db76dce255098e9906776c549f8d877383be2d0a
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "post" =sha256:373a3a603a8455df49f221e7abea23d65f50d64f47a081b9629f36b625c9d10d
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "req" =sha256:269468e19d7ba14c3b86d89d7c56250575755fabc062e6778d1b5cb9b35a6119
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "sendEchoed" =sha256:0d6d54872a4f479b2096fc7f84f0749b028978ca1094a30c0a021c75e85c9f58
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "putBack" =sha256:07524f077842125ae54c4a340e5e91f73cb68d1cf8536bf82ab291107a85b61c
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "noteUnsent" =sha256:09766c1081263e96fa0cb6eb629c0d68e710e0ca9d20a9f8a9f2ce37496acb86
- js: packages/thalamus-console/src/thalamus_console/static/media.js § "returnToTray" =sha256:6b0cf225ada4b10fd7265c6997817b776f565a3f11972db2d030264fddea560f
- js: packages/thalamus-console/src/thalamus_console/static/work.js § "settleEchoes" =sha256:6bfa79d90224301943defa7fbfc1f402d65ce46f476ad34f822acc343c33cd26
- js: packages/thalamus-console/src/thalamus_console/static/work.js § "renderTail" =sha256:96d7e771877786963c09ef626e2b95ee404b3cef1f38c9952209a8c713632e5e
- entry: A0364-read-view-marks-a-kept-message-and-does-not-refill-the-composer · distinguishes

## Warrant

sendMessage has two ways out, and both go through post. req rejects on a network error or its own timeout, and post resolves to a reason for that as well as for an error status, beside a kept field that is true only when the error reply carries it. For a terminal-view send, or attachments sent without text, sendMessage hands the failure to noteUnsent, which draws the reason above the input line after the words "not sent to". A read-view send with text goes through sendEchoed, which sets failed on its echo when post reports a failure, and calls noteUnsent when putBack did not refill the composer; settleEchoes keeps a failed echo that was not kept, and renderTail draws its text with the words "not sent". Without kept, both ways call putBack, which refills the composer only for the selected window and only when its text is empty, returning the attachments through returnToTray; noteUnsent writes the text and file names into the note when putBack did not. A0364 is about the reply this entry leaves out, on the read view's echo.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-26T21:53:08-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/app.js § "sendEchoed" =sha256:0d6d54872a4f479b2096fc7f84f0749b028978ca1094a30c0a021c75e85c9f58
  artifact: sha256:47218b5176469e57300d5e868d23249cb3d7364143d45fb7a3b14fa6a7eef3f5
  note: propagated from a moved ground
- 2026-12-26T21:55:49-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/app.js § "sendEchoed" =sha256:47218b5176469e57300d5e868d23249cb3d7364143d45fb7a3b14fa6a7eef3f5
  note: sendEchoed now drops, before it adds the new echo, earlier echoes that failed, were not kept, and have the same text. What it does when post reports a failure is unchanged: the new echo is marked, putBack is tried, and noteUnsent is called when it did not refill. The assertion covers marking a failed send and returning its message, not how long the mark lasts once the text is sent again, which is A0369. It is unaffected.
- 2026-12-31T13:50:27-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/app.js § "req" =sha256:269468e19d7ba14c3b86d89d7c56250575755fabc062e6778d1b5cb9b35a6119
  artifact: sha256:25a31e46104af6d31d8424e544639ee1cc9ac57ea691dbdf3260dbe9becf9b1b
  note: propagated from a moved ground

- 2026-12-31T13:51:42-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/app.js § "req" =sha256:25a31e46104af6d31d8424e544639ee1cc9ac57ea691dbdf3260dbe9becf9b1b
  note: req calls netFetch (net.js) with the same timeout. The composer's send is a POST, which netFetch makes once, and it still rejects on a network error or at the timeout, so post gives sendMessage a reason as before; only a GET is asked twice (A0384). The assertion is unaffected.

## References

- docs/console.md · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/static/app.js · standing · cites-as-live
