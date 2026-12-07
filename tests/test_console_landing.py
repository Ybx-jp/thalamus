"""A job branch in conflict, sent to the scope that owns it: board_dispatch's second kind.

Interfaces: thalamus_console.board_dispatch and board_routes over a fake Host whose jobs source
answers the landing endpoints a jobs source serves (the contract is jobs_source.openapi.json).
Infrastructure: a scripted command runner and a fake tmux; no git, no network.
Scope: the table the module's docstring holds for kind `job-branch`, one push per episode, and that
a qe finding's record is where it was.
"""

import pytest

from test_console_board import Fake, Script, env  # noqa: F401 (env is a fixture)
from thalamus_console import board_dispatch as bd
from thalamus_console import board_routes
from thalamus_console import board_sessions as bs
from thalamus_console.board_sessions import Refused

ID = "notes-repo--notes-refine"
CHECK = ["claims-ledger", "check"]


class Source(Fake):
    """The jobs source: items, landing status, prepare, accept, undo and release, scripted."""

    def __init__(self, tmp):
        super().__init__(tmp)
        self.state = "conflict"
        self.accept_state = "merged"
        self.on_main = False
        self.files = ["library.md"]
        self.undo_answer = {"ok": True, "revert": "rrr1234", "commits": 3}
        self.calls: list[tuple] = []
        self.listing = {"repos": []}

    def source(self, method, rest, body=None, query="", timeout=None):
        self.calls.append((method, rest, body, query))
        if rest == f"board/items/job-branch/{ID}":
            if self.state != "conflict":
                return 409, {"error": f"jobs/notes-refine is {self.state}; only a conflict is sent to a session"}
            return 200, {"item": {"kind": "job-branch", "id": ID}, "title": "jobs/notes-refine cannot merge into main",
                         "repo": "notes-repo", "owner": {"scope": "career", "reason": "the job names it"},
                         "dir": {"path": str(self.tmp)}, "seed": "the facts",
                         "brief": "Conflict resolution: work only in this worktree. Never check out or move the job branch.",
                         "kickoff": "Begin the board item in your context.", "tools": ["note", "needs_you"],
                         "plan": {"worktree": {"repo": str(self.tmp), "base_ref": "jobs/x", "branch_name": f"resolve/{ID}"},
                                  "prepare": f"landing/{ID}/prepare", "accept": f"landing/{ID}/accept",
                                  "release": f"landing/{ID}/release", "status": f"landing/{ID}",
                                  "checks": [CHECK], "land": "branch", "auto_land": True}}
        if rest == f"landing/{ID}/prepare":
            wt = self.tmp / "resolver"
            wt.mkdir(exist_ok=True)
            return 200, {"worktree": str(wt), "branch": f"resolve/{ID}", "expect_tip": "tip0", "main": "main0",
                         "repo": str(self.tmp), "reused": False}
        if rest == f"landing/{ID}/accept":
            if self.accept_state in ("merged", "waiting"):
                return 200, {"ok": self.accept_state == "merged", "state": self.accept_state, "branch": "jobs/notes-refine", "full": "ccc1234ccc", "commits": 3,
                             "accepted": {"state": self.accept_state, "merge": {"files": self.files if self.accept_state == "waiting" else []}}}
            return 200, {"ok": False, "state": self.accept_state, "branch": "jobs/notes-refine", "accepted": {"state": self.accept_state, "files": ["library.md"],
                                                                               "reason": "main moved and clashes with the resolution"}}
        if rest == f"landing/{ID}" and method == "GET":
            return 200, {"state": self.state, "files": self.files, "commit": {"sha": "ccc1234", "on_main": self.on_main,
                                                                              "undo": {"available": self.on_main, "reason": None, "commits": 3}}}
        if rest == f"landing/{ID}/release":
            return 200, {"ok": True}
        if rest == f"landing/{ID}/undo":
            return 200, self.undo_answer
        if rest == "landing":
            return 200, self.listing
        return super().source(method, rest, body=body, query=query, timeout=timeout)


@pytest.fixture
def jb(env, monkeypatch, tmp_path):  # noqa: F811
    src = Source(tmp_path)
    for k in ("board", "guards"):
        pass
    monkeypatch.setenv("THALAMUS_BOARD_DIR", str(tmp_path / "board"))
    script = Script()
    script.head = "tip0"                                         # the worktree still at the job branch tip
    script.rules[tuple(CHECK)] = (1, "FAIL a.md: stale\n")     # main's own check is red on one line
    monkeypatch.setattr(bd, "RUNNER", script)
    return src, script


