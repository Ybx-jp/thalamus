---
id: A0023-manifest-declares-claim-kinds-not-node-types
kind: claim
stated: 2026-09-13T20:21:27-07:00
author: main
grade: measured
supersedes: none
verbatim_sha: 8330ae9f578a2d21e8a874eaef5f71fcd1ec3e680f85b1476e51c8a616d90994
---

## Assertion

An expert manifest declares the claim kinds its scope may write; it does not declare new node types.

## Scope

metric: what a manifest's declaration actually adds to the ontology
cohort: every expert manifest
condition: the manifest's own fields only

## Grounds

- code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:d03dc8e58b57c24f4a93820cb23808f177551a7e4dc6a0d35e8cd150b07c34e0

## Warrant

ExpertManifest's fields include claim_kinds and nothing that declares a node label, so the schema itself is the boundary between what a manifest can and cannot add.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-09-23T22:35:09-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:d03dc8e58b57c24f4a93820cb23808f177551a7e4dc6a0d35e8cd150b07c34e0
  artifact: sha256:e98fbd992a5691484fe1919985f26636e29631899880fc2e2e245464dfb709da
  note: propagated from a moved ground

- 2026-09-23T22:40:00-07:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:e98fbd992a5691484fe1919985f26636e29631899880fc2e2e245464dfb709da
  note: ExpertManifest gained a `cost` field selecting a variant of a declared dimension, with its validator and accessor; it declares no node type, so the assertion is unaffected
- 2026-09-23T23:31:40-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:e98fbd992a5691484fe1919985f26636e29631899880fc2e2e245464dfb709da
  artifact: sha256:ab6bc12a7bf2285b36feb97fabff64355c98812fdb9b984b87f94b7aaec23930
  note: propagated from a moved ground

- 2026-09-23T23:50:00-07:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:ab6bc12a7bf2285b36feb97fabff64355c98812fdb9b984b87f94b7aaec23930
  note: the cost field now names an operator-defined preset and resolves it through a private attribute; still no node type declared, so the assertion is unaffected
- 2026-09-24T01:03:34-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:ab6bc12a7bf2285b36feb97fabff64355c98812fdb9b984b87f94b7aaec23930
  artifact: sha256:8f19ee8fefce8dcc7641297cc9e4e97debf5bf635830bcf61bb8de42a332a8b4
  note: propagated from a moved ground

- 2026-09-24T01:10:00-07:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:8f19ee8fefce8dcc7641297cc9e4e97debf5bf635830bcf61bb8de42a332a8b4
  note: a budget field joins cost, and presets resolve per dimension through one private mapping; still no node type declared, so the assertion is unaffected
- 2026-09-29T00:31:25-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:8f19ee8fefce8dcc7641297cc9e4e97debf5bf635830bcf61bb8de42a332a8b4
  artifact: sha256:3ef12bb520ff34e1f9f3f1449c2c3f6ab73c2f003500091bd43e3b8521cccf98
  note: propagated from a moved ground

- 2026-09-29T00:31:35-07:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:3ef12bb520ff34e1f9f3f1449c2c3f6ab73c2f003500091bd43e3b8521cccf98
  note: ExpertManifest gained model_config forbidding undeclared keys; it declares no node type, so the assertion is unaffected
- 2026-10-16T17:45:40-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:3ef12bb520ff34e1f9f3f1449c2c3f6ab73c2f003500091bd43e3b8521cccf98
  artifact: sha256:b65fad6b3e06f0440ee1686f649afff4af1258e0dfdb69d93764b818f0e4baeb
  note: propagated from a moved ground
- 2026-10-16T17:55:00-07:00 · corroborated · grade: measured · author: architect
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:b65fad6b3e06f0440ee1686f649afff4af1258e0dfdb69d93764b818f0e4baeb
  note: Only wording in the section changed: #342 retires "roster" where it meant the set of experts or the console's tmux windows. The assertion is unaffected.
- 2026-11-23T17:37:45-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:b65fad6b3e06f0440ee1686f649afff4af1258e0dfdb69d93764b818f0e4baeb
  artifact: sha256:50a10758e207f8d803bc1f78b3aeb0bbf8eb5c4baeaedb9aaa21e78261cdcbf4
  note: propagated from a moved ground

- 2026-11-23T17:37:46-08:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:50a10758e207f8d803bc1f78b3aeb0bbf8eb5c4baeaedb9aaa21e78261cdcbf4
  note: The class gains a reports_to field defaulting to main. The assertion is unaffected.
- 2026-11-23T20:53:28-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:50a10758e207f8d803bc1f78b3aeb0bbf8eb5c4baeaedb9aaa21e78261cdcbf4
  artifact: sha256:95646f6236406d8384815d944e2a8707a0ca9050065318a227a737548d91f0ed
  note: propagated from a moved ground

- 2026-11-23T20:56:00-08:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:95646f6236406d8384815d944e2a8707a0ca9050065318a227a737548d91f0ed
  note: The class gains a rules field defaulting to the empty string and a private record of the config root it was loaded from. The assertion is unaffected.
- 2026-12-02T00:09:44-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:95646f6236406d8384815d944e2a8707a0ca9050065318a227a737548d91f0ed
  artifact: sha256:16d036f4d5f932910079798724f02e079ffe33bed82d0e65c22805a8b7bbe4e3
  note: propagated from a moved ground
- 2026-12-02T00:40:00-08:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:16d036f4d5f932910079798724f02e079ffe33bed82d0e65c22805a8b7bbe4e3
  note: ExpertManifest gained a credentials field and lost the shell_confinement method to a module function; it still declares claim kinds and no node types, so the assertion is unaffected
- 2026-12-02T00:45:46-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:16d036f4d5f932910079798724f02e079ffe33bed82d0e65c22805a8b7bbe4e3
  artifact: sha256:9fd890fef47aa946f91c68daa791e0a78c2df26ca6415c26db4057964a9cccd2
  note: propagated from a moved ground
- 2026-12-02T01:30:00-08:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:9fd890fef47aa946f91c68daa791e0a78c2df26ca6415c26db4057964a9cccd2
  note: ExpertManifest gained a docker field and a validator refusing it without write_roots; it still declares claim kinds and no node types, so the assertion is unaffected
- 2026-12-02T12:11:04-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:9fd890fef47aa946f91c68daa791e0a78c2df26ca6415c26db4057964a9cccd2
  artifact: sha256:f23a39dc078ffa6a1a7521c065d682726d15b6ea28ff54711ace00e123c4e816
  note: propagated from a moved ground

- 2026-12-02T12:20:00-08:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "ExpertManifest" =sha256:f23a39dc078ffa6a1a7521c065d682726d15b6ea28ff54711ace00e123c4e816
  note: ExpertManifest gained a spawn field and a validator tying it to write_roots; neither declares a claim kind or a node type, so the assertion is unaffected

## References

- docs/concepts.md · standing · cites-as-live
