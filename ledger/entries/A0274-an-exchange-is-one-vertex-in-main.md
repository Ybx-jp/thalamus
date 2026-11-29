---
id: A0274-an-exchange-is-one-vertex-in-main
kind: claim
stated: 2026-11-28T16:07:04-08:00
author: main
grade: argued
supersedes: none
verbatim_sha: 95facd013383c4563b8f5baa71924eb96d18a271085df3cae5d90a26ea0572be
---

## Assertion

Every Exchange vertex is minted in the main scope, as `scope:main:exchange:<ticket>`, whichever scopes are party to the consultation. The asking scope and the consulted expert are properties of that one vertex, so a consultation between two experts is a single record and not a relay through a main session.

## Scope

metric: which scope an Exchange vertex is minted in, and where the parties to it are recorded
cohort: every consultation opened through open_exchange, whoever asks and whoever is consulted
condition: the vertex and its party properties only; who may read it is entry A0275, and the single-act mint is entry A0094

## Grounds

- code: src/thalamus/harness/consultation.py § "exchange_vid" =sha256:2e8b79fc922adef68e2cc5f0d2cc46a5aa2e550164598c189a7bbced0cc68ea8
- code: src/thalamus/harness/consultation.py § "open_exchange" =sha256:53ad9c98c554939334b32e375ea986879cabdcc1aca4c401d3c37d13a2b9cf55
- entry: A0055-consultation-exchange-is-the-only-live-write · distinguishes
- entry: A0094-minting-the-ticket-is-the-write · distinguishes
- entry: A0255-an-autonomous-run-consults-at-tier-two · distinguishes

## Warrant

exchange_vid builds every exchange's vertex id with the main scope and nothing from either party, and open_exchange, the one place an exchange is minted, passes that id to write_exchange with the consulted expert and the asking scope as `expert` and `from_scope` properties of the same vertex, so the parties are data on one record and no session or edge stands between them. The entries resting on open_exchange beside it claim other things about the same call: that the exchange is the only live write (A0055), that the mint is the write (A0094), and the tier an autonomous asker's record carries (A0255); this one claims where the record lives and how its parties are held.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- src/thalamus/harness/consultation.py · standing · cites-as-live
- src/thalamus/contract/ontology.py · standing · cites-as-live
