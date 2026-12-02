"""The read view's background strip: what a transcript shows launched and not yet ended.

Designer, Penpot "Console activity — the work line", frames 13–13c and "13 · Spec —
background". The record shapes are the ones read off this box's transcripts (Claude
Code 2.1.332): an Agent call's `async_launched` result, a Bash call's
`backgroundTaskId`, a Monitor's `taskId`, a TaskStop's `task_id`, a SendMessage's
`resumedAgentId`, and a `<task-notification>` first written as a queue `enqueue`.
"""

from __future__ import annotations

import json
from pathlib import Path

from test_console_media import console  # noqa: F401

from thalamus_console import transcript as tr
from thalamus_console.background import Background, counts_words


def at(sec: int) -> str:
    return f"2026-12-01T10:{sec // 60:02d}:{sec % 60:02d}.000Z"


def use(tid: str, tool: str, ts: int, **inp) -> dict:
    return {"type": "assistant", "timestamp": at(ts), "message": {"content": [
        {"type": "tool_use", "id": tid, "name": tool, "input": inp}]}}


def result(tid: str, launched: dict | None, ts: int, error: bool = False,
           text: str = "ok") -> dict:
    return {"type": "user", "timestamp": at(ts), "toolUseResult": launched,
            "message": {"content": [{"type": "tool_result", "tool_use_id": tid,
                                     "content": text, "is_error": error}]}}


def note(task: str, summary: str, status: str = "completed", event: str = "") -> str:
    return (f"<task-notification>\n<task-id>{task}</task-id>\n"
            + (f"<status>{status}</status>\n" if status else "")
            + f"<summary>{summary}</summary>\n"
            + (f"<event>{event}</event>\n" if event else "") + "</task-notification>")


def enqueue(text: str, ts: int) -> dict:
    return {"type": "queue-operation", "operation": "enqueue", "content": text,
            "timestamp": at(ts)}


def absorbed(text: str, ts: int) -> dict:
    return {"type": "attachment", "timestamp": at(ts), "attachment": {
        "type": "queued_command", "prompt": text, "origin": {"kind": "task-notification"}}}


def agent(tid: str, aid: str, ts: int, desc: str = "Survey the board widgets", **inp):
    return [use(tid, "Agent", ts, description=desc, prompt="p", **inp),
            result(tid, {"isAsync": True, "status": "async_launched", "agentId": aid,
                         "description": desc}, ts)]


def shell(tid: str, bid: str, ts: int, desc: str = "Run the sensorium-home suite"):
    return [use(tid, "Bash", ts, command="pytest -q", description=desc,
                run_in_background=True),
            result(tid, {"stdout": "", "backgroundTaskId": bid}, ts)]


def monitor(tid: str, mid: str, ts: int, desc: str = "PR #427 CI verdicts"):
    return [use(tid, "Monitor", ts, command="watch", description=desc),
            result(tid, {"taskId": mid, "timeoutMs": 400000, "persistent": False}, ts)]


def fed(records: list[dict]) -> Background:
    bg = Background()
    for r in records:
        bg.ingest(r, tr._epoch(r.get("timestamp") or ""))
    return bg


def ids(bg: Background) -> list[str]:
    return [r["id"] for r in bg.running()]


# ---- launch ----

def test_each_kind_is_listed_from_its_calls_result_with_its_own_description():
    bg = fed(agent("t1", "a1", 0, name="thalamus-qe") + shell("t2", "b1", 5)
             + monitor("t3", "m1", 9))
    rows = {r["id"]: r for r in bg.running()}
    assert (rows["a1"]["kind"], rows["a1"]["text"], rows["a1"]["name"]) == \
        ("agent", "Survey the board widgets", "thalamus-qe")
    assert (rows["b1"]["kind"], rows["b1"]["text"]) == ("shell", "Run the sensorium-home suite")
    assert (rows["m1"]["kind"], rows["m1"]["text"], rows["m1"]["last_event"]) == \
        ("monitor", "PR #427 CI verdicts", None)
    assert rows["b1"]["started"] == tr._epoch(at(5))
    assert "name" not in rows["b1"] and "sub" not in rows["a1"]


def test_an_agent_without_a_name_is_named_by_its_type_and_a_name_wins():
    bg = fed(agent("t1", "a1", 0, subagent_type="thalamus-qe")
             + agent("t2", "a2", 1, subagent_type="thalamus-qe", name="oracle")
             + agent("t3", "a3", 2))
    assert [r.get("name") for r in bg.running()] == ["thalamus-qe", "oracle", None]


def test_an_agent_that_ran_in_the_foreground_is_not_background_work():
    bg = fed([use("t1", "Agent", 0, description="d", prompt="p"),
              result("t1", {"status": "completed", "agentId": "a1"}, 3)])
    assert ids(bg) == []


