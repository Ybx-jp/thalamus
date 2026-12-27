"""The read view's call rows in plain words: the checks, the batch and retry, the cache.

The rules are the designer's (mockup "Console activity — the work line", v4, and the
call-description spec): a call that carries a description shows it as written; any
other call gets the tool's name, then an -ing phrase of at most 28 characters with no
code that does not repeat the name; a phrase that fails is asked for again once and
then shown anyway; until it arrives the row is the tool's name alone.
"""

from __future__ import annotations

import json
import time

from test_console_media import console, result, use, user  # noqa: F401

from thalamus_console import phrase as ph
from thalamus_console import server


def numbered(prompt: str) -> list[int]:
    return [int(line.split(".", 1)[0]) for line in prompt.splitlines()
            if line[:1].isdigit() and ". " in line]


def test_labels():
    assert ph.label("Bash") == "bash" and ph.label("WebFetch") == "web fetch"
    assert ph.label("SendMessage") == "send message" and ph.label("ToolSearch") == "tool search"
    assert ph.label("mcp__penpot__get_file") == "penpot"


def test_the_checks():
    assert ph.problem("running upload tests", "bash") is None
    assert "-ing" in ph.problem("ran the upload tests", "bash")
    assert "over 28" in ph.problem("running every upload test in the suite", "bash")
    assert "code" in ph.problem("running test_upload", "bash")
    assert "code" in ph.problem("reading upload.py", "read")
    assert "code" in ph.problem("running with --verbose", "bash")
    assert "repeats" in ph.problem("editing the upload code", "edit")
    assert "repeats" in ph.problem("writing tests for phrasing", "write")
    assert "repeats" in ph.problem("fetching the docs page", "web fetch")
    assert ph.problem("cutting names on bytes", "edit") is None


def test_a_failed_phrase_is_asked_again_with_its_reason_then_shown_anyway():
    prompts = []

    def model(prompt):
        prompts.append(prompt)
        if len(prompts) == 1:
            return '```json\n{"1": "running upload tests", "2": "editing the upload code"}\n```'
        return '{"1": "changing upload_name"}'

    p = ph.Phraser(runner=model)
    early = []
    out = p.phrase_batch([("Bash", "Bash $ pytest tests/test_upload.py"),
                          ("Edit", "Edit upload.py")],
                         passed=lambda found: early.append((len(prompts), found)))
    # The phrase that held is handed over before the retry is asked.
    assert early == [(1, {0: "running upload tests"})]
    assert len(prompts) == 2
    assert "repeats the tool's name, edit" in prompts[1]
    assert numbered(prompts[1].split(ph.RETRY)[1]) == [1]      # only the failed one
    # The second answer still carries code; it is shown, never dropped.
    assert out == ["running upload tests", "changing upload_name"]


