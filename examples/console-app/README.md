# Notes: a console app source

A small app source (standard library only) serving one app, `notes`, to the console.

    echo secret > /tmp/tok
    python3 source.py --port 8399 --token-file /tmp/tok --dir /path/to/a/checkout \
        --console http://127.0.0.1:8378
    thalamus console --app-source http://127.0.0.1:8399 --app-source-token-file /tmp/tok

It demonstrates: the version/apps/files/api paths with bearer-token checking; an app page
that calls its own API through `app/call`; "Tidy this", which starts a session through
`session/start` and `sessions/plan` (spec; the key `note-<id>` keeps it to one session per note); a `replace_note` tool
whose result and `event` update the note in place via the `role: "event"` items of `session/items`; a kind of notification,
sent through the console when a note has been tidied (only with `--console`).

`--dir` must be a directory the console offers; `GET /api/host` on the console lists them.

Test: `python3 -m unittest`
