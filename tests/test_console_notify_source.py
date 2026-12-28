"""An app source's own kinds of notification: `thalamus_console.notify_source`, and how the
check for waiting sessions shares a wait with it.

Interfaces: `SourceKinds` over a real state directory; `Waits.check`; the source's route
`POST /api/notifications` and the settings page's routes over a real socket.
Infrastructure: `app_source.forward` is stood in for the source, and `notify._post` for the
push service, so what is counted is what would have left. No tmux, no browser.
"""

import json
import threading
from http.client import HTTPConnection

import pytest

pytest.importorskip("cryptography")

from test_console_notify import Browser  # noqa: E402

from thalamus_console import app_sessions, app_source, notify, server, waits  # noqa: E402
from thalamus_console.app_sessions import Refused  # noqa: E402
from thalamus_console.notify_source import SourceKinds, checked, target  # noqa: E402
from thalamus_console.server import Config, ConsoleServer, Handler  # noqa: E402

SID = "3f2a9c1e-7b4d-4e8a-9c2f-0a1b2c3d4e5f"
HANDLE = "s-0123456789ab"
DONE = {"id": "done", "name": "A job is done", "line": "A job you started has finished.", "on": True}
STUCK = {"id": "stuck", "name": "A job is stuck", "line": "A job waits for you.", "on": True,
         "covers_sessions": True}


class Box:
    """A console's state, one phone turned on at 1000, a source, one session, and a clock."""

    def __init__(self, tmp_path, monkeypatch, *kinds):
        self.dir, self.t, self.sent, self.status = tmp_path, 1000.0, [], 201
        self.answers = {"version": (200, {"contract": "2.1"}),
                        "notifications": (200, {"name": "Jobs", "kinds": list(kinds)})}
        self.asked = []
        self.rows = [{"session_id": SID, "name": "architect", "project": "thalamus",
                      "blocked": False, "blocked_since": None, "from_app": True}]
        self.phone = Browser()
        monkeypatch.setattr(notify.time, "time", lambda: self.t)
        monkeypatch.setattr(notify, "_post", self._post)
        monkeypatch.setattr(app_source, "forward", self._forward)
        notify.turn_on(tmp_path, self.phone.subscription(), "Phone")
        self.start()

    def start(self):
        self.source = SourceKinds(self.dir, "http://source", None, now=lambda: self.t)
        self.waits = waits.Waits(self.dir, lambda: self.rows, now=lambda: self.t, source=self.source)

    def _forward(self, url, token, method, rest, query="", body=None, timeout=None):
        self.asked.append(rest)
        status, answer = self.answers.get(rest, (404, {"error": "not found"}))
        raw = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
        return app_source.Reply(status, raw, {})

    def _post(self, endpoint, body, headers):
        self.sent.append(self.phone.open(body))
        return self.status

    def down(self):
        self.answers = {"version": (502, {"error": "unreachable"})}

    def blocked(self, since):
        self.rows[0].update(blocked=True, blocked_since=since)

    def check(self, t):
        self.t = t
        self.waits.check()
        return len(self.sent)

    def send(self, **body):
        return self.source.send(body, lambda handle: SID, self.waits)


@pytest.fixture
def box(tmp_path, monkeypatch):
    b = Box(tmp_path, monkeypatch, DONE, STUCK)
    b.source.refresh()
    return b


def names(groups):
    return [(g["name"], [k["id"] for k in g["kinds"]]) for g in groups]


# ---- what a source declares ----


def test_its_kinds_are_drawn_under_its_name_beside_the_consoles(box):
    seen = notify.view(box.dir, notify.KINDS + box.source.groups())["groups"]
    assert names(seen) == [("Console", [notify.SESSION_WAITING]), ("Jobs", ["source/done", "source/stuck"])]
    assert seen[1]["silent_since"] is None
    assert seen[1]["kinds"][0] == {"id": "source/done", "name": DONE["name"], "line": DONE["line"], "on": True}


def bad(**over):
    return {"name": "Jobs", "kinds": [{**DONE, **over}]}


@pytest.mark.parametrize("answer", [
    None, [], {"name": "Jobs"}, {"name": "Jobs", "kinds": {}}, {"kinds": [DONE]}, {"name": " ", "kinds": [DONE]},
    {"name": "x" * 41, "kinds": [DONE]}, {"name": "Jobs", "kinds": ["done"]}, {"name": "Jobs", "kinds": [DONE, DONE]},
    {"name": "Jobs", "kinds": [STUCK, {**STUCK, "id": "other"}]},
    {"name": "Jobs", "kinds": [{**DONE, "id": f"k{n}"} for n in range(13)]},
    bad(id="Done"), bad(id="a/b"), bad(id="done\n"), bad(id=None), bad(on="yes"), bad(on=None), bad(name=""), bad(name="a\x07b"),
    bad(line=None), bad(line="x" * 201), bad(covers_sessions=1)])
