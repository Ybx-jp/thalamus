# Release review: a go/no-go meeting

A release go/no-go review run with `thalamus.meeting` (contract: `docs/meetings.md`).

- `review`: the release manager chairs; backend, frontend and docs report readiness, name
  risks (the chair summarizes), question each other in three exchanges (`full`, `addressed`,
  `summarized`), submit blockers blind (checked by `validate`), and the chair decides.
- `retro`: the same release afterwards, with no chair.

```
python3 run.py          # scripted meetings, prints the minutes (--keep writes the review's)
python3 -m unittest     # tests; HeadlessClaude runs against a fake `claude` on PATH
```

`transports.py` has `Scripted` (table-driven) and `HeadlessClaude` (`claude -p`; first turn
`--session-id`, later turns `--resume`, prompt after `--`; environment `THALAMUS_SCOPE`,
`THALAMUS_ROOM`, `THALAMUS_OCCASION`). `close()` returns the `thalamus extract` command line
for each session; run them after the meeting.
