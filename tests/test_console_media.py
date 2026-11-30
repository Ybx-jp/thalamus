"""Media in the console: found in a session's transcript, placed in its feed, served.

The invariant to hold onto is that **the transcript is the allowlist**. A request names
a media entry by the id the feed minted for it, never by a path, so nothing here can be
turned into a general file server — the one widening, a page's own assets, stays
beneath the page's directory.
"""

from __future__ import annotations

import base64
import json
import subprocess
import threading
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from thalamus_console import media as md
from thalamus_console import server
from thalamus_console import transcript as tr
from thalamus_console.server import Config, Handler

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR4nGNgAAIAAAUAAXpeqz8AAAAASUVORK5CYII=")


def write(path: Path, records: list[dict]) -> None:
    with path.open("a", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")


def user(text) -> dict:
    return {"type": "user", "message": {"content": text}}


def say(text: str) -> dict:
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}


def use(tid: str, name: str, **inp) -> dict:
    return {"type": "assistant",
            "message": {"content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]}}


def result(tid: str, content, error: bool = False) -> dict:
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": tid, "content": content, "is_error": error}]}}


def feed_of(tmp_path: Path, records: list[dict]) -> tr.Feed:
    log = tmp_path / "s.jsonl"
    write(log, records)
    feed = tr.Feed(session_id="s", path=log, cwd=str(tmp_path))
    feed.refresh()
    return feed


def drawn(feed: tr.Feed) -> dict[int, list[str]]:
    """item id → names of the media drawn under it."""
    return {it["id"]: [e["name"] for e in it["media"]] for it in feed.items if it.get("media")}


# ---- what counts, and which paths a command names ----

def test_paths_are_found_resolved_and_urls_are_not_paths(tmp_path):
    text = "see out/intro.mp4 and ~/x.png, not https://host/a/b.png or $OUT/c.png"
    found = md.paths_in(text, str(tmp_path))
    assert found == [tmp_path / "out/intro.mp4", Path.home() / "x.png"]


def test_a_keyboard_handler_is_not_a_keynote_file():
    assert md.kind_of("e.key") is None
    assert md.kind_of("deck.pptx") == ("document", "slides")


def test_a_producer_names_its_output_last_and_its_inputs_are_not_outputs(tmp_path):
    (tmp_path / "out").mkdir()
    cmd = "ffmpeg -i raw.mov -t 30 out/draft.mp4 && cp ~/capture.mov out/capture.mov"
    # `cp` is not a producer, and `raw.mov` is ffmpeg's input.
    assert md.output_paths(cmd, str(tmp_path)) == [tmp_path / "out/draft.mp4"]


def test_a_command_that_changes_directory_keeps_only_its_absolute_paths(tmp_path):
    assert md.output_paths("cd elsewhere && ffmpeg -i a.mov b.mp4", str(tmp_path)) == []
    absolute = tmp_path / "b.mp4"
    assert md.output_paths(f"cd elsewhere && ffmpeg -i a.mov {absolute}",
                           str(tmp_path)) == [absolute]


def test_an_output_in_a_directory_that_does_not_exist_is_not_awaited(tmp_path):
    assert md.output_paths("npx remotion render Intro nowhere/x.mp4", str(tmp_path)) == []


# ---- ranges ----

@pytest.mark.parametrize("header,size,expected", [
    ("bytes=0-99", 1000, (0, 99)),
    ("bytes=900-", 1000, (900, 999)),
    ("bytes=-100", 1000, (900, 999)),
    ("bytes=0-5000", 1000, (0, 999)),          # clamped to the end
    ("bytes=1000-", 1000, "unsatisfiable"),
    ("bytes=-0", 1000, "unsatisfiable"),
    ("bytes=0-1,5-9", 1000, None),             # several ranges: serve it whole
    ("items=0-1", 1000, None),
    ("bytes=9-3", 1000, None),
])
def test_one_byte_range_is_parsed_per_rfc_9110(header, size, expected):
    assert md.byte_range(header, size) == expected


# ---- a page's assets: the one widening ----

def test_a_page_reaches_files_beneath_it_and_nothing_else(tmp_path):
    site = tmp_path / "site"
    (site / "frames").mkdir(parents=True)
    page = site / "sheet.html"
    page.write_text("<title>t</title>")
    (site / "frames" / "f1.png").write_bytes(PNG)
    (tmp_path / "secret.png").write_bytes(PNG)
    (site / ".env.json").write_text("{}")
    (site / "notes.md").write_text("x")

    assert md.page_asset(page, "frames/f1.png") == (site / "frames" / "f1.png").resolve()
    assert md.page_asset(page, "../secret.png") is None
    assert md.page_asset(page, "frames/../../secret.png") is None
    assert md.page_asset(page, str(tmp_path / "secret.png")) is None
    assert md.page_asset(page, ".env.json") is None         # a dotfile
    assert md.page_asset(page, "notes.md") is None          # not an asset type


def test_a_page_written_straight_into_home_gets_no_assets(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "Documents").mkdir()
    (tmp_path / "Documents" / "secrets.json").write_text("{}")
    page = tmp_path / "report.html"
    page.write_text("x")
    assert md.page_asset(page, "Documents/secrets.json") is None


def test_assets_stop_three_directories_below_the_page(tmp_path):
    site = tmp_path / "site"
    deep = site / "a" / "b" / "c" / "d"
    deep.mkdir(parents=True)
    (deep / "x.png").write_bytes(PNG)
    (site / "a" / "b" / "c" / "y.png").write_bytes(PNG)
    assert md.page_asset(site / "p.html", "a/b/c/y.png") is not None
    assert md.page_asset(site / "p.html", "a/b/c/d/x.png") is None


def test_two_uploads_of_one_name_reserve_different_files(tmp_path, monkeypatch):
    monkeypatch.setattr(md, "UPLOADS", tmp_path / "uploads")
    first, second = md.upload_target("IMG.jpg"), md.upload_target("IMG.jpg")
    assert first != second and first.exists() and second.exists()
    assert len(md.upload_target("x" * 400 + ".jpg").name) < 200


def test_a_multibyte_name_is_cut_under_name_max_in_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(md, "UPLOADS", tmp_path / "uploads")
    target = md.upload_target("写" * 120 + ".jpg")
    again = md.upload_target("写" * 120 + ".jpg")
    assert target.exists() and again.exists()
    for t in (target, again):
        assert len(f".{t.name}.part".encode()) <= 255
        assert t.name.endswith(".jpg") and t.name.startswith("写")


def test_a_symlink_out_of_the_pages_directory_is_refused(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    (tmp_path / "secret.png").write_bytes(PNG)
    (site / "link.png").symlink_to(tmp_path / "secret.png")
    assert md.page_asset(site / "p.html", "link.png") is None


# ---- placement in the feed ----

def test_what_a_tool_made_is_drawn_under_the_prose_that_follows_it(tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out/title.png").write_bytes(PNG)
    feed = feed_of(tmp_path, [
        user("send me the title card"),
        use("a", "Read", file_path=str(tmp_path / "out/title.png")),
        result("a", [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                   "data": base64.b64encode(PNG).decode()}}]),
        say("Here is the title card."),
    ])
    items = list(feed.items)
    prose = next(it for it in items if it["kind"] == "prose")
    tool = next(it for it in items if it["kind"] == "tool")
    assert drawn(feed) == {prose["id"]: ["title.png"]}
    assert not tool.get("media")
    # The file itself, not the transcript's copy: it has a name and a size.
    entry = prose["media"][0]
    assert entry["size"] == len(PNG) and feed.source(entry["m"])["path"]


def test_a_picture_only_the_transcript_holds_is_served_from_its_own_line(tmp_path):
    feed = feed_of(tmp_path, [
        user("screenshot it"),
        use("a", "mcp__penpot__export_frame_png", object_id="x"),
        result("a", [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                   "data": base64.b64encode(PNG).decode()}}]),
    ])
    (entry,) = feed.media
    assert entry["name"] == "picture from penpot"
    assert feed.inline_bytes(entry["m"]) == (PNG, "image/png")


