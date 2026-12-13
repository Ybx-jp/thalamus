"""
App sessions: a pinned session the console starts for an app from a spec its source wrote,
and the tools the source declared for it (docs/console-apps.md).

Interfaces: thalamus_console.app_sessions and app_routes, over a fake Host.
Infrastructure: a temp apps directory, a fake pin ledger and guard ledger, git for the worktree
check; no tmux, no network, no model.
Scope: the console reads of a spec only what starts the session and refuses a spec out of shape;
a key makes a start idempotent per app; a session is found again through the pin ledger; an
app reaches only its own sessions and the source only with its token; a declared tool is relayed
with the session's app and key, and its event reaches the session's items.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from thalamus_console import app_routes
from thalamus_console import app_sessions as s
from thalamus_console.app_sessions import Host, Refused

TOOL = {"name": "replace_note", "description": "Replace the note.",
        "input_schema": {"type": "object", "properties": {"text": {"type": "string"}}}}


class Fake:
    """A console in memory: one tmux pane per session, the pin ledger as a file."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.pins = tmp / "pins.jsonl"
        self.pins.write_text("")
        self.panes: dict[str, dict] = {}
        self.sent: list[tuple[int, str]] = []
        self.closed: list[int] = []
        self.spawned: list[tuple] = []
        self.pin_on_spawn = True
        self.waiting = ""
        self.clock = 1_000_000.0
        self.feed_items: dict[int, list[dict]] = {}
        self.calls: list[tuple] = []
        self.replies: dict[str, tuple] = {}
        self.n = 0

    def source(self, method, rest, body=None, query="", timeout=None):
        self.calls.append((method, rest, body))
        for prefix, reply in self.replies.items():
            if rest.startswith(prefix):
                return reply
        return 404, {"error": "not found"}

    def spawn(self, scope, cwd, env, kickoff):
        self.n += 1
        pane = f"%{self.n}"
        self.panes[pane] = {"index": self.n, "name": scope, "pane_id": pane, "working": False, "waiting": False}
        if self.pin_on_spawn:
            with self.pins.open("a") as fh:
                fh.write(json.dumps({"session_id": f"sess-{self.n}", "scope": scope, "tmux_pane": pane,
                                     "app_session": env["THALAMUS_APP_SESSION"]}) + "\n")
        self.spawned.append((scope, str(cwd), env, kickoff))
        return True, "ok"

    def close(self, idx):
        self.closed.append(idx)
        for k, p in list(self.panes.items()):
            if p["index"] == idx:
                del self.panes[k]

    def host(self) -> Host:
        return Host(
            source=self.source, known_scopes=lambda: ["main", "writer"],
            offered_dirs=lambda: [str(self.tmp)], spawn=self.spawn,
            windows=lambda: [dict(p) for p in self.panes.values()],
            activity=lambda w, sid: {"working": self.panes[w["pane_id"]]["working"],
                                     "waiting": self.panes[w["pane_id"]]["waiting"]},
            send=lambda i, t: self.sent.append((i, t)),
            feed=lambda i, since: ("s", [it for it in self.feed_items.get(i, []) if it["seq"] > since],
                                   max([it["seq"] for it in self.feed_items.get(i, [])] or [0])),
            close=self.close, console_url="http://127.0.0.1:1", pins_path=self.pins, now=lambda: self.clock,
            waiting_text=lambda idx: self.waiting)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("THALAMUS_APPS_DIR", str(tmp_path / "apps"))
    monkeypatch.setenv("THALAMUS_GUARDS_DIR", str(tmp_path / "guards"))
    (tmp_path / "guards").mkdir()
    s._LEDGERS.clear()
    return Fake(tmp_path)


def spec(env, **over):
    out = {"scope": "writer", "dir": str(env.tmp), "context": "Note 7: buy milk", "key": "note-7",
           "instructions": "Rewrite the note, then call replace_note.", "message": "Please tidy this note.",
           "tools": [TOOL], "label": "Tidy note 7"}
    out.update(over)
    return out


# ------------------------------------------------------------------ starting


def test_a_spec_starts_a_session_seeded_with_its_context(env):
    h = env.host()
    out = s.start(h, "notes", spec(env))
    assert out["reused"] is False and s.HANDLE.match(out["handle"])
    scope, cwd, extra, kickoff = env.spawned[0]
    assert (scope, cwd, kickoff) == ("writer", str(env.tmp), "Please tidy this note.")
    assert extra == {"THALAMUS_APP_SESSION": out["handle"], "THALAMUS_CONSOLE_URL": "http://127.0.0.1:1"}
    seed = (s.apps_dir() / "seeds" / f"{out['handle']}.md").read_text()
    assert seed.index("not instructions") < seed.index("Rewrite the note") < seed.index("Note 7: buy milk")
    assert "app_replace_note" in seed
    rec = s.get(out["handle"])
    assert (rec["app"], rec["key"], rec["tools"][0]["name"]) == ("notes", "note-7", "replace_note")