def quiet(src, pane="%1"):
    src.panes[pane]["working"] = src.panes[pane]["waiting"] = False


def resolved(src, script, check=(0, "")):
    """The session has committed and gone idle; the check on the worktree answers `check`."""
    quiet(src)
    script.head = "resolved1"
    script.rules[tuple(CHECK)] = check
    if src.accept_state == "merged":
        src.state = "merged"             # what the source will say once it has taken the commit in


def test_send_refuses_a_branch_that_is_not_in_conflict_and_starts_nothing(jb):
    src, _ = jb
    src.state = "waiting"
    with pytest.raises(Refused) as e:
        bd.send(src.host(), ID, kind=bd.JB)
    assert e.value.status == 409 and src.spawned == []


def test_send_makes_a_working_record_in_the_resolver_worktree_under_its_own_path(jb, tmp_path):
    src, _ = jb
    out = bd.send(src.host(), ID, kind=bd.JB)
    assert out["state"] == "working"
    scope, cwd, _, kick = src.spawned[0]
    assert scope == "career" and cwd == str(tmp_path / "resolver") and kick.startswith("Begin")
    seed = (bs.board_dir() / "seeds" / f"{out['binding']}.md").read_text()
    assert "Conflict resolution" in seed and "never check out or move the job branch" in seed.replace("Never", "never")
    rec = bd.get(ID, bd.JB)
    assert rec["kind"] == "job-branch" and rec["state"] == "working" and rec["base_sha"] == "tip0"
    assert (bs.board_dir() / "dispatch" / "job-branch" / f"{ID}.json").exists()
    assert bd.get(ID) is None                                  # a qe finding's path is not touched
    assert bd.send(src.host(), ID, kind=bd.JB)["reused"] is True and len(src.spawned) == 1


def test_a_resolution_no_worse_than_main_is_taken_in_and_the_branch_merges(jb):
    src, script = jb
    h = src.host()
    bd.send(h, ID, kind=bd.JB)
    quiet(src)
    bd.tick(h, bd.get(ID, bd.JB))                               # the baseline: main's check fails on one line
    assert bd.get(ID, bd.JB)["baseline"]["results"][0]["fails"] == ["FAIL a.md: stale"]
    assert any(c[:2] == ["git", "worktree"] and "add" in c for c in script.ran)
    resolved(src, script, (1, "FAIL a.md: stale\n"))             # the same failure as main: no worse
    bd.tick(h, bd.get(ID, bd.JB))
    accept = next(c for c in src.calls if c[1] == f"landing/{ID}/accept")
    assert accept[2] == {"resolved": "resolved1", "expect_tip": "tip0"}
    rec = bd.get(ID, bd.JB)
    assert rec["state"] == "merging" and rec["merged"] == {"full": "ccc1234ccc", "sha": "ccc1234", "commits": 3}
    assert any(c[1] == f"landing/{ID}/release" for c in src.calls) and src.closed
    assert src.pushes == []
    src.on_main = True
    bd.tick(h, rec)
    rec = bd.get(ID, bd.JB)
    assert rec["state"] == "done"
    c = bd.card(h, rec)
    assert c["heading"] == "Merged · ccc1234" and c["actions"][0]["label"] == "Undo the merge (3 commits)" and c["rank"] == 2
    assert c["kind"] == "job-branch" and c["subject"]["branch"] == rec["branch"] and src.pushes == []


def test_a_new_failure_is_sent_back_and_three_tries_ask_the_operator_once(jb):
    src, script = jb
    h = src.host()
    bd.send(h, ID, kind=bd.JB)
    quiet(src)
    bd.tick(h, bd.get(ID, bd.JB))
    for i in range(3):
        resolved(src, script, (1, "FAIL a.md: stale\nFAIL b.md: new\n"))
        script.head = f"try{i}"
        bd.tick(h, bd.get(ID, bd.JB))
    rec = bd.get(ID, bd.JB)
    assert rec["state"] == "needs_you" and rec["needs"]["kind"] == "checks" and len(src.pushes) == 1
    assert "FAIL b.md: new" in src.sent[0][1] and not any(c[1] == f"landing/{ID}/accept" for c in src.calls)
    assert src.pushes[0]["key"].startswith(f"dispatch:job-branch:{ID}:")
    bd.tick_all(h)
    assert len(src.pushes) == 1


