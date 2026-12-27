"""The read view's two alerts (designer, "Console activity — the work line", 14–16).

A call auto mode refused is read out of its error result as `blocked`, with the
category Claude Code names, and a call it gave no verdict on as `not_run`; neither is a
failure, and both leave their work line, which counts them apart. The prompt cache's
clock is read from the newest main-thread usage — expiry is that record's time plus the
lifetime it wrote with — and is served only once the turn is over, on the read route
and on every roster row. A turn whose call found the cache expired gets a notice
measured from its usage.
"""

from __future__ import annotations

import json

from test_console_media import console, feed_of, result, say, use, user, write  # noqa: F401
from test_console_work import _descriptor_says, stamped

from thalamus_console import prompt_cache as pc
from thalamus_console import server
from thalamus_console import transcript as tr

DENIED = ("Permission for this action was denied by the Claude Code auto mode classifier. "
          "Reason: [Git Destructive]. If you have other tasks that don't depend on this "
          "action, continue working on those. IMPORTANT: You *may* attempt to accomplish "
          "this action using other tools")
NO_VERDICT = ("The server-side auto mode classifier gave no verdict for Bash: another call "
              "in this response was changed after auto mode reviewed it. This is not a "
              "judgment that the action is unsafe.")


def spoke(ts: str, *, read: int = 0, made: int = 0, given: int = 2, h1: int = 0, m5: int = 0,
          mid: str = "", side: bool = False, model: str = "claude-opus") -> dict:
    """An assistant record with usage, as Claude Code writes one."""
    return {"type": "assistant", "timestamp": ts, "isSidechain": side,
            "message": {"id": mid or f"msg-{ts}", "model": model,
                        "content": [{"type": "text", "text": "ok"}],
                        "usage": {"input_tokens": given, "cache_read_input_tokens": read,
                                  "cache_creation_input_tokens": made,
                                  "cache_creation": {"ephemeral_1h_input_tokens": h1,
                                                     "ephemeral_5m_input_tokens": m5}}}}


def boundary(ts: str) -> dict:
    return {"type": "system", "subtype": "compact_boundary", "timestamp": ts,
            "compactMetadata": {"trigger": "auto", "preTokens": 400000}}


# ---- refused calls ----

def test_a_refusal_is_blocked_with_its_category_and_never_a_failure(tmp_path):
    feed = feed_of(tmp_path, [
        user("ship it"),
        use("a", "Edit", file_path="x.py"), result("a", "ok"),
        use("b", "Bash", command="git push --force origin fix:master"),
        result("b", DENIED, error=True),
        use("c", "Bash", command="ls"), result("c", "x.py"),
    ])
    blocked = next(it for it in feed.items if it.get("status") == "blocked")
    assert blocked["alert"] == {"word": "blocked", "tone": "warn",
                                "why": "auto mode refused it · Git Destructive",
                                "call": "git push --force origin fix:master"}
    # None of the harness's own words travel, not even on expand.
    assert blocked["result"] == "" and "IMPORTANT" not in json.dumps(tr.wire([blocked]))
    assert "run" not in blocked
    line = feed.run_line(blocked["out_of"])
    assert line["parts"] == [[1, "edit"], [1, "command"]] and line["calls"] == 2
    assert line["blocked"] == 1 and line["failed"] == 0 and line["not_run"] == 0


def test_no_verdict_is_not_run_and_not_a_refusal(tmp_path):
    feed = feed_of(tmp_path, [user("go"), use("a", "Bash", command="ls"),
                              result("a", NO_VERDICT, error=True)])
    (call,) = [it for it in feed.items if it["kind"] == "tool"]
    assert call["status"] == "not_run" and call["alert"]["word"] == "not run"
    assert call["alert"]["tone"] == "muted" and "not a refusal" in call["alert"]["why"]
    assert feed.run_line(call["out_of"])["not_run"] == 1


def test_only_an_error_result_that_opens_with_the_text_is_read_as_one(tmp_path):
    """Control: the same words in a successful result (a grep that found them) or
    quoted mid-error are an ordinary call."""
    feed = feed_of(tmp_path, [
        user("go"),
        use("a", "Bash", command="grep -r denied ."), result("a", DENIED),
        use("b", "Bash", command="false"), result("b", "exit 1\n" + DENIED, error=True),
    ])
    calls = [it for it in feed.items if it["kind"] == "tool"]
    assert [c["status"] for c in calls] == ["done", "error"]
    assert not any("alert" in c for c in calls)


def test_the_read_route_resends_the_line_a_refused_call_left(console, monkeypatch):  # noqa: F811
    console.append([stamped(user("go"), "2026-11-29T10:00:00Z"),
                    use("a", "Bash", command="ls"), result("a", "ok"),
                    use("b", "Bash", command="git push -f"), result("b", DENIED, error=True)])
    _descriptor_says(monkeypatch, "idle")
    _, _, raw = console.request("GET", "/api/read?index=0&since=0")
    read = json.loads(raw)
    blocked = next(it for it in read["items"] if it.get("alert"))
    (line,) = read["runs"]
    assert line["id"] == blocked["out_of"] and line["blocked"] == 1


