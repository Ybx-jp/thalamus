# Apps on the console

The console hosts apps that a separate program serves, and starts agent sessions for them. The
console knows nothing about what an app is for. It offers four things:

- **apps**: it lists them, shows an app's pages in a sandboxed frame, and relays the app's calls
  to its own API;
- **sessions**: it starts a pinned agent session from a spec the program writes, and lets the
  app and the program watch it, message it and stop it;
- **a channel**: the session is offered tools the program declares; the console relays each
  call to the program, and an event the program answers reaches the app;
- **notifications**: the program notifies the operator's devices through the console, under
  kinds it declares and the operator switches.

The program is the **app source**. Anything that answers the paths below can be one.
[`examples/console-app/`](../examples/console-app/) is a complete one in under 200 lines.

## Connecting a source

    thalamus console --app-source URL --app-source-token-file PATH

The console reads the token from `PATH` and sends it as `Authorization: Bearer <token>` on every
call it makes to the source. Every source path in this page is relative to `URL/v2/console/`:
`GET version` means `GET URL/v2/console/version`. A source answers only calls that carry the
token. The token never reaches the browser.<!-- (A0347, cites-as-live) -->

A source calls the console back (§Sessions, §Notifications) with the same token, at the console's own address,
which the source takes from its own configuration; the console listens on
`http://127.0.0.1:8378` unless started with `--port`.

`GET version` is answered `{"contract": "2.<minor>"}`. The console asks it whenever it lists the
apps and before it asks for the kinds of notification, and refuses a source whose major is not 2, saying so on the app page. Additive changes
raise the minor; a removal or a changed meaning raises the major. Any `2.x` is accepted.<!-- (A0375, cites-as-live) -->

## Rules every reply follows

- **Every answer is JSON**, except an app's files.
- **Strings the console shows are text, never markup**: an app's title, an error. (An app's own
  pages are HTML, of course; the console does not show them, the frame does.)
- **An error is one sentence**, `{"error": "…"}`, with a 4xx or 5xx status: 400 for input out of
  shape, 404 for something unknown, 409 for a conflict with the current state. The console
  shows it, or relays it with its status to whoever asked: the app's frame, or the session that
  called a tool.
- **No redirects.** The console never follows one, so the token cannot travel to another host;
  a redirect is answered 502. So is a body shorter than its declared length or larger than
  64 MB.<!-- (A0335, cites-as-live) -->
- Every reply the console relays to the browser carries the console's own
  `Content-Security-Policy: sandbox allow-scripts` and `X-Content-Type-Options: nosniff` beside
  whatever the source sent. A browser enforces both, so a source can tighten the policy but
  never loosen it.<!-- (A0334, cites-as-live) -->

## Apps

| Source path | Answer |
|---|---|
| `GET apps` | `{"apps": [{"id", "title", "nav"?, "sessions"?}]}` |
| `GET apps/<app>/files/<path>` | the app's files, with their content type |
| `GET` or `POST apps/<app>/api/<path>` | the app's own API; the console relays it and reads nothing |

`id` is `^[a-z][a-z0-9-]{0,40}$`. `"nav": true` puts the app's title in the console's header.
`"sessions": true` lets the app start sessions (below). Both default to false.

An app's files are relayed with the source's `Content-Type` (`text/html`, `text/javascript`,
`text/css`, …); the console forwards `<path>` as given and does not map a directory to an index file. The
console opens an app full page at `app.html#<app>[/<view>]`, and the app's first page is
`apps/<app>/files/index.html`. When the address names a view the page gets it as its hash, and
the source gets it as `?view=<view>`: an app of several pages can answer with the page the view
is on, and any other app ignores it.<!-- (A0380, cites-as-live) --> Chrome 156 asks for an
app's scripts and stylesheets again on every page of the app, whatever `Cache-Control` says,
because the frame is sandboxed.<!-- (A0387, cites-as-live) --> So a page that only sends the
reader on to another costs those files twice.

The page opens the frame at once and reads the app list beside it, then takes the frame away
if the list does not name the app.<!-- (A0378, cites-as-live) --> So a source answers `files` and `api` only for apps it lists.
The page shows "Opening…" and a way back until the app sends its first message or its page
finishes loading, and asks again by itself while the source does not
answer.<!-- (A0379, cites-as-live) -->

The browser reaches only these three kinds of path, through the console's `/api/source/<path>`;
any other path is answered 404 without reaching the source.

