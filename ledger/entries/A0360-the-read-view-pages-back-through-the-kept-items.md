---
id: A0360-the-read-view-pages-back-through-the-kept-items
kind: claim
stated: 2026-12-25T13:02:19-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: aaeda6d614c44f2e38f4f1aeda734ec9d2af1e276acc35a41bf4433b4e1e3c02
---

## Assertion

The console's read view opens a session on its newest 60 items and, as the reader nears the top of the feed, loads the items before them 60 at a time, keeping the item in view in place, until the server has none older; the server keeps 400 items for a session.

## Scope

metric: which of a session's items the read view can draw by scrolling up
cohort: every session whose transcript the console can read, in the read view
condition: a page that has held items since before the server dropped them keeps showing them; the terminal view is not covered

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/app.js § "loadEarlier" =sha256:7f688bda038f3939b821e914642f9acf9e0265078d0b8b16b980ef455e2467f0
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "pageEarlier" =sha256:a043609433666bef8626336c828501a1a5c76ea5fbd84c549f9b733b8ae2f254
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "EARLIER_PAGE" =sha256:87db59f1a7ed313a9026d95ad9c8dc38f5f17ea36380540fd164d57f76bc477d
- code: packages/thalamus-console/src/thalamus_console/transcript.py § "MAX_ITEMS" =sha256:9792dc81672a387732b2bff2a3f43d913399b745eef7c266465d4a9b8a2d0b8b
- code: packages/thalamus-console/src/thalamus_console/transcript.py § "COLD_OPEN_ITEMS" =sha256:ef45946be1695148fe8283e49cc35741300ac5be19ff46bd567b103cfd61e5f1

## Warrant

COLD_OPEN_ITEMS bounds the first read and MAX_ITEMS the deque the server serves from. pageEarlier runs on every scroll and after every poll, and while the reader is within a screen of the top it asks loadEarlier for the EARLIER_PAGE ids before the first one held, ending at id 1 or at an answer with nothing older. Ids are issued consecutively, so an empty page means the server dropped everything before it. loadEarlier measures the first item in view before and after drawing and scrolls by the difference.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
