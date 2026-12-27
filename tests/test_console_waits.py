"""Telling the operator's devices that a session waits: `thalamus_console.waits`, the
choice of kinds in `notify`, and how a page reports what is in view.

Interfaces: `Waits.check` and `Waits.viewing` over a real state directory with a clock the
test moves; the routes over a real socket. Infrastructure: `notify._post` is stood in, so
what is counted is what would have left for a push service. No tmux, no browser.
"""

import json
import threading
from http.client import HTTPConnection

import pytest

pytest.importorskip("cryptography")

from test_console_notify import Browser  # noqa: E402

from thalamus_console import notify, server, waits  # noqa: E402
from thalamus_console.server import Config, ConsoleServer, Handler  # noqa: E402

SID = "3f2a9c1e-7b4d-4e8a-9c2f-0a1b2c3d4e5f"


class Box:
    """A console's state directory, one phone turned on at 1000, and a clock."""

    def __init__(self, tmp_path, monkeypatch):
        self.dir, self.t, self.rows, self.sent, self.status = tmp_path, 1000.0, [], [], 201
        self.asked = 0
        self.phone = Browser()
        monkeypatch.setattr(notify.time, "time", lambda: self.t)
        monkeypatch.setattr(notify, "_post", self._post)
        notify.turn_on(tmp_path, self.phone.subscription(), "Phone")
        self.start()

    def start(self):
        self.waits = waits.Waits(self.dir, self._list, now=lambda: self.t)

    def _list(self):
        self.asked += 1
        return self.rows

    def _post(self, endpoint, body, headers):
        self.sent.append((endpoint, body))
        return self.status(endpoint) if callable(self.status) else self.status

    def blocked(self, since, sid=SID, **over):
        return {"session_id": sid, "name": "architect", "project": "thalamus",
                "blocked": True, "blocked_since": since, **over}

    def at(self, t, viewing=None, idle=0):
        """The check at `t`, after a page's report when `viewing` names a session."""
        self.t = t
        if viewing:
            self.waits.viewing(viewing, idle)
        self.waits.check()
        return len(self.sent)


@pytest.fixture
def box(tmp_path, monkeypatch):
    return Box(tmp_path, monkeypatch)


def test_a_wait_is_told_once_after_it_has_lasted_a_few_seconds(box):
    box.rows = [box.blocked(2000)]
    assert box.at(2004) == 0
    assert box.at(2005) == 1
    assert box.at(2007) == box.at(9000) == 1


def test_what_it_says_names_the_session_and_nothing_it_asked(box):
    box.rows = [box.blocked(2000, prompt="rm -rf /secret", lines="Do you want to proceed?")]
    box.at(2010)
    assert box.phone.open(box.sent[0][1]) == {
        "title": "architect needs you", "body": "thalamus · waiting for your answer",
        "tag": f"wait-{SID}-2000000", "url": f"./#session={SID}"}
    assert waits.message(box.blocked(2000, project=""), 2000)["body"] == "Waiting for your answer"


def test_a_prompt_answered_in_time_is_never_sent(box):
    box.rows = [box.blocked(2000)]
    box.at(2004)
    box.rows = [box.blocked(None, blocked=False)]
    assert box.at(2006) == 0


def test_the_next_prompt_is_a_new_wait_even_when_no_check_saw_work_between(box):
    """Claude Code can go from one prompt to the next in 40 ms."""
    box.rows = [box.blocked(2000)]
    assert box.at(2010) == 1
    box.rows = [box.blocked(2010.04)]
    assert box.at(2012) == 1 and box.at(2016) == 2
    tags = [box.phone.open(body)["tag"] for _, body in box.sent]
    assert tags[0] != tags[1]


@pytest.mark.parametrize("row", [
    {"blocked": None}, {"blocked": False}, {"session_id": ""}, {"blocked_since": None}])
def test_only_a_known_wait_of_a_known_session_is_sent(box, row):
    box.rows = [box.blocked(2000, **row)]
    assert box.at(2100) == 0


def test_a_restart_does_not_tell_it_again(box):
    box.rows = [box.blocked(2000)]
    box.at(2010)
    box.start()
    assert box.at(2020) == 1


def test_an_unreadable_record_of_what_was_told_does_not_stop_the_check(box):
    (box.dir / "told.json").write_text("{half")
    box.start()
    box.rows = [box.blocked(2000)]
    assert box.at(2010) == 1


def test_the_record_has_an_end(box, monkeypatch):
    monkeypatch.setattr(waits, "MAX_TOLD", 2)
    box.rows = [box.blocked(2000, sid=f"{n}" * 8) for n in range(4)]
    assert box.at(2010) == 4
    assert list(json.loads((box.dir / "told.json").read_text())["told"]) == ["2" * 8, "3" * 8]


# ---- in view ----


def test_nothing_while_it_is_in_view_and_once_a_minute_after_it_was_left(box):
    box.rows = [box.blocked(2000)]
    for t in range(2001, 2100, 2):
        assert box.at(t, viewing=SID) == 0
    assert box.at(2158) == 0
    assert box.at(2160) == 1 and box.at(2300) == 1


def test_another_session_in_view_hides_nothing(box):
    box.rows = [box.blocked(2000)]
    assert box.at(2010, viewing="0" * 8) == 1


def test_a_page_left_open_and_untouched_stops_counting_after_two_minutes(box):
    box.rows = [box.blocked(2000)]
    for t in range(2001, 2120):
        assert box.at(t, viewing=SID, idle=t - 2000) == 0
    assert box.at(2120, viewing=SID, idle=120) == 1


