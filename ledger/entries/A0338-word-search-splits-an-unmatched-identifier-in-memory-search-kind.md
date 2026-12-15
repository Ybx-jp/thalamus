---
id: A0338-word-search-splits-an-unmatched-identifier-in-memory-search-kind
kind: claim
stated: 2026-12-11T08:38:35-08:00
author: cl-master
grade: argued
supersedes: A0207-word-search-splits-an-unmatched-identifier
verbatim_change: the predecessor named the agentic plan as a caller of lexical_by_kind, and that plan is removed; the Scope's cohort now names the MCP tool that runs the search, and the rule itself is unchanged
verbatim_sha: d923f33d6b46f1efe5b41d43930ae6e357e345e6a38a5b22c21c14346d11188f
---

## Assertion

A word search over one kind of node, as the memory_search_kind MCP tool runs it through lexical_by_kind, searches a compound identifier as written first, and only when that finds no node of the kind does it search the identifier's parts, split on underscores, dots, slashes, colons, hyphens and lower-to-upper case boundaries, each part then counting as a term of its own toward the two-term match floor.

## Scope

metric: which terms a word search over one kind scans for, and which count toward its match floor
cohort: queries passed to lexical_by_kind, which memory_search_kind passes its query to unchanged
condition: a part of two characters or fewer, a stopword, or `test`/`tests` is dropped; a query grows to at most MAX_TERMS terms by splitting; an all-lowercase compound with no separator is searched whole only

## Grounds

- code: src/thalamus/substrate/vocabulary.py § "lexical_by_kind" =sha256:7ed569bed86a93b1771f596ce9a5ec3e4f3b9f9d9a253f5a4b524fa6af0ceaa9
- code: src/thalamus/substrate/vocabulary.py § "identifier_parts" =sha256:8c269f15809453492019bdefa8205eaae9018b6550677700285dcb801491ed20
- code: src/thalamus/harness/mcp_server.py § "memory_search_kind" =sha256:7833c598c7679790c36d5ab4f0ac0b98768cd6626c495b93925a9f1ad07c3e42
- search: corpus=src/thalamus; query="identifier_parts"; date=2026-12-11

## Warrant

memory_search_kind hands its query and kind to lexical_by_kind as they arrived, bounding only the limit. lexical_by_kind appends a keyword to its terms when its scan finds a node, and otherwise replaces it with the parts identifier_parts returns, scanning each and stopping once the terms reach MAX_TERMS; the floor is the smaller of two and the number of terms. identifier_parts returns nothing for a token with no separator or case boundary, so such a token is a term that matched nothing. A search of src/thalamus for identifier_parts finds its definition and one caller, lexical_by_kind, which reads the parts only in the branch taken after a keyword's scan found nothing, so no other path splits a query.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/cli.md · standing · cites-as-live
