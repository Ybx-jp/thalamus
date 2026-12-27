---
id: A0312-console-reads-prompt-cache-clock-from-usage
kind: claim
stated: 2026-12-06T00:40:45-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 813856016d3282d00d71574cd061840510a686df8b2c2a67baf8e5a4bce0f9c6
---

## Assertion

The console reads a Claude Code session's prompt cache clock from its transcript: every main-thread assistant record carries usage whose cache_creation splits the tokens the call wrote by lifetime into ephemeral_1h_input_tokens and ephemeral_5m_input_tokens, the cache expires at that record's timestamp plus that lifetime, a call that wrote nothing keeps the lifetime of the last call that did, and the context a next message sends is input_tokens plus cache_read_input_tokens plus cache_creation_input_tokens. An idle compaction writes a compact_boundary, its summary and an informational line and no usage of its own, and the next call creates the compacted context afresh whenever it is sent, so the console shows no clock from a compaction until the next call. After an expiry part of the context can still be read from the cache, because the system prompt and tools are shared with other sessions and stay warm through their traffic, so a prediction of what a message re-reads is an upper bound.

## Scope

metric: whether the served expiry and size equal what the next call measures, and whether a compaction leaves usage behind
cohort: Claude Code 2.1.337 session transcripts on this box, read 2026-12-06
condition: Claude Code only; the usage fields are the Messages API's, and the compaction and shared-prefix behaviour rest on the transcripts alone

## Grounds

- code: packages/thalamus-console/src/thalamus_console/prompt_cache.py § "usage_of" =sha256:ef281924b0047715dff9581b9e328c157ff099fd9cd4c5f8d1a5b871b3fbbf73
- code: packages/thalamus-console/src/thalamus_console/prompt_cache.py § "CacheClock" =sha256:e7da397434cf58079e49fc8048601c5b3ee5f577f980b62c80ddaf0d507ead5f

## Warrant

Read 2026-12-06 across ~/.claude/projects. Of 33,305 main-thread assistant records with usage, 33,295 wrote with a 1-hour lifetime, 2 wrote nothing (a pure read) and 8 were Claude Code's <synthetic> replies with all-zero usage; 5-minute writes occur in 9 main transcripts and 124 subagent transcripts. Five idle compactions (cbe74ee0, eb93816e, a2d09e56, 5bc435c8, 228080c2) each started about 54 minutes after the last call of a 1-hour cache and wrote compact_boundary, the summary and the informational line Compacted while idle, before the prompt cache expired, and no assistant record; the next call created the summary-sized context (42k in cbe74ee0 four minutes later, 58k in a2d09e56 1h40m later). Across the 400 newest transcripts, 9 consecutive main-thread calls more than the previous call's lifetime apart read at most 27% of the previous context from the cache (median 0) and created most of the rest; 4 of the 9 read about 30k, the shared system prompt and tools. Calls inside the lifetime read a median 99.99% of the previous context.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-25T13:34:04-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/prompt_cache.py § "CacheClock" =sha256:e7da397434cf58079e49fc8048601c5b3ee5f577f980b62c80ddaf0d507ead5f
  artifact: sha256:879604eca7d71ca45485c51e604f40f30406929cbd3bc5de58982e01582c9ca4
  note: propagated from a moved ground

- 2026-12-25T13:35:26-08:00 · corroborated · grade: argued · author: architect
  evidence: code: packages/thalamus-console/src/thalamus_console/prompt_cache.py § "CacheClock" =sha256:879604eca7d71ca45485c51e604f40f30406929cbd3bc5de58982e01582c9ca4
  note: CacheClock also tracks whether the last turn ended with background agents out. The expiry, lifetime, size and compaction reading are unchanged, so the assertion is unaffected.

## References

- packages/thalamus-console/src/thalamus_console/prompt_cache.py · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/transcript.py · standing · cites-as-live
- docs/console.md · standing · cites-as-live
