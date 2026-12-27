"""A file a session sends with SendUserFile reaches the console's media list.

`SendUserFile` is Claude Code's tool for putting a file in front of the operator. The
transcript holds the call, with the paths in `input.files`, and a result that says the
files were delivered. The console is where the operator reads the session, so each file
must be listed by `/api/media` and its bytes served by `/api/media/file`.

The case runs the real server on the rig. The real SessionStart hook pins a window to a
session whose transcript sends three files in one call: a picture and a CSV by absolute
path and a Markdown note by a path relative to the session's directory. Nothing else in
the transcript names them, because a file another call read or rendered is listed for that
call and would hide the defect.

*Fails* when any of the three is not listed, or is listed and its bytes are not served.

**Controls.** A picture the session `Read` must be listed and served with the same bytes,
which shows the window, the transcript and both routes work. A Markdown note the session
only wrote must not be listed: `media.KINDS` leaves Markdown and CSV out on purpose, since
sessions write them constantly as working files, so sending is what has to list a file
and not its extension.

**The transcript shape** is the one Claude Code writes: `files` is a list of paths, and
the result reads "N files delivered to user." with one path a line.
"""
from __future__ import annotations

import json
import re
import struct
import uuid
import zlib
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_browser import add_windows
from ._console_integ import run_session_start_hook
from ._console_rig import console_rig

WINDOW = "designer"
READ, WROTE = "read-control.png", "working-notes.md"
SENT = ("sent-picture.png", "sent-table.csv", "sent-note.md")
_SITE = "packages/thalamus-console/src/thalamus_console/transcript.py::Feed._tool_use_media"


def _png(shade: int) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data)))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes((0, shade, 0, 0)))) + chunk(b"IEND", b""))


def _transcript(sid: str, cwd: Path, out: Path) -> str:
    records: list[dict] = []

    def rec(kind: str, content) -> None:
        records.append({"type": kind, "uuid": str(uuid.uuid4()), "sessionId": sid,
                        "cwd": str(cwd), "timestamp": f"2026-12-27T20:00:{len(records):02d}Z",
                        "message": {"role": kind, "content": content}})

    def call(name: str, tool_input: dict, result: str) -> None:
        tid = f"toolu_{uuid.uuid4().hex[:20]}"
        rec("assistant", [{"type": "tool_use", "id": tid, "name": name, "input": tool_input}])
        rec("user", [{"type": "tool_result", "tool_use_id": tid, "content": result}])

    rec("user", "make the report and send it to me")
    call("Read", {"file_path": str(out / READ)}, "Read image (69 B)")
    call("Write", {"file_path": str(out / WROTE), "content": "notes\n"}, "File created")
    rec("assistant", [{"type": "text", "text": "Sending the report."}])
    paths = [str(out / SENT[0]), str(out / SENT[1]), str((out / SENT[2]).relative_to(cwd))]
    call("SendUserFile", {"files": paths, "caption": "the report", "status": "normal"},
         f"{len(SENT)} files delivered to user.\n" + "\n".join(
             f"  {out / n} → file_uuid: {uuid.uuid4()}" for n in SENT))
    rec("assistant", [{"type": "text", "text": "The report is with you."}])
    return "".join(json.dumps(r) + "\n" for r in records)


def _collapsed(summary: str, witness: str) -> Finding:
    return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL, summary=summary,
                   witness=witness, site=_SITE)


def run() -> Finding | None:
    with console_rig() as rig:
        out = rig.root / "out"
        out.mkdir()
        files = {READ: _png(1), SENT[0]: _png(255), SENT[1]: b"name,count\nsent,1\n",
                 SENT[2]: b"# The report\n", WROTE: b"notes\n"}
        for name, data in files.items():
            (out / name).write_bytes(data)

        add_windows(rig, (WINDOW,))
        pane = rig.tmux("list-panes", "-t", f"{rig.session}:{WINDOW}", "-F",
                        "#{pane_id}").stdout.strip()
        sid, hook = run_session_start_hook(rig, pane_id=pane, scope=WINDOW, cwd=str(rig.root))
        if hook.returncode != 0:
            return _collapsed("the SessionStart hook did not write the pin row",
                              hook.stderr[-300:])
        # Claude Code's transcript directory for a cwd: `/`, `.` and `_` become `-`.
        tdir = rig.home / ".claude" / "projects" / re.sub(r"[/._]", "-", str(rig.root))
        tdir.mkdir(parents=True)
        (tdir / f"{sid}.jsonl").write_text(_transcript(sid, rig.root, out))

        index = next((i for i, n in rig.window_names() if n == WINDOW), None)
        reply = rig.get(f"/api/media?index={index}")
        if reply.status != 200:
            return _collapsed("/api/media did not answer for the window",
                              f"status={reply.status} body={reply.body[:200]!r}")
        listed = {e.get("name"): e for e in reply.json().get("items") or []}

        def state(name: str) -> str:
            if name not in listed:
                return "not listed"
            got = rig.get(f"/api/media/file?index={index}&sid={sid}&m={listed[name]['m']}")
            if got.status != 200:
                return f"listed, file answered {got.status}"
            return "served" if got.body == files[name] else "listed, other bytes served"

        if state(READ) != "served":
            return _collapsed("control: a picture the session read is not listed and served",
                              f"{READ}: {state(READ)}")
        if WROTE in listed:
            return _collapsed("control: a Markdown file the session only wrote is listed",
                              f"{WROTE}: {state(WROTE)}")
        got = {name: state(name) for name in SENT}

    if all(s == "served" for s in got.values()):
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="a file the session sent with SendUserFile does not reach the media list",
        witness="; ".join(f"{name}: {s}" for name, s in got.items()),
        site=_SITE,
    )


CASE = Case(
    name="console-sent-file-reaches-the-media-list",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_TMUX,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="each file a session sends with SendUserFile is listed and served by the console",
    run=run,
    issue=687,
)
