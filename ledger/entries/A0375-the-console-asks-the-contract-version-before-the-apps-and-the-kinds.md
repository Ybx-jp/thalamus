---
id: A0375-the-console-asks-the-contract-version-before-the-apps-and-the-kinds
kind: claim
stated: 2026-12-27T16:24:07-08:00
author: cl-master
grade: argued
supersedes: A0345-the-console-refuses-an-app-source-whose-contract-major-is-not-2
verbatim_sha: aa1d411aca4ef3e734e25c087b5851031f7b872fa5db5ffffd6d238dd1d21f1b
verbatim_change: the cohort and metric now take in the console's question for the source's kinds of notification; the condition no longer says the check is made on the listing only
---

## Assertion

Before the console forwards the app list, and before it asks the source for its kinds of notification, it asks the source GET version, and goes no further unless the answer names a contract whose major is 2: the listing is answered 502 with one sentence saying why, and the kinds are not asked for, the last list accepted being kept.

## Scope

metric: whether GET /api/source/apps and the console's own GET notifications reach the source
cohort: every GET /api/source/apps, and every time the console asks for the kinds, on a console configured with an app source
condition: an app's files and API calls, a session's plan and a session's tool calls are forwarded without the check

## Grounds

- code: packages/thalamus-console/src/thalamus_console/app_source.py § "CONTRACT_MAJOR" =sha256:05afa9ee0e3c6b7c59d7c678a0bae38d2c5a210ebf71ce4e488c8938e11c0753
- code: packages/thalamus-console/src/thalamus_console/app_source.py § "version_error" =sha256:b79a5b35fb55fbe136da90d3bf6ddfa1ab9abb9d503a7ce6d19a3b36cbf8f2e2
- code: packages/thalamus-console/src/thalamus_console/notify_source.py § "SourceKinds" =sha256:5b7de3dd6adef9f29f7f9d18e32f1182ae26c8b16fe6d94bce7440cc5dc426f3
- entry: A0373-app-source-and-console-tell-one-wait-once · distinguishes
- entry: A0374-an-app-source-notifies-only-under-a-declared-kind-to-a-console-page · distinguishes

## Warrant

version_error forwards GET version and returns a sentence for a non-200 answer and for a contract whose part before the first dot is not CONTRACT_MAJOR (2), and the empty string otherwise. Handler._source calls it whenever rest is apps and a source is configured, and sends 502 with that sentence instead of forwarding when it is not empty; a section ground cannot pin a method, so that call site is named here rather than pinned. SourceKinds._ask calls it before it forwards GET notifications and raises when it is not empty, and refresh then returns with the last list untouched. A0373 and A0374 are about what the console does with the kinds once it has them.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console-apps.md · standing · cites-as-live
