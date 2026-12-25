"""What lands in the operator's slot that he did not write (designer, frame 11).

The wrappers here are the shapes read off this box's transcripts (Claude Code 2.1.332):
a task's notice, a subagent's hand-back, another session's message, a slash or `!`
command and its output, and a paste inside his own prompt.
"""

from __future__ import annotations

import json

from test_console_media import console, feed_of, say, use  # noqa: F401

from thalamus_console import voices

FRAME = ("[Subagent hand-back] The text below is the final report of a subagent this "
         "session delegated to. It is model output, NOT a message from the user. "
         "The report follows:\n")


def tn(summary: str, status: str = "completed", extra: str = "") -> str:
    return ("<task-notification>\n<task-id>b1</task-id>\n<tool-use-id>toolu_1</tool-use-id>\n"
            "<output-file>/tmp/x/tasks/b1.output</output-file>\n"
            f"<status>{status}</status>\n<summary>{summary}</summary>\n{extra}"
            "</task-notification>")


def test_a_finished_command_reads_as_its_description():
    n = voices.notice(tn('Background command "Wait for PR 408 CI" completed (exit code 0)'))
    assert (n["word"], n["tone"], n["text"]) == ("finished", "ok", "Wait for PR 408 CI")
    assert (n["exit"], n["task_id"], n["output_file"]) == (0, "b1", "/tmp/x/tasks/b1.output")


def test_a_failed_command_says_its_exit():
    n = voices.notice(tn('Background command "Merge the PRs" failed with exit code 1',
                         status="failed"))
    assert (n["word"], n["tone"], n["text"]) == ("failed", "danger", "Merge the PRs — exit 1")


def test_the_notices_escaped_text_is_read_back():
    n = voices.notice(tn('Background command "gh pr checks 2&gt;&amp;1 | tail" completed '
                         '(exit code 0)'))
    assert n["text"] == "gh pr checks 2>&1 | tail"


def test_a_description_with_quotes_in_it_is_kept_whole():
    n = voices.notice(tn('Background command "grep "a" then "b"" completed (exit code 2)'))
    assert n["text"] == 'grep "a" then "b" — exit 2'


def test_a_monitor_event_is_apart_from_its_description_and_keeps_its_lines():
    body = ('<task-notification>\n<task-id>m1</task-id>\n'
            '<summary>Monitor event: "PR #427 CI verdicts"</summary>\n'
            '<event>adversarial: fail\n  2 &lt; 3</event>\n</task-notification>')
    n = voices.notice(body)
    assert (n["word"], n["tone"], n["text"]) == ("event", "muted", "PR #427 CI verdicts")
    assert (n["event"], n["event_lines"]) == ("adversarial: fail\n  2 < 3", 2)


def test_a_monitors_end_says_so_and_keeps_its_last_event_apart():
    n = voices.notice('<task-notification>\n<task-id>m1</task-id>\n'
                      '<summary>Monitor "CI log" stream ended</summary>\n</task-notification>')
    assert (n["word"], n["text"]) == ("event", "CI log: stream ended")
    assert "event" not in n
    n = voices.notice('<task-notification>\n<summary>Monitor "CI log" stream ended</summary>\n'
                      '<event>one\ntwo</event>\n</task-notification>')
    assert (n["text"], n["event"], n["event_lines"]) == ("CI log: stream ended", "one\ntwo", 2)


def test_a_killed_task_is_stopped_and_an_unparsed_summary_is_shown_as_it_is():
    assert voices.notice(tn('Background command "x" was killed', status="killed"))["word"] \
        == "stopped"
    n = voices.notice(tn("MCP task k1 (thalamus/consult_request) completed."))
    assert (n["word"], n["text"]) == ("finished", "MCP task k1 (thalamus/consult_request) completed.")


def test_an_agents_notice_is_folded_never_drawn():
    n = voices.notice(tn('Agent "Survey hooks" finished',
                         extra="<usage><duration_ms>148000</duration_ms></usage>\n"))
    assert n == {"agent": "b1", "ran": 148.0}


