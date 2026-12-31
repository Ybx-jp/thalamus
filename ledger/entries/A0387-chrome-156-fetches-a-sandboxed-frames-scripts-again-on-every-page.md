---
id: A0387-chrome-156-fetches-a-sandboxed-frames-scripts-again-on-every-page
kind: claim
stated: 2026-12-31T13:55:45-08:00
author: cl-master
grade: argued
supersedes: none
verbatim_sha: 290d1731f0438c91238bbb2a1bcdbec100d10ea80839885ef1653689d594ec42
---

## Assertion

In Chrome 156, each page loaded in a frame sandboxed with allow-scripts alone requests its scripts and stylesheets from the server in full, even when an earlier page of that frame loaded the same files and they were served as immutable or with an ETag.

## Scope

metric: whether a sandboxed frame's scripts and stylesheets are reused from the HTTP cache by a later page
cohort: Chrome 156 (156.0.8078.79), frames whose sandbox leaves out allow-same-origin, as app.html's does
condition: the HTTP cache is split by site, which a build turns on for itself, so a build that leaves it off can reuse the files; the frame's own HTML is a navigation and is outside this, as are reuse within one page load and other browsers

## Grounds

- source: chromium-http-cache-transient-key · §net/http/http_cache.cc
- source: chromium-http-cache-transient-key · §net/http/http_cache_transaction.cc
- source: chromium-http-cache-transient-key · §net/base/network_isolation_key.cc

## Warrant

A frame sandboxed without allow-same-origin has an opaque origin, so requests its page makes carry a network isolation key whose frame site is opaque, which IsOpaque and so IsTransient report. With the cache split, GenerateCacheKey returns no key for a transient one, and the transaction then passes the request through without reading or writing an entry, so there is no stored copy to reuse or validator to send. A run on 2026-12-31 agrees: a local HTTP/1.1 server logged a host page opened twice in one browser context, its frame loading a script and a stylesheet served max-age=31536000, immutable and a no-cache script with an ETag. In Chrome 156.0.8078.79, headless, with sandbox=allow-scripts, the second opening requested both immutable files again and the ETag script with no If-None-Match, while the frame's HTML was revalidated with If-None-Match; without the sandbox attribute neither immutable file was requested and the script was revalidated. Playwright's Chromium 160.0.8195.19 reused the files in the sandboxed frame too; whether it leaves the cache unsplit was not checked. The run is not recorded in this repository, which is why the grade is argued.

## Backing

- source: chromium-http-cache-transient-key · §net/http/http_cache.cc
  speaker: Chromium authors
  quote: […] "Requests with a transient NetworkIsolationKey should not be cached when" […]
- source: chromium-http-cache-transient-key · §net/http/http_cache_transaction.cc
  speaker: Chromium authors
  quote: […] "This prevents resources whose origin is opaque" […]

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console-apps.md · standing · cites-as-live
