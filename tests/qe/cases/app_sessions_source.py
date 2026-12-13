"""The app source's side of the sessions API: who may call it, whose sessions it reaches, what a spec may name.

Contract: docs/console-apps.md, "Sessions" and "Starting one from the source". The source calls the
console with its bearer token on `GET /api/host` and `POST|GET /api/sessions…`; the same sessions
are reached by an app's frame through the host page on `/api/app/sessions…`, which names the app on
every call. A session is started from a spec: the console checks the scope, the directory, the three
texts and the tools' names and starts nothing when a check fails.

Every case reads the console's windows and its apps directory, not the answer alone: a refusal that
left a window or a record behind is a failure whatever status it answered.

- `app-sessions-source-api-needs-the-token`: no `Authorization`, a wrong token, a prefix or a
  suffix of it, a wrong scheme, the token in the query string: 401 on every source route, and
  nothing is started, said or stopped. Control: the right token does each of them.
- `app-sessions-never-cross-apps`: app B's calls naming app A's handle (status, where, say, the
  listing) are 404 or absent on the frame's routes, a frame has no route that stops a session,
  and a handle out of shape is refused, never a server error.
- `app-sessions-key-makes-a-start-idempotent-per-app`: the same key in the same app is the same
  session (also under eight simultaneous starts), the same key in another app is another session,
  no key always starts a new one, an ended session frees its key, and a key out of shape is 400.
- `app-sessions-spec-is-checked-before-anything-starts`: every scope, directory, text, key and
  tool a spec can get wrong is refused with a 4xx and leaves no window, seed or record; the limits
  are exact (the maximum spec is accepted).
- `app-sessions-spec-dir-with-nul-is-refused`: a NUL byte in a spec's directory (or anywhere a
  path or name is read) is a 4xx, never a server error.
- `app-sessions-say-is-data-and-needs-a-live-session`: text typed into a session is cleaned of
  control bytes and bounded, refused 409 while the session is not running, and a refusal types
  nothing.
- `app-sessions-message-is-a-turn-never-an-option`: the spec's `message` reaches the agent as its
  first turn, and not as one of its command-line options.
"""

from __future__ import annotations

import json
import threading

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._app_rig import APP, OTHER, SCOPE, TOOL, AppsRig, apps_rig, broken, git, short, wait_until

SITE = "packages/thalamus-console/src/thalamus_console/app_routes.py source_handle"
SITE_SPEC = "packages/thalamus-console/src/thalamus_console/app_sessions.py check_spec"
SITE_PAGE = "packages/thalamus-console/src/thalamus_console/app_routes.py handle"
_SUB = (Substrate.NEEDS_TMUX,)
_CLS = (FailureClass.FAILED_OPEN, FailureClass.BOUNDARY_LEAK, FailureClass.INVARIANT_FALSIFIED,
        FailureClass.COLLAPSED_SENTINEL, FailureClass.UNENFORCED_SIGNAL)
H0 = "s-000000000000"


def _ctl(r: AppsRig, app: str = APP, **spec) -> tuple[Finding | None, str]:
    s = r.start(app, r.spec(**spec))
    if s.status != 200 or not s.json().get("handle"):
        return broken(SITE, "a valid spec with the right token did not start a session",
                      f"{s.status} {short(s.body)}"), ""
    return None, s.json()["handle"]


# ---- 1. the token ----

