# Release review: a go/no-go meeting

I used `thalamus.meeting` for a release go/no-go review: a release manager chairs, and
backend, frontend and docs teams report readiness, cross-question each other about
risks, submit blockers (sealed, checked by `validate`), and the manager decides. I chose
it because the agenda kinds (report, exchange, sealed submit, decide, respond) map onto
a review I already know.

    python3 run.py          # scripted meeting, prints the minutes
    python3 -m unittest     # tests (HeadlessClaude is tested against a fake `claude`)

`transports.py` has `Scripted` (table-driven) and `HeadlessClaude` (`claude -p`, first
turn `--session-id`, later turns `--resume`).
