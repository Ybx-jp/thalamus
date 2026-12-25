"""The read view's work line: which calls a run holds and what its line says.

The rules are the designer's (mockup "Console activity — the work line"): a run is the
main thread's calls between two things the reader reads (prose, an operator turn, a
question); its line counts calls by kind, at most three kinds named and the rest as
"N more", failures as a word; thinking is listed but never counted. The server composes
all of it, so these are the tests of the words.
"""

from __future__ import annotations

import json

from test_console_media import console, feed_of, result, say, use, user  # noqa: F401

from thalamus_console import transcript as tr


def stamped(record: dict, ts: str) -> dict:
    return {**record, "timestamp": ts}


def think(text: str) -> dict:
    return {"type": "assistant", "message": {"content": [{"type": "thinking", "thinking": text}]}}


def calls_of(feed, rid):
    return [it["name"] for it in feed.runs[rid]["items"] if it["kind"] == "tool"]


def test_prose_and_turns_bound_a_run(tmp_path):
    feed = feed_of(tmp_path, [
        user("fix it"),
        use("a", "Read", file_path="x.py"), result("a", "ok"),
        use("b", "Grep", pattern="cut"), result("b", "ok"),
        say("Found it."),
        use("c", "Edit", file_path="x.py"), result("c", "ok"),
        user("and the tests"),
        use("d", "Bash", command="pytest"), result("d", "ok"),
    ])
    assert [calls_of(feed, r) for r in sorted(feed.runs)] == [["Read", "Grep"], ["Edit"], ["Bash"]]


def test_a_question_is_never_folded_and_ends_the_run(tmp_path):
    feed = feed_of(tmp_path, [
        user("go"),
        use("a", "Edit", file_path="x.py"), result("a", "ok"),
        use("q", "AskUserQuestion", questions=[{"question": "Both?", "options": [{"label": "yes"}]}]),
        result("q", "yes"),
        use("b", "Bash", command="pytest"), result("b", "ok"),
    ])
    question = next(it for it in feed.items if it.get("name") == "AskUserQuestion")
    assert "run" not in question
    assert [calls_of(feed, r) for r in sorted(feed.runs)] == [["Edit"], ["Bash"]]


def test_the_line_counts_kinds_names_three_and_says_failures_in_words(tmp_path):
    feed = feed_of(tmp_path, [
        user("go"),
        think("plan"),
        use("a", "Edit", file_path="x.py"), result("a", "ok"),
        use("b", "Edit", file_path="y.py"), result("b", "ok"),
        use("c", "Bash", command="pytest"), result("c", "1 failed", error=True),
        use("d", "Bash", command="pytest"), result("d", "ok"),
        use("e", "Read", file_path="z.py"), result("e", "ok"),
        use("f", "mcp__penpot__get_file", id="x"), result("f", "ok"),
        use("g", "WebSearch", query="x"), result("g", "ok"),
    ])
    (rid,) = feed.runs
    line = feed.run_line(rid)
    assert line["calls"] == 7                        # thinking is listed, not counted
    assert line["parts"] == [[2, "edits"], [2, "commands"], [1, "read"]]
    assert line["more"] == 2                         # penpot and the web call
    assert line["all_parts"] == [[2, "edits"], [2, "commands"], [1, "read"],
                                 [1, "penpot"], [1, "web call"]]
    assert line["failed"] == 1
    assert [it["kind"] for it in feed.runs[rid]["items"]][0] == "thinking"


def test_kind_words():
    assert tr.kind_word("Grep") == ("search", "searches")
    assert tr.kind_word("Glob") == ("search", "searches")
    assert tr.kind_word("WebFetch") == ("web call", "web calls")
    assert tr.kind_word("Agent") == ("agent", "agents")
    assert tr.kind_word("mcp__penpot__get_file") == ("penpot", "penpot")
    assert tr.kind_word("SendMessage") == ("send message", "send messages")
    assert tr.kind_word("ToolSearch") == ("tool search", "tool searches")


def test_times_bound_the_calls_and_an_open_call_leaves_the_end_open(tmp_path):
    feed = feed_of(tmp_path, [
        user("go"),
        stamped(use("a", "Edit", file_path="x.py"), "2026-11-29T10:00:00Z"),
        stamped(result("a", "ok"), "2026-11-29T10:00:02Z"),
        stamped(use("b", "Bash", command="pytest"), "2026-11-29T10:00:05Z"),
    ])
    (rid,) = feed.runs
    line = feed.run_line(rid)
    edit = next(it for it in feed.items if it.get("name") == "Edit")
    assert edit["end"] - edit["start"] == 2
    assert line["end"] is None and line["open"] == feed.runs[rid]["items"][-1]["id"]
    assert line["trailing"]
    feed.path.open("a").write(
        '{"type":"user","timestamp":"2026-11-29T10:01:00Z","message":{"content":'
        '[{"type":"tool_result","tool_use_id":"b","content":"ok"}]}}\n')
    feed.refresh()
    line = feed.run_line(rid)
    assert line["end"] - line["start"] == 60 and line["open"] is None