def test_a_render_still_running_is_a_card_until_its_file_lands(tmp_path):
    (tmp_path / "out").mkdir()
    feed = feed_of(tmp_path, [
        user("re-render it"),
        use("a", "Bash", command="npx remotion render Intro out/intro-v2.mp4",
            run_in_background=True),
        result("a", "Command running in background with ID: abc"),
    ])
    (entry,) = feed.media
    assert entry["state"] == "rendering"
    seq = feed.seq

    (tmp_path / "out/intro-v2.mp4").write_bytes(b"\0" * 10)
    feed.refresh()                                   # nothing appended; the stat is enough
    assert entry["state"] == "ok" and entry["size"] == 10
    assert feed.seq > seq, "the host item must be touched so the client redraws it"


def test_a_render_that_ended_without_its_file_is_missing_and_not_made(tmp_path):
    """Nothing in the transcript says the render wrote its output, so the console makes
    no claim about how it went: the file is simply not there."""
    (tmp_path / "out").mkdir()
    feed = feed_of(tmp_path, [
        user("render the outro"),
        use("a", "Bash", command="npx remotion render Outro out/outro.mp4"),
        result("a", "Error: composition not found", error=True),
    ])
    (entry,) = feed.media
    assert entry["state"] == "missing" and not entry.get("made")


