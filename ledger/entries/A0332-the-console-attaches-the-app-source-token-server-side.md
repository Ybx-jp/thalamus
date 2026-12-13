---
id: A0332-the-console-attaches-the-app-source-token-server-side
kind: claim
stated: 2026-12-10T14:24:37-08:00
author: cl-master
grade: argued
supersedes: A0262-the-console-attaches-the-jobs-source-token-server-side
verbatim_change: the names only: /api/jobs/ is /api/source/, the jobs source is the app source in app_source.py, and --jobs-token-file is --app-source-token-file; what is forwarded, where the token is attached and what is relayed are unchanged
verbatim_sha: bcbe0d4f4690414414281ead66283c8e0cd2aeebba1c2baa2eb373f4831f18de
---

## Assertion

The console forwards a request under /api/source/ to the app source's /v1/console/ tree with the source's bearer token read from the token file and attached by the console process, and relays only the source's status, body and a fixed list of reply headers, so the token never reaches the browser.

## Scope

metric: where the app source's token is attached and what of the source's reply reaches the browser
cohort: every request the console forwards to a configured app source
condition: the token file named by --app-source-token-file; the path checks that keep a forward inside /v1/console/ are part of the same function

## Grounds

- code: packages/thalamus-console/src/thalamus_console/app_source.py § "forward" =sha256:f0d557ebed61bf3482b5efe43774fdf2e5c35e2366592b5f6c47917ec363b538

## Warrant

forward builds the Authorization header from the token file inside the server process, adds it with add_unredirected_header, and returns a Reply built by _relay holding the source's status, body and only the headers named in PASSED_HEADERS, none of which carries the request's own Authorization header, so the token has no path into the response the console sends.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-13T13:20:28-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/app_source.py § "forward" =sha256:f0d557ebed61bf3482b5efe43774fdf2e5c35e2366592b5f6c47917ec363b538
  artifact: sha256:4df4578311fdfad54002fa22e3aa9f253384b554328f9fb32606a6b999e72e8b
  note: propagated from a moved ground

- 2026-12-13T13:40:00-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0347-the-console-attaches-the-app-source-token-on-the-v2-tree · supersedes
  note: forward now sends to the source's /v2/console/ tree, which the assertion names as /v1/console/; where the token is attached and what is relayed are unchanged.

## References
