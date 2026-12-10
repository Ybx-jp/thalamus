# The console's jobs source

The console's jobs pages read a program the console does not know: whatever runs your
scheduled jobs and keeps their run records. Anything that answers the paths in
[`jobs_source.openapi.json`](../packages/thalamus-console/src/thalamus_console/jobs_source.openapi.json)
can be a jobs source. That OpenAPI 3.1 document, shipped in the thalamus-console
package, is the one statement of every path, parameter, body, reply shape and
example; this page holds the rules the shapes cannot say.

`thalamus console --jobs-source URL --jobs-token-file PATH` forwards
`/api/jobs/<path>` to `URL/v1/console/<path>` with `Authorization: Bearer <token>`
added by the console. Status codes and bodies pass through unchanged.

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

- **The source writes the text and picks the status; the page prints it.** Every line,
  title and number a page shows arrives already composed. A status is a word and a tone,
  and the page prints the word in the tone's colour without deciding anything about it.
  A page shown a tone it does not know prints the word in the muted colour, so a newer
  source still says what it means.<!-- (A0267, cites-as-live) -->
- **A run that did what it should carries no status word.** A run or a stage has a
  status only while it is running, or when it failed, found nothing or was skipped; a
  run that produced output sends what it produced instead ("5 kept · $1.04"), and the
  stored words `notable` and `silent` never reach a page. A finding arrives plain words
  first: a meta line ("qe dive · qe design · found Thu 01:12"), a headline, why it
  matters, its technical title and observation only when the job wrote a plain block
  (otherwise `why` already is the technical text) behind a fold the job labels, the
  evidence it rests on when there is any (quotes, a series or references, drawn in the
  row as one strip and in the sheet whole), its source as a short link to a page, and its
  newest rating. A finding never links to its run's raw stream.<!-- (A0276, cites-as-live) -->
  A board widget's result carries two footers: `source`, where its
  numbers come from in words and the job its link opens, and `foot`, the table and
  column names the board shows only while it is being edited.<!-- (A0273, cites-as-live) -->
- **A rating set is data.** The verdicts an item kind takes, each verdict's question and
  reasons, the writing reasons, and the note's placeholder and limit arrive with the
  items (`ratings`), and every place a verdict is given draws them through one component.
  A verdict tap stores the label alone, with no reasons, and opens the reasons; Done
  stores the verdict, the reasons and the note, sending the reasons as a list even when
  none is picked. Each POST is the whole rating and the newest wins. Switching to another
  verdict keeps the writing reasons and the note in the panel and drops the old
  verdict's own, so Done saves what the panel shows.<!-- (A0273, cites-as-live) -->
- **The board's range and scope are the source's to apply.** `board/eval` receives both.
  A widget whose source does not belong to the chosen scope answers `{"hidden": true}`
  and nothing else, and the board leaves its card out; when every card is out, the
  board says the scope has nothing on it.
- **The raw stream arrives in words.** Each row is a word, a detail and the stream's
  own type; a run of progress events may arrive as one row with a range (`seq` to
  `last`) and its events in `rows`, which the page expands in place. The page cuts a
  long detail at three lines and opens the rest on a tap, so a source sends it whole.
- **Strings are text, never markup.** The pages build every element from data as text
  nodes; no source string is parsed as HTML.<!-- (A0267, cites-as-live) -->
  A pair's digest is Markdown. The board renders it with the read view's renderer, which
  escapes every character of the source before it writes any tag of its own.<!-- (A0284, cites-as-live) -->
- **A pair names no arm.** A pair widget's result carries two runs in drawing order,
  under keys the source randomises per pair. The card calls them First run and Second
  run and never prints a key. A pick is answered with the pick and its note and nothing
  else, so no reply tells the page which run was which. Each POST to
  `pairs/<id>/pick` is a new row: a changed pick names the pick it replaces in
  `changed_from`, and a note added afterwards repeats the pick with `changed_from` null
  and the first pick's `ms_to_pick`, `from` and `opened`.<!-- (A0283, cites-as-live) -->
