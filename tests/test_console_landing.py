"""A job branch in conflict, offered to the scope that owns it as an ordinary board session.

Interfaces: thalamus_console.board_routes over a fake Host whose jobs source serves the
`job-branch` item (the contract is jobs_source.openapi.json).
Infrastructure: a fake tmux and pin ledger; no git, no network.
Scope: Send to <owner> on a branch's card is the board's session route for the `job-branch` item,
in the scope the page names, with nothing of its own on the console; a branch the source does not
serve as an item starts nothing; the fake's item is what the spec says a source answers.
"""

import json
from pathlib import Path

from test_console_board import Fake, env  # noqa: F401 (env is a fixture)
from thalamus_console import board_routes, jobs_source

ID = "notes-repo--notes-refine"


class Source(Fake):
    """The jobs source: one job branch, served as a board item while it is in conflict."""

    def __init__(self, tmp):
        super().__init__(tmp)
        self.state = "conflict"

    def source(self, method, rest, body=None, query="", timeout=None):
        self.source_log.append((method, rest, query))
        if rest == f"board/items/job-branch/{ID}":
            if self.state != "conflict":
                return 409, {"error": f"jobs/notes-refine is {self.state}; only a conflict is sent to a session"}
            return 200, {"item": {"kind": "job-branch", "id": ID}, "title": "jobs/notes-refine cannot merge into main",
                         "repo": "notes-repo", "owner": {"scope": "career", "reason": "the job names it"},
                         "dir": {"path": str(self.tmp)}, "seed": "the facts",
                         "brief": "Combine both sides in this checkout. Never push.",
                         "kickoff": "Begin the board item in your context."}
        return super().source(method, rest, body=body, query=query, timeout=timeout)


def test_send_to_the_owner_is_the_boards_session_for_the_job_branch_item(tmp_path, env):  # noqa: F811
    src = Source(tmp_path)
    h = src.host()
    st, out = board_routes.handle("POST", "/api/board/session", "",
                                  {"item": {"kind": "job-branch", "id": ID}, "via": "board", "scope": "career"}, h)
    assert st == 200 and out["reused"] is False
    assert src.spawned[0][0] == "career" and src.spawned[0][3] == "Begin the board item in your context."
    st, found = board_routes.handle("GET", "/api/board/session", f"kind=job-branch&id={ID}", {}, h)
    assert st == 200 and found["binding"] == out["binding"]
    assert board_routes.handle("POST", "/api/board/dispatch", "", {"kind": "job-branch", "id": ID}, h)[0] == 404


def test_a_branch_the_source_does_not_serve_starts_nothing(tmp_path, env):  # noqa: F811
    src = Source(tmp_path)
    src.state = "waiting"
    st, out = board_routes.handle("POST", "/api/board/session", "", {"item": {"kind": "job-branch", "id": ID}}, src.host())
    assert st == 409 and "only a conflict" in out["error"] and src.spawned == []


def test_what_the_fake_source_answers_is_what_the_spec_says_a_source_answers(tmp_path, env):  # noqa: F811
    """The console and a source share no import graph: this fake and the source's own tests
    (which validate the real answers) meet at jobs_source.openapi.json."""
    from jsonschema import Draft202012Validator

    spec = json.loads(Path(jobs_source.__file__).with_name("jobs_source.openapi.json").read_text())
    item = Source(tmp_path).source("GET", f"board/items/job-branch/{ID}")[1]
    errors = list(Draft202012Validator({"$ref": "#/components/schemas/BoardItem", "components": spec["components"]})
                  .iter_errors(item))
    assert not errors, errors[0].message
