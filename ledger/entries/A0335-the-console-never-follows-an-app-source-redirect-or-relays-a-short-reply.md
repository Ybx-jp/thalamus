---
id: A0335-the-console-never-follows-an-app-source-redirect-or-relays-a-short-reply
kind: claim
stated: 2026-12-10T14:24:39-08:00
author: cl-master
grade: argued
supersedes: A0266-the-console-never-follows-a-source-redirect-or-relays-a-short-reply
verbatim_change: the names only: the jobs source is the app source and jobs_source.forward is app_source.forward, with the tests in tests/test_console_app_source.py; the redirect refusal and the length checks are unchanged
verbatim_sha: ad36cb919acae8ca92cf0e43e7e397625a9225e8360f9640d131047a91e31045
---

## Assertion

The console never follows a redirect from the app source, so the source's token never reaches the host a Location header names, and it answers 502 instead of relaying a reply whose body is shorter than its declared Content-Length or longer than the console's cap.

## Scope

metric: what the console does with a 3xx, a truncated body and an oversized body from the app source
cohort: every request app_source.forward sends, on its success and its HTTPError paths
condition: the token is also attached as an unredirected header, so the redirect refusal is not the only thing keeping it from a second host

## Grounds

- code: packages/thalamus-console/src/thalamus_console/app_source.py § "_NoRedirects" =sha256:668b651dcc0322177a3accad65ead75c69b2e78e97b9ea43021d84fa7f9320a7
- code: packages/thalamus-console/src/thalamus_console/app_source.py § "_relay" =sha256:76525cba3b276d6ecd161a204306a5bf2a6ea1835b6176b420ad8065542688d6
- code: tests/test_console_app_source.py § "test_a_redirect_is_refused_and_the_token_goes_nowhere" =sha256:2704367aa8a9c5595681d1020813882d12335f318d7d3d0c23c54d4fe9eb18bb
- code: tests/test_console_app_source.py § "test_a_truncated_reply_is_a_failure_not_a_short_answer" =sha256:cd57a766fb78c47f4da3e49ae6afef7657e7e7ad8b58dea8b87582ae2b54c719

## Warrant

_NoRedirects.redirect_request returns None, so urllib raises the 3xx as an HTTPError, which forward turns into a 502 without opening the Location; _relay reads one byte past the cap and compares what arrived with Content-Length, answering 502 for either mismatch, and forward sends both its success and its HTTPError replies through it. The two tests show it over real HTTP: the redirect target records no request, and a source that declares 500 bytes and sends 7 gets a 502.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References
- docs/console-app-source.md · standing · cites-as-live