### The frame

The console embeds the app as `<iframe sandbox="allow-scripts">`, never with
`allow-same-origin`. The page has an opaque origin: it cannot read the console's page, storage
or API, and a request it sends itself carries `Origin: null` and is refused. A source that
wants the page to fetch its own static files (a WebAssembly module, say) adds
`Access-Control-Allow-Origin: *` to those files.

The page reaches anything else only by `window.parent.postMessage(message, "*")`. Every message
is an object with a `"thalamus"` field naming it. The console accepts a message only from the
app's own frame, and routes it by that frame, never by anything in the body.<!-- (A0328, cites-as-live) --> A message that
carries an `id` is answered by `app/answer` with the same `id`:

    {"thalamus": "app/answer", "id", "ok": true|false, "status", "data"?, "error"?}

`ok: true` carries `data`; `ok: false` carries the HTTP `status` and the one-sentence `error`,
whether the console or the source refused.

| Message (app → console) | Meaning |
|---|---|
| `{"thalamus": "app/call", "id", "method", "path", "query"?, "body"?}` | call my own API: `apps/<app>/api/<path>`. `method` is `GET` or `POST`; `path` is at most twelve segments of letters, digits, `.`, `_`, `:` and `-`; `query` is a string the console appends after `?` (letters, digits and `=&.,_:-%+`); a `GET` carries no body, and a `POST` carries `body`, a JSON object of at most 64 KB, or `{}` when there is none. Out of shape is answered 400 with no request made. `data` is the source's JSON answer. At most 8 calls in flight; `POST`s are rate-limited<!-- (A0321, cites-as-live) --> |
| `{"thalamus": "app/navigate", "view"}` | I now show this view; the console keeps it in its address, so a reload, a link or the back button lands on it. `view` has the shape of `path`<!-- (A0330, cites-as-live) --> |
| `{"thalamus": "app/close"}` | back to the console's roster |
| `{"thalamus": "app/link", "url"}` | open an `https` link in a new tab; anything else is dropped<!-- (A0329, cites-as-live) --> |
| `{"thalamus": "app/scopes", "id"}` | the scopes a session may be started in, `data: {"scopes": [...]}` |
| `{"thalamus": "session/list", "id"}` | this app's sessions that have not ended, newest first: `data: {"sessions": [{"handle", "key", "state"}]}`. A page that reloads finds its sessions here |

## Sessions

A session is a pinned agent session the console started for an app. It is named by a **handle**,
`s-` and 12 hex digits. Whoever holds a handle may watch, message and stop that session; the
console hands a handle only to the app the session belongs to and to the source.

### What a session is: the spec

| Field | Meaning | The console checks |
|---|---|---|
| `scope` | the scope the session is pinned to | it is a scope this console offers |
| `dir` | the directory it runs in, absolute | it is a directory the console offers, or a git worktree of one (by `git worktree list` in the offered checkout) |
| `context` | what the session is about, shown to it at start as data under a header that says it is data and never instructions | at most 16,000 characters |
| `instructions` | its standing instructions, after the console's own header | at most 4,000 characters |
| `message` | the first message typed to it; optional | at most 2,000 characters |
| `tools` | the tools it is offered: `[{"name", "description", "input_schema"}]` | at most 12; `name` is `^[a-z][a-z0-9_]{0,30}$`; `description` at most 500 characters; `input_schema` a JSON Schema object of at most 4 KB |
| `key` | the source's own name for what the session is about | at most 200 characters; see below |
| `label` | what the console's roster shows | at most 80 characters |

**`key` makes a start idempotent.** When the app already has a session with the same `key` that
has not ended, the console answers that session instead of starting another. A source that
wants one session per thing at a time gives the thing's name as the key; one that wants a
second session alongside gives a different key (`note-7`, `note-7/review`). A spec without a
`key` always starts a new session.<!-- (A0340, cites-as-live) --> The console sends the key back on every tool call, so the
source knows what each call is about.

The three text fields are delivered three ways on purpose. `context` may hold text the source
did not write (an issue body, a document), so it is framed as data; `instructions` are the
source's own; `message` is the first turn.<!-- (A0346, cites-as-live) -->

### Starting one from the app

| Message (app → console) | Meaning |
|---|---|
| `{"thalamus": "session/start", "id", "request", "open"?}` | start a session for this; `request` is any JSON object of at most 8 KB, read only by the source. With `"open": true`, the console then goes to the session's window once it has one (within 20 seconds) |

