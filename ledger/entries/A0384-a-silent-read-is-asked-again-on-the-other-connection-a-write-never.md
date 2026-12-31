---
id: A0384-a-silent-read-is-asked-again-on-the-other-connection-a-write-never
kind: claim
stated: 2026-12-31T13:50:54-08:00
author: cl-master
grade: argued
supersedes: none
verbatim_sha: ac559714cacb0fc5d4c4bf2c9c931118e0f30119813835e0e62709cc81351b22
---

## Assertion

A GET the console's pages make that has no answer after 1.2 seconds is asked a second time with the other credentials mode, and the good answer that comes sooner is used; a request with any other method is made once.

## Scope

metric: how many times the pages send one request, and which answer they take
cohort: every request made through netFetch, which the roster's req and the app page's hostFetch both call
condition: an upload goes by XMLHttpRequest and is outside this; the second attempt's answer counts only with a 2xx status, while the first attempt's counts whatever its status; both end at the caller's timeout; the mode that answered is used first from then on, for writes too

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/net.js § "netFetch" =sha256:5d293d8d3926448a5cfc26aae6259d870a9af9060813ce379c589dd1d3f2e39b
- js: packages/thalamus-console/src/thalamus_console/static/net.js § "HEDGE_MS" =sha256:e71800eba25cb3cc5a153bbb7a1a917226b9fd63849663d2bdf72f4f00772da7
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "req" =sha256:25a31e46104af6d31d8424e544639ee1cc9ac57ea691dbdf3260dbe9becf9b1b
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "hostFetch" =sha256:defa7b9306150480edf449bc37828144899b19a8f01a97daf48d28fc425f3cd1
- entry: A0385-chrome-gives-up-a-silent-http2-connection-in-ten-to-twenty-seconds · cites-as-live

## Warrant

netFetch sets the timer for the second attempt only when the method is absent or GET, and clears it when the first attempt answers; go(1) uses the other of same-origin and omit, and throws on a status outside 2xx so that such an answer never settles the call. In Chrome the two modes are different connections (A0385), so an answer can come while the first connection is dead; another browser may put both on one, and then the second attempt gains nothing and the call ends at its timeout as before.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/static/net.js · standing · cites-as-live
