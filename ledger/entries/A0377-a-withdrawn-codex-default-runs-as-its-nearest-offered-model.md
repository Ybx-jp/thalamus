---
id: A0377-a-withdrawn-codex-default-runs-as-its-nearest-offered-model
kind: claim
stated: 2026-12-28T22:42:47-08:00
author: main
grade: argued
supersedes: none
verbatim_sha: 40313aba0934e12340f467d5461c05ab02da0e3cb0ae5a568493f3d103e5ec63
---

## Assertion

A codex model this repository pins, as the default or for a cost class, is replaced once the live catalog gives it an upgrade record or drops it: an upgrade record is followed to the model it names, and a slug the catalog does not carry runs as the highest-priority offered model of its family, else of the next family up, else of the next one down. A model named for one run is passed through as written; a model stored as a pass's setting that the catalog no longer offers is set aside with its CLI choice, and the pass runs as if it had no setting.

## Scope

metric: which codex model a pinned slug runs as, and what becomes of a model the operator named
cohort: the codex default used by distillation, ingestion, delegation and the console panel, and the CODEX_MODELS slugs rendered into profiles
condition: the catalog is readable and the dropped slug is in a family the module lists with an offered model in some listed family; otherwise the slug stands. Says nothing about whether the stand-in extracts as well

## Grounds

- code: src/thalamus/harness/codex_models.py § "current" =sha256:bfb4259229885b940b631e4111419d00b41c7fcc7d038a98e5e1674a1d80a342
- code: src/thalamus/harness/codex_models.py § "_stand_in" =sha256:d50836d5ae015ad3290d7e6ef9ce6c0473e4723f5c23a5aecfe940834f39b8b4
- code: src/thalamus/harness/agents.py § "_codex_live_successor" =sha256:69855e134ccaa134861e0550aab6fdbe9f90d50017323739edf23e7c23fcfe06
- code: src/thalamus/harness/pin.py § "_codex_cost_keys" =sha256:204ad63767a038651c44e5b22aae230284be4ea5d6e08d1e8ddc838eed735c82
- code: src/thalamus/harness/extraction.py § "run_extraction" =sha256:1a4555ed63265543f61c7a09269b69142c0caadc752af010b218eccd8380b00f
- code: src/thalamus/harness/extractor_policy.py § "unusable" =sha256:d3e258c240b233e3a3d27ee550dfee6bac130f720fb8bd02628451491c3e6075
- code: src/thalamus/harness/extractor_policy.py § "effective" =sha256:82de419001d96d02f2a0ab48377e8c61f479d7946e074088c3a1e64f35ef6a09
- code: src/thalamus/harness/extractor_policy.py § "resolve" =sha256:8c4100b94c9c6382f9d68f82d22c6fb205b144726d16aeaf8dbb23b13a6314b1
- code: tests/test_codex_models.py § "test_a_slug_the_catalog_dropped_runs_as_its_nearest_offered_model" =sha256:200512eb7b6a639392e40024e7cdfab16cba8e29f65fadf5f1a8a30cbcaf2c83
- code: tests/test_codex_models.py § "test_distillation_on_the_default_survives_the_default_being_withdrawn" =sha256:4db97b547331a813719180be1c3e6b88f6c23c51c670512aa20ef27235001d9a
- code: tests/test_codex_models.py § "test_a_model_the_operator_names_is_never_substituted" =sha256:923d1f09ba9ff48b563dff09d21e3579317a0918de8ac82bbc8a310a7c0611cc
- entry: A0162-cost-preset-lands-in-codex-profile · distinguishes
- entry: A0163-codex-debug-models-refreshes-unless-bundled · distinguishes
- entry: A0164-codex-model-list-follows-the-live-catalog · distinguishes

## Warrant

current follows upgrade records and hands a slug the catalog does not carry to _stand_in, which walks FAMILIES from the slug's own family upward and then downward over the offered models in priority order. _codex_cost_keys passes each CODEX_MODELS slug through current, and _codex_live_successor passes the pinned default through it for AgentCLI.current_default, which resolve and run_extraction read only when no model was given. unusable reports a stored model missing from the offered list, effective then returns an empty selection, and resolve goes on to the inherited setting or the pass's own default. A0163 and A0164 are about which catalog is read, and A0162 about where a profile carries the model.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/concepts.md · standing · cites-as-live
- docs/console.md · standing · cites-as-live
