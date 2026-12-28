---
id: A0374-an-app-source-notifies-only-under-a-declared-kind-to-a-console-page
kind: claim
stated: 2026-12-27T16:18:34-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: 39db553e844ed09fe599fd2b9366ead8ae25b6944bfee0d28fcb503d0d0dd0d7
---

## Assertion

The console sends what an app source asks for only when the call carries the source's token and names a kind the source declared; the page a tap opens is built from an app id and a view, or from a session's id, so the source cannot name an address outside the console; and it is at most one attempt for each device that is on, none when the kind is switched off.

## Scope

metric: which calls to /api/notifications are sent, to whom, and what page they can open
cohort: every request to /api/notifications on a console with an app source that can send notifications
condition: the declared list is the last one the console accepted, asked for again before a kind is refused; whether the app exists is not checked; a notification under the covering kind about a session the console sees waiting goes only to devices that were on, with the kind switched on, when the wait began and that have not been told of it, which A0373 is about

## Grounds

- code: packages/thalamus-console/src/thalamus_console/notify_source.py § "SourceKinds" =sha256:5b7de3dd6adef9f29f7f9d18e32f1182ae26c8b16fe6d94bce7440cc5dc426f3
- code: packages/thalamus-console/src/thalamus_console/notify_source.py § "target" =sha256:ed252f71fae430a67b44d64169d5d6fb281599322cd569fea179db1eab802ba6
- code: packages/thalamus-console/src/thalamus_console/notify_source.py § "VIEW" =sha256:03841f94c39e92b8fb941c380298e9608bc0d57dc4809a2a47561ddf8f17c988
- code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "APP" =sha256:432c7e575e859cbca7cf09d663b5ff97ea16064347cdc386ce5790aaf149b784
- code: packages/thalamus-console/src/thalamus_console/notify.py § "recipients" =sha256:08c6fdc05d18de5ff1a30ca0ece82d2cfa17a69f5c86167a343de5733cc4094d
- code: packages/thalamus-console/src/thalamus_console/notify.py § "send_all" =sha256:2aad3d3c7925e6c8df273ec2b13c6f1638a213a7cbebcc39baced14ccb35feb3
- code: packages/thalamus-console/src/thalamus_console/app_routes.py § "source_handle" =sha256:ce5e06a6e95197fda67918fe1367f017f72b86652ae1a3c3b0a2082f8196651d
- code: tests/test_console_notify_source.py § "test_only_the_source_can_send" =sha256:9e66af5341a5a92e212b1bf47c7aa8edec2dd4cde93da21baee208a7b6c1fd15
- entry: A0344-the-app-source-reaches-the-session-routes-only-with-its-token · distinguishes

## Warrant

`source_handle` answers 401 before any route when the token is missing or wrong, and hands /api/notifications to `SourceKinds.send` through the host the server gives it, which the test drives over a socket. `send` refuses a kind not in `groups`, after one `refresh`, and refuses a call that names neither a page nor a started session. `target` writes `./app.html#` before an id and a view whose characters and shape VIEW and APP fix, and refuses anything else; the other page is `./#session=` and the id the console holds for the handle. `recipients` returns nobody when the kind is off, and `send_all` tries each device once. A0344 is about the same token check for the session routes.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console-apps.md · standing · cites-as-live