def test_only_what_the_transcript_proves_existed_is_marked_made(tmp_path):
    """A Write or Edit that succeeded, a Read that succeeded, and a pasted picture whose
    source the transcript names all prove the file was there. A path a command or a
    reply named does not."""
    (tmp_path / "out").mkdir()
    for name in ("sheet.html", "clip.mp4", "read.png", "said.png", "pasted.png"):
        (tmp_path / "out" / name).write_bytes(PNG)
    feed = feed_of(tmp_path, [
        user("make them"),
        use("a", "Write", file_path=str(tmp_path / "out/sheet.html"), content="x"),
        result("a", "File created"),
        use("b", "Bash", command="ffmpeg -i in.mov out/clip.mp4"),
        result("b", "done"),
        use("c", "Read", file_path=str(tmp_path / "out/read.png")),
        result("c", [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                   "data": base64.b64encode(PNG).decode()}}]),
        say("Done, see out/said.png."),
        {"type": "user", "message": {"content": [
            {"type": "text", "text": "this one [Image #1]"},
            {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                         "data": base64.b64encode(PNG).decode()}}]}},
        {"type": "user", "isMeta": True, "message": {"content": [
            {"type": "text", "text": f"[Image: source: {tmp_path / 'out/pasted.png'}]"}]}},
    ])
    made = {e["name"]: bool(e.get("made")) for e in feed.media}
    assert made == {"sheet.html": True, "clip.mp4": False, "read.png": True,
                    "said.png": False, "pasted.png": True}


def test_a_listing_draws_nothing(tmp_path):
    (tmp_path / "a.png").write_bytes(PNG)
    feed = feed_of(tmp_path, [
        user("what is here"),
        use("a", "Bash", command="ls -la"),
        result("a", "a.png"),
        say("One picture, a.png, is here."),     # named in prose: that one is drawn
    ])
    assert [e["name"] for e in feed.media] == ["a.png"]
    assert next(it for it in feed.items if it["kind"] == "prose")["media"]


def test_links_are_listed_and_never_drawn(tmp_path):
    feed = feed_of(tmp_path, [user("docs?"), say("See https://remotion.dev/docs/render")])
    (entry,) = feed.media
    assert entry["type"] == "link" and entry["short"] == "https://remotion.dev/docs/render"
    assert not drawn(feed)


def test_a_pasted_picture_is_the_operators_turn_with_the_file_it_came_from(tmp_path):
    """The shape Claude Code wrote when a path was bracket-pasted into its prompt
    (measured on 2.1.332): the turn carries the image block and an `[Image #1]` marker,
    and a meta record after it names the file."""
    pic = tmp_path / "IMG_2041.jpg"
    pic.write_bytes(PNG)
    feed = feed_of(tmp_path, [
        {"type": "user", "message": {"content": [
            {"type": "text", "text": "the chips overlap [Image #1]"},
            {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                         "data": base64.b64encode(PNG).decode()}}]}},
        {"type": "user", "isMeta": True, "message": {"content": [
            {"type": "text", "text": f"[Image: source: {pic}]"}]}},
    ])
    (turn,) = [it for it in feed.items if it["kind"] == "user"]
    assert turn["text"] == "the chips overlap"
    (entry,) = turn["media"]
    assert entry["name"] == "IMG_2041.jpg" and entry["caption"] == "path"
    assert feed.source(entry["m"])["path"] == str(pic)