def test_an_idle_page_does_not_undo_one_in_use(box):
    """A computer left open on the session, and the phone in hand on the same one."""
    box.rows = [box.blocked(2000)]
    for t in range(2130, 2200):
        box.waits.viewing(SID, t - 2000)
        assert box.at(t, viewing=SID, idle=1) == 0
        box.waits.viewing(SID, t - 2000)
        assert box.at(t) == 0


def test_a_page_never_used_says_nothing(box):
    box.rows = [box.blocked(2000)]
    assert box.at(2010, viewing=SID, idle=500) == 1


# ---- who is told ----


def test_every_device_that_is_on_is_told_and_one_turned_on_later_is_not(box):
    tablet, late = Browser("https://push.example.net/p/two"), Browser("https://push.example.net/p/three")
    box.t = 1500
    notify.turn_on(box.dir, tablet.subscription(), "Tablet")
    box.rows = [box.blocked(2000)]
    box.t = 2003
    notify.turn_on(box.dir, late.subscription(), "Late")
    box.at(2010)
    assert sorted(e for e, _ in box.sent) == [box.phone.endpoint, tablet.endpoint]


def test_switched_off_sends_nothing_and_switching_on_does_not_bring_up_what_is_past(box):
    box.t = 1900
    notify.choose(box.dir, notify.SESSION_WAITING, False)
    box.rows = [box.blocked(2000)]
    assert box.at(2010) == 0
    notify.choose(box.dir, notify.SESSION_WAITING, True)
    assert box.at(2020) == 0
    box.rows = [box.blocked(2030)]
    assert box.at(2040) == 1


def test_with_nobody_to_tell_the_windows_are_not_even_listed(box):
    notify.choose(box.dir, notify.SESSION_WAITING, False)
    box.at(2000)
    notify.choose(box.dir, notify.SESSION_WAITING, True)
    notify.turn_off(box.dir, box.phone.id)
    box.at(2002)
    assert box.asked == 0


def test_a_send_that_failed_is_tried_again_later_and_only_where_it_failed(box, capsys):
    tablet = Browser("https://push.example.net/p/two")
    notify.turn_on(box.dir, tablet.subscription(), "Tablet")
    box.status = lambda endpoint: 503 if endpoint == tablet.endpoint else 201
    box.rows = [box.blocked(2000)]
    assert box.at(2010) == 2
    assert box.at(2038) == 2 and box.at(2040) == 3
    assert box.at(2098) == 3
    box.status = 201
    assert box.at(2100) == 4 and box.at(9000) == 4
    assert [e for e, _ in box.sent].count(box.phone.endpoint) == 1
    assert "503" in capsys.readouterr().err


def test_a_device_the_push_service_dropped_is_marked_and_not_tried_again(box):
    box.status = 410
    box.rows = [box.blocked(2000)]
    box.at(2010)
    assert box.at(3000) == 1
    assert notify.view(box.dir)["devices"][0]["stopped"]


# ---- the choice, and the routes ----


@pytest.mark.parametrize("kind, on", [
    ("console/other", True), (None, True), ([], True), (notify.SESSION_WAITING, "off"), (notify.SESSION_WAITING, None)])
def test_only_a_known_kind_is_switched_and_only_on_or_off(box, kind, on):
    with pytest.raises(notify.Refused):
        notify.choose(box.dir, kind, on)
    assert not (box.dir / "choices.json").exists()


@pytest.fixture
def console(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "list_windows", lambda cfg: [])
    httpd = ConsoleServer(("127.0.0.1", 0), Handler)
    httpd.config = Config(project_root=tmp_path, notify_dir=tmp_path / "notify")
    httpd.config.waits = waits.Waits(tmp_path / "notify", list)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def ask(method, path, body=None):
        conn = HTTPConnection("127.0.0.1", httpd.server_port, timeout=10)
        conn.request(method, path, json.dumps(body) if body is not None else None)
        reply = conn.getresponse()
        out = reply.status, json.loads(reply.read())
        conn.close()
        return out

    ask.waits = httpd.config.waits
    yield ask
    httpd.shutdown()
    httpd.server_close()


def test_the_switch_over_http(console):
    def on(seen):
        return [k["on"] for g in seen["groups"] for k in g["kinds"]]

    assert on(console("GET", "/api/notify")[1]) == [True]
    status, seen = console("POST", "/api/notify/kind", {"id": notify.SESSION_WAITING, "on": False})
    assert status == 200 and on(seen) == [False]
    assert on(console("GET", "/api/notify")[1]) == [False]
    assert console("POST", "/api/notify/kind", {"id": "console/other", "on": False})[0] == 409


@pytest.mark.parametrize("query, seen", [
    (f"?viewing={SID}&idle=3", True), (f"?viewing={SID}&idle=500", False), (f"?viewing={SID}", False),
    (f"?viewing={SID}&idle=x", False), ("", False)])
def test_the_poll_says_what_is_in_view(console, query, seen):
    assert console("GET", "/api/panes" + query)[0] == 200
    assert console.waits.in_view(SID) is seen


def test_the_check_runs_only_on_a_console_that_can_notify(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(waits.Waits, "run", lambda self: started.append(self))
    assert server._start_waits(Config(project_root=tmp_path)) is None
    assert server._start_waits(Config(project_root=tmp_path, notify_dir=tmp_path)) is not None
    monkeypatch.setattr(server, "dispatch_module", lambda: None)
    assert server._start_waits(Config(project_root=tmp_path, notify_dir=tmp_path)) is None
    assert len(started) <= 1


def test_the_only_device_failing_is_not_asked_every_check(box):
    box.status = 503
    box.rows = [box.blocked(2000)]
    sends = [t for t in range(2004, 2400, 2) if len(box.sent) < box.at(t)]
    assert sends == [2006, 2036, 2096, 2216]
    box.rows = [box.blocked(2400)]
    assert box.at(2406) == 5, "a new wait does not inherit the old one's delay"
