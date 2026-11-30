"""The media list folds a numbered sequence of pictures into one row, and nothing else.

A render's frames (`frame-001.png` … `frame-031.png`) are one thing the session made, so
the media list folds four or more pictures from one transcript item into a single row
when their names differ only in a run of digits. Any other pictures an item names get a
row each, however many there are. Folding pictures that are not a sequence puts "6 items"
over one row, and the reader concludes five pictures are missing (#467).

The case runs the real path end to end on the rig. The real SessionStart hook writes the
pin-ledger row for a window. A transcript under the rig's HOME has two operator turns,
each naming picture files that exist on disk. The first names six unrelated pictures,
the second names thirty-one numbered frames. The server parses the transcript into media
entries (`/api/media`), and the browser opens the window's read view. For each turn it
presses the feed's "N more in media" tile, which opens the media list filtered to that
turn, and counts the rows (`.md-row`).

*Fails* when the six unrelated pictures do not draw six rows, one per file.
*Control*: the thirty-one frames must draw one row that states "31 pictures". This
shows the fold is still there and the row count can see it.
*Denominator*: `/api/media` must list each turn's pictures under one transcript item, all
on disk. Each turn's tile must open a list whose header names that turn and its count.
"""

from __future__ import annotations

import json
import re
import struct
import uuid
import zlib

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_browser import add_windows, browser, collapsed, finding, wait_count
from ._console_integ import run_session_start_hook
from ._console_rig import console_rig

WINDOW = "designer"
#: The six pictures one item named in the session the operator saw (#467).
UNRELATED = ("c-check.png", "phone-8.png", "read-me.png", "phone-9-queued.png", "desk.png",
             "phone-10-queued-goes-in.png")
FRAMES = tuple(f"frame-{i:03d}.png" for i in range(1, 32))


