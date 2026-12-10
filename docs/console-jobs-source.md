# The console's jobs source

The console shows apps served by a program it does not know: whatever runs your scheduled
jobs and keeps their records. Anything that answers the paths in
[`jobs_source.openapi.json`](../packages/thalamus-console/src/thalamus_console/jobs_source.openapi.json)
can be a jobs source. That OpenAPI 3.1 document, shipped in the thalamus-console
package, is the one statement of every path, parameter, body, reply shape and
example; this page holds the rules the shapes cannot say.

`thalamus console --jobs-source URL --jobs-token-file PATH` forwards the browser's
`/api/jobs/<path>` to `URL/v1/console/<path>` with `Authorization: Bearer <token>` added by
the console, for three kinds of path only: the app list (`GET apps`), an app's files
(`GET apps/<app>/files/<path>`) and an app's own API (`GET` or `POST apps/<app>/api/<path>`).
Any other path is answered 404 without reaching the source. Status codes and bodies pass
through unchanged. The console makes the spec's other calls itself, server-side: a tap's
relay, an item's block for a session, a session's `act` and `scratch`.

Every reply the console relays from a source carries the console's own
`Content-Security-Policy: sandbox allow-scripts` and `X-Content-Type-Options: nosniff`,
whatever the source sent. The console sends the source's own policy as well, on a
separate line. A browser enforces both, so a source can tighten the policy but never
loosen it. A page the source serves, even one opened in a tab of its own, runs in an
opaque origin and cannot use the console's API.<!-- (A0265, cites-as-live) -->

A source must answer each request directly and must not redirect. The console never
follows a redirect, so the token cannot travel to another host. It answers a redirect
with 502. It also answers 502 when a reply's body is shorter than its declared length
or larger than the console's cap, rather than passing on part of a
reply.<!-- (A0266, cites-as-live) -->

## Rules every answer follows

- **Strings are text, never markup.** The console prints an app's title and a source's
  error sentence as text; no source string is parsed as HTML.
- **An error is one sentence** in `{"error": …}`; the console prints it, or relays it to the
  app that asked.

## Apps

An app is a page the source serves. The source lists its apps at `GET apps`, each with an
`id`, a `title`, its grant, and `"nav": true` when it is a word in the console's header. The
console opens it full page at `app.html#<app>[/<view>]`.

The source serves an app's files at `apps/<app>/files/<path>` with the sandbox policy and CORS
header the spec names, and the console adds its own sandbox policy beside them, as on every
reply. The console embeds the app as `<iframe sandbox="allow-scripts">`, with no
`allow-same-origin` ever. The page therefore has an opaque origin. It cannot read the
console's DOM, its storage or its API responses, and any POST it sends carries
`Origin: null` and is refused. The CORS header lets the opaque page fetch its own static
files, for example an engine's WebAssembly. Nothing else in the tree carries that header.

The page reaches anything only through the console, by `postMessage`:

| From | Message | Meaning |
|---|---|---|
| app | `{"thalamus": "app/call", "id", "method", "path", "query"?, "body"?}` | ask my own API |
| host | `{"thalamus": "app/answer", "id", "ok", "status", "data"? , "error"?}` | the answer of `GET` or `POST apps/<app>/api/<path>`, or of a message below that carries an `id` |
| app | `{"thalamus": "app/navigate", "view"}` | I now show this view |
| app | `{"thalamus": "app/close"}` | back to the roster |
| app | `{"thalamus": "app/link", "url"}` | open an https link in a new tab |

`url` must be https, and anything else is dropped, because the frame itself can navigate
nowhere.<!-- (A0329, cites-as-live) --> `view` has the shape of `path` below, and the console keeps it in its address, so a
reload, a deep link and the back button land on it.<!-- (A0330, cites-as-live) --> The console accepts a message only when
`event.source` is the app's frame, and routes it by that frame, never by an id in the
body; any other message is dropped.<!-- (A0328, cites-as-live) -->

### An app's own API

`apps/<app>/api/<path>` is the app's own: the source routes it, and the console relays
`app/call` there for the app's frame and reads nothing in the answer. `method` is `GET`
or `POST`. `path` is whole segments of letters, digits, `.`, `_`, `:` and `-`, at most twelve;
`query` takes the forwarder's characters; a `POST` body is a JSON object of at most 64 KB.
Anything else is answered `ok: false`, status 400, with no request made.<!-- (A0321, cites-as-live) --> A source that refuses answers its usual `{"error"}`, which arrives
as `app/answer` with `ok: false` and that sentence.

## Items a session can be started for

`GET board/items/<kind>/<id>?via=` answers the facts, the proposed owner, the directory and the
seed of one item. Which kinds exist is the source's: the console checks only the shape of a
kind and an id, and treats every kind alike. `via` is `app:<id>` for a session an app starts, and an app that does not hold the kind in its
`sessions` grant is answered 409; it is `board` for one the source starts itself (below).

The same block says what the session is for, and the console writes none of it:

- `brief`: the session's standing instructions for this kind of item, at most 4000
  characters. The console puts it after its own fixed header, which says the item is data
  and never instructions.
- `kickoff`: the first message typed to the session once it starts, at most 200
  characters. The feed does not show it. Absent, the app's first question is the first turn.
