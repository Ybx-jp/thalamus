"""The read view's work line: which calls a run holds and what its line says.

The rules are the designer's (mockup "Console activity — the work line"): a run is the
main thread's calls between two things the reader reads (prose, an operator turn, a
question); its line counts calls by kind, at most three kinds named and the rest as
"N more", failures as a word; thinking is listed but never counted. The server composes
all of it, so these are the tests of the words.
"""

from __future__ import annotations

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
    assert line["failed"] == 1
    assert [it["kind"] for it in feed.runs[rid]["items"]][0] == "thinking"


def test_kind_words():
    assert tr.kind_word("Grep") == ("search", "searches")
    assert tr.kind_word("Glob") == ("search", "searches")
    assert tr.kind_word("WebFetch") == ("web call", "web calls")
    assert tr.kind_word("Agent") == ("agent", "agents")
    assert tr.kind_word("mcp__penpot__get_file") == ("penpot", "penpot")
    assert tr.kind_word("SendMessage") == ("SendMessage", "SendMessage")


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
