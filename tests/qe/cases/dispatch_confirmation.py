"""A dispatch must tell a submitted message from one left unsubmitted in the composer.

`dispatch()` confirms a delivery by re-reading the target's descriptor once, immediately
after the send returns, and records the movement as `updated_delta`. A descriptor that
advances any later is missed, so the delta is 0 and `DispatchResult.note()` prints
`updatedAt unmoved (queued)`: the same report an idle target that never took the message
gets.

Three dispatches to one idle target, each with a stub sender and a fixture descriptor:

- **late**: the descriptor goes `busy` and `updatedAt` advances shortly after the send.
- **never**: the descriptor does not move. For an idle target that is no evidence of a
  queue, so the report may not say `(queued)`.
- **control**: the descriptor advances before the send returns, and the delta must be
  positive. Without it a zero delta could mean the fixture is not the file being read.

The late arm also reads the descriptor back after the dispatch, so a zero delta there is
an advance that was missed and not one that never landed.

The lag is the fixture's. This case says nothing about how long a real session takes to
rewrite its descriptor, and nothing about whether an Enter submits.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "packages/thalamus-console/src/thalamus_console/dispatch.py::dispatch"
_ROOM = "qe-probe-room"
_SID = "sid-qe"
_BEFORE, _ADVANCE = 1000, 250
#: Long against the microseconds between the send returning and an immediate re-read,
#: short against any useful confirmation wait.
_LAG_S = 0.5


def _descriptor_helper():
    tests_dir = str(Path(__file__).resolve().parents[2])
    if tests_dir not in sys.path:
        sys.path.insert(0, tests_dir)
    from test_dispatch import _descriptor  # noqa: PLC0415

    return _descriptor


def _deliver(lag: float | None) -> tuple[int, str, int]:
    """(updated_delta, the target's line of the note, movement on disk afterwards).

    `lag` is the seconds between the send and the descriptor's advance: 0 advances it
    before the send returns, None never does.
    """
    from thalamus.harness import quick  # noqa: PLC0415
    from thalamus_console import dispatch  # noqa: PLC0415

    descriptor = _descriptor_helper()
    with tempfile.TemporaryDirectory(prefix="qe-dispatch-") as tmp:
        root = Path(tmp)
        config, pins = root / "room", root / "pins.jsonl"
        descriptor(config / "sessions", "qe", _SID, 101, "idle", _BEFORE)
        pins.write_text(json.dumps(
            {"session_id": _SID, "scope": "qe", "room": _ROOM, "tmux_pane": "%11"}))

        def advance() -> None:
            # Renamed into place, so a reader never meets a half-written descriptor.
            descriptor(root / "next", "qe", _SID, 101, "busy", _BEFORE + _ADVANCE)
            os.replace(root / "next" / "101.json", config / "sessions" / "101.json")

        timers: list[threading.Timer] = []

        def send(pane: str, text: str, submit: bool) -> str:
            if lag == 0:
                advance()
            elif lag is not None:
                timers.append(threading.Timer(lag, advance))
                timers[-1].start()
            return ""

        try:
            result = dispatch.dispatch(
                _ROOM, "ping", sender="main", caller_room="", sender_fn=send,
                config_dir=config, pins_file=pins, guards_dir=root / "guards",
                panes={"%11"}, room_panes=[])
        finally:
            for timer in timers:
                timer.join()
        moved = quick.live_sessions(config)[0].updated_at - _BEFORE
        return result.deliveries[0].updated_delta, result.note().splitlines()[1].strip(), moved


def run() -> Finding | None:
    try:
        control = _deliver(0)
        late = _deliver(_LAG_S)
        never = _deliver(None)
    except Exception as e:  # noqa: BLE001 - a case must not raise
        return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL, summary="the dispatch raised",
                       witness=f"{type(e).__name__}: {e}", site=_SITE)

    if control[0] <= 0 or (late[2], never[2]) != (_ADVANCE, 0):
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="control: the fixture descriptor did not move as staged, or an advance "
                    "made before the send returned was not seen",
            witness=f"control={control!r} late={late!r} never={never!r}", site=_SITE)

    wrong = []
    if late[1] == never[1]:
        wrong.append(f"updatedAt +{late[2]} shortly after the send and updatedAt never moved both report "
                     f"{late[1]!r} (updated_delta {late[0]} and {never[0]})")
    if "(queued)" in never[1]:
        wrong.append("an idle target that never advanced is reported as queued")
    if not wrong:
        return None
    return Finding(
        failure_class=FailureClass.COLLAPSED_SENTINEL,
        summary="dispatch reports a submitted message and one the target never took alike",
        witness="; ".join(wrong),
        site=_SITE,
    )


CASE = Case(
    name="dispatch-confirmation-misses-late-advance",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.COLLAPSED_SENTINEL,),
    summary="a dispatch tells a submitted message from one the target never took",
    run=run,
    issue=315,
)
