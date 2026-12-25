---
id: A0361-monitor-event-is-drawn-apart-with-its-lines
kind: claim
stated: 2026-12-25T13:09:33-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: d953078faa2dee5c36665d6e3512954ed4ff61a551c0913713b55d4a8a156d7c
---

## Assertion

The read view draws a Monitor event under its description in an inset, with the line breaks the event arrived with, held to four lines until a tap opens it.

## Scope

metric: whether each line of an event is drawn on a line of its own, and whether the event is seen without a tap
cohort: monitor notices in a Claude Code transcript that carry an event, stream-ended ones included
condition: the breaks are those left after the event's outer whitespace is stripped; a line wider than the inset still wraps

## Grounds

- code: packages/thalamus-console/src/thalamus_console/voices.py § "notice" =sha256:553a322b27300565f6b03b5560f74a9bed8b5d900d348812cd07cfa4f5ba07d9
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "noticeInset" =sha256:6b9f49d4a2d5f0e6a29ab7ab2e7d868c933204b5ecf6c29d6690e629a634b8ef
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "renderNotice" =sha256:9cf3f09d86d70c67c012ddcd2a5a460b418b6d2e0f94cfcb4be1ca48dde4966d

## Warrant

notice returns the event apart from the description and unflattened, with its line count. renderNotice appends the event outside the facts a tap opens, as the text of an rd-paste-body element, whose rule in style.css is white-space: pre-wrap. noticeInset holds that body to four lines through heldBody.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/voices.py · standing · cites-as-live
