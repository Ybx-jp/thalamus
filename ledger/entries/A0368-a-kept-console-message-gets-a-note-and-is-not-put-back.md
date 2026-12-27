---
id: A0368-a-kept-console-message-gets-a-note-and-is-not-put-back
kind: claim
stated: 2026-12-26T20:06:18-08:00
author: cl-master
grade: argued
supersedes: none
verbatim_sha: 9a89223a69f18604027935ab9b16c06f2fe2ba6a01f73e11d978ccd4bdca75a5
---

## Assertion

When a message sent from the console's terminal view, or attachments sent with no text from either view, are answered as kept in the session's own input, the client puts nothing back into the composer and draws a note above the input line that names the session and gives the server's reason, without the words not sent and without a copy of the message; the next send from the composer clears that note.

## Scope

metric: what the composer holds and what the note says after `/api/send` answers with an error status and `kept` set
cohort: composer sends that draw no echo: those from the terminal view, and attachments sent without text from the read view
condition: the reason is the server's sentence, that the message was not submitted and is still in the session's input; whether it is still there is the server's reading of the pane, not the client's; the note can also be dismissed, and is gone on a reload

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/app.js § "sendMessage" =sha256:1a8f83f4d68181208b784c42db76dce255098e9906776c549f8d877383be2d0a
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "post" =sha256:373a3a603a8455df49f221e7abea23d65f50d64f47a081b9629f36b625c9d10d
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "noteUnsent" =sha256:09766c1081263e96fa0cb6eb629c0d68e710e0ca9d20a9f8a9f2ce37496acb86
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "clearSendNotes" =sha256:21213a8c42724ecf0fc217395af2791b46f73e1a2ff5e59ebd5edcba03238d3c
- entry: A0364-read-view-marks-a-kept-message-and-does-not-refill-the-composer · distinguishes
- entry: A0367-a-failed-console-send-not-kept-by-the-session-is-reported-and-its-message-returned · distinguishes

## Warrant

post reads kept from the error reply's body and returns it with the reason. For a send that draws no echo, sendMessage skips putBack when kept is set and calls noteUnsent, which then heads the note with the session's name and the reason alone, omits the text and file names, and marks the row as clearable; clearSendNotes, called by the next sendMessage that has something to send, removes such rows. tests/js/send.test.mjs drives both kinds of send against a 409 with kept. A0364 is the same reply to a read-view send with text, which is marked on its echo and gets no note; A0367 is every failure without kept.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
