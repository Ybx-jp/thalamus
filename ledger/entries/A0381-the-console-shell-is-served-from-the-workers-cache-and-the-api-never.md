---
id: A0381-the-console-shell-is-served-from-the-workers-cache-and-the-api-never
kind: claim
stated: 2026-12-31T13:50:53-08:00
author: cl-master
grade: argued
supersedes: none
verbatim_sha: 1fc1abe20bdc198cfa7a30cbdf0d0147b5a70f52af1adf9a2c66f17f654cac2d
---

## Assertion

The console's service worker answers a request for a file of the shell from its own cache without asking the network, whatever query the address carries, and leaves every API request and every write to the network.

## Scope

metric: which of the console's requests are answered from the phone and which from the server
cohort: every request a page the service worker controls makes under the console's path
condition: the shell is the SHELL list; a file outside it is fetched, and a navigation outside it that fails falls back to the cached roster page; before the worker is installed everything comes from the network

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/sw.js § "fetch" =sha256:828b78bd4928296503f7778a5dfccff91a2a586e66f0110b6d0c941aa00fcd6d
- js: packages/thalamus-console/src/thalamus_console/static/sw.js § "SHELL" =sha256:80baf928fa17b7fefa287d46b97048d0d5f94c20accd1bc9f22f8f253fbec401
- js: packages/thalamus-console/src/thalamus_console/static/sw.js § "install" =sha256:f14fad023258f2e1a1f74556d255fab24330a507291ac7aa9971760832f7df5a

## Warrant

install puts every SHELL file in the cache named VERSION, fetched past the browser's HTTP cache. The fetch handler returns before respondWith for a method other than GET and for a path holding /api/, which leaves the request to the browser; for the rest it matches the VERSION cache with the query ignored and returns a hit before any fetch.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