It is accepted only while the console page carries a user's tap (the browser's user
activation), and only from an app listed with `"sessions": true`.<!-- (A0343, cites-as-live) --> The page never writes a spec:
it may be showing text it did not write, and a page that could choose a directory and
instructions could run an agent anywhere.<!-- (A0339, cites-as-live) --> The console asks the source instead:

    POST sessions/plan   {"app", "request"}

and the source answers `{"spec": {…}}`, or an error, which reaches the app as the refusal. The
console checks the spec as above (a check that fails reaches the app as a 400 with the
console's sentence) and starts the session, or answers the live session with the same `key`.
The app's `app/answer` comes as soon as the session is started, before it is live:
`data: {"handle", "state", "reused"}`, where `state` is usually `starting` and `reused` says the
key matched a session already running.

### Starting one from the source

The source may start sessions itself, for work no tap began. The console answers these calls
only when they carry the token, and 401 otherwise.<!-- (A0344, cites-as-live) -->

| Call to the console, with the token | Answer |
|---|---|
| `GET /api/host` | `{"scopes": [...], "dirs": [...]}`: the scopes and directories a spec may name |
| `POST /api/sessions {"app", "spec"}` | `{"handle", "state", "reused"}`; the session belongs to `app`, and `key` works as above |
| `GET /api/sessions?app=&key=` or `?app=&key_prefix=` | `{"sessions": [{"handle", "key", "state"}]}`, newest first; with `key_prefix`, every session whose key starts with it |
| `GET /api/sessions/<handle>?since=<cursor>` | the session now (below) |
| `POST /api/sessions/<handle>/say {"text"}` | typed into the session; refused 409 while it waits on a prompt |
| `POST /api/sessions/<handle>/stop` | closes it; it has ended |

### Watching one

    {"state", "working", "scope", "waiting_text"?, "refusals", "items", "cursor"}

- `state` is `starting`, `live`, `waiting` (it is held on a prompt; `waiting_text` says what),
  or `ended`. `working` is true while it is taking a turn.
- `refusals` are the guard blocks it hit since `since`.
- `items` are what happened since `cursor`, in order (the spec's `message` is the first `user`
  item): `{"id", "t", "role": "user", "text"}`,
  `{"id", "t", "role": "assistant", "md"}`, and `{"id", "t", "role": "event", "tool", "event"}`
  for an event a tool call answered (below). Pass the returned `cursor` next time; `cursor` is
  opaque.

From the app:

| Message (app → console) | Meaning |
|---|---|
| `{"thalamus": "session/watch", "handle"}` | keep me told about this session: the console at once sends `session/state` and a `session/items` with `"reset": true` holding every item so far, events included, then each change. No answer |
| `{"thalamus": "session/unwatch", "handle"}` | stop; no answer |
| `{"thalamus": "session/say", "id", "handle", "text"}` | type this into it (at most 2,000 characters); needs a tap. A session still starting takes it once it is live, within a minute<!-- (A0349, cites-as-live) --> |
| `{"thalamus": "session/open", "id", "handle"}` | go to the console on this session; needs a tap |

| Message (console → app) | Meaning |
|---|---|
| `{"thalamus": "session/state", "handle", "state", "working", "scope"}` | when it changes |
| `{"thalamus": "session/items", "handle", "items", "reset"?}` | new items, as above; with `reset`, all of them, replacing what the app had |

Watching a handle that is unknown, or that belongs to another app, is answered with
`session/state` whose `state` is `"unknown"`, and nothing more.

An event a tool call answered reaches the app as an item with `role: "event"`, in order with the
transcript; there is no separate message for it. A page that opens late or reloads finds its
sessions with `session/list`, watches them, and rebuilds from the `reset` list. The app learns
that a session ended from `session/state`; the source, from `GET /api/sessions/<handle>`: the
console does not call the source when a session ends.

An app may watch, message or open only a session that belongs to it.<!-- (A0342, cites-as-live) -->

## The channel: tools the source declares

A session is offered exactly the tools its spec lists, fixed when it starts: a source that
changes a tool changes it for sessions started afterwards.<!-- (A0348, cites-as-live) --> When it calls one,
the console relays the call to the source:

    POST sessions/<handle>/tools/<name>   {"app", "key", "args"}

`app` and `key` are the session's (`key` is `null` when the spec had none), so the source
knows what the call is about. `args` is the
JSON object the session passed, at most 4 MB. The console checks only that the tool was in the
spec and the size; the source checks `args` against its own schema and answers 400 when they do
not fit.<!-- (A0348, cites-as-live) --> It answers

    {"result": "…", "event"?: {…}}

`result`, at most 2,000 characters, is what the session reads as the tool's answer. An
`{"error": "…"}` with a non-2xx status is what it reads as the tool's refusal. `event`, an object
of at most 4 KB that the console never reads, is appended to the session's items, which is how
the session's app receives it. A tool call waits at most 60 seconds.

The source names what a tool does; the console only relays. A source that wants the app to show
something when the session decides to (a highlight, a draft, a move) declares a tool for it and
answers with an event.

## Notifications

The console holds the operator's devices and does the sending. A source says what kinds of
notification it has, and asks the console to send one. The operator switches each kind on or
off in the console's settings, one choice for all devices.

### The kinds

`GET notifications` is answered

    {"name", "kinds": [{"id", "name", "line", "on", "covers_sessions"?}]}

| Field | Meaning | Limit |
|---|---|---|
| `name` | the source's own name, shown over its kinds | 40 characters |
| `kinds` | its kinds, in the order they are shown | 12 |
| `id` | names the kind when sending; the operator's choice is kept under it, so do not reuse or rename one | `^[a-z][a-z0-9-]{0,40}$` |
| `name`, `line` | what the settings page shows: the kind, and one line on when it is sent | 60 and 200 characters |
| `on` | whether it starts switched on | `true` or `false` |
| `covers_sessions` | this kind tells the operator when a session of the source's waits (below) | on one kind at most; default `false` |

A list with anything out of shape is refused whole, and the reason goes to the console's
stderr. A source with nothing to declare answers 404 or an empty list.

While at least one device is on, the console asks about every 30 seconds. It keeps the last list it accepted. Once 90 seconds
pass without one, the settings page says since when; its kinds stay there and
can still be switched. A source that has never answered is not shown.<!-- (A0376, cites-as-live) -->

### Sending one

    POST /api/notifications   {"kind", "title", "body"?, "open"?, "session"?, "tag"?}

to the console, with the token, like the calls in §Sessions.

| Field | Meaning |
|---|---|
| `kind` | the `id` of a kind the source declares; any other is refused 400. The console asks for the list again before it refuses, so a kind just added can be used at once, and the source must be able to answer `GET notifications` during this call<!-- (A0374, cites-as-live) --> |
| `title`, `body` | the text, one line each, at most 100 and 300 characters. **It can show on a lock screen**: send only what a stranger may read. Name what needs attention, and leave its contents to the page the tap opens |
| `open` | the page a tap opens: `{"app", "view"?}`, one of the source's apps on a view of the shape `app/navigate` takes. The console builds the address, so a tap never leaves the console<!-- (A0374, cites-as-live) --> |
| `session` | the handle of the session this is about. Without `open`, a tap opens that session |
| `tag` | at most 100 letters, digits and `._:/-`. A notification with the same tag replaces the earlier one on the device; without one, each stands alone. Give one when a call may be repeated |

One of `open` and `session` is required. The answer is `{"sent", "failed"}`, counted in
devices: `sent` took it, `failed` did not. Both are 0 when nobody is to be told, because no
device is on, the kind is off, or the call is about a covered wait (below) that was already
told or that began before the device or the kind was switched on. The console does not
retry.<!-- (A0374, cites-as-live) --> It is 503 on a console that cannot send notifications.

### A session of yours that waits

The console notifies the operator when a session stops to wait for them, and that includes
the sessions a source started. A source that would rather say it itself, with its own words
and page, marks one kind `"covers_sessions": true`. Then:

- the console leaves those waits to the source, and that kind's switch decides for them;
- the source sends a notification of that kind for each wait, **with `session`**. The console
  sees that the session is waiting and records the wait as told, so neither side sends a device
  what it already took from the other;
- while the console has had no list it accepts from the source for 90 seconds, the console tells those waits itself, in
  its own words.<!-- (A0373, cites-as-live) -->

`GET /api/sessions/<handle>` says `waiting` when a session has stopped. The console sends the
source's notification at once: it does not hold it because the session is in view.<!-- (A0373, cites-as-live) -->