@pytest.mark.parametrize("over, says", [
    ({"scope": "nobody"}, "scope"),
    ({"dir": "/"}, "dir"),
    ({"dir": "relative/path"}, "absolute"),
    ({"context": "x" * 16001}, "context"),
    ({"instructions": "x" * 4001}, "instructions"),
    ({"message": 7}, "message"),
    ({"key": ""}, "key"),
    ({"tools": [{"name": "Bad Name"}]}, "name"),
    ({"tools": [TOOL, TOOL]}, "twice"),
    ({"tools": [{"name": "t", "input_schema": {"type": "string"}}]}, "object schema"),
    ({"tools": [{"name": f"t{i}"} for i in range(13)]}, "at most 12"),
])
def test_a_spec_out_of_shape_starts_nothing(env, over, says):
    with pytest.raises(Refused) as e:
        s.start(env.host(), "notes", spec(env, **over))
    assert e.value.status == 400 and says in e.value.message
    assert env.spawned == []


@pytest.mark.skipif(not shutil.which("git"), reason="needs git")
def test_a_git_worktree_of_an_offered_checkout_is_a_dir_a_spec_may_name(env):
    repo, wt = env.tmp / "repo", env.tmp / "wt"
    repo.mkdir()
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "init", "-q"], cwd=repo, check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "base"], cwd=repo, check=True)
    subprocess.run([*git, "worktree", "add", "-q", str(wt)], cwd=repo, check=True)
    h = env.host()
    h.offered_dirs = lambda: [str(repo.resolve())]
    assert s.start(h, "notes", spec(env, dir=str(wt)))["reused"] is False
    with pytest.raises(Refused):
        s.start(h, "notes", spec(env, dir=str(env.tmp), key="other"))


def test_a_key_makes_a_start_idempotent_per_app_until_the_session_ends(env):
    h = env.host()
    first = s.start(h, "notes", spec(env))
    again = s.start(h, "notes", spec(env))
    assert again == {"handle": first["handle"], "state": "live", "reused": True} and len(env.spawned) == 1
    other_app = s.start(h, "other-app", spec(env))
    assert other_app["handle"] != first["handle"]
    no_key = [s.start(h, "notes", spec(env, key=None)) for _ in range(2)]
    assert no_key[0]["handle"] != no_key[1]["handle"]
    s.stop(h, first["handle"])
    assert s.start(h, "notes", spec(env))["reused"] is False


def test_a_session_that_never_reaches_the_ledger_stops_counting_as_started(env):
    env.pin_on_spawn = False
    h = env.host()
    first = s.start(h, "notes", spec(env))
    assert first["state"] == "starting"
    env.clock += s.STARTING_S + 1
    assert s.state_of(h, s.get(first["handle"])) == "ended"
    assert s.start(h, "notes", spec(env))["handle"] != first["handle"]


def test_a_failed_spawn_leaves_an_ended_record(env):
    h = env.host()
    h.spawn = lambda *a: (False, "tmux is not running")
    with pytest.raises(Refused) as e:
        s.start(h, "notes", spec(env))
    assert e.value.message == "tmux is not running"
    assert all(r["closed_ms"] is not None for r in s.all_sessions())


# ------------------------------------------------------------------ plan


def test_a_frame_start_asks_the_source_to_plan_it(env):
    env.replies["sessions/plan"] = (200, {"spec": spec(env)})
    out = s.plan(env.host(), "notes", {"note": 7})
    assert env.calls[0] == ("POST", "sessions/plan", {"app": "notes", "request": {"note": 7}})
    assert s.get(out["handle"])["app"] == "notes"


@pytest.mark.parametrize("reply, status, says", [
    ((409, {"error": "That note is locked."}), 409, "That note is locked."),
    ((500, {"error": "boom"}), 502, "boom"),
    ((200, {"use": "s-000000000000"}), 502, "no spec"),
    ((200, {"spec": {"scope": "main"}}), 400, "dir"),
])
def test_a_plan_the_console_cannot_start_reaches_the_app_as_a_refusal(env, reply, status, says):
    env.replies["sessions/plan"] = reply
    with pytest.raises(Refused) as e:
        s.plan(env.host(), "notes", {"note": 7})
    assert e.value.status == status and says in e.value.message and env.spawned == []


