"""The read view's call rows in plain words: the checks, the batch and retry, the cache.

The rules are the designer's (mockup "Console activity — the work line", v4): the
tool's name, then an -ing phrase of at most 28 characters with no code that does not
repeat the name; a phrase that fails is asked for again once and then shown anyway;
until it arrives the row says what its kind of call does.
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


def test_labels_and_kind_phrases():
    assert ph.label("Bash") == "bash" and ph.label("WebFetch") == "web fetch"
    assert ph.label("SendMessage") == "send message" and ph.label("ToolSearch") == "tool search"
    assert ph.label("mcp__penpot__get_file") == "penpot"
    assert ph.kind_phrase("Bash") == "running a command"
    assert ph.kind_phrase("Edit") == "changing a file"
    assert ph.kind_phrase("mcp__penpot__get_file") == "calling a tool"
    assert ph.kind_phrase("SendMessage") == "calling a tool"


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


def test_an_unreachable_model_leaves_the_kind_phrase_and_cools_down(monkeypatch):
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


def test_the_read_route_sends_kind_phrases_then_the_models(console, monkeypatch):  # noqa: F811
    monkeypatch.delenv(ph.ENV, raising=False)
    model = ph.Phraser(runner=lambda prompt: json.dumps(
        {str(n): "running the tests" for n in numbered(prompt)}))
    monkeypatch.setattr(server, "_PHRASER", model)
    console.append([user("go"), use("a", "Bash", command="pytest -q"), result("a", "ok")])
    _, _, raw = console.request("GET", "/api/read?index=0&since=0")
    read = json.loads(raw)
    (bash,) = [it for it in read["items"] if it.get("kind") == "tool"]
    assert bash["label"] == "bash"
    assert bash["phrase"] in ("running a command", "running the tests")
    assert wait_for(lambda: model.lookup(bash["summary"])[0] == "running the tests")
    _, _, raw = console.request("GET", f"/api/read?index=0&since={read['seq']}"
                                       f"&pv={read['phrase_version']}")
    later = json.loads(raw)
    assert later["phrases"] == {str(bash["id"]): "running the tests"}
    _, _, raw = console.request("GET", f"/api/read?index=0&since={later['seq']}"
                                       f"&pv={later['phrase_version']}")
    assert json.loads(raw)["phrases"] == {}