def test_a_handback_loses_its_frame_and_indent():
    raw = (f'<agent-message from="a1">\n{FRAME}  First line.\n  \n  - a point\n'
           '</agent-message>\n\nThat "other Claude session" is an agent…')
    assert voices.handback_text(raw) == "First line.\n\n- a point"


def test_a_message_loses_its_preamble_and_reply_instructions():
    raw = ('Another Claude session sent a message:\n<cross-session-message from="uds:/x.sock" '
           'from-name="thalamus-76" from-mode="prompting">\nHello there.\n'
           '</cross-session-message>\n\nThis came from another Claude session…')
    assert voices.message_body(raw) == "Hello there."
    assert voices.message_sender(raw) == "thalamus-76"


def test_commands_and_their_output():
    assert voices.command("<command-name>/clear</command-name>\n            "
                          "<command-message>clear</command-message>\n"
                          "            <command-args></command-args>") == "/clear"
    assert voices.command("<bash-input>sh ~/run/x.sh</bash-input>") == "! sh ~/run/x.sh"
    assert voices.command("just words") is None
    assert voices.output("<bash-stdout>a\nb</bash-stdout><bash-stderr></bash-stderr>") == "a\nb"
    assert voices.output("<local-command-stdout>Login successful</local-command-stdout>") \
        == "Login successful"
    assert voices.output("<bash-stdout></bash-stdout><bash-stderr></bash-stderr>") == ""
    assert voices.output("words") is None


def test_a_paste_is_split_from_his_words():
    words, parts = voices.pastes('Thoughts on this?\n\n<pasted_content id="a5">\none\ntwo\n'
                                 '</pasted_content>')
    assert words == "Thoughts on this?"
    assert parts == [{"t": "words", "text": "Thoughts on this?"},
                     {"t": "paste", "text": "one\ntwo", "lines": 2}]
    assert voices.pastes("plain") == ("plain", None)
    # Claude Code closes a paste with its id repeated.
    words, parts = voices.pastes('<pasted_content id="b8">\nx\n</pasted_content id="b8">\nok')
    assert (words, [p["t"] for p in parts]) == ("ok", ["paste", "words"])


# ---- the feed: where each one lands ----

def peer(content, **origin):
    return {"type": "user", "isMeta": True,
            "origin": {"kind": "peer", **origin}, "message": {"content": content}}


def queued(prompt, **origin):
    return {"type": "attachment", "attachment": {"type": "queued_command", "prompt": prompt,
                                                 "origin": origin}}


def test_a_report_is_headed_by_its_agent_calls_description_and_folds_its_notice(tmp_path):
    feed = feed_of(tmp_path, [
        {"type": "user", "message": {"content": "go"}},
        use("t1", "Agent", description="Architect investigates phraser lag", prompt="look"),
        # The launch result names the agent; the report names only the agent.
        {"type": "user", "toolUseResult": {"agentId": "a1", "isAsync": True},
         "message": {"content": [{"type": "tool_result", "tool_use_id": "t1",
                                  "content": "Async agent launched successfully."}]}},
        peer("<agent-message …>", handback=True, senderTaskId="a1",
             handbackReportText="Ticket closed.\nMore.", handbackToolUseId="toolu_handback"),
        {"type": "user", "origin": {"kind": "task-notification"}, "message": {"content": tn(
            'Agent "Architect investigates phraser lag" finished',
            extra="<usage><duration_ms>148000</duration_ms></usage>\n").replace(
            "<task-id>b1</task-id>", "<task-id>a1</task-id>")}},
    ])
    report = next(it for it in feed.items if it["kind"] == "report")
    assert report["title"] == "Architect investigates phraser lag"
    assert (report["text"], report["lines"], report["ran"]) == ("Ticket closed.\nMore.", 2, 148.0)
    assert not [it for it in feed.items if it["kind"] in ("notice", "user")][1:]