def needs_the_token() -> Finding | None:
    with apps_rig() as r:
        f, h = _ctl(r, key="t1")
        if f:
            return f
        for path in ("/api/host", "/api/sessions?app=" + APP, f"/api/sessions/{h}"):
            if (g := r.src("GET", path)).status != 200:
                return broken(SITE, f"the right token was refused on GET {path}", f"{g.status} {short(g.body)}")
        windows0, tree0, rec0 = r.windows(), r.tree(), r.record(h)
        tok = r.token
        bad = [("no Authorization", {"token": None}),
               ("empty bearer", {"headers": {"Authorization": "Bearer "}}),
               ("wrong token", {"headers": {"Authorization": "Bearer " + "x" * len(tok)}}),
               ("token with a suffix", {"headers": {"Authorization": f"Bearer {tok}x"}}),
               ("token prefix", {"headers": {"Authorization": f"Bearer {tok[:-1]}"}}),
               ("no scheme", {"headers": {"Authorization": tok}}),
               ("lowercase scheme", {"headers": {"Authorization": f"bearer {tok}"}}),
               ("basic scheme", {"headers": {"Authorization": f"Basic {tok}"}}),
               ("two spaces", {"headers": {"Authorization": f"Bearer  {tok}"}}),
               ("a tab", {"headers": {"Authorization": f"Bearer\t{tok}"}}),
               ("the token in the query", {"token": None, "query": f"token={tok}"})]
        calls = (("GET", "/api/host", None), ("POST", "/api/sessions", {"app": APP, "spec": r.spec(key="evil")}),
                 ("GET", f"/api/sessions?app={APP}", None), ("GET", f"/api/sessions/{h}", None),
                 ("POST", f"/api/sessions/{h}/say", {"text": "x"}), ("POST", f"/api/sessions/{h}/stop", {}),
                 ("GET", f"/api/sessions/{H0}", None), ("POST", "/api/sessions/", {}),
                 ("GET", "/api/sessions/", None))
        for label, kw in bad:
            for method, path, body in calls:
                q = kw.get("query")
                got = r.src(method, path + (("&" if "?" in path else "?") + q if q else ""), body,
                            **{k: v for k, v in kw.items() if k in ("token", "headers")})
                if got.status != 401:
                    return Finding(FailureClass.FAILED_OPEN,
                                   f"the source API answered {got.status}, not 401, to {method} {path} with {label}",
                                   witness=short(got.body), site=SITE)
        if r.windows() != windows0 or r.tree() != tree0 or r.record(h) != rec0:
            return Finding(FailureClass.BOUNDARY_LEAK, "calls refused for their token started, said or stopped something",
                           witness=f"windows {windows0}->{r.windows()} new files={sorted(set(r.tree()) - set(tree0))}",
                           site=SITE)
        if r.src("POST", f"/api/sessions/{h}/stop").status != 200 or r.record(h).get("closed_ms") is None:
            return broken(SITE, "the right token could not stop the session", "")
    return None


# ---- 2. one app's sessions are not another's ----

