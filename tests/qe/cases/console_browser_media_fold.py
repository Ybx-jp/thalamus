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

**Where a sequence sits in its item** (second case). The designer's ruling on #467: a
picture's pattern is its name with its run of digits replaced. Pictures sharing a
pattern are one sequence wherever they sit in their item, and four or more fold. A
folded row lists its pictures by number, ascending, and names the lowest and the
highest. A gap in the numbers does not split it, and its count is the pictures it holds.
It sits at its newest member's place in the newest-first list. A pattern is gathered
within one item only, never across a turn. Four turns, one rule each:

- *interleaved*: `shot-1.png`, `shot-1-thumb.png` … `shot-4-thumb.png` alternating in one
  item. Two rows: `shot-1-thumb.png … shot-4-thumb.png`, then `shot-1.png … shot-4.png`,
  each "4 pictures". The thumbs come first because `shot-4-thumb.png` is the newest.
- *split*: `frame-001` … `frame-010`, `cover.png`, `frame-011` … `frame-020` in one item.
  Two rows: `frame-001.png … frame-020.png` with "20 pictures", then `cover.png`.
- *unordered, with gaps*: `take-7`, `take-2`, `take-30`, `take-5`, `take-11` in one item.
  One row, `take-2.png … take-30.png` with "5 pictures", and tapping it opens the viewer
  at `take-2.png`. The names sort differently as text (`take-11` < `take-2` < `take-7`),
  so a row ordered by string, or by position in the item, names something else.
- *across items*: `pic-1`, `pic-2` named by the operator, then `pic-3` and `pic-4` each
  read by a Read call later in the same turn. The feed files a call's picture under the
  prose that follows it, and each call is followed by its own line of prose, so the four
  pictures sit under three items. Four rows, no fold.

The list is opened per turn with `openMediaList(activeIdx, turn)`, the call the feed's
"N more in media" tile makes. A turn whose pictures are split across small items draws
no such tile.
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

#: The second case's turns. Each turn is a list of items. An item is ("say", names)
#: for an operator message naming files, or ("read", name) for a Read call followed by
#: a line of prose, which is the item the feed files the call's picture under.
INTERLEAVED = tuple(n for i in range(1, 5) for n in (f"shot-{i}.png", f"shot-{i}-thumb.png"))
SPLIT = (*(f"frame-{i:03d}.png" for i in range(1, 11)), "cover.png",
         *(f"frame-{i:03d}.png" for i in range(11, 21)))
UNORDERED = ("take-7.png", "take-2.png", "take-30.png", "take-5.png", "take-11.png")
ACROSS = (("say", ("pic-1.png", "pic-2.png")), ("read", "pic-3.png"), ("read", "pic-4.png"))
ANYWHERE_TURNS = ([("say", INTERLEAVED)], [("say", SPLIT)], [("say", UNORDERED)], list(ACROSS))
#: Rows each of those turns must draw, newest first: (name, start of the facts line).
ANYWHERE_ROWS = {
    "interleaved": [("shot-1-thumb.png … shot-4-thumb.png", "4 pictures"),
                    ("shot-1.png … shot-4.png", "4 pictures")],
    "split": [("frame-001.png … frame-020.png", "20 pictures"), ("cover.png", "picture")],
    "unordered": [("take-2.png … take-30.png", "5 pictures")],
    "across": [(f"pic-{i}.png", "picture") for i in (4, 3, 2, 1)],
}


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


def _write_session(rig, sid: str, cwd: str, turns) -> None:
    """A transcript of `turns` (lists of ("say", names) / ("read", name) items), with
    every picture it names written to disk first."""
    shots = rig.root / "shots"
    shots.mkdir()
    meta = {"sessionId": sid, "cwd": cwd}
    records = []
    clock = iter(range(10_000))

    def rec(kind: str, content) -> None:
        t = next(clock)
        records.append({"type": kind, "uuid": str(uuid.uuid4()), **meta,
                        "timestamp": f"2026-11-29T20:{t // 60:02d}:{t % 60:02d}Z",
                        "message": {"role": kind, "content": content}})

    for k, turn in enumerate(turns):
        for what, names in turn:
            for n in (names,) if what == "read" else names:
                (shots / n).write_bytes(_png())
            if what == "say":
                rec("user", "look at " + " ".join(str(shots / n) for n in names))
                continue
            tid = f"toolu_{uuid.uuid4().hex[:20]}"
            rec("assistant", [{"type": "tool_use", "id": tid, "name": "Read",
                               "input": {"file_path": str(shots / names)}}])
            rec("user", [{"type": "tool_result", "tool_use_id": tid,
                          "content": "Read image (69 B)"}])
            # A tool call's media moves under the prose that follows it, so this
            # prose is the item the picture is filed under.
            rec("assistant", [{"type": "text", "text": f"read {names}"}])
        rec("assistant", [{"type": "text", "text": f"seen {k}"}])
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


def _session(rig, turns) -> list[dict] | Finding:
    """Pin a window to a session whose transcript is `turns`; the server's media
    entries for it, or why the fixture did not reach the server."""
    add_windows(rig, (WINDOW,))
    pane = rig.tmux("list-panes", "-t", f"{rig.session}:{WINDOW}", "-F",
                    "#{pane_id}").stdout.strip()
    cwd = str(rig.root)
    sid, hook = run_session_start_hook(rig, pane_id=pane, scope=WINDOW, cwd=cwd)
    if hook.returncode != 0:
        return collapsed("the SessionStart hook did not write the pin row",
                         hook.stderr[-300:])
    _write_session(rig, sid, cwd, turns)
    idx = next((i for i, n in rig.window_names() if n == WINDOW), None)
    reply = rig.get(f"/api/media?index={idx}")
    if reply.status != 200:
        return collapsed("/api/media did not answer for the window",
                         f"status={reply.status} body={reply.body[:200]!r}")
    return reply.json().get("items") or []