def test_a_calls_full_input_is_read_back_from_its_line(tmp_path):
    long = "uv run pytest " + "tests/x.py " * 40
    feed = feed_of(tmp_path, [
        user("go"),
        use("a", "Bash", command=long), result("a", "ok"),
        use("b", "Edit", file_path="x.py", old_string="a", new_string="b"), result("b", "ok"),
    ])
    bash, edit = [it for it in feed.items if it["kind"] == "tool"]
    assert feed.call_input(bash["id"]) == ("command", long)
    label, text = feed.call_input(edit["id"])
    assert label == "input" and '"new_string": "b"' in text


def test_the_read_route_sends_lines_and_the_body_route_the_input(console):  # noqa: F811
    import json as _json
    console.append([user("go"),
                    use("a", "Edit", file_path="x.py"), result("a", "ok"),
                    use("b", "Bash", command="pytest -q")])
    _, _, raw = console.request("GET", "/api/read?index=0&since=0")
    read = _json.loads(raw)
    (line,) = read["runs"]
    assert line["calls"] == 2 and line["parts"] == [[1, "edit"], [1, "command"]]
    # An open call on the trailing run is working, whatever the descriptor says.
    assert line["live"] and line["open"] is not None
    bash = next(it for it in read["items"] if it.get("name") == "Bash")
    _, _, raw = console.request("GET", f"/api/read/body?index=0&item={bash['id']}")
    body = _json.loads(raw)
    assert body["input_label"] == "command" and body["input"] == "pytest -q"


# ---- after you send (v5) ----

def qop(operation: str, ts: str, content: str | None = None, **extra) -> dict:
    rec = {"type": "queue-operation", "operation": operation, "timestamp": ts, **extra}
    if content is not None:
        rec["content"] = content
    return rec


def test_a_prompt_taken_at_once_is_never_queued(tmp_path):
    # Claude Code writes enqueue for every prompt; an idle session dequeues it at once.
    feed = feed_of(tmp_path, [qop("enqueue", "2026-11-29T10:00:00Z", "go"),
                              qop("dequeue", "2026-11-29T10:00:00Z"), user("go")])
    assert feed.queued == []


def test_a_prompt_sent_mid_turn_waits_then_goes_in_where_it_was_absorbed(tmp_path):
    feed = feed_of(tmp_path, [
        stamped(user("go"), "2026-11-29T10:00:00Z"),
        stamped(use("a", "Bash", command="pytest"), "2026-11-29T10:00:01Z"),
        qop("enqueue", "2026-11-29T10:00:05Z", "and the docs"),
    ])
    assert feed.queued == [{"text": "and the docs", "since": tr._epoch("2026-11-29T10:00:05Z")}]
    feed.path.open("a").write("\n".join(json.dumps(r) for r in [
        stamped(result("a", "ok"), "2026-11-29T10:00:09Z"),
        qop("remove", "2026-11-29T10:00:09.100Z", "and the docs", reason="absorbed_mid_turn"),
        {"type": "attachment", "timestamp": "2026-11-29T10:00:05Z",
         "attachment": {"type": "queued_command", "prompt": "and the docs",
                        "origin": {"kind": "human"}}},
        stamped(use("b", "Edit", file_path="d.md"), "2026-11-29T10:00:12Z"),
    ]) + "\n")
    feed.refresh()
    assert feed.queued == []
    # The run splits at the prompt; the new one counts from when it went in.
    first, second = sorted(feed.runs)
    assert calls_of(feed, first) == ["Bash"] and calls_of(feed, second) == ["Edit"]
    assert feed.run_line(second)["start"] == tr._epoch("2026-11-29T10:00:09.100Z")


def test_peer_and_task_prompts_are_mirrored_but_not_shown(tmp_path):
    feed = feed_of(tmp_path, [
        qop("enqueue", "2026-11-29T10:00:00Z", "<task-notification>\n<task-id>x</task-id>"),
        qop("enqueue", "2026-11-29T10:00:01Z", '<cross-session-message from="a">hi'),
        qop("enqueue", "2026-11-29T10:00:02Z", "mine"),
        qop("dequeue", "2026-11-29T10:00:03Z"),
    ])
    # The dequeue took the task notice, the oldest; the operator's is still waiting.
    assert [q["text"] for q in feed.queued] == ["mine"]
    feed.path.open("a").write(json.dumps(qop("popAll", "2026-11-29T10:00:04Z", "mine")) + "\n")
    feed.refresh()
    assert feed.queued == []