# ---- the clock ----

def test_usage_reads_the_lifetime_the_call_wrote_with():
    assert pc.usage_of(spoke("2026-12-01T10:00:00Z", made=10, h1=10))["ttl"] == 3600
    assert pc.usage_of(spoke("2026-12-01T10:00:00Z", made=10, m5=10))["ttl"] == 300
    # Both: part of the context expires at five minutes, and the cost starts then.
    assert pc.usage_of(spoke("2026-12-01T10:00:00Z", made=20, h1=10, m5=10))["ttl"] == 300
    assert pc.usage_of(spoke("2026-12-01T10:00:00Z", read=50))["ttl"] is None
    u = pc.usage_of(spoke("2026-12-01T10:00:00Z", read=90000, made=4000, given=3, h1=4000))
    assert u["tokens"] == 94003 and u["fresh"] == 4003 and u["read"] == 90000


def test_no_call_no_usage():
    assert pc.usage_of(spoke("2026-12-01T10:00:00Z", given=0, model="<synthetic>")) is None
    assert pc.usage_of(spoke("2026-12-01T10:00:00Z", made=5, h1=5, side=True)) is None
    assert pc.usage_of(user("hi")) is None


def test_the_clock_is_the_newest_usage_plus_its_lifetime(tmp_path):
    log = tmp_path / "s.jsonl"
    write(log, [spoke("2026-12-01T10:00:00Z", read=1000, made=500, h1=500),
                spoke("2026-12-01T10:05:00Z", read=90000, made=4000, h1=4000),
                spoke("2026-12-01T10:06:00Z", made=9, h1=9, side=True)])
    clock = pc.CacheClock(log)
    clock.refresh()
    assert clock.state() == {"expires_at": pc._epoch("2026-12-01T11:05:00Z"), "ttl": 3600,
                             "tokens": 94002}
    # A pure cache read keeps the lifetime of the last call that wrote.
    write(log, [spoke("2026-12-01T10:30:00Z", read=94000)])
    clock.refresh()
    assert clock.state()["expires_at"] == pc._epoch("2026-12-01T11:30:00Z")


def test_a_compaction_stops_the_clock_until_the_next_call(tmp_path):
    """Measured: an idle compaction writes no usage, and the context it replaced is no
    longer the one a next message sends — so no clock until the next call."""
    log = tmp_path / "s.jsonl"
    write(log, [spoke("2026-12-01T10:00:00Z", read=400000, made=500, h1=500),
                boundary("2026-12-01T10:54:00Z")])
    clock = pc.CacheClock(log)
    clock.refresh()
    assert clock.state() is None
    write(log, [spoke("2026-12-01T12:00:00Z", read=30000, made=40000, h1=40000)])
    clock.refresh()
    assert clock.state()["tokens"] == 70002


def test_an_unchanged_file_is_not_read_again(tmp_path):
    log = tmp_path / "s.jsonl"
    write(log, [spoke("2026-12-01T10:00:00Z", made=500, h1=500)])
    clock = pc.CacheClock(log)
    clock.refresh()
    offset = clock.offset
    clock.refresh()
    assert clock.offset == offset and clock.state() is not None


# ---- the re-read notice (frame 15d) ----

def rereads(feed) -> list[str]:
    return [it["text"] for it in feed.items if it["kind"] == "notice" and it["word"] == "re-read"]


def test_a_turn_after_the_cache_expired_says_what_it_read_in_fresh(tmp_path):
    feed = feed_of(tmp_path, [
        user("go"), spoke("2026-12-01T10:00:00Z", read=90000, made=4000, h1=4000),
        user("back"), spoke("2026-12-01T11:30:00Z", read=29000, made=64000, h1=64000),
    ])
    assert rereads(feed) == ["the cache had expired, so this turn read 64k tokens in fresh"]


def test_no_reread_when_warm_compacted_or_mostly_read(tmp_path):
    for sub in ("c", "r"):
        (tmp_path / sub).mkdir()
    warm = feed_of(tmp_path, [
        user("go"), spoke("2026-12-01T10:00:00Z", read=90000, made=4000, h1=4000),
        user("back"), spoke("2026-12-01T10:50:00Z", read=0, made=94000, h1=94000)])
    assert rereads(warm) == []      # a miss inside the hour is not an expiry
    compacted = feed_of(tmp_path / "c", [
        user("go"), spoke("2026-12-01T10:00:00Z", read=90000, made=4000, h1=4000),
        boundary("2026-12-01T10:54:00Z"),
        user("back"), spoke("2026-12-01T12:00:00Z", read=0, made=40000, h1=40000)])
    assert rereads(compacted) == []
    read_back = feed_of(tmp_path / "r", [
        user("go"), spoke("2026-12-01T10:00:00Z", read=90000, made=4000, h1=4000),
        user("back"), spoke("2026-12-01T11:30:00Z", read=80000, made=14000, h1=14000)])
    assert rereads(read_back) == []