def test_a_call_that_failed_launches_nothing():
    bg = fed([use("t1", "Bash", 0, command="x", run_in_background=True),
              result("t1", {"backgroundTaskId": "b1"}, 0, error=True)])
    assert ids(bg) == []


def test_a_shell_without_a_description_reads_as_its_command():
    bg = fed([use("t1", "Bash", 0, command="sleep  20\n&& echo", run_in_background=True),
              result("t1", {"backgroundTaskId": "b1"}, 0)])
    assert bg.running()[0]["text"] == "sleep 20 && echo"


def test_rows_are_agents_then_shells_then_monitors_oldest_first_within_a_kind():
    bg = fed(monitor("t1", "m1", 0) + shell("t2", "b2", 20) + shell("t3", "b1", 10)
             + agent("t4", "a2", 30) + agent("t5", "a1", 40))
    assert ids(bg) == ["a2", "a1", "b1", "b2", "m1"]


# ---- end ----

def test_a_notice_ends_its_task_where_the_queue_first_writes_it():
    bg = fed(shell("t1", "b1", 0) + shell("t2", "b2", 1)
             + [enqueue(note("b1", 'Background command "x" completed (exit code 0)'), 9)])
    assert ids(bg) == ["b2"]


def test_a_failed_or_killed_task_is_over_too():
    bg = fed(shell("t1", "b1", 0) + agent("t2", "a1", 0)
             + [enqueue(note("b1", 'Background command "x" failed with exit code 1',
                             status="failed"), 5),
                enqueue(note("a1", 'Agent "x" was stopped', status="killed"), 6)])
    assert ids(bg) == []


def test_a_notice_delivered_with_no_enqueue_before_it_still_ends_the_task():
    text = note("b1", 'Background command "x" completed (exit code 0)')
    bg = fed(shell("t1", "b1", 0) + [{"type": "user", "timestamp": at(9),
                                      "message": {"content": text}}])
    assert ids(bg) == []


def test_a_notice_is_applied_once_although_it_is_queued_and_then_delivered():
    # The agent finishes, is resumed before the queued notice is absorbed, and the
    # notice then lands: it is the old run's, not the resumed one's.
    old = note("a1", 'Agent "Survey" finished')
    bg = fed(agent("t1", "a1", 0) + [enqueue(old, 10)]
             + [use("t2", "SendMessage", 11, to="a1", message="more"),
                result("t2", {"success": True, "resumedAgentId": "a1"}, 11),
                absorbed(old, 12)])
    assert ids(bg) == ["a1"]
    assert bg.running()[0]["started"] == tr._epoch(at(11))


def test_a_resumed_agent_is_listed_again_until_its_next_notice():
    bg = fed(agent("t1", "a1", 0, name="qe") + [enqueue(note("a1", 'Agent "x" finished'), 5)])
    assert ids(bg) == []
    bg = fed(agent("t1", "a1", 0, name="qe") + [enqueue(note("a1", 'Agent "x" finished'), 5)]
             + [use("t2", "SendMessage", 8, to="a1", message="go on"),
                result("t2", {"success": True, "resumedAgentId": "a1"}, 8)])
    assert [(r["id"], r["name"]) for r in bg.running()] == [("a1", "qe")]


def test_a_message_queued_to_a_running_agent_does_not_relaunch_a_finished_one():
    bg = fed(agent("t1", "a1", 0) + [enqueue(note("a1", 'Agent "x" finished'), 5)]
             + [use("t2", "SendMessage", 8, to="a1", message="m"),
                result("t2", {"success": True, "message": "Message queued for delivery"}, 8)])
    assert ids(bg) == []


def test_a_task_stop_that_succeeded_ends_the_task_it_names_and_a_failed_one_does_not():
    bg = fed(shell("t1", "b1", 0) + shell("t2", "b2", 0)
             + [use("t3", "TaskStop", 4, task_id="b1"),
                result("t3", {"message": "Successfully stopped task: b1", "task_id": "b1",
                              "task_type": "local_bash"}, 4),
                use("t4", "TaskStop", 5, task_id="b2"),
                result("t4", {"message": "no such task"}, 5, error=True)])
    assert ids(bg) == ["b2"]


def test_a_monitors_events_move_its_last_event_and_its_end_or_expiry_ends_it():
    bg = fed(monitor("t1", "m1", 0) + monitor("t2", "m2", 0) + monitor("t3", "m3", 0)
             + [enqueue(note("m1", 'Monitor event: "w"', status="", event="pass: 3"), 30),
                enqueue(note("m2", 'Monitor "w" stream ended', event="pass: 28"), 40),
                enqueue(note("m3", 'Monitor event: "w"', status="",
                             event="[Monitor expired after 5m with no events delivered.]"),
                        50)])
    rows = bg.running()
    assert [(r["id"], r["last_event"]) for r in rows] == [("m1", tr._epoch(at(30)))]