def test_a_run_counts_from_the_prompt_before_it(tmp_path):
    feed = feed_of(tmp_path, [
        stamped(user("go"), "2026-11-29T10:00:00Z"),
        stamped(use("a", "Read", file_path="x.py"), "2026-11-29T10:00:07Z"),
        stamped(result("a", "ok"), "2026-11-29T10:00:08Z"),
    ])
    (rid,) = feed.runs
    line = feed.run_line(rid)
    assert line["start"] == tr._epoch("2026-11-29T10:00:00Z")
    assert line["end"] - line["start"] == 8


def test_the_read_route_holds_the_place_after_a_prompt(console, monkeypatch):  # noqa: F811
    from thalamus_console import server
    monkeypatch.setattr(server, "_window_working", lambda window, session_id: True)
    console.append([stamped(user("go"), "2026-11-29T10:00:00Z")])
    _, _, raw = console.request("GET", "/api/read?index=0&since=0")
    read = json.loads(raw)
    (turn,) = read["items"]
    assert read["waiting"] == {"after": turn["id"], "start": tr._epoch("2026-11-29T10:00:00Z")}
    console.append([use("a", "Bash", command="ls")])
    _, _, raw = console.request("GET", "/api/read?index=0&since=0")
    assert json.loads(raw)["waiting"] is None      # the run's own line takes over


def _descriptor_says(monkeypatch, status):
    """A dispatch whose only live descriptor is the fixture session's, in `status`."""
    from thalamus_console import server

    class _Session:
        session_id, status_updated_at = "sid-1", 1_700_000_000_000

    _Session.status = status

    class _Dispatch:
        WAITING_STATUS, BUSY_STATUS = "waiting", "busy"
        SHELL_STATUS, IDLE_STATUS = "shell", "idle"
        DELIVERABLE_STATUSES = ("idle", "busy")

        class quick:
            @staticmethod
            def live_sessions(config_dir=None):
                return [_Session()]

    monkeypatch.setattr(server, "dispatch_module", lambda: _Dispatch)


def test_a_busy_session_is_working_in_the_read_view(console, monkeypatch):  # noqa: F811
    """The read route reads the session's own descriptor, keyed on the session id it
    resolved. A `list_windows` row carries no session id, so a lookup on the row alone
    read every session as unobserved and the line after a prompt never appeared."""
    console.append([stamped(user("go"), "2026-11-29T10:00:00Z")])
    _descriptor_says(monkeypatch, "busy")
    _, _, raw = console.request("GET", "/api/read?index=0&since=0")
    (turn,) = json.loads(raw)["items"]
    assert json.loads(raw)["waiting"] == {"after": turn["id"],
                                          "start": tr._epoch("2026-11-29T10:00:00Z")}
    # Control: the same session, idle, holds no line.
    _descriptor_says(monkeypatch, "idle")
    _, _, raw = console.request("GET", "/api/read?index=0&since=0")
    assert json.loads(raw)["waiting"] is None


def test_a_trailing_run_stays_live_between_calls_while_busy(console, monkeypatch):  # noqa: F811
    console.append([stamped(user("go"), "2026-11-29T10:00:00Z"),
                    use("a", "Bash", command="ls"), result("a", "ok")])
    _descriptor_says(monkeypatch, "busy")
    _, _, raw = console.request("GET", "/api/read?index=0&since=0")
    (run,) = json.loads(raw)["runs"]
    assert run["open"] is None and run["live"] is True
    _descriptor_says(monkeypatch, "idle")
    _, _, raw = console.request("GET", "/api/read?index=0&since=0")
    (run,) = json.loads(raw)["runs"]
    assert run["live"] is False


def test_the_read_route_names_the_one_live_run(console, monkeypatch):  # noqa: F811
    """A run the next items end is not resent, so the response names the run that may
    say "working" and the page closes any other it holds (#474)."""
    console.append([stamped(user("go"), "2026-11-29T10:00:00Z"),
                    use("a", "Bash", command="ls"), result("a", "ok")])
    _descriptor_says(monkeypatch, "busy")
    _, _, raw = console.request("GET", "/api/read?index=0&since=0")
    first = json.loads(raw)
    (run,) = first["runs"]
    assert first["live_run"] == run["id"]
    console.append([say("Done with that."), use("b", "Bash", command="pwd"), result("b", "ok")])
    _, _, raw = console.request("GET", f"/api/read?index=0&since={first['seq']}")
    later = json.loads(raw)
    assert later["live_run"] != run["id"]
    assert run["id"] not in [r["id"] for r in later["runs"]]   # why the page needs it
    assert later["epoch"] == first["epoch"]                   # one process, one numbering
