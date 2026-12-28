---
id: A0345-the-console-refuses-an-app-source-whose-contract-major-is-not-2
kind: claim
stated: 2026-12-13T13:21:00-08:00
author: cl-master
grade: argued
supersedes: none
verbatim_sha: f01a9553c9d58532aa97d4437c94f87c1da54d019d7e78e9902d0b334a3743bf
---

## Assertion

Every time the console lists the apps it asks the source GET version before forwarding the listing, and refuses the source unless the answer names a contract whose major is 2: the listing is answered 502 with one sentence saying why, and nothing more is forwarded for it.

## Scope

metric: whether GET /api/source/apps reaches the source's app list
cohort: every GET /api/source/apps on a console configured with an app source
condition: the check is made on the listing only; an app's files and API calls are forwarded without it

## Grounds

- code: packages/thalamus-console/src/thalamus_console/app_source.py § "CONTRACT_MAJOR" =sha256:05afa9ee0e3c6b7c59d7c678a0bae38d2c5a210ebf71ce4e488c8938e11c0753
- code: packages/thalamus-console/src/thalamus_console/app_source.py § "version_error" =sha256:b79a5b35fb55fbe136da90d3bf6ddfa1ab9abb9d503a7ce6d19a3b36cbf8f2e2

## Warrant

version_error forwards GET version and returns a sentence for a non-200 answer and for a contract whose part before the first dot is not CONTRACT_MAJOR (2), and the empty string otherwise; Handler._source calls it whenever rest is apps and a source is configured, and sends 502 with that sentence instead of forwarding when it is not empty. A section ground cannot pin a method, so the call site is named here rather than pinned.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-27T16:24:22-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0375-the-console-asks-the-contract-version-before-the-apps-and-the-kinds · supersedes
  note: The console now asks the version before it asks for the source's kinds of notification too, so the condition that the check is made on the listing only no longer holds. What the listing does is unchanged, and the successor restates it.

## References