def test_an_agent_waiting_on_its_own_background_work_is_still_out():
    waiting = note("a1", 'Agent "Survey" is waiting on its own background work')
    bg = fed(agent("t1", "a1", 0) + [enqueue(waiting, 5)])
    assert ids(bg) == ["a1"]
    bg = fed(agent("t1", "a1", 0) + [enqueue(waiting, 5),
                                     enqueue(note("a1", 'Agent "Survey" finished'), 9)])
    assert ids(bg) == []


def test_a_task_whose_end_is_written_before_its_launch_is_never_listed():
    end = enqueue(note("b1", 'Background command "x" completed (exit code 0)'), 1)
    bg = fed([use("t1", "Bash", 0, command="x", run_in_background=True), end,
              result("t1", {"backgroundTaskId": "b1"}, 1)])
    assert ids(bg) == []


def test_a_notice_for_a_task_never_seen_launching_changes_nothing():
    bg = fed(shell("t1", "b1", 0) + [enqueue(note("zz", 'Background command "x" completed'), 3)])
    assert ids(bg) == ["b1"]


# ---- the counts ----

def test_the_counts_are_plain_words_in_the_strips_order_with_empty_kinds_left_out():
    rows = [{"kind": k} for k in ("monitor", "shell", "agent", "shell", "shell", "agent")]
    assert counts_words(rows) == "2 agents · 3 shells · 1 monitor"
    assert counts_words([{"kind": "agent"}, {"kind": "monitor"}]) == "1 agent · 1 monitor"
    assert counts_words([]) == ""


# ---- through the feed ----

def write(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")


def test_the_feed_lists_the_whole_transcript_and_names_the_launching_item(tmp_path):
    log = tmp_path / "s.jsonl"
    write(log, shell("t1", "b1", 0) + [{"type": "assistant", "isSidechain": True,
                                        "timestamp": at(1), "message": {"content": [
                                            {"type": "tool_use", "id": "t9", "name": "Bash",
                                             "input": {"command": "x"}}]}},
                                       result("t9", {"backgroundTaskId": "b9"}, 1)])
    feed = tr.Feed(session_id="s", path=log, cwd=str(tmp_path))
    feed.refresh()
    rows = feed.background()
    # A subagent's call written into the main transcript is the subagent's own work.
    assert [r["id"] for r in rows] == ["b1"]
    call = next(it for it in feed.items if it.get("kind") == "tool" and not it["sidechain"])
    assert rows[0]["item"] == call["id"]


def test_an_agents_second_line_reads_its_own_transcript(tmp_path):
    log = tmp_path / "s.jsonl"
    write(log, agent("t1", "a1", 0) + agent("t2", "a2", 1) + agent("t3", "a3", 2))
    sub = tmp_path / "s" / "subagents"
    # a1 has two shells of its own still out; a2's newest call says what it does; a3
    # has written nothing yet.
    write(sub / "agent-a1.jsonl", [{**r, "isSidechain": True}
                                   for r in shell("u1", "c1", 3) + shell("u2", "c2", 4)])
    write(sub / "agent-a2.jsonl", [
        {**use("u3", "Read", 3, file_path="/x/board.js"), "isSidechain": True},
        {**use("u4", "Bash", 4, command="pytest", description="running the board tests"),
         "isSidechain": True}])
    feed = tr.Feed(session_id="s", path=log, cwd=str(tmp_path))
    feed.refresh()
    subs = {r["id"]: r.get("sub") for r in feed.background()}
    assert subs == {"a1": "waiting on 2 shells of its own",
                    "a2": "bash: running the board tests", "a3": None}
    # The tail picks up what the agent writes next, and a call with no description
    # and no cached phrase gives no second line: the tool's name alone says nothing.
    write(sub / "agent-a2.jsonl", [{**use("u5", "Grep", 9, pattern="x"), "isSidechain": True}])
    assert "sub" not in {r["id"]: r for r in feed.background()}["a2"]
    assert {r["id"]: r.get("sub") for r in feed.background(lambda s: "finding the cap")}[
        "a2"] == "grep: finding the cap"


# ---- the read route ----

def test_the_read_route_leaves_out_an_agent_a_dead_process_launched(
        console, monkeypatch):  # noqa: F811
    from thalamus_console import server
    console.append(shell("t1", "b1", 0) + agent("t0", "a0", 0) + agent("t3", "a1", 20)
                   + monitor("t2", "m1", 30))
    monkeypatch.setattr(server.transcript_module(), "pane_started_at",
                        lambda pid: tr._epoch(at(10)))
    read = json.loads(console.request("GET", "/api/read?index=0&since=0")[2])
    # The agent from before the process started is gone, counts included; a shell
    # from then stays until its own end record clears it.
    assert read["background_words"] == "1 agent · 1 shell · 1 monitor"
    rows = {r["id"]: r for r in read["background"]}
    assert set(rows) == {"a1", "b1", "m1"}
    item = next(it for it in read["items"] if it.get("name") == "Bash")
    assert rows["b1"]["item"] == item["id"]
