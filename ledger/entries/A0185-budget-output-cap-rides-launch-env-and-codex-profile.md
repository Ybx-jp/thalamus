---
id: A0185-budget-output-cap-rides-launch-env-and-codex-profile
kind: claim
stated: 2026-09-24T02:17:06-07:00
author: main
grade: measured
supersedes: none
verbatim_sha: 628f259e5b3f6a4e8d134fadf40c880f89d454eba8b259b2ee822f6888f54a9d
---

## Assertion

A budget preset's max_tool_output_tokens reaches a pinned Claude Code session as BASH_MAX_OUTPUT_LENGTH at four characters a token, clamped to 150000, and as MAX_MCP_OUTPUT_TOKENS and CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS, on an env prefix of the launch argv; it reaches a codex pin as tool_output_token_limit in the scope's profile.

## Scope

metric: how the tool-result cap reaches each harness
cohort: pins launched through launch_argv and codex profiles rendered by render_codex_profile
condition: measured 2026-09-24 on Claude Code 2.1.281: with BASH_MAX_OUTPUT_LENGTH=2000, `seq 1 5000` reached the model cut to about 527 lines, and the model read the rest from the file Claude Code saved the full output to; the cap bounds what one result puts in context, not what the session can reach. A subagent inherits its launcher's environment, so it is capped as its launcher is.

## Grounds

- code: src/thalamus/harness/budget.py § "claude_output_env" =sha256:dfb2c995327934d87c1ca986c5d059bd67e0d77bcc074dd773b3b45f7e2762c8
- code: src/thalamus/harness/budget.py § "launch_env" =sha256:6e7274a0e9414c5e72d8af87f35c59b60d89bdf61152aae1fb1bda8a995e2df8
- code: src/thalamus/harness/launcher.py § "launch_argv" =sha256:9903832749283d245cd16744318d8e3e7aca651b35e10620fe099f929590ddd5
- code: src/thalamus/harness/pin.py § "_codex_cost_keys" =sha256:204ad63767a038651c44e5b22aae230284be4ea5d6e08d1e8ddc838eed735c82
- entry: A0183-tool-output-caps-are-launch-settings · cites-as-live

## Warrant

claude_output_env maps the preset key onto the three variables, launch_env returns them for Claude Code only, launch_argv prefixes them with env ahead of the binary, and _codex_cost_keys writes tool_output_token_limit into the codex profile. Those are the settings each harness reads its cap from (A0183).

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-10-16T17:35:24-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/harness/launcher.py § "launch_argv" =sha256:9903832749283d245cd16744318d8e3e7aca651b35e10620fe099f929590ddd5
  artifact: sha256:ac91a7149680b15f49aabf30c6f45af2dc167f49e0e42caa99e5be66e110e0e5
  note: propagated from a moved ground
- 2026-10-16T17:45:00-07:00 · corroborated · grade: measured · author: architect
  evidence: code: src/thalamus/harness/launcher.py § "launch_argv" =sha256:ac91a7149680b15f49aabf30c6f45af2dc167f49e0e42caa99e5be66e110e0e5
  note: Only a docstring reference changed, from `pin.launch_flags` to `rooms.launch_flags`. Moved by #342, which takes tmux and room handling out of core into console/; the assertion is unaffected.
- 2026-12-01T17:43:36-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/harness/launcher.py § "launch_argv" =sha256:ac91a7149680b15f49aabf30c6f45af2dc167f49e0e42caa99e5be66e110e0e5
  artifact: sha256:b41775a992791ea2ce7297daa2dd523c7901921bad4386ebedd3a5de9fbf671c
  note: propagated from a moved ground
- 2026-12-01T18:10:00-08:00 · corroborated · grade: measured · author: architect
  evidence: code: src/thalamus/harness/launcher.py § "launch_argv" =sha256:b41775a992791ea2ce7297daa2dd523c7901921bad4386ebedd3a5de9fbf671c
  note: A new optional extra_env parameter adds entries to the same env prefix the budget cap rides; the cap's carriage is unchanged.
- 2026-12-10T09:13:19-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/harness/launcher.py § "launch_argv" =sha256:b41775a992791ea2ce7297daa2dd523c7901921bad4386ebedd3a5de9fbf671c
  artifact: sha256:c0064bb9df4949fc476d6d16cf68bd0b8b0f31cb08da0f03caeeae5f3e6a9581
  note: propagated from a moved ground

- 2026-12-10T09:20:00-08:00 · corroborated · grade: measured · author: cl-master
  evidence: code: src/thalamus/harness/launcher.py § "launch_argv" =sha256:c0064bb9df4949fc476d6d16cf68bd0b8b0f31cb08da0f03caeeae5f3e6a9581
  note: Only the docstring changed, calling the console's board sessions app sessions and naming console/app_sessions.py; the env prefix the cap rides is unchanged. The assertion is unaffected.

## References

- docs/concepts.md · standing · cites-as-live
- src/thalamus/harness/budget.py · standing · cites-as-live
- src/thalamus/harness/pin.py · standing · cites-as-live