def _open_read_view(page) -> Finding | None:
    page.goto(page.url.split("#")[0], wait_until="load")
    if wait_count(page, ".srow", 2) < 2:
        return collapsed("the roster drew no rows", page.inner_text("body")[:200])
    page.locator(".srow", has_text=WINDOW).first.click()
    page.wait_for_selector("#composer", state="visible", timeout=5000)
    page.wait_for_timeout(600)
    if (page.inner_text("#view-toggle") or "").strip() == "read":
        page.click("#view-toggle")
    page.wait_for_selector("#read", state="visible", timeout=5000)
    page.wait_for_timeout(1500)
    return None


def run() -> Finding | None:
    with console_rig() as rig:
        entries = _session(rig, ([("say", UNRELATED)], [("say", FRAMES)]))
        if isinstance(entries, Finding):
            return entries
        turns = _turns(entries)
        if isinstance(turns, str):
            return collapsed("the server's media entries do not carry the fixture", turns)

        with browser(rig.base, viewport={"width": 412, "height": 900}) as (page, w):
            page.goto(rig.base + "/", wait_until="load")
            if (off := _open_read_view(page)) is not None:
                return off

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


def _turn_of(entries: list[dict], names) -> int | str:
    """The one turn the server filed these pictures under, all on disk, or why not."""
    mine = [e for e in entries if e.get("name") in set(names)]
    if sorted(e.get("name") for e in mine) != sorted(set(names)):
        return f"/api/media lists {len(mine)} of {len(set(names))} pictures {sorted(names)[:3]}…"
    if any(e.get("state") != "ok" or e.get("type") != "picture" for e in mine):
        return "not every entry is a picture in state ok"
    if len({e.get("turn") for e in mine}) != 1:
        return "the pictures are not under one turn"
    return mine[0]["turn"]


def _list_rows(page, turn: int) -> tuple[str, list[tuple[str, str]]]:
    page.evaluate(f"openMediaList(activeIdx, {turn})")
    page.wait_for_timeout(900)
    sub = page.inner_text("#media-sub")
    rows = page.locator("#media-body .md-row")
    out = [(rows.nth(j).locator(".md-name").inner_text().strip(),
            rows.nth(j).locator(".md-facts").inner_text().strip())
           for j in range(rows.count())]
    return sub, out


def run_anywhere() -> Finding | None:
    with console_rig() as rig:
        entries = _session(rig, ANYWHERE_TURNS)
        if isinstance(entries, Finding):
            return entries
        names = {"interleaved": INTERLEAVED, "split": SPLIT, "unordered": UNORDERED,
                 "across": tuple(n for _w, ns in ACROSS for n in ((ns,) if _w == "read" else ns))}
        turns: dict[str, int] = {}
        for key, ns in names.items():
            t = _turn_of(entries, ns)
            if isinstance(t, str):
                return collapsed("the server's media entries do not carry the fixture",
                                 f"{key}: {t}")
            turns[key] = t
        if len({e.get("item") for e in entries if e.get("name") in names["across"]}) != 3:
            return collapsed("the across-items turn's pictures are not under three items",
                             str([(e.get("name"), e.get("item")) for e in entries]))

        wrong: list[str] = []
        with browser(rig.base, viewport={"width": 412, "height": 900}) as (page, w):
            page.goto(rig.base + "/", wait_until="load")
            if (off := _open_read_view(page)) is not None:
                return off
            for key, want in ANYWHERE_ROWS.items():
                sub, rows = _list_rows(page, turns[key])
                if f"turn {turns[key]} · {len(set(names[key]))} items" not in sub:
                    return collapsed(f"the {key} turn's list header does not name its turn "
                                     f"and count", sub)
                got = [(n, f) for n, f in rows]
                ok = len(got) == len(want) and all(
                    n == wn and f.startswith(wf) for (n, f), (wn, wf) in zip(got, want))
                if not ok:
                    wrong.append(f"{key}: {[f'{n} / {f}' for n, f in got]}")
                elif key == "unordered":
                    page.locator("#media-body .md-row").first.click()
                    page.wait_for_selector("#viewer", state="visible", timeout=5000)
                    page.wait_for_timeout(500)
                    opened = page.inner_text("#viewer-name").strip()
                    if opened != "take-2.png":
                        wrong.append(f"unordered: the folded row opens the viewer at "
                                     f"{opened!r}, not take-2.png")
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(300)
                page.click("#media-x")
                page.wait_for_timeout(300)
        if wrong:
            return finding(
                FailureClass.INVARIANT_FALSIFIED,
                f"a numbered sequence does not fold as one row wherever it sits in its item "
                f"({', '.join(x.split(':')[0] for x in wrong)})",
                "; ".join(wrong),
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

CASE_ANYWHERE = Case(
    name="browser-console-media-list-folds-a-sequence-wherever-it-sits",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="interleaved, split and unordered numbered sequences in one item each fold to "
            "one row named lowest to highest, at the newest member's place; never across items",
    run=run_anywhere,
    issue=467,
    fixed=True,
)

CASES = (CASE, CASE_ANYWHERE)