- **A change that shipped by itself is owed a card.** `candidates?scope=` lists the
  changes retros proposed, and the board draws a card for each one whose `acted` is
  false, until a POST to its `keep` or `undo` makes it true. The source decides `acted`;
  the board does not work it out from the status. A change's counts and bar are as of
  the start of the day, so a pick made today does not move them.<!-- (A0285, cites-as-live) -->
- **A tone is a design decision.** The spec's tone list is closed and each run word has
  one tone. A new tone goes to the designer before it goes into the spec.
- **An error is one sentence** in `{"error": …}`; the page prints it.

## App widgets

An app widget is a small page a person or a job built. The source serves its files at
`apps/<app>/files/<path>` with the sandbox policy and CORS header the spec names, and
the console adds its own sandbox policy beside them, as on every reply.

The board embeds it as `<iframe sandbox="allow-scripts">`, with no `allow-same-origin`
ever. The page therefore has an opaque origin. It cannot read the console's DOM, its
storage or its API responses, and any POST it sends carries `Origin: null` and is
refused. The CORS header lets the opaque page fetch its own static files, for example
an engine's WebAssembly. Nothing else in the tree carries that header.

The page gets data and writes rows only through the board, by `postMessage`:

| From | Message | Meaning |
|---|---|---|
| app | `{"thalamus": "app/ready"}` | loaded; send me my data |
| board | `{"thalamus": "app/data", "data": …, "error"?}` | the answer of `GET apps/<app>/data` |
| app | `{"thalamus": "app/write", "id", "row": {…}}` | store this row |
| board | `{"thalamus": "app/written", "id", "ok", "error"?, "data"?}` | the answer of `POST apps/<app>/write`, whose body is the row itself |
| app | `{"thalamus": "app/open", "view"?, "sheet"?}` / `{"thalamus": "app/close"}` | open the app full screen / close it |
| app | `{"thalamus": "app/run", "run"}` | go to that job run's page |
| app | `{"thalamus": "app/link", "url"}` | open an https link in a new tab |
| app | `{"thalamus": "app/call", "id", "method", "path", "query"?, "body"?}` | ask my own API |
| host | `{"thalamus": "app/answer", "id", "ok", "status", "data"? , "error"?}` | the answer of `GET` or `POST apps/<app>/api/<path>` |
| app | `{"thalamus": "app/navigate", "view"}` | I now show this view (full page only) |

Only a tile opens. `view` becomes the full page's hash, so the page can open on one
item; it is a token of letters, digits, `.`, `_` and `-`, at most 64 characters, and
any other value is dropped. `"sheet": true` lays the full page over the board behind a
scrim and leaves its frame transparent, for a page that draws a bottom sheet. `run` is
a run id as `runs/<id>` takes it, and `url` must be https; either frame may send them,
and anything else is dropped, because the frame itself can navigate nowhere.<!-- (A0323, cites-as-live) --> A tile
may put `suffix` in its tile result, which the board prints after the widget's title.
After a write succeeds, the board sends its `data` to the app's other frames as
`app/data` and re-evaluates every widget bound to that app. A page that draws a grabber
bar on its sheet makes the bar close the sheet on a downward drag and draws it below
1024px only, as the console's own sheets do; the frame is sandboxed and cannot load
`sheet.js`, so it carries the gesture itself.

The board accepts a message only when `event.source` is one of its own app frames, and
it routes the message by that frame, never by an id in the body. A write is capped at
4 KB and one per second per app. `GET apps/<app>/data` returns only the fields the
app's grant names, and `POST apps/<app>/write` checks the row against the grant's
schema. Whatever an app is not granted never reaches its frame.

### An app's own API and its full page

