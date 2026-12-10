---
id: A0266-the-console-never-follows-a-source-redirect-or-relays-a-short-reply
kind: claim
stated: 2026-11-23T23:38:32-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: e077d4e659da9d30ee09c73818f921fc0c4e5207de1cdfd035a32c8454027da2
---

## Assertion

The console never follows a redirect from the jobs source, so the source's token never reaches the host a Location header names, and it answers 502 instead of relaying a reply whose body is shorter than its declared Content-Length or longer than the console's cap.

## Scope

metric: what the console does with a 3xx, a truncated body and an oversized body from the jobs source
cohort: every request jobs_source.forward sends, on its success and its HTTPError paths
condition: the token is also attached as an unredirected header, so the redirect refusal is not the only thing keeping it from a second host

## Grounds

- code: packages/thalamus-console/src/thalamus_console/jobs_source.py § "_NoRedirects" =sha256:668b651dcc0322177a3accad65ead75c69b2e78e97b9ea43021d84fa7f9320a7
- code: packages/thalamus-console/src/thalamus_console/jobs_source.py § "_relay" =sha256:a265b735b41e52520d7a7ea219ad5716c1830e7ca57bdd6eb98d3840d9143379
- code: tests/test_console_jobs_source.py § "test_a_redirect_is_refused_and_the_token_goes_nowhere" =sha256:77157c06c17af998e7426f418c2d5b41c86686cc62b2bdefa2a570304fcad382
- code: tests/test_console_jobs_source.py § "test_a_truncated_reply_is_a_failure_not_a_short_answer" =sha256:c96ea59434ab543e3c668e67fab238d7c01f6d4654ea155be9bcc24d21f3ee1d

## Warrant

_NoRedirects.redirect_request returns None, so urllib raises the 3xx as an HTTPError, which forward turns into a 502 without opening the Location; _relay reads one byte past the cap and compares what arrived with Content-Length, answering 502 for either mismatch, and forward sends both its success and its HTTPError replies through it. The two tests show it over real HTTP: the redirect target records no request, and a source that declares 500 bytes and sends 7 gets a 502.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: code: tests/test_console_jobs_source.py § "test_a_redirect_is_refused_and_the_token_goes_nowhere" =sha256:77157c06c17af998e7426f418c2d5b41c86686cc62b2bdefa2a570304fcad382
  artifact: sha256:46673434e0acdef8615114d532878ae0aa36f58f3becd30a089e4eb9b6cd01ab
  note: propagated from a moved ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: code: tests/test_console_jobs_source.py § "test_a_truncated_reply_is_a_failure_not_a_short_answer" =sha256:c96ea59434ab543e3c668e67fab238d7c01f6d4654ea155be9bcc24d21f3ee1d
  artifact: sha256:0fedd9e41f405ad7fd9fec081bab0a62e8cac25f1b0ca5614f2e4debfe7cbba3
  note: propagated from a moved ground
- 2026-12-10T00:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: tests/test_console_jobs_source.py § "test_a_redirect_is_refused_and_the_token_goes_nowhere" =sha256:46673434e0acdef8615114d532878ae0aa36f58f3becd30a089e4eb9b6cd01ab
  note: The fake source's redirect route moved under apps/x/api/, the only kind of path the console now forwards; the 502, the redirected error and the redirect target recording nothing are unchanged. The assertion is unaffected.
- 2026-12-10T00:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: tests/test_console_jobs_source.py § "test_a_truncated_reply_is_a_failure_not_a_short_answer" =sha256:0fedd9e41f405ad7fd9fec081bab0a62e8cac25f1b0ca5614f2e4debfe7cbba3
  note: The fake source's short route moved under apps/x/api/; the 502 and the truncated error are unchanged. The assertion is unaffected.
- 2026-12-10T14:22:03-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/jobs_source.py § "_NoRedirects" =sha256:668b651dcc0322177a3accad65ead75c69b2e78e97b9ea43021d84fa7f9320a7
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T14:22:03-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/jobs_source.py § "_relay" =sha256:a265b735b41e52520d7a7ea219ad5716c1830e7ca57bdd6eb98d3840d9143379
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T14:22:03-08:00 · contested · grade: argued · author: propagation
  evidence: code: tests/test_console_jobs_source.py § "test_a_redirect_is_refused_and_the_token_goes_nowhere" =sha256:46673434e0acdef8615114d532878ae0aa36f58f3becd30a089e4eb9b6cd01ab
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T14:22:03-08:00 · contested · grade: argued · author: propagation
  evidence: code: tests/test_console_jobs_source.py § "test_a_truncated_reply_is_a_failure_not_a_short_answer" =sha256:0fedd9e41f405ad7fd9fec081bab0a62e8cac25f1b0ca5614f2e4debfe7cbba3
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T14:26:00-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0335-the-console-never-follows-an-app-source-redirect-or-relays-a-short-reply · supersedes
  note: jobs_source.py is renamed app_source.py and the two tests moved to tests/test_console_app_source.py; _NoRedirects moved byte for byte and _relay only rewords its 502 messages. The claim is restated in the new names with its grounds at the new paths, which freshness can watch.

## References
