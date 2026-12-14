---
id: A0001-pinned-scope-is-resolved-once-at-process-start
kind: claim
stated: 2026-09-13T19:47:23-07:00
author: main
grade: measured
supersedes: none
verbatim_sha: 3a1818e15d9f9e83aecf110ef2237ec6d6cc8012bd92b0aafbc24206c194e817
---

## Assertion

The MCP server resolves the scope it serves once, at import time, from its own environment, so a session's pin is fixed for the life of the process.

## Scope

metric: where and how often the served scope is determined
cohort: the MCP server process a pinned session talks to
condition: the module-level binding only; what the individual tools then do with that scope is each tool's own claim

## Grounds

- code: src/thalamus/harness/mcp_server.py § "SCOPE" =sha256:73c525c221ca6e6b0c1dedf6f6e5bd7601dd1018ab7f47d1b126c2f6d2e90b70

## Warrant

The scope is a module-level binding evaluated when the module is imported, which happens once per process, and its only input is the process environment read by resolve_pin. A module-level name evaluated once cannot be re-evaluated later in the same process, so nothing after startup can move it.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-10-16T17:45:40-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/harness/mcp_server.py § "SCOPE" =sha256:73c525c221ca6e6b0c1dedf6f6e5bd7601dd1018ab7f47d1b126c2f6d2e90b70
  artifact: sha256:5f1664a6409820aad355a35d58176038e6b3b2fde3e687f9673693f4f7101118
  note: propagated from a moved ground
- 2026-10-16T17:55:00-07:00 · corroborated · grade: measured · author: architect
  evidence: code: src/thalamus/harness/mcp_server.py § "SCOPE" =sha256:5f1664a6409820aad355a35d58176038e6b3b2fde3e687f9673693f4f7101118
  note: Only wording in the section changed: #342 retires "roster" where it meant the set of experts or the console's tmux windows. The assertion is unaffected.
- 2026-12-14T00:00:58-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/harness/mcp_server.py § "SCOPE" =sha256:5f1664a6409820aad355a35d58176038e6b3b2fde3e687f9673693f4f7101118
  artifact: sha256:3213150e0a14894a59fe2d86730d22df877479f54a279d140327777f0dd16672
  note: propagated from a moved ground
- 2026-12-14T00:01:22-08:00 · corroborated · grade: measured · author: cl-master
  evidence: code: src/thalamus/harness/mcp_server.py § "SCOPE" =sha256:3213150e0a14894a59fe2d86730d22df877479f54a279d140327777f0dd16672
  note: SCOPE = resolve_pin() and its comment are unchanged; the section now runs on over two new module bindings after it, ROOM (resolve_room) and ROOM_RECALL, which are separate names. The served scope is still bound once at import from the environment, so the assertion is unaffected.

## References

- CONTRIBUTING.md · standing · cites-as-live
- README.md · standing · cites-as-live
- docs/concepts.md · standing · cites-as-live