def test_a_list_out_of_shape_is_refused_whole(answer):
    with pytest.raises(Refused):
        checked(answer)


def test_a_field_this_console_does_not_know_is_no_reason_to_refuse():
    assert checked({**bad(later=1), "later": 1})["kinds"][0]["id"] == "source/done"


def test_a_bad_list_keeps_the_last_good_one_and_says_why_once(box, capsys):
    box.answers["notifications"] = (200, bad(on="yes"))
    box.source.refresh()
    box.source.refresh()
    assert names(box.source.groups()) == [("Jobs", ["source/done", "source/stuck"])]
    assert capsys.readouterr().err.count("done") == 1


def test_a_source_that_stops_answering_keeps_its_kinds_and_says_since_when(box):
    box.t = 1030
    box.source.refresh()
    box.down()
    box.t = 1100
    box.source.refresh()
    assert box.source.groups()[0]["silent_since"] is None, "one missed question is not silence"
    box.t = 1120
    assert box.source.groups()[0]["silent_since"] == 1030
    notify.choose(box.dir, "source/done", False, box.source.groups())
    assert notify.recipients(box.dir, "source/done", groups=box.source.groups()) == []


def test_the_last_list_survives_a_restart_with_the_source_down(box):
    box.down()
    box.t = 5000
    box.start()
    box.source.refresh()
    assert names(box.source.groups()) == [("Jobs", ["source/done", "source/stuck"])]
    assert box.source.groups()[0]["silent_since"] == 1000


def test_a_restart_does_not_make_a_source_that_just_answered_silent(box):
    box.t = 1500
    box.source.refresh()
    box.down()
    box.t = 1510
    box.start()
    box.source.refresh()
    assert box.source.answering()
    box.blocked(1500)
    assert box.check(1512) == 0


def test_another_sources_list_is_not_shown_as_this_ones(box):
    other = SourceKinds(box.dir, "http://other", None, now=lambda: box.t)
    assert other.groups() == () and other.covering() == ""


@pytest.mark.parametrize("answers", [
    {}, {"version": (200, {"contract": "3.0"}), "notifications": (200, bad())},
    {"version": (200, {"contract": "2.0"})}, {"version": (200, {"contract": "2.1"}), "notifications": (200, b"<html>")}])
def test_a_source_that_has_never_given_a_list_is_not_there(tmp_path, monkeypatch, answers):
    box = Box(tmp_path, monkeypatch)
    box.answers = answers
    box.source.refresh()
    assert box.source.groups() == ()


def test_a_source_that_takes_its_kinds_back_has_none(box):
    del box.answers["notifications"]
    box.source.refresh()
    assert box.source.groups() == () and box.source.covering() == ""


# ---- what it sends ----


def test_what_it_sends_reaches_the_devices_with_its_page(box):
    out = box.send(kind="done", title="Job 7\nis done", body="It took an hour.",
                   open={"app": "jobs", "view": "job/7"}, tag="job/7")
    assert out == {"sent": 1, "failed": 0}
    assert box.sent == [{"title": "Job 7 is done", "body": "It took an hour.", "tag": "source-job/7",
                         "url": "./app.html#jobs/job/7"}]


def test_without_a_tag_each_stands_alone_and_a_session_is_its_own_page(box):
    for _ in range(2):
        box.send(kind="done", title="Done", session=HANDLE)
    assert box.sent[0]["tag"] != box.sent[1]["tag"]
    assert box.sent[0]["url"] == f"./#session={SID}"


GOOD = {"kind": "done", "title": "Done", "open": {"app": "jobs"}}


@pytest.mark.parametrize("over", [
    {"kind": None}, {"kind": "other"}, {"kind": "source/done"}, {"kind": ["done"]},
    {"title": None}, {"title": "  "}, {"title": "x" * 101}, {"title": "a\x1bb"}, {"body": 5}, {"body": "x" * 301},
    {"open": None}, {"open": "./#settings"}, {"open": {}}, {"open": {"app": "../x"}}, {"open": {"app": "jobs\n"}},
    {"open": {"app": "jobs", "view": "a/../b"}}, {"open": {"app": "jobs", "view": "//evil.example"}},
    {"open": {"app": "jobs", "view": "a\n"}}, {"open": {"app": "jobs", "view": 5}},
    {"tag": ""}, {"tag": "a b"}, {"tag": "x" * 101}, {"session": "s-1"}, {"session": 5}])