def _png() -> bytes:
    """A valid 1x1 PNG, so the server's size and dimension probes see a real picture."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data)))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00")) + chunk(b"IEND", b""))


def _slug(cwd: str) -> str:
    # Claude Code's transcript directory name for a cwd: `/`, `.` and `_` become `-`.
    return "".join("-" if ch in "/._" else ch for ch in cwd)


def _write_session(rig, sid: str, cwd: str) -> None:
    shots = rig.root / "shots"
    shots.mkdir()
    for n in UNRELATED + FRAMES:
        (shots / n).write_bytes(_png())
    records = []
    for k, names in enumerate((UNRELATED, FRAMES)):
        meta = {"sessionId": sid, "cwd": cwd}
        records.append({"type": "user", "uuid": str(uuid.uuid4()), **meta,
                        "timestamp": f"2026-11-29T20:0{k}:00Z",
                        "message": {"role": "user", "content": "look at " + " ".join(
                            str(shots / n) for n in names)}})
        records.append({"type": "assistant", "uuid": str(uuid.uuid4()), **meta,
                        "timestamp": f"2026-11-29T20:0{k}:30Z",
                        "message": {"role": "assistant",
                                    "content": [{"type": "text", "text": f"seen {k}"}]}})
    tdir = rig.home / ".claude" / "projects" / _slug(cwd)
    tdir.mkdir(parents=True)
    (tdir / f"{sid}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))


def _turns(entries: list[dict]) -> dict[str, int] | str:
    """{"unrelated": turn, "frames": turn} from the server's own media entries, or why
    the entries do not reach the property."""
    out: dict[str, int] = {}
    for key, names in (("unrelated", UNRELATED), ("frames", FRAMES)):
        mine = [e for e in entries if e.get("name") in names]
        got = sorted(e.get("name") for e in mine)
        if got != sorted(names):
            return f"{key}: /api/media lists {len(mine)} of {len(names)} pictures"
        if len({e.get("item") for e in mine}) != 1 or len({e.get("turn") for e in mine}) != 1:
            return f"{key}: the pictures are not under one item and one turn"
        if any(e.get("state") != "ok" or e.get("type") != "picture" for e in mine):
            return f"{key}: not every entry is a picture in state ok"
        out[key] = mine[0]["turn"]
    return out


def run() -> Finding | None:
    with console_rig() as rig:
        add_windows(rig, (WINDOW,))
        pane = rig.tmux("list-panes", "-t", f"{rig.session}:{WINDOW}", "-F",
                        "#{pane_id}").stdout.strip()
        cwd = str(rig.root)
        sid, hook = run_session_start_hook(rig, pane_id=pane, scope=WINDOW, cwd=cwd)
        if hook.returncode != 0:
            return collapsed("the SessionStart hook did not write the pin row",
                             hook.stderr[-300:])
        _write_session(rig, sid, cwd)
        idx = next((i for i, n in rig.window_names() if n == WINDOW), None)
        reply = rig.get(f"/api/media?index={idx}")
        if reply.status != 200:
            return collapsed("/api/media did not answer for the window",
                             f"status={reply.status} body={reply.body[:200]!r}")
        turns = _turns(reply.json().get("items") or [])
        if isinstance(turns, str):
            return collapsed("the server's media entries do not carry the fixture", turns)

        with browser(rig.base, viewport={"width": 412, "height": 900}) as (page, w):
            page.goto(rig.base + "/", wait_until="load")
            if wait_count(page, ".srow", 2) < 2:
                return collapsed("the roster drew no rows", page.inner_text("body")[:200])
            page.locator(".srow", has_text=WINDOW).first.click()
            page.wait_for_selector("#composer", state="visible", timeout=5000)
            page.wait_for_timeout(600)
            if (page.inner_text("#view-toggle") or "").strip() == "read":
                page.click("#view-toggle")
            page.wait_for_selector("#read", state="visible", timeout=5000)
            page.wait_for_timeout(1500)

            lists: dict[int, tuple[str, list[str]]] = {}
            more = page.locator("#read .mt-more")
            for i in range(more.count()):
                more.nth(i).click()
                page.wait_for_timeout(900)
                sub = page.inner_text("#media-sub")
                rows = page.locator("#media-body .md-row")
                texts = [rows.nth(j).inner_text().replace("\n", " / ")
                         for j in range(rows.count())]
                m = re.search(r"turn (\d+) · (\d+) items?", sub)
                if m:
                    lists[int(m.group(1))] = (sub, texts)
                page.click("#media-x")
                page.wait_for_timeout(300)
            page_errors = list(w.page_errors)

        for key, names in (("unrelated", UNRELATED), ("frames", FRAMES)):
            t = turns[key]
            if t not in lists:
                return collapsed(f"no 'more in media' tile opened the list for turn {t}",
                                 f"lists opened: {sorted(lists)}; errors={page_errors}")
            if f"{len(names)} item" not in lists[t][0]:
                return collapsed(f"turn {t}'s list header does not count {len(names)} items",
                                 lists[t][0])

        sub, rows = lists[turns["frames"]]
        if len(rows) != 1 or "31 pictures" not in rows[0]:
            return collapsed("the control did not fold: thirty-one numbered frames from "
                             "one item are not one '31 pictures' row",
                             f"{sub!r}: {len(rows)} rows {rows[:3]}")

        sub, rows = lists[turns["unrelated"]]
        named = sorted(n for n in UNRELATED if any(r.startswith(n + " / ") for r in rows))
        if len(rows) != len(UNRELATED) or named != sorted(UNRELATED):
            return finding(
                FailureClass.INVARIANT_FALSIFIED,
                f"six unrelated pictures from one item draw {len(rows)} row(s) in the "
                f"media list, not one row per picture",
                f"{sub!r}: {rows}",
                site="packages/thalamus-console/src/thalamus_console/static/media.js")
        return None


CASE = Case(
    name="browser-console-media-list-folds-only-a-numbered-sequence",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="a turn's media list draws six unrelated pictures from one item as six rows, "
            "and thirty-one numbered frames as one '31 pictures' row",
    run=run,
    issue=467,
    fixed=True,
)