def test_a_message_sent_mid_turn_is_drawn_with_its_pictures(tmp_path):
    """The shape Claude Code 2.1.332 wrote for a message the operator sent while a turn
    was running: a `queued_command` attachment with origin `human`, and no `user`
    record. Peer messages and task notifications ride the same attachment."""
    pic = {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                       "data": base64.b64encode(PNG).decode()}}
    def queued(prompt, origin):
        return {"type": "attachment", "attachment": {
            "type": "queued_command", "prompt": prompt, "origin": origin,
            "commandMode": "prompt"}}
    feed = feed_of(tmp_path, [
        user("start"),
        say("Working."),
        queued([{"type": "text", "text": "dead space below the composer"}, pic, pic],
               {"kind": "human"}),
        queued("and the read view missed it", {"kind": "human"}),
        queued("<cross-session-message>hi</cross-session-message>",
               {"kind": "peer", "name": "qe"}),
        queued("<task-notification>done</task-notification>",
               {"kind": "task-notification"}),
    ])
    turns = [it for it in feed.items if it["kind"] == "user"]
    assert [t["text"] for t in turns] == ["start", "dead space below the composer",
                                          "and the read view missed it"]
    pictures = turns[1]["media"]
    assert len(pictures) == 2 and all(e["type"] == "picture" for e in pictures)
    data, mime = feed.inline_bytes(pictures[0]["m"])
    assert data == PNG and mime == "image/jpeg"


def test_a_peer_request_starts_a_turn_and_is_drawn_as_a_message(tmp_path):
    feed = feed_of(tmp_path, [
        {"type": "user", "isMeta": True, "origin": {"kind": "peer", "name": "designer"},
         "message": {"content": "build the mockup"}},
        say("Built."),
    ])
    assert feed.turn == 1
    assert [it["kind"] for it in feed.items] == ["message", "prose"]
    assert [it["turn"] for it in feed.items] == [1, 1]


def test_a_file_named_twice_in_one_turn_is_drawn_once(tmp_path):
    (tmp_path / "deck.pptx").write_bytes(b"PK")
    feed = feed_of(tmp_path, [
        user("the deck"),
        use("a", "Write", file_path=str(tmp_path / "deck.pptx"), content="x"),
        result("a", "ok"),
        say("Wrote deck.pptx."),
    ])
    assert [e["name"] for e in feed.media] == ["deck.pptx"]


def test_a_write_that_never_landed_is_not_media(tmp_path):
    feed = feed_of(tmp_path, [
        user("the deck"),
        use("a", "Write", file_path=str(tmp_path / "deck.pptx"), content="x"),
        result("a", "permission denied", error=True),
    ])
    assert not feed.media


# ---- over HTTP ----

class _Tmux:
    def __init__(self, windows: str):
        self.windows = windows
        self.screen = ""
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, *args: str) -> subprocess.CompletedProcess:
        self.calls.append(args)
        out = ""
        if args and args[0] == "list-windows":
            out = "" if "alternate_on" in args[-1] else self.windows
        elif args and args[0] == "capture-pane":
            out = self.screen
        return subprocess.CompletedProcess(args=list(args), returncode=0, stdout=out, stderr="")


@pytest.fixture
def console(tmp_path, monkeypatch):
    """A console on an ephemeral port whose one window resolves to a fixture session."""
    projects = tmp_path / "projects"
    pins = tmp_path / "pins.jsonl"
    cwd = tmp_path / "proj"
    (cwd / "out").mkdir(parents=True)
    monkeypatch.setattr(tr, "CLAUDE_PROJECTS", projects)
    monkeypatch.setattr(tr, "PINS", pins)
    monkeypatch.setattr(md, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(md, "THUMBS", tmp_path / "thumbs")
    monkeypatch.setattr(server, "_LEDGER", None)
    monkeypatch.setattr(server, "_FEEDS", None)
    monkeypatch.setattr(server, "PASTE_SETTLE_S", 0)
    pins.write_text(json.dumps({"session_id": "sid-1", "scope": "designer", "cwd": str(cwd),
                                "tmux_pane": "%5", "ts": "2026-11-28T00:00:00Z"}) + "\n")
    log = projects / tr.project_slug(str(cwd)) / "sid-1.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text("")
    fake = _Tmux(f"0\tdesigner\t1\tclaude\t60\t50\t0\t{cwd}\tclaude --agent x\t%5\t0")
    monkeypatch.setattr(server, "tmux", fake)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.config = Config(project_root=cwd, session="s")
    thread = threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True)
    thread.start()

    class Rig:
        port = httpd.server_address[1]
        tmux = fake
        proj = cwd

        @staticmethod
        def append(records):
            write(log, records)

        def request(self, method, path, body=None, headers=None):
            conn = HTTPConnection("127.0.0.1", self.port, timeout=5)
            conn.request(method, path, body, headers or {})
            r = conn.getresponse()
            data = r.read()
            conn.close()
            return r.status, dict(r.getheaders()), data

    yield Rig()
    httpd.shutdown()
    httpd.server_close()