# ---- what the routes serve ----

def test_the_read_route_serves_the_clock_only_once_the_turn_is_over(console, monkeypatch):  # noqa: F811
    console.append([stamped(user("go"), "2026-12-01T10:00:00Z"),
                    spoke("2026-12-01T10:00:05Z", read=90000, made=4000, h1=4000)])
    _descriptor_says(monkeypatch, "idle")
    _, _, raw = console.request("GET", "/api/read?index=0&since=0")
    assert json.loads(raw)["cache"] == {"expires_at": pc._epoch("2026-12-01T11:00:05Z"),
                                        "ttl": 3600, "tokens": 94002}
    _descriptor_says(monkeypatch, "waiting")
    _, _, raw = console.request("GET", "/api/read?index=0&since=0")
    assert json.loads(raw)["cache"] is not None
    _descriptor_says(monkeypatch, "busy")
    _, _, raw = console.request("GET", "/api/read?index=0&since=0")
    assert json.loads(raw)["cache"] is None


def test_the_roster_serves_each_rows_clock(console, monkeypatch):  # noqa: F811
    console.append([stamped(user("go"), "2026-12-01T10:00:00Z"),
                    spoke("2026-12-01T10:00:05Z", read=90000, made=4000, h1=4000)])
    monkeypatch.setattr(server, "capture", lambda *a, **k: "")
    monkeypatch.setattr(server, "alternate_screens", lambda cfg: set())
    _descriptor_says(monkeypatch, "idle")
    _, _, raw = console.request("GET", "/api/panes")
    (w,) = json.loads(raw)["windows"]
    assert w["cache"]["tokens"] == 94002
    _descriptor_says(monkeypatch, "busy")
    _, _, raw = console.request("GET", "/api/panes")
    assert json.loads(raw)["windows"][0]["cache"] is None


def turn_end(at, agents=0):
    return {"type": "system", "subtype": "turn_duration", "durationMs": 9, "timestamp": at,
            **({"pendingBackgroundAgentCount": agents} if agents else {})}


def test_a_turn_that_ends_with_agents_out_waits_until_the_next_turn(tmp_path):
    log = tmp_path / "s.jsonl"
    clocks = pc.CacheClocks()
    write(log, [user("go"), spoke("2026-12-01T10:00:00Z", made=500, h1=500)])
    assert not clocks.waiting_on_agents(log)
    write(log, [turn_end("2026-12-01T10:00:01Z")])       # nothing left running
    assert not clocks.waiting_on_agents(log)
    write(log, [turn_end("2026-12-01T10:00:02Z", agents=1)])
    assert clocks.waiting_on_agents(log)
    write(log, [{"type": "queue-operation", "operation": "enqueue", "content": "x"},
                {**user("inside the agent"), "isSidechain": True}])
    assert clocks.waiting_on_agents(log)
    write(log, [user("<task-notification>")])            # the notice starts a turn
    assert not clocks.waiting_on_agents(log)
    assert not clocks.waiting_on_agents(None)


def test_both_routes_serve_the_clock_while_background_work_runs(console, monkeypatch):  # noqa: F811
    # Keyed by session id, which every test's console shares.
    monkeypatch.setattr(server, "_CACHE_PATHS", {})
    monkeypatch.setattr(server, "capture", lambda *a, **k: "")
    monkeypatch.setattr(server, "alternate_screens", lambda cfg: set())

    def served():
        _, _, panes = console.request("GET", "/api/panes")
        _, _, read = console.request("GET", "/api/read?index=0&since=0")
        (w,) = json.loads(panes)["windows"]
        return w["activity"], w["cache"] is not None, json.loads(read)["cache"] is not None

    console.append([stamped(user("go"), "2026-12-01T10:00:00Z"),
                    spoke("2026-12-01T10:00:05Z", read=90000, made=4000, h1=4000)])
    _descriptor_says(monkeypatch, "shell")
    assert served() == ("idle", True, True)
    _descriptor_says(monkeypatch, "busy")
    assert served() == ("busy", False, False)
    console.append([turn_end("2026-12-01T10:00:06Z", agents=1)])
    assert served() == ("busy", True, True)
    console.append([stamped(user("next"), "2026-12-01T10:01:00Z")])
    assert served() == ("busy", False, False)


def test_rows_that_never_show_a_clock():
    idle = {"observed": True, "blocked": False, "activity": "idle", "harness": "claude"}

    class _D:
        BUSY_STATUS = "busy"

    server_dispatch = server.dispatch_module
    try:
        server.dispatch_module = lambda: _D
        assert server._cache_shown(idle)
        assert server._cache_shown({**idle, "harness": ""})          # a pre-flag window
        assert server._cache_shown({**idle, "activity": "", "blocked": True})
        for off in ({"activity": "busy"}, {"shell": True}, {"dead": True},
                    {"harness": "codex"}, {"harness": "cursor"},
                    {"observed": False, "activity": ""}):
            assert not server._cache_shown({**idle, **off}), off
    finally:
        server.dispatch_module = server_dispatch
