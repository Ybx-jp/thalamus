---
id: A0334-the-console-sandboxes-every-app-source-reply
kind: claim
stated: 2026-12-10T14:24:38-08:00
author: cl-master
grade: argued
supersedes: A0265-the-console-sandboxes-every-jobs-source-reply
verbatim_change: the proxy is /api/source/ rather than /api/jobs/, the module is app_source.py, and the test is test_every_source_reply_carries_the_consoles_own_sandbox_policy in tests/test_console_app_source.py; the cohort now names the console's own 404 for a path it does not forward, which the predecessor's test already reached; the forced headers and how they are sent are unchanged
verbatim_sha: fc7bc1f6b5838ac2507faa8264e5711613b5807c01526bf6e0d6eb1525015820
---

## Assertion

Every reply the console relays under /api/source/ carries the console's own Content-Security-Policy of sandbox allow-scripts and X-Content-Type-Options nosniff whatever the source sent, with the source's own policy sent as a further header line, so a document a source serves runs in an opaque origin even when opened at top level and cannot use the console's API.

## Scope

metric: the header lines on a reply relayed from the app source
cohort: every response the console's /api/source/ forward answers, including the console's own 404 for a path it does not forward and the forwarder's own 400 and 502
condition: a browser enforces every Content-Security-Policy header it receives, so the source's policy can narrow and not widen; whether a given page still works under the sandbox is the page's concern

## Grounds

- code: packages/thalamus-console/src/thalamus_console/app_source.py § "FORCED_HEADERS" =sha256:e1096bcd8e8befd5c85d181ebabd9edaa6015607d70b651670a699eac72a1742
- code: packages/thalamus-console/src/thalamus_console/app_source.py § "relay_headers" =sha256:cb594449300cdf6842453f4078d91a7cd112166ce0529861f273c4adb2f27600
- code: tests/test_console_app_source.py § "test_every_source_reply_carries_the_consoles_own_sandbox_policy" =sha256:8b33bbc3b32938bb266c2a0c7a0d8d8549a13c0e798ab32743b149da3c2c69fb

## Warrant

FORCED_HEADERS holds the sandbox policy and nosniff; relay_headers always starts from it and appends the source's policy and CORS header as separate lines; Handler._source sends relay_headers on every forwarded reply and FORCED_HEADERS on the 404 for a path it does not forward, and the test checks the lines over real HTTP on a file reply, a JSON reply, a source 404 and the console's own 404 for two paths it does not forward.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References
- docs/console-app-source.md · standing · cites-as-live
