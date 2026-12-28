---
id: A0373-app-source-and-console-tell-one-wait-once
kind: claim
stated: 2026-12-27T16:18:34-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: 6d42eca7bd556722f88c712ee5fc5b0400bd812fe494eb90478a9880fc75cafa
---

## Assertion

When an app source declares that one of its kinds covers its sessions, the console leaves the waits of app sessions to the source, and sends them itself only while the last list of kinds it accepted from the source is 90 seconds old or more; that kind's switch decides either way. A notification the source sends under the covering kind that names a session the console sees waiting, and the console's own, share one record, so a device that took one of them is not sent the other for the same wait, apart from the repeats named in Scope.

## Scope

metric: which of the two sends a covered wait, and how many of their notifications one device gets for it
cohort: waits of Claude Code sessions in the console's windows that are the session now behind an app session's handle, whether the source or one of its apps' pages started it, while the source's last accepted list has a covering kind
condition: a notification sent without the session, or before the console can read that the session waits, is not recorded, and the console may then send that wait too if the source goes silent; a source that answers with a list the console refuses counts as not answering; a source that answers but does not send leaves the wait unsent; the source is asked only while a device is on; a send that arrived but was reported as failed can be sent again, and a console that cannot read its own record of what was sent repeats waits still open; the source's notification is sent at once, in view or not, and the console's own waits as in A0372

## Grounds

- code: packages/thalamus-console/src/thalamus_console/waits.py § "Waits" =sha256:1103aed16654ffcd5cb403533dfb5a0f58ce9e548d44031d2d905f602ef578a9
- code: packages/thalamus-console/src/thalamus_console/notify_source.py § "SourceKinds" =sha256:5b7de3dd6adef9f29f7f9d18e32f1182ae26c8b16fe6d94bce7440cc5dc426f3
- code: packages/thalamus-console/src/thalamus_console/notify_source.py § "SILENT_S" =sha256:ad01bdd652ee705fbf5b2df689bf5757a993bc4197086bd4029bed2fd24c3600
- code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "session_ids" =sha256:fde31f877f9eda30910d6eaf599633ff15f54fa75cf98b1b9adf9292582a4de7
- code: packages/thalamus-console/src/thalamus_console/server.py § "_start_waits" =sha256:b2b09aa46e88bbbc8a9dd57c61c627caa258241348cfcf1ca95d72a678851fb7
- code: packages/thalamus-console/src/thalamus_console/notify.py § "recipients" =sha256:08c6fdc05d18de5ff1a30ca0ece82d2cfa17a69f5c86167a343de5733cc4094d
- code: tests/test_console_notify_source.py § "test_a_covered_wait_is_left_to_the_source_and_told_once" =sha256:1ec56a293768d3e762d1419a764107ce5fbf37ca0b25743a7c3f21030517cbb8
- code: tests/test_console_notify_source.py § "test_a_covered_wait_is_the_consoles_while_the_source_is_silent" =sha256:be04b7620437427a31d26c409a897ee4c3a3fe1598f0c7a282268387165b582b
- entry: A0370-claude-code-status-stamp-names-one-wait · cites-as-live
- entry: A0372-console-check-tells-a-wait-once-and-not-while-in-view · distinguishes
- entry: A0374-an-app-source-notifies-only-under-a-declared-kind-to-a-console-page · distinguishes

## Warrant

`Waits._consider` returns for a row marked `from_app` while the source has a covering kind and `answering` holds, which is that its last accepted list is younger than SILENT_S; otherwise it tells the wait under the covering kind. `SourceKinds.send` takes the wait's beginning from `Waits.began` and goes through the same `Waits.tell`, which holds one lock across the lookup, the send and the record, and sends only to devices not in the record. `recipients` returns nobody while that kind is off. The rows `_start_waits` gives the check are marked `from_app` when their session is among `session_ids`. Both tests drive the two sides over one wait and count what left. A0372 is about what the check does with every other wait. A0374 is about what any notification from the source needs, a wait's or not.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
- docs/console-apps.md · standing · cites-as-live
