"""
Board sessions and dispatch: a board item's pinned session, and a qe finding's lifecycle.

Interfaces: thalamus_console.board_sessions, board_dispatch and board_routes, over a fake Host.
Infrastructure: a temp board directory, a fake pin ledger and guard ledger, a scripted runner in
place of git/uv/gh; no tmux, no network, no model.
Scope: the contract in the board design — a binding is found again from its item through the pin
ledger; the session's tools validate against what an entry declared; `say` refuses a blocked
window; "fix ready" is reached only by measurement (check exit, every gate, the ownership diff,
the flip) and by no report; exactly one push per entry to needs_you; Stop closes the session and
keeps the worktree; Merge refuses a branch that moved.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from thalamus_console import board_dispatch as bd
from thalamus_console import board_routes
from thalamus_console import board_sessions as bs
from thalamus_console.board_sessions import Host, Refused

DECLARED = {"views": [{"id": "by-month", "label": "By month"}], "marks": [{"id": "2026-07", "label": "July · 18.4%"}]}
FIX = {"case": "ref_case", "check": ["check", "{case}"], "red_exit": 0, "fixed_exit": 2,
       "gates": [["gate", "a"], ["gate", "b"]], "base": "master", "issue": 7, "flip": "set fixed=True",
       "regression_pr": {"url": "https://github.com/o/r/pull/3", "state": "MERGED"}}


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
        self.pushes: list[dict] = []
        self.clock = 1_000_000.0
        self.items: dict[str, dict] = {}
        self.feed_items: dict[int, list[dict]] = {}
        self.source_log: list[tuple] = []
        self.n = 0

    def source(self, method, rest, body=None, query="", timeout=None):
        self.source_log.append((method, rest, query))
        if rest == "notifications/dispatch":
            self.pushes.append(body)
            return 200, {"ok": True}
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
            close=self.close, console_url="http://127.0.0.1:1", pins_path=self.pins, now=lambda: self.clock)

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
                                           "declared": DECLARED, "app": "career-journal"}


# ------------------------------------------------------------------ sessions


def test_start_seeds_and_is_found_again(env):
    journal_block(env)
    h = env.host()
    out = bs.start_item(h, "journal-entry", ENTRY, "app:career-journal")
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
    assert "flagged" in msg and calls[0][1] == "apps/career-journal/scratch" and calls[0][2] == 180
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


# ------------------------------------------------------------------ a chess game

GAME = "0f8c1a2e-5b7d-4c3e-9a1f-2d6b8e4a7c90"
START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


def chess_block(env, ident=GAME):
    env.items[f"chess-game/{ident}"] = {
        "item": {"kind": "chess-game", "id": ident}, "title": "Game review", "app": "chess-positions",
        "owner": {"scope": "main"}, "dir": {"path": str(env.tmp)}, "seed": "Move 23: Nf3 lost the exchange."}


@pytest.mark.parametrize("ident,ok", [
    (GAME, True), (GAME + "_0", True), (GAME + "_23", True), (GAME + "_999", True),
    (GAME + "_1000", False), (GAME + "_023", False), (GAME + "_", False), (GAME.upper(), False),
    ("../" + GAME, False), (GAME + "/x", False), ("12345678", False), (GAME + "_1_2", False)])
def test_a_chess_game_id_is_a_uuid_and_an_optional_ply(ident, ok):
    assert bool(bs.KIND_ID["chess-game"].match(ident)) is ok


def test_a_chess_game_session_is_seeded_from_the_source_and_is_per_id(env):
    chess_block(env)
    chess_block(env, GAME + "_23")
    h = env.host()
    a = bs.start_item(h, "chess-game", GAME, "app:chess-positions", scope="main")
    b = bs.start_item(h, "chess-game", GAME + "_23", "app:chess-positions", scope="main")
    assert a["binding"] != b["binding"]
    assert ("GET", f"board/items/chess-game/{GAME}", "via=app:chess-positions") in env.source_log
    seed = (bs.board_dir() / "seeds" / f"{a['binding']}.md").read_text()
    assert "chess coach" in seed and "board_draw" in seed and "Nf3 lost the exchange" in seed
    assert "board_point" not in seed
    assert env.spawned[0][3] == ""
    with pytest.raises(Refused):
        bs.start_item(h, "chess-game", GAME + "_1000", "board", scope="main")


def test_draw_events_reach_the_feed_marked_as_the_coach(env):
    chess_block(env)
    h = env.host()
    b = bs.start_item(h, "chess-game", GAME, "app:chess-positions", scope="main")["binding"]
    msg = bs.tool(h, b, "draw", {"position": {"ply": 23}, "play": ["f3d4", "e5d4"],
                                 "arrows": [{"from": "f3", "to": "d4", "role": "good"}],
                                 "squares": [{"square": "d4", "role": "idea"}], "clear": "all"})
    assert msg.startswith("Drawn")
    ev = bs.channel_read(b)[0]
    assert ev["type"] == "draw" and ev["by"] == "coach" and ev["play"] == ["f3d4", "e5d4"]
    item = bs.feed(h, b)["items"][0]
    assert item["role"] == "draw" and item["by"] == "coach" and item["position"] == {"ply": 23}
    assert item["arrows"] == [{"from": "f3", "to": "d4", "role": "good"}] and item["clear"] == "all"
    bs.tool(h, b, "draw", {"position": {"fen": START_FEN}})
    assert bs.channel_read(b)[1]["position"] == {"fen": START_FEN}


@pytest.mark.parametrize("bad", [
    {}, {"clear": "everything"}, {"position": {}}, {"position": {"fen": START_FEN, "ply": 1}},
    {"position": {"fen": START_FEN.replace(" w ", " x ")}}, {"position": {"fen": "x" * 101}},
    {"position": {"fen": START_FEN.replace("RNBQKBNR", "RNBKKBNR")}},
    {"position": {"ply": -1}}, {"position": {"ply": 1000}}, {"position": {"ply": True}}, {"position": {"ply": "3"}},
    {"play": []}, {"play": ["e2e2"]}, {"play": ["e2e9"]}, {"play": ["E2E4"]}, {"play": ["e7e8k"]}, {"play": ["0000"]},
    {"play": ["e2e4"] * 41}, {"play": "e2e4"}, {"play": [4]},
    {"arrows": []}, {"arrows": [{"from": "e2", "to": "e2", "role": "good"}]},
    {"arrows": [{"from": "e2", "to": "e4", "role": "red"}]}, {"arrows": [{"from": "e2", "to": "e4"}]},
    {"arrows": [{"from": "e2", "to": "e4", "role": "good", "x": 1}]}, {"arrows": [{"from": "i2", "to": "e4", "role": "good"}] },
    {"arrows": [{"from": "a1", "to": "h8", "role": "good"}] * 17}, {"arrows": ["e2e4"]},
    {"squares": []}, {"squares": [{"square": "d9", "role": "good"}]}, {"squares": [{"square": "d5", "role": "x"}]},
    {"squares": [{"square": "d5", "role": "good"}] * 17}, {"squares": [{"square": "d5", "role": "good", "y": 1}]},
    {"cursor": "x", "clear": "all"}])
def test_draw_refuses_a_malformed_command_and_writes_nothing(env, bad):
    chess_block(env)
    h = env.host()
    b = bs.start_item(h, "chess-game", GAME, "board", scope="main")["binding"]
    with pytest.raises(Refused) as e:
        bs.tool(h, b, "draw", bad)
    assert e.value.status == 400
    assert bs.channel_read(b) == []


def test_only_a_chess_game_session_may_draw(env):
    journal_block(env)
    h = env.host()
    b = bs.start_item(h, "journal-entry", ENTRY, "board")["binding"]
    with pytest.raises(Refused) as e:
        bs.tool(h, b, "draw", {"clear": "all"})
    assert e.value.status == 409
    assert bs.channel_read(b) == []
    assert board_routes.handle("POST", f"/api/board/session/{b}/tool/draw", "", {"clear": "all"}, h)[0] == 409


def test_the_draw_route_reaches_a_chess_session(env):
    chess_block(env)
    h = env.host()
    b = bs.start_item(h, "chess-game", GAME, "app:chess-positions", scope="main")["binding"]
    status, out = board_routes.handle("POST", f"/api/board/session/{b}/tool/draw", "", {"arrows": [
        {"from": "e2", "to": "e4", "role": "idea"}]}, h)
    assert status == 200 and out["result"].startswith("Drawn")


def test_a_chess_game_item_fills_the_openapi_enums():
    import json
    spec = json.loads((Path(bs.__file__).parent / "jobs_source.openapi.json").read_text())
    text = json.dumps(spec)
    assert text.count('"chess-game"') == 3


# ------------------------------------------------------------------ dispatch

FID = "f1"


class Script:
    """A scripted runner: (argv[0], argv[1]) -> (exit, output), with a record of what ran."""

    def __init__(self):
        self.rules: dict = {}
        self.ran: list = []
        self.head = "aaa"
        self.dirty = ""

    def __call__(self, argv, cwd, timeout=0):
        self.ran.append(list(argv))
        key = tuple(argv[:2])
        if argv[0] == "git":
            sub = argv[1]
            if sub == "rev-parse":
                return 0, (self.head if "HEAD" in argv and "FETCH_HEAD" not in argv else "base0") + "\n"
            if sub == "status":
                return 0, self.dirty
            if sub == "diff" and "--name-only" in argv:
                return 0, self.rules.get("names", "src/a.py\n")
            if sub == "diff" and "--numstat" in argv:
                return 0, "10\t2\tsrc/a.py\n8\t1\tsrc/b.py\n"
            return 0, ""
        if argv[0] == "gh":
            if argv[2] == "create":
                return 0, "https://github.com/o/r/pull/9\n"
            if argv[2] == "view":
                return 0, json.dumps({"state": self.rules.get("pr_state", "OPEN"),
                                      "mergeStateStatus": self.rules.get("merge_state", "CLEAN"),
                                      "statusCheckRollup": self.rules.get("rollup", [])})
            if argv[2] == "merge":
                return self.rules.get("gh_merge", (0, ""))
            return 0, ""
        return self.rules.get(key, (0, "")) if not callable(self.rules.get(key)) else self.rules[key]()


@pytest.fixture
def disp(env, monkeypatch, tmp_path):
    script = Script()
    monkeypatch.setattr(bd, "RUNNER", script)
    monkeypatch.setattr(bd.bs, "_resolve_dir", lambda host, block: str(tmp_path))
    (tmp_path / ".claude" / "worktrees").mkdir(parents=True)
    env.items[f"qe-finding/{FID}"] = {"item": {"kind": "qe-finding", "id": FID}, "title": "Refs check counts an outside file",
                                      "repo": "o/r", "owner": {"scope": "architect", "reason": "architect owns it"},
                                      "dir": {"repo": "o/r"}, "seed": "the finding", "fix": FIX}
    # the worktree the real git would have made
    monkeypatch.setattr(bd, "prepare_worktree", lambda checkout, fix, fid: (
        (tmp_path / ".claude" / "worktrees" / "fix-7-f1").mkdir(exist_ok=True) or
        {"path": str(tmp_path / ".claude" / "worktrees" / "fix-7-f1"), "branch": "fix/7-f1", "base_sha": "base0", "checkout": str(tmp_path)}))
    return env, script


def settle(env, h, rec_id=FID):
    return bd.get(rec_id)


def test_send_makes_a_working_record_with_a_kickoff_and_the_fix_seed(disp):
    env, _ = disp
    h = env.host()
    out = bd.send(h, FID)
    assert out["state"] == "working"
    scope, cwd, e, kick = env.spawned[0]
    assert scope == "architect" and cwd.endswith("fix-7-f1") and kick.startswith("Begin")
    seed = (bs.board_dir() / "seeds" / f"{out['binding']}.md").read_text()
    assert "Never push" in seed and "board_needs_you" in seed
    assert bd.get(FID)["state"] == "working"


def test_a_second_send_while_running_is_the_same_dispatch(disp):
    env, _ = disp
    h = env.host()
    bd.send(h, FID)
    assert bd.send(h, FID)["reused"] is True and len(env.spawned) == 1


def test_a_finding_with_no_test_cannot_be_sent(disp):
    env, _ = disp
    del env.items[f"qe-finding/{FID}"]["fix"]
    with pytest.raises(Refused) as e:
        bd.send(env.host(), FID)
    assert e.value.status == 409 and env.spawned == []


def test_the_transition_table_is_the_only_way_to_move(disp):
    env, _ = disp
    h = env.host()
    bd.send(h, FID)
    rec = bd.get(FID)
    with pytest.raises(Refused):
        bd.transition(h, rec, "done", "test")
    with pytest.raises(Refused):
        bd.transition(h, rec, "merging", "test")
    assert bd.get(FID)["state"] == "working"


def _quiet(env, pane="%1"):
    env.panes[pane]["working"] = False


def test_fix_ready_is_reached_only_by_measurement(disp):
    env, sc = disp
    h = env.host()
    bd.send(h, FID)
    sc.rules[("check", "ref_case")] = (0, "")           # baseline: red
    rec = bd.get(FID)
    sc.head = "base0"
    bd.tick(h, rec)                                       # baseline runs, no commits yet: nothing else
    assert rec["baseline"] == {"exit": 0} and rec["state"] == "working"
    # the fixer says it is done with a red test: still working, the fixer is told
    sc.head = "fix1"
    bd.tick(h, rec)
    assert rec["state"] == "working" and rec["attempts"] == 1 and "still red" in env.sent[-1][1]
    # now the test passes but a gate fails
    sc.head = "fix2"
    sc.rules[("check", "ref_case")] = (2, "")
    sc.rules[("gate", "b")] = (1, "boom")
    bd.tick(h, rec)
    assert rec["state"] == "working" and rec["attempts"] == 2 and "failed" in env.sent[-1][1]
    # everything green: the fixer is closed and the flip session starts; still not fix_ready
    sc.head = "fix3"
    sc.rules[("gate", "b")] = (0, "")
    bd.tick(h, rec)
    assert rec["state"] == "working" and rec["flip"]["state"] == "working" and 1 in env.closed
    assert env.spawned[-1][0] == "qe" and "worktree" in (bs.board_dir() / "seeds" / f"{rec['flip']['binding']}.md").read_text()
    assert rec["evidence"]["diff"] == {"files": 2, "added": 18, "removed": 3}
    # qe commits its flip (only tests/qe), the checks pass: fix_ready, with no push
    sc.head = "flip4"
    sc.rules["names"] = "tests/qe/cases/x.py\n"
    sc.rules[("check", "ref_case")] = (0, "")
    bd.tick(h, rec)
    assert rec["state"] == "fix_ready" and rec["head_sha"] == "flip4"
    assert env.pushes == []
    c = bd.card(h, rec)
    assert c["heading"] == "Fix ready to merge" and c["evidence"][1] == "All 2 gates pass"


def test_a_change_to_what_another_scope_owns_never_reaches_fix_ready(disp, tmp_path):
    env, sc = disp
    wt = tmp_path / ".claude" / "worktrees" / "fix-7-f1"
    (wt / "config").mkdir(parents=True)
    (wt / "config" / "ownership.json").write_text(json.dumps({"qe": {"glob": "*/tests/qe/*", "owner": "qe", "reason": "r"}}))
    h = env.host()
    bd.send(h, FID)
    rec = bd.get(FID)
    sc.rules[("check", "ref_case")] = (0, "")
    sc.head = "base0"
    bd.tick(h, rec)
    sc.head, sc.rules[("check", "ref_case")], sc.rules["names"] = "fix1", (2, ""), "tests/qe/cases/x.py\n"
    bd.tick(h, rec)
    assert rec["state"] == "needs_you" and rec["needs"]["kind"] == "refused" and rec["evidence"] is None


def test_exactly_one_push_per_needs_you_and_none_for_other_states(disp):
    env, sc = disp
    h = env.host()
    bd.send(h, FID)
    rec = bd.get(FID)
    assert env.pushes == []
    bd.tool(h, rec["binding"], "needs_you", {"kind": "decision", "headline": "The fix changes what the docs promise",
                                              "text": "Changing the docs is your call.", "actions": [{"label": "Change the docs", "say": "Go ahead."}]})
    assert len(env.pushes) == 1
    p = env.pushes[0]
    assert p["title"] == "r · architect needs you" and p["body"] == "The fix changes what the docs promise"
    rec = bd.get(FID)
    bd.tick_all(h)                                         # a retry tick posts nothing new once notified
    bd.tick_all(h)
    assert len(env.pushes) == 1
    c = bd.card(h, rec)
    assert c["needs"]["actions"][0] == {"id": "say:0", "label": "Change the docs"}
    bd.say(h, FID, "say:0")
    assert env.sent[-1][1] == "Go ahead." and bd.get(FID)["state"] == "working"
    assert len(env.pushes) == 1


def test_a_failed_push_is_retried_until_it_lands(disp):
    env, _ = disp
    h = env.host()
    bd.send(h, FID)
    real = env.source
    down = {"on": True}

    def flaky(method, rest, body=None, query="", timeout=None):
        if rest == "notifications/dispatch" and down["on"]:
            return 502, None
        return real(method, rest, body, query, timeout)
    h.source = flaky
    bd.tool(h, bd.get(FID)["binding"], "needs_you", {"kind": "stuck", "headline": "h", "text": "t"})
    assert env.pushes == [] and bd.get(FID)["needs"]["notified"] is False
    down["on"] = False
    bd.tick_all(h)
    assert len(env.pushes) == 1 and bd.get(FID)["needs"]["notified"] is True


def test_a_guard_block_is_needs_you_but_the_oracle_glob_is_not(disp, tmp_path):
    env, sc = disp
    wt = tmp_path / ".claude" / "worktrees" / "fix-7-f1"
    (wt / "config").mkdir(parents=True)
    (wt / "config" / "ownership.json").write_text(json.dumps({"qe": {"glob": "*/tests/qe/*", "owner": "qe", "reason": "r"}}))
    h = env.host()
    bd.send(h, FID)
    rec = bd.get(FID)
    sc.rules[("check", "ref_case")] = (0, "")
    row = {"ts": "2026-12-02T00:00:01Z", "session_id": "sess-1", "guard": "role-boundary", "verdict": "block",
           "tool": "Edit", "pattern": "*/tests/qe/*", "path": "tests/qe/x.py"}
    (tmp_path / "guards" / "2026-12.jsonl").write_text(json.dumps(row) + "\n")
    bd.tick(h, rec)
    assert rec["state"] == "working" and env.pushes == []
    row2 = {**row, "ts": "2026-12-02T00:00:09Z", "tool": "Bash", "pattern": "", "path": "rm -rf /"}
    (tmp_path / "guards" / "2026-12.jsonl").write_text(json.dumps(row) + "\n" + json.dumps(row2) + "\n")
    bd.tick(h, rec)
    assert rec["state"] == "needs_you" and rec["needs"]["kind"] == "refused" and len(env.pushes) == 1
    assert "Bash" in rec["needs"]["text"]


def test_waiting_in_a_prompt_over_90_seconds_is_needs_you(disp):
    env, sc = disp
    h = env.host()
    bd.send(h, FID)
    rec = bd.get(FID)
    sc.rules[("check", "ref_case")] = (0, "")
    h.waiting_text = lambda idx: "run `uv run pytest`"
    env.panes["%1"]["waiting"] = True
    bd.tick(h, rec)
    assert rec["state"] == "working"
    env.clock += 91
    bd.tick(h, rec)
    assert rec["state"] == "needs_you" and "uv run pytest" in rec["needs"]["text"]


def test_stop_closes_the_session_keeps_the_worktree_and_never_pushes(disp, tmp_path):
    env, _ = disp
    h = env.host()
    bd.send(h, FID)
    bd.stop(h, FID)
    rec = bd.get(FID)
    assert rec["state"] == "stopped" and env.closed == [1] and env.pushes == []
    assert Path(rec["worktree"]).exists()
    with pytest.raises(Refused):
        bd.stop(h, FID)
    assert bd.send(h, FID)["state"] == "working"           # Send again reuses the worktree
    assert len(env.spawned) == 2 and env.spawned[1][1] == env.spawned[0][1]


def _ready(env, sc):
    h = env.host()
    bd.send(h, FID)
    rec = bd.get(FID)
    rec["state"], rec["head_sha"] = "fix_ready", "flip4"
    rec["evidence"] = {"check": {}, "gates": [{}, {}], "diff": {"files": 1, "added": 1, "removed": 0}, "sha": "x"}
    bd._save(rec, h)
    return h, rec


def test_merge_refuses_a_branch_that_moved_and_sends_it_back_to_measurement(disp):
    env, sc = disp
    h, rec = _ready(env, sc)
    sc.head = "someone-else"
    with pytest.raises(Refused) as e:
        bd.merge(h, FID)
    assert e.value.status == 409 and bd.get(FID)["state"] == "working"
    assert not any(a[:2] == ["git", "push"] for a in sc.ran)


def test_merge_pushes_opens_the_pull_request_and_is_done_only_when_it_reads_merged(disp):
    env, sc = disp
    h, rec = _ready(env, sc)
    sc.head = "flip4"
    out = bd.merge(h, FID)
    assert out["state"] == "merging"
    assert ["git", "push", "origin", "fix/7-f1:fix/7-f1"] in sc.ran
    create = next(a for a in sc.ran if a[:3] == ["gh", "pr", "create"])
    assert "Fixes #7" in create[create.index("--body") + 1]
    assert not any(a[:3] == ["gh", "pr", "merge"] for a in sc.ran)      # GitHub refuses it while checks run
    bd.tick(h, bd.get(FID))
    assert bd.get(FID)["state"] == "merging"
    assert ["gh", "pr", "merge", "https://github.com/o/r/pull/9", "--merge"] in sc.ran
    assert not any("--auto" in a for a in sc.ran)
    sc.rules["pr_state"] = "MERGED"
    bd.tick(h, bd.get(FID))
    rec = bd.get(FID)
    assert rec["state"] == "done" and env.pushes == []
    assert bd.card(h, rec)["heading"] == "Merged · not deployed"
    with pytest.raises(Refused):
        bd.merge(h, FID)


def _merging(env, sc):
    h, _ = _ready(env, sc)
    sc.head = "flip4"
    bd.merge(h, FID)
    return h


def test_the_watcher_waits_while_checks_run_and_names_a_failed_one(disp):
    env, sc = disp
    h = _merging(env, sc)
    sc.rules["merge_state"] = "BLOCKED"
    sc.rules["rollup"] = [{"name": "verify", "status": "IN_PROGRESS", "conclusion": ""},
                          {"context": "legacy", "state": "SUCCESS"}]
    bd.tick(h, bd.get(FID))
    assert bd.get(FID)["state"] == "merging"
    assert not any(a[:3] == ["gh", "pr", "merge"] for a in sc.ran)
    sc.rules["rollup"] = [{"name": "verify", "status": "COMPLETED", "conclusion": "FAILURE"}]
    bd.tick(h, bd.get(FID))
    rec = bd.get(FID)
    assert rec["state"] == "needs_you" and rec["needs"]["kind"] == "checks" and "verify" in rec["needs"]["text"]


def test_the_pull_request_view_fits_the_runner_and_parses(disp):
    """The real runner keeps the last 4000 characters; a whole rollup outgrew that and every view failed."""
    env, sc = disp
    h = _merging(env, sc)
    bd.tick(h, bd.get(FID))
    sc.rules["merge_state"] = "BLOCKED"
    bd.tick(h, bd.get(FID))
    view = next(a for a in sc.ran if a[:3] == ["gh", "pr", "view"] and "statusCheckRollup" in a)
    assert "--jq" in view and "select(" in view[view.index("--jq") + 1]
    assert all("--jq" not in a for a in sc.ran if a[:3] == ["gh", "pr", "view"] and "statusCheckRollup" not in a)
    if shutil.which("jq"):
        rollup = [{"__typename": "CheckRun", "name": f"check-{i}", "status": "COMPLETED", "conclusion": "SUCCESS",
                   "detailsUrl": "https://github.com/o/r/actions/runs/1/job/" + "9" * 12, "workflowName": "w"}
                  for i in range(60)]
        rollup += [{"__typename": "CheckRun", "name": "verify", "status": "IN_PROGRESS", "conclusion": ""},
                   {"__typename": "StatusContext", "context": "ci/legacy", "state": "FAILURE"}]
        full = json.dumps({"state": "OPEN", "mergeStateStatus": "BLOCKED", "statusCheckRollup": rollup})
        assert len(full) > 4000
        out = subprocess.run(["jq", "-c", view[view.index("--jq") + 1]], input=full, capture_output=True,
                             text=True, check=True).stdout
        assert len(out) < 4000
        assert bd._checks(json.loads(out)) == (["verify"], ["ci/legacy"])


def test_a_blocked_pull_request_with_every_check_green_is_held(disp):
    env, sc = disp
    h = _merging(env, sc)
    sc.rules["merge_state"] = "BLOCKED"
    sc.rules["rollup"] = [{"name": "verify", "status": "COMPLETED", "conclusion": "SUCCESS"}]
    bd.tick(h, bd.get(FID))
    rec = bd.get(FID)
    assert rec["state"] == "needs_you" and rec["needs"]["headline"] == "GitHub is holding the merge"


def test_a_refused_merge_needs_you_and_clears_when_merged_by_hand(disp):
    env, sc = disp
    h = _merging(env, sc)
    sc.rules["gh_merge"] = (1, "the base branch policy prohibits the merge")
    bd.tick(h, bd.get(FID))
    rec = bd.get(FID)
    assert rec["state"] == "needs_you" and "policy" in rec["needs"]["text"]
    bd.tick_all(h)
    assert bd.get(FID)["state"] == "needs_you"
    sc.rules["pr_state"] = "MERGED"
    bd.tick_all(h)
    assert bd.get(FID)["state"] == "done"


def test_merge_in_any_state_but_fix_ready_is_refused(disp):
    env, sc = disp
    h = env.host()
    bd.send(h, FID)
    with pytest.raises(Refused):
        bd.merge(h, FID)


def test_the_tools_of_a_fixer_who_is_not_the_current_session_are_refused(disp):
    env, _ = disp
    h = env.host()
    b = bd.send(h, FID)["binding"]
    bd.stop(h, FID)
    bd.send(h, FID)
    with pytest.raises(Refused):
        bd.tool(h, b, "note", {"now": "x"})


def test_qe_pr_still_open_is_a_base_the_fix_branches_from(monkeypatch, tmp_path):
    ran = []

    def fake(argv, cwd, timeout=0):
        ran.append(argv)
        return 0, "sha123\n" if argv[1] == "rev-parse" else ""
    monkeypatch.setattr(bd, "RUNNER", fake)
    fix = {**FIX, "regression_pr": {"url": "https://github.com/o/r/pull/3", "state": "OPEN"}}
    (tmp_path / ".claude" / "worktrees").mkdir(parents=True)
    wt = bd.prepare_worktree(tmp_path, fix, "f1")
    assert ["git", "fetch", "origin", "pull/3/head"] in ran
    assert wt["base_sha"] == "sha123" and wt["branch"] == "fix/7-f1"
    with pytest.raises(Refused):
        bd.prepare_worktree(tmp_path, {**FIX, "regression_pr": None}, "f2")


# ------------------------------------------------------------------ routes


def test_routes_are_pure_and_report_refusals_as_statuses(disp):
    env, _ = disp
    h = env.host()
    assert board_routes.handle("GET", "/api/board/session", "kind=journal-entry&id=" + ENTRY, {}, h)[1]["binding"] is None
    assert board_routes.handle("POST", "/api/board/session", "", {"item": {"kind": "x", "id": "y"}}, h)[0] == 400
    assert board_routes.handle("POST", "/api/board/session", "", {"item": 3}, h)[0] == 400
    assert board_routes.handle("POST", "/api/board/session/bs-0123456789ab/say", "", {"text": "x"}, h)[0] == 404
    assert board_routes.handle("GET", "/api/board/nope", "", {}, h)[0] == 404
    st, body = board_routes.handle("POST", "/api/board/dispatch", "", {"finding": FID}, h)
    assert st == 200 and body["state"] == "working"
    st, body = board_routes.handle("GET", "/api/board/dispatch", f"ids={FID},../x", {}, h)
    assert st == 200 and list(body) == [FID]


def test_dispatch_without_ids_lists_every_card_in_a_dispatch_state_needs_you_first(disp):
    """The board passes these ids to the source, which serves each whatever the widget's cap."""
    env, _ = disp
    h = env.host()
    assert board_routes.handle("GET", "/api/board/dispatch", "", {}, h) == (200, {})
    bd.send(h, FID)
    other = bd.get(FID) | {"finding": {"id": "f2"}, "state": "needs_you",
                           "needs": {"headline": "architect needs you", "text": "t", "actions": []}}
    bs._write_json(bd._path("f2"), other)
    bs._write_json(bd._path("f3"), bd.get(FID) | {"finding": {"id": "f3"}, "state": "done"})
    st, body = board_routes.handle("GET", "/api/board/dispatch", "", {}, h)
    assert st == 200 and list(body) == ["f2", FID]                     # done is not a dispatch state
    assert body["f2"]["rank"] == 0 and body[FID]["rank"] == 1
    assert board_routes.handle("GET", "/api/board/dispatch", "ids=f3", {}, h)[1]["f3"]["rank"] is None


