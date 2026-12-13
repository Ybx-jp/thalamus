---
id: A0347-the-console-attaches-the-app-source-token-on-the-v2-tree
kind: claim
stated: 2026-12-13T13:21:01-08:00
author: cl-master
grade: argued
supersedes: A0332-the-console-attaches-the-app-source-token-server-side
verbatim_change: the source's tree is /v2/console/ where it was /v1/console/, and the console's own calls (a plan, a tool call) go through the same function; where the token is attached and what is relayed are unchanged
verbatim_sha: 6f160befeee31e60d8ca4fa751ec7c6cb042f0c81d2a975e1ecc68a9792ba28a
---

## Assertion

The console forwards a request under /api/source/ to the app source's /v2/console/ tree with the source's bearer token read from the token file and attached by the console process, and relays only the source's status, body and a fixed list of reply headers, so the token never reaches the browser.

## Scope

metric: where the app source's token is attached and what of the source's reply reaches the browser
cohort: every request the console forwards to a configured app source, the browser's and the console's own
condition: the token file named by --app-source-token-file; the path checks that keep a forward inside /v2/console/ are part of the same function

## Grounds

- code: packages/thalamus-console/src/thalamus_console/app_source.py § "forward" =sha256:4df4578311fdfad54002fa22e3aa9f253384b554328f9fb32606a6b999e72e8b

## Warrant

forward builds the URL as the source's base, /v2/console/ and the checked rest, reads the token from the token file inside the server process, adds it with add_unredirected_header, and returns a Reply built by _relay holding the source's status, body and only the headers named in PASSED_HEADERS, none of which carries the request's own Authorization header, so the token has no path into the response the console sends.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References
- docs/console.md · standing · cites-as-live
- docs/console-apps.md · standing · cites-as-live