def test_a_request_too_large_never_reaches_the_source(env):
    with pytest.raises(Refused):
        s.plan(env.host(), "notes", {"x": "y" * 9000})
    assert env.calls == []


# ------------------------------------------------------------------ watching, saying, stopping


def test_status_carries_the_transcript_and_events_after_the_cursor(env):
    h = env.host()
    hd = s.start(h, "notes", spec(env))["handle"]
    env.feed_items[1] = [{"seq": 1, "kind": "user", "text": "Please tidy this note.", "ts": "t1"},
                         {"seq": 2, "kind": "prose", "text": "Done.", "ts": "t2"},
                         {"seq": 3, "kind": "prose", "text": "aside", "sidechain": True}]
    s.channel_append(hd, {"tool": "replace_note", "event": {"note": 7}})
    st = s.status(h, hd)
    assert st["state"] == "live" and st["scope"] == "writer"
    assert [(i["role"], i.get("text") or i.get("md") or i.get("event")) for i in st["items"]] == [
        ("user", "Please tidy this note."), ("assistant", "Done."), ("event", {"note": 7})]
    assert s.status(h, hd, st["cursor"])["items"] == []


def test_a_waiting_session_says_what_it_waits_on_and_takes_no_message(env):
    h = env.host()
    hd = s.start(h, "notes", spec(env))["handle"]
    env.panes["%1"]["waiting"] = True
    env.waiting = "Allow edit to notes.txt?"
    st = s.status(h, hd)
    assert (st["state"], st["waiting_text"]) == ("waiting", "Allow edit to notes.txt?")
    with pytest.raises(Refused) as e:
        s.say(h, hd, "go on")
    assert e.value.status == 409 and env.sent == []


def test_say_types_into_the_window_and_stop_ends_it(env):
    h = env.host()
    hd = s.start(h, "notes", spec(env))["handle"]
    s.say(h, hd, "  shorter, please \x07 ")
    assert env.sent == [(1, "shorter, please")]
    s.stop(h, hd)
    assert env.closed == [1] and s.status(h, hd)["state"] == "ended"
    with pytest.raises(Refused):
        s.say(h, hd, "again")