def _json(status_headers_body):
    return status_headers_body[0], json.loads(status_headers_body[2] or b"{}")


def test_a_file_is_served_by_id_with_one_byte_range(console):
    clip = console.proj / "out/intro.mp4"
    clip.write_bytes(bytes(range(256)) * 4)
    console.append([user("render"), use("a", "Bash", command="npx remotion render Intro out/intro.mp4"),
                    result("a", "done"), say("Rendered.")])
    _, read = _json(console.request("GET", "/api/read?index=0&since=0"))
    assert read["media_count"] == 1
    (m,) = [e["m"] for it in read["items"] for e in it.get("media", [])]

    status, headers, body = console.request(
        "GET", f"/api/media/file?index=0&sid=sid-1&m={m}", headers={"Range": "bytes=10-19"})
    assert status == 206
    assert headers["Content-Range"] == "bytes 10-19/1024" and body == bytes(range(10, 20))
    assert headers["Accept-Ranges"] == "bytes"


def test_a_stale_session_id_does_not_resolve_against_the_window_now(console):
    (console.proj / "out/a.png").write_bytes(PNG)
    console.append([user("x"), say("see out/a.png")])
    console.request("GET", "/api/read?index=0&since=0")
    status, _, _ = console.request("GET", "/api/media/file?index=0&sid=sid-OLD&m=1")
    assert status == 404


def test_an_id_the_feed_never_minted_is_refused(console):
    console.append([user("x"), say("nothing here")])
    status, _, _ = console.request("GET", "/api/media/file?index=0&sid=sid-1&m=99")
    assert status == 404


def test_a_page_is_sandboxed_wherever_it_is_opened(console):
    (console.proj / "out/sheet.html").write_text("<title>Storyboard</title><script>1</script>")
    console.append([user("x"), use("a", "Write", file_path=str(console.proj / "out/sheet.html"),
                                   content="x"), result("a", "ok"), say("Done.")])
    _, listing = _json(console.request("GET", "/api/media?index=0"))
    (page,) = listing["items"]
    assert page["title"] == "Storyboard"
    status, headers, _ = console.request(
        "GET", f"/api/media/doc/0/sid-1/{page['m']}/sheet.html")
    assert status == 200
    csp = headers["Content-Security-Policy"]
    assert csp.startswith("sandbox") and "allow-same-origin" not in csp


def test_the_list_reports_a_file_deleted_since_its_turn(console):
    pic = console.proj / "out/a.png"
    pic.write_bytes(PNG)
    console.append([user("x"), say("see out/a.png")])
    console.request("GET", "/api/read?index=0&since=0")
    pic.unlink()
    _, listing = _json(console.request("GET", "/api/media?index=0"))
    assert listing["items"][0]["state"] == "missing"
    status, _, _ = console.request("GET", "/api/media/thumb?index=0&sid=sid-1&m=1")
    assert status == 404


def test_an_upload_is_saved_under_its_own_name_and_numbered_after(console):
    for expect in ("IMG_2041.jpg", "IMG_2041-2.jpg"):
        status, body = _json(console.request("POST", "/api/upload?name=IMG_2041.jpg", PNG,
                                             {"Content-Length": str(len(PNG))}))
        assert status == 200 and Path(body["path"]).name == expect
        assert Path(body["path"]).read_bytes() == PNG


def test_an_upload_name_cannot_leave_the_uploads_directory(console):
    status, body = _json(console.request("POST", "/api/upload?name=../../evil.png", PNG,
                                         {"Content-Length": str(len(PNG))}))
    assert status == 200
    assert Path(body["path"]).parent == md.UPLOADS


