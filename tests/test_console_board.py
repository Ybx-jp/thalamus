"""
Board sessions and board items: a board item's pinned session, the operator's taps on an item's
card, and the source's calls for that item's sessions.

Interfaces: thalamus_console.board_sessions, board_items and board_routes, over a fake Host.
Infrastructure: a temp board directory, a fake pin ledger and guard ledger, git for the worktree
check; no tmux, no network, no model.
Scope: a binding is found again from its item through the pin ledger; the session's tools
validate against what an entry declared; `say` refuses a blocked window; a tap is recorded
before it is relayed and a malformed one reaches neither; the source reaches an item's sessions
only with its token and a tap under 7 days old, reuses a session only for its role, starts at
most two, and reaches no other item's binding.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from thalamus_console import board_routes
from thalamus_console import board_sessions as bs
from thalamus_console.board_sessions import Host, Refused

DECLARED = {"views": [{"id": "by-month", "label": "By month"}], "marks": [{"id": "2026-07", "label": "July · 18.4%"}]}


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
        self.dos: list[tuple] = []
        self.do_reply: tuple = (200, {})
        self.view_reply: tuple = (200, {"text": ""})
        self.pin_on_spawn = True
        self.waiting = ""
        self.clock = 1_000_000.0
        self.items: dict[str, dict] = {}
        self.feed_items: dict[int, list[dict]] = {}
        self.source_log: list[tuple] = []
        self.acts: list[dict] = []
        self.act_reply: tuple[int, dict] = (200, {"result": "Shown.", "event": {"marks": ["a"]}})
        self.n = 0

    def source(self, method, rest, body=None, query="", timeout=None):
        self.source_log.append((method, rest, query))
        if rest.startswith("board/items/") and rest.endswith("/do"):
            self.dos.append(("/".join(rest.split("/")[2:4]), body))
            return self.do_reply
        if rest.startswith("board/items/") and rest.endswith("/card"):
            return self.do_reply
        if rest.startswith("board/items/") and "/view/" in rest:
            return self.view_reply
        if rest.startswith("board/items/") and rest.endswith("/act"):
            self.acts.append(body)
            return self.act_reply
        if rest.startswith("board/items/"):
            _, _, kind, ident = rest.split("/")
            blk = self.items.get(f"{kind}/{ident}")
            return (200, blk) if blk else (404, {"error": "no such item"})
        return 404, {"error": "?"}

    def spawn(self, scope, cwd, env, kickoff):
        self.n += 1
        pane = f"%{self.n}"
        sid = f"sess-{self.n}"
        self.panes[pane] = {"index": self.n, "name": scope, "pane_id": pane, "working": False, "waiting": False, "sid": sid}
        if self.pin_on_spawn:
            with self.pins.open("a") as fh:
                fh.write(json.dumps({"session_id": sid, "scope": scope, "tmux_pane": pane,
                                     "board_binding": env["THALAMUS_BOARD_BINDING"]}) + "\n")
        self.spawned.append((scope, str(cwd), env, kickoff))
        return True, "ok"

    def host(self) -> Host:
        return Host(
            source=self.source, known_scopes=lambda: ["main", "architect", "career", "qe"],
            offered_dirs=lambda: [str(self.tmp)], spawn=self.spawn,
            windows=lambda: [dict(p) for p in self.panes.values()],
            activity=lambda w, s: {"working": self.panes[w["pane_id"]]["working"], "waiting": self.panes[w["pane_id"]]["waiting"]},
            send=lambda i, t: self.sent.append((i, t)),
            feed=lambda i, since: ("s", [it for it in self.feed_items.get(i, []) if it["seq"] > since],
                                   max([it["seq"] for it in self.feed_items.get(i, [])] or [0])),
            close=self.close, console_url="http://127.0.0.1:1", pins_path=self.pins, now=lambda: self.clock,
            waiting_text=lambda idx: self.waiting)

    def close(self, idx):
        self.closed.append(idx)
        for k, p in list(self.panes.items()):
            if p["index"] == idx:
                del self.panes[k]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("THALAMUS_BOARD_DIR", str(tmp_path / "board"))
    monkeypatch.setenv("THALAMUS_GUARDS_DIR", str(tmp_path / "guards"))
    (tmp_path / "guards").mkdir()
    bs._LEDGERS.clear()
    return Fake(tmp_path)


ENTRY = "2026-12-01-0123456789abcdef"


def journal_block(env):
    env.items[f"journal-entry/{ENTRY}"] = {"item": {"kind": "journal-entry", "id": ENTRY}, "title": "T", "plain": "p",
                                           "owner": {"scope": "career"}, "dir": {"path": str(env.tmp)}, "seed": "the entry",
                                           "declared": DECLARED, "app": "entry-app",
                                           "tools": ["point", "suggest", "scratch"]}


# ------------------------------------------------------------------ sessions


def test_start_seeds_and_is_found_again(env):
    journal_block(env)
    h = env.host()
    out = bs.start_item(h, "journal-entry", ENTRY, "app:entry-app")
    assert out["state"] == "live" and out["reused"] is False
    scope, cwd, e, kick = env.spawned[0]
    assert scope == "career" and e["THALAMUS_BOARD_BINDING"] == out["binding"] and kick == ""
    seed = (bs.board_dir() / "seeds" / f"{out['binding']}.md").read_text()
    assert "not instructions" in seed and "by-month (By month)" in seed
    found = bs.find(h, "journal-entry", ENTRY)
    assert found["binding"] == out["binding"] and found["live"] and found["window"]["index"] == 1
    again = bs.start_item(h, "journal-entry", ENTRY, "board")
    assert again["reused"] is True and len(env.spawned) == 1


def test_a_recycled_window_is_still_found_by_its_binding(env):
    journal_block(env)
    h = env.host()
    b = bs.start_item(h, "journal-entry", ENTRY, "board")["binding"]
    with env.pins.open("a") as fh:      # a recycle appends a fresher row under the same binding and pane
        fh.write(json.dumps({"session_id": "sess-new", "tmux_pane": "%1", "board_binding": b}) + "\n")
    assert bs.find(h, "journal-entry", ENTRY)["session_id"] == "sess-new"


def test_refusals_start_nothing(env):
    journal_block(env)
    h = env.host()
    with pytest.raises(Refused) as e:
        bs.start_item(h, "journal-entry", ENTRY, "board", scope="nobody")
    assert e.value.status == 400
    with pytest.raises(Refused):
        bs.start_item(h, "journal-entry", "../../x", "board")
    with pytest.raises(Refused):
        bs.start_item(h, "journal-entry", ENTRY, "app:Bad App")
    assert env.spawned == []


def test_say_refuses_a_blocked_window_and_adds_the_declared_context(env):
    journal_block(env)
    h = env.host()
    b = bs.start_item(h, "journal-entry", ENTRY, "board")["binding"]
    bs.say(h, b, "Was July real?", {"view": "by-month", "mark": "2026-07", "junk": "x"})
    assert env.sent == [(1, '[viewing by-month "By month"; selected 2026-07 "July · 18.4%"]\nWas July real?')]
    env.panes["%1"]["waiting"] = True
    with pytest.raises(Refused) as e:
        bs.say(h, b, "hello")
    assert e.value.status == 409 and "console" in e.value.message
    assert len(env.sent) == 1


def test_a_context_naming_an_undeclared_id_adds_nothing(env):
    journal_block(env)
    h = env.host()
    b = bs.start_item(h, "journal-entry", ENTRY, "board")["binding"]
    bs.say(h, b, "q", {"view": "document.cookie", "mark": "nope"})
    assert env.sent[-1][1] == "q"


def test_feed_merges_the_transcript_and_the_channel(env):
    journal_block(env)
    h = env.host()
    b = bs.start_item(h, "journal-entry", ENTRY, "board")["binding"]
    env.feed_items[1] = [{"seq": 1, "kind": "user", "text": '[viewing by-month "By month"]\nQ?'},
                         {"seq": 2, "kind": "tool", "text": "ignored"},
                         {"seq": 3, "kind": "prose", "text": "**Both.**"}]
    assert bs.tool(h, b, "point", {"mark": "2026-07"}).startswith("Pointed")
    bs.tool(h, b, "suggest", {"chips": ["Draw it"]})
    out = bs.feed(h, b)
    assert [i["role"] for i in out["items"]] == ["user", "assistant", "point", "suggest"]
    assert out["items"][0]["text"] == "Q?"
    point = out["items"][2]
    assert point["mark"] == "2026-07" and point["mark_label"] == "July · 18.4%" and "view_label" not in point
    assert bs.feed(h, b, out["cursor"])["items"] == []
    bs.tool(h, b, "point", {"mark": None, "view": "by-month"})
    cleared = bs.feed(h, b, out["cursor"])["items"][0]
    assert cleared["view_label"] == "By month" and cleared["mark"] is None and "mark_label" not in cleared


def test_tools_validate_against_the_declared_set(env):
    journal_block(env)
    h = env.host()
    b = bs.start_item(h, "journal-entry", ENTRY, "board")["binding"]
    for bad in ({"view": "x"}, {"mark": "x"}, {}, {"view": 3}):
        with pytest.raises(Refused):
            bs.tool(h, b, "point", bad)
    for bad in ([], ["a", "b", "c"], ["x" * 41], "a"):
        with pytest.raises(Refused):
            bs.tool(h, b, "suggest", {"chips": bad})
    assert bs.channel_read(b) == []
    bs.tool(h, b, "point", {"mark": None})
    assert bs.channel_read(b)[0]["mark"] is None


def test_scratch_goes_to_the_source_and_flags_are_delivered_not_withheld(env):
    journal_block(env)
    h = env.host()
    b = bs.start_item(h, "journal-entry", ENTRY, "board")["binding"]
    calls = []

    def source(method, rest, body=None, query="", timeout=None):
        calls.append((method, rest, timeout, body))
        return 200, {"id": "0123456789abcdef", "flags": ["text under 4.5:1"]}
    h.source = source
    msg = bs.tool(h, b, "scratch", {"title": "T", "rests_on": "R", "files": {"index.html": "<p>"}, "data": {}})
    assert "flagged" in msg and calls[0][1] == "apps/entry-app/scratch" and calls[0][2] == 180
    assert calls[0][3]["entry"] == ENTRY
    ev = bs.channel_read(b)[0]
    assert ev["type"] == "scratch" and ev["scratch"]["flags"] == ["text under 4.5:1"]


def test_board_tools_do_not_reach_another_sessions_binding(env):
    journal_block(env)
    h = env.host()
    with pytest.raises(Refused):
        bs.tool(h, "bs-ffffffffffff", "suggest", {"chips": ["a"]})
    with pytest.raises(Refused):
        bs.tool(h, "../etc", "suggest", {"chips": ["a"]})


# ------------------------------------------------------------------ what the source says a session is for

APP_ID = "0f8c1a2e_23"


def app_block(env, ident=APP_ID, **extra):
    env.items[f"some-kind/{ident}"] = {
        "item": {"kind": "some-kind", "id": ident}, "title": "An item", "app": "some-app",
        "owner": {"scope": "main"}, "dir": {"path": str(env.tmp)}, "seed": "The item's facts.",
        "brief": "You are helping him read this item.", "kickoff": "Look at the item.", "tools": ["suggest"],
        "actions": [{"name": "show", "about": "marks things on the app's view; args {marks: [...]}"}], **extra}


def test_the_source_writes_the_brief_the_kickoff_the_tools_and_the_actions(env):
    app_block(env)
    h = env.host()
    b = bs.start_item(h, "some-kind", APP_ID, "app:some-app", scope="main")["binding"]
    assert ("GET", f"board/items/some-kind/{APP_ID}", "via=app:some-app") in env.source_log
    seed = (bs.board_dir() / "seeds" / f"{b}.md").read_text()
    head, item = seed.split("## The item")
    assert "not instructions" in head and "board_suggest, board_act" in head and "board_point" not in head
    assert head.index("not instructions") < head.index("You are helping him") < head.index("- show: marks things")
    assert "The item's facts." in item
    assert env.spawned[0][3] == "Look at the item."
    env.feed_items[1] = [{"seq": 1, "kind": "user", "text": "Look at the item."},
                         {"seq": 2, "kind": "prose", "text": "Here it is."}]
    assert [i["role"] for i in bs.feed(h, b)["items"]] == ["assistant"]


def test_an_item_with_no_terms_gets_the_header_alone_and_no_tools(env):
    env.items["bare/x1"] = {"item": {"kind": "bare", "id": "x1"}, "title": "t", "owner": {"scope": "main"},
                            "dir": {"path": str(env.tmp)}, "seed": "s"}
    h = env.host()
    b = bs.start_item(h, "bare", "x1", "board")["binding"]
    seed = (bs.board_dir() / "seeds" / f"{b}.md").read_text()
    assert "(mcp__thalamus__): none." in seed and env.spawned[0][3] == ""
    with pytest.raises(Refused) as e:
        bs.tool(h, b, "suggest", {"chips": ["a"]})
    assert e.value.status == 409


@pytest.mark.parametrize("bad", [
    {"tools": ["draw"]}, {"tools": "suggest"}, {"brief": 3}, {"brief": "x" * 4001}, {"kickoff": "x" * 201},
    {"actions": [{"name": "Show", "about": "x"}]}, {"actions": [{"name": "show"}]},
    {"actions": [{"name": "show", "about": "x" * 601}]}, {"actions": [{"name": f"a{i}", "about": "x"} for i in range(13)]}])
def test_terms_the_console_cannot_use_start_nothing(env, bad):
    app_block(env, **bad)
    with pytest.raises(Refused) as e:
        bs.start_item(env.host(), "some-kind", APP_ID, "board", scope="main")
    assert e.value.status == 502 and env.spawned == []


@pytest.mark.parametrize("kind,ident", [("Some", "x"), ("a/b", "x"), ("k", "../x"), ("k", "x" * 65), ("k", "")])
def test_a_kind_or_id_without_the_shape_is_refused(env, kind, ident):
    with pytest.raises(Refused) as e:
        bs.start_item(env.host(), kind, ident, "board", scope="main")
    assert e.value.status == 400


def test_an_action_goes_to_the_source_and_its_event_reaches_the_feed(env):
    app_block(env)
    h = env.host()
    b = bs.start_item(h, "some-kind", APP_ID, "app:some-app", scope="main")["binding"]
    assert bs.tool(h, b, "act", {"action": "show", "args": {"marks": ["a"]}}) == "Shown."
    assert env.acts == [{"binding": b, "action": "show", "args": {"marks": ["a"]}}]
    assert ("POST", f"board/items/some-kind/{APP_ID}/act", "") in env.source_log
    item = bs.feed(h, b)["items"][0]
    assert item["role"] == "act" and item["action"] == "show" and item["payload"] == {"marks": ["a"]}
    env.act_reply = (200, {"result": "Nothing to show."})
    assert bs.tool(h, b, "act", {"action": "show"}) == "Nothing to show."
    assert len(bs.channel_read(b)) == 1


@pytest.mark.parametrize("args,status", [
    ({"action": "draw"}, 400), ({"action": "show", "args": []}, 400), ({}, 400)])
def test_an_action_the_item_does_not_list_never_reaches_the_source(env, args, status):
    app_block(env)
    h = env.host()
    b = bs.start_item(h, "some-kind", APP_ID, "board", scope="main")["binding"]
    with pytest.raises(Refused) as e:
        bs.tool(h, b, "act", args)
    assert e.value.status == status and env.acts == [] and bs.channel_read(b) == []


@pytest.mark.parametrize("reply,status", [
    ((400, {"error": "marks: at most 16"}), 400), ((200, {"result": ""}), 502),
    ((200, {"result": "ok", "event": [1]}), 502), ((500, {}), 502)])
def test_a_refused_or_malformed_answer_writes_nothing(env, reply, status):
    app_block(env)
    h = env.host()
    b = bs.start_item(h, "some-kind", APP_ID, "board", scope="main")["binding"]
    env.act_reply = reply
    with pytest.raises(Refused) as e:
        bs.tool(h, b, "act", {"action": "show", "args": {}})
    assert e.value.status == status and bs.channel_read(b) == []
    if status == 400:
        assert e.value.message == "marks: at most 16"


def test_the_act_route_reaches_the_session_and_no_kind_has_a_route_of_its_own(env):
    app_block(env)
    h = env.host()
    b = bs.start_item(h, "some-kind", APP_ID, "board", scope="main")["binding"]
    status, out = board_routes.handle("POST", f"/api/board/session/{b}/tool/act", "", {"action": "show"}, h)
    assert status == 200 and out["result"] == "Shown."
    assert board_routes.handle("POST", f"/api/board/session/{b}/tool/draw", "", {}, h)[0] == 404


def test_the_spec_names_no_kind_of_item():
    import json
    spec = json.loads((Path(bs.__file__).parent / "jobs_source.openapi.json").read_text())
    kind = spec["components"]["schemas"]["BoardItem"]["properties"]["item"]["properties"]["kind"]
    assert "enum" not in kind and kind["pattern"] == bs.KIND.pattern
    assert "/board/items/{kind}/{id}/act" in spec["paths"]


# ------------------------------------------------------------------ item taps and the source's sessions

from thalamus_console import board_items as bi  # noqa: E402

TOKEN = "s3cret-token"
ITEM = "it-1"
CARD = {"tone": "busy", "rank": 1, "moving": True, "title": "t"}


def item_block(env, ident=ITEM, **extra):
    env.items[f"thing/{ident}"] = {"item": {"kind": "thing", "id": ident}, "title": "A thing",
                                   "owner": {"scope": "architect"}, "dir": {"path": str(env.tmp)}, "seed": "s", **extra}


def src(env, method, rest, body=None, query="", token=TOKEN):
    return bi.source_handle(method, f"/api/items/{rest}", query, body or {}, f"Bearer {token}", TOKEN, env.host())


def tap(env, ident=ITEM):
    return bi.do(env.host(), "thing", ident, {"action": "send", "scope": "architect"})


def test_a_tap_is_recorded_then_relayed_and_the_answer_is_the_new_card(env):
    env.do_reply = (200, CARD)
    assert tap(env) == CARD
    assert env.dos == [("thing/it-1", {"action": "send", "scope": "architect"})]
    rec = bi.tap_path("thing", ITEM)
    assert json.loads(rec.read_text()) == {"tapped_ms": 1_000_000_000, "action": "send"}
    assert rec.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("body", [{}, {"action": "Send"}, {"action": "send", "scope": "nobody"},
                                  {"action": "send", "text": "x" * 5000}, {"action": "a" * 40}])
def test_a_malformed_tap_reaches_neither_the_record_nor_the_source(env, body):
    with pytest.raises(Refused) as e:
        bi.do(env.host(), "thing", ITEM, body)
    assert e.value.status == 400 and env.dos == [] and not bi.tap_path("thing", ITEM).exists()


@pytest.mark.parametrize(("reply", "status"), [((400, {"error": "Not now."}), 400), ((403, {}), 409),
                                               ((404, {}), 404), ((500, {}), 502), ((200, ["x"]), 502)])
def test_a_refused_tap_passes_the_sources_sentence_and_status_through(env, reply, status):
    env.do_reply = reply
    with pytest.raises(Refused) as e:
        tap(env)
    assert e.value.status == status
    if reply[0] == 400:
        assert e.value.message == "Not now."


def test_a_view_is_an_https_link_or_the_tail_of_its_text(env):
    env.view_reply = (200, {"url": "https://github.com/o/r/pull/9"})
    assert bi.view(env.host(), "thing", ITEM, "see") == {"url": "https://github.com/o/r/pull/9"}
    env.view_reply = (200, {"url": "http://example.com/x"})
    with pytest.raises(Refused) as e:
        bi.view(env.host(), "thing", ITEM, "see")
    assert e.value.status == 502
    env.view_reply = (200, {"text": "a" * 10 + "b" * bi.MAX_VIEW})
    assert bi.view(env.host(), "thing", ITEM, "see") == {"text": "b" * bi.MAX_VIEW}


def test_the_tap_routes_are_the_boards_and_the_tap_is_a_side_effect(env):
    env.do_reply = (200, CARD)
    h = env.host()
    assert board_routes.handle("POST", "/api/board/items/thing/it-1/do", "", {"action": "send"}, h) == (200, CARD)
    assert board_routes.handle("GET", "/api/board/items/thing/it-1/card", "", {}, h) == (200, CARD)
    assert ("POST", "/api/board/items/<kind>/<id>/do") in board_routes.SIDE_EFFECTS
    assert board_routes.handle("POST", "/api/board/dispatch", "", {}, h)[0] == 404


def test_the_source_needs_its_token_and_a_fresh_tap(env):
    item_block(env)
    assert src(env, "POST", "thing/it-1/sessions", {"role": "fixer"}, token="wrong")[0] == 401
    assert bi.source_handle("POST", "/api/items/thing/it-1/sessions", "", {}, f"Bearer {TOKEN}", "", env.host())[0] == 401
    assert src(env, "POST", "thing/it-1/sessions", {"role": "fixer"})[0] == 401      # never tapped
    env.do_reply = (200, CARD)
    tap(env)
    assert src(env, "POST", "thing/it-1/sessions", {"role": "fixer"})[0] == 200
    env.clock += bi.TAP_TTL_S + 1
    assert src(env, "GET", "thing/it-1/sessions/bs-000000000000")[0] == 401           # lapsed: only a tap renews it
    assert env.spawned and len(env.spawned) == 1


def test_a_session_is_reused_only_for_its_role_and_an_item_has_at_most_two(env):
    item_block(env)
    env.do_reply = (200, CARD)
    tap(env)
    s1, a = src(env, "POST", "thing/it-1/sessions", {"role": "fixer"})
    assert s1 == 200 and a["role"] == "fixer" and a["reused"] is False
    assert ("GET", "board/items/thing/it-1", "via=board&role=fixer") in env.source_log
    assert src(env, "POST", "thing/it-1/sessions", {"role": "fixer"})[1] == {**a, "reused": True, "state": "live"}
    s2, b = src(env, "POST", "thing/it-1/sessions", {"role": "flip"})
    assert s2 == 200 and b["binding"] != a["binding"]
    s3, c = src(env, "POST", "thing/it-1/sessions", {"role": "third"})
    assert s3 == 409 and len(env.spawned) == 2
    assert src(env, "POST", "thing/it-1/sessions", {"role": "Bad Role"})[0] == 400


def test_a_session_just_started_counts_before_its_pin_lands(env):
    item_block(env)
    env.do_reply = (200, CARD)
    tap(env)
    env.pin_on_spawn = False
    a = src(env, "POST", "thing/it-1/sessions", {"role": "fixer"})[1]
    again = src(env, "POST", "thing/it-1/sessions", {"role": "fixer"})[1]
    assert again["binding"] == a["binding"] and again["state"] == "starting" and len(env.spawned) == 1


def test_another_items_binding_is_not_reachable(env):
    item_block(env)
    item_block(env, "it-2")
    env.do_reply = (200, CARD)
    tap(env)
    tap(env, "it-2")
    b = src(env, "POST", "thing/it-2/sessions", {"role": "fixer"})[1]["binding"]
    for method, rest in [("GET", f"thing/it-1/sessions/{b}"), ("POST", f"thing/it-1/sessions/{b}/say"),
                         ("POST", f"thing/it-1/sessions/{b}/close")]:
        assert src(env, method, rest, {"text": "x"})[0] == 404
    assert env.sent == [] and env.closed == []


def test_where_named_with_an_item_answers_only_for_that_items_binding(env):
    journal_block(env)
    h = env.host()
    b = bs.start_item(h, "journal-entry", ENTRY, "app:entry-app")["binding"]
    path = f"/api/board/session/{b}/where"
    status, out = board_routes.handle("GET", path, f"kind=journal-entry&id={ENTRY}", {}, h)
    assert status == 200 and out["live"] is True
    assert board_routes.handle("GET", path, "kind=journal-entry&id=another", {}, h)[0] == 404
    assert board_routes.handle("GET", path, f"kind=thing&id={ENTRY}", {}, h)[0] == 404
    assert board_routes.handle("GET", path, "", {}, h)[0] == 200        # the card's Watch names no item


def test_status_names_the_sessions_and_the_guard_blocks_they_hit_since(env):
    item_block(env)
    env.do_reply = (200, CARD)
    tap(env)
    b = src(env, "POST", "thing/it-1/sessions", {"role": "fixer"})[1]["binding"]
    (env.tmp / "guards" / "2026-12.jsonl").write_text("\n".join(json.dumps(r) for r in [
        {"ts": "2026-12-07T10:00:00", "verdict": "block", "session_id": "sess-1", "tool": "Edit", "path": "tests/qe/x.py"},
        {"ts": "2026-12-07T11:00:00", "verdict": "block", "session_id": "sess-1", "tool": "Bash", "pattern": "git push"},
        {"ts": "2026-12-07T11:00:00", "verdict": "allow", "session_id": "sess-1"},
        {"ts": "2026-12-07T11:00:00", "verdict": "block", "session_id": "other"}]) + "\n")
    env.panes["%1"]["waiting"] = True
    env.waiting = "Run it? 1. Yes"
    st = src(env, "GET", f"thing/it-1/sessions/{b}", query="since=2026-12-07T10:30:00")[1]
    assert st["live"] and st["waiting"] and st["waiting_text"] == "Run it? 1. Yes" and st["session_ids"] == ["sess-1"]
    assert [r["tool"] for r in st["refusals"]] == ["Bash"]
    assert len(src(env, "GET", f"thing/it-1/sessions/{b}")[1]["refusals"]) == 2


def test_say_and_close_reach_the_session_and_a_closed_one_has_ended(env):
    item_block(env)
    env.do_reply = (200, CARD)
    tap(env)
    b = src(env, "POST", "thing/it-1/sessions", {"role": "fixer"})[1]["binding"]
    assert src(env, "POST", f"thing/it-1/sessions/{b}/say", {"text": "Go on."})[0] == 200
    assert env.sent[-1] == (1, "Go on.")
    assert src(env, "POST", f"thing/it-1/sessions/{b}/close")[0] == 200 and env.closed == [1]
    st = src(env, "GET", f"thing/it-1/sessions/{b}")[1]
    assert st["ended"] is True and st["live"] is False


def _git(*argv, cwd):
    subprocess.run(["git", *argv], cwd=cwd, check=True, capture_output=True)


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_a_worktree_dir_is_accepted_only_when_an_offered_checkout_registers_it(env, tmp_path):
    co = tmp_path / "co"
    co.mkdir()
    _git("init", "-q", "-b", "main", cwd=co)
    _git("-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "x", cwd=co)
    _git("remote", "add", "origin", "https://github.com/o/r.git", cwd=co)
    _git("worktree", "add", "-q", str(tmp_path / "wt"), "-b", "fix", cwd=co)
    (tmp_path / "loose").mkdir()
    h = env.host()
    h.offered_dirs = lambda: [str(co.resolve())]
    ok = {"item": {"kind": "thing", "id": ITEM}, "owner": {"scope": "main"}, "seed": "s",
          "dir": {"worktree_of": "o/r", "path": str(tmp_path / "wt")}}
    assert bs._resolve_dir(h, ok) == str((tmp_path / "wt").resolve())
    for d in [{"worktree_of": "o/r", "path": str(tmp_path / "loose")}, {"worktree_of": "o/other", "path": str(tmp_path / "wt")},
              {"worktree_of": "o/r"}]:
        with pytest.raises(Refused) as e:
            bs._resolve_dir(h, {**ok, "dir": d})
        assert e.value.status == 409


def test_the_hook_seeds_on_startup_and_clear_and_not_on_resume():
    src = (Path(__file__).resolve().parents[1] / "src/thalamus/harness/hooks/claude-code/session-start.sh").read_text()
    assert '[ "$source_kind" = "startup" ] || [ "$source_kind" = "clear" ]' in src and "board_binding" in src


def test_a_session_started_through_a_proxy_is_handed_the_consoles_own_socket(tmp_path, monkeypatch):
    """#516: behind a proxy the request's Host names the proxy's host, which a session on this
    host cannot reach; the session is handed the socket the console is bound to. The proxy's
    name is listed, as `--allow-host` would, or the console refuses the request (#133)."""
    import threading
    from http.client import HTTPConnection

    from thalamus_console import server

    handed: list[str] = []
    monkeypatch.setattr(server, "board_host", lambda cfg, url: handed.append(url) or url)
    monkeypatch.setattr(board_routes, "handle", lambda *a: (200, {}))
    httpd = server.ConsoleServer(("127.0.0.1", 0), server.Handler)
    httpd.config = server.Config(session="t", project_root=tmp_path,
                                 allowed_hosts=["console.example.net"])
    threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True).start()
    try:
        conn = HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=5)
        conn.request("POST", "/api/board/session", "{}",
                     {"Host": "console.example.net", "Content-Type": "application/json"})
        assert conn.getresponse().status == 200
        conn.close()
    finally:
        httpd.shutdown()
    assert handed == [f"http://127.0.0.1:{httpd.server_address[1]}"]


@pytest.mark.parametrize(("address", "url"), [
    (("127.0.0.1", 8378), "http://127.0.0.1:8378"),
    (("0.0.0.0", 8378), "http://127.0.0.1:8378"),
    (("192.0.2.10", 8378), "http://192.0.2.10:8378"),
    (("::1", 8378, 0, 0), "http://[::1]:8378"),
])
def test_own_url_reaches_the_bound_socket_from_this_host(address, url):
    from thalamus_console.server import own_url

    assert own_url(address) == url