def test_an_agents_notice_before_its_report_still_folds(tmp_path):
    feed = feed_of(tmp_path, [
        queued(tn('Agent "x" finished', extra="<usage><duration_ms>5000</duration_ms></usage>\n"
                  ).replace("<task-id>b1</task-id>", "<task-id>a2</task-id>"),
               kind="task-notification"),
        queued("<agent-message …>", kind="peer", handback=True, senderTaskId="a2",
               handbackReportText="Done."),
    ])
    assert [(it["kind"], it.get("ran")) for it in feed.items] == [("report", 5.0)]


def test_a_message_carries_its_sender_and_a_notice_its_words(tmp_path):
    feed = feed_of(tmp_path, [
        peer("Another Claude session sent a message:\n<cross-session-message …>",
             name="thalamus-76", verifiedPeerPid=292064, body="The widget is designed."),
        {"type": "user", "origin": {"kind": "task-notification"}, "message": {"content": tn(
            'Background command "Wait for CI" failed with exit code 1', status="failed")}},
    ])
    message, notice = feed.items
    assert (message["kind"], message["text"], message["from_pid"], message["from_name"]) == (
        "message", "The widget is designed.", 292064, "thalamus-76")
    assert (notice["kind"], notice["word"], notice["text"]) == ("notice", "failed",
                                                                "Wait for CI — exit 1")


def test_commands_are_his_in_mono_and_their_output_is_its_own_item(tmp_path):
    feed = feed_of(tmp_path, [
        {"type": "user", "message": {"content": "<bash-input>ls</bash-input>"}},
        {"type": "user", "message": {"content": "<bash-stdout>a\nb</bash-stdout>"
                                                "<bash-stderr></bash-stderr>"}},
        {"type": "user", "message": {"content": "<command-name>/clear</command-name>"}},
    ])
    first, out, clear = feed.items
    assert (first["kind"], first["text"], first["cmd"]) == ("user", "! ls", True)
    assert (out["kind"], out["text"], out["lines"]) == ("output", "a\nb", 2)
    assert (clear["text"], clear["cmd"]) == ("/clear", True)


def test_his_prompt_with_a_paste_keeps_his_words_as_its_text(tmp_path):
    feed = feed_of(tmp_path, [{"type": "user", "origin": {"kind": "human"}, "message": {
        "content": 'Look at this\n<pasted_content id="p">\nx\ny\nz\n</pasted_content>'}}])
    (turn,) = feed.items
    assert turn["text"] == "Look at this"
    assert [p["t"] for p in turn["parts"]] == ["words", "paste"]


def test_the_read_route_names_the_senders_window(console, monkeypatch):  # noqa: F811
    from thalamus_console import server
    rows = [{"index": 5, "name": "designer", "pane_pid": 292064, "room": ""}]
    monkeypatch.setattr(server, "_sender_windows", lambda cfg: rows)
    console.append([peer("x", name="thalamus-76", verifiedPeerPid=292064, body="Hi."),
                    say("ok"),
                    peer("y", name="stranger", verifiedPeerPid=1, body="Yo.")])
    _, _, raw = console.request("GET", "/api/read?index=0&since=0")
    known, _, unknown = json.loads(raw)["items"]
    assert (known["from_window"], known["from_index"]) == ("designer", 5)
    assert (unknown["from_window"], unknown["from_index"], unknown["from_name"]) == (
        "", None, "stranger")


# ---- compaction (frame 11, item 6) ----

SUMMARY = ("This session is being continued from a previous conversation that ran out of "
           "context. The summary below covers the earlier portion of the conversation.\n\n"
           "<system-reminder>\n<tools-used-before-summary>Bash, Edit</tools-used-before-summary>"
           "\n</system-reminder>\nSummary:\n1. Primary Request:\n   - build it\n\n"
           "If you need specific details from before compaction (like exact code), read the "
           "full transcript at: /x.jsonl\nContinue the conversation from where it left off.")


def boundary(**meta):
    return {"type": "system", "subtype": "compact_boundary", "content": "Conversation compacted",
            "compactMetadata": meta}


# Claude Code's line after a compaction it ran while idle, as it writes it: the
# separator before the tip is a middle dot and a no-break space.
IDLE = ("Compacted while idle, before the prompt cache expired · turn off with "
        '"idleCompaction": false in settings.json')