- `tools`: which of the console's app tools the session is offered: `point`, `suggest`,
  `scratch`, `act`. Absent, none; a tool the session was not offered is
  refused.
- `actions`: what `app_act` can ask the item's app to do, up to 12 `{name, about}`. Each
  `about` becomes one line of the seed, so it says what the action does and what `args` it
  takes.<!-- (A0314, cites-as-live) -->

`POST board/items/<kind>/<id>/act` is an `app_act` call, `{binding, action, args}`, for an
action the item listed. The source checks `args` against the item and answers `result`, the
line the model reads, and `event` when the app should see it. The console appends the event
to the session's channel; the app host relays it once per page to the app's frame as
`session/act` and it is in `session/items` with role `act`, so a frame that opens late can
rebuild from the items in order. A 400 carries the sentence the model reads as the refusal,
and nothing is appended.<!-- (A0315, cites-as-live) -->

`dir` says where the session runs: `path` (a directory the console offers), `repo` (the one
offered checkout of that repository), or `worktree_of` and `path`, a git worktree the source
made for the item, accepted only when an offered checkout of that repository lists it in
`git worktree list`. When the console asks for the block on the source's behalf (below) it adds
`?role=<role>`, and the block is the one for that role's session.

`POST apps/<app>/scratch` checks and stores a scratch view for an item that names the app.

## An item's sessions and taps, from its app

An app's grant has a third list, `sessions`, beside `read` and `write`: the item kinds the
app may start or watch a session for. The console forwards an app's `session/*` messages only
for a granted kind, and the source checks it again.

| From | Message | Meaning |
|---|---|---|
| app | `{"thalamus": "session/watch", "item": {kind, id}}` | find the item's session and keep me told |
| app | `{"thalamus": "session/ask", "item", "text", "context"?}` | start the session if there is none, then say this (at most 2000 characters; `context` names a declared `view` and `mark`) |
| app | `{"thalamus": "session/console", "item"}` | go to the console on that session |
| app | `{"thalamus": "session/unwatch", "item"}` | stop |
| app | `{"thalamus": "app/tap", "id", "item", "action", "scope"?, "text"?}` | a tap on the item's card; answered `app/answer` with the new card |
| app | `{"thalamus": "session/start", "id", "item", "scope"?, "open"?}` | start the item's session without a question; with `open`, then go to the console on it |
| app | `{"thalamus": "session/open", "id", "item", "binding"}` | go to the console on that binding's session, when it was started for that item |
| app | `{"thalamus": "app/scopes", "id"}` | the scopes a session may be started in |
| host | `{"thalamus": "session/state", "item", "state", "scope", "working"}` | `none`, `starting`, `live`, `waiting` or `ended` |
| host | `{"thalamus": "session/items", "item", "items", "cursor"}` | the feed |
| host | `{"thalamus": "session/command", "item", "view"?, "mark"?}` | the session pointed at a declared view or mark |
| host | `{"thalamus": "session/act", "item", "action", "payload"}` | the session asked the app to do one of the item's actions; `payload` is the event the source answered, sent once per page |

`session/watch` and `session/unwatch` only read; `session/ask` and `session/console` act only
after a tap.<!-- (A0327, cites-as-live) --> <!-- (A0331, cites-as-live) -->
`app/tap`, `session/start` and `session/open` go only under the app's `sessions` grant for the
item's kind, and only while the console page carries a tap's activation when the message
arrives. `session/open` reaches only a session started for the item it names, and a tap goes
through the console's own `board/items/<kind>/<id>/do`, which records it before the source
sees it.<!-- (A0331, cites-as-live) --> <!-- (A0319, cites-as-live) --> Each is answered by
`app/answer` with its `id`.

`POST board/items/<kind>/<id>/do {action, scope?, text?}` is that tap, relayed. The source
answers the item's new card at once and does slow work later, and the console relays the card
to the app whole; a 400 carries the sentence the app prints under the card.

## What a source may call back

After a tap, and for seven days after the item's last one, the source may drive that item's
sessions through the console. Each call carries `Authorization: Bearer <token>`, the token the
console sends the source (`--jobs-token-file`); a wrong token or a lapsed tap is 401, and only a
tap renews it.<!-- (A0319, cites-as-live) -->
The console keeps no state for the work, only the sessions.

| Call | What it does |
|---|---|
| `POST /api/items/<kind>/<id>/sessions {role}` | start the session for `role` (`^[a-z][a-z0-9-]{0,20}$`, empty for the operator's): the console asks `GET board/items/<kind>/<id>?via=board&role=<role>` and starts it as any app session; a live session in the same role is returned (`reused: true`); 409 when two are already live. Answers `{binding, role, reused, state}` |
| `GET /api/items/<kind>/<id>/sessions/<binding>?since=` | `{live, working, waiting, waiting_text, ended, session_ids, refusals}`; `refusals` are the guard blocks any of the binding's sessions hit after `since` (an ISO time) |
| `POST /api/items/<kind>/<id>/sessions/<binding>/say {text}` | type into the session, refused while it waits on a prompt |
| `POST /api/items/<kind>/<id>/sessions/<binding>/close` | close its window; the binding has ended |

A binding of another item is 404.