def test_a_need_that_changes_inside_one_episode_sends_no_second_push(disp):
    env, _ = disp
    h = env.host()
    b = bd.send(h, FID)["binding"]
    bd.tool(h, b, "needs_you", {"kind": "decision", "headline": "First", "text": "t"})
    assert len(env.pushes) == 1
    bd.tool(h, b, "needs_you", {"kind": "stuck", "headline": "Second", "text": "t2"})
    rec = bd.get(FID)
    assert len(env.pushes) == 1 and rec["needs"]["kind"] == "stuck" and rec["needs"]["headline"] == "Second"
    assert rec["needs"]["notified"] is True
    bd.tick_all(h)
    assert len(env.pushes) == 1
    bd.say(h, FID, "reply", "ok")                          # leaves needs_you
    bd.tool(h, b, "needs_you", {"kind": "decision", "headline": "Third", "text": "t3"})
    assert len(env.pushes) == 2                            # a new episode, a new push
    assert len({p["key"] for p in env.pushes}) == 2


def test_the_hook_seeds_on_startup_and_clear_and_not_on_resume():
    src = (Path(__file__).resolve().parents[1] / "src/thalamus/harness/hooks/claude-code/session-start.sh").read_text()
    assert '[ "$source_kind" = "startup" ] || [ "$source_kind" = "clear" ]' in src and "board_binding" in src


def test_the_waiting_clock_survives_a_reread_from_disk(disp):
    env, sc = disp
    h = env.host()
    bd.send(h, FID)
    sc.rules[("check", "ref_case")] = (0, "")
    h.waiting_text = lambda idx: "run it"
    env.panes["%1"]["waiting"] = True
    bd.tick_all(h)                                         # the watcher re-reads the record each tick
    assert bd.get(FID)["waiting_since"] is not None and bd.get(FID)["state"] == "working"
    env.clock += 91
    bd.tick_all(h)
    assert bd.get(FID)["state"] == "needs_you" and len(env.pushes) == 1
    # a window that stops waiting clears the clock
    env.panes["%1"]["waiting"] = False
    bd.say(h, FID, "reply", "ok")
    env.panes["%1"]["waiting"] = True
    bd.tick_all(h)
    env.panes["%1"]["waiting"] = False
    bd.tick_all(h)
    assert bd.get(FID)["waiting_since"] is None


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
