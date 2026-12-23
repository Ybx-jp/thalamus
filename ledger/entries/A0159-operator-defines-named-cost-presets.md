---
id: A0159-operator-defines-named-cost-presets
kind: claim
stated: 2026-09-23T23:31:21-07:00
author: main
grade: measured
supersedes: none
verbatim_sha: aa79a9f18ccf896a6e957907bd4418e341ee11aad7de6ca635f1d220b4af7801
---

## Assertion

A manifest's cost field names a preset the operator defines in presets/cost.yaml under the config root, with inherit built in and setting nothing, and a manifest naming an undefined preset fails to load.

## Scope

metric: where a cost preset is defined and what happens to a manifest that names one
cohort: every manifest loaded through load_manifest
condition: the cost dimension only

## Grounds

- code: src/thalamus/contract/capabilities.py § "Dimension" =sha256:ded60f797071bfb98eab98aa7e41d275cd02cc005c0c16081e28dfcf5d9259ee
- code: src/thalamus/contract/manifest.py § "load_manifest" =sha256:31535bb70ed2d7be5fba0aa35300825fd5905fadaddfbb5b2ebe1cecd24c3fbe
- code: src/thalamus/contract/manifest.py § "presets_file" =sha256:9d42af3900610af66cbdb33f028a43b7eff14191678c1358090985762bc4cb36

## Warrant

Dimension.presets adds the built-in inherit and refuses a declaration that redefines it, and Dimension.resolve raises on an undefined name; presets_file places the file at presets/<dimension>.yaml under the config root, and load_manifest resolves the selection against it and re-raises with the manifest's path.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-09-24T01:03:35-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/capabilities.py § "Dimension" =sha256:ded60f797071bfb98eab98aa7e41d275cd02cc005c0c16081e28dfcf5d9259ee
  artifact: sha256:1a82509173a51271590c447733193450a823400034583d60762eb8a38ea2583b
  note: propagated from a moved ground

- 2026-09-24T01:03:35-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "load_manifest" =sha256:31535bb70ed2d7be5fba0aa35300825fd5905fadaddfbb5b2ebe1cecd24c3fbe
  artifact: sha256:b125f2424b186f292bc9cc0f19ef4fa48cbbe28a4870796a70d2b22b42671401
  note: propagated from a moved ground

- 2026-09-24T01:10:00-07:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/capabilities.py § "Dimension" =sha256:1a82509173a51271590c447733193450a823400034583d60762eb8a38ea2583b
  note: Dimension admits an integer-range setting beside the closed lists; inherit, the refusal to redefine it and the refusal of an undefined name are unchanged

- 2026-09-24T01:10:00-07:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "load_manifest" =sha256:b125f2424b186f292bc9cc0f19ef4fa48cbbe28a4870796a70d2b22b42671401
  note: load_manifest resolves every dimension's selection in a loop instead of cost alone, re-raising with the manifest's path as before; an undefined cost preset still fails the load
- 2026-09-29T00:31:25-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "load_manifest" =sha256:b125f2424b186f292bc9cc0f19ef4fa48cbbe28a4870796a70d2b22b42671401
  artifact: sha256:841f3a4e9bde3b515b489a6d4165d2dd3335f91be21f542e92aec8aa6cd2f2d7
  note: propagated from a moved ground

- 2026-09-29T00:31:35-07:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "load_manifest" =sha256:841f3a4e9bde3b515b489a6d4165d2dd3335f91be21f542e92aec8aa6cd2f2d7
  note: load_manifest now re-raises a validation failure as a ValueError naming the file; preset resolution and the refusal of an undefined preset are unchanged, so the assertion is unaffected
- 2026-11-23T20:53:28-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "load_manifest" =sha256:841f3a4e9bde3b515b489a6d4165d2dd3335f91be21f542e92aec8aa6cd2f2d7
  artifact: sha256:4085508c61e2be255a086a93f47e86abb7d41d6e731b267c22be25a32709b2f5
  note: propagated from a moved ground

- 2026-11-23T20:56:00-08:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "load_manifest" =sha256:4085508c61e2be255a086a93f47e86abb7d41d6e731b267c22be25a32709b2f5
  note: The function now records the config root on the loaded manifest. The assertion is unaffected.
- 2026-12-22T18:07:37-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "load_manifest" =sha256:4085508c61e2be255a086a93f47e86abb7d41d6e731b267c22be25a32709b2f5
  artifact: sha256:ecdf55bf98244ef2c7a088d34ec23ea928e92ef0722637150a36b7bbd5d27fda
  note: propagated from a moved ground
- 2026-12-22T18:07:37-08:00 · corroborated · grade: measured · author: architect
  evidence: code: src/thalamus/contract/manifest.py § "load_manifest" =sha256:ecdf55bf98244ef2c7a088d34ec23ea928e92ef0722637150a36b7bbd5d27fda
  note: load_manifest validates the parsed document with model_validate and also re-raises a YAML parse or text-decoding error as a ValueError naming the file; preset resolution and the refusal of an undefined preset are unchanged, so the assertion is unaffected

## References

- docs/concepts.md · standing · cites-as-live
