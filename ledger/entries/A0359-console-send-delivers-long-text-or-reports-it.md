---
id: A0359-console-send-delivers-long-text-or-reports-it
kind: claim
stated: 2026-12-25T12:18:22-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: ca129f2190724e52c5dab3224c633a498e8109d08deedbf8c0096723c0163465
---

## Assertion

Text sent to a session through the console's send endpoint is not lost for its length: what is too long for one tmux command goes into the session's pane through a tmux buffer instead. When tmux fails to take the text or does not answer, the endpoint replies with an error that carries the reason and presses no Enter.

## Scope

metric: whether tmux accepted the text posted to `/api/send` for the pane when the reply is ok, and whether an Enter follows when it did not
cohort: text posted to `/api/send`, without the signalling characters the console drops
condition: covers the text and not the attachments after it or the Enter itself, whose tmux results are not read; delivery was compared on tmux 3.4 in a pane running `cat`, up to 200,000 bytes, and not in a harness's composer; after a timeout the error does not establish that the pane is empty of the text; the console's other send paths, app sessions and dispatch, are not covered

## Grounds

- code: packages/thalamus-console/src/thalamus_console/server.py § "type_text" =sha256:ef8c21206659150827b9e19f482257628b380b72d427f8f0330f1483bb93f710
- code: packages/thalamus-console/src/thalamus_console/server.py § "_paste_text" =sha256:03d53396a3ee20cb0ff6d476f305c8c4b6dcbc492310382fe8aaf902fb6f4960
- code: tests/test_console_send_long_text.py § "test_text_of_any_length_arrives_intact" =sha256:b2996b01ab99eb170dc4baee40d05e4131e57b9bb02632fcbcaab21c31b58b37
- code: tests/test_console_send_long_text.py § "test_a_failed_send_answers_with_the_reason_and_presses_no_enter" =sha256:c0561f7864779e097b052168026d32e0d04ce62dfc1be8d9dff68c6dd628f4ee

## Warrant

type_text reads the result of the one send-keys that types the text. Success returns no error; a refusal for length, tmux's own or the kernel's, hands the text to _paste_text, which loads it into a buffer from a file and pastes it; any other failure returns its message. The first test compares the bytes a pane on a real tmux received with the text sent, at sizes below tmux's limit, above it and above the kernel's. The second posts to the endpoint with tmux failing at each step and finds the message in an error reply and no Enter among the calls.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/server.py · standing · cites-as-live