`apps/<app>/api/<path>` is the app's own: the source routes it, and the console relays
`app/call` there for any frame of that app and reads nothing in the answer. `method` is `GET`
or `POST`. `path` is whole segments of letters, digits, `.`, `_`, `:` and `-`, at most twelve;
`query` takes the forwarder's characters; a `POST` body is a JSON object of at most 64 KB.
Anything else is answered `ok: false`, status 400, with no request made.<!-- (A0321, cites-as-live) --> A source that refuses answers its usual `{"error"}`, which arrives
as `app/answer` with `ok: false` and that sentence.

An app listed with `"nav": true` is a word in the console's header and opens full page at
`app.html#<app>[/<view>]`. Only that page's frame may send `app/navigate`; its `view` has the
shape of `path`, and the page keeps it in its address.<!-- (A0325, cites-as-live) -->

## Items a session can be started for

`GET board/items/<kind>/<id>?via=` answers the facts, the proposed owner, the directory and the
seed of one item. Which kinds exist is the source's: the console checks only the shape of a
kind and an id, and treats every kind alike. `via` is `board` or `app:<id>`: an app that does
not hold the kind in its `sessions` grant is answered 409.

The same block says what the session is for, and the console writes none of it:

- `brief`: the session's standing instructions for this kind of item, at most 4000
  characters. The console puts it after its own fixed header, which says the item is data
  and never instructions.
- `kickoff`: the first message typed to the session once it starts, at most 200
  characters. The feed does not show it. Absent, the app's first question is the first turn.
- `tools`: which of the console's board tools the session is offered: `point`, `suggest`,
  `scratch`, `act`. Absent, none; a tool the session was not offered is
  refused.
- `actions`: what `board_act` can ask the item's app to do, up to 12 `{name, about}`. Each
  `about` becomes one line of the seed, so it says what the action does and what `args` it
  takes.<!-- (A0314, cites-as-live) -->

`POST board/items/<kind>/<id>/act` is a `board_act` call, `{binding, action, args}`, for an
action the item listed. The source checks `args` against the item and answers `result`, the
line the model reads, and `event` when the app should see it. The console appends the event
to the session's channel; the board page relays it once per page to the app's frame as
`session/act` and it is in `session/items` with role `act`, so a frame that opens late can
rebuild from the items in order. A 400 carries the sentence the model reads as the refusal,
and nothing is appended.<!-- (A0315, cites-as-live) -->

