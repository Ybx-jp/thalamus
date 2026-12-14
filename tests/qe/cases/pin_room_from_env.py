"""`thalamus pin` outside tmux, with its room from `$THALAMUS_ROOM`, launches in that room.

`--room` on `pin` is documented as "Default: $THALAMUS_ROOM, else no room"
(`thalamus_console/plugin.py::ROOM_FLAG_HELP`), and `rooms._entered_room` resolves the
environment when the flag is absent. But the console plugin only claims a `pin` when the
flag is given or `$TMUX` is set, so outside tmux a room named only by the environment is
never entered: core's `pin.launch` execs the agent with `THALAMUS_ROOM` still exported,
no room config root and no member `--name`. The session says it is in the room while it
reads and writes the user's own config dir.

**Control.** The same subprocess with `--room atlas` must launch against the room's
config dir, so the probe can tell a room launch from one that never entered the room.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "packages/thalamus-console/src/thalamus_console/plugin.py::claim_command"
_STUB = """#!/bin/sh
echo "argv=[$*] THALAMUS_ROOM=${THALAMUS_ROOM-} CLAUDE_CONFIG_DIR=${CLAUDE_CONFIG_DIR-}"
"""


def _pin(home: Path, room_env: str, *extra: str) -> str:
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("THALAMUS_") and k not in ("TMUX", "CLAUDE_CONFIG_DIR")}
    env.update(HOME=str(home), THALAMUS_ROOM=room_env,
               PATH=f"{home / 'bin'}{os.pathsep}{env.get('PATH', '')}")
    proc = subprocess.run([sys.executable, "-m", "thalamus", "pin", "main", *extra],
                          capture_output=True, text=True, env=env, timeout=60, check=False)
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("argv=")]
    return lines[-1] if lines else f"no launch: exit={proc.returncode} {proc.stderr[-200:]!r}"


def run() -> Finding | None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        (home / ".claude").mkdir()
        (home / ".claude" / ".credentials.json").write_text("{}")
        (home / "bin").mkdir()
        stub = home / "bin" / "claude"
        stub.write_text(_STUB)
        stub.chmod(0o755)
        room_dir = home / ".thalamus" / "rooms" / "atlas"

        flag = _pin(home, "", "--room", "atlas")
        if f"CLAUDE_CONFIG_DIR={room_dir}" not in flag:
            return Finding(
                failure_class=FailureClass.COLLAPSED_SENTINEL,
                summary="control: `pin --room atlas` did not launch in the room",
                witness=f"flag launch: {flag}",
                site=_SITE,
            )
        from_env = _pin(home, "atlas")
    if from_env == flag:
        return None
    return Finding(
        failure_class=FailureClass.BOUNDARY_LEAK,
        summary="`thalamus pin` outside tmux with THALAMUS_ROOM set launches outside "
                "the room it names",
        witness=f"pin with THALAMUS_ROOM=atlas launched outside the room: "
                f"{from_env.replace(str(home), '$HOME')}",
        site=_SITE,
    )


CASE = Case(
    name="pin-room-from-env-launches-outside-room",
    tier=Tier.FAST,
    substrate=(Substrate.HERMETIC,),
    classes=(FailureClass.BOUNDARY_LEAK, FailureClass.COLLAPSED_SENTINEL),
    summary="`thalamus pin` with its room from $THALAMUS_ROOM launches in that room",
    run=run,
    issue=559,
)
