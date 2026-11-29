---
id: A0275-exchange-tools-serve-only-their-parties
kind: claim
stated: 2026-11-28T16:07:05-08:00
author: main
grade: argued
supersedes: none
verbatim_sha: 244422771aa399868db3892acd8b77abedaa6649c9af7d117da48253483efef7
---

## Assertion

memory_exchanges serves a pinned session the exchanges its scope is party to, as the asker or as the consulted expert, and no others. A search returns answered exchanges only. Reading one by ticket returns a party its exchange whether it is open or answered, and returns the same empty answer for an exchange the scope is not party to as for a ticket that was never minted. The scope is the server's pin, so a main session reads an exchange it was not party to through memory_query.

## Scope

metric: which exchanges memory_exchanges returns to a session, by search and by ticket
cohort: every memory_exchanges call, from any pinned scope, main included
condition: this tool's filtering; memory_query's own confinement is entry A0242, and where the vertex lives is entry A0274

## Grounds

- code: src/thalamus/substrate/reader.py § "search_exchanges" =sha256:d0ac3f6be6e555f4badb70860c4c69212a0b1430ec8e1f214ec0936b9eb7fa6d
- code: src/thalamus/substrate/reader.py § "read_exchange" =sha256:4762496800705cec47f59079cba6184444a4963968ef1c54d4b751c254077d8a
- code: src/thalamus/harness/mcp_server.py § "memory_exchanges" =sha256:5a1dff5602c0de84f9916e1dfa4cd7596f4909ccba3edf0998464ebd8dd50878

## Warrant

search_exchanges and read_exchange both carry the party test inside the traversal, matching the scope against the vertex's `expert` or `from_scope`, and search_exchanges also requires status answered while read_exchange tests no status, so a party, main included, reads its own open exchange by ticket; read_exchange returns None whether the vertex is missing or the test fails, and memory_exchanges passes them the server's SCOPE, never a parameter, and answers None with the same refusal. memory_query runs main unconfined (A0242), which is the read left to main for an exchange it was not party to.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- src/thalamus/substrate/reader.py · standing · cites-as-live
