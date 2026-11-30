---
id: A0282-a-declared-project-names-the-session-and-anchors-no-path
kind: claim
stated: 2026-11-30T02:55:25-08:00
author: main
grade: measured
supersedes: none
verbatim_sha: 895c411caf06076ac43434df2d49fbe54a93958e96dd5856aa456672bfd67f30
---

## Assertion

A project a launcher declares to extraction becomes the Session's project with evidence declared, while every Artifact the session touched keeps the project its own path proves; path anchoring reads only the cwd and touch kinds, so a declared project never anchors a path.

## Scope

metric: the project and project evidence written for a Session and its Artifacts when a project is declared
cohort: Claude Code, codex and Cursor sessions distilled through to_session_graph
condition: none

## Grounds

- code: src/thalamus/harness/transcripts.py § "to_session_graph" =sha256:29ff528dd46bd721a29b3159ebb70963bd8db293241a991c3e46e9f23ec00a91
- code: src/thalamus/substrate/artifact_paths.py § "PROVEN" =sha256:c6d5f7d694c3629bbdc982b191b26479ca16005a84e1ff71073db841262ebf90

## Warrant

to_session_graph sets the Session's project from declared_project when given, with ProjectEvidence.DECLARED, and builds each Artifact's project from the transcript facts alone. PROVEN holds only the cwd and touch values, and the anchor code filters on it.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/concepts.md · standing · cites-as-live
- src/thalamus/harness/transcripts.py · standing · cites-as-live