def events_of(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_each_call_is_logged_from_queue_to_publish(tmp_path, monkeypatch):
    monkeypatch.delenv(ph.ENV, raising=False)
    replies = iter(['{"1": "editing the upload code", "2": "running upload tests"}',
                    '{"1": "cutting names on bytes"}'])
    log = tmp_path / "events.jsonl"
    p = ph.Phraser(runner=lambda prompt: next(replies), events=log)
    # Both queued before the worker starts, so they go in one batch.
    p.pending[ph.key_of("Edit upload.py")] = ("Edit", "Edit upload.py", time.time())
    p.want("Bash", "Bash $ pytest")
    assert wait_for(lambda: log.exists() and len(events_of(log)) == 2)
    edit, bash = events_of(log)
    assert (edit["event"], edit["tool"], edit["batch"]) == ("call", "Edit", 2)
    assert edit["retried"] and edit["reason"] == "it repeats the tool's name, edit"
    assert edit["passed"] and isinstance(edit["retry_s"], float)
    assert not bash["retried"] and bash["passed"] and "reason" not in bash
    for e in (edit, bash):
        assert e["queued"] <= e["started"] <= e["published"] <= e["ts"]
        assert isinstance(e["s"], float)
    # The phrase that held first is published before the retry is asked.
    assert bash["published"] <= edit["published"]


def test_a_retry_that_still_fails_is_logged_as_not_passed(tmp_path, monkeypatch):
    monkeypatch.delenv(ph.ENV, raising=False)
    replies = iter(['{"1": "editing the upload code"}', '{"1": "changing upload_name"}'])
    log = tmp_path / "events.jsonl"
    p = ph.Phraser(runner=lambda prompt: next(replies), events=log)
    p.want("Edit", "Edit upload.py")
    assert wait_for(lambda: log.exists() and log.read_text())
    (call,) = events_of(log)
    assert call["retried"] and not call["passed"] and call["published"]


def test_a_failed_retry_request_is_logged_and_the_first_answer_stands(tmp_path):
    def model(prompt):
        if ph.RETRY in prompt:
            raise RuntimeError("extraction timed out after 120s")
        return '{"1": "editing the upload code"}'

    log = tmp_path / "events.jsonl"
    out = ph.Phraser(runner=model, events=log).phrase_batch([("Edit", "Edit upload.py")])
    assert out == ["editing the upload code"]
    (error,) = events_of(log)
    assert (error["event"], error["stage"], error["size"]) == ("error", "retry", 1)
    assert "timed out" in error["error"]


def test_the_worker_logs_what_it_catches_and_stamps_each_phrase(tmp_path, monkeypatch):
    monkeypatch.delenv(ph.ENV, raising=False)
    log = tmp_path / "events.jsonl"

    def down(prompt):
        raise RuntimeError("claude not found")

    p = ph.Phraser(runner=down, events=log)
    p.want("Bash", "Bash $ ls")
    assert wait_for(lambda: log.exists() and log.read_text())
    (error,) = events_of(log)
    assert (error["event"], error["stage"], error["size"]) == ("error", "batch", 1)
    assert error["error"] == "RuntimeError: claude not found"

    store = tmp_path / "phrases.jsonl"
    p = ph.Phraser(store=store, runner=lambda prompt: '{"1": "listing the folder"}')
    p.want("Bash", "Bash $ ls")
    assert wait_for(lambda: p.lookup("Bash $ ls")[0])
    (row,) = events_of(store)
    assert row["p"] == "listing the folder" and isinstance(row["ts"], float)


def test_a_reply_missing_a_call_keeps_the_first_answer_absent():
    p = ph.Phraser(runner=lambda prompt: "not json")
    assert p.phrase_batch([("Bash", "Bash $ ls")]) == [None]


def wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_the_worker_batches_caches_and_persists(tmp_path, monkeypatch):
    monkeypatch.delenv(ph.ENV, raising=False)
    calls = []

    def model(prompt):
        calls.append(prompt)
        return json.dumps({str(n): "checking the notes" for n in numbered(prompt)})

    store = tmp_path / "phrases.jsonl"
    p = ph.Phraser(store=store, runner=model)
    p.want("Read", "Read a.md")
    p.want("Read", "Read a.md")            # queued once
    assert wait_for(lambda: p.lookup("Read a.md")[0] == "checking the notes")
    assert len(calls) == 1
    assert p.lookup("Read a.md")[1] == p.version
    again = ph.Phraser(store=store, runner=model)
    assert again.lookup("Read a.md")[0] == "checking the notes"
    again.want("Read", "Read a.md")         # cached: no second request
    time.sleep(0.05)
    assert len(calls) == 1


def test_an_unreachable_model_leaves_the_row_unphrased_and_cools_down(monkeypatch):
    monkeypatch.delenv(ph.ENV, raising=False)
    calls = []

    def down(prompt):
        calls.append(prompt)
        raise RuntimeError("claude not found")

    p = ph.Phraser(runner=down)
    p.want("Bash", "Bash $ ls")
    assert wait_for(lambda: calls and not p.pending)
    assert p.lookup("Bash $ ls") == (None, 0)
    p.want("Bash", "Bash $ ls")             # cooling: not asked again
    time.sleep(0.05)
    assert len(calls) == 1


def test_off_queues_nothing():
    p = ph.Phraser(runner=lambda prompt: "{}")
    p.want("Bash", "Bash $ ls")
    assert not p.pending


def test_a_phrase_reaches_a_call_far_back_in_the_feed(monkeypatch):
    monkeypatch.setenv(ph.ENV, "off")
    model = ph.Phraser(runner=lambda prompt: "{}")
    monkeypatch.setattr(server, "_PHRASER", model)
    held = [{"id": n, "kind": "tool", "name": "Bash", "summary": f"Bash $ {n}"}
            for n in range(1, server.PHRASE_SCAN + 51)]
    model.cache[ph.key_of("Bash $ 1")] = ("listing files", 3)
    assert server._phrase_items([], held, 2) == {1: "listing files"}
    assert server._phrase_items([], held, 3) == {}


def test_the_read_route_sends_the_name_alone_then_the_models_phrase(console, monkeypatch):  # noqa: F811
    monkeypatch.delenv(ph.ENV, raising=False)
    model = ph.Phraser(runner=lambda prompt: json.dumps(
        {str(n): "running the tests" for n in numbered(prompt)}))
    monkeypatch.setattr(server, "_PHRASER", model)
    console.append([user("go"), use("a", "Bash", command="pytest -q"), result("a", "ok")])
    _, _, raw = console.request("GET", "/api/read?index=0&since=0")
    read = json.loads(raw)
    (bash,) = [it for it in read["items"] if it.get("kind") == "tool"]
    assert bash["label"] == "bash"
    assert bash["phrase"] in ("", "running the tests")
    assert wait_for(lambda: model.lookup(bash["summary"])[0] == "running the tests")
    _, _, raw = console.request("GET", f"/api/read?index=0&since={read['seq']}"
                                       f"&pv={read['phrase_version']}")
    later = json.loads(raw)
    assert later["phrases"] == {str(bash["id"]): "running the tests"}
    _, _, raw = console.request("GET", f"/api/read?index=0&since={later['seq']}"
                                       f"&pv={later['phrase_version']}")
    assert json.loads(raw)["phrases"] == {}


def test_a_call_with_a_description_shows_it_verbatim_and_is_never_queued(console, monkeypatch):  # noqa: F811
    monkeypatch.delenv(ph.ENV, raising=False)
    asked = []
    model = ph.Phraser(runner=lambda prompt: asked.append(prompt) or "{}")
    monkeypatch.setattr(server, "_PHRASER", model)
    said = "Map roster windows to their tmux ids, then list every pane in the session"
    console.append([user("go"), use("a", "Bash", command="tmux ls", description=said),
                    result("a", "ok"),
                    use("b", "Agent", prompt="look", description="Survey the hooks")])
    # A Haiku phrase already cached for the same line does not stand in for it.
    line = next(it["summary"] for it in console_items(console) if it.get("name") == "Bash")
    model._publish([ph.key_of(line)], {0: "listing the sessions"})
    bash, agent = [it for it in console_items(console) if it.get("kind") == "tool"]
    assert (bash["label"], bash["phrase"]) == ("bash", said)
    assert (agent["label"], agent["phrase"]) == ("agent", "Survey the hooks")
    assert not model.pending
    time.sleep(0.05)
    assert asked == []


def console_items(rig):
    _, _, raw = rig.request("GET", "/api/read?index=0&since=0")
    return json.loads(raw)["items"]


def test_a_subagents_calls_are_never_queued(console, monkeypatch):  # noqa: F811
    monkeypatch.delenv(ph.ENV, raising=False)
    asked = []
    model = ph.Phraser(runner=lambda prompt: asked.append(prompt) or "{}")
    monkeypatch.setattr(server, "_PHRASER", model)
    console.append([user("go"), {**use("a", "Bash", command="ls"), "isSidechain": True},
                    {**result("a", "ok"), "isSidechain": True}])
    _, _, raw = console.request("GET", "/api/read?index=0&since=0")
    (bash,) = [it for it in json.loads(raw)["items"] if it.get("kind") == "tool"]
    assert bash["sidechain"] and bash["phrase"] == ""
    assert not model.pending
    time.sleep(0.05)
    assert asked == []
    # Control: the same call on the main thread is queued.
    console.append([use("b", "Bash", command="ls -la"), result("b", "ok")])
    console.request("GET", "/api/read?index=0&since=0")
    assert wait_for(lambda: asked)