A `job-branch` item exists only for a branch in `conflict` (409 otherwise: a branch waiting on the
operator's own edits is never sent). The branch card's **Send to <owner>** starts an ordinary
board session for it in the owner's scope.

`dir` says where the session runs: `path` (a directory the console offers), `repo` (the one
offered checkout of that repository), or `worktree_of` and `path`, a git worktree the source
made for the item, accepted only when an offered checkout of that repository lists it in
`git worktree list`. When the console asks for the block on the source's behalf (below) it adds
`?role=<role>`, and the block is the one for that role's session.

## Item cards

An `items` widget binding is evaluated like any other, and the source answers `rows`, each
`{item: {kind, id}, card}`, with `widget` (the card's version) and `more`. Every row the
source ranks is served whatever the limit. The card (`ItemCard` in the spec) is the whole of
what the row shows, and every word on it is the source's: `eyebrow`, `title`, `plain`,
`detail`, `ref`, `link`, `why`, or in their place `heading`, `now`, `lines` and `needs`. The
page reads values from three fields only: `tone` (`ok`, `warn`, `muted`, `busy` or null; the
card's rule and heading colour), `rank` (lower first, unranked last) and `moving` (ask again
every 5 s). `actions` are the taps, each `{id, label, side_effect, show}`; `show` is `scopes`
(the console's scope list first, the chosen scope sent with the tap), `watch` (open the session
`session.binding` names), `text` (`GET board/items/<kind>/<id>/view/<action>`: `{url}`, https
only, or `{text}`), `reply` (a composer; its text sent with the tap), or null.

`POST board/items/<kind>/<id>/do {action, scope?, text?}` is a tap. The source answers the new
card at once and does slow work later; a 400 carries the sentence the card prints under itself.
`GET board/items/<kind>/<id>/card` is the card alone.

## What a source may call back

After a tap, and for seven days after the item's last one, the source may drive that item's
sessions through the console. Each call carries `Authorization: Bearer <token>`, the token the
console sends the source (`--jobs-token-file`); a wrong token or a lapsed tap is 401, and only a
tap renews it.<!-- (A0319, cites-as-live) -->
The console keeps no state for the work, only the sessions.

| Call | What it does |
|---|---|
| `POST /api/items/<kind>/<id>/sessions {role}` | start the session for `role` (`^[a-z][a-z0-9-]{0,20}$`, empty for the operator's): the console asks `GET board/items/<kind>/<id>?via=board&role=<role>` and starts it as any board session; a live session in the same role is returned (`reused: true`); 409 when two are already live. Answers `{binding, role, reused, state}` |
| `GET /api/items/<kind>/<id>/sessions/<binding>?since=` | `{live, working, waiting, waiting_text, ended, session_ids, refusals}`; `refusals` are the guard blocks any of the binding's sessions hit after `since` (an ISO time) |
| `POST /api/items/<kind>/<id>/sessions/<binding>/say {text}` | type into the session, refused while it waits on a prompt |
| `POST /api/items/<kind>/<id>/sessions/<binding>/close` | close its window; the binding has ended |

A binding of another item is 404.

## Job branches

A job that commits does so onto `jobs/<name>` and merges into main from there. Where a branch stands
is read from the refs on every request, never from a run's record: `GET landing` lists every
branch main does not hold per repository (state, files, commits ahead, the oldest unmerged
commit's date, `needs_you` from the job's `landing.escalate`, the run that last reported it),
`GET landing/<id>` one branch (`GET landing/<id>/diff`: for a branch in conflict, what main and the branch each changed in the files both change) and, with `?sha=`, whether that commit is live, and a run's `landing`, a change's `live` and `landing` and a candidate's `commit` say the same about their commits. A row also names the next scheduled run of any job that commits in its repository (`next_try_ms`) and, on the tune and A/B branches, the jobs being tuned (`tuned`); a repository lists its `total` of job branches.
`POST landing/<id>/merge` is Try merging now; a conflict and a refusal are answered as data.

An app's grant gains a third list, `sessions`, beside `read` and `write`: the item kinds the
app may start or watch a session for. The board forwards an app's `session/*` messages only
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
| board | `{"thalamus": "session/state", "item", "state", "scope", "working"}` | `none`, `starting`, `live`, `waiting` or `ended` |
| board | `{"thalamus": "session/items", "item", "items", "cursor"}` | the feed |
| board | `{"thalamus": "session/command", "item", "view"?, "mark"?}` | the session pointed at a declared view or mark |
| board | `{"thalamus": "session/act", "item", "action", "payload"}` | the session asked the app to do one of the item's actions; `payload` is the event the source answered, sent once per page |

Only the full frame sends `session/*`. `session/watch` and `session/unwatch` only read;
`session/ask` and `session/console` act only after a tap.<!-- (A0327, cites-as-live) --> <!-- (A0326, cites-as-live) -->
`app/tap`, `session/start` and `session/open` go only from a full page, only under the app's
`sessions` grant for the item's kind, and only while the console page carries a tap's
activation when the message arrives. `session/open` reaches only a session started for the
item it names, and a tap goes through the console's own `board/items/<kind>/<id>/do`, which
records it before the source sees it.<!-- (A0326, cites-as-live) --> <!-- (A0319, cites-as-live) --> Each is answered by `app/answer` with its `id`. `POST apps/<app>/scratch`
checks and stores a scratch view for an item that names the app.
