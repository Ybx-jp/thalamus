---
id: A0376-the-console-keeps-the-last-list-of-kinds-it-accepted
kind: claim
stated: 2026-12-27T16:28:26-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: acced3a9b48c3bf41deda676ced9e93046ac9dbcbaff1879f179758b46ca03da
---

## Assertion

The console takes an app source's list of notification kinds whole or not at all: a list with anything out of shape is refused, and the last list it accepted stays, with the operator's switches, while the source is down, refused or restarted. A source that has never given a list it accepts is not shown.

## Scope

metric: which list of kinds the console shows and sends under
cohort: every answer an app source gives to GET notifications, and every time it gives none
condition: a list kept for another source address is not used; a source that answers 404 has declared nothing and its earlier kinds go; a field the console does not know is ignored, not out of shape

## Grounds

- code: packages/thalamus-console/src/thalamus_console/notify_source.py § "checked" =sha256:91a05c3581504734c1b5412399172915c8680d90668243d3ee942542a5a2a22a
- code: packages/thalamus-console/src/thalamus_console/notify_source.py § "SourceKinds" =sha256:5b7de3dd6adef9f29f7f9d18e32f1182ae26c8b16fe6d94bce7440cc5dc426f3
- code: tests/test_console_notify_source.py § "test_a_list_out_of_shape_is_refused_whole" =sha256:fc2d3a5b1a3d2aef0e47be435da621c93fed484ead6b324903d41f7bf21d3897
- code: tests/test_console_notify_source.py § "test_the_last_list_survives_a_restart_with_the_source_down" =sha256:eea17e9490499f2b0028ac6278a6ec5c7d87fe58c64b5147127d8991e13d00d1
- code: tests/test_console_notify_source.py § "test_a_source_that_has_never_given_a_list_is_not_there" =sha256:2bc0c57eef4e5067005b826a23dd948f042a37ea697689dab94282e34039faaa
- entry: A0373-app-source-and-console-tell-one-wait-once · distinguishes
- entry: A0374-an-app-source-notifies-only-under-a-declared-kind-to-a-console-page · distinguishes
- entry: A0375-the-console-asks-the-contract-version-before-the-apps-and-the-kinds · distinguishes

## Warrant

`checked` raises on the first field out of shape and returns nothing partial. `SourceKinds.refresh` replaces the list only with what `checked` returned, or an empty one for a 404, and writes it to source.json, which the next console reads when the address is the same; any failure returns with the list untouched. `groups` is empty until there is a list. The switches are kept by notify.py under the kind's id, apart from the list. A0373, A0374 and A0375 are about what the console does with the kinds, and what it asks first.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console-apps.md · standing · cites-as-live
- docs/console.md · standing · cites-as-live