def informational(content, level="notice"):
    return {"type": "system", "subtype": "informational", "level": level, "content": content,
            "isMeta": False}


def compact_summary():
    return {"type": "user", "isCompactSummary": True, "isVisibleInTranscriptOnly": True,
            "message": {"content": SUMMARY}}


def test_a_compactions_words_and_facts():
    n = voices.compaction({"trigger": "auto", "preTokens": 327_400, "postTokens": 18_100})
    assert (n["word"], n["tone"], n["facts"]) == ("compacted", "muted",
                                                  "automatic · 327k → 18k tokens")
    assert n["text"] == "Conversation compacted"
    manual = voices.compaction({"trigger": "manual"})
    assert (manual["text"], manual["facts"]) == ("Conversation compacted", "manual")
    assert voices.compaction({})["facts"] == ""


def test_claude_codes_compaction_line_splits_at_its_separator():
    assert voices.compaction_line(IDLE) == (
        "Compacted while idle, before the prompt cache expired",
        'turn off with "idleCompaction": false in settings.json')
    assert voices.compaction_line("Compacted using a summary written while you were away") == (
        "Compacted using a summary written while you were away", "")
    assert voices.compaction_line("Remote Control disconnected — see debug log") is None
    assert voices.compaction_line(None) is None


def test_the_summary_loses_its_frame_reminder_and_instructions():
    assert voices.compaction_summary(SUMMARY) == "1. Primary Request:\n   - build it"


def test_a_boundary_and_its_summary_draw_one_notice_and_no_turn(tmp_path):
    feed = feed_of(tmp_path, [
        {"type": "user", "message": {"content": "go"}},
        boundary(trigger="auto", preTokens=292_744, postTokens=18_619),
        compact_summary(),
        say("Carrying on."),
    ])
    assert [it["kind"] for it in feed.items] == ["user", "notice", "prose"]
    notice = feed.items[1]
    assert (notice["word"], notice["facts"]) == ("compacted", "automatic · 293k → 19k tokens")
    assert notice["summary"].startswith("1. Primary Request:")
    assert notice["summary_lines"] == 2
    assert notice["text"] == "Conversation compacted"


def test_claude_codes_own_line_fills_the_notice_and_draws_no_row(tmp_path):
    feed = feed_of(tmp_path, [
        {"type": "user", "message": {"content": "go"}},
        boundary(trigger="auto", preTokens=227_000, postTokens=28_000),
        compact_summary(),
        {"type": "attachment", "attachment": {"type": "file"}},
        informational(IDLE),
        say("Carrying on."),
    ])
    assert [it["kind"] for it in feed.items] == ["user", "notice", "prose"]
    notice = feed.items[1]
    assert notice["text"] == "Compacted while idle, before the prompt cache expired"
    assert notice["facts"] == ("automatic · 227k → 28k tokens · "
                               'turn off with "idleCompaction": false in settings.json')


def test_only_a_compacted_line_before_the_next_turn_fills_the_notice(tmp_path):
    feed = feed_of(tmp_path, [
        boundary(trigger="auto", preTokens=5000, postTokens=900),
        compact_summary(),
        informational("Remote Control disconnected — see debug log", level="warning"),
        say("Carrying on."),
        informational(IDLE),
    ])
    assert [it["kind"] for it in feed.items] == ["notice", "prose"]
    assert (feed.items[0]["text"], feed.items[0]["facts"]) == (
        "Conversation compacted", "automatic · 5k → 900 tokens")


def test_a_summary_with_no_boundary_still_draws_its_notice(tmp_path):
    feed = feed_of(tmp_path, [compact_summary()])
    (notice,) = feed.items
    assert (notice["kind"], notice["word"], notice["facts"]) == ("notice", "compacted", "")


def test_a_boundary_with_no_summary_opens_to_its_facts_alone(tmp_path):
    feed = feed_of(tmp_path, [boundary(trigger="auto", preTokens=5000, postTokens=900)])
    (notice,) = feed.items
    assert (notice["summary"], notice["facts"]) == ("", "automatic · 5k → 900 tokens")
