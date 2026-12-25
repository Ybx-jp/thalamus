---
id: A0357-a-failed-console-send-is-reported-and-its-message-kept
kind: claim
stated: 2026-12-25T12:15:24-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 6dcc7af58a6d65a16691c1e8a3afbbe4ac251f3e7b1885a7944a366f79551c79
---

## Assertion

When a message sent from the console's composer is answered with an error status or goes unanswered, the client marks it as not sent, and returns its text and attachments to the composer if that window is still selected and the composer's text is empty; otherwise a note above the input line holds the text and the attachments' file names.

## Scope

metric: what the page shows and what the composer holds after `/api/send` fails
cohort: sends made by the composer's SEND or Ctrl+Enter (Cmd+Enter), from the terminal view and the read view
condition: a request that timed out is marked not sent although the server may have acted on it; a read-view send with text is marked on its echo in that window's feed, without the reason, and gets the note as well when its message did not go back; the note lives in the page and is gone on a reload; a send the console answers with success although tmux refused it is not marked; keys and characters typed straight into the pane are outside this

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/app.js § "sendMessage" =sha256:318bf49e857bf8abf66ca93ce04c12f4f09441099fc8909970b80ae2126d8fbb
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "post" =sha256:d2eb29502184c478a4f4a7813876d2d3eb64193f1d84fe7cf5cf0eecc39e4a79
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "req" =sha256:269468e19d7ba14c3b86d89d7c56250575755fabc062e6778d1b5cb9b35a6119
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "sendEchoed" =sha256:4817b4b2bfcfac9220efb8ef8f4f346ae60f4231c1b12331b3ead5533e96c168
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "putBack" =sha256:e7e23b1b0d7ea412152515a07ec7574c057951a913d844af4d260d20cb331a0a
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "noteUnsent" =sha256:fdcc267badf8bdfe0296c2da852dae320f95fdd2794005aa81df76a240a1c76d
- js: packages/thalamus-console/src/thalamus_console/static/media.js § "returnToTray" =sha256:6b0cf225ada4b10fd7265c6997817b776f565a3f11972db2d030264fddea560f
- js: packages/thalamus-console/src/thalamus_console/static/work.js § "settleEchoes" =sha256:ca55427b139947e3a862d3cee34ee17bc07097afd49955c9d4ce560b3a932df7
- js: packages/thalamus-console/src/thalamus_console/static/work.js § "renderTail" =sha256:bd9a9bab5395b61e7f37a40754e85960988b888b7dff070507ebf54e33704cdf

## Warrant

sendMessage has two ways out, and both go through post. req rejects on a network error or its own timeout, and post resolves to a reason for that as well as for an error status. For a terminal-view send, or attachments sent without text, sendMessage hands that reason to noteUnsent, which draws it above the input line. A read-view send with text goes through sendEchoed, which sets failed on its echo when post gives a reason, and calls noteUnsent when putBack did not refill the composer; settleEchoes keeps a failed echo, and renderTail draws its text with the words "not sent". Both ways call putBack, which refills the composer only for the selected window and only when its text is empty, returning the attachments through returnToTray; noteUnsent writes the text and file names into the note when putBack did not.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/static/app.js · standing · cites-as-live
