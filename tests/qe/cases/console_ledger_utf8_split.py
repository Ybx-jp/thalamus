"""The read view's pin-ledger tail mangles a row observed mid-write inside a character.

`LedgerIndex.refresh` carries a partial final line to the next poll so a row the
SessionStart hook is still appending is parsed only once complete. It reads in text
mode with `errors="replace"`, though, so a read that ends inside a multi-byte UTF-8
character (jq writes the row's `cwd` raw) decodes the first half as U+FFFD and the
next read starts on the second half: the row parses, with its launch directory
rewritten, and the window keeps that directory until the console restarts.

**Control.** The same row split on an ASCII boundary reads back intact, so the probe
tells the character split from a partial-line carry that never worked.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "packages/thalamus-console/src/thalamus_console/transcript.py::LedgerIndex.refresh"
_CWD = "/home/u/café"


def _read_split(at_char: bool) -> str:
    from thalamus_console import transcript as tr

    with tempfile.TemporaryDirectory() as tmp:
        pins = Path(tmp) / "pins.jsonl"
        raw = (json.dumps({"session_id": "s1", "tmux_pane": "%1", "scope": "main",
                           "cwd": _CWD, "ts": "2026-08-09T00:00:00Z"},
                          ensure_ascii=False) + "\n").encode("utf-8")
        cut = raw.index("é".encode("utf-8")) + (1 if at_char else 0)
        pins.write_bytes(raw[:cut])
        idx = tr.LedgerIndex(pins)
        idx.refresh()
        with pins.open("ab") as fh:
            fh.write(raw[cut:])
        idx.refresh()
        row = idx.by_pane("%1") or {}
        return row.get("cwd", "")


def run() -> Finding | None:
    control = _read_split(at_char=False)
    if control != _CWD:
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="control: a row split on an ASCII boundary did not read back intact",
            witness=f"control cwd={control!r}",
            site=_SITE,
        )
    got = _read_split(at_char=True)
    if got == _CWD:
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="a ledger row split inside a UTF-8 character reads back altered",
        witness=f"cwd={ascii(got)}",
        site=_SITE,
    )


CASE = Case(
    name="console-ledger-row-split-inside-utf8-character",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="a pin-ledger row read across a mid-character split reads back intact",
    run=run,
    issue=537,
)
