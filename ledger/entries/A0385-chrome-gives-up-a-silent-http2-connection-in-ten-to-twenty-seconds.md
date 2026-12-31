---
id: A0385-chrome-gives-up-a-silent-http2-connection-in-ten-to-twenty-seconds
kind: claim
stated: 2026-12-31T13:50:54-08:00
author: cl-master
grade: argued
supersedes: none
verbatim_sha: d21eccf99d0014041225800f45facf989bbe32bd939d6d0d8e7395b3a200fb93
---

## Assertion

Chrome gives up an HTTP/2 connection that has gone silent only after a check of its own, 10 seconds after a request is made on a connection quiet for longer than that and up to about 20 seconds after the last data on one that was busy, and it keeps requests made without credentials on a separate connection.

## Scope

metric: how long requests wait on a dead HTTP/2 connection, and which requests share one
cohort: Chrome 156 (Chromium 156.0.8078.79) over HTTP/2
condition: the connection is silent rather than reset, and requests keep being made on it; HTTP/3, HTTP/1.1 and other browsers are outside this

## Grounds

- source: chromium-http2-ping-and-privacy-mode · §net/spdy/spdy_session.cc
- source: chromium-http2-ping-and-privacy-mode · §net/spdy/spdy_session_key.cc

## Warrant

A request on a session with nothing read for more than kSpdyDefaultConnectionAtRiskOfLossSeconds (10) sends a ping first, and CheckPingStatus drains the session when nothing has been read by kHungIntervalSeconds (10) later. A session read from more recently sends no ping until a request comes after those 10 seconds, so its end is about 20 seconds after its last data. DeterminePrivacyMode gives a request without credentials a different privacy mode, and the session key compares that mode, so the two kinds never share a session. The runs described at the head of the console's net.js agree: live again 11.3 s after a quiet spell and 20.4 s after a busy one, with a request made without credentials answered in 0.1 s; they are not recorded in this repository, which is why the grade is argued.

## Backing

- source: chromium-http2-ping-and-privacy-mode · §net/spdy/spdy_session.cc
  speaker: Chromium authors
  quote: […] "If there has been no read activity in the session for some time," […] "then send a preface-PING." […]

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/static/net.js · standing · cites-as-live