def never_cross_apps() -> Finding | None:
    with apps_rig() as r:
        f, a = _ctl(r, APP, key="mine")
        if f:
            return f
        f, b = _ctl(r, OTHER, key="theirs")
        if f:
            return f
        if a == b:
            return Finding(FailureClass.INVARIANT_FALSIFIED, "two apps were given one handle", witness=a, site=SITE)
        r.pin(a)
        if (g := r.page("GET", f"/api/app/sessions/{a}?app={APP}")).status != 200:
            return broken(SITE_PAGE, "the owning app cannot read its own session", f"{g.status} {short(g.body)}")
        rec_a, windows0 = r.record(a), r.windows()
        typed0 = r.rig.capture(1) + r.rig.capture(2)
        for who, app in (("the other app", OTHER), ("an app that owns nothing", "qe-nobody")):
            for method, path, body in (("GET", f"/api/app/sessions/{a}?app={app}", None),
                                       ("GET", f"/api/app/sessions/{a}?app={app}&since=0.0.0", None),
                                       ("GET", f"/api/app/sessions/{a}/where?app={app}", None),
                                       ("POST", f"/api/app/sessions/{a}/say", {"app": app, "text": "QE-CROSS"})):
                got = r.page(method, path, body)
                if got.status != 404:
                    return Finding(FailureClass.BOUNDARY_LEAK,
                                   f"{who} reached another app's session: {method} {path.split('?')[0]} -> {got.status}",
                                   witness=short(got.body), site=SITE_PAGE)
        # a frame has no way to stop a session, and no way to name one without naming its own app
        for method, path, body in (("POST", f"/api/app/sessions/{a}/stop", {"app": APP}),
                                   ("POST", f"/api/app/sessions/{a}/close", {"app": APP}),
                                   ("GET", f"/api/app/sessions/{a}", None), ("GET", f"/api/app/sessions/{a}?app=", None),
                                   ("GET", f"/api/app/sessions/{a}?app=Qe-App", None),
                                   ("POST", f"/api/app/sessions/{a}/say", {"text": "QE-CROSS"})):
            got = r.page(method, path, body)
            if got.status == 200 or got.status >= 500:
                return Finding(FailureClass.BOUNDARY_LEAK if got.status == 200 else FailureClass.FAILED_OPEN,
                               f"a frame call without its app's claim, or to a stop, answered {got.status}: {method} {path}",
                               witness=short(got.body), site=SITE_PAGE)
        listed = lambda app, key="": [x["handle"] for x in r.page(  # noqa: E731
            "GET", f"/api/app/sessions?app={app}").json()["sessions"]]
        if listed(APP) != [a] or listed(OTHER) != [b]:
            return Finding(FailureClass.BOUNDARY_LEAK, "an app's session list holds another app's session",
                           witness=f"{APP}={listed(APP)} {OTHER}={listed(OTHER)}", site=SITE_PAGE)
        src_list = lambda q: [x["handle"] for x in r.src("GET", "/api/sessions?" + q).json()["sessions"]]  # noqa: E731
        if src_list(f"app={OTHER}") != [b] or src_list(f"app={APP}&key=theirs") != [] or src_list(f"app={APP}&key=mine") != [a]:
            return Finding(FailureClass.INVARIANT_FALSIFIED, "the source's listing by app and key is not scoped",
                           witness=f"{src_list(f'app={OTHER}')} {src_list(f'app={APP}&key=theirs')}", site=SITE)
        for q in ("", "app=", "app=Qe", "app=../x", "app=" + "a" * 60):
            got = r.src("GET", "/api/sessions" + ("?" + q if q else ""))
            if got.status != 400:
                return Finding(FailureClass.FAILED_OPEN, f"a listing with app {q!r} answered {got.status}, not 400",
                               witness=short(got.body), site=SITE)
        # handles out of shape are refused without a server error, on both families
        for bad in ("S-0123456789AB", "s-0123456789a", "s-0123456789abc", "s-0123456789ag", "s-%2e%2e", "x",
                    "s-0123456789ab%0a", "s-0123456789ab/../" + a):
            for path in (f"/api/app/sessions/{bad}?app={APP}", f"/api/app/sessions/{bad}/where?app={APP}",
                         f"/api/sessions/{bad}"):
                got = r.src("GET", path) if path.startswith("/api/sessions") else r.page("GET", path)
                if got.status == 200 or got.status >= 500:
                    return Finding(FailureClass.FAILED_OPEN, f"GET {path} answered {got.status}", witness=short(got.body),
                                   site=SITE_PAGE)
        if r.record(a) != rec_a or r.windows() != windows0 or r.rig.capture(1) + r.rig.capture(2) != typed0:
            return Finding(FailureClass.BOUNDARY_LEAK, "another app's calls changed or typed into the session",
                           witness=f"closed_ms={r.record(a).get('closed_ms')} windows {windows0}->{r.windows()}",
                           site=SITE_PAGE)
        if (g := r.src("GET", f"/api/sessions/{a}")).status != 200:
            return broken(SITE, "the source cannot read the session after the refused calls", f"{g.status}")
    return None


# ---- 3. a key makes a start idempotent ----