def test_send_types_the_text_then_pastes_a_picture_then_submits(console):
    _, up = _json(console.request("POST", "/api/upload?name=shot.png", PNG,
                                  {"Content-Length": str(len(PNG))}))
    payload = json.dumps({"index": 0, "text": "the chips overlap", "attach": [up["path"]]})
    status, _, _ = console.request("POST", "/api/send", payload,
                                   {"Content-Type": "application/json"})
    assert status == 200
    acts = [c for c in console.tmux.calls if c[0] in ("send-keys", "set-buffer", "paste-buffer")]
    assert acts[0][-1] == "the chips overlap"
    assert acts[1][-1] == " "
    assert acts[2][0] == "set-buffer" and acts[2][-1] == up["path"]
    # `-p` is what makes Claude Code attach the picture; typed, the path stays text.
    assert acts[3][0] == "paste-buffer" and "-p" in acts[3]
    assert acts[4][-1] == "Enter"


def test_a_pdf_is_typed_as_a_path_not_pasted(console):
    _, up = _json(console.request("POST", "/api/upload?name=notes.pdf", b"%PDF",
                                  {"Content-Length": "4"}))
    payload = json.dumps({"index": 0, "text": "", "attach": [up["path"]]})
    console.request("POST", "/api/send", payload, {"Content-Type": "application/json"})
    assert not [c for c in console.tmux.calls if c[0] == "paste-buffer"]
    sends = [c for c in console.tmux.calls if c[0] == "send-keys"]
    # The trailing space closes Claude Code's path completion, which would otherwise
    # take the Enter.
    assert sends[0][-1] == up["path"] + " " and sends[-1][-1] == "Enter"


def test_an_attachment_staged_without_submit_is_not_submitted(console):
    _, up = _json(console.request("POST", "/api/upload?name=a.png", PNG,
                                  {"Content-Length": str(len(PNG))}))
    payload = json.dumps({"index": 0, "text": "draft", "attach": [up["path"]], "submit": False})
    console.request("POST", "/api/send", payload, {"Content-Type": "application/json"})
    assert not [c for c in console.tmux.calls if c[0] == "send-keys" and c[-1] == "Enter"]


def test_send_will_not_attach_a_file_that_is_not_an_upload(console, tmp_path):
    other = tmp_path / "secret.png"
    other.write_bytes(PNG)
    payload = json.dumps({"index": 0, "text": "hi", "attach": [str(other)]})
    status, body = _json(console.request("POST", "/api/send", payload,
                                         {"Content-Type": "application/json"}))
    assert status == 400 and "not an upload" in body["error"]
    assert not [c for c in console.tmux.calls if c[0] == "send-keys"], \
        "a refused attachment must refuse the whole send, text included"


def test_the_suggestion_is_offered_only_after_a_turn(console):
    """A fresh session's input shows an example command in the same dim as a
    suggestion (measured on 2.1.332: `Try "how do I log an error?"`); it is not a next
    prompt, so nothing is offered until the session has had a turn."""
    console.tmux.screen = '\x1b[39m❯\u00a0\x1b[2mTry "how do I log an error?"\x1b[0m\n'
    console.append([{"type": "permission-mode", "permissionMode": "default"}])
    _, read = _json(console.request("GET", "/api/read?index=0&since=0"))
    assert read["available"] and read["suggestion"] == ""
    console.append([user("tidy the chips"), say("Done.")])
    console.tmux.screen = "\x1b[39m❯\u00a0\x1b[2mrun the tests\x1b[0m\n"
    _, read = _json(console.request("GET", "/api/read?index=0&since=0"))
    assert read["suggestion"] == "run the tests"


def test_a_picture_a_tool_returned_is_named_for_the_tool_and_measured(tmp_path):
    import struct
    import zlib
    raw = b"\x00" + b"\x00\x00\x00" * 3
    ihdr = struct.pack(">IIBBBBB", 3, 2, 8, 2, 0, 0, 0)

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data +
                struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
           chunk(b"IDAT", zlib.compress(raw * 2)) + chunk(b"IEND", b""))
    shot = {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                        "data": base64.b64encode(png).decode()}}
    feed = feed_of(tmp_path, [
        user("look"),
        use("a", "mcp__claude-in-chrome__computer", action="screenshot"),
        result("a", [shot]),
        use("b", "mcp__claude-in-chrome__computer", action="screenshot"),
        result("b", [shot, shot]),
    ])
    names = [e["name"] for e in feed.media]
    assert names == ["picture from claude-in-chrome", "picture 1 from claude-in-chrome",
                     "picture 2 from claude-in-chrome"]
    first = feed.media[0]
    assert (first["width"], first["height"]) == (3, 2) and first["size"] == len(png)