def test_a_check_that_passes_on_main_and_fails_on_the_resolution_is_refused(jb):
    src, script = jb
    script.rules[tuple(CHECK)] = (0, "")
    h = src.host()
    bd.send(h, ID, kind=bd.JB)
    quiet(src)
    bd.tick(h, bd.get(ID, bd.JB))
    resolved(src, script, (1, "FAIL c.md: broke\n"))
    bd.tick(h, bd.get(ID, bd.JB))
    assert bd.get(ID, bd.JB)["state"] == "working" and bd.get(ID, bd.JB)["attempts"] == 1


def test_a_branch_waiting_on_his_edits_is_muted_with_no_push_and_clears_by_itself(jb):
    src, script = jb
    src.accept_state = "waiting"
    h = src.host()
    bd.send(h, ID, kind=bd.JB)
    quiet(src)
    bd.tick(h, bd.get(ID, bd.JB))
    resolved(src, script)
    src.state = "waiting"
    bd.tick(h, bd.get(ID, bd.JB))
    rec = bd.get(ID, bd.JB)
    assert rec["state"] == "merging" and rec["merge_wait"] == {"files": ["library.md"]}
    c = bd.card(h, rec)
    assert c["heading"] == "Resolved · waiting for your edits to library.md" and c["tone"] == "muted"
    assert [a["id"] for a in c["actions"]] == ["merge_now", "stop"] and src.pushes == []
    bd.tick(h, bd.get(ID, bd.JB))
    assert bd.get(ID, bd.JB)["state"] == "merging" and src.pushes == []
    src.on_main = True
    bd.tick(h, bd.get(ID, bd.JB))
    assert bd.get(ID, bd.JB)["state"] == "done" and src.pushes == []


def test_accept_refused_twice_asks_the_operator_and_the_branch_stays_a_conflict(jb):
    src, script = jb
    src.accept_state = "moved"
    h = src.host()
    bd.send(h, ID, kind=bd.JB)
    quiet(src)
    bd.tick(h, bd.get(ID, bd.JB))
    resolved(src, script)
    bd.tick(h, bd.get(ID, bd.JB))
    assert bd.get(ID, bd.JB)["state"] == "working" and "git merge main" in src.sent[-1][1]
    script.head = "resolved2"
    bd.tick(h, bd.get(ID, bd.JB))
    rec = bd.get(ID, bd.JB)
    assert rec["state"] == "needs_you" and rec["needs"]["kind"] == "moved" and len(src.pushes) == 1


def test_a_branch_in_conflict_again_while_merging_is_one_push(jb):
    src, script = jb
    src.accept_state = "waiting"
    h = src.host()
    bd.send(h, ID, kind=bd.JB)
    quiet(src)
    bd.tick(h, bd.get(ID, bd.JB))
    resolved(src, script)
    src.state = "waiting"
    bd.tick(h, bd.get(ID, bd.JB))
    src.state = "conflict"
    bd.tick(h, bd.get(ID, bd.JB))
    bd.tick_all(h)
    assert bd.get(ID, bd.JB)["state"] == "needs_you" and len(src.pushes) == 1


def merged_dispatch(src, script):
    h = src.host()
    bd.send(h, ID, kind=bd.JB)
    quiet(src)
    bd.tick(h, bd.get(ID, bd.JB))
    resolved(src, script, (1, "FAIL a.md: stale\n"))
    src.on_main = True
    bd.tick(h, bd.get(ID, bd.JB))
    assert bd.get(ID, bd.JB)["state"] == "done"
    return h


def test_undo_reverts_and_records_it_and_a_refusal_is_data_that_leaves_the_card_done(jb):
    src, script = jb
    h = merged_dispatch(src, script)
    src.undo_answer = {"ok": False, "refused": "a later change touches the same lines in library.md", "commits": 3}
    out = bd.undo(h, ID)
    assert out == {"ok": False, "refused": "a later change touches the same lines in library.md", "commits": 3}
    assert bd.get(ID, bd.JB)["state"] == "done" and not bd.get(ID, bd.JB)["reverted"]
    src.undo_answer = {"ok": True, "revert": "rrr1234", "commits": 3}
    assert bd.undo(h, ID) == {"ok": True, "reverted": "rrr1234", "commits": 3}
    undone = next(c for c in src.calls if c[1] == f"landing/{ID}/undo")
    assert undone[2] == {"sha": "ccc1234ccc"}
    c = bd.card(h, bd.get(ID, bd.JB))
    assert c["heading"] == "Merge undone · rrr1234" and c["actions"] == [] and c["rank"] is None
    with pytest.raises(Refused):
        bd.undo(h, ID)