def test_what_is_out_of_shape_is_refused_and_nothing_is_sent(box, over):
    with pytest.raises(Refused) as no:
        box.send(**{**GOOD, **over})
    assert no.value.status == 400 and box.sent == []


def test_a_message_too_big_for_a_push_is_refused_before_any_is_sent(box):
    view = "/".join(["v" * 80] * 12)
    with pytest.raises(Refused):
        box.send(**{**GOOD, "title": "\U0001f600" * 100, "body": "\U0001f600" * 300, "open": {"app": "jobs", "view": view}})
    assert box.sent == []


def test_a_kind_just_added_can_be_used_at_once(box):
    box.answers["notifications"] = (200, {"name": "Jobs", "kinds": [{**DONE, "id": "new"}]})
    assert box.send(**{**GOOD, "kind": "new"})["sent"] == 1


def test_a_kind_switched_off_or_no_device_is_nobody_told(box):
    notify.choose(box.dir, "source/done", False, box.source.groups())
    assert box.send(**GOOD) == {"sent": 0, "failed": 0} and box.sent == []
    notify.choose(box.dir, "source/done", True, box.source.groups())
    box.status = 503
    assert box.send(**GOOD) == {"sent": 0, "failed": 1}
    notify.turn_off(box.dir, box.phone.id)
    assert box.send(**GOOD) == {"sent": 0, "failed": 0}


def test_no_target_can_be_written_that_is_an_address():
    assert target({"app": "jobs"}) == "./app.html#jobs"
    assert target({"app": "jobs", "view": "a:b/c.d"}) == "./app.html#jobs/a:b/c.d"


# ---- one wait, one notification ----


def test_the_console_tells_a_sources_waits_unless_a_kind_covers_them(tmp_path, monkeypatch):
    box = Box(tmp_path, monkeypatch, DONE)
    box.source.refresh()
    box.blocked(1010)
    assert box.check(1020) == 1 and box.sent[0]["title"] == "architect needs you"


def test_a_covered_wait_is_left_to_the_source_and_told_once(box):
    box.blocked(1010)
    assert box.check(1020) == 0
    assert box.send(kind="stuck", title="Job 7 is stuck", session=HANDLE) == {"sent": 1, "failed": 0}
    assert box.send(kind="stuck", title="Job 7 is stuck", session=HANDLE) == {"sent": 0, "failed": 0}
    box.down()
    assert box.check(3000) == 1, "the source went silent after telling it"
    box.blocked(3010)
    assert box.check(3020) == 2


def test_a_covered_wait_is_the_consoles_while_the_source_is_silent(box):
    box.down()
    box.blocked(1010)
    assert box.check(1080) == 0
    assert box.check(1090) == 1 and box.sent[0]["title"] == "architect needs you"
    assert box.send(kind="stuck", title="Job 7 is stuck", session=HANDLE)["sent"] == 0, "back, and late"
    assert len(box.sent) == 1


def test_a_covered_wait_goes_by_the_covering_kinds_switch(box):
    notify.choose(box.dir, notify.SESSION_WAITING, False)
    box.down()
    box.t = 1005
    box.blocked(1010)
    assert box.check(1100) == 1
    notify.choose(box.dir, "source/stuck", False, box.source.groups())
    box.blocked(1110)
    assert box.check(1120) == 1


def test_a_session_the_source_did_not_start_is_never_covered(box):
    box.rows[0]["from_app"] = False
    box.blocked(1010)
    assert box.check(1020) == 1


def test_another_kind_about_a_waiting_session_does_not_count_as_telling_the_wait(box):
    box.blocked(1010)
    box.t = 1012
    assert box.send(kind="done", title="Done", session=HANDLE)["sent"] == 1
    assert box.send(kind="stuck", title="Stuck", session=HANDLE)["sent"] == 1


def test_a_wait_that_failed_can_be_sent_again(box):
    box.blocked(1010)
    box.t = 1012
    box.status = 503
    assert box.send(kind="stuck", title="Stuck", session=HANDLE) == {"sent": 0, "failed": 1}
    box.status = 201
    assert box.send(kind="stuck", title="Stuck", session=HANDLE) == {"sent": 1, "failed": 0}


# ---- over HTTP ----


