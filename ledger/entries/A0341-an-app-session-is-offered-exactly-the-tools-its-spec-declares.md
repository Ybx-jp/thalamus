---
id: A0341-an-app-session-is-offered-exactly-the-tools-its-spec-declares
kind: claim
stated: 2026-12-13T13:20:59-08:00
author: cl-master
grade: argued
supersedes: A0314-board-session-terms-come-from-the-source
verbatim_change: the session's terms come from the spec a source writes, not from an item block: brief, kickoff and actions are gone, and the tools are the ones the source declares, with its schemas, rather than a choice among four fixed ones; the refusal of an undeclared tool is unchanged
verbatim_sha: 68059052011b549b99306460ddc55d56aae7910b974fbe836a8abba7340d222a
---

## Assertion

A session the console started for an app is offered, as app_ tools, exactly the tools its spec declared, fixed when its MCP server starts; the console refuses a call to any other name without reaching the source, and relays a call's arguments to the source, and the source's event to the session's items, checking only that each is a JSON object within its limit (8 KB for arguments, 4 KB for an event) and not reading what either holds.

## Scope

metric: which app_ tools a session has, and what the console does with a call's arguments and the source's event
cohort: every session started through app_sessions.start and the calls its MCP server makes
condition: the session's MCP server registers the tools only when THALAMUS_APP_SESSION and THALAMUS_CONSOLE_URL are in its environment; the source checks the arguments against its own schema

## Grounds

- code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "_tools" =sha256:b7f0a40a684c6942eba07b65b2baa30112fb4cd568b6a02e8c673a6e387de363
- code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "tools_of" =sha256:cc9db85dd0c97ae5b74b58cfb8982af1f9df76cd42eab37090b4e3907b5f9004
- code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "call_tool" =sha256:5e8d69c51276baeef8070d5b50b6dc1160558fcb25599ad05d19a83816154d01
- code: src/thalamus/harness/app_tools.py § "register" =sha256:1e7b66adfc3fd7316ae7441ea4f5592cff3ed9faeaf22272e8a6221b45191a67
- code: tests/test_console_app_sessions.py § "test_a_tool_the_spec_did_not_declare_is_refused_without_reaching_the_source" =sha256:5f18eba24d2b62f415b43e8159f52dc8b1237682b3e2972a9afa637cf91da08e

## Warrant

_tools is the only producer of a record's tools, and start writes them once; tools_of returns that list, and register adds one app_<name> tool for each entry declared() reads from it and nothing else; call_tool refuses with 409 an ended session and with 404 a name not among the record's tools before any source call, refuses args that are not a dict within MAX_ARGS, relays {app, key, args} to sessions/<handle>/tools/<name>, and appends an event to the channel only after checking it is a dict within MAX_EVENT; no line reads a key of args or of event.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-13T13:52:41-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "call_tool" =sha256:5e8d69c51276baeef8070d5b50b6dc1160558fcb25599ad05d19a83816154d01
  artifact: sha256:8dd84ba68555626ac03da811a2fbc7447581f1ba3684aed63cbc31370c0c6b73
  note: propagated from a moved ground

- 2026-12-13T14:00:00-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0348-an-app-session-is-offered-exactly-its-declared-tools-with-args-up-to-4-mb · supersedes
  note: MAX_ARGS is 4 MB where it was 8 KB, which the assertion states; the declared tools, the refusal of any other name and the unread relay are unchanged.

## References