def test_a_new_conflict_of_a_merged_branch_is_a_new_episode(jb):
    src, script = jb
    h = merged_dispatch(src, script)
    first = bd.get(ID, bd.JB)["binding"]
    src.state, src.on_main = "conflict", False        # main moved on and the branch clashes with it again
    out = bd.send(h, ID, kind=bd.JB)
    rec = bd.get(ID, bd.JB)
    assert out["state"] == "working" and rec["binding"] != first and rec["merged"] is None and rec["baseline"] is None
    assert rec["version"] > 1


def test_stop_and_send_again(jb):
    src, _ = jb
    h = src.host()
    bd.send(h, ID, kind=bd.JB)
    bd.stop(h, ID, bd.JB)
    assert bd.get(ID, bd.JB)["state"] == "stopped"
    assert bd.send(h, ID, kind=bd.JB)["state"] == "working"


def test_a_conflict_nobody_sent_gets_one_push_per_episode_and_none_while_it_is_live(jb):
    src, _ = jb
    row = {"id": ID, "branch": "jobs/notes-refine", "repo": {"name": "notes-repo"}, "owner": "career",
           "state": "conflict", "files": ["library.md"], "needs_you": True, "episode": "abc1234"}
    src.listing = {"repos": [{"branches": [row, {**row, "id": "r--waiting", "state": "waiting"},
                                          {**row, "id": "r--quiet", "needs_you": False}]}]}
    h = src.host()
    bd.escalate(h)
    bd.escalate(h)                                             # the source dedups on the key; the console sends the same one
    keys = {p["key"] for p in src.pushes}
    assert keys == {f"landing:{ID}:abc1234"} and src.pushes[0]["scope"] == "career"
    src.pushes.clear()
    bd.send(h, ID, kind=bd.JB)
    bd.escalate(h)
    assert src.pushes == []


def test_the_routes_carry_the_kind(jb):
    src, _ = jb
    h = src.host()
    st, body = board_routes.handle("POST", "/api/board/dispatch", "", {"kind": "job-branch", "id": ID}, h)
    assert st == 200 and body["state"] == "working"
    st, body = board_routes.handle("GET", "/api/board/dispatch", "kind=job-branch", {}, h)
    assert st == 200 and list(body) == [ID] and body[ID]["kind"] == "job-branch"
    assert board_routes.handle("GET", "/api/board/dispatch", "", {}, h) == (200, {})     # a qe finding's list does not hold it
    st, body = board_routes.handle("POST", f"/api/board/dispatch/{ID}/merge", "", {"kind": "job-branch"}, h)
    assert st == 409
    st, _ = board_routes.handle("POST", f"/api/board/dispatch/{ID}/stop", "", {"kind": "job-branch"}, h)
    assert st == 200 and bd.get(ID, bd.JB)["state"] == "stopped"
    assert board_routes.handle("POST", "/api/board/dispatch", "", {"kind": "nope", "id": ID}, h)[0] == 400
    src.state = "waiting"
    assert board_routes.handle("POST", "/api/board/session", "", {"item": {"kind": "job-branch", "id": ID}}, h)[0] == 409


# ------------------------------------------------------------------ the contract

def test_what_the_fake_source_answers_is_what_the_spec_says_a_source_answers(jb):
    """The console and a source share no import graph: this fake and the source's own landing tests
    (which validate the real answers) meet at jobs_source.openapi.json."""
    import json
    from pathlib import Path

    from jsonschema import Draft202012Validator

    from thalamus_console import jobs_source
    spec = json.loads(Path(jobs_source.__file__).with_name("jobs_source.openapi.json").read_text())

    def check(schema, doc):
        errors = list(Draft202012Validator({**schema, "components": spec["components"]}).iter_errors(doc))
        assert not errors, errors[0].message

    src, _ = jb
    item = src.source("GET", f"board/items/job-branch/{ID}")[1]
    check({"$ref": "#/components/schemas/BoardItem"}, item)
    prep = src.source("POST", f"landing/{ID}/prepare")[1]
    check(spec["paths"]["/landing/{id}/prepare"]["post"]["responses"]["200"]["content"]["application/json"]["schema"], prep)
    acc = src.source("POST", f"landing/{ID}/accept")[1]
    check(spec["paths"]["/landing/{id}/accept"]["post"]["responses"]["200"]["content"]["application/json"]["schema"], acc)
    undo = src.source("POST", f"landing/{ID}/undo")[1]
    check(spec["paths"]["/landing/{id}/undo"]["post"]["responses"]["200"]["content"]["application/json"]["schema"], undo)
    plan = item["plan"]
    for key in ("prepare", "accept", "release", "status"):
        assert any(plan[key].replace(ID, "{id}") == p.lstrip("/") for p in spec["paths"]), key
