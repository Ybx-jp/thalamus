---
id: A0277-console-attaches-a-picture-by-pasting-its-path
kind: claim
stated: 2026-11-29T00:17:50-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 3e88a18c0cd1bfd9986ac4211b01f16a2c6e25413208cb69b096b90b5b4493b2
---

## Assertion

When the operator sends a picture from the console to a Claude Code session, the console puts the picture's path into the prompt as a bracketed paste and not as typed keys, because Claude Code attaches an image from a path only when the path arrives as a paste; anything that is not a picture is typed as a path.

## Scope

metric: how an attachment's path reaches a Claude Code prompt through `/api/send`, and whether the session receives the picture as an image
cohort: Claude Code 2.1.332 in a tmux pane, driven by the console's send path
condition: measured on Claude Code alone; other harnesses get the typed path for every attachment and are not covered

## Grounds

- code: packages/thalamus-console/src/thalamus_console/server.py § "_attach" =sha256:5cc3ca85435722596c21f76b4614055e5fcd128b9026ce6437922503d0e2cb77
- source: claude-code-work-with-images · §Work with images

## Warrant

The reference names pasting into the CLI and providing a path as ways to add an image, and does not say which input delivery turns a path into an attachment. Measured on 2.1.332 on 2026-11-28 with one variable changed: the same picture path typed into the pane with `send-keys -l` stayed text in the prompt and the model did not see the picture, while the path delivered with `paste-buffer -p` was replaced by `[Image #1]` and the turn's record carried the image block, followed by a meta record naming the source file. A PDF path stayed text either way. Submitting with no pause after the paste left the prompt unsent; 0.3 s and 0.6 s both submitted, a 10 MB JPEG included. A typed path at the end of the prompt leaves path completion open, and an Enter at once accepted a completion instead of submitting; the same path followed by a space submitted (measured 2026-11-29). `_attach` therefore pastes a picture's path, types every other path with a space after it, and pauses before the Enter.

## Backing

- source: claude-code-work-with-images · §Work with images
  speaker: Anthropic
  quote: "Copy an image and paste it into the CLI with `Ctrl+V`" […]
- source: claude-code-work-with-images · §Work with images
  speaker: Anthropic
  quote: "Provide an image path to Claude, for example" […]

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-02T22:38:30-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "_attach" =sha256:5cc3ca85435722596c21f76b4614055e5fcd128b9026ce6437922503d0e2cb77
  artifact: sha256:3078515b29a9e5cb3f2ea139875a882f8c7a593d97acf2eb47955161df98b21e
  note: propagated from a moved ground
- 2026-12-02T22:40:00-08:00 · corroborated · grade: argued · author: architect
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "_attach" =sha256:3078515b29a9e5cb3f2ea139875a882f8c7a593d97acf2eb47955161df98b21e
  note: the paste buffer is now named per paste (uuid) rather than per process, so concurrent sends cannot share it (#481); a picture's path still goes in by bracketed paste, every other path is still typed with a trailing space, and the pause before Enter is unchanged — the assertion is unaffected
- 2026-12-25T13:12:30-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "_attach" =sha256:3078515b29a9e5cb3f2ea139875a882f8c7a593d97acf2eb47955161df98b21e
  artifact: sha256:d3679ad217de9e92336aa4954beee4adf5ad35ef8f939b0acdb18b4f6899f446
  note: propagated from a moved ground
- 2026-12-25T13:12:51-08:00 · corroborated · grade: argued · author: architect
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "_attach" =sha256:d3679ad217de9e92336aa4954beee4adf5ad35ef8f939b0acdb18b4f6899f446
  note: only the comment on the typed path's trailing space changed; a picture's path is still pasted and every other path still typed, so the assertion is unaffected. The warrant's sentence that path completion takes the Enter did not hold when re-measured on 2.1.332 and 2.1.358 (#453), which found no completion menu for an absolute path; the read timing in A0363 is consistent with those failures and is not proven to be their cause

## References

- docs/console.md · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/server.py · standing · cites-as-live