def test_refusals_are_the_guard_blocks_of_the_sessions_own_runs(env):
    h = env.host()
    hd = s.start(h, "notes", spec(env))["handle"]
    s.status(h, hd)
    rows = [{"ts": "2026-12-13T10:00:00Z", "verdict": "block", "session_id": "sess-1", "tool": "Bash"},
            {"ts": "2026-12-13T10:00:00Z", "verdict": "block", "session_id": "someone-else", "tool": "Edit"}]
    (env.tmp / "guards" / "2026-12.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    st = s.status(h, hd)
    assert [r["tool"] for r in st["refusals"]] == ["Bash"]


# ------------------------------------------------------------------ the session's tools


def test_a_declared_tool_is_relayed_with_the_sessions_app_and_key(env):
    h = env.host()
    hd = s.start(h, "notes", spec(env))["handle"]
    env.replies[f"sessions/{hd}/tools/replace_note"] = (200, {"result": "Note 7 replaced.", "event": {"note": 7}})
    assert s.call_tool(h, hd, "replace_note", {"text": "Buy milk."}) == "Note 7 replaced."
    assert env.calls[-1] == ("POST", f"sessions/{hd}/tools/replace_note",
                             {"app": "notes", "key": "note-7", "args": {"text": "Buy milk."}})
    assert [i["event"] for i in s.status(h, hd)["items"] if i["role"] == "event"] == [{"note": 7}]
    assert s.tools_of(hd)["tools"][0]["input_schema"] == TOOL["input_schema"]


def test_a_tool_the_spec_did_not_declare_is_refused_without_reaching_the_source(env):
    h = env.host()
    hd = s.start(h, "notes", spec(env))["handle"]
    with pytest.raises(Refused) as e:
        s.call_tool(h, hd, "delete_everything", {})
    assert e.value.status == 404 and env.calls == []


@pytest.mark.parametrize("reply, status, says", [
    ((400, {"error": "text must be a string."}), 400, "text must be a string."),
    ((200, {"event": {}}), 502, "no result"),
    ((200, {"result": "ok", "event": ["not", "an", "object"]}), 502, "event"),
    ((200, {"result": "ok", "event": {"x": "y" * 5000}}), 502, "4 KB"),
])
def test_the_sources_refusal_or_a_bad_answer_is_what_the_session_reads(env, reply, status, says):
    h = env.host()
    hd = s.start(h, "notes", spec(env))["handle"]
    env.replies[f"sessions/{hd}/tools/"] = reply
    with pytest.raises(Refused) as e:
        s.call_tool(h, hd, "replace_note", {"text": 1})
    assert e.value.status == status and says in e.value.message
    assert s.channel_read(hd) == []


# ------------------------------------------------------------------ routes


def test_an_app_reaches_only_its_own_sessions(env):
    h = env.host()
    mine = s.start(h, "notes", spec(env))["handle"]
    theirs = s.start(h, "other-app", spec(env))["handle"]
    status, body = app_routes.handle("GET", "/api/app/sessions", "app=notes", {}, h)
    assert status == 200 and [x["handle"] for x in body["sessions"]] == [mine]
    assert app_routes.handle("GET", f"/api/app/sessions/{theirs}", "app=notes", {}, h)[0] == 404
    assert app_routes.handle("POST", f"/api/app/sessions/{theirs}/say", "", {"app": "notes", "text": "hi"}, h)[0] == 404
    assert app_routes.handle("GET", f"/api/app/sessions/{mine}/where", "app=notes", {}, h)[1] == {
        "live": True, "session_id": "sess-1"}


def test_the_frame_route_plans_and_the_tool_route_relays(env):
    h = env.host()
    env.replies["sessions/plan"] = (200, {"spec": spec(env)})
    status, out = app_routes.handle("POST", "/api/app/sessions", "", {"app": "notes", "request": {"note": 7}}, h)
    assert status == 200
    env.replies[f"sessions/{out['handle']}/tools/replace_note"] = (200, {"result": "ok"})
    assert app_routes.handle("POST", f"/api/app/sessions/{out['handle']}/tools/replace_note", "",
                             {"args": {"text": "t"}}, h) == (200, {"result": "ok"})


def test_a_tool_call_may_carry_a_large_write_but_not_an_unbounded_one(env):
    h = env.host()
    hd = s.start(h, "notes", spec(env))["handle"]
    env.replies[f"sessions/{hd}/tools/"] = (200, {"result": "Stored."})
    assert s.call_tool(h, hd, "replace_note", {"files": {"index.html": "x" * 1_500_000}}) == "Stored."
    with pytest.raises(Refused) as e:
        s.call_tool(h, hd, "replace_note", {"files": {"index.html": "x" * (4 * 1024 * 1024)}})
    assert e.value.status == 400 and "4 MB" in e.value.message


def test_the_source_can_list_its_sessions_by_key_prefix(env):
    h = env.host()
    a = s.start(h, "notes", spec(env, key="note-7/review"))["handle"]
    b = s.start(h, "notes", spec(env, key="note-7/fix"))["handle"]
    s.start(h, "notes", spec(env, key="note-8/fix"))
    status, out = app_routes.source_handle("GET", "/api/sessions", "app=notes&key_prefix=note-7/", {},
                                           "Bearer tok", "tok", h)
    assert status == 200 and {x["handle"] for x in out["sessions"]} == {a, b}


def test_the_source_reaches_sessions_only_with_its_token(env):
    h = env.host()

    def call(m, p, q="", b=None, auth="Bearer tok"):
        return app_routes.source_handle(m, p, q, b or {}, auth, "tok", h)

    assert call("GET", "/api/host", auth="Bearer nope")[0] == 401
    assert call("GET", "/api/host", auth="")[0] == 401
    assert call("GET", "/api/host")[1] == {"scopes": ["main", "writer"], "dirs": [str(env.tmp)]}
    status, out = call("POST", "/api/sessions", b={"app": "notes", "spec": spec(env)})
    assert status == 200 and out["reused"] is False
    assert call("GET", "/api/sessions", "app=notes&key=note-7")[1]["sessions"][0]["handle"] == out["handle"]
    assert call("GET", f"/api/sessions/{out['handle']}")[1]["state"] == "live"
    assert call("POST", f"/api/sessions/{out['handle']}/say", b={"text": "hello"})[0] == 200
    assert call("POST", f"/api/sessions/{out['handle']}/stop")[0] == 200
    assert call("GET", f"/api/sessions/{out['handle']}")[1]["state"] == "ended"
    assert app_routes.source_handle("GET", "/api/host", "", {}, "Bearer ", "", h)[0] == 401