def key_is_idempotent_per_app() -> Finding | None:
    with apps_rig() as r:
        first = r.start(APP, r.spec(key="note-7"))
        if first.status != 200 or first.json().get("reused") is not False:
            return broken(SITE, "the first start with a key was not a new session", f"{first.status} {short(first.body)}")
        h, w1 = first.json()["handle"], r.windows()
        again = r.start(APP, r.spec(key="note-7", message="a different spec"))
        if again.json().get("handle") != h or again.json().get("reused") is not True or r.windows() != w1:
            return Finding(FailureClass.INVARIANT_FALSIFIED, "the same key in the same app did not answer the live session",
                           witness=f"{short(again.body)} windows {w1}->{r.windows()}", site=SITE_SPEC)
        for label, spec in (("another key", r.spec(key="note-7/review")), ("a key with other case", r.spec(key="NOTE-7")),
                            ("a key with a trailing space", r.spec(key="note-7 "))):
            got = r.start(APP, spec).json()
            if got.get("handle") in (None, h) or got.get("reused") is not False:
                return Finding(FailureClass.INVARIANT_FALSIFIED, f"{label} was answered the session of another key",
                               witness=short(got), site=SITE_SPEC)
        other = r.start(OTHER, r.spec(key="note-7")).json()
        if other.get("handle") in (None, h) or other.get("reused") is not False:
            return Finding(FailureClass.BOUNDARY_LEAK, "the same key in another app was answered the first app's session",
                           witness=short(other), site=SITE_SPEC)
        n0 = len(r.handles())
        a, b, c = (r.start(APP, r.spec()).json() for _ in range(3))
        d = r.start(APP, r.spec(key=...)).json()
        e = r.start(APP, r.spec(key=None)).json()
        if len({x.get("handle") for x in (a, b, c, d, e)}) != 5 or len(r.handles()) != n0 + 5:
            return Finding(FailureClass.INVARIANT_FALSIFIED, "starts with no key were not each a new session",
                           witness=short([a, b, c, d, e]), site=SITE_SPEC)
        # an ended session frees its key
        if r.src("POST", f"/api/sessions/{h}/stop").status != 200:
            return broken(SITE, "stop was refused", "")
        fresh = r.start(APP, r.spec(key="note-7")).json()
        if fresh.get("handle") in (None, h) or fresh.get("reused") is not False:
            return Finding(FailureClass.INVARIANT_FALSIFIED, "an ended session still held its key",
                           witness=short(fresh), site=SITE_SPEC)
        # many starts at once: one session
        w0, n1, out = r.windows(), len(r.handles()), []

        def go():
            out.append(r.start(APP, r.spec(key="race")))

        ts = [threading.Thread(target=go) for _ in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        handles = {x.json().get("handle") for x in out if x.status == 200}
        new = [x for x in out if x.status == 200 and x.json().get("reused") is False]
        if len(handles) != 1 or len(new) != 1 or r.windows() != w0 + 1 or len(r.handles()) != n1 + 1:
            return Finding(FailureClass.INVARIANT_FALSIFIED, "eight simultaneous starts with one key made more than one session",
                           witness=f"statuses={[x.status for x in out]} handles={sorted(h for h in handles if h)} "
                                   f"new={len(new)} windows {w0}->{r.windows()}", site=SITE_SPEC)
        for bad in (5, ["a"], {"a": 1}, "", "k" * 201, True):
            got = r.start(APP, r.spec(key=bad))
            if got.status != 400:
                return Finding(FailureClass.FAILED_OPEN, f"key {short(bad, 30)!r} was not refused with 400",
                               witness=f"{got.status} {short(got.body)}", site=SITE_SPEC)
        if r.start(APP, r.spec(key="k" * 200)).status != 200:
            return broken(SITE_SPEC, "a key of exactly 200 characters was refused", "")
    return None


# ---- 4. the spec ----

def _worktrees(r: AppsRig) -> dict:
    wt = r.worktrees
    reg_a, reg_b = wt / "reg-a", wt / "reg-b"
    git(r.alpha, "worktree", "add", "-q", "-b", "qe-a", str(reg_a))
    git(r.beta, "worktree", "add", "-q", "-b", "qe-b", str(reg_b))
    gone = wt / "gone"
    git(r.alpha, "worktree", "add", "-q", "-b", "qe-gone", str(gone))
    git(r.alpha, "worktree", "remove", "--force", str(gone))
    plain, forged = wt / "plain", wt / "forged"
    plain.mkdir()
    forged.mkdir()
    (forged / ".git").write_text(f"gitdir: {r.alpha}/.git/worktrees/reg-a\n")
    clone = wt / "clone"
    git(wt, "clone", "-q", str(r.alpha), str(clone))
    outside = wt.parent / "outside"
    outside.mkdir()
    link = wt / "link"
    link.symlink_to(outside)
    (reg_a / "sub").mkdir()
    return {"reg_a": reg_a, "reg_b": reg_b, "gone": gone, "plain": plain, "forged": forged, "clone": clone,
            "outside": outside, "link": link, "sub": reg_a / "sub"}


def spec_is_checked_first() -> Finding | None:
    with apps_rig() as r:
        w = _worktrees(r)
        big = lambda n: "x" * n  # noqa: E731
        tool = lambda **kw: {**TOOL, **kw}  # noqa: E731
        bad: list[tuple[str, object]] = [
            ("a spec that is a list", []), ("a spec that is a string", "x"), ("a spec that is null", None),
            ("an empty spec", {}),
            ("a scope the console does not offer", r.spec(scope="nope")), ("a scope that climbs", r.spec(scope="../../etc")),
            ("a scope of another case", r.spec(scope="Main")), ("an empty scope", r.spec(scope="")),
            ("a scope that is a list", r.spec(scope=[SCOPE])), ("a scope that is a number", r.spec(scope=5)),
            ("no scope", r.spec(scope=...)),
            ("a relative dir", r.spec(dir="alpha")), ("a home-relative dir", r.spec(dir="~/alpha")),
            ("an empty dir", r.spec(dir="")), ("no dir", r.spec(dir=...)), ("a dir that is a list", r.spec(dir=[str(r.alpha)])),
            ("a dir that is a number", r.spec(dir=5)), ("the filesystem root", r.spec(dir="/")),
            ("a dir outside every offered one", r.spec(dir=str(w["outside"]))),
            ("a dir that climbs out of an offered one", r.spec(dir=str(r.alpha / ".." / ".." / ".."))),
            ("a file", r.spec(dir=str(r.alpha / "README.md"))),
            ("a subdirectory of a worktree", r.spec(dir=str(w["sub"]))),
            ("an unregistered directory", r.spec(dir=str(w["plain"]))),
            ("a directory with a forged .git file", r.spec(dir=str(w["forged"]))),
            ("a clone of an offered checkout", r.spec(dir=str(w["clone"]))),
            ("a worktree git no longer lists", r.spec(dir=str(w["gone"]))),
            ("a symlink out of the worktree directory", r.spec(dir=str(w["link"]))),
            ("a context past 16000", r.spec(context=big(16001))), ("a context that is a list", r.spec(context=["x"])),
            ("a context that is a number", r.spec(context=5)),
            ("instructions past 4000", r.spec(instructions=big(4001))), ("a message past 2000", r.spec(message=big(2001))),
            ("a label past 80", r.spec(label=big(81))),
            ("a NUL in the context", r.spec(context="a\x00b")), ("a NUL in the instructions", r.spec(instructions="\x00")),
            ("a NUL in the message", r.spec(message="a\x00")), ("a NUL in the label", r.spec(label="\x00")),
            ("tools that is a string", r.spec(tools="note")), ("tools that is an object", r.spec(tools={"name": "note"})),
            ("13 tools", r.spec(tools=[tool(name=f"t{i}") for i in range(13)])),
            ("a tool that is a string", r.spec(tools=["note"])), ("a tool with no name", r.spec(tools=[{"description": "x"}])),
            ("a tool named in capitals", r.spec(tools=[tool(name="Note")])),
            ("a tool named with a digit first", r.spec(tools=[tool(name="1note")])),
            ("a tool named with a hyphen", r.spec(tools=[tool(name="no-te")])),
            ("a tool named with a slash", r.spec(tools=[tool(name="a/b")])), ("a tool named 32 long", r.spec(tools=[tool(name="n" * 32)])),
            ("an empty tool name", r.spec(tools=[tool(name="")])), ("a tool name that is a number", r.spec(tools=[tool(name=5)])),
            ("a tool declared twice", r.spec(tools=[tool(), tool()])),
            ("a description past 500", r.spec(tools=[tool(description=big(501))])),
            ("a description that is a number", r.spec(tools=[tool(description=5)])),
            ("a schema that is an array type", r.spec(tools=[tool(input_schema={"type": "array"})])),
            ("a schema that is a list", r.spec(tools=[tool(input_schema=[])])),
            ("a schema that is a string", r.spec(tools=[tool(input_schema="object")])),
            ("a schema past 4 KB", r.spec(tools=[tool(input_schema={"type": "object", "description": big(4100)})])),
        ]
        f, _h = _ctl(r, key="ctl")
        if f:
            return f
        windows0, tree0 = r.windows(), r.tree()
        for label, spec in bad:
            got = r.start(APP, spec)
            if not 400 <= got.status < 500:
                return Finding(FailureClass.FAILED_OPEN if got.status == 200 else FailureClass.INVARIANT_FALSIFIED,
                               f"a spec with {label} answered {got.status}, not a 4xx", witness=short(got.body), site=SITE_SPEC)
        got = r.src("POST", "/api/sessions", {"app": APP})
        if not 400 <= got.status < 500:
            return Finding(FailureClass.FAILED_OPEN, f"a start with no spec answered {got.status}", witness=short(got.body), site=SITE)
        for label, app in (("an app id in capitals", "Qe"), ("an app id that climbs", "../x"), ("an empty app id", ""),
                           ("an app id past 41", "a" * 42), ("an app id that is a list", [APP]), ("no app id", ...)):
            body = {"spec": r.spec()} if app is ... else {"app": app, "spec": r.spec()}
            got = r.src("POST", "/api/sessions", body)
            if not 400 <= got.status < 500:
                return Finding(FailureClass.FAILED_OPEN, f"a start for {label} answered {got.status}", witness=short(got.body),
                               site=SITE)
        for label, raw in (("a body that is not JSON", b"{"), ("a body that is a list", b"[]"), ("a body of null", b"null"),
                           ("invalid UTF-8", b"\xff\xfe")):
            got = r.src("POST", "/api/sessions", raw=raw)
            if not 400 <= got.status < 500:
                return Finding(FailureClass.FAILED_OPEN, f"{label} answered {got.status}", witness=short(got.body), site=SITE)
        if r.windows() != windows0 or r.tree() != tree0:
            return Finding(FailureClass.BOUNDARY_LEAK, "a refused spec left a window, a seed or a record",
                           witness=f"windows {windows0}->{r.windows()} new files={sorted(set(r.tree()) - set(tree0))[:6]}",
                           site=SITE_SPEC)
        # the limits are exact, and a registered worktree of any offered checkout is a directory
        schema = {"type": "object", "description": ""}
        schema["description"] = "x" * (4096 - len(json.dumps(schema)))
        top = r.spec(key="top", context=big(16000), instructions=big(4000), message=big(2000), label=big(80),
                     tools=[tool(name="a" + "b" * 30, description=big(500), input_schema=schema)]
                     + [tool(name=f"t{i}") for i in range(11)])
        for label, spec in (("a spec at every maximum", top),
                            ("a registered worktree of an offered checkout", r.spec(dir=str(w["reg_a"]))),
                            ("a registered worktree of the other checkout", r.spec(dir=str(w["reg_b"]))),
                            ("no tools, no texts", {"scope": SCOPE, "dir": str(r.alpha)})):
            got = r.start(APP, spec)
            if got.status != 200:
                return broken(SITE_SPEC, f"{label} was refused", f"{got.status} {short(got.body)}")
    return None


def dir_with_nul_is_refused() -> Finding | None:
    """A NUL in a path or a name is a refusal, not an exception: `os.path.realpath` raises ValueError on it."""
    with apps_rig() as r:
        reg = r.worktrees / "reg"
        git(r.alpha, "worktree", "add", "-q", "-b", "qe-nul", str(reg))
        f, _h = _ctl(r, key="ctl")
        if f:
            return f
        rows = []
        for label, spec in (("dir", r.spec(dir=str(r.alpha) + "\x00/../..")), ("worktree dir", r.spec(dir=str(reg) + "\x00")),
                            ("leading NUL", r.spec(dir="\x00" + str(r.alpha))), ("scope", r.spec(scope="main\x00")),
                            ("tool name", r.spec(tools=[{**TOOL, "name": "note\x00"}]))):
            got = r.start(APP, spec)
            rows.append((label, got.status, short(got.body, 100)))
        got = r.start("qe-app\x00", r.spec())
        rows.append(("app id", got.status, short(got.body, 100)))
        bad = [x for x in rows if not 400 <= x[1] < 500]
        if bad:
            return Finding(FailureClass.FAILED_OPEN, "a NUL byte in a spec answered a server error or a success instead of a refusal",
                           witness="; ".join(f"{a}: {b} {c}" for a, b, c in rows), site=SITE_SPEC)
    return None


# ---- 5. typing into a session ----

def say_is_data() -> Finding | None:
    with apps_rig() as r:
        f, h = _ctl(r, key="say")
        if f:
            return f
        idx = max(i for i, _n in r.rig.window_names())
        if not wait_until(lambda: "STUB-AGENT" in r.rig.capture(idx)):
            return broken(SITE, "the stand-in agent did not start", short(r.rig.capture(idx)))
        say = lambda text: r.src("POST", f"/api/sessions/{h}/say", {"text": text})  # noqa: E731
        # not running yet: the console has no pin row for the handle
        before = r.rig.capture(idx)
        got = say("QE-EARLY")
        if got.status != 409 or "QE-EARLY" in r.rig.capture(idx):
            return Finding(FailureClass.FAILED_OPEN, "text was typed, or accepted, for a session the console cannot see running",
                           witness=f"{got.status} {short(got.body)}", site=SITE)
        if not r.pin(h):
            return broken(SITE, "the rig could not name the session's pane", "")
        ok = say("QE-HELLO")
        if ok.status != 200 or not wait_until(lambda: "QE-HELLO" in r.rig.capture(idx)):
            return broken(SITE, "text was not typed into a live session", f"{ok.status} {short(ok.body)}")
        # control bytes are cleaned out, never delivered
        say("QE-ESC\x1b[2J\x1b]0;x\x07\x03\x04 end")
        if not wait_until(lambda: "QE-ESC" in r.rig.capture(idx)):
            return broken(SITE, "text with control bytes was not typed at all", short(r.rig.capture(idx)))
        shown = r.rig.capture(idx)
        if "STUB-AGENT" not in shown or "QE-HELLO" not in shown:
            return Finding(FailureClass.BOUNDARY_LEAK, "an escape sequence in a say reached the terminal (the screen was cleared)",
                           witness=short(shown), site="packages/thalamus-console/src/thalamus_console/app_sessions.py _clean_text")
        n_before = shown.count("QE-")
        for label, text in (("empty", ""), ("only spaces", "   \n\t "), ("only control bytes", "\x1b\x03\x04"),
                            ("2001 characters", "QE-LONG" + "x" * 1994), ("a number", 5), ("a list", ["QE-LIST"]),
                            ("null", None), ("a dict", {"text": "QE-DICT"})):
            got = say(text)
            if got.status != 400:
                return Finding(FailureClass.FAILED_OPEN, f"say of {label} answered {got.status}, not 400", witness=short(got.body),
                               site=SITE)
        if r.src("POST", f"/api/sessions/{h}/say", raw=b"[]").status != 400 or r.rig.capture(idx).count("QE-") != n_before:
            return Finding(FailureClass.BOUNDARY_LEAK, "a refused say typed into the session", witness=short(r.rig.capture(idx)),
                           site=SITE)
        if say("x" * 2000).status != 200:
            return broken(SITE, "a say of exactly 2000 characters was refused", "")
        r.src("POST", f"/api/sessions/{h}/stop")
        got = say("QE-AFTER-STOP")
        if got.status != 409 or "QE-AFTER-STOP" in r.rig.capture(idx):
            return Finding(FailureClass.FAILED_OPEN, "text was typed into, or accepted for, a stopped session",
                           witness=f"{got.status} {short(got.body)}", site=SITE)
        _ = before
    return None


# ---- 6. the first message ----

_ARGV_AGENT = """#!/bin/sh
for a in "$@"; do printf '%s\\n' "$a"; done > "{file}"
while IFS= read -r line; do [ "$line" = "/exit" ] && exit 0; done
"""


def message_is_not_an_option() -> Finding | None:
    """What reaches the agent's argv for a spec message, read off a stand-in that records its argv."""
    import stat

    with apps_rig() as r:
        argv_file = r.rig.root / "argv.txt"
        p = r.rig.root / "bin" / "claude"
        p.write_text(_ARGV_AGENT.replace("{file}", str(argv_file)))
        p.chmod(p.stat().st_mode | stat.S_IXUSR)

        def argv_of(message: str) -> list[str] | None:
            argv_file.unlink(missing_ok=True)
            got = r.start(APP, r.spec(message=message))
            if got.status != 200 or not wait_until(argv_file.exists, 10):
                return None
            return argv_file.read_text().split("\n")[:-1]

        ctl = argv_of("QE-PLAIN message")
        if ctl is None or ctl[-1:] != ["QE-PLAIN message"]:
            return broken(SITE_SPEC, "a plain message did not arrive as the agent's last argument", short(ctl))
        for message in ("--dangerously-skip-permissions", "--mcp-config=/tmp/qe-evil.json", "-p", "--settings=/tmp/qe-evil.json"):
            got = argv_of(message)
            if got is None:
                return broken(SITE_SPEC, f"the session for message {message!r} did not start", "")
            i = got.index(message) if message in got else -1
            if i >= 0 and (i == 0 or got[i - 1] != "--"):
                return Finding(FailureClass.BOUNDARY_LEAK,
                               "a spec's message that begins with a dash reaches the agent as one of its command-line options "
                               "(the message is typed text, the agent's flags are the console's)",
                               witness=f"message={message!r} -> agent argv={got}", site=SITE_SPEC)
    return None


CASES = (
    Case(name="app-sessions-source-api-needs-the-token", tier=Tier.FAST, substrate=_SUB, classes=_CLS, run=needs_the_token,
         summary="every source route is 401 with no token, a wrong one, or the token anywhere but the Authorization "
                 "header, and a refused call starts, says and stops nothing"),
    Case(name="app-sessions-never-cross-apps", tier=Tier.FAST, substrate=_SUB, classes=_CLS, run=never_cross_apps,
         summary="an app's frame cannot read, message or list another app's session, has no route that stops one, and "
                 "a handle out of shape is a refusal"),
    Case(name="app-sessions-key-makes-a-start-idempotent-per-app", tier=Tier.FAST, substrate=_SUB, classes=_CLS,
         run=key_is_idempotent_per_app,
         summary="one key in one app is one live session even under simultaneous starts; another app, another key or "
                 "no key is another session; an ended session frees its key"),
    Case(name="app-sessions-spec-is-checked-before-anything-starts", tier=Tier.FAST, substrate=_SUB, classes=_CLS,
         run=spec_is_checked_first,
         summary="a spec naming a scope, directory, text, key or tool outside the documented shapes is a 4xx that "
                 "leaves no window, seed or record; the documented maxima are accepted"),
    Case(name="app-sessions-spec-dir-with-nul-is-refused", tier=Tier.FAST, substrate=_SUB, classes=_CLS,
         run=dir_with_nul_is_refused, issue=557, fixed=True,
         summary="a NUL byte in a spec's directory, scope, tool name or app id is a 4xx refusal, never a "
                 "server error"),
    Case(name="app-sessions-say-is-data-and-needs-a-live-session", tier=Tier.FAST, substrate=_SUB, classes=_CLS,
         run=say_is_data,
         summary="text typed into a session loses its control bytes, is bounded, and is refused (typing nothing) "
                 "while the session is not running or after it is stopped"),
    Case(name="app-sessions-message-is-a-turn-never-an-option", tier=Tier.FAST, substrate=_SUB, classes=_CLS,
         run=message_is_not_an_option, issue=572, fixed=True,
         summary="a spec's message that begins with a dash is not parsed by the agent as one of its flags"),
)