@pytest.fixture
def console(tmp_path, monkeypatch):
    monkeypatch.setenv("THALAMUS_APPS_DIR", str(tmp_path / "apps"))
    monkeypatch.setattr(server, "list_windows", lambda cfg: [])
    box = Box(tmp_path / "notify", monkeypatch, DONE)
    box.source.refresh()
    token = tmp_path / "token"
    token.write_text("t0ken\n")
    httpd = ConsoleServer(("127.0.0.1", 0), Handler)
    httpd.config = Config(project_root=tmp_path, notify_dir=box.dir, app_source="http://source",
                          app_source_token_file=token)
    httpd.config.notify_source, httpd.config.waits = box.source, box.waits
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def ask(method, path, body=None, auth="Bearer t0ken"):
        conn = HTTPConnection("127.0.0.1", httpd.server_port, timeout=10)
        conn.request(method, path, json.dumps(body) if body is not None else None, {"Authorization": auth} if auth else {})
        reply = conn.getresponse()
        out = reply.status, json.loads(reply.read())
        conn.close()
        return out

    ask.box, ask.config = box, httpd.config
    yield ask
    httpd.shutdown()
    httpd.server_close()


def test_only_the_source_can_send(console):
    for auth in ("", "Bearer other", "Bearer "):
        assert console("POST", "/api/notifications", GOOD, auth)[0] == 401
    assert console.box.sent == []
    assert console("POST", "/api/notifications", GOOD) == (200, {"sent": 1, "failed": 0})
    assert console("POST", "/api/notifications", {**GOOD, "kind": "other"})[0] == 400
    assert console("GET", "/api/notifications")[0] == 404


def test_a_session_the_console_does_not_know_is_404_and_one_not_started_needs_a_page(console):
    assert console("POST", "/api/notifications", {**GOOD, "session": HANDLE})[0] == 404
    app_sessions.save({"handle": HANDLE, "app": "jobs", "created_ms": 0, "closed_ms": None})
    status, out = console("POST", "/api/notifications", {"kind": "done", "title": "Done", "session": HANDLE})
    assert status == 400 and "opens" in out["error"]


def test_its_kinds_are_switched_like_the_consoles(console):
    def on(seen):
        return {k["id"]: k["on"] for g in seen["groups"] for k in g["kinds"]}

    assert on(console("GET", "/api/notify")[1]) == {notify.SESSION_WAITING: True, "source/done": True}
    status, seen = console("POST", "/api/notify/kind", {"id": "source/done", "on": False})
    assert status == 200 and on(seen)["source/done"] is False
    assert console("POST", "/api/notifications", GOOD) == (200, {"sent": 0, "failed": 0})
    assert console("POST", "/api/notify/kind", {"id": "source/other", "on": False})[0] == 409


def test_a_console_that_cannot_notify_says_so(console):
    console.config.notify_source = None
    status, out = console("POST", "/api/notifications", GOOD)
    assert status == 503 and out["error"]


def test_the_source_is_asked_only_where_there_is_one_and_notifications(tmp_path, monkeypatch):
    monkeypatch.setattr(SourceKinds, "run", lambda self: None)
    start = server._start_notify_source
    assert start(Config(project_root=tmp_path, notify_dir=tmp_path)) is None
    assert start(Config(project_root=tmp_path, app_source="http://source")) is None
    assert start(Config(project_root=tmp_path, notify_dir=tmp_path, app_source="http://source")) is not None


def test_nothing_is_asked_while_no_device_is_on(box, monkeypatch):
    class Stop(Exception):
        pass

    def sleep(_s):
        raise Stop

    monkeypatch.setattr("thalamus_console.notify_source.time.sleep", sleep)
    for on in (True, False):
        if not on:
            notify.turn_off(box.dir, box.phone.id)
        box.asked.clear()
        with pytest.raises(Stop):
            box.source.run()
        assert bool(box.asked) is on


def test_turning_a_device_on_brings_the_kinds_up_to_date_at_once(console):
    box = console.box
    notify.turn_off(box.dir, box.phone.id)
    box.t = 9000
    seen = console("POST", "/api/notify/on", {"subscription": box.phone.subscription(), "name": "Phone"})[1]
    assert seen["groups"][1]["silent_since"] is None


def test_a_session_an_app_started_is_known_by_its_ledger_row(tmp_path):
    pins = tmp_path / "pins.jsonl"
    pins.write_text("".join(json.dumps(r) + "\n" for r in (
        {"session_id": "old", "app_session": HANDLE}, {"session_id": "new", "app_session": HANDLE},
        {"session_id": "own"})))
    assert app_sessions.session_ids(pins) == {"new"}
